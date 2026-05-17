#!/usr/bin/env bash
# smoke_test.sh — run FishFlow's smoke tests + the agent pipeline.
#
# The pipeline is modeled as an ordered list of steps (state-machine-style):
#
#   translate  → LLM generates an OpenFOAM case from user parameters
#   mesh       → blockMesh builds the volume mesh
#   solve      → foamRun -solver incompressibleFluid runs the simulation
#   render     → foamToVTK + PyVista produce PNG plates of the flow
#   assess     → Biology agent reads the converged case and produces a verdict
#   report     → Jinja2 + WeasyPrint produce a PDF report from all prior outputs
#
# You control how far through the pipeline to run with --step, and where to
# start with --from. This means the cheapest possible iteration loop on
# Translator prompt changes is `--pipeline --step translate` (one LLM call,
# no Docker, no Biology cost).
#
# Modes:
#   (default)         Fast pytest unit tests only (no API key, ~1s)
#   --full            Fast tests + integration tests (~$0.01)
#   --pipeline        Single pipeline run (translate → mesh → solve → render → assess → report), ~$0.04
#   --pipeline --step <STEP>   Stop after this step
#   --pipeline --from <STEP>   Start at this step (uses most recent case)
#   --pipeline --mesh <PATH>   Override the template mesh (use a meshes/<scenario>)
#   --pipeline --input <PATH>  Override the input JSON
#
#   --happy           Run all happy-path scenarios from the matrix (~$0.04 each, prompted)
#   --sad             Run all sad-path scenarios (sad+marginal expected)
#   --all             Run every scenario in the matrix
#   -y, --no-prompt   Skip the "Run this scenario?" prompt; run all in sequence
#
#   --help            Show this help
#
# Examples:
#   ./scripts/smoke_test.sh --pipeline                            # single full run
#   ./scripts/smoke_test.sh --pipeline --step translate           # cheapest single run
#   ./scripts/smoke_test.sh --pipeline --from assess              # only re-run Biology
#   ./scripts/smoke_test.sh --pipeline --mesh meshes/large_pool_6x4
#
#   ./scripts/smoke_test.sh --sad                                 # walk through sad paths, prompted
#   ./scripts/smoke_test.sh --happy                               # walk through happy paths
#   ./scripts/smoke_test.sh --all -y                              # batch-run everything
#
# Logs go to logs/<step>/<timestamp>_<step>.log (and .json for LLM steps).
# All steps from one pipeline run share a timestamp prefix.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

# ── .env loading (safe parsing, tolerates KEY = value, CRLF, quotes) ──────────
if [[ -f "$REPO_ROOT/.env" ]]; then
  while IFS='=' read -r key value; do
    key="${key#"${key%%[![:space:]]*}"}"
    key="${key%"${key##*[![:space:]]}"}"
    [[ -z "$key" || "$key" =~ ^# ]] && continue
    value="${value#"${value%%[![:space:]]*}"}"
    value="${value%$'\r'}"
    value="${value%\"}"; value="${value#\"}"
    value="${value%\'}"; value="${value#\'}"
    export "$key=$value"
  done < <(grep -E '^[[:space:]]*[A-Za-z_][A-Za-z0-9_]*[[:space:]]*=' "$REPO_ROOT/.env" || true)
fi

# ── Python interpreter resolution ─────────────────────────────────────────────
if [[ -x "$REPO_ROOT/.venv/bin/python" ]]; then
  PY="$REPO_ROOT/.venv/bin/python"
else
  echo "ERROR: .venv/bin/python not found. Run:"
  echo "  uv venv .venv && uv pip install --python .venv/bin/python -e \".[dev]\""
  exit 1
fi

# ── Pipeline step definitions (the state machine) ─────────────────────────────
STEPS=(translate mesh solve render assess report)

# ── Scenario matrix (--happy / --sad / --all flags use these) ────────────────
# Parallel arrays, indexed identically. To add a scenario, append to all four.
SCENARIO_NAMES=(
  baseline
  high_discharge_juvenile
  shallow_water_juvenile
  adult_burst_exceeded
  adult_low_attraction
  large_pool_baseline
  narrow_pool_baseline
  pitz_daily_validation
)
# Empty mesh entry = use template default
SCENARIO_MESHES=(
  ""
  ""
  ""
  ""
  ""
  "meshes/large_pool_6x4"
  "meshes/narrow_pool_3x0.5"
  "meshes/pitz_daily_step"
)
SCENARIO_INPUTS=(
  "examples/sample_input.json"
  "examples/sad_paths/high_discharge_juvenile.json"
  "examples/sad_paths/shallow_water_juvenile.json"
  "examples/sad_paths/adult_burst_exceeded.json"
  "examples/sad_paths/adult_low_attraction.json"
  "examples/sample_input.json"
  "examples/sample_input.json"
  "examples/test_cases/pitz_daily.json"
)
# Expected verdict prefix: happy | marginal | sad
# pitz_daily_validation: verdict is meaningless (not a fish ladder); we use
# this case to verify vorticity/Q produce non-zero values on real recirc.
# Marked 'sad' because LLM is likely to flag the high velocities, but the
# real success criterion is "did the metrics survive the pipeline at all."
SCENARIO_EXPECTED=(
  happy
  sad
  sad
  sad
  sad
  happy
  marginal
  sad
)

step_index() {
  local target="$1"
  for i in "${!STEPS[@]}"; do
    [[ "${STEPS[$i]}" == "$target" ]] && echo "$i" && return 0
  done
  echo "ERROR: unknown step '$target'. Valid: ${STEPS[*]}" >&2
  return 1
}

require_api_key() {
  if [[ -z "${OPENROUTER_API_KEY:-}${ANTHROPIC_API_KEY:-}" ]]; then
    echo "ERROR: set OPENROUTER_API_KEY or ANTHROPIC_API_KEY (in env or .env)" >&2
    exit 1
  fi
}

provider_args() {
  # Translator: Sonnet. Haiku was originally chosen for structured config emission
  # but produced hallucinations on this task — user requirement is Sonnet.
  #
  # Subtask 19: FISHFLOW_DEFAULT_PROVIDER=bedrock (set by the Fargate task
  # def + run.py's _smoke_env) routes to AWS Bedrock in us-west-2. The
  # OpenRouter fallback remains for the require_api_key() preflight path
  # and for local-dev runs without AWS credentials.
  if [[ "${FISHFLOW_DEFAULT_PROVIDER:-}" == "bedrock" ]]; then
    local model="${FISHFLOW_DEFAULT_MODEL:-anthropic.claude-sonnet-4-5-20250929-v1:0}"
    echo "--provider bedrock --model ${model}"
  elif [[ -n "${OPENROUTER_API_KEY:-}" ]]; then
    echo "--provider openrouter --model anthropic/claude-sonnet-4.5"
  else
    echo "--provider claude --model claude-sonnet-4-5"
  fi
}

provider_args_biology() {
  # Biology: Sonnet default. Haiku hit a reasoning ceiling on hydraulic
  # relationships (V=Q/A inversion) and lead-number self-consistency in
  # recommendations even after three rounds of prompt guards. See
  # reports/sad-1777927979-report/_audit_note.md.
  #
  # Subtask 19: same FISHFLOW_DEFAULT_PROVIDER=bedrock branch as translate.
  if [[ "${FISHFLOW_DEFAULT_PROVIDER:-}" == "bedrock" ]]; then
    local model="${FISHFLOW_DEFAULT_MODEL:-anthropic.claude-sonnet-4-5-20250929-v1:0}"
    echo "--provider bedrock --model ${model}"
  elif [[ -n "${OPENROUTER_API_KEY:-}" ]]; then
    echo "--provider openrouter --model anthropic/claude-sonnet-4.5"
  else
    echo "--provider claude --model claude-sonnet-4-5"
  fi
}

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

# ── Per-step runners ──────────────────────────────────────────────────────────
# Each step writes its tee log to logs/<step>/<timestamp>_<step>.log
# Python steps (translate, assess) ALSO write a structured JSON to the same dir.

step_translate() {
  local case_dir="$1"; local timestamp="$2"
  local log_dir="$REPO_ROOT/logs/translate"
  mkdir -p "$log_dir"
  local log_file="$log_dir/${timestamp}_translate.log"
  echo "    Log: $log_file"
  echo "    Input: $INPUT_FILE"
  read -ra args <<< "$(provider_args)"

  # Resolve mesh override dir (mirrors step_mesh's MESH_OVERRIDE handling).
  # When MESH_OVERRIDE is set, pass --mesh so the translator reads
  # geometric_descriptors.json from that dir (BYOM-generated descriptors).
  # When unset, omit --mesh — run_translator.py falls back to
  # knowledge/templates/<template>/geometric_descriptors.json per its own contract.
  local mesh_args=()
  if [[ -n "${MESH_OVERRIDE:-}" ]]; then
    local mesh_dir
    if [[ -d "$MESH_OVERRIDE" ]]; then
      mesh_dir="$MESH_OVERRIDE"
    else
      mesh_dir="$(dirname "$MESH_OVERRIDE")"
    fi
    mesh_args=(--mesh "$mesh_dir")
  fi

  "$PY" scripts/run_translator.py \
    --input "$INPUT_FILE" \
    --output "$case_dir" \
    "${mesh_args[@]}" \
    "${args[@]}" 2>&1 | tee "$log_file"
  local translator_rc="${PIPESTATUS[0]}"
  if [[ "$translator_rc" -ne 0 ]]; then
    return "$translator_rc"
  fi

  # Verify the Translator's output uses the canonical derived values (inlet
  # velocity, k, omega, body force) computed by Python from user_parameters.
  # Catches the 2026-05-05 hallucination class where Sonnet computed the
  # right value then invented a "however" pivot to use a wrong number.
  # FISHFLOW_ALLOW_VALUE_DRIFT=1 overrides for explicit non-canonical experiments.
  echo "" | tee -a "$log_file"
  echo "    Verifying Translator output matches canonical derived values..." | tee -a "$log_file"
  if "$PY" -m fishflow.translate.value_check --case "$case_dir" "${mesh_args[@]}" --input "$INPUT_FILE" 2>&1 | tee -a "$log_file"; then
    :
  else
    echo "    value_check FAILED — Translator output disagrees with canonical formulas" | tee -a "$log_file"
    echo "    Set FISHFLOW_ALLOW_VALUE_DRIFT=1 only if the deviation is intentional" | tee -a "$log_file"
    return 1
  fi
  return 0
}

step_mesh() {
  local case_dir="$1"; local timestamp="$2"
  local log_dir="$REPO_ROOT/logs/mesh"
  mkdir -p "$log_dir"
  local log_file="$log_dir/${timestamp}_mesh.log"
  echo "    Log: $log_file"

  # Resolve mesh source. Two layouts are supported:
  #
  # 1. Simple (blockMesh-only) mesh: meshes/<name>/blockMeshDict at the top
  #    level. Existing layout for baseline_*, vertical_slot_baffled_*, etc.
  #
  # 2. Complex (snappyHexMesh + STL) mesh: meshes/<name>/system/blockMeshDict
  #    + meshes/<name>/system/snappyHexMeshDict + meshes/<name>/constant/triSurface/*.stl
  #    + optionally surfaceFeaturesDict, controlDict, etc. The presence of
  #    system/snappyHexMeshDict triggers the complex meshing chain.
  #
  # Source priority: --mesh override > template default.
  local mesh_dir
  if [[ -n "${MESH_OVERRIDE:-}" ]]; then
    if [[ -d "$MESH_OVERRIDE" ]]; then
      mesh_dir="$MESH_OVERRIDE"
    else
      # Direct file path — treat its parent as the mesh dir
      mesh_dir="$(dirname "$MESH_OVERRIDE")"
    fi
  else
    local template_name
    template_name=$("$PY" -c "
import json
d = json.load(open('$INPUT_FILE'))
print(d.get('template', 'vertical_slot'))
")
    mesh_dir="$REPO_ROOT/knowledge/templates/${template_name}/mesh"
  fi

  # Detect complex mesh (snappyHexMeshDict alongside blockMeshDict in system/)
  local is_complex_mesh=0
  local source_mesh
  if [[ -f "$mesh_dir/system/snappyHexMeshDict" && -f "$mesh_dir/system/blockMeshDict" ]]; then
    is_complex_mesh=1
    source_mesh="$mesh_dir/system/blockMeshDict"
  elif [[ -f "$mesh_dir/blockMeshDict" ]]; then
    source_mesh="$mesh_dir/blockMeshDict"
  else
    echo "ERROR: no blockMeshDict found in $mesh_dir (checked top-level and system/)" | tee "$log_file"
    return 1
  fi

  echo "    Mesh source:  ${mesh_dir#$REPO_ROOT/}" | tee "$log_file"
  if (( is_complex_mesh )); then
    echo "    Mesh type:    complex (snappyHexMesh + STL)" | tee -a "$log_file"
  else
    echo "    Mesh type:    simple (blockMesh only)" | tee -a "$log_file"
  fi
  mkdir -p "$case_dir/system"
  cp "$source_mesh" "$case_dir/system/blockMeshDict"
  echo "    Copying → ${case_dir#$REPO_ROOT/}/system/blockMeshDict" | tee -a "$log_file"

  # For complex meshes, also copy mesh-domain dicts from the mesh's system/
  # (snappyHexMeshDict, surfaceFeaturesDict, createPatchDict, changeDictionaryDict)
  # and constant/triSurface/ (the STL files). DO NOT copy solver-domain dicts
  # (controlDict, fvSchemes, fvSolution, functions) — those come from the
  # Translator and the mesh's versions are authored for blockMesh/snappyHexMesh
  # only (endTime=1, application=blockMesh) and would silently terminate the
  # solver after one iteration. This was a real bug in 2026-05-05 runs.
  if (( is_complex_mesh )); then
    # Whitelist of mesh-domain dict basenames we DO copy. Anything else is
    # treated as solver-domain and left untouched (Translator owns it).
    local mesh_dict_names=(
      "snappyHexMeshDict"
      "surfaceFeaturesDict"
      "createPatchDict"
      "topoSetDict"
      "topoSetDict_slice"
      "changeDictionaryDict"
      "decomposeParDict"
      "meshQualityDict"
    )
    for f in "$mesh_dir/system"/*; do
      local fname
      fname="$(basename "$f")"
      if [[ "$fname" == "blockMeshDict" ]]; then
        continue  # already copied above
      fi
      local is_mesh_dict=0
      for md in "${mesh_dict_names[@]}"; do
        if [[ "$fname" == "$md" ]]; then is_mesh_dict=1; break; fi
      done
      if (( is_mesh_dict )); then
        cp "$f" "$case_dir/system/$fname"
        echo "    Copying → ${case_dir#$REPO_ROOT/}/system/$fname" | tee -a "$log_file"
      else
        echo "    Skipping ${fname} (solver-domain — Translator owns this)" | tee -a "$log_file"
      fi
    done
    if [[ -d "$mesh_dir/constant/triSurface" ]]; then
      mkdir -p "$case_dir/constant/triSurface"
      cp -r "$mesh_dir/constant/triSurface"/* "$case_dir/constant/triSurface/"
      echo "    Copying → ${case_dir#$REPO_ROOT/}/constant/triSurface/ (STL features)" | tee -a "$log_file"
    fi
  fi

  # Optionally copy the mesh's zones.json (per-zone metrics, Phase A2). The
  # extractor auto-loads <case_dir>/zones.json if present; absence means
  # whole-domain metrics only (existing behavior).
  if [[ -f "$mesh_dir/zones.json" ]]; then
    echo "    Copying → ${case_dir#$REPO_ROOT/}/zones.json (per-zone metrics)" | tee -a "$log_file"
    cp "$mesh_dir/zones.json" "$case_dir/zones.json"
  fi

  # Subtask 47: copy the mesh's geometric_descriptors.json (STL-measured slot
  # widths + chamber dims; the source-of-truth file every downstream consumer
  # reads instead of user_parameters.slot_width_m etc.). BYOM emits it as part
  # of preprocess_stl; templates ship their own hand-authored copy.
  if [[ -f "$mesh_dir/geometric_descriptors.json" ]]; then
    echo "    Copying → ${case_dir#$REPO_ROOT/}/geometric_descriptors.json (STL-measured geometry)" | tee -a "$log_file"
    cp "$mesh_dir/geometric_descriptors.json" "$case_dir/geometric_descriptors.json"
  fi

  # Verify user_parameters consistency with the active mesh BEFORE meshing.
  # Mismatch (e.g. pool_width=1.5 in input vs 2.5m-wide mesh) silently distorts
  # the Translator's inlet BC. FISHFLOW_ALLOW_MESH_MISMATCH=1 overrides.
  echo "" | tee -a "$log_file"
  echo "    Verifying user_parameters consistency with active mesh..." | tee -a "$log_file"
  if "$PY" -m fishflow.openfoam.mesh_param_check --case "$case_dir" --input "$INPUT_FILE" 2>&1 | tee -a "$log_file"; then
    :
  else
    echo "    mesh_param_check FAILED — refusing to proceed with distorted physics" | tee -a "$log_file"
    return 1
  fi

  # Background blockMesh — produces the bulk grid (rectilinear, axis-aligned)
  echo "" | tee -a "$log_file"
  echo "    Running blockMesh..." | tee -a "$log_file"
  openfoam_exec "$case_dir" blockMesh 2>&1 | tee -a "$log_file"
  local blockmesh_rc="${PIPESTATUS[0]}"
  if [[ "$blockmesh_rc" -ne 0 ]]; then
    return "$blockmesh_rc"
  fi

  # Complex meshes: chain surfaceFeatures (if dict present) + snappyHexMesh +
  # restamp_patch (frontAndBack wall→empty per the convention from subtask 06).
  if (( is_complex_mesh )); then
    if [[ -f "$case_dir/system/surfaceFeaturesDict" ]]; then
      echo "" | tee -a "$log_file"
      echo "    Running surfaceFeatures..." | tee -a "$log_file"
      openfoam_exec "$case_dir" surfaceFeatures 2>&1 | tee -a "$log_file"
      local sf_rc="${PIPESTATUS[0]}"
      if [[ "$sf_rc" -ne 0 ]]; then
        echo "    surfaceFeatures FAILED" | tee -a "$log_file"
        return "$sf_rc"
      fi
    fi

    # Subtask 38 (BYOM v4 chamber-mode): the chamber chain builds a
    # TEMPORARY 3D mesh (multi-z-layer), runs snap freely in 3D, then
    # subsets the middle z-layer and collapses + rescales z to produce
    # the canonical 1-cell-thick 2D-depth-averaged final mesh. Gate on
    # the presence of system/topoSetDict_slice — only BYOM chamber-mode
    # cases ship that dict, so template / obstacles meshes keep the
    # simple `-overwrite` snap path.
    local use_v4_chamber_chain=0
    if [[ -f "$case_dir/system/topoSetDict_slice" ]]; then
      use_v4_chamber_chain=1
    fi

    echo "" | tee -a "$log_file"
    echo "    Running snappyHexMesh -overwrite..." | tee -a "$log_file"
    openfoam_exec "$case_dir" snappyHexMesh -overwrite 2>&1 | tee -a "$log_file"
    local shm_rc="${PIPESTATUS[0]}"
    if [[ "$shm_rc" -ne 0 ]]; then
      echo "    snappyHexMesh FAILED" | tee -a "$log_file"
      return "$shm_rc"
    fi

    if (( use_v4_chamber_chain )); then
      # ── Middle z-layer subset ─────────────────────────────────────────
      echo "" | tee -a "$log_file"
      echo "    Running topoSet -dict system/topoSetDict_slice (select middle z-layer)..." | tee -a "$log_file"
      openfoam_exec "$case_dir" \
        topoSet -dict system/topoSetDict_slice 2>&1 | tee -a "$log_file"
      local ts_slice_rc="${PIPESTATUS[0]}"
      if [[ "$ts_slice_rc" -ne 0 ]]; then
        echo "    topoSet (slice) FAILED" | tee -a "$log_file"
        return "$ts_slice_rc"
      fi

      echo "" | tee -a "$log_file"
      echo "    Running subsetMesh middle_layer -overwrite -noFields..." | tee -a "$log_file"
      # -noFields: skip subsetting 0/ field entries. The translate step
      # wrote those before snap created `chamber_surface`, so a naive
      # subsetMesh would fail when it tries to read a patchField entry
      # for the snap-introduced patch. patch_completer at the end of the
      # mesh step backfills BC entries for whatever patches survive.
      openfoam_exec "$case_dir" \
        subsetMesh middle_layer -overwrite -noFields 2>&1 | tee -a "$log_file"
      local sm_rc="${PIPESTATUS[0]}"
      if [[ "$sm_rc" -ne 0 ]]; then
        echo "    subsetMesh FAILED" | tee -a "$log_file"
        return "$sm_rc"
      fi

      # ── Collapse + rescale z to [0, Z_EXTENT_M=0.1] ───────────────────
      echo "" | tee -a "$log_file"
      echo "    Running byom.collapse_to_slab (clamp + rescale z)..." | tee -a "$log_file"
      if "$PY" -m byom.collapse_to_slab --case "$case_dir" 2>&1 | tee -a "$log_file"; then
        :
      else
        echo "    byom.collapse_to_slab FAILED" | tee -a "$log_file"
        return 1
      fi

      # ── Inlet/outlet/walls patch extraction (same as v3) ──────────────
      echo "" | tee -a "$log_file"
      echo "    Running topoSet -dict system/topoSetDict..." | tee -a "$log_file"
      openfoam_exec "$case_dir" \
        topoSet -dict system/topoSetDict 2>&1 | tee -a "$log_file"
      local ts_rc="${PIPESTATUS[0]}"
      if [[ "$ts_rc" -ne 0 ]]; then
        echo "    topoSet FAILED" | tee -a "$log_file"
        return "$ts_rc"
      fi

      echo "" | tee -a "$log_file"
      echo "    Running createPatch -overwrite..." | tee -a "$log_file"
      openfoam_exec "$case_dir" \
        createPatch -overwrite 2>&1 | tee -a "$log_file"
      local cp_rc="${PIPESTATUS[0]}"
      if [[ "$cp_rc" -ne 0 ]]; then
        echo "    createPatch FAILED" | tee -a "$log_file"
        return "$cp_rc"
      fi

      # Strip zero-sized patches (e.g. oldInternalFaces, whose faces
      # migrated into the new frontAndBack patch). OF12 createPatch
      # auto-cleans pre-existing zero-sized patches but leaves new ones
      # empty; without this step patch_completer chokes on the stale
      # `internal`-type entry.
      echo "" | tee -a "$log_file"
      echo "    Running byom.strip_empty_patches..." | tee -a "$log_file"
      if "$PY" -m byom.strip_empty_patches --case "$case_dir" 2>&1 | tee -a "$log_file"; then
        :
      else
        echo "    byom.strip_empty_patches FAILED" | tee -a "$log_file"
        return 1
      fi

      # Remove snappy refinement-tracking fields that downstream doesn't
      # use and that can confuse patch_completer when createPatch adds
      # new patches without field entries.
      for f in cellLevel pointLevel; do
        if [[ -f "$case_dir/0/$f" ]]; then
          rm -f "$case_dir/0/$f"
          echo "    Removed snappy meta-field 0/$f (not used downstream)" | tee -a "$log_file"
        fi
      done
    fi

    # Restamp frontAndBack from wall (required for snappy) to empty (required
    # for 2D depth-averaged solver). Per role-definition Convention #2.
    # See fishflow/openfoam/restamp_patch.py.
    echo "" | tee -a "$log_file"
    echo "    Restamping frontAndBack patch type wall → empty..." | tee -a "$log_file"
    if "$PY" -m fishflow.openfoam.restamp_patch --case "$case_dir" --patch frontAndBack --type empty 2>&1 | tee -a "$log_file"; then
      :
    else
      echo "    restamp_patch FAILED — refusing to proceed (frontAndBack must be empty for the 2D solver)" | tee -a "$log_file"
      return 1
    fi
  fi

  # Validate the generated polyMesh deterministically. Critical errors stop the
  # pipeline (running CFD on a broken mesh produces garbage verdicts).
  # See docs/future/mesh_validation.md for the architecture rationale.
  echo "" | tee -a "$log_file"
  echo "    Validating mesh with checkMesh..." | tee -a "$log_file"
  local check_log="$case_dir/checkMesh.log"
  openfoam_exec "$case_dir" \
    checkMesh -allTopology -allGeometry > "$check_log" 2>&1
  # checkMesh exits 0 even on critical errors — parse stdout for verdict.
  # Subtask 42 (2026-05-13): leading-whitespace tolerance on the `***`
  # marker regex. OF12 indents some critical-error lines by one space
  # (e.g., `   ***Number of faces sharing same edges with another face: ...`),
  # which the original `^\*\*\*` regex missed. The `\s*` prefix catches
  # both flush-left and indented variants without changing the spirit of
  # the gate.
  if grep -qE '(^\s*\*\*\*|Failed [0-9]+ mesh check)' "$check_log"; then
    echo "    checkMesh: CRITICAL ERRORS DETECTED" | tee -a "$log_file"
    grep -E '^\s*\*\*\*|Failed [0-9]+ mesh check' "$check_log" | head -5 | tee -a "$log_file"
    echo "    Full log: $check_log" | tee -a "$log_file"
    # FISHFLOW_ALLOW_CHECKMESH_WARNINGS=1 overrides the strict gate. Use only
    # when the underlying mesh quality is acceptable for the intended solver
    # (e.g. RANS tolerates low-fraction concavity, marginal non-orthogonality
    # below 65). See byom v4 paid validation: 1 concave cell out of 19608
    # (0.005%) at non-ortho 21.7 / 65 + skewness 2.03 / 4 — strict gate
    # rejects but solver runs fine.
    if [ "${FISHFLOW_ALLOW_CHECKMESH_WARNINGS:-0}" = "1" ]; then
      echo "    FISHFLOW_ALLOW_CHECKMESH_WARNINGS=1 set — proceeding despite gate" | tee -a "$log_file"
    else
      echo "    Set FISHFLOW_ALLOW_CHECKMESH_WARNINGS=1 to override if mesh quality" | tee -a "$log_file"
      echo "    is acceptable for the intended solver." | tee -a "$log_file"
      return 1
    fi
  fi
  if grep -q "^Mesh OK\." "$check_log"; then
    echo "    checkMesh: Mesh OK (no warnings)" | tee -a "$log_file"
  else
    # No critical errors but didn't see the clean-mesh marker — warnings present
    echo "    checkMesh: passed with warnings (see $check_log)" | tee -a "$log_file"
  fi

  # Backfill BC entries for any patches the Translator didn't enumerate
  # (e.g. baffles in custom meshes). Deterministic: defaults wall-type patches
  # by copying from existing wall entries; fails loudly on unhandled types.
  # See fishflow/openfoam/patch_completer.py for the rationale.
  echo "" | tee -a "$log_file"
  echo "    Completing boundary conditions for any unhandled patches..." | tee -a "$log_file"
  if "$PY" -m fishflow.openfoam.patch_completer --case "$case_dir" 2>&1 | tee -a "$log_file"; then
    :
  else
    echo "    patch_completer FAILED — see log; refusing to proceed to solve" | tee -a "$log_file"
    return 1
  fi
  return 0
}

step_solve() {
  local case_dir="$1"; local timestamp="$2"
  local log_dir="$REPO_ROOT/logs/solve"
  mkdir -p "$log_dir"
  local log_file="$log_dir/${timestamp}_solve.log"
  echo "    Log: $log_file"
  openfoam_exec "$case_dir" \
    foamRun -solver incompressibleFluid 2>&1 | tee "$log_file"
  local solve_rc="${PIPESTATUS[0]}"
  if [[ "$solve_rc" -ne 0 ]]; then
    return "$solve_rc"
  fi

  # Compute derived fields (vorticity, Q-criterion) via foamPostProcess.
  # These give the Biology agent real values for vorticity_threshold + Q checks
  # instead of having to invent them. See docs/timeline.md hallucination
  # finding 2026-05-04 for why this matters.
  echo "" | tee -a "$log_file"
  echo "    Computing derived fields (vorticity, Q-criterion)..." | tee -a "$log_file"
  openfoam_exec "$case_dir" bash -c "
    foamPostProcess -func vorticity -latestTime &&
    foamPostProcess -func 'mag(vorticity)' -latestTime &&
    foamPostProcess -func Q -latestTime
  " 2>&1 | tee -a "$log_file"
  return "${PIPESTATUS[0]}"
}

step_render() {
  local case_dir="$1"; local timestamp="$2"
  local log_dir="$REPO_ROOT/logs/render"
  mkdir -p "$log_dir"
  local log_file="$log_dir/${timestamp}_render.log"
  echo "    Log: $log_file"
  # --input enables the species-aware slates (zone_overlay + fish_compatibility,
  # subtask 10). When omitted, run_render.py only emits the four flow-field
  # plates (back-compat). With --input, it reads species/life_stage from the
  # input JSON and renders the biological-tolerance colormap too.
  "$PY" scripts/run_render.py \
    --case "$case_dir" \
    --input "$INPUT_FILE" \
    --title "Vertical-slot ladder" 2>&1 | tee "$log_file"
  return "${PIPESTATUS[0]}"
}

step_assess() {
  local case_dir="$1"; local timestamp="$2"
  local log_dir="$REPO_ROOT/logs/assess"
  mkdir -p "$log_dir"
  local log_file="$log_dir/${timestamp}_assess.log"
  echo "    Log: $log_file"
  echo "    Input: $INPUT_FILE"
  read -ra args <<< "$(provider_args_biology)"
  "$PY" scripts/run_biology.py \
    --case "$case_dir" \
    --input "$INPUT_FILE" \
    "${args[@]}" 2>&1 | tee "$log_file"
  return "${PIPESTATUS[0]}"
}

step_report() {
  local case_dir="$1"; local timestamp="$2"
  local log_dir="$REPO_ROOT/logs/report"
  mkdir -p "$log_dir"
  local log_file="$log_dir/${timestamp}_report.log"
  echo "    Log: $log_file"
  "$PY" scripts/run_report.py --case "$case_dir" 2>&1 | tee "$log_file"
  return "${PIPESTATUS[0]}"
}

# ── Pipeline orchestrator ─────────────────────────────────────────────────────
run_pipeline() {
  local from_step="${1:-translate}"
  local to_step="${2:-${STEPS[-1]}}"

  local from_idx; from_idx=$(step_index "$from_step") || exit 1
  local to_idx;   to_idx=$(step_index "$to_step")   || exit 1
  if (( from_idx > to_idx )); then
    echo "ERROR: --from step '$from_step' is after --step '$to_step'" >&2
    exit 1
  fi

  # Pick or reuse a case directory
  local timestamp case_dir
  if (( from_idx == 0 )); then
    # Fresh run — new case dir, new timestamp
    timestamp="$(date -u +%Y-%m-%dT%H%M%SZ)"
    case_dir="$REPO_ROOT/.tmp/pipeline_${timestamp}"
  else
    # Reusing existing — find the most recent .tmp/pipeline_*/
    case_dir="$(ls -td "$REPO_ROOT"/.tmp/pipeline_*/ 2>/dev/null | head -1 | sed 's:/$::')"
    if [[ -z "$case_dir" || ! -d "$case_dir" ]]; then
      echo "ERROR: --from $from_step requires an existing case in .tmp/pipeline_*/" >&2
      echo "       Run --pipeline (or --pipeline --step translate) first." >&2
      exit 1
    fi
    timestamp="$(date -u +%Y-%m-%dT%H%M%SZ)"
    echo "==> Reusing existing case: $case_dir"
  fi
  export FISHFLOW_RUN_TIMESTAMP="$timestamp"

  # Steps that need an API key
  local needs_api=0
  for ((i=from_idx; i<=to_idx; i++)); do
    case "${STEPS[$i]}" in
      translate|assess) needs_api=1 ;;
    esac
  done
  (( needs_api )) && require_api_key

  echo ""
  echo "==> FishFlow pipeline run"
  echo "    Run timestamp: $timestamp"
  echo "    Case dir:      $case_dir"
  echo "    Steps:         ${STEPS[@]:from_idx:to_idx-from_idx+1}"
  echo "    (full order:   ${STEPS[*]})"
  echo ""

  local rc=0
  for ((i=from_idx; i<=to_idx; i++)); do
    local step="${STEPS[$i]}"
    local n=$((i - from_idx + 1))
    local total=$((to_idx - from_idx + 1))
    echo "── Step $n/$total: $step ───────────────────────────────"
    local step_start=$SECONDS
    if step_"$step" "$case_dir" "$timestamp"; then
      local step_seconds=$((SECONDS - step_start))
      # Structured wall-clock log per step — read by the report builder
      # for the §"Wall-clock summary" subsection (scaling visibility).
      local timing_dir="$REPO_ROOT/logs/$step"
      mkdir -p "$timing_dir"
      "$PY" -c "
import json, datetime
ts = datetime.datetime.now(datetime.UTC).strftime('%Y-%m-%dT%H%M%SZ')
out = {'step': '$step', 'wall_clock_seconds': $step_seconds, 'timestamp_utc': ts, 'run_timestamp': '$timestamp'}
open('$timing_dir/${timestamp}_${step}_timing.json', 'w').write(json.dumps(out, indent=2))
"
      printf '    Wall clock: %ds\n' "$step_seconds"
      echo ""
    else
      rc=$?
      echo ""
      echo "==> Step '$step' FAILED (exit $rc). Stopping pipeline."
      echo "    See logs/$step/${timestamp}_${step}.log for details."
      exit "$rc"
    fi
  done

  echo "==> Pipeline succeeded."
  echo "    Case:    $case_dir"
  echo "    Logs:    logs/<step>/${timestamp}_<step>.{log,json}"

  # Summarize cost across LLM steps if available
  local translate_json="$REPO_ROOT/logs/translate/${timestamp}_translate.json"
  local assess_json="$REPO_ROOT/logs/assess/${timestamp}_assess.json"
  if [[ -f "$translate_json" || -f "$assess_json" ]]; then
    "$PY" -c "
import json, os
from pathlib import Path
def load(p):
    return json.load(open(p)) if os.path.exists(p) else None
def fmt(v): return f'\${v:.4f}' if v is not None else 'unknown'
t = load('$translate_json')
b = load('$assess_json')
print()
print('── Pipeline cost ───────────────────────────────────────')
total_cost = 0.0
total_tokens = 0
if t:
    c = t['llm']['cost_usd']; tk = t['llm']['total_tokens']
    print(f'    Translate: {fmt(c)} ({tk} tok)')
    total_cost += c or 0; total_tokens += tk
if b:
    c = b['llm']['cost_usd']; tk = b['llm']['total_tokens']
    print(f'    Assess:    {fmt(c)} ({tk} tok)')
    total_cost += c or 0; total_tokens += tk
print(f'    TOTAL:     {fmt(total_cost)} ({total_tokens} tok)')
"
  fi
}

# ── Scenario-matrix runner ────────────────────────────────────────────────────
# Iterates the SCENARIO_* arrays, filters by --happy/--sad/--all, runs each
# through the full pipeline, prompts between runs unless --no-prompt set.
# After all runs, prints a summary table of expected vs actual verdicts.
run_scenario_matrix() {
  local target_filter="$1"   # "happy", "sad", or "all"
  local prompt="$2"          # "true" or "false"

  local total=${#SCENARIO_NAMES[@]}
  local results=()           # accumulate "name|expected|actual|status"

  for i in "${!SCENARIO_NAMES[@]}"; do
    local name="${SCENARIO_NAMES[$i]}"
    local mesh="${SCENARIO_MESHES[$i]}"
    local input="${SCENARIO_INPUTS[$i]}"
    local expected="${SCENARIO_EXPECTED[$i]}"

    # Filter by target
    case "$target_filter" in
      happy)
        [[ "$expected" == "happy" ]] || continue
        ;;
      sad)
        # "sad" includes both `sad` and `marginal` — anything not happy
        [[ "$expected" == "sad" || "$expected" == "marginal" ]] || continue
        ;;
      all) ;;
      *)   echo "ERROR: unknown filter '$target_filter'"; return 1 ;;
    esac

    echo ""
    echo "═══════════════════════════════════════════════════════════════════"
    echo "  Scenario: $name"
    echo "  Expected: $expected"
    echo "  Mesh:     ${mesh:-<template default>}"
    echo "  Input:    $input"
    echo "═══════════════════════════════════════════════════════════════════"

    if [[ "$prompt" == "true" ]]; then
      read -p "  Run this scenario? [Y/n/s(kip)/q(uit)] " -n 1 -r answer
      echo ""
      case "$answer" in
        ""|y|Y) ;;
        s|S) echo "  Skipped."; results+=("$name|$expected|skipped|skip"); continue ;;
        q|Q) echo "  Quitting."; break ;;
        *) echo "  (unknown response, skipping)"; results+=("$name|$expected|skipped|skip"); continue ;;
      esac
    fi

    # Set overrides for this run; export for child processes
    MESH_OVERRIDE="$mesh"
    INPUT_FILE="$REPO_ROOT/$input"
    export MESH_OVERRIDE INPUT_FILE

    # Run the full pipeline. run_pipeline sets FISHFLOW_RUN_TIMESTAMP.
    local last_step="${STEPS[-1]}"
    if run_pipeline translate "$last_step"; then
      # Pull the actual verdict from the assess.json this run produced
      local assess_json="$REPO_ROOT/logs/assess/${FISHFLOW_RUN_TIMESTAMP}_assess.json"
      local actual="unknown"
      if [[ -f "$assess_json" ]]; then
        actual=$("$PY" -c "
import json
d = json.load(open('$assess_json'))
v = d.get('verdict', {}).get('verdict', '')
print({'fish_friendly':'happy','marginal':'marginal','not_fish_friendly':'sad'}.get(v, 'unknown'))
")
      fi
      results+=("$name|$expected|$actual|ok")
    else
      results+=("$name|$expected|ERROR|fail")
    fi
  done

  # ── Summary ──
  echo ""
  echo "═══════════════════════════════════════════════════════════════════"
  echo "  Test matrix summary  ($target_filter)"
  echo "═══════════════════════════════════════════════════════════════════"
  printf "  %-30s %-12s %-12s %s\n" "Scenario" "Expected" "Actual" "Result"
  printf "  %-30s %-12s %-12s %s\n" "─────────────────────────" "──────────" "──────────" "──────"
  local matched=0
  local total_run=0
  for r in "${results[@]}"; do
    IFS='|' read -r name exp act status <<< "$r"
    local mark
    case "$status" in
      skip) mark="—" ;;
      fail) mark="✗ ERROR" ;;
      ok)
        total_run=$((total_run + 1))
        if [[ "$exp" == "$act" ]]; then
          mark="✓"; matched=$((matched + 1))
        else
          mark="✗ mismatch"
        fi
        ;;
    esac
    printf "  %-30s %-12s %-12s %s\n" "$name" "$exp" "$act" "$mark"
  done
  echo ""
  echo "  $matched / $total_run scenarios matched expected verdict"
  if (( total_run > matched )); then
    echo "  Mismatches indicate verdict-logic gaps — investigate the relevant logs/assess/ JSON"
    return 1
  fi
}

# ── Multi-model Biology comparison ────────────────────────────────────────────
# Runs the CFD pipeline ONCE (translate → mesh → solve → render), then runs
# the Biology agent against that converged case using each of haiku, sonnet,
# opus. Outputs go to logs/comparisons/<timestamp>_<scenario>/<model>/, with
# a comparison.md summary written by scripts/compare_biology_runs.py.
#
# Cost approx (per scenario):
#   Haiku   ~$0.015
#   Sonnet  ~$0.05
#   Opus    ~$0.20
#   Plus pipeline-pre-Biology (Translator + render): ~$0.025
# Total per --compare run: ~$0.30
COMPARE_MODELS=(
  "anthropic/claude-haiku-4.5:haiku"
  "anthropic/claude-sonnet-4.5:sonnet"
  "anthropic/claude-opus-4.5:opus"
)

run_biology_comparison() {
  if [[ -z "${OPENROUTER_API_KEY:-}" ]]; then
    echo "ERROR: --compare requires OPENROUTER_API_KEY (Sonnet + Opus need it)" >&2
    exit 1
  fi

  local timestamp scenario_name comparison_dir
  timestamp="$(date -u +%Y-%m-%dT%H%M%SZ)"
  scenario_name="$(basename "$INPUT_FILE" .json)"
  comparison_dir="$REPO_ROOT/logs/comparisons/${timestamp}_${scenario_name}"
  mkdir -p "$comparison_dir"

  # Shared timestamp so the per-step logs from the CFD prelude all match
  export FISHFLOW_RUN_TIMESTAMP="$timestamp"

  # run_pipeline creates .tmp/pipeline_<timestamp>/ (hardcoded). We share the
  # timestamp via FISHFLOW_RUN_TIMESTAMP so Stage 2 can find the converged case.
  local case_dir="$REPO_ROOT/.tmp/pipeline_${timestamp}"

  echo ""
  echo "═══════════════════════════════════════════════════════════════════"
  echo "  Biology comparison run"
  echo "═══════════════════════════════════════════════════════════════════"
  echo "  Scenario:        $scenario_name"
  echo "  Input:           $INPUT_FILE"
  echo "  Comparison dir:  ${comparison_dir#$REPO_ROOT/}"
  echo "  Case dir:        ${case_dir#$REPO_ROOT/}"
  echo "  Models:          ${COMPARE_MODELS[*]}"
  echo ""

  # Stage 1: CFD pipeline (translate → mesh → solve → render). Single run,
  # using Haiku for the Translator (cheap; we're not comparing translator output).
  echo "── Stage 1: CFD pipeline (translate → mesh → solve → render) ──"
  MESH_OVERRIDE="$MESH_OVERRIDE" INPUT_FILE="$INPUT_FILE" \
    run_pipeline translate render
  local cfd_rc=$?
  if [[ "$cfd_rc" -ne 0 ]]; then
    echo "==> CFD prelude failed; cannot run Biology comparison." >&2
    exit "$cfd_rc"
  fi

  # Stage 2: Biology N times against the same case
  for entry in "${COMPARE_MODELS[@]}"; do
    local model="${entry%:*}"
    local label="${entry#*:}"
    local model_dir="$comparison_dir/$label"
    mkdir -p "$model_dir"

    echo ""
    echo "── Stage 2: Biology with $label ($model) ──"
    local log_file="$model_dir/assess.log"

    # Note: assess JSON gets written to logs/assess/<ts>_assess.json by
    # run_biology.py; we'll copy it into the model_dir after the call.
    "$PY" scripts/run_biology.py \
      --case "$case_dir" \
      --input "$INPUT_FILE" \
      --provider openrouter \
      --model "$model" \
      2>&1 | tee "$log_file"
    local bio_rc="${PIPESTATUS[0]}"

    # Copy the just-written assess.json into the model_dir
    local latest_assess
    latest_assess="$(ls -t "$REPO_ROOT/logs/assess/"*_assess.json | head -1)"
    if [[ -f "$latest_assess" ]]; then
      cp "$latest_assess" "$model_dir/assess.json"
      echo "    Saved: $model_dir/assess.json" | tee -a "$log_file"
    fi

    if [[ "$bio_rc" -ne 0 ]]; then
      echo "    WARNING: Biology with $label exited $bio_rc — continuing with next model" >&2
    fi
  done

  # Stage 3: Comparison summary
  echo ""
  echo "── Stage 3: Comparison summary ──"
  if [[ -x "$REPO_ROOT/scripts/compare_biology_runs.py" || -f "$REPO_ROOT/scripts/compare_biology_runs.py" ]]; then
    "$PY" "$REPO_ROOT/scripts/compare_biology_runs.py" "$comparison_dir" \
      | tee "$comparison_dir/comparison.md"
  else
    echo "    (scripts/compare_biology_runs.py not found — skipping summary)"
  fi

  echo ""
  echo "==> Biology comparison complete."
  echo "    Results: $comparison_dir"
  echo "    Per-model: $comparison_dir/{haiku,sonnet,opus}/assess.{json,log}"
  echo "    Summary:   $comparison_dir/comparison.md"
}

# ── Argument parsing ──────────────────────────────────────────────────────────
mode=""
from_step=""
to_step=""
INPUT_FILE="$REPO_ROOT/examples/sample_input.json"
MESH_OVERRIDE=""
matrix_filter=""           # set by --happy / --sad / --all
prompt_between="true"      # set false by --no-prompt / -y

while [[ $# -gt 0 ]]; do
  case "$1" in
    --pipeline|pipeline)  mode="pipeline"; shift ;;
    --full|full)          mode="full"; shift ;;
    --step)               to_step="$2"; shift 2 ;;
    --from)               from_step="$2"; shift 2 ;;
    --input)              INPUT_FILE="$2"; shift 2 ;;
    --mesh)               MESH_OVERRIDE="$2"; shift 2 ;;
    --happy)              matrix_filter="happy"; mode="matrix"; shift ;;
    --sad)                matrix_filter="sad"; mode="matrix"; shift ;;
    --all)                matrix_filter="all"; mode="matrix"; shift ;;
    --compare)            mode="compare"; shift ;;
    --no-prompt|-y|--yes) prompt_between="false"; shift ;;
    -h|--help)            mode="help"; shift ;;
    "")                   shift ;;
    *)                    echo "Unknown arg: $1"; mode="help"; shift ;;
  esac
done

export INPUT_FILE MESH_OVERRIDE

case "${mode:-fast}" in
  fast|"")
    echo "==> Running fast smoke tests (no API key, no Docker)"
    "$PY" -m pytest tests/test_smoke.py -v --tb=short
    echo ""
    echo "==> Fast smoke tests passed."
    echo "    For pipeline tests: ./scripts/smoke_test.sh --pipeline"
    ;;
  full)
    echo "==> Running fast smoke tests"
    "$PY" -m pytest tests/test_smoke.py -v --tb=short
    echo ""
    echo "==> Running integration tests (real LLM call + Docker)"
    "$PY" -m pytest tests/test_integration.py -v -s --tb=short
    echo ""
    echo "==> All smoke tests passed."
    ;;
  pipeline)
    # Default --step is the last step in STEPS (currently 'report'). Don't
    # hardcode the name — STEPS may grow.
    last_step="${STEPS[-1]}"
    run_pipeline "${from_step:-translate}" "${to_step:-$last_step}"
    ;;
  matrix)
    # Multi-scenario test runner. Filters by --happy / --sad / --all.
    require_api_key
    run_scenario_matrix "$matrix_filter" "$prompt_between"
    ;;
  compare)
    # Multi-model Biology comparison: run CFD pipeline once, then run Biology
    # against the converged case using each of haiku/sonnet/opus and capture
    # the per-model outputs into logs/comparisons/<timestamp>_<scenario>/.
    # Used to evaluate which model handles recommendation arithmetic +
    # hydraulic-direction reasoning correctly.
    require_api_key
    run_biology_comparison
    ;;
  help)
    sed -n '2,/^set/p' "$0" | sed 's/^# \?//'
    ;;
esac
