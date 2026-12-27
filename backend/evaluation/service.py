"""Runs the evaluation set and persists every case as it finishes.

A run is created (`create_run`) and then executed (`execute_run`), so an API
can return immediately and do the work in the background. Each case is
committed on its own, so a crash or quota limit loses at most one question,
and an unfinished run can be resumed.
"""

import hashlib
import logging
import math
import subprocess
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, fields
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from backend.config import settings
from backend.evaluation import variants
from backend.evaluation.dataset import DEFAULT_DATASET_PATH, REPO_ROOT, load_dataset, load_verified_ids
from backend.evaluation.generation_metrics import aggregate_generation_metrics, citation_correct
from backend.evaluation.retrieval_metrics import (
    DEFAULT_HIT_RATE_KS,
    aggregate_hit_rate,
    aggregate_retrieval_metrics,
    chunk_gold_key,
    hit_at_k,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
)
from backend.evaluation.schemas import EvalCaseResult, EvalQuestion
from backend.generation.citation import extract_cited_ids
from backend.generation.grounding import check_grounding
from backend.generation.llm_client import LLMClient, get_default_client
from backend.generation.pipeline import generate_answer
from backend.generation.prompts import GROUNDING_PROMPT_TEMPLATE, SYSTEM_PROMPT_TEMPLATE
from backend.models import Document, EvaluationResult, EvaluationRun
from backend.retrieval.schemas import RetrievedChunk

logger = logging.getLogger(__name__)

VARIANT_NAMES = ("basic_rag", "hybrid_rerank", "full_system")
MODES = ("retrieval_only", "full")
# Recall / Precision cutoff, matching runner.EVAL_K.
METRIC_K = 5
# A missing API key or a dead database fails every case; stop rather than
# record a whole run of errors.
MAX_CONSECUTIVE_ERRORS = 3
MAX_ERROR_CHARS = 1000

SessionFactory = Callable[[], Session]

_create_lock = threading.Lock()


class EvaluationError(Exception):
    """A request the service refuses; the message is safe to show a user."""


class RunAlreadyActive(EvaluationError):
    pass


def create_run(
    db: Session,
    *,
    name: str,
    variant: str = "full_system",
    mode: str = "retrieval_only",
    created_by: uuid.UUID | None = None,
    question_ids: list[str] | None = None,
    dataset_path: Path | None = None,
) -> EvaluationRun:
    """Validates the request and records a pending run. One run may be active
    at a time; the lock makes that hold within a single server process.
    """
    if variant not in VARIANT_NAMES:
        raise EvaluationError(f"unknown variant: {variant}")
    if mode not in MODES:
        raise EvaluationError(f"unknown mode: {mode}")

    path = dataset_path or DEFAULT_DATASET_PATH
    questions = load_dataset(path)
    if question_ids is not None:
        unknown = sorted(set(question_ids) - {q.id for q in questions})
        if unknown:
            raise EvaluationError(f"unknown question id(s): {', '.join(unknown)}")
        questions = [q for q in questions if q.id in set(question_ids)]
    if not questions:
        raise EvaluationError("no questions selected")

    with _create_lock:
        _ensure_no_active_run(db)
        corpus = _corpus_snapshot(db)
        if not corpus:
            raise EvaluationError("no documents are ingested; every question would score as a miss")

        run = EvaluationRun(
            name=name,
            variant=variant,
            mode=mode,
            status="pending",
            created_by=created_by,
            dataset_name=path.name,
            dataset_hash=_file_hash(path),
            config=_config_snapshot([q.id for q in questions]),
            corpus_snapshot=corpus,
            total_cases=len(questions),
        )
        db.add(run)
        db.commit()
        return run


def execute_run(
    session_factory: SessionFactory,
    run_id: uuid.UUID,
    *,
    llm_client: LLMClient | None = None,
    dataset_path: Path | None = None,
    verification_path: Path | None = None,
) -> None:
    """Runs a pending run, or resumes a failed or interrupted one. Cases that
    already succeeded are kept; errored cases are retried. Failures end up on
    the run row rather than propagating, since this runs in the background.
    """
    with session_factory() as db:
        claimed = db.execute(
            update(EvaluationRun)
            .where(EvaluationRun.id == run_id, EvaluationRun.status.in_(("pending", "failed", "interrupted")))
            .values(status="running", error=None, finished_at=None)
        ).rowcount
        db.commit()
        if not claimed:
            logger.warning("Evaluation run %s is not in a runnable state", run_id)
            return

        try:
            _execute(db, session_factory, db.get(EvaluationRun, run_id), llm_client, dataset_path, verification_path)
        except Exception as exc:  # noqa: BLE001 - must not leave the run stuck in "running"
            logger.exception("Evaluation run %s failed", run_id)
            db.rollback()
            _finish(db, db.get(EvaluationRun, run_id), "failed", _describe(exc))


def request_resume(db: Session, run_id: uuid.UUID) -> EvaluationRun | None:
    """Puts a failed or interrupted run back in the queue for execute_run.
    Returns None if there is no such run.
    """
    with _create_lock:
        run = db.get(EvaluationRun, run_id)
        if run is None:
            return None
        if run.status not in ("failed", "interrupted"):
            raise EvaluationError(f"only a failed or interrupted run can be resumed; this one is {run.status}")
        _ensure_no_active_run(db)
        run.status = "pending"
        run.error = run.summary = run.finished_at = None
        db.commit()
        return run


def mark_interrupted_runs(db: Session) -> int:
    """Call once at server start: nothing can still be running, so any run
    that says it is was cut off. Assumes a single server process.
    """
    count = db.execute(
        update(EvaluationRun)
        .where(EvaluationRun.status.in_(("pending", "running")))
        .values(status="interrupted", finished_at=_now(), error="server stopped before the run finished")
    ).rowcount
    db.commit()
    return count


def chunks_from_snapshot(retrieved: list[dict]) -> list[RetrievedChunk]:
    """Rebuilds the sources a result was produced from, without the database
    rows, which re-ingestion may have removed.
    """
    names = {field.name for field in fields(RetrievedChunk)}
    return [RetrievedChunk(**{k: v for k, v in item.items() if k in names}) for item in retrieved]


def summarize(results: list[EvaluationResult], mode: str) -> dict:
    """Aggregates stored cases. Retrieval metrics use every case whose
    retrieval succeeded; generation metrics use only cases with status "ok".
    A rate with nothing to divide by is None, never 0.
    """
    errors = sum(1 for r in results if r.status == "error")
    return {
        "cases": {"total": len(results), "ok": len(results) - errors, "error": errors},
        "retrieval": _summarize_retrieval(results),
        "generation": _summarize_generation(results) if mode == "full" else None,
    }


def _summarize_retrieval(results: list[EvaluationResult]) -> dict:
    scored = [r for r in results if r.gold_sections and r.metrics and "retrieved_keys" in r.metrics]
    # Cutoffs beyond a variant's retrieval depth were never stored.
    ks = [k for k in DEFAULT_HIT_RATE_KS if all(str(k) in r.metrics["hit_at"] for r in scored)]
    report = aggregate_hit_rate(
        [(r.metrics["retrieved_keys"], r.gold_sections, r.labels_verified) for r in scored], ks
    )

    summary = asdict(report)
    for key in ("hit_rates", "verified_hit_rates"):
        if summary[key] is not None:
            summary[key] = {str(k): v for k, v in summary[key].items()}

    for prefix, subset in (("", scored), ("verified_", [r for r in scored if r.labels_verified])):
        metrics = aggregate_retrieval_metrics(
            [(r.metrics["retrieved_keys"], r.gold_sections) for r in subset], k=METRIC_K
        )
        summary[f"{prefix}recall_at_5"] = metrics.recall_at_k if metrics else None
        summary[f"{prefix}precision_at_5"] = metrics.precision_at_k if metrics else None
        summary[f"{prefix}mrr"] = metrics.mrr if metrics else None
    return summary


def _summarize_generation(results: list[EvaluationResult]) -> dict:
    cases = [
        EvalCaseResult(
            question_id=r.question_id,
            category=r.category,
            question=r.question,
            expected_refusal=r.expected_refusal,
            refused=r.refused,
            answer=r.answer or "",
            retrieved_keys=[],
            citation_valid=r.citation_valid,
            hallucinated=(r.metrics or {}).get("hallucinated"),
        )
        for r in results
        if r.status == "ok"
    ]
    metrics = aggregate_generation_metrics(cases)
    answered = metrics.total_answers
    return {
        "evaluated": len(cases),
        "answered": answered,
        "refused": len(cases) - answered,
        "hallucination_rate": metrics.hallucination_rate if answered else None,
        "citation_correctness_rate": metrics.citation_correctness_rate if answered else None,
        "refusal_accuracy": metrics.refusal_accuracy if cases else None,
    }


def _execute(db, session_factory, run, llm_client, dataset_path, verification_path) -> None:
    path = dataset_path or DEFAULT_DATASET_PATH
    # Resuming under different inputs would blend two experiments into one.
    if _file_hash(path) != run.dataset_hash:
        raise EvaluationError("the dataset changed since this run was created; start a new run")
    if _corpus_snapshot(db) != run.corpus_snapshot:
        raise EvaluationError("the ingested documents changed since this run was created; start a new run")
    if _config_snapshot(run.config["question_ids"]) != run.config:
        raise EvaluationError("the configuration or code version changed since this run was created; start a new run")

    wanted = set(run.config["question_ids"])
    questions = [q for q in load_dataset(path) if q.id in wanted]
    verified = load_verified_ids(questions, verification_path)

    existing = db.scalars(select(EvaluationResult).where(EvaluationResult.run_id == run.id)).all()
    done = {r.question_id for r in existing if r.status == "ok"}
    for result in existing:
        if result.status != "ok":
            db.delete(result)
    run.started_at = run.started_at or _now()
    run.completed_cases = len(done)
    db.commit()

    client = None
    if run.mode == "full":
        client = llm_client or get_default_client()

    consecutive_errors = 0
    for question in questions:
        if question.id in done:
            continue
        # A separate session per case: a failed query cannot poison the one
        # that records progress.
        with session_factory() as read_db:
            result = _evaluate_case(read_db, client, run, question, question.id in verified)
        db.add(result)
        run.completed_cases += 1
        db.commit()

        consecutive_errors = consecutive_errors + 1 if result.status == "error" else 0
        if consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
            _finish(db, run, "failed", f"stopped after {consecutive_errors} errors in a row: {result.error}")
            return

    _finish(db, run, "completed", None)


def _finish(db: Session, run: EvaluationRun, status: str, error: str | None) -> None:
    results = db.scalars(select(EvaluationResult).where(EvaluationResult.run_id == run.id)).all()
    run.summary = summarize(results, run.mode)
    run.status = status
    run.error = error
    run.finished_at = _now()
    db.commit()


def _evaluate_case(
    db: Session, client: LLMClient | None, run: EvaluationRun, question: EvalQuestion, labels_verified: bool
) -> EvaluationResult:
    result = EvaluationResult(
        run_id=run.id,
        question_id=question.id,
        question=question.question,
        category=question.category,
        release=question.release,
        gold_sections=list(question.gold_sections),
        labels_verified=labels_verified,
        expected_refusal=question.expected_refusal,
        status="ok",
        retrieved=[],
    )
    try:
        chunks, retrieval_result = _retrieve(db, run.variant, question, result)
        if run.mode == "full":
            _generate(client, run.variant, question, chunks, retrieval_result, result)
    except Exception as exc:  # noqa: BLE001 - one bad case must not end the run
        logger.exception("Evaluation case %s failed", question.id)
        result.status = "error"
        result.error = _describe(exc)
    return result


def _retrieve(db: Session, variant: str, question: EvalQuestion, result: EvaluationResult):
    start = time.perf_counter()
    retrieval_result = None
    if variant == "full_system":
        retrieval_result = variants.retrieve(db, question.question, release=question.release)
        chunks = retrieval_result.chunks
        depth = settings.rerank_top_k
        result.retrieval_latency_ms = retrieval_result.retrieval_latency_ms
        result.reranking_latency_ms = retrieval_result.reranking_latency_ms
        decision = retrieval_result.evidence
        result.evidence_signals = _json_safe(
            {"sufficient": decision.sufficient, "reason": decision.reason, **asdict(decision.signals)}
        )
    else:
        if variant == "basic_rag":
            chunks, depth = variants.retrieve_basic_rag(db, question), variants.BASIC_RAG_TOP_K
        else:
            chunks, depth = variants.retrieve_hybrid_rerank(db, question), settings.rerank_top_k
        result.retrieval_latency_ms = int((time.perf_counter() - start) * 1000)

    result.retrieved = _json_safe([asdict(c) for c in chunks])

    keys = [chunk_gold_key(c.spec_number, c.section) for c in chunks]
    metrics: dict = {"retrieved_keys": keys}
    gold = question.gold_sections
    if gold:
        metrics["hit_at"] = {str(k): hit_at_k(keys, gold, k) for k in DEFAULT_HIT_RATE_KS if k <= depth}
        metrics["recall_at_5"] = recall_at_k(keys, gold, METRIC_K)
        metrics["precision_at_5"] = precision_at_k(keys, gold, METRIC_K)
        metrics["reciprocal_rank"] = reciprocal_rank(keys, gold)
    result.metrics = metrics
    return chunks, retrieval_result


def _generate(client, variant, question, chunks, retrieval_result, result: EvaluationResult) -> None:
    start = time.perf_counter()
    if variant == "full_system":
        generation = generate_answer(retrieval_result, llm_client=client)
        result.refused = generation.refused
        result.refusal_stage = generation.refusal_stage
        result.refusal_reason = generation.refusal_reason
        result.draft_answer = generation.draft_answer
        result.answer = generation.answer
        result.llm_latency_ms = generation.llm_latency_ms
        if generation.grounding_errored:
            _judge_failed(result)
            return
        if generation.refusal_stage == "grounding":
            result.grounding_verdict = "fail"
        elif not generation.refused:
            result.grounding_verdict = "pass"
    else:
        output = variants.answer_without_guardrails(client, question, chunks)
        result.refused = output.refused
        result.refusal_stage = "model" if output.refused else None
        result.draft_answer = result.answer = output.answer
        result.llm_latency_ms = int((time.perf_counter() - start) * 1000)

    cited = set(extract_cited_ids(result.draft_answer or ""))
    result.retrieved = [{**c, "cited": c["source_id"] in cited} for c in result.retrieved]
    if result.refused:
        return

    result.citation_valid = citation_correct(result.answer, chunks)
    # Judged afresh for every variant, as runner.py does, so the full system
    # is not scored by the same verdict that let its answer through.
    verdict = check_grounding(client, result.answer, chunks)
    if verdict.errored:
        _judge_failed(result)
        return
    if variant != "full_system":
        result.grounding_verdict = verdict.verdict
    result.metrics = {
        **result.metrics,
        "hallucinated": verdict.verdict != "pass",
        "unsupported_claims": verdict.unsupported_claims,
    }


def _judge_failed(result: EvaluationResult) -> None:
    result.status = "error"
    result.error = "grounding validator failed to return a verdict"
    result.grounding_verdict = "error"


def _ensure_no_active_run(db: Session) -> None:
    active = db.scalar(select(EvaluationRun.id).where(EvaluationRun.status.in_(("pending", "running"))).limit(1))
    if active:
        raise RunAlreadyActive(f"evaluation run {active} is still in progress")


def _corpus_snapshot(db: Session) -> list[dict]:
    documents = db.scalars(
        select(Document).order_by(Document.spec_number, Document.release, Document.document_hash)
    ).all()
    return [
        {"spec_number": d.spec_number, "release": d.release, "version": d.version, "document_hash": d.document_hash}
        for d in documents
    ]


def _config_snapshot(question_ids: list[str]) -> dict:
    keys = (
        "gemini_model", "embedding_model", "reranker_model", "dense_top_k", "sparse_top_k", "rrf_k",
        "fusion_pool_size", "rerank_top_k", "evidence_min_rerank_score", "evidence_min_margin",
        "evidence_min_supporting_chunks", "evidence_definitional_score_bonus", "chunk_min_tokens",
        "chunk_max_tokens", "chunk_overlap_tokens",
    )  # fmt: skip
    prompts = SYSTEM_PROMPT_TEMPLATE + GROUNDING_PROMPT_TEMPLATE
    return {
        **{key: getattr(settings, key) for key in keys},
        "prompt_hash": hashlib.sha256(prompts.encode("utf-8")).hexdigest(),
        "git_commit": _git("rev-parse", "HEAD"),
        "git_dirty": bool(_git("status", "--porcelain", "--untracked-files=no", "--", "backend")),
        "question_ids": question_ids,
    }


def _git(*args: str) -> str | None:
    try:
        return subprocess.run(
            ["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, check=True, timeout=10
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def _file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _json_safe(value):
    """JSONB rejects Infinity and NaN, which the evidence signals produce for
    empty or single-chunk results."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    return value


def _describe(exc: Exception) -> str:
    return f"{type(exc).__name__}: {exc}"[:MAX_ERROR_CHARS]


def _now() -> datetime:
    return datetime.now(UTC)
