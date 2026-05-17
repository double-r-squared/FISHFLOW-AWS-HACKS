// Canned RequestResult fixtures shaped exactly like deploy/api/contract.yaml's
// RequestResult schema. The not_fish_friendly fixture mirrors the structure
// observed in subtask 05's smoke run:
//   verdict=NOT_FISH_FRIENDLY, 8 drivers, 3 carrying (*...provisional)
//   asterisks in location_hint, scaffold_state=false (chinook is fully audited).
//
// The contract maps the dev/ pipeline's lowercase verdict ("not_fish_friendly")
// and dev/ driver status ("passed" / "failed") to UPPERCASE enum values
// (NOT_FISH_FRIENDLY / PASS / FAIL) — done in the server-side translator
// layer; the frontend sees only the contract shapes.

import type {
  CarbonBlock,
  Driver,
  ProgressBlock,
  RequestResult,
  StepEntry,
  StepName,
} from '../api/contract'

const DRIVERS_NOT_FISH_FRIENDLY: Driver[] = [
  {
    rule: 'burst_swim_max',
    status: 'PASS',
    measured_value: 1.95,
    threshold: 4.6,
    location_hint:
      'Max in-domain velocity 1.95 m/s vs 4.60 m/s burst-swim threshold (margin 73.6%)',
  },
  {
    rule: 'design_max_in_slot',
    status: 'PASS',
    measured_value: 1.95,
    threshold: 3.0,
    location_hint:
      'Slot p95 velocity 1.95 m/s vs 3.00 m/s design max (margin 35.06%)',
  },
  {
    rule: 'sustained_swim_max',
    status: 'PASS',
    measured_value: 1.27,
    threshold: 3.0,
    location_hint:
      'Sustained-exposure region p95 1.27 m/s vs 3.00 m/s sustained-swim threshold (margin 57.77%)',
  },
  {
    rule: 'critical_swim_speed_ucrit',
    status: 'PASS',
    measured_value: 1.45,
    threshold: 2.9,
    location_hint:
      'Pool-traverse p95 1.45 m/s vs 2.90 m/s Ucrit threshold (margin 50.05%)',
  },
  {
    rule: 'pocket_count_minimum',
    status: 'PASS',
    measured_value: 3,
    threshold: 1,
    location_hint:
      '3 valid broader-tier resting pocket(s) detected vs 1 required (user_parameters.biological_pool_count); 1 broader-tier pocket(s) excluded by validity filter (*threshold provisional, pending source review)',
    _provisional: true,
  },
  {
    rule: 'outlet_attraction',
    status: 'FAIL',
    measured_value: 1.79,
    threshold: 2.4,
    location_hint:
      "Outlet patch 'outlet' fails: strongest-band p95 V 1.794 < 2.40 m/s (band p95s: [1.79] m/s; strongest=1.79) (*width threshold provisional, pending source review)",
    _provisional: true,
  },
  {
    rule: 'tke_tolerable_max',
    status: 'PASS',
    measured_value: 0.043,
    threshold: 0.15,
    location_hint:
      'TKE 95th percentile (sustained-exposure proxy) 0.043 J/kg vs 0.150 J/kg threshold (margin 71.27%) (*threshold provisional, pending source review)',
    _provisional: true,
  },
  {
    rule: 'vorticity_threshold_per_s',
    status: 'PASS',
    measured_value: 7.16,
    threshold: 10.0,
    location_hint:
      'Vorticity 95th percentile 7.16 /s vs 10.00 /s threshold (margin 28.35%)',
  },
]

const REPORT_URL = 'mock://report.pdf'
const ASSESS_URL = 'mock://assess.json'

export const FIXTURE_NOT_FISH_FRIENDLY: RequestResult = {
  request_id: '00000000-0000-0000-0000-000000000001',
  verdict: 'NOT_FISH_FRIENDLY',
  confidence: 0.3,
  scaffold_state: false,
  drivers: DRIVERS_NOT_FISH_FRIENDLY,
  report_url: REPORT_URL,
  assess_url: ASSESS_URL,
  region: 'us-west-2',
  carbon_intensity_g_co2_per_kwh: 180,
  run_seconds: 123.12,
}

// Same verdict shape but for a scaffold-state species (e.g., bull_trout):
// confidence is capped at 0.5 per HANDOFF §6, scaffold_state=true triggers
// the screening-only banner above the verdict.
export const FIXTURE_SCAFFOLD_STATE: RequestResult = {
  request_id: '00000000-0000-0000-0000-000000000002',
  verdict: 'MARGINAL',
  confidence: 0.5,
  scaffold_state: true,
  drivers: [
    {
      rule: 'burst_swim_max',
      status: 'PASS',
      measured_value: 2.1,
      threshold: 4.2,
      location_hint:
        'Max in-domain velocity 2.10 m/s vs 4.20 m/s burst-swim threshold (margin 50.0%)',
    },
    {
      rule: 'sustained_swim_max',
      status: 'MARGINAL',
      measured_value: 1.62,
      threshold: 1.80,
      location_hint:
        'Sustained-exposure p95 1.62 m/s vs 1.80 m/s sustained-swim threshold (margin 10.0%; within 20% — flagged MARGINAL) (*threshold provisional, pending source review)',
      _provisional: true,
    },
    {
      rule: 'outlet_attraction',
      status: 'PASS',
      measured_value: 2.6,
      threshold: 2.4,
      location_hint:
        "Outlet patch 'outlet' passes: strongest-band p95 V 2.60 ≥ 2.40 m/s (*width threshold provisional, pending source review)",
      _provisional: true,
    },
  ],
  report_url: REPORT_URL,
  assess_url: ASSESS_URL,
  region: 'us-west-2',
  carbon_intensity_g_co2_per_kwh: 220,
  run_seconds: 119.4,
}

// Used by the mock _failed branch so the error-state UI can be exercised.
// Mirrors the contract's 500-error shape (ApiError).
export const FIXTURE_FAILED = {
  status: 500,
  error: {
    error_code: 'OPENFOAM_DIVERGENCE',
    message:
      'CFD solver did not converge after 1000 iterations. Inspect mesh quality + boundary conditions.',
  },
} as const

export type FixtureKey = 'not_fish_friendly' | 'scaffold_state' | 'failed'

export const FIXTURES: Record<FixtureKey, RequestResult | typeof FIXTURE_FAILED> = {
  not_fish_friendly: FIXTURE_NOT_FISH_FRIENDLY,
  scaffold_state: FIXTURE_SCAFFOLD_STATE,
  failed: FIXTURE_FAILED,
}

// ── Subtask 14 running-response fixtures (carbon + step progression) ──────
//
// The mock backend uses these to build the 6-step progression over ~30s
// while a request is "running." Step durations roughly mirror subtask 05's
// observed wall-clock (translate 28s, mesh 25s, solve 21s, render 14s,
// assess 21s, report 7s) compressed to fit the mock window.

export const STEP_NAMES: StepName[] = [
  'translate',
  'mesh',
  'solve',
  'render',
  'assess',
  'report',
]

// Compressed wall-clock targets — sum ≈ 30s; tunable via setMockRunSeconds().
export const DEFAULT_STEP_TARGET_SECONDS: Record<StepName, number> = {
  translate: 5,
  mesh: 5,
  solve: 6,
  render: 4,
  assess: 6,
  report: 4,
}

// Hardcoded carbon block matching subtask 14's pre-subtask-16 shape:
// cached estimate (stale=true), no breakdown, no live datetime.
export const FIXTURE_CARBON_STALE: CarbonBlock = {
  region: 'us-west-2',
  zone: 'US-NW-BPAT',
  carbon_intensity_gco2_per_kwh: 180,
  carbon_data_stale: true,
  power_breakdown: null,
  renewable_pct: null,
  fossil_free_pct: null,
  carbon_data_datetime: null,
}

// Realistic live-data shape for BPAT (Bonneville Power Administration).
// BPAT is the dominant Pacific Northwest balancing authority and runs
// hydro-heavy; representative mid-day mix per ElectricityMap's public
// data has been ~70% hydro, ~10-15% wind, ~5-10% gas, ~5% nuclear
// (Columbia Generating Station), plus small biomass.
//
// Percentages use the 0-100 scale per subtask 16 §Group A.2 spec ("hydro:
// 62.3"). Note: ElectricityMap's power_breakdown may not sum to exactly
// 100 because flow/import buckets are excluded by default — the FE
// tolerates this and labels accordingly.
export const FIXTURE_CARBON_LIVE: CarbonBlock = {
  region: 'us-west-2',
  zone: 'US-NW-BPAT',
  carbon_intensity_gco2_per_kwh: 152,
  carbon_data_stale: false,
  power_breakdown: {
    hydro: 68.4,
    wind: 13.2,
    gas: 8.1,
    nuclear: 5.6,
    biomass: 2.1,
    solar: 0.8,
  },
  renewable_pct: 84.5,
  fossil_free_pct: 90.1,
  // ~12 minutes before mock-submit instant; tests assert the relative-time
  // formatter renders "12 min ago" against this offset.
  carbon_data_datetime: '2026-05-17T04:48:00Z',
}

// Partial-data shape: power_breakdown is present but renewable_pct +
// fossil_free_pct are null (e.g., ElectricityMap returned the breakdown
// endpoint successfully but the renewable-pct endpoint failed). The
// card should render the breakdown bar but hide the renewable / fossil-
// free pills cleanly.
export const FIXTURE_CARBON_MIXED: CarbonBlock = {
  region: 'us-west-2',
  zone: 'US-NW-BPAT',
  carbon_intensity_gco2_per_kwh: 168,
  carbon_data_stale: false,
  power_breakdown: {
    hydro: 55.0,
    gas: 22.0,
    wind: 12.0,
    nuclear: 6.0,
    coal: 3.0,
    biomass: 1.5,
  },
  renewable_pct: null,
  fossil_free_pct: null,
  carbon_data_datetime: '2026-05-17T04:30:00Z',
}

export type CarbonFixtureKey = 'live' | 'stale' | 'mixed'

export const CARBON_FIXTURES: Record<CarbonFixtureKey, CarbonBlock> = {
  live: FIXTURE_CARBON_LIVE,
  stale: FIXTURE_CARBON_STALE,
  mixed: FIXTURE_CARBON_MIXED,
}

// Merges a CarbonBlock into a RequestResult so the FE renders the
// carbon-profile card consistently across the result × carbon cross-product
// in DemoControls. The result-shape uses the separated field name
// (carbon_intensity_g_co2_per_kwh); the CarbonBlock uses the compressed
// form (carbon_intensity_gco2_per_kwh). Both stay as-is per subtask 16 —
// this helper bridges the schema split at the only seam that touches both.
export function mergeCarbonIntoResult(
  result: RequestResult,
  carbon: CarbonBlock,
): RequestResult {
  return {
    ...result,
    region: carbon.region,
    carbon_intensity_g_co2_per_kwh: carbon.carbon_intensity_gco2_per_kwh,
    power_breakdown: carbon.power_breakdown,
    renewable_pct: carbon.renewable_pct,
    fossil_free_pct: carbon.fossil_free_pct,
    carbon_data_datetime: carbon.carbon_data_datetime,
    carbon_data_stale: carbon.carbon_data_stale,
  }
}

// Builder used by the mock server (and tests) to synthesize a ProgressBlock
// for a given elapsed-seconds offset. Step indices advance through the
// 6-step pipeline; the elapsed-within-current-step field drives the "X s
// (running)" duration on the in-flight row.
export function buildProgressForElapsed(
  elapsedSeconds: number,
  targets: Record<StepName, number> = DEFAULT_STEP_TARGET_SECONDS,
): ProgressBlock | null {
  // Pre-status window: caller renders the both-null fallback / routing card.
  if (elapsedSeconds < 0) return null

  let cumulative = 0
  const steps: StepEntry[] = []
  let currentIndex = 0
  for (let i = 0; i < STEP_NAMES.length; i++) {
    const name = STEP_NAMES[i]
    const target = targets[name]
    const stepStart = cumulative
    const stepEnd = cumulative + target

    if (elapsedSeconds >= stepEnd) {
      steps.push({
        name,
        status: 'complete',
        started_at: isoFromOffset(stepStart),
        completed_at: isoFromOffset(stepEnd),
        duration_s: target,
      })
      currentIndex = Math.min(i + 1, STEP_NAMES.length - 1)
    } else if (elapsedSeconds >= stepStart) {
      steps.push({
        name,
        status: 'running',
        started_at: isoFromOffset(stepStart),
        completed_at: null,
        duration_s: null,
      })
      currentIndex = i
    } else {
      steps.push({
        name,
        status: 'pending',
        started_at: null,
        completed_at: null,
        duration_s: null,
      })
    }
    cumulative = stepEnd
  }

  return {
    current_step: STEP_NAMES[currentIndex],
    step_index: currentIndex,
    step_count: STEP_NAMES.length,
    steps,
  }
}

// Synthetic timestamps relative to a fixed mock submission instant. The
// FE doesn't currently read absolute times (just status + duration_s);
// this keeps the fixture inspectable in dev tools.
const MOCK_SUBMIT_INSTANT = Date.parse('2026-05-17T05:00:00Z')
function isoFromOffset(seconds: number): string {
  return new Date(MOCK_SUBMIT_INSTANT + seconds * 1000).toISOString()
}
