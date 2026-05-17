// TypeScript types mirroring deploy/api/contract.yaml (OpenAPI 3.0 v0.2-draft).
// Hand-written rather than openapi-typescript-generated because the generator's
// TS peer-dep (5.x) conflicts with the vite scaffold's TS 6.
//
// If the contract changes, mirror the change here. Do NOT redesign — surface
// a Question to the AWS agent if a field feels wrong.

export type LifeStage = 'adult' | 'juvenile'

export type Template = 'vertical_slot'

export type Verdict = 'FISH_FRIENDLY' | 'MARGINAL' | 'NOT_FISH_FRIENDLY'

export type DriverStatus = 'PASS' | 'MARGINAL' | 'FAIL'

// ── Request bodies ─────────────────────────────────────────────────────────

export interface UploadRequest {
  species: string
  life_stage: LifeStage
}

export interface UserParameters {
  water_depth_m: number
  discharge_cms: number
  slope_pct: number
  biological_pool_count: number
}

export interface InputJson {
  user_parameters: UserParameters
  design_question: string
  template: Template
  species: string
  life_stage: LifeStage
}

// ── Response bodies ────────────────────────────────────────────────────────

export interface UploadResponse {
  request_id: string
  stl_upload_url: string
  input_json_upload_url: string
  result_url: string
  expires_in_seconds: number
}

export interface Driver {
  rule: string
  status: DriverStatus
  measured_value?: number
  threshold?: number
  // May contain "(*...provisional...)" asterisks. Preserve verbatim and
  // surface as a tooltip in the UI per aws.md §11.6 / HANDOFF §6.
  location_hint: string
  _provisional?: boolean
}

// Map of source-name → percentage of the zone's generation mix. Source
// names mirror ElectricityMap's lowercase keys: hydro, nuclear, gas, coal,
// oil, wind, solar, biomass, geothermal, hydro-discharge, battery-discharge.
// Per ElectricityMap docs, the map may not sum to exactly 100% because
// import/export flows are excluded by default — render as-is + label.
export type PowerBreakdown = Record<string, number>

export interface RequestResult {
  request_id: string
  verdict: Verdict
  // Capped at 0.5 for scaffold-state species (HANDOFF §6).
  confidence: number
  scaffold_state?: boolean
  drivers?: Driver[]
  report_url: string
  assess_url: string
  region: string
  // Subtask 18: zone propagates from Router-written _meta.json → _run_meta →
  // here. Nullable for pre-subtask-18 runs; CarbonProfileCard falls back to
  // inferZone(result) when null.
  zone?: string | null
  // Null if ElectricityMap was unreachable; pipeline still ran. Field name
  // intentionally uses the separated form (g_co2) on RequestResult; the
  // RunningResponse.carbon block uses the compressed form (gco2) for the
  // same quantity. Per subtask 16 spec: do NOT unify — both stay as-is.
  carbon_intensity_g_co2_per_kwh: number | null
  run_seconds?: number
  // ── subtask 16 carbon enrichment (200-response fields) ──
  // Populated by the Router's _meta.json → pipeline's _run_meta.json →
  // /result 200 path. Null on the stale fallback when ElectricityMap was
  // unreachable; carbon_data_stale=true in that case.
  power_breakdown?: PowerBreakdown | null
  renewable_pct?: number | null
  fossil_free_pct?: number | null
  carbon_data_datetime?: string | null
  carbon_data_stale?: boolean
}

export interface SpeciesCatalogEntry {
  name: string
  life_stages: Array<{
    name: LifeStage
    scaffold_state: boolean
  }>
}

export interface SpeciesCatalog {
  species: SpeciesCatalogEntry[]
}

export interface ApiError {
  error_code: string
  message: string
  details?: Record<string, unknown>
}

// ── 409-while-running enrichment (subtask 14 §Group B) ────────────────────
//
// When /requests/{id}/result returns 409, the body is a RunningResponse, not
// a plain ApiError. It carries two optional blocks the FE renders in
// <RunningView>:
//   - progress: per-step pipeline state. null until the entrypoint has
//     written the first _status.json.
//   - carbon: ElectricityMap routing context. null until the Router has
//     written _meta.json (very first poll, pre-trigger).
//
// Field names + casing mirror subtask 14's documented shape exactly. The
// carbon block is also forward-compatible with subtask 16's live data —
// same field names; live data flips carbon_data_stale to false.

export type StepStatus = 'pending' | 'running' | 'complete' | 'failed'

export type StepName =
  | 'translate'
  | 'mesh'
  | 'solve'
  | 'render'
  | 'assess'
  | 'report'

export interface StepEntry {
  name: StepName
  status: StepStatus
  started_at: string | null
  completed_at: string | null
  duration_s: number | null
}

export interface ProgressBlock {
  current_step: StepName
  step_index: number // 0..5
  step_count: number // always 6 in v1
  steps: StepEntry[]
}

export interface CarbonBlock {
  region: string
  zone: string
  carbon_intensity_gco2_per_kwh: number
  // True when the intensity is a cached/hardcoded fallback (subtask 14).
  // Subtask 16 lands live data + flips this to false; FE renders both
  // shapes identically except for the dimmed "cached estimate" annotation.
  carbon_data_stale: boolean
  power_breakdown: PowerBreakdown | null
  renewable_pct: number | null
  fossil_free_pct: number | null
  carbon_data_datetime: string | null
}

export interface RunningResponse {
  error_code: 'PIPELINE_RUNNING'
  message: string
  progress: ProgressBlock | null
  carbon: CarbonBlock | null
}
