#!/usr/bin/env python3
"""
build_knowledge_base.py

Extracts and cleans OpenFOAM 12 tutorial cases into FishFlow's knowledge/base/.
Designed to run inside the fishflow/openfoam:12 container with /opt/openfoam12
available and the FishFlow knowledge/ directory mounted at /knowledge.

Usage (from FishFlow repo root):
  docker run --rm \\
    -v "$(pwd)/scripts/build_knowledge_base.py:/build.py:ro" \\
    -v "$(pwd)/knowledge:/knowledge" \\
    fishflow/openfoam:12 \\
    python3 /build.py

Outputs (to /knowledge/base/):
  openfoam_solvers.json     — solver -> required files map
  turbulence_models.json    — turbulence model metadata
  reference_cases.json      — cleaned tutorial cases with metadata + tags
"""

import json
import os
import re
from pathlib import Path

TUTORIALS_ROOT = Path("/opt/openfoam12/tutorials")
OUTPUT_ROOT = Path("/knowledge/base")

# Solver modules in scope for hydraulic CFD on fish passage.
# Excludes: combustion, compressible, multiphase Eulerian, particles, solid mechanics, etc.
IN_SCOPE_SOLVER_MODULES = [
    "incompressibleFluid",
    # Future: "incompressibleVoF" (free surface), "potentialFoam" (initialization),
    # "mesh" (blockMesh / snappyHexMesh patterns).
    # Keep MVP narrow per project_mvp_scope.md.
]

# Strip the OpenFOAM ASCII art header block at the top of every file.
HEADER_RE = re.compile(
    r"/\*-+\*-\s*C\+\+\s*-\*-+\*\\.*?\\\*-+\*/",
    re.DOTALL,
)
# Strip the "// * * * * * * * * //" separator lines (kept lone, but not inside dicts)
SEPARATOR_RE = re.compile(r"^//\s*\*[\s\*]+//\s*$", re.MULTILINE)


def clean_file_contents(text: str) -> str:
    """Strip OpenFOAM ASCII art headers and separator comments. Normalize whitespace."""
    text = HEADER_RE.sub("", text)
    text = SEPARATOR_RE.sub("", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text + "\n"


def parse_simple_dict(text: str) -> dict:
    """
    Pull top-level key->value pairs from an OpenFOAM dictionary.
    Handles only flat `key value;` lines. Returns string values, no type conversion.
    """
    out = {}
    for match in re.finditer(r"^\s*(\w+)\s+([^;{}\n]+?);\s*$", text, re.MULTILINE):
        key, val = match.group(1), match.group(2).strip()
        if key not in out:
            out[key] = val
    return out


def extract_boundary_types(field_text: str) -> list[str]:
    """Pull all `type X;` values from a 0/<field> file's boundaryField block."""
    return sorted(set(re.findall(r"type\s+(\w+)\s*;", field_text)))


def extract_patch_names(field_text: str) -> list[str]:
    """
    Crude patch-name extraction from a 0/<field> file.
    Looks for `name { type ... }` blocks within boundaryField.
    """
    bf_match = re.search(r"boundaryField\s*\{(.*)\}\s*$", field_text, re.DOTALL)
    if not bf_match:
        return []
    body = bf_match.group(1)
    names = re.findall(r"^\s*(\w+)\s*\{", body, re.MULTILINE)
    return sorted(set(n for n in names if n != "boundaryField"))


def detect_dimensionality(blockmesh_text: str) -> str:
    """Return '2D' if blockMesh has any block with 1 cell in any direction, else '3D'."""
    block_match = re.search(r"hex\s+\([^)]+\)\s+\((\d+)\s+(\d+)\s+(\d+)\)", blockmesh_text)
    if not block_match:
        return "unknown"
    n = [int(x) for x in block_match.groups()]
    return "2D" if 1 in n else "3D"


def case_metadata(case_path: Path, files: dict) -> dict:
    """Build metadata dict for a single case from its file contents."""
    meta = {
        "case_path": str(case_path.relative_to(TUTORIALS_ROOT)),
        "solver_module": case_path.relative_to(TUTORIALS_ROOT).parts[0],
    }

    # Parse controlDict — solver name (OF12 uses `solver` under `foamRun`)
    cd = files.get("system/controlDict", "")
    cd_dict = parse_simple_dict(cd)
    meta["application"] = cd_dict.get("application")
    solver = cd_dict.get("solver") or cd_dict.get("application")
    # OF12 "monitor wrapper" pattern: solver=functions, real solver in subSolver
    if solver == "functions":
        solver = cd_dict.get("subSolver", solver)
    meta["solver"] = solver

    # Parse momentumTransport — turbulence type and model
    mt = files.get("constant/momentumTransport", "")
    mt_dict = parse_simple_dict(mt)
    meta["turbulence_type"] = mt_dict.get("simulationType", "laminar")
    # Model name lives nested in RAS{} or LES{} blocks
    model_match = re.search(r"(?:RAS|LES)\s*\{[^}]*?model\s+(\w+)\s*;", mt, re.DOTALL)
    meta["turbulence_model"] = model_match.group(1) if model_match else None

    # Dimensionality from blockMeshDict
    bm = files.get("system/blockMeshDict", "")
    meta["dimensionality"] = detect_dimensionality(bm) if bm else "unknown"

    # Boundary types and patch names from 0/U (canonical for any fluid case)
    u_field = files.get("0/U", "")
    meta["boundary_types"] = extract_boundary_types(u_field)
    meta["patches"] = extract_patch_names(u_field)

    # Tags for retrieval filtering
    tags = []
    if meta["turbulence_type"] == "RAS":
        tags.append("rans")
    elif meta["turbulence_type"] == "LES":
        tags.append("les")
    if meta["dimensionality"] == "2D":
        tags.append("2d")
    elif meta["dimensionality"] == "3D":
        tags.append("3d")
    if any("Wall" in bt or bt == "noSlip" for bt in meta["boundary_types"]):
        tags.append("wall_bounded")
    if "MRF" in cd or "mrf" in cd.lower() or "rotor" in str(case_path).lower():
        tags.append("rotating")
    if "moving" in str(case_path).lower() or "wingMotion" in str(case_path):
        tags.append("moving_mesh")
    if "particle" in str(case_path).lower() or "hopper" in str(case_path).lower():
        tags.append("particles")
    meta["tags"] = sorted(tags)

    return meta


def read_case_files(case_dir: Path) -> dict:
    """
    Read all OpenFOAM files in a case directory (system/, constant/, 0/).

    Treats `<name>.orig` as the canonical `<name>` when no non-orig exists
    (tutorial pattern: Allrun script copies `.orig` to active filename).
    Skips `.gz` compressed scratch files entirely.
    """
    files = {}
    for subdir in ("system", "constant", "0"):
        d = case_dir / subdir
        if not d.is_dir():
            continue
        # First pass: gather candidate paths
        candidates: dict[str, Path] = {}
        for fp in sorted(d.glob("*")):
            if not fp.is_file() or fp.name.startswith("."):
                continue
            if fp.name.endswith(".gz"):
                continue
            base = fp.name[:-5] if fp.name.endswith(".orig") else fp.name
            # Prefer non-.orig over .orig if both present
            if base in candidates and not candidates[base].name.endswith(".orig"):
                continue
            candidates[base] = fp
        # Second pass: read and clean
        for base, fp in candidates.items():
            try:
                text = fp.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue
            files[f"{subdir}/{base}"] = clean_file_contents(text)
    return files


def build_solver_required_files(cases: dict) -> dict:
    """
    For each solver, the files seen in at least 50% of cases using it.
    Files seen rarely are case-specific extras (probes, monitors, special meshes),
    not solver requirements.
    """
    # Group files by solver, counting frequency
    file_counts: dict[str, dict[str, int]] = {}
    case_counts: dict[str, int] = {}
    for entry in cases.values():
        solver = entry["metadata"]["solver"]
        if not solver:
            continue
        case_counts[solver] = case_counts.get(solver, 0) + 1
        counts = file_counts.setdefault(solver, {})
        for f in entry["files"]:
            counts[f] = counts.get(f, 0) + 1

    out = {}
    for solver, counts in sorted(file_counts.items()):
        threshold = max(1, case_counts[solver] // 2)
        required = sorted(f for f, c in counts.items() if c >= threshold)
        out[solver] = {
            "required_files": required,
            "n_cases_observed": case_counts[solver],
        }
    return out


def build_turbulence_models(cases: dict) -> dict:
    """For each turbulence model, the extra FIELDS it contributes.

    A turbulence model only contributes field files (in 0/) — never solver
    settings (system/) or geometry constants (constant/). Filter accordingly,
    then require a field to appear in >=80% of cases using that model so we
    drop incidental fields (T, s, etc.) that came from cases doing extra
    physics on the side.
    """
    base_fields = {"0/U", "0/p"}
    THRESHOLD = 0.8
    # Group cases by turbulence model; record per-field appearance counts
    field_counts: dict[str, dict[str, int]] = {}
    case_counts: dict[str, int] = {}
    type_by_model: dict[str, str] = {}
    for entry in cases.values():
        model = entry["metadata"]["turbulence_model"]
        ttype = entry["metadata"]["turbulence_type"]
        if not model:
            continue
        case_counts[model] = case_counts.get(model, 0) + 1
        type_by_model[model] = ttype
        counts = field_counts.setdefault(model, {})
        for f in entry["files"]:
            if f.startswith("0/") and f not in base_fields:
                counts[f] = counts.get(f, 0) + 1

    out = {}
    for model, counts in sorted(field_counts.items()):
        threshold = max(1, int(case_counts[model] * THRESHOLD))
        extras = sorted(f for f, c in counts.items() if c >= threshold)
        out[model] = {
            "type": type_by_model[model],
            "extra_fields": extras,
            "n_cases_observed": case_counts[model],
        }
    return out


def main() -> None:
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)

    cases: dict[str, dict] = {}
    skipped: list[str] = []

    for module in IN_SCOPE_SOLVER_MODULES:
        module_dir = TUTORIALS_ROOT / module
        if not module_dir.is_dir():
            print(f"WARN: {module_dir} does not exist, skipping")
            continue

        for case_dir in sorted(module_dir.iterdir()):
            if not case_dir.is_dir():
                continue
            files = read_case_files(case_dir)
            if not files:
                skipped.append(str(case_dir.relative_to(TUTORIALS_ROOT)))
                continue
            meta = case_metadata(case_dir, files)
            key = meta["case_path"]
            cases[key] = {"metadata": meta, "files": files}

    print(f"Extracted {len(cases)} cases ({len(skipped)} skipped)")

    # Write outputs
    (OUTPUT_ROOT / "reference_cases.json").write_text(
        json.dumps(cases, indent=2, sort_keys=True) + "\n"
    )

    solvers = build_solver_required_files(cases)
    (OUTPUT_ROOT / "openfoam_solvers.json").write_text(
        json.dumps(solvers, indent=2, sort_keys=True) + "\n"
    )

    turb = build_turbulence_models(cases)
    (OUTPUT_ROOT / "turbulence_models.json").write_text(
        json.dumps(turb, indent=2, sort_keys=True) + "\n"
    )

    # Summary
    print(f"\nWrote 3 files to {OUTPUT_ROOT}/")
    print(f"  openfoam_solvers.json   — {len(solvers)} solvers")
    print(f"  turbulence_models.json  — {len(turb)} turbulence models")
    print(f"  reference_cases.json    — {len(cases)} cases")
    print(f"\nTag distribution:")
    tag_counts: dict[str, int] = {}
    for entry in cases.values():
        for tag in entry["metadata"]["tags"]:
            tag_counts[tag] = tag_counts.get(tag, 0) + 1
    for tag, count in sorted(tag_counts.items(), key=lambda x: -x[1]):
        print(f"  {tag:20s} {count}")


if __name__ == "__main__":
    main()
