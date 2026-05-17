# Audit note — Subtask 03: smoke_test.sh `--mesh` plumbing + pyproject deps + green-smoke validation

## 1. Headline

**Paid smoke is NOT green.** The three spec'd edits all landed (smoke_test.sh
step_translate `--mesh` plumbing + pyproject.toml deps), and the pipeline now
reaches **4.5 of 6 steps** before halting (translate ✓ → mesh ✓ → solve ✓ →
foamPostProcess ✓ → render's foamToVTK ✓ → render's VTK glob ✗). Three
user-authorized scope expansions were made during execution as each failure
surfaced a new latent bug: (a) `value_check` didn't accept `--mesh`; (b)
translator was using Haiku and user observed hallucinations, requested Sonnet;
(c) `run_render.py` shelled out to `docker` from inside the container. After
fixing each, a new latent bug emerged downstream. The current blocker is the
4th in the chain — `run_render.py:70` globs for `case_*.vtk` because in
Docker-mode the case dir was mounted at `/case`; in native mode foamToVTK
names the file after the actual case_dir basename, so the glob fails.

Per the user's "hard stop on next bug" directive (after the render-fix authorization),
no further iterations were attempted. **Cost spent: ~$0.17 of bumped $0.30 cap**
(estimated; exact figures lost when --rm container exited). Deploy/ unit tests
still pass (34/34 — no regressions from dev/ edits).

## 2. Per-deliverable summary

| # | Deliverable | Status | Notes |
|---|---|---|---|
| 1 | Patch `dev/scripts/smoke_test.sh:step_translate` to pass `--mesh` | ✓ | Approach (ii) — in-line MESH_OVERRIDE resolution inside step_translate, mirroring step_mesh's logic. ~7 lines added; no helper extracted (premature abstraction per generalist primer). Rejected approach (i) because the dispatch loop `step_"$step" "$case_dir" "$timestamp"` would have forced changing every step_* signature. |
| 2 | Add `numpy-stl>=3.0.0` to pyproject.toml `[project.dependencies]` | ✓ | Container rebuild's pip install confirmed `numpy-stl-3.2.0` resolved cleanly. |
| 3 | Add `httpx>=0.27.0` to pyproject.toml `[project.dependencies]` | ✓ | Same — `httpx-0.28.1` installed. The Dockerfile's existing `--break-system-packages pip install numpy-stl httpx` workaround (from subtask 02) is now redundant but harmless. |
| 4 | Re-run paid Docker smoke (green) | ✗ **BLOCKED** | 3 attempts; none green. Each got farther than the last as new latent bugs were fixed. Details in §7. |
| 5 | Confirm `report.pdf` + `assess.json` + `_run_meta.json` in `s3://...smoke-01/` | ⊘ N/A | Smoke didn't reach completion; no outputs to verify. |
| 6 | Re-run `deploy/tests/` (34 expected) | ✓ | `34 passed in 1.20s` — no regressions from any dev/ edit. |
| auth.1 | (user-authorized) `value_check.py` accept `--mesh` | ✓ | Mirrors run_translator.py's `--mesh` contract. Falls back to args.case when unset (preserves backward compat for post-mesh manual invocations). |
| auth.2 | (user-authorized) Switch translator from Haiku to Sonnet | ✓ | User: "haiku hallucinates for this." Edit in `provider_args()`. Memory saved: `feedback_translator_uses_sonnet.md`. Existing in-code Haiku-is-sufficient comment was stale. |
| auth.3 | (user-authorized) `run_render.py` `FISHFLOW_NATIVE_OPENFOAM` gate | ✓ | foamToVTK now invokes natively when env var set; pattern mirrors subtask 01's `openfoam_exec` helper. Fix worked at the foamToVTK level — exposed deliverable-4's third downstream bug (VTK glob pattern). |

## 3. Files touched

Four files modified (the spec authorized 2; the user authorized 2 additional during execution).

| File | Lines (estimate) | Why |
|---|---|---|
| `dev/scripts/smoke_test.sh` | +14 / -1 | Deliverable 1: --mesh plumbing in step_translate (+12 lines); user auth.2: translator Sonnet swap (+2 lines comment delta); user auth.1: mesh_args also passed to value_check call (-1 / +1). |
| `dev/pyproject.toml` | +2 / -0 | Deliverables 2 + 3: two new dep lines. |
| `dev/fishflow/translate/value_check.py` | +9 / -1 | User auth.1: optional `--mesh` argparse argument + descriptors_dir resolution. Preserves backward compat for callers who don't pass `--mesh`. |
| `dev/scripts/run_render.py` | +9 / -2 | User auth.3: FISHFLOW_NATIVE_OPENFOAM branch around foamToVTK invocation. |

**Memory file created (not part of repo):**
- `~/.claude/projects/.../memory/feedback_translator_uses_sonnet.md` — durable record of the Haiku-vs-Sonnet preference so future sessions don't default back to Haiku.

**Not modified (sanity confirmations):**
- No `deploy/` files touched. `git status deploy/` clean modulo subtask 02's prior untracked additions.
- No threshold/prompt/knowledge edits — `git status dev/knowledge/` shows no changes.
- `dev/scripts/run_translator.py:253-263` has the same nested-Docker bug behind `--validate` (latent — not exercised in this pipeline; flagged in §5).

## 4. Deviations from scope

### User-authorized scope expansions during execution
Three edits beyond the spec's "three concrete edits" were each authorized by the user via real-time AskUserQuestion or direct instruction:

1. **`value_check.py` accept `--mesh`** — surfaced after the first paid run. The translate LLM call succeeded ($0.0227 Haiku), exposing that value_check (the post-translator canonical-values verifier inside step_translate) crashed loading `geometric_descriptors.json` from case_dir before step_mesh had a chance to copy it. User picked "Real fix: edit value_check.py to accept --mesh" from the surfaced options.

2. **Translator → Sonnet swap** — user instruction mid-run: "We should be using sonnet, haiku hallucinates for this." Edit applied to `provider_args()`. Cost implication flagged before re-run; user understood the $0.20 → $0.30 cap bump (option chosen later) covered the cost change.

3. **`run_render.py` `FISHFLOW_NATIVE_OPENFOAM` gate** — surfaced after the second paid run. Translate + mesh + solve all succeeded for the first time; render crashed because `subprocess.call(["docker", ...])` from inside the OpenFOAM container has no docker binary. Same pattern subtask 01 fixed for smoke_test.sh, but in Python. User picked "Sweep + fix + bump cap" from the surfaced options.

### Spec deviations not authorized
None. Every edit traces to either a spec deliverable or a user-authorized expansion.

## 5. Open questions / follow-ups

### BLOCKER for next subtask (highest priority)

**`run_render.py:70` glob pattern assumes Docker-mode VTK file naming.** Pre-existing bug, now exposed:
```python
vtk_files = sorted(glob.glob(str(case_dir / "VTK" / "case_*.vtk")))
```
In Docker mode, case_dir is mounted at `/case` inside the container so foamToVTK writes `VTK/case_<time>.vtk` → glob matches. In native mode, the case_dir is `/tmp/.fishflow/.tmp/pipeline_<ts>/` so foamToVTK writes `VTK/pipeline_<ts>_<time>.vtk` → glob fails with `ERROR: no VTK files found`. **Two equally-OK fixes:**
- **(A) Permissive glob:** change to `glob.glob(str(case_dir / "VTK" / f"{case_dir.name}_*.vtk"))` or `glob.glob(str(case_dir / "VTK" / "*_*.vtk"))` (excluding patch subdir files via `if not Path(p).parent.name in ("inlet", "outlet", "walls")`). One-line plus filter.
- **(B) Pin foamToVTK output name:** pass `-name case` to foamToVTK so it always writes `VTK/case_<time>.vtk` regardless of dir basename. One arg added; matches existing glob exactly.

Either fix should land in a follow-up generalist subtask (call it subtask 04 — `_render_vtk_glob_native_fix.md`). Estimated effort: 15 min, $0 (no paid runs needed — foamToVTK is local compute, can be exercised with a saved case dir if one exists).

### Latent bug for the same future subtask

**`dev/scripts/run_translator.py:253-263` shells out to `docker` from `_run_in_container`.** Same nested-Docker problem as the render fix. Only called from `if args.validate:` (lines 151-157), which our pipeline doesn't trigger. Latent — not currently exercised — but should get the same `FISHFLOW_NATIVE_OPENFOAM` gate for consistency and to prevent surprise when someone uses `--validate` inside the container.

### Spec-level follow-ups
- **`dev/scripts/foam.sh:33`** — interactive ad-hoc wrapper `docker run --rm -it`. Same Fargate constraint applies (already flagged in subtask 01 audit). Out of scope; mention for the next sweep.
- **Local-smoke-needs-BYOM-preprocessing-step gap** — Audit 02 §5 observed that HANDOFF.md §5's canonical local example (`scripts/smoke_test.sh --pipeline --input ... --mesh meshes/<dir>/ -y`) likely fails without BYOM preprocessing first, because `meshes/<dir>/` is a bare STL. The AWS-side run preprocesses; the local-side runner doesn't. After the green smoke lands, a future subtask should add a `--byom-preprocess` flag (or a small wrapper) so the local README example works end-to-end.

### Per-deliverable cost-anchor refresh
- HANDOFF.md §1 quotes "~$0.05-0.07 per full run" — that anchor is **outdated** with the Sonnet translator change. Real cost is now ~$0.15-0.20 per run (Sonnet translate ~$0.07-0.10 + Sonnet assess ~$0.05-0.10). Next subtask spec author should re-anchor.

### Test coverage gap
- No automated regression test exists for the `FISHFLOW_NATIVE_OPENFOAM` mode end-to-end. Hard to test without OpenFOAM on a dev laptop. Worth considering: a tests/test_smoke_test_native_mode.sh that exercises only the script's gating logic (no real foam commands), or a containerized integration test that runs against a tiny pre-computed case dir.

## 6. Paid-run accounting

| Item | Amount |
|---|---|
| Initial spec budget cap | $0.20 |
| User-authorized bump (after 2nd attempt) | $0.30 |
| **Total spent (estimated)** | **~$0.17** |
| Remaining vs bumped cap | ~$0.13 |

Three paid `docker run` attempts this session. Per-attempt:

| # | Translator model | Pipeline reached | LLM cost (translate) | Cost (assess) | Total per-run |
|---|---|---|---|---|---|
| 1 | Haiku 4.5 | translate ✓ → value_check ✗ | $0.0227 (observed, in tail output) | not reached | $0.0227 |
| 2 | Sonnet 4.5 | translate ✓ → mesh ✓ → solve ✓ → render ✗ (docker not found) | ~$0.07 (estimated from token count similar to attempt 1: 9401 in / 2656 out × Sonnet $3/M+$15/M) | not reached | ~$0.07 |
| 3 | Sonnet 4.5 | translate ✓ → mesh ✓ → solve ✓ → render's foamToVTK ✓ → render's glob ✗ | ~$0.07 (estimated, same token shape) | not reached | ~$0.07 |
| | | | | **Total** | **~$0.17** |

Assess (the expensive Sonnet leg) was never reached. Estimated assess cost when it does run: $0.05-0.10 (larger prompt: metrics + species thresholds + plate captions). So the next attempt — once the VTK glob is fixed — costs ~$0.13-0.18 for a full pipeline.

Exact translate costs for attempts 2 and 3 are estimates because `--rm` cleaned up the container before I could read the structured JSON logs. The per-attempt token count is anchored to attempt 1's observed 12057 tokens at similar prompt structure. Lossy but defensible — if the user wants exact figures, OpenRouter dashboard has them.

## 7. Green-smoke evidence

**Smoke is NOT green. No outputs exist in S3 to capture.**

```bash
aws s3 ls s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/ --region us-west-2
# observed: (empty — no files written; pipeline always halted before deploy/handlers/pipeline/run.py upload_outputs)
```

What the pipeline DID achieve (3rd attempt, partial trace):

```
==> FishFlow pipeline run
    Run timestamp: 2026-05-17T030110Z
    Steps:         translate mesh solve render assess report

── Step 1/6: translate ───────────────────────────────
    ✓ Sonnet 4.5 called: 12 case files generated
    ✓ value_check verified canonical derived values

── Step 2/6: mesh ───────────────────────────────────
    ✓ blockMesh → snappyHexMesh → topoSet_slice → subsetMesh
    ✓ collapse_to_slab → topoSet → createPatch → strip_empty_patches
    ✓ restamp_patch frontAndBack wall → empty
    ✓ checkMesh: passed with warnings

── Step 3/6: solve ──────────────────────────────────
    ✓ foamRun -solver incompressibleFluid → t=500s, residuals converging
    ✓ foamPostProcess: vorticity, mag(vorticity), Q-criterion
    Wall clock: 22s

── Step 4/6: render ─────────────────────────────────
    ✓ foamToVTK -latestTime (native, via FISHFLOW_NATIVE_OPENFOAM=1)
    ✗ ERROR: no VTK files found in /tmp/.fishflow/.tmp/pipeline_2026-05-17T030110Z/VTK/ after foamToVTK
        ← run_render.py:70 globs for "case_*.vtk", file is "pipeline_2026-05-17T030110Z_500.vtk"

== Step 'render' FAILED (exit 1). Stopping pipeline.
```

Verdict not extractable — no `assess.json` was ever written (assess step never ran). The `_provisional` / `_scaffold_state` flag preservation is therefore also unverified end-to-end (a concern documented in the spec's hard constraints). Once the VTK glob fix lands, the next attempt should produce all three files and the verdict label can be captured from `assess.json`'s top-level `verdict` field.

## 8. How to verify

Run from repo root. Bracketed values are observed.

**Static gate (still passes after all edits):**
```bash
bash -n dev/scripts/smoke_test.sh                              # [observed: exit 0]
FISHFLOW_NATIVE_OPENFOAM=1 bash -n dev/scripts/smoke_test.sh   # [observed: exit 0]
grep -cE '^[^#]*\bdocker run\b' dev/scripts/smoke_test.sh      # [observed: 1 — only the openfoam_exec helper]
python3 -m py_compile dev/scripts/run_render.py                # [observed: exit 0]
python3 -m py_compile dev/fishflow/translate/value_check.py    # [observed: exit 0]
```

**pyproject.toml has both new deps:**
```bash
grep -E 'numpy-stl|httpx' dev/pyproject.toml
# [observed:
#     "numpy-stl>=3.0.0",
#     "httpx>=0.27.0",]
```

**Translator now uses Sonnet:**
```bash
grep -A1 '^provider_args()' dev/scripts/smoke_test.sh | head -10
# [observed: comment says "Translator: Sonnet. Haiku ... produced hallucinations on this task"
#            model: anthropic/claude-sonnet-4.5]
```

**value_check accepts --mesh:**
```bash
grep -n 'mesh' dev/fishflow/translate/value_check.py | head -10
# [observed:
#   229:    p.add_argument("--mesh", type=Path, default=None,
#   245:    descriptors_dir = args.mesh if args.mesh is not None else args.case]
```

**run_render.py has the native gate:**
```bash
grep -n 'FISHFLOW_NATIVE_OPENFOAM' dev/scripts/run_render.py
# [observed:
#   57:    # FISHFLOW_NATIVE_OPENFOAM=1 invokes foamToVTK directly ...
#   60:    if os.environ.get("FISHFLOW_NATIVE_OPENFOAM") == "1":]
```

**Container rebuild succeeded (image present, fresh SHA):**
```bash
docker image ls fishflow-dev-pipeline:local --format '{{.Repository}}:{{.Tag}} {{.Size}} {{.ID}}'
# [observed: fishflow-dev-pipeline:local 4.11GB <fresh sha post-final-rebuild>]
```

**Paid smoke (reproduce the current failure mode):**
```bash
docker run --rm --platform linux/amd64 \
  -e AWS_REGION=us-west-2 -e AWS_DEFAULT_REGION=us-west-2 \
  -e REQUEST_ID=smoke-01 \
  -e INPUT_BUCKET=fishflow-dev-inputs-226996537797 \
  -e OUTPUT_BUCKET=fishflow-dev-outputs-226996537797 \
  -v ~/.aws:/root/.aws:ro \
  fishflow-dev-pipeline:local 2>&1 | tail -15
# [expected, until VTK glob fix lands:
#   Time: 500 (foamToVTK completes, writes pipeline_<ts>_500.vtk)
#   ERROR: no VTK files found in .../VTK/ after foamToVTK
#   ==> Step 'render' FAILED (exit 1). Stopping pipeline.
#   FISHFLOW_PIPELINE_FAILED {"request_id": "smoke-01", "error": "smoke_test.sh exited 1"}]
```

**S3 outputs still empty:**
```bash
aws s3 ls s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/ --region us-west-2
# [observed: no files]
```

**Deploy unit tests pass (no regressions from dev/ edits):**
```bash
python3 -m pytest deploy/tests/ -v --tb=short
# [observed: 34 passed in 1.20s]
```

**After the next subtask applies the VTK glob fix**, the same `docker run ...` above should:
- Reach step 5 (assess) — first time Sonnet biology agent runs in this environment
- Reach step 6 (report) — first PDF generation in this environment
- Land `report.pdf`, `assess.json`, `_run_meta.json` in `s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/`
- Cost ~$0.13-0.18 (Sonnet translate $0.07-0.10 + Sonnet assess $0.05-0.10)

---

Audit note: dev/subtasks/_audit_note_subtask03_smoke_test_mesh_fix.md
