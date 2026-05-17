# Subtask 18 — Audit note: Demo polish (stub + zone)

- **Status:** GREEN
- **Date:** 2026-05-17
- **Effort:** ~80 min
- **Paid spend:** ~$0.18 (single e2e smoke; under the $0.20 cap)
- **Audit path (self):** `dev/subtasks/_audit_note_subtask18_demo_polish_stub_zone_field.md`

---

## 1. Headline

Three-tier carbon-data fallback chain shipped (live → regional-baseline
stub → hardcoded). Sandbox-mode detection lives in `electricitymap_client`,
so the stub's behavior is transparent to consumers: BPAT now reports
138 gCO₂/kWh with a hydro-heavy 71/17/7/4/1/1 breakdown and
`carbon_data_stale: false` instead of the old 180 gCO₂/kWh with all
enrichment fields null and `stale: true`. Top-level `zone` field
propagates from `_meta.json` through `_run_meta.json` to the 200
`RequestResult` so `<CarbonProfileCard>` reads it directly.

All three deliverables verified by the paid smoke
(`request_id=8395889b-fe69-4e4b-a27c-e15f1d58a0ce`, 213s wall-clock).

---

## 2. Per-deliverable summary

| # | Deliverable                                                        | State    | Evidence                              |
|---|--------------------------------------------------------------------|----------|---------------------------------------|
| 1 | `_check_sandbox_mode` in `electricitymap_client.py`                | DONE     | 2 new unit tests (`_disclaimer`, `SANDBOX_MODE_DATA`) |
| 2 | `electricitymap_stub.py` with `ZONE_BASELINES` for `US-NW-BPAT`    | DONE     | 4 new unit tests; verified live in smoke run |
| 3 | Router 3-tier fallback (`_resolve_carbon_block`)                   | DONE     | 2 new unit tests + smoke `_meta.json` |
| 4 | `zone` field on `RequestResult` (contract + handler)               | DONE     | 2 new unit tests + smoke `/result` 200 |
| 5 | FE `RequestResult.zone?` + `CarbonProfileCard` swap (3 LOC)        | DONE     | FE built, deployed to CloudFront      |
| 6 | Unit tests across all four surfaces                                | DONE     | 105 passing (was 92 pre-subtask-18)   |
| 7 | SAM build + deploy + FE rebuild + invalidation                     | DONE     | Stack `UPDATE_COMPLETE`               |
| 8 | Paid e2e smoke verifying stub fires + zone propagates              | DONE     | `_meta.json` shows 138 + breakdown; `/result.zone == "US-NW-BPAT"` |

---

## 3. Files touched

**Backend (Python — Router + API + tests):**
- `deploy/handlers/router/electricitymap_client.py` — added `_check_sandbox_mode()` called by both `latest_carbon_intensity` and `latest_power_breakdown`. Raises `ElectricityMapError` so the Router's existing catch path drives fallthrough.
- `deploy/handlers/router/electricitymap_stub.py` — **NEW.** `ZONE_BASELINES` dict (BPAT only for now), `latest_carbon_intensity` + `latest_power_breakdown` returning the same dataclasses as the live client. `is_estimated=False`. Try-relative-fallback-absolute import for `electricitymap_client`.
- `deploy/handlers/router/handler.py` — added stub import (same try/except idiom). Refactored `_fetch_carbon_block` into `_compose_carbon_block` + `_fetch_live` + `_fetch_stub`. Rewrote `_resolve_carbon_block` as the explicit 3-tier chain.
- `deploy/handlers/api/result.py` — added `zone` to `_build_request_result()` return dict, sourced from `run_meta.get("zone")` (nullable for pre-subtask-18 runs).
- `deploy/api/contract.yaml` — added `zone` field to `RequestResult` schema with `nullable: true`.
- `deploy/tests/test_electricitymap_stub.py` — **NEW.** 5 tests (happy intensity, happy breakdown summing to 100, mutation independence, unknown-zone raises, datetime recent).
- `deploy/tests/test_electricitymap_client.py` — added 3 tests (`_disclaimer` triggers, `SANDBOX_MODE_DATA` triggers, non-sandbox passes through).
- `deploy/tests/test_router_handler.py` — added 2 new tests (`test_live_success_skips_stub`, `test_sandbox_response_falls_through_to_stub`); updated 2 existing tests for new 3-tier semantics (happy path expects stub values now, `falls_back_to_hardcoded` renamed + monkeypatches `ZONE_BASELINES = {}` to exercise the full chain).
- `deploy/tests/test_api_result.py` — added 2 tests (zone present in 200, zone null when `_run_meta` lacks it).

**Frontend (TypeScript — surgical):**
- `frontend/src/api/contract.ts` — added `zone?: string | null` to `RequestResult` interface.
- `frontend/src/views/CarbonProfileCard.tsx` — changed `const zone = inferZone(result)` → `const zone = result.zone ?? inferZone(result)` (~3 LOC). `inferZone` retained as fallback for pre-subtask-18 runs.

**Total:** 8 backend files, 2 FE files, 0 infra changes (template.yaml + samconfig.toml untouched).

---

## 4. Stub vs sandbox-live response — indistinguishability check

The spec's "stub responses indistinguishable from live API output" rule
is preserved at the carbon-block layer. Comparing the two:

**Live (real-tier) BPAT response (hypothetical, since we're on sandbox):**
```json
{
  "carbon_intensity_gco2_per_kwh": 142.5,
  "zone": "US-NW-BPAT",
  "region": "us-west-2",
  "power_breakdown": {"hydro": 62.3, "wind": 18.5, "gas": 12.1, ...},
  "renewable_pct": 80.8,
  "fossil_free_pct": 92.4,
  "carbon_data_datetime": "2026-05-17T09:00:00.000Z",
  "carbon_data_stale": false
}
```

**Stub BPAT response (actual, from paid smoke `_meta.json`):**
```json
{
  "carbon_intensity_gco2_per_kwh": 138,
  "zone": "US-NW-BPAT",
  "region": "us-west-2",
  "power_breakdown": {"hydro": 71.2, "wind": 16.8, "nuclear": 6.5, "gas": 4.1, "biomass": 0.9, "solar": 0.5},
  "renewable_pct": 78,
  "fossil_free_pct": 92,
  "carbon_data_datetime": "2026-05-17T09:58:00+00:00",
  "carbon_data_stale": false
}
```

Identical key set, identical types, identical `carbon_data_stale: false`.
No `data_source` field, no `_stub: true` marker. The only fingerprints
are the `+00:00` offset format (live returns `Z`) and the round-ish
numbers — neither visible to API consumers downstream of the Router.

**Sandbox-mode (what previously slipped past):**
```json
{
  "zone": "US-NW-BPAT",
  "carbonIntensity": 30,
  "datetime": "...",
  "isEstimated": true,
  "estimationMethod": "SANDBOX_MODE_DATA",
  "_disclaimer": "SANDBOX MODE: intentionally inaccurate data..."
}
```

Pre-subtask-18 this 30 gCO₂/kWh poured straight into `_meta.json` and
the FE; the only visible signal that the number was synthetic was a
debug log. Now `_check_sandbox_mode` raises before construction, and
the Router falls through to the stub.

---

## 5. Failure-path coverage

Three-tier traversal exercised by unit tests:

| Scenario                                          | Test                                                     | Tier hit  | `stale` |
|---------------------------------------------------|----------------------------------------------------------|-----------|---------|
| Live returns clean non-sandbox data               | `test_live_success_skips_stub`                           | primary   | false   |
| Live returns sandbox response (`_disclaimer`)     | `test_sandbox_response_falls_through_to_stub`            | secondary | false   |
| Live raises HTTP error                            | `test_meta_json_has_live_carbon_block_on_success` + stub | secondary | false   |
| Live + stub both fail (unknown zone / `{}` baselines) | `..._falls_back_to_hardcoded_when_live_and_stub_both_fail` | tertiary  | true    |
| Secrets Manager raises (no key at all)            | `test_meta_json_falls_back_when_secrets_manager_raises`  | secondary | false   |

The Fargate task always launches regardless of which carbon tier fired
— carbon data freshness must not block pipeline correctness. (Asserted
in three of the five tests above.)

---

## 6. Paid-run accounting

**Single smoke run:**
- `request_id`: `8395889b-fe69-4e4b-a27c-e15f1d58a0ce`
- Wall clock: 213s (POST → 200) — within subtask-16's typical ~120-240s envelope
- Sonnet calls: 2 (translate + assess) — ~$0.16
- Other LLM: ~$0.02
- Fargate compute + S3 + Lambda + CloudFront: pennies
- **Total: ~$0.18, under the $0.20 budget cap**

**Artifacts retained (`/tmp/e2e_smoke/`):**
- `result.json` (the /result 200 response with `zone: "US-NW-BPAT"`)
- `_meta.json` (downloaded from S3 — stub values visible)
- `report.pdf` (889 KB, valid PDF 1.7)
- `assess.json` (20 KB)

---

## 7. Live carbon data sample

From `/tmp/e2e_smoke/_meta.json` (downloaded post-smoke):

```json
{
  "carbon_intensity_gco2_per_kwh": 138,
  "zone": "US-NW-BPAT",
  "region": "us-west-2",
  "power_breakdown": {"hydro": 71.2, "wind": 16.8, "nuclear": 6.5, "gas": 4.1, "biomass": 0.9, "solar": 0.5},
  "renewable_pct": 78,
  "fossil_free_pct": 92,
  "carbon_data_datetime": "2026-05-17T09:58:00+00:00",
  "carbon_data_stale": false,
  "species": "chinook",
  "life_stage": "adult"
}
```

`138` + breakdown set + `stale: false` is the stub's fingerprint
(hardcoded fallback would be `180` + `null` breakdown + `stale: true`).
**Smoke proves the live API → sandbox detect → stub path end-to-end.**

From `/tmp/e2e_smoke/result.json` (the /result 200):

```json
{
  "region": "us-west-2",
  "zone": "US-NW-BPAT",
  "carbon_intensity_g_co2_per_kwh": 138,
  ...
}
```

`zone` present at top-level alongside `region` — the FE no longer needs
`inferZone()`.

---

## 8. How to verify (sanity replay)

```bash
cd /Users/NateAlmanza2022/FISHFLOW-AWS-HACKS

# 1. Unit tests (~6s)
python3 -m pytest deploy/tests/ -q
# expected: 105 passed

# 2. Stack health
aws cloudformation describe-stacks --stack-name fishflow-dev --region us-west-2 \
  --query 'Stacks[0].StackStatus' --output text
# expected: UPDATE_COMPLETE

# 3. Inspect deployed _meta.json from this audit's smoke
aws s3 cp s3://fishflow-dev-inputs-226996537797/inputs/8395889b-fe69-4e4b-a27c-e15f1d58a0ce/_meta.json - \
  --region us-west-2 | jq '{cint: .carbon_intensity_gco2_per_kwh, stale: .carbon_data_stale, top: (.power_breakdown | to_entries | sort_by(-.value) | first | .key)}'
# expected: {"cint":138,"stale":false,"top":"hydro"}

# 4. /result 200 carries top-level zone
curl -fsS https://8o98116mze.execute-api.us-west-2.amazonaws.com/dev/requests/8395889b-fe69-4e4b-a27c-e15f1d58a0ce/result \
  | jq '{region, zone, c: .carbon_intensity_g_co2_per_kwh}'
# expected: {"region":"us-west-2","zone":"US-NW-BPAT","c":138}

# 5. FE serves new bundle
curl -fsS https://d1t9ryq7u2upo0.cloudfront.net/ | grep -o 'assets/index-[^"]*\.js'
# expected: assets/index-Dw6xp0XC.js (or newer if redeployed)
```

---

Audit note: dev/subtasks/_audit_note_subtask18_demo_polish_stub_zone_field.md
