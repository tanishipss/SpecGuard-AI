import type { ReactNode } from 'react'
import type { EvalRunStatus } from '../api/types'

const STATUS_CLASS: Record<EvalRunStatus, string> = {
  pending: 'bg-surface-2 text-ink-muted',
  running: 'bg-sage-soft text-forest',
  completed: 'bg-success-soft text-forest',
  failed: 'bg-error-soft text-error',
  interrupted: 'bg-warning-soft text-warning',
}

export function Badge({ tone, children }: { tone: string; children: ReactNode }) {
  return (
    <span className={`inline-block rounded-full px-2 py-0.5 text-[10.5px] font-semibold uppercase tracking-wide ${tone}`}>
      {children}
    </span>
  )
}

export function StatusBadge({ status }: { status: EvalRunStatus }) {
  return <Badge tone={STATUS_CLASS[status]}>{status}</Badge>
}

export function ProvisionalBadge() {
  return <Badge tone="bg-warning-soft text-warning">Provisional</Badge>
}

export function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="card-shadow mt-6 rounded-2xl border border-border bg-surface px-6 py-5">
      <h2 className="text-[11px] font-semibold uppercase tracking-[0.08em] text-ink-faint">{title}</h2>
      <div className="mt-3">{children}</div>
    </section>
  )
}

export function LabelNotice({ labeled, verified }: { labeled: number; verified: number }) {
  return (
    <div className="mt-5 rounded-[14px] border border-warning/25 bg-warning-soft/60 px-5 py-3.5 text-[13px] text-ink-muted">
      <span className="font-semibold text-ink">
        {labeled} labeled questions, {verified} independently verified.
      </span>{' '}
      {verified < labeled
        ? 'Figures that use unverified labels are provisional and are not benchmark results.'
        : 'All labels have been checked against the specifications.'}
    </div>
  )
}
