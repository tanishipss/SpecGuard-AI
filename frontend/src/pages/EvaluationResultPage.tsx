import { Link, useParams } from 'react-router-dom'
import { ClaimInspector } from '../components/ClaimInspector'
import { Badge, Panel, ProvisionalBadge } from '../components/EvalBits'
import { ErrorBanner } from '../components/ErrorBanner'
import { AppShell } from '../components/layout/AppShell'
import { PageShell } from '../components/layout/PageShell'
import { useEvalCase } from '../hooks/useEvalRuns'

const TEXT = 'whitespace-pre-wrap text-[13.5px] leading-relaxed text-ink'

export function EvaluationResultPage() {
  const { runId = '', resultId = '' } = useParams()
  const query = useEvalCase(runId, resultId)
  const result = query.data
  const rejected = result?.refused && result.draft_answer && result.draft_answer !== result.answer

  return (
    <AppShell>
      <PageShell
        title={result ? `Question ${result.question_id}` : 'Evaluation result'}
        description={result?.question ?? ''}
        breadcrumb={<Link to={`/evaluation/runs/${runId}`}>Back to run</Link>}
      >
        {query.isError && <ErrorBanner message={query.error.message} onRetry={() => void query.refetch()} />}
        {query.isLoading && <p className="mt-5 text-[13px] text-ink-muted">Loading result…</p>}

        {result && (
          <>
            {result.error && (
              <Panel title="Error">
                <p className="text-[13px] text-error">{result.error}</p>
              </Panel>
            )}

            <Panel title="Expected">
              <p className="text-[13px] text-ink">
                {result.expected_refusal ? 'The system should refuse.' : 'The system should answer.'}{' '}
                {result.gold_sections.length ? `Gold sections: ${result.gold_sections.join(', ')}` : 'No gold sections.'}{' '}
                {result.gold_sections.length > 0 && !result.labels_verified && <ProvisionalBadge />}
              </p>
            </Panel>

            {result.answer && (
              <Panel title={result.refused ? 'Response (refused)' : 'Answer'}>
                <p className={TEXT}>{result.answer}</p>
                {result.refusal_reason && <p className="mt-3 text-[12.5px] text-ink-muted">{result.refusal_reason}</p>}
              </Panel>
            )}

            {rejected && (
              <Panel title="Rejected draft (never shown to users)">
                <p className={TEXT}>{result.draft_answer}</p>
              </Panel>
            )}

            {result.draft_answer && <ClaimInspector key={result.id} runId={runId} result={result} />}

            <Panel title={`Retrieved sources (${result.retrieved.length})`}>
              {result.retrieved.length === 0 && <p className="text-[13px] text-ink-muted">Nothing was retrieved.</p>}
              <ul className="divide-y divide-divider">
                {result.retrieved.map((source) => (
                  <li key={source.source_id} className="py-3">
                    <div className="flex flex-wrap items-center gap-2 text-[13px]">
                      <span className="rounded bg-sage-soft px-1.5 py-0.5 font-mono text-xs text-forest">
                        {source.source_id}
                      </span>
                      <span className="font-medium text-ink">
                        TS {source.spec_number} §{source.section} {source.section_title}
                      </span>
                      <span className="text-ink-muted">
                        {source.release} · Page {source.page_start}
                        {source.page_end !== source.page_start && `–${source.page_end}`}
                      </span>
                      {result.gold_sections.includes(`${source.spec_number}#${source.section}`) && (
                        <Badge tone="bg-success-soft text-forest">Gold</Badge>
                      )}
                      {source.cited && <Badge tone="bg-surface-2 text-ink-muted">Cited</Badge>}
                    </div>
                    <details className="mt-1.5">
                      <summary className="cursor-pointer text-[12px] font-medium text-forest">Show text</summary>
                      <p className={`mt-2 ${TEXT}`}>{source.content}</p>
                      <Link
                        to={`/documents/${source.document_id}?chunk=${source.chunk_id}`}
                        className="mt-2 inline-block text-xs font-medium text-forest hover:underline"
                      >
                        Open in Knowledge Base →
                      </Link>
                    </details>
                  </li>
                ))}
              </ul>
            </Panel>
          </>
        )}
      </PageShell>
    </AppShell>
  )
}
