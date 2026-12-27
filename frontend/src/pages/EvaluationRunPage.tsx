import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import type { EvalCase, EvalSummary } from '../api/types'
import { Badge, LabelNotice, Panel, ProvisionalBadge, StatusBadge } from '../components/EvalBits'
import { ErrorBanner } from '../components/ErrorBanner'
import { AppShell } from '../components/layout/AppShell'
import { PageShell } from '../components/layout/PageShell'
import { useEvalRunDetail, useResumeEvalRun } from '../hooks/useEvalRuns'
import { VARIANT_NAMES, decimal, percent, when } from '../lib/evalFormat'

const HEAD = 'border-b border-divider pb-2 pr-4 text-[10.5px] font-semibold uppercase tracking-wide text-ink-faint'
const CELL = 'border-b border-divider py-3 pr-4 text-[13px] text-ink'

const FILTERS: { key: string; label: string; match: (c: EvalCase) => boolean }[] = [
  { key: 'all', label: 'All', match: () => true },
  { key: 'miss', label: 'Missed at 5', match: (c) => c.hit_at?.['5'] === false },
  {
    key: 'refusal',
    label: 'Refusal mismatch',
    match: (c) => c.status === 'ok' && c.refused !== null && c.refused !== c.expected_refusal,
  },
  { key: 'grounding', label: 'Grounding failed', match: (c) => c.grounding_verdict === 'fail' || c.hallucinated === true },
  { key: 'error', label: 'Errors', match: (c) => c.status === 'error' },
]

function Metrics({ summary }: { summary: EvalSummary }) {
  const { retrieval, generation } = summary
  const ks = Object.keys(retrieval.hit_rates ?? {})
  const rows = [
    ...ks.map((k) => ({
      label: `Hit Rate@${k}`,
      all: percent(retrieval.hit_rates?.[k]),
      verified: percent(retrieval.verified_hit_rates?.[k]),
    })),
    { label: 'Recall@5', all: percent(retrieval.recall_at_5), verified: percent(retrieval.verified_recall_at_5) },
    { label: 'Precision@5', all: percent(retrieval.precision_at_5), verified: percent(retrieval.verified_precision_at_5) },
    { label: 'MRR', all: decimal(retrieval.mrr), verified: decimal(retrieval.verified_mrr) },
  ]

  return (
    <>
      <Panel title="Retrieval">
        <table className="w-full max-w-[620px] border-collapse text-left">
          <thead>
            <tr>
              <th className={HEAD}>Metric</th>
              <th className={HEAD}>
                All labels (n={retrieval.labeled_question_count}) {retrieval.provisional && <ProvisionalBadge />}
              </th>
              <th className={HEAD}>Verified only (n={retrieval.verified_question_count})</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.label}>
                <td className={CELL}>{row.label}</td>
                <td className={`${CELL} font-mono`}>{row.all}</td>
                <td className={`${CELL} font-mono`}>{row.verified}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="mt-3 text-[12px] text-ink-muted">
          A hit needs the exact section number. Precision@5 counts a section once even if several retrieved chunks come
          from it.
        </p>
      </Panel>

      {generation && (
        <Panel title={`Generation (${generation.answered} answered, ${generation.refused} refused)`}>
          <dl className="grid gap-4 sm:grid-cols-3">
            {[
              ['Hallucination rate', generation.hallucination_rate, 'Model judgment'],
              ['Citation correctness', generation.citation_correctness_rate, 'Deterministic check'],
              ['Refusal accuracy', generation.refusal_accuracy, 'Deterministic check'],
            ].map(([label, value, basis]) => (
              <div key={label}>
                <dt className="text-[12px] text-ink-muted">{label}</dt>
                <dd className="font-display mt-1 text-[26px] font-semibold text-ink">{percent(value as number | null)}</dd>
                <dd className="text-[11px] text-ink-faint">{basis}</dd>
              </div>
            ))}
          </dl>
        </Panel>
      )}
    </>
  )
}

export function EvaluationRunPage() {
  const { runId = '' } = useParams()
  const query = useEvalRunDetail(runId)
  const resume = useResumeEvalRun()
  const [filter, setFilter] = useState('all')
  const run = query.data
  const activeFilter = FILTERS.find((f) => f.key === filter) ?? FILTERS[0]
  const cases = run?.results.filter(activeFilter.match) ?? []

  return (
    <AppShell>
      <PageShell
        title={run?.name ?? 'Evaluation run'}
        description={
          run
            ? `${VARIANT_NAMES[run.variant]} · ${run.mode === 'full' ? 'Full' : 'Retrieval only'} · ${when(run.created_at)}`
            : ''
        }
        breadcrumb={<Link to="/evaluation/runs">Evaluation Runs</Link>}
        actions={run && <StatusBadge status={run.status} />}
      >
        {query.isError && <ErrorBanner message={query.error.message} onRetry={() => void query.refetch()} />}
        {query.isLoading && <p className="mt-5 text-[13px] text-ink-muted">Loading run…</p>}

        {run && (
          <>
            <Panel title="Progress">
              <p className="text-[13px] text-ink">
                {run.completed_cases} of {run.total_cases} questions
                {!!run.summary?.cases.error && `, ${run.summary.cases.error} with errors`}
              </p>
              <div
                className="mt-2 h-1.5 overflow-hidden rounded-full bg-border"
                role="progressbar"
                aria-valuenow={run.completed_cases}
                aria-valuemin={0}
                aria-valuemax={run.total_cases}
              >
                <div
                  className="h-full bg-forest"
                  style={{ width: `${run.total_cases ? (100 * run.completed_cases) / run.total_cases : 0}%` }}
                />
              </div>
              {run.error && <p className="mt-3 text-[13px] text-error">{run.error}</p>}
              {(run.status === 'failed' || run.status === 'interrupted') && (
                <button
                  type="button"
                  onClick={() => resume.mutate(run.id)}
                  disabled={resume.isPending}
                  className="mt-3 rounded-lg bg-forest px-3.5 py-2 text-[13px] font-medium text-white hover:bg-forest-hover disabled:opacity-50"
                >
                  Resume run
                </button>
              )}
              {resume.isError && <p className="mt-2 text-[13px] text-error">{resume.error.message}</p>}
              <p className="mt-3 font-mono text-[11.5px] text-ink-faint">
                Dataset {run.dataset_hash.slice(0, 8)} · Commit {String(run.config.git_commit ?? 'unknown').slice(0, 8)}
                {run.config.git_dirty ? ' (with uncommitted changes)' : ''} ·{' '}
                {run.corpus_snapshot.map((d) => `TS ${d.spec_number} v${d.version}`).join(', ')}
              </p>
            </Panel>

            {run.summary && (
              <>
                <LabelNotice
                  labeled={run.summary.retrieval.labeled_question_count}
                  verified={run.summary.retrieval.verified_question_count}
                />
                <Metrics summary={run.summary} />
              </>
            )}

            <Panel title="Questions">
              <div className="flex flex-wrap gap-2" role="group" aria-label="Filter questions">
                {FILTERS.map((f) => (
                  <button
                    key={f.key}
                    type="button"
                    onClick={() => setFilter(f.key)}
                    aria-pressed={filter === f.key}
                    className={`rounded-full border px-3 py-1 text-[12px] font-medium ${
                      filter === f.key
                        ? 'border-forest bg-sage-soft text-forest'
                        : 'border-border-strong text-ink-muted hover:bg-surface-2'
                    }`}
                  >
                    {f.label} ({run.results.filter(f.match).length})
                  </button>
                ))}
              </div>
              <div className="mt-3 overflow-x-auto">
                <table className="w-full min-w-[640px] border-collapse text-left">
                  <thead>
                    <tr>
                      {['ID', 'Question', 'Retrieval', 'Outcome'].map((heading) => (
                        <th key={heading} className={HEAD}>
                          {heading}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {cases.map((c) => (
                      <tr key={c.id}>
                        <td className={`${CELL} font-mono`}>{c.question_id}</td>
                        <td className={CELL}>
                          <Link to={`/evaluation/runs/${run.id}/results/${c.id}`} className="hover:text-forest hover:underline">
                            {c.question}
                          </Link>
                        </td>
                        <td className={CELL}>
                          {!c.hit_at ? (
                            <span className="text-ink-faint">Unlabeled</span>
                          ) : c.hit_at['5'] ? (
                            <Badge tone="bg-success-soft text-forest">Hit@5</Badge>
                          ) : (
                            <Badge tone="bg-error-soft text-error">Miss@5</Badge>
                          )}
                        </td>
                        <td className={CELL}>
                          {c.status === 'error' ? (
                            <Badge tone="bg-error-soft text-error">Error</Badge>
                          ) : c.refused === null ? (
                            <span className="text-ink-faint">—</span>
                          ) : c.refused ? (
                            `Refused (${c.refusal_stage?.replace('_', ' ')})`
                          ) : (
                            'Answered'
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {cases.length === 0 && <p className="py-4 text-[13px] text-ink-muted">No questions match this filter.</p>}
              </div>
            </Panel>
          </>
        )}
      </PageShell>
    </AppShell>
  )
}
