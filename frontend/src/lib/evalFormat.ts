import type { EvalRunStatus, EvalVariant } from '../api/types'

export const VARIANT_NAMES: Record<EvalVariant, string> = {
  basic_rag: 'Basic RAG',
  hybrid_rerank: 'Hybrid + rerank',
  full_system: 'Full system',
}

export function isActive(status: EvalRunStatus): boolean {
  return status === 'pending' || status === 'running'
}

// A missing rate is shown as a dash, never as 0%.
export function percent(value: number | null | undefined): string {
  return value === null || value === undefined ? '—' : `${Math.round(value * 100)}%`
}

export function decimal(value: number | null | undefined): string {
  return value === null || value === undefined ? '—' : value.toFixed(2)
}

export function when(timestamp: string): string {
  return new Date(timestamp).toLocaleString()
}
