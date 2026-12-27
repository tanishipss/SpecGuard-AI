import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    ARRAY,
    JSON,
    CheckConstraint,
    Computed,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.config import settings
from backend.db import Base

# JSONB on Postgres, plain JSON elsewhere so the evaluation tables can be
# exercised on SQLite in tests.
PortableJSON = JSON().with_variant(JSONB(), "postgresql")


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    spec_number: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    release: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    source_file: Mapped[str] = mapped_column(Text, nullable=False)
    document_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    ingested_at: Mapped[datetime] = mapped_column(server_default=func.now())

    chunks: Mapped[list["Chunk"]] = relationship(back_populates="document", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_documents_spec_release", "spec_number", "release"),
    )


class Chunk(Base):
    __tablename__ = "chunks"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)

    section: Mapped[str] = mapped_column(String(64), nullable=False)
    subsection: Mapped[str | None] = mapped_column(String(64), nullable=True)
    section_title: Mapped[str] = mapped_column(Text, nullable=False)

    page_start: Mapped[int] = mapped_column(Integer, nullable=False)
    page_end: Mapped[int] = mapped_column(Integer, nullable=False)

    content: Mapped[str] = mapped_column(Text, nullable=False)
    parent_context: Mapped[str | None] = mapped_column(Text, nullable=True)

    tsv: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('english', content)", persisted=True),
    )
    embedding: Mapped[list[float] | None] = mapped_column(Vector(settings.embedding_dim), nullable=True)
    embedding_model_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False)

    document: Mapped["Document"] = relationship(back_populates="chunks")

    __table_args__ = (
        Index("ix_chunks_tsv", "tsv", postgresql_using="gin"),
        Index(
            "ix_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        Index("ix_chunks_document_section", "document_id", "section"),
    )


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    # User-provided display identity — deliberately separate from email.
    # Nullable for accounts created before this field existed; the frontend
    # prompts a one-time "complete your profile" flow for those instead of
    # ever deriving a name from the email address.
    full_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Query(Base):
    __tablename__ = "queries"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    # evaluation/dataset.json question id (e.g. "q001"), set only when this
    # query was seeded by evaluation/seed_eval_queries.py rather than typed
    # by a real user — lets eval code join back to ground_truth by id
    # instead of matching on question text. Null for real product traffic.
    dataset_question_id: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    retrieved_chunk_ids: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False, default=list)
    rerank_scores: Mapped[list[float]] = mapped_column(ARRAY(Float), nullable=False, default=list)
    evidence_sufficient: Mapped[bool] = mapped_column(nullable=False)
    generated_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    citations: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    grounding_verdict: Mapped[str | None] = mapped_column(String(16), nullable=True)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class EvaluationRun(Base):
    """One execution of the evaluation set against one pipeline variant."""

    __tablename__ = "evaluation_runs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    variant: Mapped[str] = mapped_column(String(32), nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")

    # What was evaluated, so two runs can be judged comparable or not.
    dataset_name: Mapped[str] = mapped_column(String(128), nullable=False)
    dataset_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    config: Mapped[dict] = mapped_column(PortableJSON, nullable=False, default=dict)
    corpus_snapshot: Mapped[list] = mapped_column(PortableJSON, nullable=False, default=list)

    total_cases: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completed_cases: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    summary: Mapped[dict | None] = mapped_column(PortableJSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    results: Mapped[list["EvaluationResult"]] = relationship(back_populates="run", cascade="all, delete-orphan")

    __table_args__ = (
        CheckConstraint("mode IN ('retrieval_only', 'full')", name="ck_evaluation_runs_mode"),
        CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'failed', 'interrupted')",
            name="ck_evaluation_runs_status",
        ),
        Index("ix_evaluation_runs_created_at", "created_at"),
    )


class EvaluationResult(Base):
    """One question within a run. Holds copies of the question and of the
    retrieved text, so a result stays readable after the dataset is edited or
    a document is re-ingested (which deletes its chunks).
    """

    __tablename__ = "evaluation_results"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="CASCADE"), nullable=False)

    question_id: Mapped[str] = mapped_column(String(16), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    release: Mapped[str | None] = mapped_column(String(16), nullable=True)
    gold_sections: Mapped[list] = mapped_column(PortableJSON, nullable=False, default=list)
    labels_verified: Mapped[bool] = mapped_column(nullable=False, default=False)
    expected_refusal: Mapped[bool] = mapped_column(nullable=False)

    # status="error" means the case could not be evaluated. It must never be
    # counted as a refusal or a hallucination.
    status: Mapped[str] = mapped_column(String(8), nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Generation fields stay null for retrieval-only runs.
    refused: Mapped[bool | None] = mapped_column(nullable=True)
    refusal_stage: Mapped[str | None] = mapped_column(String(16), nullable=True)
    refusal_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    draft_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    citation_valid: Mapped[bool | None] = mapped_column(nullable=True)
    grounding_verdict: Mapped[str | None] = mapped_column(String(8), nullable=True)

    retrieved: Mapped[list] = mapped_column(PortableJSON, nullable=False, default=list)
    evidence_signals: Mapped[dict | None] = mapped_column(PortableJSON, nullable=True)
    metrics: Mapped[dict | None] = mapped_column(PortableJSON, nullable=True)
    retrieval_latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reranking_latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    llm_latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    run: Mapped["EvaluationRun"] = relationship(back_populates="results")
    claims: Mapped[list["ClaimCheck"]] = relationship(
        back_populates="result", cascade="all, delete-orphan", order_by="ClaimCheck.position"
    )

    __table_args__ = (
        UniqueConstraint("run_id", "question_id", name="uq_evaluation_results_run_question"),
        CheckConstraint("status IN ('ok', 'error')", name="ck_evaluation_results_status"),
        CheckConstraint(
            "refusal_stage IN ('evidence_gate', 'model', 'citation', 'grounding')",
            name="ck_evaluation_results_refusal_stage",
        ),
        CheckConstraint(
            "grounding_verdict IN ('pass', 'fail', 'error')", name="ck_evaluation_results_grounding_verdict"
        ),
    )


class ClaimCheck(Base):
    """One claim from an evaluated answer. `citation_status` and
    `quote_verified` are computed in code; `verdict`, `supporting_source_ids`,
    `evidence_quote` and `rationale` come from the judge model.
    """

    __tablename__ = "claim_checks"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    result_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("evaluation_results.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    claim_text: Mapped[str] = mapped_column(Text, nullable=False)

    cited_source_ids: Mapped[list] = mapped_column(PortableJSON, nullable=False, default=list)
    citation_status: Mapped[str] = mapped_column(String(16), nullable=False)

    verdict: Mapped[str] = mapped_column(String(16), nullable=False)
    supporting_source_ids: Mapped[list] = mapped_column(PortableJSON, nullable=False, default=list)
    evidence_quote: Mapped[str | None] = mapped_column(Text, nullable=True)
    quote_verified: Mapped[bool | None] = mapped_column(nullable=True)
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    judge_model: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    result: Mapped["EvaluationResult"] = relationship(back_populates="claims")

    __table_args__ = (
        UniqueConstraint("result_id", "position", name="uq_claim_checks_result_position"),
        CheckConstraint("citation_status IN ('valid', 'unknown_id', 'uncited')", name="ck_claim_checks_citation_status"),
        CheckConstraint(
            "verdict IN ('supported', 'partial', 'unsupported', 'error')", name="ck_claim_checks_verdict"
        ),
    )
