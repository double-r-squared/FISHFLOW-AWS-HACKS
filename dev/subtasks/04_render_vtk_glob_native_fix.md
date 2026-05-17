# Subtask 04 — run_render.py VTK glob native-mode fix + green-smoke validation

- **Role:** generalist
- **Estimated cost:** $0.30 cap (allows 2 attempts at ~$0.18 each, current per-run cost with Sonnet translator + Sonnet assess).
- **Estimated effort:** 15-30 minutes (one-line patch + paid smoke).

## Goal

Land the fix to `dev/scripts/run_render.py:76` that subtask 03's audit
identified as the current blocker to the paid end-to-end smoke. The bug:
the glob `glob.glob(str(case_dir / "VTK" / "case_*.vtk"))` assumes
Docker-mode case-dir naming (where mounting `-v "$case_dir:/case"` made
foamToVTK see the basename as `case`). In native mode the basename is
the real `case_dir.name` (e.g., `pipeline_2026-05-17T030110Z`), so
foamToVTK writes `VTK/pipeline_2026-05-17T030110Z_500.vtk` and the glob
returns empty.

Then re-run the paid Docker smoke and confirm all three outputs land in
the live `s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/` prefix.

**This closes the loop on the e2e smoke** (north-star from the start of
this session). Subtasks 01+02+03+04 commit together as the e2e milestone.

## Hard constraints (DO NOT VIOLATE)

- **Paid budget cap: $0.30.** One full pipeline = ~$0.15-0.20 with the
  Sonnet translator + Sonnet assess. STOP and surface if iteration looks
  likely to exceed.
- **Strictly `dev/`.** No edits to `deploy/`. The Docker image rebuild
  uses the existing deploy/ Dockerfile unchanged.
- **Preserve subtask 01's `openfoam_exec` helper + subtask 03's
  FISHFLOW_NATIVE_OPENFOAM gate in run_render.py.** Your fix is the
  foamToVTK argv (or the glob), NOT the docker-vs-native dispatch.
- **Preserve `_provisional` and `_scaffold_state` flags** end-to-end.
  Now that assess will run for the first time in this environment,
  verify the verdict's `_provisional`/`_scaffold_state` markers
  appear in `assess.json`.
- **No edits to thresholds, agent prompts, knowledge.**

## STOP-and-ask at start of work

After applying the fix and rebuilding the image, if the **first paid
smoke fails for a NEW reason** (not the VTK glob — i.e., it passes
render but crashes in assess or report), STOP and surface to the main
agent rather than iterating. The bug cascade is already 3 deep across
subtasks 02-03; a 4th unanticipated failure means the local pipeline path
has more rot than expected and main-agent wants to reassess scope before
spending more on retries.

## Files to read before starting

- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/HANDOFF.md` — esp. §9 hard constraints
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/knowledge/agents/generalist/generalist.md` — your role primer
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/subtasks/_audit_note_subtask03_smoke_test_mesh_fix.md` — esp. §5 BLOCKER for full bug description + two fix options, and §7 partial pipeline trace
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/subtasks/_audit_note_subtask02_fargate_pipeline_entrypoint.md` — esp. §7 How-to-verify (your paid-smoke command)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/scripts/run_render.py` — the file you're patching (lines ~57-78)

Verify each path exists. STOP on any miss.

## Concrete deliverables

1. **Patch `dev/scripts/run_render.py`** to make the VTK glob robust to
   case-dir basename. Two equally-OK approaches (pick whichever the
   generalist prefers — document choice + rationale in audit):
   - **(A) Pin foamToVTK output name.** Add `-name case` to both
     branches of the foamToVTK invocation (lines ~60-71). foamToVTK
     will then write `VTK/case_<time>.vtk` regardless of case-dir
     basename, matching the existing glob exactly. One arg added to
     each of two argv lists. Glob untouched.
   - **(B) Permissive glob.** Change the glob pattern to match the
     actual case_dir basename:
     `glob.glob(str(case_dir / "VTK" / f"{case_dir.name}_*.vtk"))`.
     Or to `*_*.vtk` with a filter excluding patch-subdir paths.
     One-line pattern change.
   Default if unsure: **(A)** — keeps the glob unchanged (preserves
   downstream filename-shape assumptions if any exist) and makes
   foamToVTK behave consistently across modes.

2. **Rebuild the container image** so the patched `run_render.py`
   lands inside the build:
   ```bash
   docker build --platform linux/amd64 \
     -f deploy/containers/openfoam.Dockerfile \
     -t fishflow-dev-pipeline:local .
   ```

3. **Run the paid Docker smoke:**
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

4. **Verify outputs landed in S3** and inspect:
   ```bash
   aws s3 ls s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/ --region us-west-2
   # expected: report.pdf, assess.json, _run_meta.json
   aws s3 cp s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/assess.json /tmp/
   aws s3 cp s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/report.pdf /tmp/
   ```

5. **Confirm `_provisional` + `_scaffold_state` flag preservation**
   in the downloaded `assess.json`:
   ```bash
   python3 -c "
   import json
   v = json.load(open('/tmp/assess.json'))
   print('verdict:', v.get('verdict'))
   print('scaffold_state:', v.get('scaffold_state'))
   print('confidence:', v.get('confidence'))
   for d in v.get('drivers', []):
       print(' driver:', d.get('rule'), '->', d.get('status'),
             '_provisional:', d.get('_provisional', False),
             'hint:', d.get('location_hint', ''))
   "
   ```

6. **Re-run deploy/ unit tests** for no-regression confirmation:
   ```bash
   python3 -m pytest deploy/tests/ -q
   # expected: 34 passed
   ```

## Tests

No new unit tests. The bash + Python patches don't have a unit-test
surface in this repo; the green paid smoke + the assess.json shape check
is the verification.

If the agent thinks an automated regression test would earn its keep,
surface as a Question — don't add unilaterally.

## Acceptance gate

```bash
cd /Users/NateAlmanza2022/FISHFLOW-AWS-HACKS

# 1. Patched run_render.py compiles
python3 -m py_compile dev/scripts/run_render.py

# 2. Image rebuilds
docker build --platform linux/amd64 \
  -f deploy/containers/openfoam.Dockerfile \
  -t fishflow-dev-pipeline:local .

# 3. Paid smoke runs green to completion (~$0.15-0.20)
docker run --rm --platform linux/amd64 \
  -e AWS_REGION=us-west-2 -e AWS_DEFAULT_REGION=us-west-2 \
  -e REQUEST_ID=smoke-01 \
  -e INPUT_BUCKET=fishflow-dev-inputs-226996537797 \
  -e OUTPUT_BUCKET=fishflow-dev-outputs-226996537797 \
  -v ~/.aws:/root/.aws:ro \
  fishflow-dev-pipeline:local

# 4. All three outputs in S3
aws s3 ls s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/ --region us-west-2
# expected: report.pdf, assess.json, _run_meta.json

# 5. assess.json has verdict + _provisional/scaffold_state markers preserved
# (see deliverable 5 — the inline python snippet)

# 6. deploy/ unit tests still pass
python3 -m pytest deploy/tests/ -q
# expected: 34 passed
```

## Out of scope

- **The latent `dev/scripts/run_translator.py:253-263` nested-Docker
  bug** flagged in subtask 03 audit §5. Same pattern, only behind
  `--validate` flag, not exercised in the smoke path. Flag in audit's
  §Open questions for a future hygiene subtask.
- **HANDOFF.md §1 cost anchor refresh** — "$0.05-0.07 per run" is stale
  with the Sonnet swap (real ~$0.15-0.20). Flag in audit §Open
  questions for a doc-only follow-up. Don't edit HANDOFF here.
- **Local-smoke-needs-BYOM-preprocessing-step gap** flagged in subtasks
  02 + 03 audits. Out of scope here; restate the flag.
- **No new tests. No `deploy/` edits.**

## Closing report

Write audit note at `dev/subtasks/_audit_note_subtask04_render_vtk_glob_native_fix.md`.

Required sections:

1. **Headline** — one paragraph: green-smoke status (achieved or not),
   the one-line patch, the verdict label from assess.json.
2. **Per-deliverable summary** — table.
3. **Files touched** — `dev/scripts/run_render.py` only. Line-count delta.
4. **Deviations from scope** — anything you changed outside the spec
   (should be nothing). If the smoke fails for a NEW reason, per the
   STOP-and-ask, describe what surfaced and that you stopped rather than
   iterating.
5. **Open questions / follow-ups** — concretely named. Restate the
   latent run_translator.py:253-263 bug, the HANDOFF cost anchor
   refresh, and the local-smoke-needs-BYOM gap.
6. **Paid-run accounting** — actual $ spent vs $0.30 cap.
7. **Green-smoke evidence** — paste the `aws s3 ls` output + the
   assess.json verdict extraction (verdict label + scaffold_state +
   each driver's status + any `_provisional` markers).
8. **How to verify** — the acceptance-gate block with actual observed
   output.

Final line of run: print
`Audit note: dev/subtasks/_audit_note_subtask04_render_vtk_glob_native_fix.md`.
