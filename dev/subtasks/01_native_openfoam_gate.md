# Subtask 01 — Native OpenFOAM bypass for smoke_test.sh

- **Role:** generalist
- **Estimated cost:** $0. Pure local bash refactor; no paid runs.
- **Estimated effort:** 30-60 minutes (mechanical refactor + verification).

## Goal

Introduce a single environment-variable gate `FISHFLOW_NATIVE_OPENFOAM=1` in
`dev/scripts/smoke_test.sh` that bypasses the script's `docker run … fishflow/openfoam:12`
wraps and instead invokes the OpenFOAM utilities natively. The default
(env var unset) behavior is preserved exactly — same `docker run` invocations,
same flags, same case-dir mounts. The gate unblocks subtask 02 (AWS agent's
Fargate entrypoint), which runs inside the OpenFOAM container directly and
therefore cannot nest Docker. `smoke_test.sh` remains the single source of
truth for pipeline step sequencing per HANDOFF.md §10.

## Hard constraints (DO NOT VIOLATE)

- **No changes to OpenFOAM command behavior.** Every utility (`blockMesh`,
  `snappyHexMesh`, `surfaceFeatures`, `foamRun`, `topoSet`, `subsetMesh`,
  `createPatch`, `foamToVTK`, the inline `bash -c` patch-completer, etc.) must
  receive identical arguments in both modes. Same flags, same order.
- **No changes to step sequence.** Translate → mesh → solve → render → assess →
  report stays. No re-ordering, no new steps, no skipped steps.
- **No changes to case-directory layout** that the OpenFOAM utilities see. In
  Docker mode the cwd is `/case`; in native mode it must be `$case_dir`. No
  third path.
- **No changes outside `dev/scripts/smoke_test.sh`.** This is one-file work.
  If the refactor surfaces a dev/ defect elsewhere, flag it in the audit note;
  do not fix.
- **Default behavior unchanged.** Running `scripts/smoke_test.sh` with no env
  var set must produce identical output (modulo timestamps) to pre-refactor.
- **No paid pipeline runs.** No `--pipeline` invocations that pass through
  `translate` or `assess`.

## Files to read before starting

- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/HANDOFF.md` — esp. §9 hard constraints
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/knowledge/agents/generalist/generalist.md` — your role primer
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/scripts/smoke_test.sh` — the target file (full read; identify every `docker run … fishflow/openfoam:12` site)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/scripts/install_openfoam.sh` — informs what the native OpenFOAM environment looks like

Verify each path exists. STOP on any miss.

## Concrete deliverables

1. **Add the helper function** near the top of `smoke_test.sh` (after the bash
   strict-mode + sourcing block, before the step functions). Suggested shape:

   ```bash
   # Run an OpenFOAM utility inside the case directory.
   # By default wraps in docker (fishflow/openfoam:12 image).
   # If FISHFLOW_NATIVE_OPENFOAM=1, exec directly assuming OpenFOAM is on PATH
   # (this is the Fargate / inside-the-OpenFOAM-container path).
   openfoam_exec() {
     local case_dir="$1"; shift
     if [[ "${FISHFLOW_NATIVE_OPENFOAM:-0}" == "1" ]]; then
       ( cd "$case_dir" && "$@" )
     else
       docker run --rm -v "$case_dir:/case" -w /case fishflow/openfoam:12 "$@"
     fi
   }
   ```

   The agent can adjust the shape if there's a reason — but document the
   reason in the audit note.

2. **Replace every `docker run … fishflow/openfoam:12 …` site** in
   `smoke_test.sh` with a call to `openfoam_exec "$case_dir" …`. From the
   pre-refactor grep there are ~10 sites; sweep with
   `grep -n 'docker run' dev/scripts/smoke_test.sh` to confirm none survive
   outside the helper. Include the `bash -c "…"` form near line 551.

3. **Side-by-side diff walkthrough in the audit note** — for each replaced
   site, document in the audit note:
   - Original line(s) (verbatim)
   - Replaced line(s) (verbatim)
   - Confirmation the OpenFOAM utility + its arguments are byte-identical

   This substitutes for a live regression re-run, since `.tmp/` is currently
   empty (no prior case dir to compare against). The first real Docker-mode
   exercise is subtask 02's container build.

4. **Smoke-check the native path syntactically** (without running OpenFOAM —
   the generalist isn't inside an OpenFOAM env):

   ```bash
   FISHFLOW_NATIVE_OPENFOAM=1 bash -n dev/scripts/smoke_test.sh
   # Expected: exit 0 (syntax check only)
   ```

5. **Static sweep:** confirm exactly one `docker run` remains in the file
   (inside the helper):

   ```bash
   grep -cE '^[^#]*\bdocker run\b' dev/scripts/smoke_test.sh
   # Expected: 1
   ```

## Tests

No new unit tests — bash scripts in this repo don't have a unit-test surface
and adding one for a single helper function is overkill. Verification is the
static sweep + syntax check + the side-by-side diff walkthrough in the audit.

If the agent disagrees and wants to add a `tests/test_smoke_test_native_gate.sh`
or similar, surface as a Question first — don't add unilaterally.

## Acceptance gate

```bash
cd /Users/NateAlmanza2022/FISHFLOW-AWS-HACKS

# 1. Syntax check both modes
bash -n dev/scripts/smoke_test.sh
FISHFLOW_NATIVE_OPENFOAM=1 bash -n dev/scripts/smoke_test.sh

# 2. Static sweep — exactly one docker run remains
grep -cE '^[^#]*\bdocker run\b' dev/scripts/smoke_test.sh
# Expected: 1

# 3. Side-by-side diff walkthrough is in the audit note,
#    one entry per replaced site.
```

## Out of scope

- **No real native-OpenFOAM execution** by this subtask. The generalist
  doesn't have OpenFOAM on the host. First real exercise of
  `FISHFLOW_NATIVE_OPENFOAM=1` happens inside subtask 02's Fargate container.
- **No refactor of step functions beyond the docker-run replacement.** If a
  step function looks like it has structural issues, flag in the audit;
  don't touch.
- **No edits outside `dev/scripts/smoke_test.sh`.** If the gate naturally
  wants a parallel addition elsewhere (e.g., `dev/byom/cli.py` also calls
  docker), surface to main agent — don't expand scope unilaterally.
- **No live regression re-run** — `.tmp/` is empty; rely on the diff walkthrough.

## Closing report

Write audit note at `dev/subtasks/_audit_note_subtask01_native_openfoam_gate.md`
(audit notes and reports live in `dev/subtasks/` alongside the spec they close
out — this fork's convention, overrides any older guidance about audit notes
at `dev/` root).
Required sections:

1. **Headline** — one paragraph: what landed, in what state, the one thing
   the main agent should know.
2. **Per-deliverable summary** — table with each deliverable + status.
3. **Files touched** — one line: `dev/scripts/smoke_test.sh`. Note line-count
   delta (e.g., "+18 / -10 LOC").
4. **Deviations from scope** — anything you changed outside the script (should
   be nothing).
5. **Open questions / follow-ups** — concrete, named (e.g., "`dev/byom/cli.py`
   also calls `docker run` at line N — out of scope but flagged for a future
   subtask").
6. **Side-by-side diff walkthrough** — one entry per replaced site (per
   deliverable 3).
7. **How to verify** — the acceptance-gate block above with actual observed
   output (the `grep` count, the bash `-n` exit codes).

Final line of run: print `Audit note: dev/subtasks/_audit_note_subtask01_native_openfoam_gate.md`.
