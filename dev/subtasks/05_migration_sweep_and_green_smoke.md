# Subtask 05 — Comprehensive local→cloud migration sweep + green-smoke validation

- **Role:** generalist
- **Estimated cost:** $0.30 cap (one ~$0.18 paid run + 1 retry budget; per-run cost is Sonnet translate + Sonnet assess).
- **Estimated effort:** 45-90 minutes (6 file edits + 1 paid smoke).

## Goal

Land every migration-surface fix discovered across subtasks 02-04 in one
sweep, then run one paid Docker smoke that — if the sweep is complete —
produces `report.pdf` + `assess.json` + `_run_meta.json` in the live
`s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/` prefix and
closes the e2e milestone (subtasks 01+02+03+04+05 commit together).

**Framing**: every fix in this subtask is a *local→cloud migration
gap* — the dev/ code worked in its original local environment (Docker-
wrapped OpenFOAM, Mac host); the cloud port to a Linux container with
**native** OpenFOAM exposes assumptions about file-naming, nested
Docker, and pre-subtask-47 field names. None of these are new defects;
they're portability gaps the cloud path is the first thing to exercise.

## Hard constraints (DO NOT VIOLATE)

- **Paid budget cap $0.30.** One full pipeline = ~$0.15-0.20 with Sonnet
  translator + Sonnet assess. STOP and surface if iteration looks likely
  to exceed.
- **Strictly `dev/`.** No `deploy/` edits.
- **Preserve subtask 01-04 invariants** — `openfoam_exec` helper,
  `FISHFLOW_NATIVE_OPENFOAM` gates in smoke_test.sh + run_render.py,
  `--mesh` plumbing in step_translate + value_check.
- **Preserve `_provisional` and `_scaffold_state` flags** end-to-end
  through `assess.json`. Subtask 04 verified the limitations-text path;
  this subtask must verify the structured assess.json field path too.
- **No threshold edits, no agent-prompt edits, no biology-knowledge edits.**
  The Jinja template lives at `dev/knowledge/agents/report/templates/`
  but it's a **report rendering** template, NOT a biology threshold or
  agent prompt. Editing it is in scope per HANDOFF.md §3 (report
  templates are "consumed by fishflow.report.builder").
- **`case_dir.name` fix is native-mode-only.** Docker mode (local Mac
  smoke) was already broken for other reasons (HANDOFF.md §5 example
  needs BYOM preprocessing); we accept that here. The local-smoke
  convenience wrapper is a separate future subtask.

## STOP-and-ask at start of work

After applying all 8 edits and rebuilding the image, if the **first paid
smoke fails for a NEW reason** (not anything we've identified — i.e., not
glob-related, not Jinja `pool_count`, not nested-Docker), STOP and surface
to the main agent. **Do NOT iterate further.** The bug cascade is already
4 deep; a 5th unanticipated failure means another comprehensive review is
warranted before spending more.

The expected failure modes (which are NOT new and would justify ONE retry):
  - A `case_*.vtk` site this sweep missed — flag it; pattern is well-known.
  - A second Jinja template field with the same `pool_count` rename gap.
  - A `_provisional` flag preservation issue surfaced for the first time
    in structured assess.json (which subtask 04 only verified via stdout).

## Files to read before starting

- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/HANDOFF.md`
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/knowledge/agents/generalist/generalist.md`
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/subtasks/_audit_note_subtask04_render_vtk_glob_native_fix.md` — esp. §5 BLOCKER + §5 "New observations from the assess output"
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/subtasks/_audit_note_subtask03_smoke_test_mesh_fix.md` — esp. §5 carry-forwards
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/subtasks/_audit_note_subtask02_fargate_pipeline_entrypoint.md` — esp. §7 How-to-verify (your paid-smoke command shape)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/fishflow/translate/user_parameters_schema.py` — confirms `pool_count → biological_pool_count` rename
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/scripts/run_render.py` — precedent for the case_dir.name glob fix (already applied in subtask 04 around line 77)

Verify each path exists. STOP on any miss.

## Concrete deliverables

### Group A — case_*.vtk migration-surface fixes (5 sites, same one-line pattern)

Apply the same `case_dir.name`-based glob pattern from subtask 04's
run_render.py fix (line 77) to every remaining site. Format:
`f"{case_dir.name}_*.vtk"` (or pass `case_dir` explicitly if it's a
function parameter; preserve callers' contract).

1. **`dev/fishflow/metrics/extractor.py:684`** — sweep this glob.
2. **`dev/fishflow/metrics/extractor.py:927`** — same.
3. **`dev/fishflow/metrics/extractor.py:940`** — same. (`# Fall back to the latest case_*.vtk` comment also needs updating.)
4. **`dev/fishflow/metrics/chamber_descriptors.py:476`** — same.
5. **`dev/scripts/run_biology.py:217`** — same. (The site whose
   `(driver_failures: no case_*.vtk in VTK/; skipping)` warning we saw
   in subtask 04.)

### Group B — Jinja template field-rename fix

6. **`dev/knowledge/agents/report/templates/default.html.j2:480`** —
   change `biology.input.user_parameters.pool_count` to
   `biology.input.user_parameters.biological_pool_count`. This is the
   single in-template reference to the retired field name.
   Consider also: if the `if biology.input is defined and biology.input.user_parameters is defined`
   check should additionally guard against `.biological_pool_count is defined`
   for forward safety — your call. One-line edit either way.

### Group C — Latent nested-Docker gate

7. **`dev/scripts/run_translator.py:253-263`** (the `_run_in_container`
   function called from `if args.validate:`) — add the same
   `FISHFLOW_NATIVE_OPENFOAM` gate pattern run_render.py uses (subtask 03
   precedent at run_render.py:60). When the env var is set, exec the
   OpenFOAM utility directly with `cwd=case_dir`; otherwise wrap in
   `docker run`. This is latent — not exercised by the smoke pipeline —
   but closes the nested-Docker-in-Python class.

### Group D — Documentation refresh

8. **`/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/HANDOFF.md` §1, the
   "Two pipeline-time LLM calls (translator + biology assessment) cost
   ~$0.05-0.07 per full run" sentence** — update the figure to
   "~$0.15-0.20 per full run" and add a brief parenthetical noting the
   anchor is current as of the Sonnet swap (subtask 03's audit).
   Leave the rest of §1 unchanged.

### Verification phase

9. **Rebuild the container image:**
   ```bash
   docker build --platform linux/amd64 \
     -f deploy/containers/openfoam.Dockerfile \
     -t fishflow-dev-pipeline:local .
   ```

10. **Run the paid Docker smoke:**
    ```bash
    docker run --rm --platform linux/amd64 \
      -e AWS_REGION=us-west-2 \
      -e AWS_DEFAULT_REGION=us-west-2 \
      -e REQUEST_ID=smoke-01 \
      -e INPUT_BUCKET=fishflow-dev-inputs-226996537797 \
      -e OUTPUT_BUCKET=fishflow-dev-outputs-226996537797 \
      -v ~/.aws:/root/.aws:ro \
      fishflow-dev-pipeline:local
    ```

11. **Confirm all three outputs landed in S3:**
    ```bash
    aws s3 ls s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/ --region us-west-2
    # expected: report.pdf, assess.json, _run_meta.json
    ```

12. **Download + structurally inspect assess.json:**
    ```bash
    aws s3 cp s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/assess.json /tmp/
    python3 -c "
    import json
    v = json.load(open('/tmp/assess.json'))
    print('verdict:', v.get('verdict'))
    print('scaffold_state:', v.get('scaffold_state'))
    print('confidence:', v.get('confidence'))
    print('drivers (count):', len(v.get('drivers', [])))
    for d in v.get('drivers', []):
        print(' ', d.get('rule'), '->', d.get('status'),
              '_provisional:', d.get('_provisional', False))
    "
    ```
    Verify that:
    - `verdict` is one of FISH_FRIENDLY / MARGINAL / NOT_FISH_FRIENDLY
    - `_provisional: true` markers appear on the drivers we know carry
      provisional thresholds (pocket_count_minimum, outlet_attraction
      width-side, tke_tolerable_max)
    - `scaffold_state` is `false` for chinook adult (fully audited per
      HANDOFF.md §6)

13. **Download report.pdf and confirm it opens + contains a verdict + plates:**
    ```bash
    aws s3 cp s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/report.pdf /tmp/
    open /tmp/report.pdf  # visual: verdict label + 10 plates + driver table
    ```

14. **Re-run deploy/ unit tests:**
    ```bash
    python3 -m pytest deploy/tests/ -q
    # expected: 34 passed
    ```

## Tests

No new unit tests. Bash/Python/template edits don't have a unit-test
surface; the green paid smoke + structured assess.json shape check is
the verification.

## Acceptance gate

```bash
cd /Users/NateAlmanza2022/FISHFLOW-AWS-HACKS

# 1. All edited Python files compile
python3 -m py_compile dev/fishflow/metrics/extractor.py
python3 -m py_compile dev/fishflow/metrics/chamber_descriptors.py
python3 -m py_compile dev/scripts/run_biology.py
python3 -m py_compile dev/scripts/run_translator.py

# 2. Static sweep — no remaining "case_*.vtk" glob patterns in dev/ that we haven't migrated
grep -rn '"case_\*\.vtk"\|case_\*\.vtk"' dev/fishflow/ dev/scripts/ 2>/dev/null
# expected: only comments / docstrings; no glob.glob() lines

# 3. Jinja template now references biological_pool_count
grep -n 'pool_count' dev/knowledge/agents/report/templates/default.html.j2 | head -10
# expected: line 480 says biological_pool_count

# 4. run_translator.py has the FISHFLOW_NATIVE_OPENFOAM gate
grep -n 'FISHFLOW_NATIVE_OPENFOAM' dev/scripts/run_translator.py
# expected: at least one line in the _run_in_container region

# 5. HANDOFF.md §1 cost anchor refreshed
grep -n 'per full run\|0.15\|Sonnet' HANDOFF.md | head -5
# expected: the new anchor is visible in §1

# 6. Image rebuilds clean
docker build --platform linux/amd64 -f deploy/containers/openfoam.Dockerfile -t fishflow-dev-pipeline:local .

# 7. Paid smoke green
docker run --rm --platform linux/amd64 \
  -e AWS_REGION=us-west-2 -e AWS_DEFAULT_REGION=us-west-2 \
  -e REQUEST_ID=smoke-01 \
  -e INPUT_BUCKET=fishflow-dev-inputs-226996537797 \
  -e OUTPUT_BUCKET=fishflow-dev-outputs-226996537797 \
  -v ~/.aws:/root/.aws:ro \
  fishflow-dev-pipeline:local

# 8. Three outputs in S3
aws s3 ls s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/ --region us-west-2
# expected: report.pdf, assess.json, _run_meta.json

# 9. Structured assess.json verification (see deliverable 12)

# 10. Deploy unit tests pass
python3 -m pytest deploy/tests/ -q
# expected: 34 passed
```

## Out of scope

- **`dev/scripts/foam.sh:33`** — interactive `docker run` wrapper for
  ad-hoc OpenFOAM commands. Not in pipeline path; out of scope here.
  Flagged across subtask 01-04 audits for a future hygiene sweep.
- **`dev/scripts/regenerate_driver_failures.py:35` and
  `dev/scripts/replay_verdict.py:46`** — utility scripts that have the
  same `case_*.vtk` glob, but they're not in the pipeline path. Free to
  fix here if the agent has time at the end, but optional; flag in
  audit if deferred.
- **Local-smoke-needs-BYOM-preprocessing-step gap** (HANDOFF.md §5
  canonical example). A separate convenience-wrapper subtask once the
  cloud milestone closes.
- **`deploy/` edits.** None.
- **No new tests.**

## Closing report

Write audit note at `dev/subtasks/_audit_note_subtask05_migration_sweep_and_green_smoke.md`.

Required sections:

1. **Headline** — one paragraph: green-smoke status, the 8 edits
   landed, the verdict label captured from assess.json.
2. **Per-deliverable summary** — table with each deliverable + status.
3. **Files touched** — every path edited, one-line description + LOC
   delta each.
4. **Deviations from scope** — anything you changed outside the spec
   (should be nothing). If the smoke fails for a NEW reason past
   report, per the STOP-and-ask, describe what surfaced and that you
   stopped rather than iterating.
5. **Open questions / follow-ups** — concretely named. Restate the
   foam.sh + utility-script glob sites if you deferred them.
6. **Paid-run accounting** — actual $ spent vs $0.30 cap. Cumulative
   session paid runs (subtasks 03+04+05).
7. **Green-smoke evidence** — paste:
   - `aws s3 ls` output showing the three files + sizes
   - The structured assess.json verdict extraction (verdict label,
     scaffold_state, confidence, all 8 driver `(rule, status,
     _provisional)` tuples)
   - Brief PDF observation (page count, plate image confirmation,
     verdict text visible — no need to embed the PDF)
8. **How to verify** — the acceptance-gate block above with actual
   observed output.

Final line of run: print
`Audit note: dev/subtasks/_audit_note_subtask05_migration_sweep_and_green_smoke.md`.
