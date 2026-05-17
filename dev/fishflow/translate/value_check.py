"""value_check.py — Verify the Translator's output uses the canonical derived values.

After the Translator (LLM) emits case files, this module parses them and
confirms the inlet velocity / k / omega / body force values match what
`derived_values.compute_derived_values()` returns deterministically. Any
mismatch fails the pipeline loudly with a clear error message naming
which file, which field, what was expected, and what was found.

Same operating discipline as `mesh_param_check.py` and `restamp_patch.py`:
deterministic, fails-loud, env-var override (`FISHFLOW_ALLOW_VALUE_DRIFT=1`)
for explicit non-canonical experiments.

Why this exists:
  The Translator (Sonnet) was caught computing `inlet_velocity = 0.1 m/s`
  correctly, then inventing a "however" pivot to use 0.0333 m/s instead,
  with a fabricated "to avoid over-relaxation" justification. Multiple
  paid runs landed wrong-physics verdicts because nothing checked the
  output against the formula. This module is the deterministic backstop
  for that class of bug.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from fishflow.translate.derived_values import DerivedValues


class DerivedValueMismatchError(RuntimeError):
    """Raised when the Translator's output disagrees with the canonical derived values."""


@dataclass(frozen=True)
class ValueCheckReport:
    """One line per checked value — what we expected, what we found, whether it matched."""
    field: str            # e.g. "0/U inlet x-component"
    expected: float
    actual: float | None  # None if the value couldn't be parsed from the file
    rel_diff_pct: float | None
    ok: bool


def _strip_comments(text: str) -> str:
    text = re.sub(r"//[^\n]*", "", text)
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return text


def _within_tolerance(expected: float, actual: float, tolerance_pct: float) -> bool:
    """Relative-difference check, with a tiny absolute floor to handle near-zero expected values."""
    if expected == 0:
        return abs(actual) < 1e-9
    return abs(actual - expected) / abs(expected) * 100.0 <= tolerance_pct


def _rel_diff_pct(expected: float, actual: float) -> float:
    if expected == 0:
        return float("inf") if actual != 0 else 0.0
    return abs(actual - expected) / abs(expected) * 100.0


def _parse_inlet_x_velocity(u_path: Path) -> float | None:
    """Parse the x-component of the inlet's `value uniform (X Y Z);` from 0/U."""
    text = _strip_comments(u_path.read_text(encoding="utf-8"))
    # Find the `inlet { ... }` block, then the `value uniform (X Y Z);` inside
    m = re.search(r"\binlet\s*\{(.*?)\}", text, flags=re.S)
    if not m:
        return None
    block = m.group(1)
    v = re.search(
        r"value\s+uniform\s+\(\s*([-\d.eE+]+)\s+[-\d.eE+]+\s+[-\d.eE+]+\s*\)",
        block,
    )
    if not v:
        return None
    return float(v.group(1))


def _parse_internal_field_uniform(field_path: Path) -> float | None:
    """Parse `internalField uniform <X>;` (scalar) — used for k, omega init."""
    text = _strip_comments(field_path.read_text(encoding="utf-8"))
    m = re.search(r"internalField\s+uniform\s+([-\d.eE+]+)\s*;", text)
    if not m:
        return None
    return float(m.group(1))


def _parse_slope_body_force_x(fvmodels_path: Path) -> float | None:
    """Parse the x-component of the explicit body force in slopeBodyForce."""
    text = _strip_comments(fvmodels_path.read_text(encoding="utf-8"))
    # Look for `explicit table ((<t> (<x> <y> <z>)));` inside slopeBodyForce.
    m = re.search(
        r"slopeBodyForce.*?explicit\s+table\s*\(\s*\(\s*[-\d.eE+]+\s*\(\s*([-\d.eE+]+)\s+[-\d.eE+]+\s+[-\d.eE+]+\s*\)\s*\)\s*\)",
        text,
        flags=re.S,
    )
    if not m:
        return None
    return float(m.group(1))


def check_translator_output(
    case_dir: Path,
    expected: DerivedValues,
    tolerance_pct: float = 5.0,
) -> list[ValueCheckReport]:
    """Verify the Translator's case files use the canonical derived values.

    Returns a list of per-value reports (always emitted for the audit trail).
    Raises DerivedValueMismatchError if ANY value is out of tolerance.

    Override (use sparingly): set FISHFLOW_ALLOW_VALUE_DRIFT=1 in the env.
    """
    case_dir = Path(case_dir)
    reports: list[ValueCheckReport] = []

    # 1. inlet velocity in 0/U
    u_path = case_dir / "0" / "U"
    if u_path.is_file():
        actual = _parse_inlet_x_velocity(u_path)
        ok = actual is not None and _within_tolerance(
            expected.inlet_velocity_x_mps, actual, tolerance_pct
        )
        reports.append(ValueCheckReport(
            field="0/U inlet velocity x-component",
            expected=expected.inlet_velocity_x_mps,
            actual=actual,
            rel_diff_pct=_rel_diff_pct(expected.inlet_velocity_x_mps, actual)
                if actual is not None else None,
            ok=ok,
        ))

    # 2. k internalField (initial uniform value)
    k_path = case_dir / "0" / "k"
    if k_path.is_file():
        actual_k = _parse_internal_field_uniform(k_path)
        ok = actual_k is not None and _within_tolerance(
            expected.k_initial_m2_s2, actual_k, tolerance_pct
        )
        reports.append(ValueCheckReport(
            field="0/k internalField initial",
            expected=expected.k_initial_m2_s2,
            actual=actual_k,
            rel_diff_pct=_rel_diff_pct(expected.k_initial_m2_s2, actual_k)
                if actual_k is not None else None,
            ok=ok,
        ))

    # 3. omega internalField (initial uniform value)
    omega_path = case_dir / "0" / "omega"
    if omega_path.is_file():
        actual_om = _parse_internal_field_uniform(omega_path)
        ok = actual_om is not None and _within_tolerance(
            expected.omega_initial_per_s, actual_om, tolerance_pct
        )
        reports.append(ValueCheckReport(
            field="0/omega internalField initial",
            expected=expected.omega_initial_per_s,
            actual=actual_om,
            rel_diff_pct=_rel_diff_pct(expected.omega_initial_per_s, actual_om)
                if actual_om is not None else None,
            ok=ok,
        ))

    # 4. slope body force in constant/fvModels
    fvm_path = case_dir / "constant" / "fvModels"
    if fvm_path.is_file():
        actual_bf = _parse_slope_body_force_x(fvm_path)
        ok = actual_bf is not None and _within_tolerance(
            expected.body_force_x_mps2, actual_bf, tolerance_pct
        )
        reports.append(ValueCheckReport(
            field="constant/fvModels slopeBodyForce x-component",
            expected=expected.body_force_x_mps2,
            actual=actual_bf,
            rel_diff_pct=_rel_diff_pct(expected.body_force_x_mps2, actual_bf)
                if actual_bf is not None else None,
            ok=ok,
        ))

    # If override is set, never raise — but still return the reports so the
    # mismatch is at least visible in the log.
    if os.environ.get("FISHFLOW_ALLOW_VALUE_DRIFT") == "1":
        return reports

    failures = [r for r in reports if not r.ok]
    if failures:
        lines = [
            "Translator output disagrees with canonical derived values.",
            "",
            "Expected values come from fishflow.translate.derived_values.compute_derived_values()",
            "computed from user_parameters via published formulas. The LLM was instructed to use",
            "these exact values but produced different ones — this is the same hallucination class",
            "as the 2026-05-05 inlet-velocity bug.",
            "",
            "Mismatches:",
        ]
        for r in failures:
            actual_str = f"{r.actual}" if r.actual is not None else "<could not parse>"
            diff_str = f"{r.rel_diff_pct:.2f}%" if r.rel_diff_pct is not None else "?"
            lines.append(f"  - {r.field}:")
            lines.append(f"      expected: {r.expected}")
            lines.append(f"      actual:   {actual_str}")
            lines.append(f"      rel diff: {diff_str}  (tolerance {tolerance_pct}%)")
        lines.append("")
        lines.append("Recovery options:")
        lines.append("  (a) Re-run the Translator (LLM call is non-deterministic; may produce")
        lines.append("      the canonical values on retry)")
        lines.append("  (b) Manually edit the case files to use the expected values")
        lines.append("  (c) Override (ONLY if you understand the implications):")
        lines.append("      FISHFLOW_ALLOW_VALUE_DRIFT=1 bash scripts/smoke_test.sh ...")
        raise DerivedValueMismatchError("\n".join(lines))

    return reports


def main() -> int:
    """CLI: check a case dir against derived values computed from an input JSON."""
    import argparse
    import json
    from fishflow.translate.derived_values import compute_derived_values

    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--case", type=Path, required=True,
                   help="OpenFOAM case directory (must contain 0/U, 0/k, etc.)")
    p.add_argument("--input", type=Path, required=True,
                   help="Input JSON with user_parameters")
    p.add_argument("--mesh", type=Path, default=None,
                   help="Optional mesh directory holding geometric_descriptors.json "
                        "(BYOM-generated case dir). When set, descriptors are loaded "
                        "from here. Otherwise loaded from --case, which step_mesh "
                        "populates by copying from the mesh dir — required when "
                        "value_check runs before step_mesh (e.g., inside step_translate).")
    p.add_argument("--tolerance-pct", type=float, default=5.0,
                   help="Allowed relative disagreement per value (default 5%%)")
    args = p.parse_args()

    with args.input.open() as f:
        input_data = json.load(f)
    user_parameters = input_data.get("user_parameters", {})
    # Subtask 47: descriptors travel with the case dir, but inside step_translate
    # they aren't copied there yet — prefer the mesh dir when the caller passes it.
    from fishflow.geometry.slot_detection import (
        load_geometric_descriptors,
        to_json_dict,
    )
    descriptors_dir = args.mesh if args.mesh is not None else args.case
    descriptors = to_json_dict(load_geometric_descriptors(descriptors_dir))
    expected = compute_derived_values(user_parameters, descriptors)

    try:
        reports = check_translator_output(args.case, expected, args.tolerance_pct)
    except DerivedValueMismatchError as e:
        print(f"    value_check: FAILED\n{e}")
        return 1

    print(f"    value_check: OK — Translator output matches canonical derived values "
          f"(tolerance {args.tolerance_pct}%)")
    for r in reports:
        diff_str = f"{r.rel_diff_pct:.3f}%" if r.rel_diff_pct is not None else "?"
        print(f"      {r.field}: expected={r.expected}, actual={r.actual}, Δ={diff_str}")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
