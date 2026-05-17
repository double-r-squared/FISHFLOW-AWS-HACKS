// CarbonProfileCard — the expanded carbon block on <ResultView>. Subtask
// 15's collapsed routing bar establishes the visual vocabulary; this card
// is the full, informative version of that same data, rendered once the
// pipeline finishes.
//
// Design choices (informed by the ElectricityMap API docs):
//   - Carbon intensity is rendered as a prominent gCO₂/kWh number. The
//     /carbon-intensity/latest endpoint returns CONSUMPTION-based intensity
//     (electricity consumed in the zone, accounting for imports) — the
//     honest framing for "the workload ran on this grid mix." We label
//     "consumption mix" as a small caption so engineers know which side
//     of the production-vs-consumption distinction this is.
//   - Lifecycle emissions are the API default (cradle-to-grave); we don't
//     surface the lifecycle-vs-direct distinction in v1 because the API
//     reports lifecycle and the difference rarely changes a user's reaction.
//   - Renewable % and fossil-free % are pre-computed by the API and
//     semantically distinct (nuclear is fossil-free but not renewable),
//     so we render both pills side-by-side with a 1-line tooltip on
//     "fossil-free" clarifying that it includes nuclear.
//   - Power breakdown is rendered as a stacked horizontal bar with a
//     fixed WCAG-AA palette per source. If the breakdown sums to <100%
//     (imports/exports excluded by default), the bar shows the actual
//     coverage and the legend labels the rest as "imports / not measured."
//   - Freshness is rendered as relative time ("Updated 12 min ago"). The
//     /latest endpoints typically update hourly; minutes-old is the right
//     granularity. The full ISO timestamp is in the title attribute.
//   - Stale-mode (carbon_data_stale: true) hides the bar entirely (no
//     fake breakdown), dims the intensity number, and prepends a
//     "Cached estimate" banner. Renewable + fossil-free pills also hide
//     because the fallback shape has them null.
//
// Deliberately deferred to a future v2 deep-dive panel:
//   - Historical 24-hour sparkline (API exposes hourly history)
//   - Production-vs-consumption split for the same zone
//   - Lifecycle-vs-direct breakdown
//   - Zone baseline comparisons ("BPAT is 2× cleaner than ERCOT")
//   - Per-source CO₂ contribution calculator
//   - kWh consumed × intensity = grams CO₂ for the run

import type { PowerBreakdown, RequestResult } from '../api/contract'

interface Props {
  result: RequestResult
}

export function CarbonProfileCard({ result }: Props) {
  // The result-shape uses the separated field name (g_co2). Subtask 15's
  // routing bar uses the compressed form on RunningResponse.carbon. Same
  // physical quantity; the schema split is intentional per subtask 16.
  const intensity = result.carbon_intensity_g_co2_per_kwh ?? null
  const stale = result.carbon_data_stale ?? false
  const breakdown = result.power_breakdown ?? null
  const renewablePct = result.renewable_pct ?? null
  const fossilFreePct = result.fossil_free_pct ?? null
  const datetime = result.carbon_data_datetime ?? null
  const region = result.region
  // Subtask 18: prefer the top-level `zone` field the backend now
  // propagates from _meta.json. Fall back to inferZone() for pre-18 runs.
  const zone = result.zone ?? inferZone(result)

  return (
    <section
      aria-labelledby="carbon-card-title"
      className="bg-white border border-ink/10 shadow-sm rounded-lg p-6 space-y-4"
    >
      <header className="flex items-center justify-between gap-4 flex-wrap">
        <div>
          <h2
            id="carbon-card-title"
            className="text-base font-semibold text-ink flex items-center gap-2"
          >
            <span aria-hidden>⚡</span>
            Run carbon profile
          </h2>
          <p className="text-xs text-quiet mt-0.5">
            {region}
            {zone && (
              <>
                {' · '}
                <span className="font-medium text-ink/80">{zone}</span>
              </>
            )}
          </p>
        </div>
        <FreshnessLabel datetime={datetime} stale={stale} />
      </header>

      {stale && <StaleBanner />}

      <div className="flex items-baseline gap-6 flex-wrap">
        <Intensity value={intensity} dimmed={stale} />
        {!stale && renewablePct != null && (
          <Pill label="renewable" value={renewablePct} tone="green" />
        )}
        {!stale && fossilFreePct != null && (
          <Pill
            label="fossil-free"
            value={fossilFreePct}
            tone="teal"
            tooltip="Includes nuclear. Fossil-free = renewable + nuclear; values above renewable% are nuclear-driven."
          />
        )}
      </div>

      {!stale && breakdown && Object.keys(breakdown).length > 0 && (
        <StackedBar breakdown={breakdown} />
      )}

      <footer className="text-xs text-quiet pt-2 border-t border-ink/10">
        Consumption-mix intensity ·{' '}
        <a
          href="https://www.electricitymaps.com/"
          target="_blank"
          rel="noopener noreferrer"
          className="underline hover:text-ink"
        >
          Data: Electricity Maps
        </a>
      </footer>
    </section>
  )
}

// ── Intensity (the prominent number) ─────────────────────────────────────

function Intensity({
  value,
  dimmed,
}: {
  value: number | null
  dimmed: boolean
}) {
  if (value == null) {
    return (
      <p className="text-2xl text-quiet">
        — <span className="text-base text-quiet">gCO₂/kWh</span>
      </p>
    )
  }
  return (
    <p
      className={
        'text-3xl tabular-nums ' +
        (dimmed ? 'text-quiet' : 'text-ink font-semibold')
      }
    >
      {formatIntensity(value)}{' '}
      <span className="text-base font-normal text-ink/70">gCO₂/kWh</span>
    </p>
  )
}

// ── Renewable / fossil-free pills ────────────────────────────────────────

function Pill({
  label,
  value,
  tone,
  tooltip,
}: {
  label: string
  value: number
  tone: 'green' | 'teal'
  tooltip?: string
}) {
  const toneClass =
    tone === 'green' ? 'bg-emerald-50 text-emerald-900 ring-emerald-200' : 'bg-teal-50 text-teal-900 ring-teal-200'
  return (
    <span
      className={`inline-flex items-baseline gap-1 rounded-full px-3 py-1 text-sm ring-1 ${toneClass}`}
      title={tooltip}
    >
      <span className="font-semibold tabular-nums">
        {formatPct(value)}
      </span>
      <span className="text-xs">{label}</span>
    </span>
  )
}

// ── Stacked horizontal bar ───────────────────────────────────────────────

// WCAG AA contrast verified against white background. Palette chosen for
// (a) intuitive associations (hydro→blue, solar→amber, nuclear→cyan),
// (b) accessible by hue + value, not red/green only.
const SOURCE_COLORS: Record<string, string> = {
  hydro: '#1e6091',
  wind: '#5e9c76',
  solar: '#d97706',
  nuclear: '#0e7490',
  biomass: '#65a30d',
  geothermal: '#9a3412',
  gas: '#a16207',
  coal: '#525252',
  oil: '#7c2d12',
  'hydro-discharge': '#3b82f6',
  'battery-discharge': '#a855f7',
  unknown: '#6b7280',
  other: '#6b7280',
}

const SOURCE_LABELS: Record<string, string> = {
  hydro: 'Hydro',
  wind: 'Wind',
  solar: 'Solar',
  nuclear: 'Nuclear',
  biomass: 'Biomass',
  geothermal: 'Geothermal',
  gas: 'Gas',
  coal: 'Coal',
  oil: 'Oil',
  'hydro-discharge': 'Hydro storage',
  'battery-discharge': 'Battery',
  unknown: 'Unknown',
  other: 'Other',
}

const MAX_VISIBLE_SOURCES = 5

function StackedBar({ breakdown }: { breakdown: PowerBreakdown }) {
  const segments = prepareSegments(breakdown)
  const totalKnown = segments.reduce((s, x) => s + x.pct, 0)
  const remainder = Math.max(0, 100 - totalKnown)

  return (
    <div>
      <div
        role="img"
        aria-label={
          'Power source breakdown: ' +
          segments.map((s) => `${s.label} ${formatPct(s.pct)}`).join(', ')
        }
        className="h-3 w-full rounded overflow-hidden flex bg-gray-100"
      >
        {segments.map((s) => (
          <div
            key={s.key}
            style={{ width: `${s.pct}%`, backgroundColor: s.color }}
            title={`${s.label} ${formatPct(s.pct)}`}
          />
        ))}
        {remainder > 0.5 && (
          <div
            style={{
              width: `${remainder}%`,
              backgroundImage:
                'repeating-linear-gradient(45deg, #e5e7eb, #e5e7eb 4px, #f3f4f6 4px, #f3f4f6 8px)',
            }}
            title={`Imports / not measured ${formatPct(remainder)}`}
          />
        )}
      </div>


      <ul className="flex flex-wrap gap-x-4 gap-y-1 mt-2 text-xs text-ink/80">
        {segments.map((s) => (
          <li key={s.key} className="inline-flex items-center gap-1.5">
            <span
              aria-hidden
              className="w-2.5 h-2.5 rounded-sm inline-block"
              style={{ backgroundColor: s.color }}
            />
            <span>
              <span className="font-medium">{s.label}</span>{' '}
              <span className="tabular-nums">{formatPct(s.pct)}</span>
            </span>
          </li>
        ))}
        {remainder > 0.5 && (
          <li className="inline-flex items-center gap-1.5">
            <span
              aria-hidden
              className="w-2.5 h-2.5 rounded-sm inline-block border border-ink/20"
              style={{
                backgroundImage:
                  'repeating-linear-gradient(45deg, #e5e7eb, #e5e7eb 4px, #f3f4f6 4px, #f3f4f6 8px)',
              }}
            />
            <span>
              <span className="font-medium text-quiet">Imports / not measured</span>{' '}
              <span className="tabular-nums">{formatPct(remainder)}</span>
            </span>
          </li>
        )}
      </ul>
    </div>
  )
}

interface Segment {
  key: string
  label: string
  color: string
  pct: number
}

// Sorts sources by percentage descending, keeps the top N visible, and
// rolls the long tail of unknown / small sources into a single "Other"
// bucket so the bar stays legible even when ElectricityMap returns 10+
// keys.
function prepareSegments(breakdown: PowerBreakdown): Segment[] {
  const entries = Object.entries(breakdown)
    .filter(([, v]) => v > 0)
    .sort((a, b) => b[1] - a[1])

  if (entries.length <= MAX_VISIBLE_SOURCES) {
    return entries.map(([k, v]) => ({
      key: k,
      label: SOURCE_LABELS[k] ?? capitalize(k),
      color: SOURCE_COLORS[k] ?? SOURCE_COLORS.unknown,
      pct: v,
    }))
  }

  const visible = entries.slice(0, MAX_VISIBLE_SOURCES)
  const rest = entries.slice(MAX_VISIBLE_SOURCES)
  const otherPct = rest.reduce((s, [, v]) => s + v, 0)
  const segments = visible.map(([k, v]) => ({
    key: k,
    label: SOURCE_LABELS[k] ?? capitalize(k),
    color: SOURCE_COLORS[k] ?? SOURCE_COLORS.unknown,
    pct: v,
  }))
  if (otherPct > 0) {
    segments.push({
      key: 'other',
      label: SOURCE_LABELS.other,
      color: SOURCE_COLORS.other,
      pct: otherPct,
    })
  }
  return segments
}

// ── Freshness / stale banner ─────────────────────────────────────────────

function FreshnessLabel({
  datetime,
  stale,
}: {
  datetime: string | null
  stale: boolean
}) {
  if (stale) {
    return (
      <span className="text-xs font-medium text-amber-800 bg-amber-50 ring-1 ring-amber-200 rounded px-2 py-0.5">
        Cached estimate
      </span>
    )
  }
  if (datetime == null) return null
  const ms = Date.parse(datetime)
  if (Number.isNaN(ms)) return null
  const rel = formatRelativeTime(Date.now() - ms)
  return (
    <span
      className="text-xs text-quiet"
      title={datetime}
    >
      Updated {rel}
    </span>
  )
}

function StaleBanner() {
  return (
    <p
      role="alert"
      className="text-sm text-amber-900 bg-amber-50 border border-amber-300 rounded px-3 py-2"
    >
      <span className="font-medium">Cached estimate.</span> ElectricityMap was
      unreachable at submit time; carbon intensity is a conservative regional
      default and live breakdown is unavailable.
    </p>
  )
}

// ── Formatting helpers ───────────────────────────────────────────────────

function formatIntensity(g: number): string {
  return Number.isInteger(g) ? String(g) : g.toFixed(1)
}

function formatPct(p: number): string {
  if (p >= 10) return `${p.toFixed(0)}%`
  if (p >= 1) return `${p.toFixed(1)}%`
  return `${p.toFixed(2)}%`
}

function formatRelativeTime(deltaMs: number): string {
  const sec = Math.max(0, Math.floor(deltaMs / 1000))
  if (sec < 60) return 'just now'
  const min = Math.floor(sec / 60)
  if (min < 60) return `${min} min ago`
  const hr = Math.floor(min / 60)
  if (hr < 24) return `${hr} hr ago`
  const days = Math.floor(hr / 24)
  return `${days} day${days === 1 ? '' : 's'} ago`
}

function capitalize(s: string): string {
  return s.length === 0 ? s : s[0].toUpperCase() + s.slice(1)
}

// Zone isn't carried at the top level of RequestResult (only intensity is);
// the zone lives in the RunningResponse.carbon block on 409 and is preserved
// only through the FE's running-screen state. To keep the result card
// self-contained, infer the zone from the region (us-west-2 → BPAT) — the
// only mapping the backend currently uses. If subtask 16 adds zone at the
// top level later, this becomes a simple field read.
function inferZone(result: RequestResult): string | null {
  if (result.region === 'us-west-2') return 'US-NW-BPAT'
  return null
}
