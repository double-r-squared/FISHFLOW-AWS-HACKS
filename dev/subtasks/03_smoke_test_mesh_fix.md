# Subtask 03 — smoke_test.sh `--mesh` plumbing + pyproject deps + green-smoke validation

- **Role:** generalist
- **Estimated cost:** $0.20 budget for paid smoke iteration (one full pipeline = ~$0.05-0.07; cap allows ~3 attempts).
- **Estimated effort:** 30-60 minutes (mechanical patch + one paid run).

## Goal

Land the one-line fix to `dev/scripts/smoke_test.sh:189` that subtask 02's
audit identified as the sole blocker to the paid end-to-end smoke (Docker
build → live S3 bucket → report PDF). The bug: `step_translate` invokes
`run_translator.py` without `--mesh`, so the translator reads the
template's hand-authored `geometric_descriptors.json` (which has
`"slots": []`) instead of BYOM's freshly-generated descriptors. Plus add
two missing dependencies to `dev/pyproject.toml` discovered during subtask
02's Dockerfile work. Then re-run the paid smoke from subtask 02's audit
§How-to-verify and confirm `report.pdf` + `assess.json` + `_run_meta.json`
land in the live `s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/`
prefix.

This subtask **closes the loop** on the user's north-star (smoke test end-to-end
with the existing mesh). Once green, subtask 02's deliverables + this subtask's
fix + the smoke verification commit together as the e2e milestone.

## Hard constraints (DO NOT VIOLATE)

- **Paid budget cap: $0.20.** One full pipeline run = ~$0.05-0.07. STOP and
  surface if iteration looks likely to exceed.
- **Strictly `dev/`.** No edits to `deploy/`. If a `deploy/` artifact looks
  wrong, surface in the audit; don't touch.
- **Preserve docker-mode default behavior** (subtask 01's `openfoam_exec`
  helper + default `FISHFLOW_NATIVE_OPENFOAM` unset). Your fix is one-line +
  variable plumbing; don't refactor surrounding logic.
- **Preserve `_provisional` and `_scaffold_state` flags** end-to-end. The
  green smoke must still respect these.
- **No edits to thresholds, agent prompts, knowledge.** This is plumbing
  and packaging only.
- **No new tests required.** Bash scripts don't have a unit-test surface
  in this repo. Verification is the green paid smoke.

## Files to read before starting

- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/HANDOFF.md` — esp. §5, §9
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/knowledge/agents/generalist/generalist.md` — your role primer
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/subtasks/_audit_note_subtask02_fargate_pipeline_entrypoint.md` — esp. §5 (the BLOCKER) and §7 (How to verify)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/scripts/smoke_test.sh` — the file you're patching (esp. `step_translate` ~line 184 and `step_mesh` ~line 230)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/scripts/run_translator.py` — confirm `--mesh` is supported (line 87-92)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/pyproject.toml` — the file you're adding deps to

Verify each path exists. STOP on any miss.

## Concrete deliverables

1. **Patch `dev/scripts/smoke_test.sh:step_translate`** to pass
   `--mesh "$mesh_dir"` to `run_translator.py`. The `mesh_dir` variable
   isn't currently in scope inside `step_translate`. Two equally-OK
   approaches (pick whichever feels cleanest — document choice in audit):
   - **(i)** Pass `mesh_dir` as a third positional arg to `step_translate`
     and update the caller. Symmetric with the existing `case_dir + timestamp`
     positional args.
   - **(ii)** Compute `mesh_dir` inside `step_translate` the same way
     `step_mesh` does (lines ~232-249, reading from `$MESH_OVERRIDE`). DRYs
     up by extracting a small helper if convenient, but extracting is
     optional — duplication of 1-2 lines is fine.
   The `--mesh` flag should be passed only when `MESH_OVERRIDE` is set;
   when running without `--mesh` on the smoke_test.sh CLI, the translator
   falls back to `dev/knowledge/templates/<template>/geometric_descriptors.json`
   per its own contract.

2. **Add `numpy-stl>=3.0.0` to `dev/pyproject.toml`'s `[project.dependencies]`.**
   Used by `dev/byom/preprocess.py:41`. Missing from declared deps; works
   locally only because of a stale editable install picking it up implicitly.

3. **Add `httpx>=0.27.0` to `dev/pyproject.toml`'s `[project.dependencies]`.**
   Used by `dev/fishflow/llm/openrouter.py:22`. Same situation.

4. **Re-run the paid Docker smoke** from subtask 02's audit §How-to-verify.
   The `fishflow-dev-pipeline:local` image is already built (4.11 GB).
   Reuse it (re-build only if `docker image ls fishflow-dev-pipeline:local`
   shows nothing — see audit §How-to-verify for the build command):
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
   Note: the Docker image already has `dev/` baked in from subtask 02's
   build. Your `dev/scripts/smoke_test.sh` patch needs to land **inside
   the image**, which means **rebuilding** before re-running:
   ```bash
   docker build --platform linux/amd64 \
     -f deploy/containers/openfoam.Dockerfile \
     -t fishflow-dev-pipeline:local .
   ```

5. **Confirm S3 outputs landed:**
   ```bash
   aws s3 ls s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/ --region us-west-2
   # expected: report.pdf, assess.json, _run_meta.json
   ```
   Then download `report.pdf` and `assess.json` for inspection:
   ```bash
   aws s3 cp s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/report.pdf /tmp/
   aws s3 cp s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/assess.json /tmp/
   open /tmp/report.pdf  # visual: verdict text + plate images
   ```

6. **Re-run deploy/ unit tests** to confirm no regression (subtask 02 left
   34 passing):
   ```bash
   python3 -m pytest deploy/tests/ -v --tb=short
   # expected: 34 passed
   ```

## Tests

No new unit tests. Bash patches don't have a unit-test surface; the green
paid smoke is the verification.

If the agent thinks a smoke_test.sh structural test would earn its keep,
surface as a Question — don't add unilaterally.

## Acceptance gate

```bash
cd /Users/NateAlmanza2022/FISHFLOW-AWS-HACKS

# 1. Syntax check both modes (subtask 01 regression-safety)
bash -n dev/scripts/smoke_test.sh
FISHFLOW_NATIVE_OPENFOAM=1 bash -n dev/scripts/smoke_test.sh

# 2. Static sweep — still exactly one docker run remains in smoke_test.sh
grep -cE '^[^#]*\bdocker run\b' dev/scripts/smoke_test.sh
# expected: 1

# 3. pyproject.toml has the new deps
grep -E 'numpy-stl|httpx' dev/pyproject.toml
# expected: 2 lines, both with version constraints

# 4. Container rebuild succeeds (your patch lands in the image)
docker build --platform linux/amd64 \
  -f deploy/containers/openfoam.Dockerfile \
  -t fishflow-dev-pipeline:local .

# 5. Paid smoke runs green
docker run --rm --platform linux/amd64 \
  -e AWS_REGION=us-west-2 \
  -e AWS_DEFAULT_REGION=us-west-2 \
  -e REQUEST_ID=smoke-01 \
  -e INPUT_BUCKET=fishflow-dev-inputs-226996537797 \
  -e OUTPUT_BUCKET=fishflow-dev-outputs-226996537797 \
  -v ~/.aws:/root/.aws:ro \
  fishflow-dev-pipeline:local

# 6. Outputs land in S3
aws s3 ls s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/ --region us-west-2
# expected: report.pdf, assess.json, _run_meta.json

# 7. deploy/ unit tests still pass
python3 -m pytest deploy/tests/ -v --tb=short
# expected: 34 passed
```

## Out of scope

- **No fix for the deeper local-smoke-needs-BYOM-preprocessing-step gap.**
  Subtask 02's audit §5 observed that HANDOFF.md §5's canonical local example
  (`scripts/smoke_test.sh --pipeline --input ... --mesh meshes/<dir> -y`)
  likely fails without BYOM preprocessing first, because `meshes/<dir>`
  is just a bare STL. This subtask's fix unblocks the AWS-side smoke
  because the AWS entrypoint already runs BYOM. Flag the local-smoke
  gap in the audit's §Open questions for a future subtask, but don't
  address it here.
- **No new tests.** No deploy/ edits.
- **No refactor of step_mesh or other step_* functions beyond the
  variable plumbing the `--mesh` pass-through requires.**

## Closing report

Write audit note at `dev/subtasks/_audit_note_subtask03_smoke_test_mesh_fix.md`.
Required sections:

1. **Headline** — one paragraph: green-smoke status, the one-line patch,
   the deps additions.
2. **Per-deliverable summary** — table.
3. **Files touched** — `dev/scripts/smoke_test.sh`, `dev/pyproject.toml`.
   No other files modified. Line-count delta.
4. **Deviations from scope** — anything you changed outside the spec
   (should be nothing).
5. **Open questions / follow-ups** — concretely named. Include the
   local-smoke-needs-BYOM gap flagged in §Out of scope as a future
   subtask candidate.
6. **Paid-run accounting** — actual $ spent (LLM costs from translate +
   assess logs, summed). Compare to $0.20 cap.
7. **Green-smoke evidence** — paste the `aws s3 ls` output showing the
   three output files + their sizes + the verdict label extracted from
   `assess.json` (the `verdict` field at top level).
8. **How to verify** — the acceptance-gate block above with actual
   observed output.

Final line of run: print
`Audit note: dev/subtasks/_audit_note_subtask03_smoke_test_mesh_fix.md`.
