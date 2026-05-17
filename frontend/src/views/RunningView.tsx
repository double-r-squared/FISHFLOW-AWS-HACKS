import type {
  CarbonBlock,
  ProgressBlock,
  RunningResponse,
  StepEntry,
  StepName,
} from '../api/contract'

interface Props {
  elapsedSeconds: number
  running: RunningResponse | null
}

// Two-state visual:
//   State A — progress is null but carbon is present: the routing block is the
//     dominant centered element ("featured moment"); small muted "Starting
//     pipeline…" sits below.
//   State B — progress arrives: routing block collapses to a tight header
//     bar, the 6-step list takes over.
// The transition is CSS-driven (height + opacity on the routing block,
// fade-in on the step list); deliberately understated.

export function RunningView({ elapsedSeconds, running }: Props) {
  const carbon = running?.carbon ?? null
  const progress = running?.progress ?? null

  // Edge fallback — both blocks missing (very first poll, no Router yet).
  if (carbon == null && progress == null) {
    return (
      <div className="mx-auto max-w-2xl bg-white border border-ink/10 shadow-sm rounded-lg p-12">
        <p className="text-center text-quiet">Starting pipeline…</p>
      </div>
    )
  }

  const showStateA = progress == null

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div
        className={
          'bg-white border border-ink/10 shadow-sm rounded-lg overflow-hidden ' +
          'transition-all duration-300 ease-out ' +
          (showStateA ? 'p-12' : 'px-6 py-4')
        }
      >
        {showStateA ? (
          <RoutingProminent carbon={carbon} />
        ) : (
          <RoutingCollapsed carbon={carbon} />
        )}
      </div>

      <div
        className={
          'transition-opacity duration-300 ease-out ' +
          (progress == null ? 'opacity-0 pointer-events-none' : 'opacity-100')
        }
      >
        {progress != null && (
          <StepList progress={progress} elapsedSeconds={elapsedSeconds} />
        )}
      </div>

      <SoftWarning progress={progress} elapsedSeconds={elapsedSeconds} />
    </div>
  )
}

// ── State A: prominent routing card ──────────────────────────────────────

function RoutingProminent({ carbon }: { carbon: CarbonBlock | null }) {
  // carbon-null + progress-null is handled upstream; this only fires when
  // carbon is present.
  if (carbon == null) {
    return <p className="text-center text-quiet">Starting pipeline…</p>
  }

  return (
    <div className="text-center space-y-3">
      <p className="text-2xl text-ink">
        Running in{' '}
        <span className="font-semibold">
          {carbon.region} ({shortZone(carbon.zone)})
        </span>
      </p>
      <p className="text-3xl">
        <span className="font-semibold text-ink tabular-nums">
          {formatIntensity(carbon.carbon_intensity_gco2_per_kwh)}
        </span>{' '}
        <span className="text-ink/80">gCO₂/kWh</span>
        {carbon.carbon_data_stale && (
          <>
            {' '}
            <span className="text-base text-quiet">· cached estimate</span>
          </>
        )}
      </p>
      <p className="text-sm text-quiet">Starting pipeline…</p>
    </div>
  )
}

// ── State B: collapsed routing header ────────────────────────────────────

function RoutingCollapsed({ carbon }: { carbon: CarbonBlock | null }) {
  if (carbon == null) {
    // progress arrived before carbon — rare but possible per the contract.
    // Render an empty tight bar so layout stays stable.
    return <div className="h-4" aria-hidden />
  }

  return (
    <div className="flex items-center justify-between text-sm text-ink/80">
      <p>
        <span className="font-medium text-ink">
          {carbon.region} ({shortZone(carbon.zone)})
        </span>{' '}
        ·{' '}
        <span className="font-medium text-ink tabular-nums">
          {formatIntensity(carbon.carbon_intensity_gco2_per_kwh)} gCO₂/kWh
        </span>
        {carbon.carbon_data_stale && (
          <span className="text-quiet"> · cached estimate</span>
        )}
      </p>
    </div>
  )
}

// ── Step list ────────────────────────────────────────────────────────────

const STEP_LABELS: Record<StepName, string> = {
  translate: 'Translate',
  mesh: 'Mesh',
  solve: 'Solve',
  render: 'Render',
  assess: 'Assess',
  report: 'Report',
}

function StepList({
  progress,
  elapsedSeconds,
}: {
  progress: ProgressBlock
  elapsedSeconds: number
}) {
  return (
    <div className="bg-white border border-ink/10 shadow-sm rounded-lg p-6">
      <h2 className="sr-only">Pipeline progress</h2>
      <ul className="divide-y divide-ink/5">
        {progress.steps.map((step) => (
          <li
            key={step.name}
            className="flex items-center gap-4 py-3"
            data-testid={`step-row-${step.name}`}
            data-status={step.status}
          >
            <StatusIcon status={step.status} />
            <span
              className={
                'flex-1 font-medium ' +
                (step.status === 'running'
                  ? 'text-ink'
                  : step.status === 'complete'
                    ? 'text-ink'
                    : step.status === 'failed'
                      ? 'text-red-900'
                      : 'text-quiet')
              }
            >
              {STEP_LABELS[step.name]}
            </span>
            <span className="text-sm text-quiet tabular-nums">
              {renderDuration(step, elapsedSeconds)}
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}

function StatusIcon({ status }: { status: StepEntry['status'] }) {
  const base = 'inline-flex items-center justify-center w-6 h-6 rounded-full text-sm'
  if (status === 'complete') {
    return (
      <span
        className={`${base} bg-emerald-100 text-emerald-800`}
        aria-label="complete"
        role="img"
      >
        ✓
      </span>
    )
  }
  if (status === 'running') {
    return (
      <span
        className={`${base} bg-accent/15 text-accent animate-pulse`}
        aria-label="running"
        role="img"
      >
        ▶
      </span>
    )
  }
  if (status === 'failed') {
    return (
      <span
        className={`${base} bg-red-100 text-red-800`}
        aria-label="failed"
        role="img"
      >
        ✗
      </span>
    )
  }
  return (
    <span
      className={`${base} bg-ink/5 text-quiet`}
      aria-label="pending"
      role="img"
    >
      ○
    </span>
  )
}

function renderDuration(step: StepEntry, elapsedSeconds: number): string {
  if (step.status === 'complete' && step.duration_s != null) {
    return `${step.duration_s.toFixed(0)} s`
  }
  if (step.status === 'running' && step.started_at != null) {
    // Wall-clock elapsed inside the in-flight step. Falls back to the
    // <App>'s elapsed counter if started_at is unparseable.
    const startMs = Date.parse(step.started_at)
    const sinceStart = Number.isNaN(startMs)
      ? elapsedSeconds
      : (Date.now() - startMs) / 1000
    return `${Math.max(0, sinceStart).toFixed(0)} s (running)`
  }
  if (step.status === 'failed' && step.duration_s != null) {
    return `${step.duration_s.toFixed(0)} s (failed)`
  }
  return ''
}

// ── Soft warning ─────────────────────────────────────────────────────────

function SoftWarning({
  progress,
  elapsedSeconds,
}: {
  progress: ProgressBlock | null
  elapsedSeconds: number
}) {
  // Prefer the started_at of the first non-pending step (subtask 14's data)
  // so the warning anchors to real pipeline start, not the FE's local
  // timer (which started when the STL upload completed).
  const anchor = progress
    ? progress.steps.find((s) => s.started_at != null)?.started_at ?? null
    : null
  let sinceStart: number
  if (anchor != null) {
    const ms = Date.parse(anchor)
    sinceStart = Number.isNaN(ms) ? elapsedSeconds : (Date.now() - ms) / 1000
  } else {
    sinceStart = elapsedSeconds
  }

  if (sinceStart < 180) return null
  return (
    <div className="border border-amber-400 bg-amber-50 text-amber-900 rounded p-3 text-sm">
      The pipeline normally finishes in about 2 minutes. We're still
      polling. Leave the tab open. If this persists past 5 minutes,
      something probably failed; refresh and re-submit.
    </div>
  )
}

// ── Formatting helpers ───────────────────────────────────────────────────

function formatIntensity(g: number): string {
  // Subtask 14's carbon_intensity_gco2_per_kwh is an integer-ish number;
  // render with at most one decimal so live data from subtask 16 (which
  // may produce fractional values from the EM API) still reads cleanly.
  return Number.isInteger(g) ? String(g) : g.toFixed(1)
}

function shortZone(zone: string): string {
  // ElectricityMap zones look like "US-NW-BPAT". The mock/live values both
  // arrive in that form; in the prominent display we want the final segment
  // (the grid balancing authority) — the "BPAT" the spec example shows.
  const parts = zone.split('-')
  return parts.length > 1 ? parts[parts.length - 1] : zone
}
