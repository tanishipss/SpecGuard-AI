import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import type { EvalMode, EvalVariant } from '../api/types'
import { LabelNotice, Panel, ProvisionalBadge, StatusBadge } from '../components/EvalBits'
import { ErrorBanner } from '../components/ErrorBanner'
import { AppShell } from '../components/layout/AppShell'
import { PageShell } from '../components/layout/PageShell'
import { useCreateEvalRun, useEvalDataset, useEvalRuns } from '../hooks/useEvalRuns'
import { VARIANT_NAMES, decimal, percent, when } from '../lib/evalFormat'

const FIELD = 'mt-1 w-full rounded-lg border border-border-strong bg-surface px-3 py-2 text-[13px] text-ink'
const HEAD = 'border-b border-divider pb-2 pr-4 text-[10.5px] font-semibold uppercase tracking-wide text-ink-faint'
const CELL = 'border-b border-divider py-3 pr-4 text-[13px] text-ink'

export function EvaluationRunsPage() {
  const dataset = useEvalDataset()
  const runs = useEvalRuns()
  const createRun = useCreateEvalRun()
  const navigate = useNavigate()
  const [name, setName] = useState('')
  const [variant, setVariant] = useState<EvalVariant>('full_system')
  const [mode, setMode] = useState<EvalMode>('retrieval_only')

  const submit = (event: FormEvent) => {
    event.preventDefault()
    createRun.mutate(
      { name: name.trim(), variant, mode },
      { onSuccess: (run) => navigate(`/evaluation/runs/${run.id}`) },
    )
  }

  return (
    <AppShell>
      <PageShell
        title="Evaluation Runs"
        description="Run the question set against a pipeline variant and keep every result."
        breadcrumb={<Link to="/evaluation">Evaluation</Link>}
      >
        {dataset.data && (
          <LabelNotice labeled={dataset.data.labeled_questions} verified={dataset.data.verified_questions} />
        )}

        <Panel title="New run">
          <form onSubmit={submit} className="grid gap-4 md:grid-cols-[2fr_1fr_1fr_auto] md:items-end">
            <label className="text-[12px] font-medium text-ink-muted">
              Name
              <input className={FIELD} value={name} onChange={(e) => setName(e.target.value)} maxLength={200} required />
            </label>
            <label className="text-[12px] font-medium text-ink-muted">
              Variant
              <select className={FIELD} value={variant} onChange={(e) => setVariant(e.target.value as EvalVariant)}>
                {Object.entries(VARIANT_NAMES).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label className="text-[12px] font-medium text-ink-muted">
              Mode
              <select className={FIELD} value={mode} onChange={(e) => setMode(e.target.value as EvalMode)}>
                <option value="retrieval_only">Retrieval only</option>
                <option value="full">Full (uses Gemini)</option>
              </select>
            </label>
            <button
              type="submit"
              disabled={createRun.isPending || !name.trim()}
              className="rounded-lg bg-forest px-4 py-2 text-[13px] font-medium text-white hover:bg-forest-hover disabled:opacity-50"
            >
              {createRun.isPending ? 'Starting…' : 'Start run'}
            </button>
          </form>
          <p className="mt-3 text-[12px] text-ink-muted">
            {mode === 'full'
              ? `Runs all ${dataset.data?.total_questions ?? ''} questions with answer generation and grounding checks. This can take well over 100 Gemini calls.`
              : 'Measures retrieval only. No Gemini calls.'}
          </p>
          {createRun.isError && (
            <p role="alert" className="mt-2 text-[13px] text-error">
              {createRun.error.message}
            </p>
          )}
        </Panel>

        <Panel title="Run history">
          {runs.isError && <ErrorBanner message={runs.error.message} onRetry={() => void runs.refetch()} />}
          {runs.isLoading && <p className="text-[13px] text-ink-muted">Loading runs…</p>}
          {runs.data?.length === 0 && <p className="text-[13px] text-ink-muted">No runs yet.</p>}
          {!!runs.data?.length && (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[760px] border-collapse text-left">
                <thead>
                  <tr>
                    {['Run', 'Variant', 'Status', 'Progress', 'Hit@1', 'Hit@5', 'MRR', 'Dataset'].map((heading) => (
                      <th key={heading} className={HEAD}>
                        {heading}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {runs.data.map((run) => {
                    const retrieval = run.summary?.retrieval
                    return (
                      <tr key={run.id}>
                        <td className={CELL}>
                          <Link to={`/evaluation/runs/${run.id}`} className="font-medium text-forest hover:underline">
                            {run.name}
                          </Link>
                          <p className="text-[11.5px] text-ink-faint">{when(run.created_at)}</p>
                        </td>
                        <td className={CELL}>
                          {VARIANT_NAMES[run.variant]}
                          <p className="text-[11.5px] text-ink-faint">{run.mode === 'full' ? 'Full' : 'Retrieval only'}</p>
                        </td>
                        <td className={CELL}>
                          <StatusBadge status={run.status} />
                        </td>
                        <td className={`${CELL} font-mono`}>
                          {run.completed_cases}/{run.total_cases}
                        </td>
                        <td className={`${CELL} font-mono`}>{percent(retrieval?.hit_rates?.['1'])}</td>
                        <td className={`${CELL} font-mono`}>
                          {percent(retrieval?.hit_rates?.['5'])} {retrieval?.provisional && <ProvisionalBadge />}
                        </td>
                        <td className={`${CELL} font-mono`}>{decimal(retrieval?.mrr)}</td>
                        <td className={`${CELL} font-mono text-[11.5px] text-ink-faint`}>{run.dataset_hash.slice(0, 8)}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
              <p className="mt-3 text-[12px] text-ink-muted">
                Compare runs only when their dataset identifiers match and they ran on the same documents.
              </p>
            </div>
          )}
        </Panel>
      </PageShell>
    </AppShell>
  )
}
