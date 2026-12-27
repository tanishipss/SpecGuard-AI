"""The evaluation run API on SQLite, with retrieval faked. Background tasks
run to completion inside TestClient, so a created run is finished by the time
the next request is made.
"""

import uuid

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend import main
from backend.api import eval as eval_api
from backend.api.eval_runs import get_judge_factory, get_session_factory
from backend.auth import get_current_user
from backend.db import Base, get_db
from backend.evaluation import service, variants
from backend.evaluation.dataset import load_dataset
from backend.models import Document, EvaluationRun, User
from backend.rate_limit import limiter
from backend.retrieval.schemas import RetrievedChunk

RUNS = "/api/v1/eval/runs"
OLD_TABLES = ("users", "documents")
NEW_TABLES = ("evaluation_runs", "evaluation_results", "claim_checks")


def make_engine(tables):
    engine = sa.create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine, tables=[Base.metadata.tables[name] for name in tables])
    return engine


@pytest.fixture
def setup(monkeypatch):
    """Returns build(tables) -> (client, session factory)."""
    monkeypatch.setattr(limiter, "enabled", False)
    chunk = RetrievedChunk(
        "c1", "d1", "23.501", "Rel-17", "6.2.1", None, "AMF", 3, 4, "AMF text", None, source_id="SRC-001"
    )
    monkeypatch.setattr(variants, "retrieve_hybrid_rerank", lambda db, q: [chunk])
    engines = []

    def build(tables=(*OLD_TABLES, *NEW_TABLES), signed_in=True):
        engine = make_engine(tables)
        engines.append(engine)
        factory = sessionmaker(bind=engine, autoflush=False)
        with factory() as db:
            user = User(id=uuid.uuid4(), email="reviewer@example.com", hashed_password="x")
            db.add(user)
            db.add(Document(spec_number="23.501", title="t", release="Rel-17", version="17",
                            source_file="f.pdf", document_hash="h" * 64))  # fmt: skip
            db.commit()
            user_id = user.id

        def override_db():
            with factory() as db:
                yield db

        main.app.dependency_overrides[get_db] = override_db
        main.app.dependency_overrides[get_session_factory] = lambda: factory
        if signed_in:
            main.app.dependency_overrides[get_current_user] = lambda: User(id=user_id)
        return TestClient(main.app), factory

    yield build
    main.app.dependency_overrides.clear()
    for engine in engines:
        engine.dispose()


def create(client, **overrides):
    body = {"name": "baseline", "variant": "hybrid_rerank", "question_ids": ["q001", "q002"], **overrides}
    return client.post(RUNS, json=body)


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/api/v1/eval/dataset"),
        ("get", RUNS),
        ("post", RUNS),
        ("get", f"{RUNS}/{uuid.uuid4()}"),
        ("get", f"{RUNS}/{uuid.uuid4()}/results/{uuid.uuid4()}"),
        ("post", f"{RUNS}/{uuid.uuid4()}/resume"),
        ("post", f"{RUNS}/{uuid.uuid4()}/results/{uuid.uuid4()}/claims"),
    ],
)
def test_routes_require_sign_in(setup, method, path):
    client, _ = setup(signed_in=False)

    assert getattr(client, method)(path).status_code == 401


def test_dataset_summary_reports_labeled_and_verified_counts(setup):
    client, _ = setup()

    body = client.get("/api/v1/eval/dataset").json()

    questions = load_dataset()
    assert body["total_questions"] == len(questions)
    assert body["labeled_questions"] == sum(1 for q in questions if q.gold_sections)
    assert body["verified_questions"] <= body["labeled_questions"]


def test_create_list_and_read_a_run(setup):
    client, _ = setup()

    created = create(client)
    assert created.status_code == 202
    assert created.json()["mode"] == "retrieval_only"
    run_id = created.json()["id"]

    assert [r["id"] for r in client.get(RUNS).json()] == [run_id]

    run = client.get(f"{RUNS}/{run_id}").json()
    assert (run["status"], run["completed_cases"], run["total_cases"]) == ("completed", 2, 2)
    assert run["summary"]["retrieval"]["provisional"] is True
    assert run["config"]["question_ids"] == ["q001", "q002"]
    assert [c["question_id"] for c in run["results"]] == ["q001", "q002"]
    assert "retrieved" not in run["results"][0]

    case = client.get(f"{RUNS}/{run_id}/results/{run['results'][0]['id']}").json()
    assert case["retrieved"][0]["content"] == "AMF text"
    assert case["retrieved"][0]["page_start"] == 3


@pytest.mark.parametrize(
    ("overrides", "status"),
    [({"variant": "x"}, 422), ({"mode": "x"}, 422), ({"name": "   "}, 422), ({"question_ids": ["nope"]}, 400)],
)
def test_bad_requests_create_nothing(setup, overrides, status):
    client, _ = setup()

    assert create(client, **overrides).status_code == status
    assert client.get(RUNS).json() == []


def test_unknown_ids_are_404(setup):
    client, _ = setup()
    run_id = create(client).json()["id"]
    case_id = client.get(f"{RUNS}/{run_id}").json()["results"][0]["id"]

    assert client.get(f"{RUNS}/{uuid.uuid4()}").status_code == 404
    assert client.get(f"{RUNS}/{run_id}/results/{uuid.uuid4()}").status_code == 404
    assert client.get(f"{RUNS}/{uuid.uuid4()}/results/{case_id}").status_code == 404
    assert client.post(f"{RUNS}/{uuid.uuid4()}/resume").status_code == 404


def test_active_run_blocks_another_and_startup_frees_it_for_resume(setup, monkeypatch):
    client, factory = setup()
    run_id = create(client).json()["id"]
    with factory() as db:
        db.execute(sa.update(EvaluationRun).values(status="running", summary=None))
        db.commit()

    assert create(client).status_code == 409
    assert client.post(f"{RUNS}/{run_id}/resume").status_code == 409
    assert client.get(f"{RUNS}/{run_id}").json()["summary"], "live totals while running"

    monkeypatch.setattr(main, "SessionLocal", factory)
    with client:  # entering the context runs the startup hook
        pass
    assert client.get(f"{RUNS}/{run_id}").json()["status"] == "interrupted"

    assert client.post(f"{RUNS}/{run_id}/resume").status_code == 202
    assert client.get(f"{RUNS}/{run_id}").json()["status"] == "completed"
    assert client.post(f"{RUNS}/{run_id}/resume").status_code == 409


def test_without_the_migration_the_app_starts_and_explains_itself(setup, monkeypatch):
    client, factory = setup(tables=OLD_TABLES)
    monkeypatch.setattr(main, "SessionLocal", factory)

    with client:
        response = client.get(RUNS)
        assert client.get("/health").status_code == 200

    assert response.status_code == 503
    assert "alembic upgrade head" in response.json()["detail"]


def test_existing_eval_routes_are_still_registered():
    paths = main.app.openapi()["paths"]

    assert {"/api/v1/eval/run", "/api/v1/eval/ablation", RUNS} <= set(paths)


class FakeModel:
    """Stands in for Gemini as both generator and claim judge."""

    def __init__(self):
        self.claim_calls = 0
        self.broken = False

    def generate(self, system_prompt, question):
        return "The AMF has AMF text [SRC-001]."

    def generate_json(self, prompt):
        if "CLAIMS:" not in prompt:
            return {"verdict": "pass", "unsupported_claims": []}
        self.claim_calls += 1
        if self.broken:
            raise RuntimeError("429")
        return {"claims": [{"position": 0, "verdict": "supported", "supporting_source_ids": ["SRC-001"],
                            "evidence_quote": "AMF text", "rationale": "stated"}]}  # fmt: skip


def test_claims_are_judged_once_stored_and_returned_with_the_case(setup, monkeypatch):
    model = FakeModel()
    client, _ = setup()
    monkeypatch.setattr(service, "get_default_client", lambda: model)
    main.app.dependency_overrides[get_judge_factory] = lambda: lambda: model
    run_id = create(client, mode="full", question_ids=["q001"]).json()["id"]
    case_id = client.get(f"{RUNS}/{run_id}").json()["results"][0]["id"]
    case_url = f"{RUNS}/{run_id}/results/{case_id}"

    model.broken = True
    assert client.post(f"{case_url}/claims").status_code == 502
    assert client.get(case_url).json()["claims"] == []

    model.broken = False
    first = client.post(f"{case_url}/claims")
    second = client.post(f"{case_url}/claims")

    assert first.status_code == 200
    assert first.json() == second.json() == client.get(case_url).json()["claims"]
    assert model.claim_calls == 2  # the failed attempt and one success
    assert first.json()[0]["citation_status"] == "valid"
    assert first.json()[0]["quote_verified"] is True


def test_retrieval_only_results_have_no_claims_to_check(setup):
    client, _ = setup()
    run_id = create(client).json()["id"]
    case_id = client.get(f"{RUNS}/{run_id}").json()["results"][0]["id"]

    assert client.post(f"{RUNS}/{run_id}/results/{case_id}/claims").status_code == 400


def test_the_legacy_eval_endpoint_no_longer_writes_the_tracked_results():
    assert eval_api.RESULTS_PATH.parent.name == "data"
