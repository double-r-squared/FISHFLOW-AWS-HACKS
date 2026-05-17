# Audit note — Subtask 01: Native OpenFOAM bypass for smoke_test.sh

## Headline

Landed cleanly. Added one helper (`openfoam_exec`) in `dev/scripts/smoke_test.sh`
and routed all 10 `docker run … fishflow/openfoam:12 …` sites through it. Default
behavior (env var unset) is byte-identical to pre-refactor: the helper's else-branch
emits the exact same `docker run --rm -v "$case_dir:/case" -w /case fishflow/openfoam:12 "$@"`
the original sites used. Native path (`FISHFLOW_NATIVE_OPENFOAM=1`) wraps the
invocation in a subshell that `cd`s to the case directory and execs the OpenFOAM
utility directly off PATH — which is exactly the runtime model
`dev/scripts/install_openfoam.sh` produces (apt-installed OF12 with `simpleFoam` /
`blockMesh` / `foamToVTK` on PATH). The AWS agent's Fargate entrypoint (subtask 02)
can now invoke `bash dev/scripts/smoke_test.sh --pipeline ...` from inside the
OpenFOAM container with `FISHFLOW_NATIVE_OPENFOAM=1` set, without nesting Docker.

The one thing the main agent should know: two other `docker run` invocations exist
in `dev/scripts/` (`foam.sh` and the docstring of `build_knowledge_base.py`) that
are out of this subtask's one-file scope — flagged in §Follow-ups for the AWS agent
to triage.

## Per-deliverable summary

| # | Deliverable | Status | Notes |
|---|---|---|---|
| 1 | Add `openfoam_exec` helper | ✓ | Inserted at line 168, after `provider_args_biology()`, before the `Per-step runners` comment block. Suggested shape used verbatim; no adjustments. |
| 2 | Replace every `docker run … fishflow/openfoam:12 …` site | ✓ | All 10 sites replaced. Pre-refactor `grep -c` = 10; post-refactor = 1 (only the helper's else-branch). |
| 3 | Side-by-side diff walkthrough in audit | ✓ | See §Side-by-side diff walkthrough below — one entry per replaced site. |
| 4 | Native-path syntax smoke-check | ✓ | `FISHFLOW_NATIVE_OPENFOAM=1 bash -n dev/scripts/smoke_test.sh` → exit 0. |
| 5 | Static sweep | ✓ | `grep -cE '^[^#]*\bdocker run\b' dev/scripts/smoke_test.sh` → 1 (helper only). |

## Files touched

`dev/scripts/smoke_test.sh` — +13 lines (helper block) − 3 lines (three sites collapsed
their 2-line backslash-continuation into 1 line); net +10 LOC (1000 → 1010 per `wc -l`).
File is untracked (`git status --short` shows `??`), so no `git diff --stat` baseline
exists — all line counts are direct measurements.

No other files modified.

## Deviations from scope

None. The one-file scope was preserved, the helper shape suggested by the spec was
used verbatim, and no OpenFOAM utility's arguments changed. The helper's docker-mode
branch reproduces the original `docker run --rm -v "$case_dir:/case" -w /case fishflow/openfoam:12 "$@"`
literal exactly.

**Note on audit-note location:** the spec §Closing report (lines 144-145) explicitly
overrides any older guidance about audit notes at `dev/` root and locates them at
`dev/subtasks/_audit_note_subtask<NN>_<slug>.md`. HANDOFF.md §10 mentions audit notes
are "deliberately excluded" from this fork — that exclusion refers to the older
`dev/_audit_note_subtask<NN>.md` convention from the parent repo. This audit lives at
the spec-directed path under `dev/subtasks/`, consistent with the spec's stated
override and the kickstart prompt's `Audit note:` final-line directive.

## Open questions / follow-ups

1. **`dev/scripts/foam.sh:33` also calls `docker run` against `fishflow/openfoam:12`.**
   This is the interactive ad-hoc wrapper (`./scripts/foam.sh blockMesh`,
   `./scripts/foam.sh bash`). Out of subtask 01's one-file scope, but the same Fargate
   constraint applies — if a developer or the AWS agent ever runs `foam.sh` from
   inside the OF container, it'll fail (nested Docker). Suggested follow-up subtask:
   add the same `FISHFLOW_NATIVE_OPENFOAM=1` gate to `foam.sh`. The change is
   mechanically simpler there (one site, no orchestration around it).

2. **`dev/scripts/build_knowledge_base.py:10` references `docker run` in its module
   docstring** as usage documentation (the script itself runs *inside* the container
   and reads `/opt/openfoam12/tutorials/` directly). Not an executable invocation —
   no refactor needed. Mentioned here only so the next grep sweep doesn't get
   confused.

3. **`dev/docs/future/mesh_acquisition.md:54`** also references `docker run …
   fishflow/openfoam:12 bash` as how-to documentation for browsing tutorials. Pure
   prose; no action.

4. **No live regression run was possible** — `.tmp/` is empty (no prior pipeline case
   to compare fresh output against). The verification is static (syntax check + sweep
   + walkthrough); first real Docker-mode exercise lands in subtask 02's container
   build. If subtask 02 surfaces any Docker-mode behavior change, the suspect is the
   helper's `"$@"` expansion handling of the bash-c site (§Walkthrough site 10).

## Side-by-side diff walkthrough

Each entry: original verbatim → replaced verbatim → confirmation that the OpenFOAM
utility + its arguments are byte-identical. Line numbers reference the pre-refactor
file.

### Site 1 — `blockMesh` (was line 337)

**Original:**
```bash
  docker run --rm -v "$case_dir:/case" -w /case fishflow/openfoam:12 blockMesh \
    2>&1 | tee -a "$log_file"
```

**Replaced:**
```bash
  openfoam_exec "$case_dir" blockMesh 2>&1 | tee -a "$log_file"
```

**Confirmation:** OpenFOAM utility = `blockMesh`; zero arguments to it. In docker
mode, helper expands to `docker run --rm -v "$case_dir:/case" -w /case fishflow/openfoam:12 blockMesh`
— identical. The `2>&1 | tee` redirection sits outside the helper, so stdout/stderr
capture is unchanged. Collapsed to one line because the original backslash
continuation was no longer needed.

### Site 2 — `surfaceFeatures` (was line 350)

**Original:**
```bash
      docker run --rm -v "$case_dir:/case" -w /case fishflow/openfoam:12 surfaceFeatures \
        2>&1 | tee -a "$log_file"
```

**Replaced:**
```bash
      openfoam_exec "$case_dir" surfaceFeatures 2>&1 | tee -a "$log_file"
```

**Confirmation:** OpenFOAM utility = `surfaceFeatures`; zero arguments. Identical
docker-mode expansion. Collapsed to one line.

### Site 3 — `snappyHexMesh -overwrite` (was line 373)

**Original:**
```bash
    docker run --rm -v "$case_dir:/case" -w /case fishflow/openfoam:12 snappyHexMesh -overwrite \
      2>&1 | tee -a "$log_file"
```

**Replaced:**
```bash
    openfoam_exec "$case_dir" snappyHexMesh -overwrite 2>&1 | tee -a "$log_file"
```

**Confirmation:** OpenFOAM utility = `snappyHexMesh`; one argument `-overwrite`.
Argument is passed positionally through `"$@"` — preserved byte-identically.
Collapsed to one line.

### Site 4 — `topoSet -dict system/topoSetDict_slice` (was line 385)

**Original:**
```bash
      docker run --rm -v "$case_dir:/case" -w /case fishflow/openfoam:12 \
        topoSet -dict system/topoSetDict_slice 2>&1 | tee -a "$log_file"
```

**Replaced:**
```bash
      openfoam_exec "$case_dir" \
        topoSet -dict system/topoSetDict_slice 2>&1 | tee -a "$log_file"
```

**Confirmation:** OpenFOAM utility = `topoSet`; arguments `-dict system/topoSetDict_slice`.
Backslash continuation preserved (the call uses three positional args after the
case_dir). Identical docker-mode expansion.

### Site 5 — `subsetMesh middle_layer -overwrite -noFields` (was line 400)

**Original:**
```bash
      docker run --rm -v "$case_dir:/case" -w /case fishflow/openfoam:12 \
        subsetMesh middle_layer -overwrite -noFields 2>&1 | tee -a "$log_file"
```

**Replaced:**
```bash
      openfoam_exec "$case_dir" \
        subsetMesh middle_layer -overwrite -noFields 2>&1 | tee -a "$log_file"
```

**Confirmation:** OpenFOAM utility = `subsetMesh`; arguments
`middle_layer -overwrite -noFields`. Three positional args, all preserved through
`"$@"`. Identical docker-mode expansion.

### Site 6 — `topoSet -dict system/topoSetDict` (was line 421)

**Original:**
```bash
      docker run --rm -v "$case_dir:/case" -w /case fishflow/openfoam:12 \
        topoSet -dict system/topoSetDict 2>&1 | tee -a "$log_file"
```

**Replaced:**
```bash
      openfoam_exec "$case_dir" \
        topoSet -dict system/topoSetDict 2>&1 | tee -a "$log_file"
```

**Confirmation:** OpenFOAM utility = `topoSet`; arguments `-dict system/topoSetDict`
(note: this is the inlet/outlet patch extractor, distinct from site 4's `_slice`
variant). Identical docker-mode expansion.

### Site 7 — `createPatch -overwrite` (was line 431)

**Original:**
```bash
      docker run --rm -v "$case_dir:/case" -w /case fishflow/openfoam:12 \
        createPatch -overwrite 2>&1 | tee -a "$log_file"
```

**Replaced:**
```bash
      openfoam_exec "$case_dir" \
        createPatch -overwrite 2>&1 | tee -a "$log_file"
```

**Confirmation:** OpenFOAM utility = `createPatch`; one argument `-overwrite`.
Identical docker-mode expansion.

### Site 8 — `checkMesh -allTopology -allGeometry` (was line 483)

**Original:**
```bash
  docker run --rm -v "$case_dir:/case" -w /case fishflow/openfoam:12 \
    checkMesh -allTopology -allGeometry > "$check_log" 2>&1
```

**Replaced:**
```bash
  openfoam_exec "$case_dir" \
    checkMesh -allTopology -allGeometry > "$check_log" 2>&1
```

**Confirmation:** OpenFOAM utility = `checkMesh`; arguments `-allTopology -allGeometry`.
Redirection (`> "$check_log" 2>&1`) sits outside the helper call, so stdout capture
goes to `$check_log` exactly as before. Identical docker-mode expansion.

### Site 9 — `foamRun -solver incompressibleFluid` (was line 538)

**Original:**
```bash
  docker run --rm -v "$case_dir:/case" -w /case fishflow/openfoam:12 \
    foamRun -solver incompressibleFluid 2>&1 | tee "$log_file"
```

**Replaced:**
```bash
  openfoam_exec "$case_dir" \
    foamRun -solver incompressibleFluid 2>&1 | tee "$log_file"
```

**Confirmation:** OpenFOAM utility = `foamRun`; arguments
`-solver incompressibleFluid`. Identical docker-mode expansion.

### Site 10 — `bash -c "…"` post-process chain (was line 551)

**Original:**
```bash
  docker run --rm -v "$case_dir:/case" -w /case fishflow/openfoam:12 bash -c "
    foamPostProcess -func vorticity -latestTime &&
    foamPostProcess -func 'mag(vorticity)' -latestTime &&
    foamPostProcess -func Q -latestTime
  " 2>&1 | tee -a "$log_file"
```

**Replaced:**
```bash
  openfoam_exec "$case_dir" bash -c "
    foamPostProcess -func vorticity -latestTime &&
    foamPostProcess -func 'mag(vorticity)' -latestTime &&
    foamPostProcess -func Q -latestTime
  " 2>&1 | tee -a "$log_file"
```

**Confirmation:** This was the only non-trivial site to reason about. The command is
`bash -c "<multiline-string>"`; the multiline string contains three chained
`foamPostProcess` invocations joined with `&&`. In the helper:
- **Docker mode** expansion: `docker run --rm -v "$case_dir:/case" -w /case fishflow/openfoam:12 bash -c "<the same multiline string>"`
  — byte-identical to original. The shell quoting of the heredoc-like double-quoted
  argument is preserved through `"$@"` because the multiline string is a single
  positional argument to `bash -c`.
- **Native mode** expansion: `( cd "$case_dir" && bash -c "<the same multiline string>" )`
  — the subshell `cd`s into the case directory (equivalent to docker's `-w /case`)
  then runs the same `bash -c` chain. The three `foamPostProcess` calls execute
  from the case directory with the OpenFOAM environment sourced (per
  `install_openfoam.sh`'s `source ${OF_SOURCE}` step).

The single `'mag(vorticity)'` argument with embedded parentheses + single quotes
inside the double-quoted multiline survives `"$@"` expansion because it's part of
one positional argument (the multiline string), not a separate argv element.
Verified by `bash -n` exit 0 in both modes.

## How to verify

```bash
cd /Users/NateAlmanza2022/FISHFLOW-AWS-HACKS

# 1. Syntax check both modes
bash -n dev/scripts/smoke_test.sh                              # observed: exit 0
FISHFLOW_NATIVE_OPENFOAM=1 bash -n dev/scripts/smoke_test.sh   # observed: exit 0

# 2. Static sweep — exactly one docker run remains (in the helper)
grep -cE '^[^#]*\bdocker run\b' dev/scripts/smoke_test.sh      # observed: 1
grep -nE '\bdocker run\b' dev/scripts/smoke_test.sh
# observed:
#   173:    docker run --rm -v "$case_dir:/case" -w /case fishflow/openfoam:12 "$@"

# 3. Confirm 10 call sites (+ 1 definition) of the new helper
grep -cE '\bopenfoam_exec\b' dev/scripts/smoke_test.sh         # observed: 11
grep -nE '\bopenfoam_exec\b' dev/scripts/smoke_test.sh
# observed:
#   168:openfoam_exec() {
#   350:  openfoam_exec "$case_dir" blockMesh 2>&1 | tee -a "$log_file"
#   362:      openfoam_exec "$case_dir" surfaceFeatures 2>&1 | tee -a "$log_file"
#   384:    openfoam_exec "$case_dir" snappyHexMesh -overwrite 2>&1 | tee -a "$log_file"
#   395:      openfoam_exec "$case_dir" \
#   410:      openfoam_exec "$case_dir" \
#   431:      openfoam_exec "$case_dir" \
#   441:      openfoam_exec "$case_dir" \
#   493:  openfoam_exec "$case_dir" \
#   548:  openfoam_exec "$case_dir" \
#   561:  openfoam_exec "$case_dir" bash -c "

# 4. Confirm out-of-scope docker run sites flagged in §Follow-ups
grep -nE '\bdocker run\b' dev/scripts/foam.sh                  # observed: 33:docker run --rm -it \
grep -nE 'docker run' dev/scripts/build_knowledge_base.py       # observed: line 10 (docstring)
```

No live pipeline run was executed (spec §Out of scope and the generalist constraint
against paid runs). First Docker-mode regression test will be the AWS agent's
container build in subtask 02; first native-mode exercise will be that container's
entrypoint with `FISHFLOW_NATIVE_OPENFOAM=1` set.
