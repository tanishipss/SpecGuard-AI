"""Persistent evaluation runs. Every route needs a signed-in user; runs are
shared by everyone who has an account.
"""

import uuid
from dataclasses import asdict

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.api.schemas import (
    EvalCaseDetailOut,
    EvalCaseOut,
    EvalClaimOut,
    EvalDatasetOut,
    EvalRunCreateRequest,
    EvalRunDetailOut,
    EvalRunOut,
)
from backend.auth import get_current_user
from backend.config import settings
from backend.db import SessionLocal, get_db
from backend.evaluation import claims, service
from backend.evaluation.dataset import DEFAULT_DATASET_PATH, load_dataset, load_verified_ids
from backend.generation.llm_client import LLMClient, get_default_client
from backend.models import ClaimCheck, EvaluationResult, EvaluationRun, User
from backend.rate_limit import limiter

router = APIRouter(prefix="/eval", dependencies=[Depends(get_current_user)])


def get_session_factory() -> service.SessionFactory:
    """For the background task, which outlives the request's session."""
    return SessionLocal


def get_judge_factory():
    """A factory, so a missing API key fails only when a check is requested."""
    return get_default_client


def require_tables(db: Session = Depends(get_db)) -> Session:
    if not inspect(db.connection()).has_table(EvaluationRun.__tablename__):
        raise HTTPException(503, "Evaluation tables are missing. Run `alembic upgrade head`.")
    return db


@router.get("/dataset", response_model=EvalDatasetOut)
def get_dataset_summary() -> EvalDatasetOut:
    questions = load_dataset()
    return EvalDatasetOut(
        dataset_name=DEFAULT_DATASET_PATH.name,
        total_questions=len(questions),
        labeled_questions=sum(1 for q in questions if q.gold_sections),
        verified_questions=len(load_verified_ids(questions)),
    )


@router.post("/runs", response_model=EvalRunOut, status_code=202)
@limiter.limit(settings.rate_limit_eval)
def create_run(
    request: Request,
    body: EvalRunCreateRequest,
    background: BackgroundTasks,
    db: Session = Depends(require_tables),
    user: User = Depends(get_current_user),
    session_factory: service.SessionFactory = Depends(get_session_factory),
) -> EvalRunOut:
    try:
        run = service.create_run(
            db,
            name=body.name,
            variant=body.variant,
            mode=body.mode,
            question_ids=body.question_ids,
            created_by=user.id,
        )
    except service.RunAlreadyActive as exc:
        raise HTTPException(409, str(exc)) from exc
    except service.EvaluationError as exc:
        raise HTTPException(400, str(exc)) from exc
    background.add_task(service.execute_run, session_factory, run.id)
    return _run_out(run)


@router.post("/runs/{run_id}/resume", response_model=EvalRunOut, status_code=202)
@limiter.limit(settings.rate_limit_eval)
def resume_run(
    request: Request,
    run_id: uuid.UUID,
    background: BackgroundTasks,
    db: Session = Depends(require_tables),
    session_factory: service.SessionFactory = Depends(get_session_factory),
) -> EvalRunOut:
    try:
        run = service.request_resume(db, run_id)
    except service.EvaluationError as exc:
        raise HTTPException(409, str(exc)) from exc
    if run is None:
        raise HTTPException(404, "Evaluation run not found")
    background.add_task(service.execute_run, session_factory, run.id)
    return _run_out(run)


@router.get("/runs", response_model=list[EvalRunOut])
def list_runs(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(require_tables),
) -> list[EvalRunOut]:
    runs = db.scalars(
        select(EvaluationRun).order_by(EvaluationRun.created_at.desc(), EvaluationRun.id).limit(limit).offset(offset)
    ).all()
    return [_run_out(run) for run in runs]


@router.get("/runs/{run_id}", response_model=EvalRunDetailOut)
def get_run(run_id: uuid.UUID, db: Session = Depends(require_tables)) -> EvalRunDetailOut:
    run = db.get(EvaluationRun, run_id)
    if run is None:
        raise HTTPException(404, "Evaluation run not found")
    results = db.scalars(
        select(EvaluationResult).where(EvaluationResult.run_id == run_id).order_by(EvaluationResult.question_id)
    ).all()

    fields = _run_out(run).model_dump()
    # The stored summary is written when a run ends; until then, total what
    # has been saved so far.
    if fields["summary"] is None and results:
        fields["summary"] = service.summarize(results, run.mode)
    return EvalRunDetailOut(
        **fields,
        config=run.config,
        corpus_snapshot=run.corpus_snapshot,
        results=[EvalCaseOut(**_case_fields(r)) for r in results],
    )


@router.get("/runs/{run_id}/results/{result_id}", response_model=EvalCaseDetailOut)
def get_case(run_id: uuid.UUID, result_id: uuid.UUID, db: Session = Depends(require_tables)) -> EvalCaseDetailOut:
    result = _find_case(db, run_id, result_id)
    return EvalCaseDetailOut(
        **_case_fields(result),
        refusal_reason=result.refusal_reason,
        draft_answer=result.draft_answer,
        answer=result.answer,
        retrieved=result.retrieved,
        evidence_signals=result.evidence_signals,
        metrics=result.metrics,
        retrieval_latency_ms=result.retrieval_latency_ms,
        reranking_latency_ms=result.reranking_latency_ms,
        llm_latency_ms=result.llm_latency_ms,
        claims=[_claim_out(c) for c in result.claims],
    )


@router.post("/runs/{run_id}/results/{result_id}/claims", response_model=list[EvalClaimOut])
@limiter.limit(settings.rate_limit_chat)
def check_claims(
    request: Request,
    run_id: uuid.UUID,
    result_id: uuid.UUID,
    db: Session = Depends(require_tables),
    judge_factory=Depends(get_judge_factory),
) -> list[EvalClaimOut]:
    """Judges the answer's claims once and stores them; later calls return the
    stored verdicts without using the model again. The draft is judged when
    there is one, so rejected answers can be inspected too.
    """
    result = _find_case(db, run_id, result_id)
    if result.claims:
        return [_claim_out(c) for c in result.claims]

    answer = result.draft_answer
    if not answer or not claims.split_claims(answer):
        raise HTTPException(400, "This result has no generated answer with claims to check.")

    chunks = service.chunks_from_snapshot(result.retrieved)
    try:
        client: LLMClient = judge_factory()
        assessments = claims.assess_claims(client, answer, chunks)
    except claims.ClaimJudgeError as exc:
        raise HTTPException(502, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - the client could not be built
        raise HTTPException(502, "The judge model is unavailable. Check GOOGLE_API_KEY.") from exc

    result.claims = [ClaimCheck(judge_model=settings.gemini_model, **asdict(a)) for a in assessments]
    try:
        db.commit()
    except IntegrityError:  # another request stored them first
        db.rollback()
        db.refresh(result)
    return [_claim_out(c) for c in result.claims]


def _find_case(db: Session, run_id: uuid.UUID, result_id: uuid.UUID) -> EvaluationResult:
    result = db.get(EvaluationResult, result_id)
    if result is None or result.run_id != run_id:
        raise HTTPException(404, "Evaluation result not found")
    return result


def _claim_out(claim: ClaimCheck) -> EvalClaimOut:
    return EvalClaimOut(**{name: getattr(claim, name) for name in EvalClaimOut.model_fields})


def _run_out(run: EvaluationRun) -> EvalRunOut:
    return EvalRunOut(
        id=str(run.id),
        name=run.name,
        variant=run.variant,
        mode=run.mode,
        status=run.status,
        total_cases=run.total_cases,
        completed_cases=run.completed_cases,
        error=run.error,
        dataset_name=run.dataset_name,
        dataset_hash=run.dataset_hash,
        summary=run.summary,
        created_at=run.created_at,
        started_at=run.started_at,
        finished_at=run.finished_at,
    )


def _case_fields(result: EvaluationResult) -> dict:
    metrics = result.metrics or {}
    names = (
        "question_id", "question", "category", "release", "status", "error", "expected_refusal", "refused",
        "refusal_stage", "citation_valid", "grounding_verdict", "gold_sections", "labels_verified",
    )  # fmt: skip
    return {
        "id": str(result.id),
        **{name: getattr(result, name) for name in names},
        "hit_at": metrics.get("hit_at"),
        "hallucinated": metrics.get("hallucinated"),
    }
