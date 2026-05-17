import type { RequestResult, Verdict } from '../api/contract'
import { CarbonProfileCard } from './CarbonProfileCard'

interface Props {
  result: RequestResult
  onReset: () => void
}

const VERDICT_STYLES: Record<
  Verdict,
  { bg: string; text: string; label: string }
> = {
  // WCAG AA contrast — verified pairings against the card surface.
  FISH_FRIENDLY: {
    bg: 'bg-emerald-50',
    text: 'text-emerald-900',
    label: 'Fish-friendly',
  },
  MARGINAL: {
    bg: 'bg-amber-50',
    text: 'text-amber-900',
    label: 'Marginal',
  },
  NOT_FISH_FRIENDLY: {
    bg: 'bg-red-50',
    text: 'text-red-900',
    label: 'Not fish-friendly',
  },
}

export function ResultView({ result, onReset }: Props) {
  const v = VERDICT_STYLES[result.verdict]

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <CarbonProfileCard result={result} />

      {result.scaffold_state && <ScaffoldStateBanner />}

      <div className={`rounded-lg ${v.bg} ${v.text} p-6`}>
        <div className="flex items-center justify-between flex-wrap gap-3">
          <div>
            <p className="text-xs uppercase tracking-wide font-semibold opacity-80">
              Eval
            </p>
            <h2 className="text-3xl font-semibold mt-1">{v.label}</h2>
          </div>
          <div className="flex flex-col items-end">
            <ConfidencePill confidence={result.confidence} />
            {result.run_seconds != null && (
              <p className="text-xs text-ink/70 mt-2 tabular-nums">
                Pipeline wall-clock: {result.run_seconds.toFixed(1)} s
              </p>
            )}
          </div>
        </div>
      </div>

      <ReportPanel reportUrl={result.report_url} assessUrl={result.assess_url} />

      <div className="flex justify-end">
        <button
          onClick={onReset}
          className="rounded-md border border-ink/15 bg-card px-4 py-2 text-sm text-ink hover:bg-paper transition-colors"
        >
          Run another design
        </button>
      </div>
    </div>
  )
}

function ScaffoldStateBanner() {
  return (
    <div
      role="alert"
      className="rounded bg-amber-50 text-amber-900 p-4"
    >
      <p className="font-semibold">Screening-only assessment</p>
      <p className="text-sm mt-1">
        Biology thresholds for this species are draft pending peer-reviewed
        audit; confidence capped at 0.5.
      </p>
    </div>
  )
}

function ConfidencePill({ confidence }: { confidence: number }) {
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-card px-3 py-1 text-sm font-medium text-ink ring-1 ring-ink/15 tabular-nums">
      Confidence {confidence.toFixed(2)}
    </span>
  )
}

function ReportPanel({
  reportUrl,
  assessUrl,
}: {
  reportUrl: string
  assessUrl: string
}) {
  const isMock = reportUrl.startsWith('mock://')
  return (
    <div className="bg-card border border-ink/10 rounded-lg shadow-sm overflow-hidden">
      <div className="flex items-center justify-between px-4 py-3 border-b border-ink/10">
        <h3 className="font-medium text-ink">Full report</h3>
        <div className="flex gap-3">
          <a
            href={reportUrl}
            download
            className="text-sm text-accent hover:text-accent-dark underline"
            aria-disabled={isMock}
            onClick={(e) => {
              if (isMock) e.preventDefault()
            }}
          >
            Download PDF
          </a>
          <a
            href={assessUrl}
            download
            className="text-sm text-accent hover:text-accent-dark underline"
            aria-disabled={isMock}
            onClick={(e) => {
              if (isMock) e.preventDefault()
            }}
          >
            assess.json
          </a>
        </div>
      </div>
      {isMock ? (
        <div className="p-6 text-sm text-quiet bg-paper">
          <p>
            Mock backend, no real PDF to embed. In the deployed flow this
            slot renders <code className="bg-ink/5 px-1 rounded text-ink">&lt;iframe src={'{report_url}'} /&gt;</code>{' '}
            against the presigned S3 URL.
          </p>
        </div>
      ) : (
        <iframe
          src={reportUrl}
          title="FishFlow report PDF"
          className="w-full h-[900px] border-0"
        />
      )}
    </div>
  )
}
