"""add evaluation workbench tables: runs, results, claim checks

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-27

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _json() -> sa.types.TypeEngine:
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def _created_at() -> sa.Column:
    return sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "evaluation_runs",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("created_by", sa.Uuid, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("variant", sa.String(32), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("dataset_name", sa.String(128), nullable=False),
        sa.Column("dataset_hash", sa.String(64), nullable=False),
        sa.Column("config", _json(), nullable=False),
        sa.Column("corpus_snapshot", _json(), nullable=False),
        sa.Column("total_cases", sa.Integer, nullable=False),
        sa.Column("completed_cases", sa.Integer, nullable=False),
        sa.Column("summary", _json(), nullable=True),
        sa.Column("error", sa.Text, nullable=True),
        _created_at(),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("mode IN ('retrieval_only', 'full')", name="ck_evaluation_runs_mode"),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'failed', 'interrupted')",
            name="ck_evaluation_runs_status",
        ),
    )
    op.create_index("ix_evaluation_runs_created_at", "evaluation_runs", ["created_at"])

    op.create_table(
        "evaluation_results",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("run_id", sa.Uuid, sa.ForeignKey("evaluation_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("question_id", sa.String(16), nullable=False),
        sa.Column("question", sa.Text, nullable=False),
        sa.Column("category", sa.String(32), nullable=False),
        sa.Column("release", sa.String(16), nullable=True),
        sa.Column("gold_sections", _json(), nullable=False),
        sa.Column("labels_verified", sa.Boolean, nullable=False),
        sa.Column("expected_refusal", sa.Boolean, nullable=False),
        sa.Column("status", sa.String(8), nullable=False),
        sa.Column("error", sa.Text, nullable=True),
        sa.Column("refused", sa.Boolean, nullable=True),
        sa.Column("refusal_stage", sa.String(16), nullable=True),
        sa.Column("refusal_reason", sa.Text, nullable=True),
        sa.Column("draft_answer", sa.Text, nullable=True),
        sa.Column("answer", sa.Text, nullable=True),
        sa.Column("citation_valid", sa.Boolean, nullable=True),
        sa.Column("grounding_verdict", sa.String(8), nullable=True),
        sa.Column("retrieved", _json(), nullable=False),
        sa.Column("evidence_signals", _json(), nullable=True),
        sa.Column("metrics", _json(), nullable=True),
        sa.Column("retrieval_latency_ms", sa.Integer, nullable=True),
        sa.Column("reranking_latency_ms", sa.Integer, nullable=True),
        sa.Column("llm_latency_ms", sa.Integer, nullable=True),
        _created_at(),
        sa.UniqueConstraint("run_id", "question_id", name="uq_evaluation_results_run_question"),
        sa.CheckConstraint("status IN ('ok', 'error')", name="ck_evaluation_results_status"),
        sa.CheckConstraint(
            "refusal_stage IN ('evidence_gate', 'model', 'citation', 'grounding')",
            name="ck_evaluation_results_refusal_stage",
        ),
        sa.CheckConstraint(
            "grounding_verdict IN ('pass', 'fail', 'error')", name="ck_evaluation_results_grounding_verdict"
        ),
    )

    op.create_table(
        "claim_checks",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("result_id", sa.Uuid, sa.ForeignKey("evaluation_results.id", ondelete="CASCADE"), nullable=False),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("claim_text", sa.Text, nullable=False),
        sa.Column("cited_source_ids", _json(), nullable=False),
        sa.Column("citation_status", sa.String(16), nullable=False),
        sa.Column("verdict", sa.String(16), nullable=False),
        sa.Column("supporting_source_ids", _json(), nullable=False),
        sa.Column("evidence_quote", sa.Text, nullable=True),
        sa.Column("quote_verified", sa.Boolean, nullable=True),
        sa.Column("rationale", sa.Text, nullable=True),
        sa.Column("judge_model", sa.String(64), nullable=False),
        _created_at(),
        sa.UniqueConstraint("result_id", "position", name="uq_claim_checks_result_position"),
        sa.CheckConstraint(
            "citation_status IN ('valid', 'unknown_id', 'uncited')", name="ck_claim_checks_citation_status"
        ),
        sa.CheckConstraint(
            "verdict IN ('supported', 'partial', 'unsupported', 'error')", name="ck_claim_checks_verdict"
        ),
    )


def downgrade() -> None:
    op.drop_table("claim_checks")
    op.drop_table("evaluation_results")
    op.drop_index("ix_evaluation_runs_created_at", table_name="evaluation_runs")
    op.drop_table("evaluation_runs")
