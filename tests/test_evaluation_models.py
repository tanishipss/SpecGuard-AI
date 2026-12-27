"""Persistence and migration tests for the evaluation tables, on SQLite.

SQLite does not prove the Postgres DDL runs; that still needs a real server.
"""

import importlib.util
import uuid
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.db import Base
from backend.models import ClaimCheck, EvaluationResult, EvaluationRun, User

MIGRATION_PATH = (
    Path(__file__).resolve().parents[1] / "backend" / "alembic" / "versions" / "0005_evaluation_workbench.py"
)
NEW_TABLES = ("evaluation_runs", "evaluation_results", "claim_checks")


def load_migration():
    spec = importlib.util.spec_from_file_location("migration_0005", MIGRATION_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_migration(connection, direction: str) -> None:
    with Operations.context(MigrationContext.configure(connection)):
        getattr(load_migration(), direction)()


@pytest.fixture
def engine():
    """A SQLite database holding `users` plus whatever migration 0005 builds,
    so these tests run against the migrated schema, not the models' DDL."""
    engine = sa.create_engine("sqlite://")

    @sa.event.listens_for(engine, "connect")
    def enable_foreign_keys(dbapi_connection, _record):
        dbapi_connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine, tables=[User.__table__])
    with engine.begin() as connection:
        run_migration(connection, "upgrade")
    yield engine
    engine.dispose()


def make_run(**overrides) -> EvaluationRun:
    values = {
        "name": "baseline",
        "variant": "full_system",
        "mode": "retrieval_only",
        "dataset_name": "dataset.json",
        "dataset_hash": "0" * 64,
    }
    return EvaluationRun(**{**values, **overrides})


def make_result(**overrides) -> EvaluationResult:
    values = {
        "question_id": "q001",
        "question": "What is the AMF?",
        "category": "factual",
        "expected_refusal": False,
        "status": "ok",
    }
    return EvaluationResult(**{**values, **overrides})


def make_claim(**overrides) -> ClaimCheck:
    values = {
        "position": 0,
        "claim_text": "The AMF handles registration.",
        "citation_status": "valid",
        "verdict": "supported",
        "judge_model": "fake",
    }
    return ClaimCheck(**{**values, **overrides})


def count(session: Session, model) -> int:
    return session.scalar(sa.select(sa.func.count()).select_from(model))


def test_run_with_results_and_claims_round_trips(engine):
    run = make_run(config={"rerank_top_k": 8}, corpus_snapshot=[{"spec_number": "23.501"}])
    result = make_result(gold_sections=["23.501#6.2.1"], retrieved=[{"source_id": "SRC-001", "page_start": 4}])
    result.claims = [make_claim(position=1), make_claim(position=0, cited_source_ids=["SRC-001"])]
    run.results = [result]

    with Session(engine) as session:
        session.add(run)
        session.commit()
        run_id = run.id

    with Session(engine) as session:
        stored = session.get(EvaluationRun, run_id)
        assert stored.status == "pending"
        assert (stored.total_cases, stored.completed_cases) == (0, 0)
        assert stored.created_at is not None
        assert stored.config == {"rerank_top_k": 8}
        assert stored.results[0].retrieved[0]["page_start"] == 4
        assert stored.results[0].labels_verified is False
        assert stored.results[0].refused is None
        assert [c.position for c in stored.results[0].claims] == [0, 1]


@pytest.mark.parametrize("delete_with", ["orm", "database"])
def test_deleting_a_run_removes_its_results_and_claims(engine, delete_with):
    run = make_run(results=[make_result(claims=[make_claim()])])
    with Session(engine) as session:
        session.add(run)
        session.commit()

        if delete_with == "orm":
            session.delete(run)
        else:
            session.execute(sa.delete(EvaluationRun))
        session.commit()

        assert count(session, EvaluationResult) == 0
        assert count(session, ClaimCheck) == 0


def test_deleting_the_user_keeps_the_run(engine):
    with Session(engine) as session:
        user = User(email="reviewer@example.com", hashed_password="x")
        session.add(user)
        session.flush()
        run = make_run(created_by=user.id)
        session.add(run)
        session.commit()

        session.execute(sa.delete(User))
        session.commit()
        session.refresh(run)

        assert run.created_by is None


@pytest.mark.parametrize(
    "build",
    [
        lambda: make_run(mode="everything"),
        lambda: make_run(status="done"),
        lambda: make_run(results=[make_result(status="skipped")]),
        lambda: make_run(results=[make_result(refusal_stage="other")]),
        lambda: make_run(results=[make_result(grounding_verdict="maybe")]),
        lambda: make_run(results=[make_result(claims=[make_claim(verdict="true")])]),
        lambda: make_run(results=[make_result(claims=[make_claim(citation_status="ok")])]),
        lambda: make_run(results=[make_result(), make_result()]),
        lambda: make_run(results=[make_result(claims=[make_claim(), make_claim()])]),
        lambda: make_run(created_by=uuid.uuid4()),
    ],
    ids=[
        "mode",
        "run-status",
        "result-status",
        "refusal-stage",
        "grounding-verdict",
        "claim-verdict",
        "citation-status",
        "duplicate-question",
        "duplicate-claim-position",
        "unknown-user",
    ],
)
def test_invalid_rows_are_rejected(engine, build):
    with Session(engine) as session:
        session.add(build())
        with pytest.raises(IntegrityError):
            session.commit()


def test_migration_matches_the_models(engine):
    def only_new_tables(obj, name, type_, reflected, compare_to):
        return type_ != "table" or name in NEW_TABLES

    with engine.connect() as connection:
        context = MigrationContext.configure(
            connection, opts={"include_object": only_new_tables, "compare_type": True}
        )
        assert compare_metadata(context, Base.metadata) == []


def test_migration_downgrade_removes_only_the_new_tables(engine):
    with engine.begin() as connection:
        run_migration(connection, "downgrade")

    assert sa.inspect(engine).get_table_names() == ["users"]

    with engine.begin() as connection:
        run_migration(connection, "upgrade")

    assert set(sa.inspect(engine).get_table_names()) == {"users", *NEW_TABLES}


def test_migration_follows_the_previous_head():
    migration = load_migration()

    assert (migration.revision, migration.down_revision) == ("0005", "0004")
