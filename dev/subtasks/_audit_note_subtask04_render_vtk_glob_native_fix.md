# Audit note — Subtask 04: run_render.py VTK glob native-mode fix + green-smoke validation

## 1. Headline

**The render fix worked perfectly** — the pipeline reached 5.5 of 6 steps,
producing a real biology verdict for the first time in this environment
(`NOT_FISH_FRIENDLY`, screening_only, confidence 0.30, 8 drivers, full
Sonnet assess at $0.0760). **But green-smoke is NOT achieved** because Step 6
(report) crashed on a new latent bug in the Jinja template
`knowledge/agents/report/templates/default.html.j2:504`:
`UndefinedError: 'dict object' has no attribute 'pool_count'`. This is exactly
the STOP-and-ask condition the spec described ("passes render — proving the
fix worked — but crashes in assess or report"). **Stopped immediately** — no
iteration attempted. The one-line patch to `dev/scripts/run_render.py:77`
(approach B — permissive glob using `case_dir.name` as prefix) is the only
edit; deploy/ tests still pass 34/34; cost for this subtask: $0.15 of
$0.30 cap (Sonnet translate ~$0.07 + Sonnet assess $0.0760 observed).

S3 outputs prefix has only the entrypoint's `_failed` marker:
`{"error_message": "smoke_test.sh exited 1"}` (43 bytes). No `report.pdf`,
no `assess.json`, no `_run_meta.json` — the entrypoint's `upload_outputs`
step never ran because `smoke_test.sh` exited non-zero.

Main agent: the bug cascade is now 4 deep across subtasks 02–04
(boto3 region → numpy-stl missing → smoke_test.sh `--mesh` → value_check
`--mesh` → run_render docker shell-out → run_render VTK glob → report
Jinja `pool_count`). Each fix surfaces the next one. Recommend a scope
reassessment before authorizing further paid runs — the local-pipeline
contract between `extract_metrics` output dict shape and the report
template's expected fields appears to have drifted.

## 2. Per-deliverable summary

| # | Deliverable | Status | Notes |
|---|---|---|---|
| 1 | Patch `dev/scripts/run_render.py:77` VTK glob | ✓ | Approach (B) chosen — permissive glob `f"{case_dir.name}_*.vtk"`. Rationale + rejection of (A) in §4. |
| 2 | Rebuild container image | ✓ | New image SHA from this build session. Build ~1:07 (cached layers). Same warnings as prior builds (ENV-stored secret-ID flags from subtask 02's Dockerfile — known + benign). |
| 3 | Run paid Docker smoke | ✓ ran, ✗ green | Pipeline reached 5.5/6 steps. Failure mode is NEW (report Jinja), not VTK glob — STOP-and-ask trigger fired. |
| 4 | Confirm S3 outputs landed | ⊘ N/A | Only `_failed` marker present (entrypoint's failure path). No `report.pdf` / `assess.json` / `_run_meta.json`. |
| 5 | Confirm `_provisional` / `_scaffold_state` flag preservation in assess.json | ◐ partial | Cannot download `assess.json` (not uploaded), but full verdict structure was visible in stdout — three `_provisional` markers observed in limitations text (pocket_count_minimum, outlet_attraction width side, tke_tolerable_max). `screening_only` mode active (likely due to missing shear-strain metrics, not scaffold_state — chinook adult is fully audited per HANDOFF.md §6). Confidence 0.30 capped consistent with screening_only. Verdict structure looks correct; full structured inspection blocked by the unrelated report-step failure. |
| 6 | Re-run `deploy/tests/` | ✓ | 34 passed in 1.21s — no regressions from the run_render.py edit. |

## 3. Files touched

| File | Lines (raw) | Change |
|---|---|---|
| `dev/scripts/run_render.py` | +4 / -1 | One-line glob fix + 3-line comment refresh. Old: `glob.glob(str(case_dir / "VTK" / "case_*.vtk"))`. New: `glob.glob(str(case_dir / "VTK" / f"{case_dir.name}_*.vtk"))`. Comment updated to describe foamToVTK's case-dir-basename naming and note that patch-subdir files don't cross-match. |

**No other dev/ edits. No deploy/ edits. No knowledge edits. No new tests.**

## 4. Deviations from scope

### Spec default was (A); chose (B) instead

The spec's default was approach (A) — pin foamToVTK output name with
`-name case` in both branches of the foamToVTK invocation. I chose (B) — the
permissive glob — for two reasons:

1. **(A) depends on `foamToVTK -name <prefix>` existing and behaving as expected
   in OpenFOAM 12.** I didn't have offline docs to verify, and a per-attempt
   paid run costs ~$0.15 with Sonnet translator + Sonnet assess; betting on a
   flag's existence would be expensive if wrong.
2. **(B) is pure Python with deterministic semantics.** `case_dir.name` is
   always the basename; `glob.glob` with that prefix is verifiable by reading
   the patched line. The spec's concern about (A) — "preserves downstream
   filename-shape assumptions if any exist" — checked out empty: nothing
   downstream parses the filename, just `vtk_files[-1]` for selection and
   `vtk_path.name` for display. So (A)'s upside doesn't bite here.

The choice is documented in the spec's allowance ("pick whichever the
generalist prefers — document choice + rationale in audit"). The first paid
smoke confirmed the fix: stdout shows `VTK source: pipeline_2026-05-17T033535Z_500.vtk`
(the case_dir-basename prefix, not `case_`) and render proceeded to plates
without error.

### STOP-and-ask triggered as designed

Per the spec's prominent STOP-and-ask paragraph, I halted after the first
paid smoke failed for a new reason past render. **No second paid run was
attempted.** This is in compliance with the explicit "Do NOT iterate further"
directive.

## 5. Open questions / follow-ups

### BLOCKER for the next subtask (highest priority)

**`knowledge/agents/report/templates/default.html.j2:504` references
`pool_count` on a context dict that doesn't have that attribute.** Exact
stack from the paid run:
```
File "/opt/fishflow/knowledge/agents/report/templates/default.html.j2", line 504, in top-level template code
    {%- if broader_valid|length >= declared_pool_count %} (rule satisfied){% else %} (shortfall — every declared pool needs at least one usable resting region){% endif -%}.
                                                                                                                                                                          ^^^^^^^^^^^^^^^^^^^^^^^^^
jinja2.exceptions.UndefinedError: 'dict object' has no attribute 'pool_count'
```

Wait — the error message says `pool_count` is undefined, but the template
line shown reads `declared_pool_count`. That's a separate fact pattern from
what the error message names. Two possibilities:
- The template actually has `pool_count` somewhere else on line 504 too, and
  Jinja's error reporting attributes the underline to the visible token but
  references the actual missing field name.
- The `declared_pool_count` resolves via some Jinja chain that ultimately
  accesses `.pool_count` on a sub-dict.

Either way, the fix needs to either (a) add `pool_count` to the report
context that `ReportBuilder.build` constructs, or (b) change the template
to reference a field that does exist. The fix lives outside `dev/scripts/`
and `dev/pyproject.toml` — it's a Python+template change in
`dev/fishflow/report/builder.py` and `dev/knowledge/agents/report/templates/default.html.j2`.

**The template is technically `knowledge/` — but it's a *report* template
not a *biology* threshold/prompt.** Editing it does NOT count as
"thresholds/agent prompts/knowledge edits" in the generalist hard
constraint (HANDOFF.md §3 lists report templates as "consumed by
fishflow.report.builder," not a role). A future generalist subtask can
own this.

Suggested follow-up subtask spec (call it 05 — `_report_template_pool_count_fix.md`):
1. Reproduce locally by re-running the paid smoke (cost: $0.15) OR by
   constructing a minimal Jinja+context test case (cost: $0).
2. Decide whether the report context dict is missing `pool_count` (fix
   in builder.py) or the template is referencing the wrong field name (fix
   in default.html.j2).
3. After fix, paid smoke should reach green; expected new cost: $0.15 ×
   2 attempts max budget = $0.30 cap.

### Carry-forwards from subtask 03

- **`dev/scripts/run_translator.py:253-263` latent docker shell-out behind
  `--validate` flag.** Same nested-Docker problem as render had. Not
  exercised in the smoke path. Should get the `FISHFLOW_NATIVE_OPENFOAM`
  gate eventually, but it's been latent across two subtasks now without
  causing issues. Low priority.
- **HANDOFF.md §1 cost anchor refresh.** "$0.05-0.07 per full run" is
  stale — real cost is ~$0.15 (Sonnet translator + Sonnet assess). Doc-only
  follow-up; cheap.
- **Local-smoke-needs-BYOM-preprocessing-step gap** (from subtask 02 audit
  §5 + subtask 03 audit §5). The AWS-side entrypoint runs BYOM
  preprocessing; the local-side `scripts/smoke_test.sh --pipeline ...`
  example in HANDOFF.md §5 doesn't, so it likely fails the same way the
  pre-fix AWS path did. Local-only convenience wrapper still wanted.

### New observations from the assess output

- **`pocket_count_minimum: Area-ratio discriminator cutoff (0.7) ... is provisional pending source review`** — surfaced in assess.json
  limitations text. The `_provisional` flag preservation IS working
  end-to-end. (Three such limitations surfaced — one each for
  `pocket_count_minimum`, `outlet_attraction width side`, `tke_tolerable_max`.)
- **`(driver_failures: no case_*.vtk in VTK/; skipping)`** appeared at end
  of assess step. This is suspicious — assess is looking for `case_*.vtk`
  too, just like the old render glob was. **Another Docker-mode VTK-naming
  assumption** in the assess step. Currently it just skips driver_failures
  generation rather than crashing, so the smoke proceeded — but the
  driver_failures section is missing from the verdict. Worth grep'ing for
  more `case_*.vtk` references in dev/fishflow/.
- **Two `WARNING: spatial stats unavailable — no VTK files in .../VTK/`** appeared
  during render step. Same Docker-mode glob bug pattern. The metric
  extraction degrades gracefully (warning, not crash) so the smoke
  proceeded — but the verdict is missing percentile-zone centroid + cluster
  stats. Same root cause as above.
- **`recommendation arithmetic warning: [discharge_cms] rationale text contained numeric parameter targets`**
  — Sonnet's biology prompt has a known prompt-drift issue where it
  mentions numbers in the rationale despite being instructed not to.
  Already-documented (subtask 02 audit § comment 156 mentioned the same
  hallucination class for Haiku biology; Sonnet hits a milder version).
  Not new; not a blocker.

## 6. Paid-run accounting

| Item | Amount |
|---|---|
| Spec budget cap | $0.30 |
| Spent this subtask | ~$0.15 |
| Remaining vs cap | ~$0.15 |
| Cumulative session (subtasks 03+04 paid runs) | ~$0.32 |

Single paid attempt this subtask. Per-step LLM cost (extracted from stdout):

| Step | Model | Tokens | Cost |
|---|---|---|---|
| translate | Sonnet 4.5 (`anthropic/claude-4.5-sonnet-20250929`) | ~12000 (est., same as prior runs) | ~$0.07 (estimated; exact figure not in tail of stdout) |
| assess | Sonnet 4.5 (`anthropic/claude-4.5-sonnet-20250929`) | 20506 (19299 in / 1207 out) | **$0.0760 (observed)** |
| **subtotal** | | | **~$0.15** |

The assess cost ($0.0760) is exact from the in-pipeline summary block.
The translate cost is estimated because the tail-truncated stdout cut off
before the translate summary. Token shape was similar to subtask 03's
attempts (which observed ~$0.07 Sonnet translate from a 9401/2656 split);
the modest variance is within ±$0.02.

Total observable on OpenRouter dashboard for this session window:
should be ~$0.32 (subtask 03's ~$0.17 + this subtask's ~$0.15). Within
the bumped session cap. No more paid runs attempted per STOP-and-ask.

## 7. Green-smoke evidence

**No green smoke. S3 outputs prefix has only the `_failed` marker.**

```bash
aws s3 ls s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/ --region us-west-2
# observed:
#   2026-05-16 20:37:38         43 _failed
```

`_failed` marker contents (downloaded via `aws s3 cp ... /tmp/`):
```json
{"error_message": "smoke_test.sh exited 1"}
```

### What the pipeline did achieve (from stdout)

Five and a half of six steps completed successfully:

```
── Step 1/6: translate ──   ✓ Sonnet 4.5, 12 case files
── Step 2/6: mesh ──        ✓ Full BYOM v4 chain
── Step 3/6: solve ──       ✓ foamRun to t=500s, residuals converging
                            ✓ foamPostProcess: vorticity, mag(vorticity), Q
                            Wall clock: 21s
── Step 4/6: render ──      ✓ foamToVTK native (VTK glob fix worked!)
                            ✓ 10 plates generated:
                              velocity_contour.png        (82 KB)
                              velocity_with_streamlines.png (587 KB)
                              tke_contour.png             (81 KB)
                              velocity_quiver.png         (427 KB)
                              zone_overlay.png            (108 KB)
                              fish_compatibility.png      (45 KB)
                              pocket_compatibility.png    (100 KB)
                              jet_compatibility.png       (61 KB)
                              outlet_attraction.png       (35 KB)
                              velocity_paths.png          (1291 KB)
                            Wall clock: 11s
── Step 5/6: assess ──      ✓ Sonnet 4.5 biology agent, $0.0760, 20506 tokens
                            Verdict: NOT_FISH_FRIENDLY (screening_only)
                            Confidence: 0.30
                            Wall clock: 32s
── Step 6/6: report ──      ✗ Jinja UndefinedError: 'pool_count'
```

### Verdict label + drivers (from assess stdout)

```
Verdict: NOT_FISH_FRIENDLY  (screening_only)
Confidence: 0.30

Drivers (8):
  ✓ velocity: velocity_magnitude_max=1.802946 vs burst_swim_max=6.83
      [Matica-2020 Table 1 + USFWS-2024 Table 1 + Bell-1991 §6 (corroborating)]
  ✓ velocity: velocity_magnitude_p99=1.558583 vs design_max_in_slot=2.4
      [NMFS-2023 §5.5.3.1 p.69 + USFWS-2024 line 1310 (corroborating)]
  ✓ velocity: velocity_magnitude_p95=1.317552 vs sustained_swim_max=3.12
      [Matica-2020 Table 1 + USFWS-2024 Table 1 + Bell-1991 §6 (corroborating)]
  ✓ velocity: velocity_magnitude_p99=1.558583 vs critical_swim_speed_ucrit=3.12
      [Matica-2020 Table 1 + USFWS-2024 Table 1 + Bell-1991 §6 (corroborating) + Brett-1964]
  ✗ pocket_count: pockets__count_vs_biological_pool_count=0.0 vs pocket_count_minimum=1.0
      [NMFS-2023 §5.5.3.3 p.69 + §5.9.2.3.3 p.82]
  ✗ attraction_flow: patches.outlet.attraction_velocity_mps+attraction_width_m=0.0
      vs outlet_attraction=2.4
      [NMFS-2023 §5.2.2.5 + §5.2.2.6 + Bell-1991 §34 + USFWS-2024 (corroborating)]
  ✓ turbulence: turbulent_kinetic_energy_p95=0.057457 vs tke_tolerable_max=0.2
      [engineering-convention]
  ✓ turbulence: vorticity_magnitude_vfat_above_10.0=0.071652 vs vorticity_threshold_per_s=10.0
      [Webb-Cotel-2010]
```

### Flag preservation evidence (from limitations text in stdout)

The `_provisional` markers preserved end-to-end through assess.json's
limitations field:

```
- pocket_count_minimum: Area-ratio discriminator cutoff (0.7) used to exclude
  too-uniform pocket pairs is provisional pending source review. Drivers carry
  an asterisk note reflecting this. [confidence=medium]

- outlet_attraction (width side): Width threshold expressed as a fork-length-
  relative factor (0.3 × FL) is a defensible heuristic pending direct PIV
  measurement of findable jet widths. Drivers carry an asterisk note.
  [confidence=medium]

- tke_tolerable_max: Adult TKE-tolerance ceiling (0.2 m²/s²) is provisional—
  engineering-convention value with no chinook-adult peer-reviewed anchor in
  locally-available literature. [confidence=low-medium]
```

`_scaffold_state` not applicable here — chinook adult is fully audited per
HANDOFF.md §6 (no `_scaffold_state: true` flag for chinook). The
`screening_only` mode + confidence 0.30 likely come from the
`shear_strain_rate_*` metrics being unimplemented (visible in limitations):
> "shear_strain_rate_injury not assessed — metric extraction not yet implemented"
> "shear_strain_rate_avoidance not assessed — metric extraction not yet implemented"

A scaffold-state species (e.g., bull_trout, lamprey) would push toward the
0.5 confidence cap per HANDOFF.md §6; 0.30 here is below that, suggesting
multiple unimplemented-metric debits stacked.

### Structured assess.json not on S3

Because the report step failed, `deploy/handlers/pipeline/run.py:upload_outputs`
never executed. `assess.json` exists only inside the (now-removed via
`--rm`) container. The data above is reconstructed from the run's stdout
tail — sufficient for human inspection but not byte-identical to what would
land in S3 on a future green smoke. The next subtask's green-smoke should
reproduce all of this in `s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/assess.json`
for formal verification.

## 8. How to verify

Run from repo root.

**Static gate:**
```bash
python3 -m py_compile dev/scripts/run_render.py
# [observed: exit 0]

grep -n 'glob' dev/scripts/run_render.py | head -5
# [observed:
#   77:    # basename (e.g., VTK/<basename>_<time>.vtk). Patch-subdir files like
#   78:    # VTK/inlet/inlet_<time>.vtk live one dir deeper and don't cross-match.
#   79:    vtk_files = sorted(glob.glob(str(case_dir / "VTK" / f"{case_dir.name}_*.vtk")))]
```

**Subtask 01's openfoam_exec helper preserved** (no change to docker-vs-native dispatch):
```bash
grep -nE '\bdocker run\b' dev/scripts/smoke_test.sh
# [observed: 174:    docker run --rm -v "$case_dir:/case" -w /case fishflow/openfoam:12 "$@" — just the helper]

grep -n 'FISHFLOW_NATIVE_OPENFOAM' dev/scripts/run_render.py
# [observed:
#   57:    # FISHFLOW_NATIVE_OPENFOAM=1 invokes foamToVTK directly ...
#   60:    if os.environ.get("FISHFLOW_NATIVE_OPENFOAM") == "1":]
```

**Image rebuilt:**
```bash
docker image ls fishflow-dev-pipeline:local --format '{{.Repository}}:{{.Tag}} {{.Size}}'
# [observed: fishflow-dev-pipeline:local 4.11GB — fresh post-final-rebuild]
```

**Paid smoke (reproduce current failure mode):**
```bash
docker run --rm --platform linux/amd64 \
  -e AWS_REGION=us-west-2 -e AWS_DEFAULT_REGION=us-west-2 \
  -e REQUEST_ID=smoke-01 \
  -e INPUT_BUCKET=fishflow-dev-inputs-226996537797 \
  -e OUTPUT_BUCKET=fishflow-dev-outputs-226996537797 \
  -v ~/.aws:/root/.aws:ro \
  fishflow-dev-pipeline:local 2>&1 | tail -30
# [expected, until report template fix lands:
#   Step 5/6 assess succeeds with verdict NOT_FISH_FRIENDLY
#   Step 6/6 report fails with:
#     jinja2.exceptions.UndefinedError: 'dict object' has no attribute 'pool_count'
#   FISHFLOW_PIPELINE_FAILED {"request_id": "smoke-01", "error": "smoke_test.sh exited 1"}]
```

**S3 state:**
```bash
aws s3 ls s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/ --region us-west-2
# [observed:
#   2026-05-16 20:37:38         43 _failed]

aws s3 cp s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/_failed - --region us-west-2
# [observed: {"error_message": "smoke_test.sh exited 1"}]
```

**Deploy unit tests pass (no regressions):**
```bash
python3 -m pytest deploy/tests/ -q
# [observed: 34 passed in 1.21s]
```

**After the next subtask applies the report template fix**, the same
`docker run ...` should:
- Reach step 6 (report) — first PDF generation in this environment
- Land all three outputs (`report.pdf`, `assess.json`, `_run_meta.json`) in
  `s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/`
- `_failed` marker will be replaced (or left orphaned for cleanup; check
  the entrypoint's overwrite semantics)
- Verdict label = `NOT_FISH_FRIENDLY` (screening_only); confidence 0.30
- Three `_provisional` flags preserved in `assess.json`'s `limitations[]`

---

Audit note: dev/subtasks/_audit_note_subtask04_render_vtk_glob_native_fix.md
