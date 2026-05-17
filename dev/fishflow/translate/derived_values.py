"""Compute derived case values deterministically from user_parameters.

These values have canonical formulas and were previously computed by the
Translator LLM. Translator hallucinations on these values (e.g., the
2026-05-05 inlet-velocity bug where Sonnet computed the right answer then
invented a "however" pivot to use a wrong number) caused wrong-physics
runs. Moving the arithmetic to Python eliminates the entire class of bug
structurally.

The LLM's role becomes "use these exact values in the appropriate places
in the file dicts." A post-LLM deterministic check (`value_check.py`)
verifies the LLM did so.

Formulas (all from the geometry_metadata.json's `derived_quantities`
section + standard k-omega initialization conventions):

    inlet_velocity_x  =  Q / (chamber_width × water_depth)
    body_force_x      =  9.81 × sin(arctan(slope_pct / 100))
    k_initial         =  1.5 × (V × I)²        where I = 5% (turbulence intensity)
    omega_initial     =  sqrt(k) / (Cμ^0.25 × L_t)   where Cμ = 0.09, L_t = slot_width

Conventions baked in here:
- Turbulence intensity I = 5% (typical for moderate-Re jet inlets per Pope §11)
- Mixing length L_t = first slot's measured width (canonical for vertical-slot
  fishways; subtask 47 sources this from geometric_descriptors.json instead of
  user_parameters.slot_width_m)
- Cμ = 0.09 (kOmegaSST default)

These conventions can be overridden per-scenario if a user_parameters
field explicitly sets them (e.g., user_parameters.turbulence_intensity =
0.10). Defaults are applied when absent.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


# Standard turbulence-modeling conventions
_DEFAULT_TURBULENCE_INTENSITY = 0.05   # 5% — moderate-Re jet inlet (Pope §11)
_C_MU = 0.09                            # kOmegaSST coefficient
_GRAVITY_M_S2 = 9.81


@dataclass(frozen=True)
class DerivedValues:
    """All values the Translator should use verbatim, without re-deriving."""
    inlet_velocity_x_mps: float
    cross_section_m2: float            # for context / audit traceability
    reynolds_number: float              # for context / scheme-choice informing
    k_initial_m2_s2: float
    omega_initial_per_s: float
    body_force_x_mps2: float
    # The conventions used so the LLM (and audit trail) know what was assumed
    turbulence_intensity_used: float
    mixing_length_m_used: float
    nu_kinematic_m2_s: float

    def to_prompt_dict(self) -> dict:
        """Format for injection into the LLM prompt as a clear, single-source-of-truth block."""
        return {
            "inlet_velocity_x_mps": round(self.inlet_velocity_x_mps, 6),
            "cross_section_m2": round(self.cross_section_m2, 6),
            "reynolds_number": round(self.reynolds_number, 1),
            "k_initial_m2_s2": _format_scientific(self.k_initial_m2_s2),
            "omega_initial_per_s": round(self.omega_initial_per_s, 6),
            "body_force_x_mps2": round(self.body_force_x_mps2, 6),
            "_conventions_used": {
                "turbulence_intensity": self.turbulence_intensity_used,
                "mixing_length_m": self.mixing_length_m_used,
                "nu_kinematic_m2_s": self.nu_kinematic_m2_s,
            },
        }


def _format_scientific(x: float) -> float:
    """Round to 6 significant digits and return a float — keeps tiny values like 3.75e-6 readable."""
    if x == 0.0:
        return 0.0
    digits = 6 - 1 - int(math.floor(math.log10(abs(x))))
    return round(x, max(digits, 0))


def compute_derived_values(
    user_parameters: dict,
    geometric_descriptors: dict,
    nu_kinematic_m2_s: float = 1.14e-06,    # water at 15°C; from physical_properties
) -> DerivedValues:
    """Compute every derived case value deterministically from operational
    parameters + STL-measured geometric descriptors.

    Subtask 47 (2026-05-15) split inputs into two buckets:

    - ``user_parameters`` (operational): ``water_depth_m``, ``discharge_cms``,
      ``slope_pct``, ``biological_pool_count``. Optional:
      ``turbulence_intensity`` (default 0.05), ``mixing_length_m`` (default:
      first slot width from ``geometric_descriptors``).
    - ``geometric_descriptors`` (STL-measured): ``slots`` list,
      ``chamber_length_m``, ``chamber_width_m``. Schema produced by
      :func:`byom.slot_detection.detect_slots`.

    Raises:
        :class:`ValueError` if input.json carries any retired pre-47
        geometric field (``slot_width_m`` / ``pool_length_m`` /
        ``pool_width_m`` / ``pool_count``).
        :class:`KeyError` if any required operational key is missing.
        :class:`ValueError` if ``biological_pool_count`` is not a positive
        integer.
        :class:`ValueError` if ``geometric_descriptors.slots`` is empty and
        no explicit ``mixing_length_m`` override is provided (mixing length
        would be undefined).
    """
    from fishflow.translate.user_parameters_schema import (
        validate_user_parameters,
    )
    validate_user_parameters(user_parameters)

    required = ("water_depth_m", "discharge_cms", "slope_pct",
                # Subtask 27 (Z1): expected pool count drives the verdict's
                # detected-vs-expected pocket comparison in Z2. Renamed to
                # biological_pool_count in subtask 47 to make explicit
                # this is biological, not geometric.
                "biological_pool_count")
    missing = [k for k in required if k not in user_parameters]
    if missing:
        raise KeyError(
            f"compute_derived_values: user_parameters missing required keys: {missing}"
        )

    pool_count_raw = user_parameters["biological_pool_count"]
    try:
        pool_count = int(pool_count_raw)
    except (TypeError, ValueError) as e:
        raise ValueError(
            f"compute_derived_values: biological_pool_count must be an integer "
            f"(got {pool_count_raw!r})"
        ) from e
    if pool_count < 1:
        raise ValueError(
            f"compute_derived_values: biological_pool_count must be >= 1 "
            f"(got {pool_count})"
        )

    pool_length = float(geometric_descriptors["chamber_length_m"])
    pool_width = float(geometric_descriptors["chamber_width_m"])
    slots = geometric_descriptors.get("slots") or []
    # Default mixing length: first slot's width. The first slot is typically
    # the outlet-adjacent throat (jet enters here), which sets the
    # turbulence injection scale at the inlet. Multi-pool ladders all have
    # similar slot widths by design; first-vs-mean is a wash in practice.
    if slots:
        default_mixing_length = float(slots[0]["width_m"])
    else:
        default_mixing_length = None

    water_depth = float(user_parameters["water_depth_m"])
    discharge = float(user_parameters["discharge_cms"])
    slope_pct = float(user_parameters["slope_pct"])

    # Inlet velocity from the canonical 2D-channel formula
    cross_section = pool_width * water_depth
    if cross_section <= 0:
        raise ValueError(
            f"compute_derived_values: cross_section = pool_width × water_depth = "
            f"{pool_width} × {water_depth} = {cross_section}, must be > 0"
        )
    inlet_v = discharge / cross_section

    # Reynolds number (pool-scale; informs scheme choice)
    re = inlet_v * pool_length / nu_kinematic_m2_s

    # Turbulence-model initialization (kOmegaSST conventions)
    intensity = float(user_parameters.get("turbulence_intensity", _DEFAULT_TURBULENCE_INTENSITY))
    override_mixing = user_parameters.get("mixing_length_m")
    if override_mixing is not None:
        mixing_length = float(override_mixing)
    elif default_mixing_length is not None:
        mixing_length = default_mixing_length
    else:
        raise ValueError(
            "compute_derived_values: geometric_descriptors reports no slots "
            "AND no explicit user_parameters.mixing_length_m override was "
            "supplied. Cannot derive kOmegaSST mixing length. Either fix "
            "the STL so slot detection succeeds, or set mixing_length_m "
            "explicitly in user_parameters (e.g., 0.30 m for a vertical-slot "
            "ladder of typical size)."
        )
    k_initial = 1.5 * (inlet_v * intensity) ** 2
    if k_initial <= 0:
        omega_initial = 0.0
    else:
        omega_initial = math.sqrt(k_initial) / ((_C_MU ** 0.25) * mixing_length)

    # Slope body force (per-unit-mass)
    slope_angle_rad = math.atan(slope_pct / 100.0)
    body_force_x = _GRAVITY_M_S2 * math.sin(slope_angle_rad)

    return DerivedValues(
        inlet_velocity_x_mps=inlet_v,
        cross_section_m2=cross_section,
        reynolds_number=re,
        k_initial_m2_s2=k_initial,
        omega_initial_per_s=omega_initial,
        body_force_x_mps2=body_force_x,
        turbulence_intensity_used=intensity,
        mixing_length_m_used=mixing_length,
        nu_kinematic_m2_s=nu_kinematic_m2_s,
    )
