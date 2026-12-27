"""The persistent run service on SQLite, with retrieval and the LLM faked."""

import json

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.db import Base
from backend.evaluation import benchmark, service, variants
from backend.generation.prompts import REFUSAL_TEXT
from backend.models import Document, EvaluationResult, EvaluationRun, User
from backend.retrieval.schemas import (
    EvidenceDecision,
    EvidenceSignals,
    ReleaseConflict,
    RetrievalResult,
    RetrievedChunk,
)

GOLD = "23.501#6.2.1"


def make_chunks(*sections: str) -> list[RetrievedChunk]:
    return [
        RetrievedChunk(
            chunk_id=f"c{i}",
            document_id="d1",
            spec_number="23.501",
            release="Rel-17",
            section=section,
            subsection=None,
            section_title="Title",
            page_start=10 + i,
            page_end=11 + i,
            content=f"text of {section}",
            parent_context=None,
            rerank_score=5.0 - i,
            source_id=f"SRC-{i:03d}",
        )
        for i, section in enumerate(sections, start=1)
    ]


def make_retrieval(query: str, sufficient: bool = True, margin: float = 1.0) -> RetrievalResult:
    signals = EvidenceSignals(5.0, margin, 2, True, "definitional")
    return RetrievalResult(
        query=query,
        chunks=make_chunks("5.1", "6.2.1"),
        evidence=EvidenceDecision(sufficient, signals, "evidence sufficient" if sufficient else "too weak"),
        release_conflict=ReleaseConflict(False, {}),
        dense_candidate_count=2,
        sparse_candidate_count=2,
        fused_candidate_count=2,
    )


class FakeClient:
    def __init__(self, answer="The AMF registers UEs [SRC-002].", verdicts=None, generate_error=None):
        self.answer = answer
        self.verdicts = list(verdicts or [])
        self.generate_error = generate_error
        self.calls = 0

    def generate(self, system_prompt, question):
        self.calls += 1
        if self.generate_error:
            raise self.generate_error
        return self.answer

    def generate_json(self, prompt):
        self.calls += 1
        verdict = self.verdicts.pop(0) if self.verdicts else "pass"
        if isinstance(verdict, Exception):
            raise verdict
        return {"verdict": verdict, "unsupported_claims": [] if verdict == "pass" else ["made up"]}


@pytest.fixture
def sessions():
    engine = sa.create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    tables = [m.__table__ for m in (User, Document, EvaluationRun, EvaluationResult)]
    Base.metadata.create_all(engine, tables=[*tables, Base.metadata.tables["claim_checks"]])
    factory = sessionmaker(bind=engine, autoflush=False)
    with factory() as db:
        db.add(Document(spec_number="23.501", title="t", release="Rel-17", version="17.15.0",
                        source_file="f.pdf", document_hash="h" * 64))  # fmt: skip
        db.commit()
    yield factory
    engine.dispose()


def question(qid, gold=(GOLD,), expected_refusal=False):
    return {"id": qid, "category": "factual", "question": f"What is {qid}?", "release": "Rel-17",
            "expected_refusal": expected_refusal, "gold_sections": list(gold)}  # fmt: skip


@pytest.fixture
def dataset(tmp_path):
    path = tmp_path / "dataset.json"
    path.write_text(json.dumps({"questions": [question("q1"), question("q2"), question("q3", gold=())]}))
    return path


@pytest.fixture(autouse=True)
def fake_retrieval(monkeypatch):
    monkeypatch.setattr(variants, "retrieve", lambda db, query, release=None: make_retrieval(query))
    monkeypatch.setattr(variants, "retrieve_basic_rag", lambda db, q: make_chunks("5.1", "6.2.1"))
    monkeypatch.setattr(variants, "retrieve_hybrid_rerank", lambda db, q: make_chunks("6.2.1", "5.1"))


def start(sessions, dataset, client=None, verification=None, **kwargs):
    with sessions() as db:
        run_id = service.create_run(db, name="run", dataset_path=dataset, **kwargs).id
    execute(sessions, run_id, dataset, client, verification)
    return run_id


def execute(sessions, run_id, dataset, client=None, verification=None):
    service.execute_run(
        sessions,
        run_id,
        llm_client=client,
        dataset_path=dataset,
        verification_path=verification or dataset.parent / "absent.json",
    )


def load(sessions, run_id):
    with sessions() as db:
        run = db.get(EvaluationRun, run_id)
        results = db.scalars(
            sa.select(EvaluationResult).where(EvaluationResult.run_id == run_id).order_by(EvaluationResult.question_id)
        ).all()
        return run, results


def test_retrieval_only_run_persists_cases_and_never_calls_the_llm(sessions, dataset, monkeypatch):
    def no_llm():
        raise AssertionError("retrieval-only must not build an LLM client")

    monkeypatch.setattr(service, "get_default_client", no_llm)
    run, results = load(sessions, start(sessions, dataset))

    assert (run.status, run.completed_cases, run.total_cases) == ("completed", 3, 3)
    assert run.started_at and run.finished_at
    assert run.corpus_snapshot[0]["document_hash"] == "h" * 64
    assert [r.question_id for r in results] == ["q1", "q2", "q3"]
    assert results[0].retrieved[1]["page_start"] == 12
    assert results[0].metrics["hit_at"] == {"1": False, "3": True, "5": True, "8": True}
    assert "hit_at" not in results[2].metrics
    assert results[0].refused is None
    assert run.summary["generation"] is None

    retrieval = run.summary["retrieval"]
    assert retrieval["labeled_question_count"] == 2
    assert retrieval["hit_rates"] == {"1": 0.0, "3": 1.0, "5": 1.0, "8": 1.0}
    assert retrieval["mrr"] == 0.5
    assert retrieval["provisional"] is True
    assert retrieval["verified_hit_rates"] is None
    assert retrieval["verified_recall_at_5"] is None


def test_verified_labels_are_recorded_and_reported_separately(sessions, dataset, tmp_path):
    record = tmp_path / "verified.json"
    entry = {"gold_sections": [GOLD], "verified_by": "reviewer", "verified_on": "2026-12-27"}
    record.write_text(json.dumps({"verified": {"q1": entry}}))

    run, results = load(sessions, start(sessions, dataset, verification=record))

    assert [r.labels_verified for r in results] == [True, False, False]
    assert run.summary["retrieval"]["verified_question_count"] == 1
    assert run.summary["retrieval"]["verified_recall_at_5"] == 1.0


def test_basic_rag_does_not_report_hit_rate_beyond_its_depth(sessions, dataset):
    run, _ = load(sessions, start(sessions, dataset, variant="basic_rag"))

    assert list(run.summary["retrieval"]["hit_rates"]) == ["1", "3", "5"]


def test_non_finite_evidence_signals_are_stored_as_null(sessions, dataset, monkeypatch):
    monkeypatch.setattr(
        variants, "retrieve", lambda db, query, release=None: make_retrieval(query, margin=float("inf"))
    )
    _, results = load(sessions, start(sessions, dataset))

    assert results[0].evidence_signals["score_margin"] is None


def test_full_run_records_answers_citations_and_generation_metrics(sessions, dataset):
    run, results = load(sessions, start(sessions, dataset, FakeClient(), mode="full"))

    assert [(r.refused, r.citation_valid, r.grounding_verdict) for r in results] == [(False, True, "pass")] * 3
    assert [c["cited"] for c in results[0].retrieved] == [False, True]
    assert run.summary["generation"] == {
        "evaluated": 3, "answered": 3, "refused": 0, "hallucination_rate": 0.0,
        "citation_correctness_rate": 1.0, "refusal_accuracy": 1.0,
    }  # fmt: skip


def test_grounding_refusal_keeps_the_rejected_draft(sessions, dataset):
    client = FakeClient(verdicts=["fail"])
    _, results = load(sessions, start(sessions, dataset, client, mode="full", question_ids=["q1"]))

    assert (results[0].refused, results[0].refusal_stage) == (True, "grounding")
    assert results[0].draft_answer == client.answer
    assert results[0].answer != client.answer
    assert results[0].grounding_verdict == "fail"


@pytest.mark.parametrize(("variant", "verdicts"), [
    ("full_system", [RuntimeError("429")]),
    ("full_system", ["pass", RuntimeError("429")]),
    ("basic_rag", [RuntimeError("429")]),
])  # fmt: skip
def test_judge_failure_is_an_error_not_a_hallucination(sessions, dataset, variant, verdicts):
    client = FakeClient(verdicts=verdicts)
    run, results = load(
        sessions, start(sessions, dataset, client, mode="full", variant=variant, question_ids=["q1"])
    )

    assert (results[0].status, results[0].grounding_verdict) == ("error", "error")
    assert run.summary["generation"]["evaluated"] == 0
    assert run.summary["generation"]["hallucination_rate"] is None
    assert run.summary["retrieval"]["labeled_question_count"] == 1


def test_model_refusal_is_scored_against_expectation(sessions, dataset):
    client = FakeClient(answer=REFUSAL_TEXT)
    run, results = load(sessions, start(sessions, dataset, client, mode="full", variant="hybrid_rerank"))

    assert results[0].refusal_stage == "model"
    assert run.summary["generation"]["refusal_accuracy"] == 0.0
    assert run.summary["generation"]["citation_correctness_rate"] is None


def test_repeated_errors_stop_the_run_and_resume_retries_only_what_failed(sessions, dataset):
    run_id = start(sessions, dataset, FakeClient(generate_error=RuntimeError("no key")), mode="full")
    run, results = load(sessions, run_id)

    assert run.status == "failed"
    assert "no key" in run.error
    assert [r.status for r in results] == ["error"] * 3
    assert results[0].retrieved, "retrieval output survives a generation failure"

    client = FakeClient()
    execute(sessions, run_id, dataset, client)
    run, results = load(sessions, run_id)

    assert (run.status, run.error, run.completed_cases) == ("completed", None, 3)
    assert [r.status for r in results] == ["ok"] * 3

    calls = client.calls
    execute(sessions, run_id, dataset, client)
    assert client.calls == calls, "a completed run is not run again"


def test_resume_refuses_if_the_dataset_changed(sessions, dataset):
    with sessions() as db:
        run_id = service.create_run(db, name="run", dataset_path=dataset).id
    dataset.write_text(json.dumps({"questions": [question("q1")]}))

    execute(sessions, run_id, dataset)
    run, results = load(sessions, run_id)

    assert run.status == "failed"
    assert "dataset changed" in run.error
    assert results == []


def test_only_one_run_may_be_active_until_it_is_marked_interrupted(sessions, dataset):
    with sessions() as db:
        first = service.create_run(db, name="a", dataset_path=dataset)
        with pytest.raises(service.RunAlreadyActive):
            service.create_run(db, name="b", dataset_path=dataset)

        assert service.mark_interrupted_runs(db) == 1
        db.refresh(first)
        assert first.status == "interrupted"
        service.create_run(db, name="b", dataset_path=dataset)


@pytest.mark.parametrize("kwargs", [{"variant": "x"}, {"mode": "x"}, {"question_ids": ["nope"]}, {"question_ids": []}])
def test_invalid_requests_create_nothing(sessions, dataset, kwargs):
    with sessions() as db:
        with pytest.raises(service.EvaluationError):
            service.create_run(db, name="run", dataset_path=dataset, **kwargs)
        assert db.scalar(sa.select(sa.func.count()).select_from(EvaluationRun)) == 0


def test_empty_corpus_is_refused(sessions, dataset):
    with sessions() as db:
        db.execute(sa.delete(Document))
        db.commit()
        with pytest.raises(service.EvaluationError, match="no documents"):
            service.create_run(db, name="run", dataset_path=dataset)


def test_benchmark_writes_a_new_provisional_report_each_time(sessions, dataset, tmp_path):
    options = {"variant_names": ["basic_rag", "hybrid_rerank"], "repeat": 2,
               "output_dir": tmp_path / "out", "dataset_path": dataset}  # fmt: skip

    first, report = benchmark.run_benchmark(sessions, **options)
    second, _ = benchmark.run_benchmark(sessions, **options)

    assert first != second and first.exists() and second.exists()
    assert json.loads(first.read_text(encoding="utf-8")) == report
    assert report["authoritative"] is False
    assert [r["status"] for r in report["runs"]] == ["completed"] * 4
    assert report["reproducibility"]["basic_rag"]["retrieval_identical"] is True


def test_benchmark_flags_retrieval_that_differs_between_repeats(sessions, dataset, tmp_path, monkeypatch):
    orders = iter([("5.1",), ("6.2.1",)])
    monkeypatch.setattr(variants, "retrieve_basic_rag", lambda db, q: _numbered(next(orders)))

    _, report = benchmark.run_benchmark(
        sessions, variant_names=["basic_rag"], repeat=2, limit=1, output_dir=tmp_path, dataset_path=dataset
    )

    assert report["reproducibility"]["basic_rag"]["differing_question_ids"] == ["q1"]


def _numbered(sections):
    chunks = make_chunks(*sections)
    for chunk in chunks:
        chunk.chunk_id = chunk.section
    return chunks
