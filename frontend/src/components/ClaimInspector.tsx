import { useState } from 'react'
import { Link } from 'react-router-dom'
import type { EvalCaseDetail, EvalClaim, EvalRetrievedChunk } from '../api/types'
import { useCheckClaims } from '../hooks/useEvalRuns'
import { Badge, Panel } from './EvalBits'

const VERDICT_TONE: Record<EvalClaim['verdict'], string> = {
  supported: 'bg-success-soft text-forest',
  partial: 'bg-warning-soft text-warning',
  unsupported: 'bg-error-soft text-error',
  error: 'bg-surface-2 text-ink-muted',
}

const CITATION_LABEL: Record<EvalClaim['citation_status'], string> = {
  valid: 'Cited sources exist',
  unknown_id: 'Cites a source that was not retrieved',
  uncited: 'No citation',
}

const HEADING = 'text-[11px] font-semibold uppercase tracking-wide text-ink-faint'

// Highlights the judge's quote, ignoring case and line wrapping as the
// server's verification does.
function Highlighted({ text, quote }: { text: string; quote: string | null }) {
  const trimmed = quote?.replace(/^["'.\s]+|["'.\s]+$/g, '')
  if (!trimmed) return <>{text}</>
  const pattern = trimmed
    .split(/\s+/)
    .map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
    .join('\\s+')
  const match = new RegExp(pattern, 'i').exec(text)
  if (!match) return <>{text}</>
  return (
    <>
      {text.slice(0, match.index)}
      <mark className="evidence-highlight">{match[0]}</mark>
      {text.slice(match.index + match[0].length)}
    </>
  )
}

function Evidence({ claim, sources }: { claim: EvalClaim; sources: EvalRetrievedChunk[] }) {
  const shown = sources.filter(
    (s) => claim.supporting_source_ids.includes(s.source_id) || claim.cited_source_ids.includes(s.source_id),
  )
  const citedSupports = claim.cited_source_ids.some((id) => claim.supporting_source_ids.includes(id))

  return (
    <div>
      <p className="text-[13.5px] font-medium text-ink">{claim.claim_text}</p>

      <div className="mt-4 rounded-xl border border-border px-4 py-3">
        <p className={HEADING}>Checked by code</p>
        <p className="mt-1.5 text-[13px] text-ink">
          {CITATION_LABEL[claim.citation_status]}
          {claim.cited_source_ids.length > 0 && `: ${claim.cited_source_ids.join(', ')}`}
        </p>
        <p className="mt-1 text-[13px] text-ink">
          {claim.quote_verified === null
            ? 'No quote to verify.'
            : claim.quote_verified
              ? 'The quote appears word for word in a supporting source.'
              : 'The quote was NOT found in the supporting sources.'}
        </p>
      </div>

      <div className="mt-3 rounded-xl border border-warning/30 bg-warning-soft/30 px-4 py-3">
        <p className={HEADING}>Model judgment · {claim.judge_model}</p>
        <p className="mt-1.5">
          <Badge tone={VERDICT_TONE[claim.verdict]}>{claim.verdict}</Badge>
        </p>
        {claim.rationale && <p className="mt-2 text-[13px] text-ink">{claim.rationale}</p>}
        {claim.cited_source_ids.length > 0 && claim.supporting_source_ids.length > 0 && !citedSupports && (
          <p className="mt-2 text-[13px] text-error">
            The judge found support in a different source from the one cited.
          </p>
        )}
      </div>

      <p className={`mt-4 ${HEADING}`}>Evidence</p>
      {shown.length === 0 && <p className="mt-1.5 text-[13px] text-ink-muted">No source supports or is cited for this claim.</p>}
      {shown.map((source) => (
        <div key={source.source_id} className="mt-3">
          <p className="flex flex-wrap items-center gap-2 text-[12.5px] text-ink">
            <span className="rounded bg-sage-soft px-1.5 py-0.5 font-mono text-xs text-forest">{source.source_id}</span>
            TS {source.spec_number} {source.release} §{source.section} · Page {source.page_start}
            {source.page_end !== source.page_start && `–${source.page_end}`}
            {claim.cited_source_ids.includes(source.source_id) && <Badge tone="bg-surface-2 text-ink-muted">Cited</Badge>}
            {claim.supporting_source_ids.includes(source.source_id) && (
              <Badge tone="bg-success-soft text-forest">Supporting</Badge>
            )}
          </p>
          <p className="mt-1.5 max-h-56 overflow-y-auto whitespace-pre-wrap rounded-lg bg-ivory p-3 text-[13px] leading-relaxed text-ink">
            <Highlighted text={source.content} quote={claim.evidence_quote} />
          </p>
          <Link
            to={`/documents/${source.document_id}?chunk=${source.chunk_id}`}
            className="mt-1 inline-block text-xs font-medium text-forest hover:underline"
          >
            Open in Knowledge Base →
          </Link>
        </div>
      ))}
    </div>
  )
}

export function ClaimInspector({ runId, result }: { runId: string; result: EvalCaseDetail }) {
  const check = useCheckClaims(runId, result.id)
  const [position, setPosition] = useState(0)
  const claims = result.claims.length ? result.claims : (check.data ?? [])
  const selected = claims.find((c) => c.position === position) ?? claims[0]

  return (
    <Panel title="Claim evidence">
      {claims.length === 0 ? (
        <>
          <p className="text-[13px] text-ink-muted">
            Checks each sentence of the {result.refused ? 'rejected draft' : 'answer'} against the retrieved sources.
            This makes one Gemini call, and the verdicts are saved.
          </p>
          <button
            type="button"
            onClick={() => check.mutate()}
            disabled={check.isPending}
            className="mt-3 rounded-lg bg-forest px-3.5 py-2 text-[13px] font-medium text-white hover:bg-forest-hover disabled:opacity-50"
          >
            {check.isPending ? 'Checking…' : 'Check claims'}
          </button>
          {check.isError && (
            <p role="alert" className="mt-2 text-[13px] text-error">
              {check.error.message}
            </p>
          )}
        </>
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          <ul className="space-y-2">
            {claims.map((claim) => (
              <li key={claim.position}>
                <button
                  type="button"
                  onClick={() => setPosition(claim.position)}
                  aria-pressed={selected.position === claim.position}
                  className={`w-full rounded-xl border px-3.5 py-2.5 text-left ${
                    selected.position === claim.position ? 'border-forest bg-surface-2' : 'border-border hover:bg-surface-2'
                  }`}
                >
                  <span className="flex flex-wrap gap-1.5">
                    <Badge tone={VERDICT_TONE[claim.verdict]}>{claim.verdict}</Badge>
                    {claim.citation_status !== 'valid' && (
                      <Badge tone="bg-error-soft text-error">{claim.citation_status.replace('_', ' ')}</Badge>
                    )}
                  </span>
                  <span className="mt-1.5 block text-[13px] text-ink">{claim.claim_text}</span>
                </button>
              </li>
            ))}
          </ul>
          <Evidence claim={selected} sources={result.retrieved} />
        </div>
      )}
    </Panel>
  )
}
