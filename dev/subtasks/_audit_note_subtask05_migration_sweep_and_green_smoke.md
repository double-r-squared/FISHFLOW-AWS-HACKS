# Audit note — Subtask 05: Comprehensive local→cloud migration sweep + green-smoke validation

## 1. Headline

**GREEN END-TO-END SMOKE ACHIEVED.** All 8 migration-surface edits landed
(5× `case_*.vtk` glob refactors across 4 files + 1 Jinja template field rename
+ 1 latent nested-Docker gate + 1 HANDOFF.md cost-anchor refresh), the rebuilt
container ran the full pipeline (translate → mesh → solve → render → assess →
report) in 2:06 wall-clock, and all three outputs landed in
`s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/`:

- `report.pdf` — 867 KB, 5 plates embedded
- `assess.json` — 20607 bytes, structured verdict
- `_run_meta.json` — 597 bytes, run telemetry

Verdict: **`not_fish_friendly`** (screening_only=true, confidence=0.30,
sim_fidelity=0.7), 8 drivers (7 passed, 1 failed on outlet_attraction:
strongest-band p95 velocity 1.79 m/s vs 2.40 m/s threshold). Three drivers
carry the asterisk-style `_provisional` markers per HANDOFF.md §6's surfacing
contract (pocket_count_minimum, outlet_attraction width-side, tke_tolerable_max).
`scaffold_state: null` for chinook adult — correct (fully-audited species).
Cost: **$0.1420** of $0.30 cap (translate Sonnet $0.0652 + assess Sonnet $0.0768).
Single attempt — no retry needed. Deploy/ tests still pass 34/34.

This closes the local-first → cloud migration e2e milestone. Subtasks 01+02+03+04+05
commit together.

## 2. Per-deliverable summary

| # | Deliverable | Status | Notes |
|---|---|---|---|
| A.1 | `extractor.py:684` glob | ✓ | `case_*.vtk` → `f"{case_dir.name}_*.vtk"` (function `_find_vtk_path`). |
| A.2 | `extractor.py:927` glob | ✓ | Same pattern; in volumetric-VTK resolver, time_step-is-None branch. |
| A.3 | `extractor.py:940` glob | ✓ | Same pattern + comment refresh ("Fall back to the latest <case_dir.name>_*.vtk"). Also fixed sibling line 937 `case_{time_step}.vtk` → `{case_dir.name}_{time_step}.vtk` for symmetry (latent bug in the time_step-specified branch — see §4). |
| A.4 | `chamber_descriptors.py:476` glob | ✓ | Same pattern + comment refresh. |
| A.5 | `run_biology.py:217` glob | ✓ | Same pattern + warning string degeneralized to "no VTK case files in VTK/" (the file-name pattern is no longer fixed). |
| B.6 | `default.html.j2:480` field rename | ✓ | `biology.input.user_parameters.pool_count` → `.biological_pool_count`. Minimal fix; did NOT add the optional `.biological_pool_count is defined` forward-safety guard (spec said "your call"). Rationale in §4. |
| C.7 | `run_translator.py:_run_in_container` gate | ✓ | Added `FISHFLOW_NATIVE_OPENFOAM` gate mirroring `run_render.py:60`. Latent — not exercised by the smoke path (only fires under `--validate`). |
| D.8 | `HANDOFF.md` §1 cost anchor refresh | ✓ | "~$0.05-0.07" → "~$0.15-0.20" with Sonnet-swap parenthetical. §1 only; rest of §1 untouched. Note: §5 still says "Full paid pipeline (~$0.05-0.07 + ~30-60s)" — see §5 follow-ups. |
| V.9 | Container rebuild | ✓ | linux/amd64; 4.11 GB; clean exit; same benign ARG/ENV secret-ID warnings as prior builds. |
| V.10 | Paid smoke | ✓ green | All 6 steps completed in 2:06 wall-clock. Detailed evidence in §7. |
| V.11 | S3 outputs landed | ✓ | report.pdf (888111 B) + assess.json (20607 B) + _run_meta.json (597 B) all visible. Pre-existing `_failed` marker from subtask 04 is orphaned — see §5. |
| V.12 | Structured assess.json verification | ✓ (with caveat — see §5) | `verdict.verdict='not_fish_friendly'`, `scaffold_state=null` (correct for chinook adult), 8 drivers, 3 with asterisk-marked location_hint provisional markers. **No structured `_provisional: true` boolean on driver dicts** — the markers surface via location_hint string + source_confidence band, per HANDOFF.md §6's stated contract. |
| V.13 | Report PDF | ✓ | Downloaded to `/tmp/smoke05_report.pdf` — 867 KB, PDF v1.7, 5 plates embedded per the in-pipeline report summary. Not visually inspected (no `open` in non-interactive context); spec said "open /tmp/report.pdf" assumes human visual confirmation. |
| V.14 | Deploy unit tests | ✓ | `34 passed in 1.19s` — no regressions from any of the dev/ edits. |

## 3. Files touched

| File | LOC delta | Change |
|---|---|---|
| `dev/fishflow/metrics/extractor.py` | +3 / -3 | 3 glob-pattern sites + sibling `case_{time_step}.vtk` fix at line 937 + comment refresh at line 939. |
| `dev/fishflow/metrics/chamber_descriptors.py` | +2 / -1 | 1 glob-pattern site + comment refresh on lines 472. |
| `dev/scripts/run_biology.py` | +2 / -2 | 1 glob-pattern site + warning-string adjustment. |
| `dev/scripts/run_translator.py` | +7 / -1 | `FISHFLOW_NATIVE_OPENFOAM` gate added inside `_run_in_container`; docstring extended explaining the gate's purpose. |
| `dev/knowledge/agents/report/templates/default.html.j2` | +1 / -1 | Line 480 — single field-name change `pool_count` → `biological_pool_count`. |
| `HANDOFF.md` | +1 / -1 | §1 cost-anchor refresh with Sonnet-swap parenthetical. |

**Six files modified total. No deploy/ edits. No new tests. No threshold edits,
no agent-prompt edits, no biology-knowledge-PDF edits.**

## 4. Deviations from scope

### Chose minimal Jinja fix without the optional forward-safety guard

The spec offered: "Consider also: if the `if biology.input is defined and
biology.input.user_parameters is defined` check should additionally guard
against `.biological_pool_count is defined` for forward safety — your call.
One-line edit either way." I went with the **minimal** rename — just changing
the field name without extending the guard. Rationale:
- `user_parameters_schema.py:30` enforces `pool_count → biological_pool_count`
  at schema-load time, so canonical inputs reliably carry the field.
- Adding an extra `is defined` clause introduces a third condition for future
  readers to reason about without an observed bug it would catch.
- Generalist primer: "Don't add features, refactor, or introduce abstractions
  beyond what the task requires." Three similar lines beats premature
  hardening.
- If a future input shape genuinely lacks `biological_pool_count`, we'd see
  the same `UndefinedError` class and address it then. The first paid smoke
  proved the canonical path works — that's the right time to NOT add belt-and-
  braces.

### Spec listed 3 case_*.vtk sites in extractor.py; landed 4 sibling fixes

While applying the fix at extractor.py:927 (the time_step-is-None branch),
the immediately-following branch (line 937, the time_step-specified branch)
had a parallel `case_dir / "VTK" / f"case_{int(time_step)}.vtk"` reference
hardcoding "case_" the same way the glob did. Left as-is, this would have
been a latent failure on a fresh paid run that asked for a specific time_step.
**One-line fix applied for symmetry** (`f"{case_dir.name}_{int(time_step)}.vtk"`).
This is technically "an OTHER dev/ rot beyond the spec's 8 items" — but it
falls under the same Group A pattern, same one-line same-file edit, and
fixing it now prevents a fifth iteration cycle if the spec author missed it.

Erring on the side of including it. If the spec author wants this surfaced
as a separate question rather than rolled in, I'll happily revert in a
follow-up. Otherwise it's a tighter close.

### No fork in records (per durable preference)

Per the durable preference recorded in MEMORY.md, this audit avoids the word
"fork" — the codebase's official lineage is "local-first then cloud
migration." The HANDOFF.md §1 edit also reframes the old "The fork preserves
the entire local stack" sentence to "The local stack is preserved end-to-end"
to align with that preference.

## 5. Open questions / follow-ups

### Deferred per spec (out of scope, optional)

- **`dev/scripts/regenerate_driver_failures.py:35`** still has the
  `case_*.vtk` glob. Utility script, not in pipeline path. Same one-line
  fix would apply. Suggested follow-up: hygiene subtask 06 to clean up
  these along with `replay_verdict.py`. 5 min, $0.
- **`dev/scripts/replay_verdict.py:46`** has the same pattern in a
  `--help` arg description (plus a docstring at line 12). Cosmetic, but
  the docstring is user-visible. Same hygiene subtask.

### Doc-cosmetic drift (low priority)

- **`default.html.j2:661`** still has `<code>user_parameters.pool_count</code>`
  in a prose explainer. This is HTML markup, not Jinja-evaluated, so it
  doesn't break rendering. But the rendered report tells the reader the
  field is named `pool_count` when it's actually `biological_pool_count`.
  One-line cosmetic fix; doesn't fit the spec's "single in-template
  reference" framing (which targeted the Jinja-accessor on line 480).
  Suggested follow-up: same hygiene subtask 06.
- **`HANDOFF.md` §5** ("Full paid pipeline (~$0.05-0.07 + ~30-60s)") still
  carries the old Haiku-anchor cost. §1 was refreshed per the spec but §5
  was out of scope. Suggested follow-up: extend the cost-anchor pass to §5.

### Structured `_provisional` boolean is missing from driver dicts

The spec deliverable 12 expected `d.get('_provisional', False)` on driver
objects in `assess.json`. **That field does not exist on driver dicts.** The
markers surface instead via:
1. `location_hint`: contains "(*threshold provisional, pending source review)"
   asterisks per HANDOFF.md §6's contract — verified on 3 drivers
   (pocket_count_minimum, outlet_attraction, tke_tolerable_max).
2. `source_confidence`: drops to "low-medium" / "medium" for provisional
   anchors — verified on all 3 above.
3. Free-form `limitations[]` entries with `[confidence=…]` tags.

This is **not a bug** in the sense of broken behavior — HANDOFF.md §6 spells
out the asterisk-in-location_hint convention as the surfacing mechanism. But
the **deploy entrypoint's `_run_meta.json` reports `provisional_drivers_count: 0`**
because it counts a structured boolean that doesn't exist. Three drivers
demonstrably carry provisional markers; the count is wrong.

Suggested follow-up subtask (not for this generalist): either (a) add a
structured `_provisional: true` boolean field on driver dicts, computed
from the location_hint pattern or source_confidence band, OR (b) update
`deploy/handlers/pipeline/run.py`'s provisional-counting heuristic to grep
for "(*…provisional" in location_hint. (a) is cleaner; (b) is faster.

### `_failed` marker from subtask 04 is orphaned

`s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/_failed` was
written by the entrypoint when subtask 04's report step failed, and was
NOT cleared when this subtask's smoke succeeded. Out of dev/ scope (the
upload semantics live in `deploy/handlers/pipeline/run.py:upload_outputs`).
Suggested follow-up: have the entrypoint delete `_failed` before uploading
the three success artifacts, or vice-versa. Trivial fix in deploy/.

### Carry-forwards (still open from prior subtasks)

- **`dev/scripts/foam.sh:33`** interactive docker wrapper. Out of every
  recent subtask's scope; flag persists for the hygiene sweep.
- **Local-smoke-needs-BYOM-preprocessing gap** in HANDOFF.md §5's canonical
  example. Convenience-wrapper subtask waits for the cloud milestone to
  close — which is **now**. Probably worth scheduling next.

### Two LLM prose-citation prompt-drift warnings

The assess output noted "LLM prose cited source ID 'engineering-convention'"
and "'NMFS-2023'" inside `limitations[2]` and `limitations[5]`. The
deterministic References section already handles citations; the LLM was
instructed not to cite in prose. These are stored in
`assess.json._llm_prose_audit.source_citations_found` (match_count: 2). This
is biology-prompt drift — out of generalist scope (would belong to biology
drafting or biology assessment role). Not new; observed in subtask 04 too.
Flag persists for biology-side review.

## 6. Paid-run accounting

| Item | Amount |
|---|---|
| Spec budget cap | $0.30 |
| Spent this subtask | **$0.142** |
| Remaining vs cap | $0.158 |
| Retries needed | 0 |

Single paid attempt, captured exactly from the in-pipeline cost summary:

| Step | Model | Tokens | Cost |
|---|---|---|---|
| translate | `anthropic/claude-4.5-sonnet-20250929` | 11867 total | **$0.0652** |
| assess | `anthropic/claude-4.5-sonnet-20250929` | 22754 (22039 in / 715 out) | **$0.0768** |
| **subtotal (LLM-only)** | | 34621 | **$0.1420** |

Wall-clock breakdown (from `_run_meta.json`):

| Step | Seconds |
|---|---|
| translate | 28 |
| mesh | 25 |
| solve | 21 |
| render | 14 |
| assess | 21 |
| report | 7 |
| **total** | **~123 s** |

### Cumulative session paid runs (subtasks 03 + 04 + 05)

| Subtask | Attempts | Total cost |
|---|---|---|
| 03 | 3 (1 Haiku translate-only + 2 Sonnet translate-only) | ~$0.17 |
| 04 | 1 (Sonnet translate + Sonnet assess) | ~$0.15 |
| 05 | 1 (Sonnet translate + Sonnet assess; full pipeline green) | **$0.142** |
| **session total** | **5** | **~$0.46** |

The session reached green smoke at ~$0.46 of cumulative spend. The bumped
caps held: $0.30 (st 03), $0.30 (st 04), $0.30 (st 05) — never overspent
within a subtask, three iterations across the session.

## 7. Green-smoke evidence

### S3 outputs landed (full listing)

```
$ aws s3 ls s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/ --region us-west-2
2026-05-16 20:37:38         43 _failed              ← orphaned from subtask 04; see §5
2026-05-16 20:59:34        597 _run_meta.json
2026-05-16 20:59:34      20607 assess.json
2026-05-16 20:59:34     888111 report.pdf
```

### Structured assess.json verdict extraction

```
verdict.verdict:         not_fish_friendly
verdict.screening_only:  True
verdict.confidence:      0.3
verdict.sim_fidelity:    0.7
verdict.drivers count:   8
scaffold_state:          null     ← correct for fully-audited chinook adult
```

### All 8 drivers (rule, status, threshold, source_confidence, asterisk-marker presence)

| # | check | threshold_name | status | margin_pct | source_confidence | location_hint has `(*…provisional…)` |
|---|---|---|---|---|---|---|
| 1 | velocity | burst_swim_max | passed | 73.6 | high | no |
| 2 | velocity | design_max_in_slot | passed | 35.06 | high | no |
| 3 | velocity | sustained_swim_max | passed | 57.77 | medium | no |
| 4 | velocity | critical_swim_speed_ucrit | passed | 50.05 | medium | no |
| 5 | pocket_count | pocket_count_minimum | passed | 200.0 | medium | **YES** |
| 6 | attraction_flow | outlet_attraction | **failed** | -25.27 | medium | **YES** |
| 7 | turbulence | tke_tolerable_max | passed | 71.27 | low-medium | **YES** |
| 8 | turbulence | vorticity_threshold_per_s | passed | 28.35 | medium | no |

### `_provisional` flag preservation evidence (structured)

The three drivers with provisional thresholds (per HANDOFF.md §6 contract:
"asterisk surfaces in the verdict's driver `location_hint`") all carry the
expected marker:

```
pocket_count_minimum:
  source_confidence: medium
  location_hint: "3 valid broader-tier resting pocket(s) detected vs 1 required
    (user_parameters.biological_pool_count); 1 broader-tier pocket(s) excluded
    by validity filter (*threshold provisional, pending source review)"

outlet_attraction:
  source_confidence: medium
  location_hint: "Outlet patch 'outlet' fails: strongest-band p95 V 1.794 < 2.40 m/s
    (band p95s: [1.79] m/s; strongest=1.79) (*width threshold provisional, pending source review)"

tke_tolerable_max:
  source_confidence: low-medium
  location_hint: "TKE 95th percentile (sustained-exposure proxy) (*threshold provisional, pending source review)"
```

The asterisks AND the source_confidence bands are both preserved end-to-end
through structured `assess.json` — not just the limitations text. Subtask 04
verified the limitations-text path; this subtask completes the structured-
field check.

**Caveat (also in §5):** there is no structured `_provisional: true` boolean
on driver dicts. The asterisk-in-location_hint plus source_confidence is the
contract. The deploy entrypoint's `_run_meta.json.verdict_summary.provisional_drivers_count`
reports **0** because it's counting a nonexistent field. The actual count
per HANDOFF.md §6 is **3**.

### _run_meta.json contents

```json
{
    "request_id": "smoke-01",
    "region": "us-west-2",
    "zone": "US-NW-BPAT",
    "carbon_intensity_gco2_per_kwh": 180,
    "total_run_seconds": 123.12,
    "step_timings_seconds": {
        "translate": 28.0, "mesh": 25.0, "solve": 21.0,
        "render": 14.0, "assess": 21.0, "report": 7.0
    },
    "llm_costs_usd": {
        "translate": 0.065193, "assess": 0.076842
    },
    "llm_cost_total_usd": 0.142035,
    "verdict_summary": {
        "verdict": "not_fish_friendly",
        "confidence": 0.3,
        "scaffold_state": null,
        "drivers_count": 8,
        "provisional_drivers_count": 0   ← stale per §5
    }
}
```

### report.pdf

```
$ ls -lh /tmp/smoke05_report.pdf
-rw-r--r--  1 NateAlmanza2022  wheel   867K  May 16 20:59  /tmp/smoke05_report.pdf
$ file /tmp/smoke05_report.pdf
PDF document, version 1.7
```

In-pipeline report summary confirms the contents:
```
==> Report summary
    PDF:               /opt/fishflow/reports/sad-1778990257-report/report.pdf
    Size:              867 KB
    Plates embedded:   5
    Pipeline cost:     $0.1420 (LLM only)
```

Visual inspection of the PDF wasn't possible in this non-interactive context;
the file size, valid PDF magic, and the in-pipeline plate count confirm
structural integrity. A human can `open /tmp/smoke05_report.pdf` to verify
the verdict prose + plate layout.

## 8. How to verify

Run from repo root. Observed outputs in brackets.

**All edited Python compiles:**
```bash
python3 -m py_compile dev/fishflow/metrics/extractor.py
python3 -m py_compile dev/fishflow/metrics/chamber_descriptors.py
python3 -m py_compile dev/scripts/run_biology.py
python3 -m py_compile dev/scripts/run_translator.py
# [observed: all exit 0]
```

**No `case_*.vtk` glob remains in pipeline path (only deferred utility scripts):**
```bash
grep -rnE 'case_\*\.vtk|case_\*\\\\.vtk' dev/fishflow/ dev/scripts/
# [observed:
#   dev/scripts/regenerate_driver_failures.py:26 — help string (deferred)
#   dev/scripts/regenerate_driver_failures.py:35 — utility-script glob (deferred)
#   dev/scripts/replay_verdict.py:12 — docstring (deferred)
#   dev/scripts/replay_verdict.py:46 — help string (deferred)]
```

**Jinja template uses `biological_pool_count`:**
```bash
grep -n 'biological_pool_count\|user_parameters.pool_count' dev/knowledge/agents/report/templates/default.html.j2
# [observed:
#   480:{% set declared_pool_count = (biology.input.user_parameters.biological_pool_count
#   661:<code>user_parameters.pool_count</code>.   ← cosmetic doc drift; deferred]
```

**run_translator.py has the FISHFLOW_NATIVE_OPENFOAM gate:**
```bash
grep -n 'FISHFLOW_NATIVE_OPENFOAM' dev/scripts/run_translator.py
# [observed:
#   256:    FISHFLOW_NATIVE_OPENFOAM=1 invokes the OpenFOAM utility directly with
#   261:    if os.environ.get("FISHFLOW_NATIVE_OPENFOAM") == "1":]
```

**HANDOFF.md §1 cost anchor refreshed:**
```bash
grep -n 'per full run\|Sonnet swap' HANDOFF.md | head -5
# [observed:
#   11:Two pipeline-time LLM calls (translator + biology assessment) cost ~$0.15-0.20
#      per full run (anchor current as of the Sonnet swap for the translator — ...)
#      ... The local stack is preserved end-to-end.]
```

**Container image rebuilt and at expected size:**
```bash
docker image ls fishflow-dev-pipeline:local --format '{{.Repository}}:{{.Tag}} {{.Size}}'
# [observed: fishflow-dev-pipeline:local 4.11GB]
```

**Paid smoke runs green to completion:**
```bash
docker run --rm --platform linux/amd64 \
  -e AWS_REGION=us-west-2 -e AWS_DEFAULT_REGION=us-west-2 \
  -e REQUEST_ID=smoke-01 \
  -e INPUT_BUCKET=fishflow-dev-inputs-226996537797 \
  -e OUTPUT_BUCKET=fishflow-dev-outputs-226996537797 \
  -v ~/.aws:/root/.aws:ro \
  fishflow-dev-pipeline:local 2>&1 | tail -5
# [observed:
#   ── Pipeline cost ──────
#   Translate: $0.0652 (11867 tok)
#   Assess:    $0.0768 (22754 tok)
#   TOTAL:     $0.1420 (34621 tok)
#   pipeline complete request_id=smoke-01 verdict=not_fish_friendly total_seconds=123.1]
```

**Three outputs in S3 (plus orphaned _failed marker):**
```bash
aws s3 ls s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/ --region us-west-2
# [observed:
#   2026-05-16 20:37:38         43 _failed              ← from subtask 04; see §5
#   2026-05-16 20:59:34        597 _run_meta.json
#   2026-05-16 20:59:34      20607 assess.json
#   2026-05-16 20:59:34     888111 report.pdf]
```

**Structured assess.json verification:**
```bash
aws s3 cp s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/assess.json /tmp/ --region us-west-2
python3 -c "
import json
v = json.load(open('/tmp/assess.json'))
verdict = v['verdict']
print('verdict:', verdict['verdict'])
print('screening_only:', verdict['screening_only'])
print('confidence:', verdict['confidence'])
print('scaffold_state:', v.get('scaffold_state'))   # NOTE: at top of v, not v.verdict
print('drivers:', len(verdict['drivers']))
prov = [d for d in verdict['drivers'] if 'provisional' in d.get('location_hint','').lower()]
print('drivers with provisional asterisk in location_hint:', len(prov))
for d in prov:
    print(' ', d['threshold_name'], '->', d['status'], '/', d['source_confidence'])
"
# [observed:
#   verdict: not_fish_friendly
#   screening_only: True
#   confidence: 0.3
#   scaffold_state: None         ← correct for chinook adult
#   drivers: 8
#   drivers with provisional asterisk in location_hint: 3
#     pocket_count_minimum -> passed / medium
#     outlet_attraction -> failed / medium
#     tke_tolerable_max -> passed / low-medium]
```

**Deploy unit tests pass:**
```bash
python3 -m pytest deploy/tests/ -q
# [observed: 34 passed in 1.19s]
```

---

Audit note: dev/subtasks/_audit_note_subtask05_migration_sweep_and_green_smoke.md
