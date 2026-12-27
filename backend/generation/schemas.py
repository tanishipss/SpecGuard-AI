from dataclasses import dataclass, field


@dataclass
class CitationValidation:
    cited_ids: list[str]
    unknown_ids: list[str]
    has_citation: bool
    valid: bool
    reason: str


@dataclass
class GroundingVerdict:
    verdict: str  # "pass" | "fail"
    unsupported_claims: list[str] = field(default_factory=list)
    # True when the validator itself failed (API error, unparseable reply).
    # The verdict is still "fail" so answers are refused, but evaluation must
    # not count this as a hallucination.
    errored: bool = False


@dataclass
class ResolvedSource:
    source_id: str
    spec_number: str
    release: str
    section: str
    page: int
    snippet: str
    document_id: str
    chunk_id: str


@dataclass
class GenerationResult:
    answer: str
    grounded: bool
    refused: bool
    sources: list[ResolvedSource]
    grounding_verdict: str | None
    refusal_reason: str | None = None
    llm_latency_ms: int = 0
    release_conflict_detected: bool = False
    # For inspection by evaluation; never returned by the chat API.
    refusal_stage: str | None = None  # "evidence_gate" | "model" | "citation" | "grounding"
    draft_answer: str | None = None  # what the model wrote, even if then refused
    grounding_errored: bool = False
