export interface ChatRequest {
  question: string
  release?: string | null
  top_k?: number | null
}

export interface ChatSource {
  source_id: string
  spec_number: string
  release: string
  section: string
  page: number
  snippet: string
  document_id: string
  chunk_id: string
}

export interface RetrievalMeta {
  dense_candidates: number
  sparse_candidates: number
  reranked_candidates: number
  final_context: number
}

export interface ChatResponse {
  answer: string
  grounded: boolean
  sources: ChatSource[]
  retrieval: RetrievalMeta
  grounding_verdict: string | null
  release_conflict_detected: boolean
  latency_ms: number
}

export interface DocumentOut {
  id: string
  spec_number: string
  title: string
  release: string
  version: string
  ingested_at: string
  chunk_count: number
}

export interface DocumentSection {
  chunk_id: string
  section: string
  subsection: string | null
  section_title: string
  page_start: number
  page_end: number
  content: string
  token_count: number
}

export interface DocumentDetail {
  id: string
  spec_number: string
  title: string
  release: string
  version: string
  ingested_at: string
  chunk_count: number
  sections: DocumentSection[]
}

export interface DocumentSearchResult {
  chunk_id: string
  section: string
  subsection: string | null
  section_title: string
  page_start: number
  page_end: number
  snippet: string
}

export interface SignupRequest {
  full_name: string
  email: string
  password: string
}

export interface LoginRequest {
  email: string
  password: string
}

export interface UpdateProfileRequest {
  full_name: string
}

export interface UserOut {
  id: string
  email: string
  full_name: string | null
  created_at: string
}

export interface TokenResponse {
  access_token: string
  token_type: string
  user: UserOut
}

export interface EvalRunResponse {
  timestamp: string
  total_dataset_questions: number
  scored_question_count: number
  partial: boolean
  citation_correctness_rate: number | null
  hallucination_rate: number | null
  precision_at_5: number | null
  recall_at_5: number | null
  mrr: number | null
  precision_scored_question_count: number
  faithfulness: number | null
  answer_relevance: number | null
  context_relevance: number | null
  message: string
}

export interface AblationVariantResult {
  variant_name: string
  question_count: number
  answered_count: number
  hallucination_rate: number | null
  faithfulness: number | null
  faithfulness_note: string | null
  faithfulness_scored_count: number
  recall_at_5: number | null
  recall_scored_count: number
  recall_note: string | null
}

export interface AblationResults {
  timestamp: string
  question_count: number
  partial: boolean
  variants: AblationVariantResult[]
}

export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
    this.name = 'ApiError'
  }
}

export type EvalVariant = 'basic_rag' | 'hybrid_rerank' | 'full_system'
export type EvalMode = 'retrieval_only' | 'full'
export type EvalRunStatus = 'pending' | 'running' | 'completed' | 'failed' | 'interrupted'

export interface EvalDatasetSummary {
  dataset_name: string
  total_questions: number
  labeled_questions: number
  verified_questions: number
}

export interface EvalRunCreate {
  name: string
  variant: EvalVariant
  mode: EvalMode
}

export interface RetrievalSummary {
  hit_rates: Record<string, number> | null
  verified_hit_rates: Record<string, number> | null
  labeled_question_count: number
  verified_question_count: number
  provisional: boolean
  recall_at_5: number | null
  precision_at_5: number | null
  mrr: number | null
  verified_recall_at_5: number | null
  verified_precision_at_5: number | null
  verified_mrr: number | null
}

export interface GenerationSummary {
  evaluated: number
  answered: number
  refused: number
  hallucination_rate: number | null
  citation_correctness_rate: number | null
  refusal_accuracy: number | null
}

export interface EvalSummary {
  cases: { total: number; ok: number; error: number }
  retrieval: RetrievalSummary
  generation: GenerationSummary | null
}

export interface EvalRun {
  id: string
  name: string
  variant: EvalVariant
  mode: EvalMode
  status: EvalRunStatus
  total_cases: number
  completed_cases: number
  error: string | null
  dataset_name: string
  dataset_hash: string
  summary: EvalSummary | null
  created_at: string
  started_at: string | null
  finished_at: string | null
}

export interface EvalCase {
  id: string
  question_id: string
  question: string
  category: string
  release: string | null
  status: 'ok' | 'error'
  error: string | null
  expected_refusal: boolean
  refused: boolean | null
  refusal_stage: string | null
  citation_valid: boolean | null
  grounding_verdict: string | null
  gold_sections: string[]
  labels_verified: boolean
  hit_at: Record<string, boolean> | null
  hallucinated: boolean | null
}

export interface EvalRunDetail extends EvalRun {
  config: Record<string, unknown>
  corpus_snapshot: { spec_number: string; release: string; version: string }[]
  results: EvalCase[]
}

export interface EvalRetrievedChunk {
  source_id: string
  chunk_id: string
  document_id: string
  spec_number: string
  release: string
  section: string
  section_title: string
  page_start: number
  page_end: number
  content: string
  rerank_score: number | null
  cited?: boolean
}

export interface EvalClaim {
  position: number
  claim_text: string
  cited_source_ids: string[]
  citation_status: 'valid' | 'unknown_id' | 'uncited'
  quote_verified: boolean | null
  verdict: 'supported' | 'partial' | 'unsupported' | 'error'
  supporting_source_ids: string[]
  evidence_quote: string | null
  rationale: string | null
  judge_model: string
}

export interface EvalCaseDetail extends EvalCase {
  refusal_reason: string | null
  draft_answer: string | null
  answer: string | null
  retrieved: EvalRetrievedChunk[]
  evidence_signals: { sufficient: boolean; reason: string } | null
  retrieval_latency_ms: number | null
  reranking_latency_ms: number | null
  llm_latency_ms: number | null
  claims: EvalClaim[]
}
