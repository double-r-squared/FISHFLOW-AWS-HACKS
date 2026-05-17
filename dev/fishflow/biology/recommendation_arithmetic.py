"""Deterministic recommendation arithmetic — Python owns the math, LLM owns the intent.

Closes the failure mode documented in `reports/sad-1778028054-report/_audit_note.md`:
the chamfered 2-pool adult sad-path run shipped a recommendation to "increase
discharge from 0.5 to 2.31 m³/s, operationally feasible" — internally
correct as `Q = V × A`, but exceeded the geometry envelope (`discharge_max =
1.5 m³/s`) by 54 %. The LLM has no view of the envelope; "operationally
feasible" was a hallucination.

Subtask 14 — shadow verdict on projected metrics: each `parameter_change`
recommendation also runs the existing `verdict_engine.compute_verdict()` on a
linear-scaled copy of the actual metrics (whole-domain + per-zone
`velocity_magnitude.*` fields scaled by the recommendation's velocity scale
factor; turbulence/spatial-percentile fields explicitly NOT scaled and marked
`scaling_unreliable`). The diff (`flipped_to_fail` / `flipped_to_pass` /
`unchanged`) is appended to the recommendation text so the engineer sees
whether the proposed change resolves the primary failure AND whether it
creates new ones. Honest about its scope: skips rules whose metric depends on
non-linearly-scaled fields rather than asserting them.

Parallel to `fishflow.translate.derived_values` (which owns canonical
translator BC arithmetic), this module owns canonical recommendation
arithmetic. The LLM emits **structured intents** (`{kind, parameter,
direction, target_metric_path, target_metric_value, ...}`) — the rationale
is metric-space ("bring entrance V to 1.2 m/s"), not parameter-space ("set Q
to 2.31 m³/s"). Python:

  1. Looks up the *current* metric value at `target_metric_path` from the
     extracted CaseMetrics.
  2. Applies the canonical formula for that parameter (linear scaling for
     fixed cross-section, MVP).
  3. Validates the result against the geometry envelope declared in
     `geometry_metadata.json`'s `parameters.<param>.{min, max}`.
  4. Composes a final recommendation paragraph that includes the math, the
     envelope status, and linear-scaling side effects on other velocity
     metrics.

Out of scope (MVP):
  - Slope changes — non-linear (body-force balance), advisory-only path.
  - Multi-parameter joint optimization — coupled constraints; subtask 14.
  - Re-validating proposed parameters against ALL biological thresholds —
    that needs a "shadow verdict" call against projected metrics; later.
  - Geometry-shape changes (chamfer angle, baffle offsets, bathymetry).
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Literal


# ── Public dataclass ──────────────────────────────────────────────────────────

EnvelopeStatus = Literal["within", "exceeds_max", "exceeds_min", "envelope_unknown"]


@dataclass(frozen=True)
class ShadowDriverFlip:
    """One row of a shadow-verdict diff between actual and projected metrics."""
    driver_name: str           # e.g., "design_max_in_pool"
    metric_path: str           # e.g., "zones.pool_body.velocity_magnitude.mean"
    actual_value: float
    projected_value: float
    threshold: float
    direction: str             # "fail_to_fail" | "fail_to_pass" | "pass_to_fail" | "pass_to_pass"


@dataclass(frozen=True)
class ShadowVerdictResult:
    """What a parameter change would do, evaluated through the verdict engine.

    The shadow is partial by design — only velocity-driven rules are linearly
    scaled. Rules whose metric is `turbulent_kinetic_energy.*`, `omega.*`,
    `nut.*`, `pressure.*`, or any `vfat:*` are punted to `scaling_unreliable`
    rather than evaluated against unscaled values that would be misleading.
    """
    flipped_to_fail: list[ShadowDriverFlip] = field(default_factory=list)
    flipped_to_pass: list[ShadowDriverFlip] = field(default_factory=list)
    unchanged: list[ShadowDriverFlip] = field(default_factory=list)
    scaling_unreliable: list[str] = field(default_factory=list)
    projection_value: float | None = None
    projection_label: str = ""    # e.g., "envelope max" / "proposed value"


@dataclass(frozen=True)
class ParameterChangeResult:
    """Outcome of computing a single `parameter_change` intent.

    `text` is the final user-facing recommendation paragraph (drop into
    `BiologyVerdict.recommendations`). `feasible` is a convenience boolean for
    callers that want a one-line "is this safe to ship?" check. `shadow_verdict`
    is the diff against `compute_verdict` on the projected (linear-scaled)
    metrics; None when the projection couldn't run (envelope_unknown without a
    fallback) or thresholds weren't supplied.
    """
    parameter: str
    current_value: float
    proposed_value: float
    target_metric_path: str
    target_metric_value: float
    target_metric_current: float
    scale_factor: float
    envelope_status: EnvelopeStatus
    envelope_min: float | None
    envelope_max: float | None
    side_effects: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    text: str = ""
    shadow_verdict: ShadowVerdictResult | None = None

    @property
    def feasible(self) -> bool:
        return self.envelope_status == "within"


# ── Linear-scaling formulas ──────────────────────────────────────────────────

# Each formula maps (current_param_value, V_current_at_target_metric, V_target)
# → proposed_param_value. The MVP relies on the assumption that velocity
# magnitude scales linearly with `Q` (fixed cross-section) and as `1/A` for
# cross-section-dependent parameters with `Q` held fixed. Slope is non-linear
# and routes to an advisory.

def _formula_discharge(current_q: float, v_current: float, v_target: float) -> float:
    # Fixed cross-section: V ∝ Q. Q_new = Q × V_target / V_current.
    return current_q * (v_target / v_current)


def _formula_inverse_dimension(current_dim: float, v_current: float, v_target: float) -> float:
    # Fixed Q: V ∝ 1/A. For a single linear dimension scaling the cross-section
    # (slot_width, pool_width, water_depth), dim_new = dim × V_current / V_target.
    return current_dim * (v_current / v_target)


_PARAMETER_FORMULAS: dict[str, callable] = {
    "discharge_cms": _formula_discharge,
    "slot_width_m": _formula_inverse_dimension,
    "pool_width_m": _formula_inverse_dimension,
    "water_depth_m": _formula_inverse_dimension,
}


# ── Helpers ───────────────────────────────────────────────────────────────────

def _get_envelope(
    geometry_metadata: dict, parameter_name: str
) -> tuple[float | None, float | None]:
    """Return (min, max) envelope for a parameter, or (None, None) if absent.

    Reads from `geometry_metadata["parameters"][<param>].{min, max}` — the
    template-level shape used today. (The original subtask wording referenced
    per-mesh `meshes/<name>/geometry_metadata.json`; that file doesn't exist
    in the repo. The template-level metadata at
    `knowledge/templates/<template>/geometry_metadata.json` is the actual
    source of truth and carries the same `parameters.<name>.{min, max}` keys.)
    """
    params = geometry_metadata.get("parameters", {})
    p = params.get(parameter_name)
    if not isinstance(p, dict):
        return None, None
    pmin = p.get("min")
    pmax = p.get("max")
    return (
        float(pmin) if pmin is not None else None,
        float(pmax) if pmax is not None else None,
    )


_FEATURE_TYPE_NAMES = ("high_velocity_jet", "low_velocity_pocket", "problematic_eddy")


def _resolve_metric_path(metrics: dict, path: str) -> float | None:
    """Walk `metrics` by dotted path, e.g. `zones.entrance.velocity_magnitude.mean`.

    Both 'velocity_magnitude.p95' (whole-domain) and
    'zones.entrance.velocity_magnitude.mean' work. Returns None if any segment
    is missing or the leaf isn't numeric.

    Subtask 19b/27 — feature-aware fallback: paths shaped like
    ``zones.<zone>.<feature_type>.<stat>`` (e.g.
    ``zones.entrance.high_velocity_jet.p95``) re-derive from
    ``metrics.features`` because feature stats aren't stored under the
    nested zone dict — they live in the per-feature records. The fallback
    aggregates valid features matching the zone+feature_type pair using
    max-of-stat (matches the verdict engine's default for
    ``attraction_flow_min``).

    Subtask 28 (Z2) — index-style DSL for `metrics.pockets`:

      * ``metrics.pockets|count`` → the number of detected resting pockets
        (the canonical path for the ``pocket_count_minimum`` rule).
      * ``metrics.pockets[*].<stat>`` → mean of ``<stat>`` across pockets,
        e.g. ``metrics.pockets[*].mean_velocity_mps``. The aggregator is
        mean-of-stat (matches the engine's pocket aggregation flavor); for
        single-pocket configurations this collapses to the per-pocket
        value.
    """
    if path == "metrics.pockets|count":
        pockets = metrics.get("pockets")
        if pockets is None:
            return None
        return float(len(pockets))
    if path.startswith("metrics.pockets[*]."):
        stat = path[len("metrics.pockets[*]."):]
        pockets = metrics.get("pockets")
        if not isinstance(pockets, (list, tuple)) or not pockets:
            return None
        values: list[float] = []
        for p in pockets:
            v: Any
            if isinstance(p, dict):
                v = p.get(stat)
            else:
                v = getattr(p, stat, None)
            if isinstance(v, (int, float)):
                values.append(float(v))
        if not values:
            return None
        return float(sum(values) / len(values))

    # Subtask 29 (Z3): patch-native paths. Subtask 41 (2026-05-13) added
    # ``attraction_velocity_mps`` as the canonical attraction velocity
    # path. Three documented shapes today:
    #   ``metrics.patches.<patch>.attraction_velocity_mps``  (jet p95, subtask 41)
    #   ``metrics.patches.<patch>.attraction_width_m``       (Z3)
    #   ``metrics.patches.<patch>.velocity_magnitude.<stat>`` (legacy fields-nested)
    # The persisted ``CaseMetrics.patches`` dict nests per-field stats
    # under a ``fields`` sub-dict (so the dataclass can carry multiple
    # fields per patch). The 3-segment shape resolves the direct patch
    # attribute; the 4-segment shape routes through the nested ``fields``
    # dict. The leading ``metrics.`` prefix is optional.
    _stripped = path
    if _stripped.startswith("metrics."):
        _stripped = _stripped[len("metrics."):]
    if _stripped.startswith("patches."):
        seg = _stripped.split(".")
        # Two shapes:
        #   patches.<patch>.<patch_attribute>           (e.g. attraction_width_m)
        #   patches.<patch>.<field>.<stat>              (velocity_magnitude.mean)
        if len(seg) >= 3:
            patches = metrics.get("patches")
            if not isinstance(patches, dict):
                return None
            patch = patches.get(seg[1])
            if not isinstance(patch, dict):
                return None
            if len(seg) == 3:
                # Direct patch attribute (attraction_width_m, n_attraction_bands)
                v = patch.get(seg[2])
                if isinstance(v, (int, float)):
                    return float(v)
                return None
            # Nested field stat — walk through `fields` first
            fields_obj = patch.get("fields")
            if isinstance(fields_obj, dict):
                cur = fields_obj
                for part in seg[2:]:
                    if not isinstance(cur, dict) or part not in cur:
                        cur = None
                        break
                    cur = cur[part]
                if isinstance(cur, (int, float)):
                    return float(cur)
            return None
    parts = path.split(".")
    # Feature-aware fallback first — only fires when the path matches the
    # expected ``zones.<zone>.<feature_type>.<stat>`` shape.
    if (
        len(parts) == 4
        and parts[0] == "zones"
        and parts[2] in _FEATURE_TYPE_NAMES
    ):
        v = _resolve_feature_metric(metrics, parts[1], parts[2], parts[3])
        if v is not None:
            return v
        # No valid features matched — most commonly the failure mode the
        # recommendation is trying to fix (e.g. attraction_flow_min fails
        # because there's no coherent jet at the entrance). Fall back to
        # the raw zone-aggregate velocity stat so the recommender has a
        # non-zero baseline to scale from.
        zone_obj = metrics.get("zones", {}).get(parts[1])
        if isinstance(zone_obj, dict):
            zone_v = (
                zone_obj.get("velocity_magnitude", {}).get(parts[3])
                if isinstance(zone_obj.get("velocity_magnitude"), dict)
                else None
            )
            if isinstance(zone_v, (int, float)) and zone_v != 0:
                return float(zone_v)
    cur: Any = metrics
    for part in parts:
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    if isinstance(cur, (int, float)):
        return float(cur)
    return None


def _resolve_feature_metric(
    metrics: dict, zone_name: str, feature_type: str, stat: str
) -> float | None:
    """Aggregate `stat` over valid features of `feature_type` overlapping `zone_name`.

    Returns the max of the requested stat across valid features (matches the
    verdict engine's `max` aggregation for jet rules). For pocket rules the
    engine uses `union_mean`; this resolver falls back to mean-of-stat over
    valid features which is a reasonable downstream-side projection target
    for `parameter_change` recommendations. Returns None when no valid
    features match — caller treats that as "metric not present".
    """
    features = metrics.get("features")
    if not isinstance(features, list) or not features:
        return None
    candidates: list[float] = []
    for f in features:
        if not isinstance(f, dict):
            continue
        if f.get("feature_type") != feature_type:
            continue
        if f.get("validity") != "valid":
            continue
        zones = f.get("overlapping_zones") or ()
        if zone_name not in zones:
            continue
        v = f.get(stat)
        if isinstance(v, (int, float)):
            candidates.append(float(v))
    if not candidates:
        return None
    if feature_type == "low_velocity_pocket":
        return float(sum(candidates) / len(candidates))
    return float(max(candidates))


_NUMERIC_UNIT_RE = re.compile(
    r"\d+(?:\.\d+)?\s*(?:m³/s|m\^3/s|m3/s|m/s|m\^2/s\^2|m|s)\b",
    re.IGNORECASE,
)


def _scan_forbidden_units(text: str) -> list[str]:
    """Return any number-followed-by-unit substrings (the schema bans these in
    `parameter_change` rationales — math comes from Python, not the LLM).
    """
    return _NUMERIC_UNIT_RE.findall(text or "")


# ── Side-effect projection ────────────────────────────────────────────────────

_KNOWN_VELOCITY_STATS = ("mean", "p50", "p90", "p95", "p99", "max")


def _stat_from_target_path(target_path: str) -> str:
    """Pick the trailing stat suffix from a `target_metric_path`. Defaults to "mean".

    A path of `zones.entrance.velocity_magnitude.p95` → `"p95"`;
    `velocity_magnitude.mean` → `"mean"`; anything that doesn't end in a known
    stat falls through as `"mean"` so legacy callers and unrecognized fields
    keep narrating the mean.
    """
    if not target_path:
        return "mean"
    tail = target_path.rsplit(".", 1)[-1]
    return tail if tail in _KNOWN_VELOCITY_STATS else "mean"


def _project_velocity_side_effects(
    intent: dict, scale_factor: float, metrics: dict, max_effects: int = 4,
) -> list[str]:
    """Linear-scale velocity stats and report each as a side-effect bullet.

    For Q-scaling, velocity is linear in Q. For dimension-scaling, the same
    factor (1/scale_factor on the dimension == scale_factor on the velocity)
    falls out. The side-effects list is purely informative; it does NOT call
    the verdict engine on projected metrics (the shadow verdict is subtask
    14's job).

    Subtask 17: narration is metric-path-aware. The stat used for every
    bullet matches the trailing stat suffix of the recommendation's
    `target_metric_path` (e.g. `.p95` → "<zone> p95 V scales …"). This
    keeps the side-effects in the same statistic the rule actually consumes
    after subtask 16 — `attraction_flow_min` reads zones.entrance.p95, so a
    parameter_change recommendation targeting that path gets per-zone p95
    narration instead of mean. Non-targeted zones use the same stat for
    consistency. The controlled metric (target zone × stat) is skipped from
    the side-effects list — it's the primary effect, not a side effect.
    """
    out: list[str] = []
    target_path = intent.get("target_metric_path", "")
    stat = _stat_from_target_path(target_path)
    stat_label = stat.upper() if stat in {"p50", "p90", "p95", "p99"} else stat

    # Whole-domain stat
    whole_path = f"velocity_magnitude.{stat}"
    whole = _resolve_metric_path(metrics, whole_path)
    if whole is not None and target_path != whole_path:
        out.append(
            f"whole-domain {stat_label} V scales {whole:.3f} → "
            f"{whole * scale_factor:.3f} m/s ({scale_factor:.2f}×)"
        )

    # Each declared zone's stat
    zones = metrics.get("zones") or {}
    for zone_name, zone_obj in zones.items():
        if not isinstance(zone_obj, dict):
            continue
        v = _resolve_metric_path(zone_obj, f"velocity_magnitude.{stat}")
        if v is None:
            continue
        zone_path = f"zones.{zone_name}.velocity_magnitude.{stat}"
        if zone_path == target_path:
            continue   # this is the controlled metric, not a side effect
        out.append(
            f"{zone_name} {stat_label} V scales {v:.3f} → "
            f"{v * scale_factor:.3f} m/s ({scale_factor:.2f}×)"
        )
        if len(out) >= max_effects:
            break

    if not out:
        return out
    out.append(
        "TKE / ω scale roughly with V² (turbulence energy balance) — not "
        "reported numerically here; verify with a follow-up simulation."
    )
    return out


# ── Subtask 14: shadow verdict via linear-scaled metrics ─────────────────────

# Stat suffixes in driver.metric strings (e.g. "velocity_magnitude_p95") that
# we believe scale linearly with the velocity scale factor. Anything else
# routes to `scaling_unreliable`. Centroid/cluster spatial fields aren't
# represented in driver.metric strings today, but we still skip them in the
# projection (their values stay frozen at the actual-flow positions).
_LINEAR_VELOCITY_STATS = frozenset({"max", "mean", "p50", "p90", "p95", "p99"})


def _project_metrics_linearly(
    metrics: dict, velocity_scale: float
) -> tuple[dict, list[str]]:
    """Return (projected_metrics, unreliable_field_paths).

    Only `velocity_magnitude.*` numeric stats (min/max/mean/p50/p90/p95/p99)
    are scaled, both whole-domain and inside `zones.<name>.velocity_magnitude`.
    Spatial fields (`centroid_xy_above_p95`, `largest_cluster_n_cells_above_p95`)
    and the raw `values` tuple are NOT scaled — spatial flow morphology
    doesn't reduce to a velocity scale factor. Everything else (TKE, omega,
    nut, pressure) is left untouched and surfaces in the unreliable list.
    """
    import copy as _copy

    SCALABLE_STATS = ("min", "max", "mean", "p50", "p90", "p95", "p99")
    projected = _copy.deepcopy(metrics)
    unreliable: list[str] = []

    def _scale_field(field_obj: dict) -> None:
        for stat in SCALABLE_STATS:
            v = field_obj.get(stat)
            if isinstance(v, (int, float)):
                field_obj[stat] = float(v) * velocity_scale
        # Leave centroid_xy_above_p95, largest_cluster_n_cells_above_p95,
        # values, n_cells, is_uniform, name alone.

    # Whole-domain velocity_magnitude
    if isinstance(projected.get("velocity_magnitude"), dict):
        _scale_field(projected["velocity_magnitude"])

    # Per-zone velocity_magnitude
    zones = projected.get("zones") or {}
    for zone_name, zone_obj in zones.items():
        if not isinstance(zone_obj, dict):
            continue
        zfield = zone_obj.get("velocity_magnitude")
        if isinstance(zfield, dict):
            _scale_field(zfield)

    # Anything that's NOT velocity_magnitude is unreliable. Track which paths
    # so callers can print them as caveats.
    for key, obj in projected.items():
        if key in ("velocity_magnitude", "zones", "case_dir", "time_step", "name"):
            continue
        if isinstance(obj, dict) and any(
            stat in obj for stat in SCALABLE_STATS
        ):
            unreliable.append(key)
    for zone_name, zone_obj in zones.items():
        if not isinstance(zone_obj, dict):
            continue
        for key, obj in zone_obj.items():
            if key == "velocity_magnitude":
                continue
            if isinstance(obj, dict) and any(
                stat in obj for stat in SCALABLE_STATS
            ):
                unreliable.append(f"zones.{zone_name}.{key}")

    return projected, unreliable


def _driver_is_velocity_linear(driver) -> bool:
    """True iff `driver.metric` is a velocity_magnitude stat that scales linearly.

    Subtask 19b: rule_kind=feature_predicate drivers route to
    `scaling_unreliable` even if their metric string ever happens to start
    with `velocity_magnitude_`. The feature SET (which cells qualify as a
    valid pocket / jet) doesn't scale linearly with Q — see subtask 19a Final
    report concern #3. Linear-Q scaling re-finds the same feature SET on the
    projected metrics; the verdict engine would re-compute aggregates over
    the unchanged set and produce identical "actual" and "projected" driver
    values, masking real biology behavior. Routing to scaling_unreliable is
    the honest answer; a future subtask can re-detect features on the
    projected per-cell array if that's worth the cost.
    """
    if getattr(driver, "rule_kind", None) == "feature_predicate":
        return False
    metric = getattr(driver, "metric", "") or ""
    if not metric.startswith("velocity_magnitude_"):
        return False
    suffix = metric[len("velocity_magnitude_"):]
    return suffix in _LINEAR_VELOCITY_STATS


def _resolve_metric_path_for_driver(driver) -> str:
    """Best-effort metric path string for diff display.

    Mirrors the `metric` field's stat suffix back into a dotted path the user
    can correlate with the metrics JSON. For zone-scoped drivers, prefixes
    `zones.<zone_name>.`.
    """
    metric = getattr(driver, "metric", "") or ""
    zone = getattr(driver, "zone_name", None)
    if metric.startswith("velocity_magnitude_"):
        stat = metric[len("velocity_magnitude_"):]
        path = f"velocity_magnitude.{stat}"
    else:
        # Other shapes (vfat: "<field>_vfat_above_<n>", non-velocity stats)
        path = metric
    if zone:
        path = f"zones.{zone}.{path}"
    return path


def compute_shadow_verdict(
    actual_metrics: dict,
    thresholds: dict,
    velocity_scale: float,
    actual_verdict_drivers: list | None = None,
    sim_fidelity: float = 0.7,
    projection_value: float | None = None,
    projection_label: str = "",
    user_parameters: dict | None = None,
) -> ShadowVerdictResult:
    """Project metrics linearly and diff the verdict against the actual one.

    `actual_verdict_drivers` is the list of `Driver` objects from the engine's
    actual-metrics call. If omitted, this function recomputes them from the
    actual metrics (so callers don't have to thread the actual verdict
    through). The shadow is the engine's `compute_verdict` invoked on the
    projected metrics — no engine changes.
    """
    from fishflow.biology.verdict_engine import compute_verdict

    if actual_verdict_drivers is None:
        actual = compute_verdict(
            actual_metrics, thresholds, sim_fidelity=sim_fidelity,
            user_parameters=user_parameters,
        )
        actual_drivers = list(actual.drivers)
    else:
        actual_drivers = list(actual_verdict_drivers)

    projected_metrics, _unreliable_fields = _project_metrics_linearly(
        actual_metrics, velocity_scale,
    )
    projected = compute_verdict(
        projected_metrics, thresholds, sim_fidelity=sim_fidelity,
        user_parameters=user_parameters,
    )

    actual_by_name = {d.threshold_name: d for d in actual_drivers}
    proj_by_name = {d.threshold_name: d for d in projected.drivers}

    flipped_to_fail: list[ShadowDriverFlip] = []
    flipped_to_pass: list[ShadowDriverFlip] = []
    unchanged: list[ShadowDriverFlip] = []
    unreliable: list[str] = []

    for name, p_drv in proj_by_name.items():
        a_drv = actual_by_name.get(name)
        if a_drv is None:
            continue
        if not _driver_is_velocity_linear(p_drv):
            unreliable.append(name)
            continue
        a_status = a_drv.status
        p_status = p_drv.status

        # "passed" and "marginal" both read as not-failed for the diff;
        # the user-facing question is "did this go from OK to failed, or
        # from failed to OK?". Marginal counts as not-failed here.
        a_failed = a_status == "failed"
        p_failed = p_status == "failed"
        if a_failed and p_failed:
            direction = "fail_to_fail"
        elif a_failed and not p_failed:
            direction = "fail_to_pass"
        elif not a_failed and p_failed:
            direction = "pass_to_fail"
        else:
            direction = "pass_to_pass"

        flip = ShadowDriverFlip(
            driver_name=name,
            metric_path=_resolve_metric_path_for_driver(p_drv),
            actual_value=float(a_drv.value),
            projected_value=float(p_drv.value),
            threshold=float(p_drv.threshold_value),
            direction=direction,
        )
        if direction == "pass_to_fail":
            flipped_to_fail.append(flip)
        elif direction == "fail_to_pass":
            flipped_to_pass.append(flip)
        else:
            unchanged.append(flip)

    return ShadowVerdictResult(
        flipped_to_fail=flipped_to_fail,
        flipped_to_pass=flipped_to_pass,
        unchanged=unchanged,
        scaling_unreliable=unreliable,
        projection_value=projection_value,
        projection_label=projection_label,
    )


# ── Core: per-intent computation ──────────────────────────────────────────────

def compute_parameter_change(
    intent: dict,
    current_parameters: dict,
    metrics: dict,
    geometry_metadata: dict,
    thresholds: dict,
    actual_verdict_drivers: list | None = None,
    sim_fidelity: float = 0.7,
) -> ParameterChangeResult:
    """Resolve a `parameter_change` intent into a deterministic recommendation.

    `intent` shape: see module docstring / biology_assessment.md schema.
    The math runs in this function, not in the LLM that emitted `intent`.
    """
    parameter = intent["parameter"]
    target_path = intent["target_metric_path"]
    v_target = float(intent["target_metric_value"])
    rationale = str(intent.get("rationale", ""))
    threshold_name = intent.get("target_metric_threshold_name", "")
    direction = intent.get("direction", "")

    warnings: list[str] = []

    # Forbidden-units check — log only, do not block.
    units_in_rationale = _scan_forbidden_units(rationale)
    if units_in_rationale:
        warnings.append(
            "rationale text contained numeric parameter targets "
            f"({units_in_rationale!r}); LLM is supposed to keep parameter "
            "math out of prose — review the prompt drift."
        )

    # Current parameter value
    if parameter not in current_parameters:
        warnings.append(
            f"parameter {parameter!r} not in current_parameters; "
            "cannot compute a change"
        )
        return ParameterChangeResult(
            parameter=parameter, current_value=float("nan"),
            proposed_value=float("nan"),
            target_metric_path=target_path,
            target_metric_value=v_target,
            target_metric_current=float("nan"),
            scale_factor=float("nan"),
            envelope_status="envelope_unknown",
            envelope_min=None, envelope_max=None,
            warnings=warnings,
            text=(f"Cannot compute proposed {parameter}: parameter missing "
                  "from current_parameters."),
        )
    current_value = float(current_parameters[parameter])

    # Current metric value at the target path. Subtask 42 (2026-05-13)
    # split the legacy `v_current is None or v_current == 0` branch into
    # two distinct conditions:
    #   - None: the resolver couldn't walk the path (typo, missing
    #     extractor field, malformed metrics dict) — the metric is truly
    #     absent.
    #   - 0.0: the metric resolved to exactly zero — biologically
    #     meaningful for `patches.<patch>.attraction_velocity_mps`
    #     ("no findable jet at all" after subtask 41) but the linear-
    #     scaling formula `V_new = V_curr × (Q_new/Q_curr)` divides by
    #     zero and cannot propose a finite parameter target.
    # Distinct error wording so the audit trail / report prose accurately
    # describes which condition fired.
    v_current = _resolve_metric_path(metrics, target_path)
    if v_current is None:
        warnings.append(
            f"could not resolve target_metric_path {target_path!r}"
        )
        return ParameterChangeResult(
            parameter=parameter, current_value=current_value,
            proposed_value=float("nan"),
            target_metric_path=target_path,
            target_metric_value=v_target,
            target_metric_current=float("nan"),
            scale_factor=float("nan"),
            envelope_status="envelope_unknown",
            envelope_min=None, envelope_max=None,
            warnings=warnings,
            text=(f"Cannot compute proposed {parameter}: metric "
                  f"{target_path} not present in extracted metrics."),
        )
    if v_current == 0:
        warnings.append(
            f"target_metric_path {target_path!r} resolved to exactly 0; "
            "linear scaling cannot propose a finite parameter target"
        )
        return ParameterChangeResult(
            parameter=parameter, current_value=current_value,
            proposed_value=float("nan"),
            target_metric_path=target_path,
            target_metric_value=v_target,
            target_metric_current=0.0,
            scale_factor=float("nan"),
            envelope_status="envelope_unknown",
            envelope_min=None, envelope_max=None,
            warnings=warnings,
            text=(
                f"Cannot compute proposed {parameter}: metric "
                f"{target_path} is exactly 0. "
                "Linear scaling cannot propose a finite target — review "
                "geometry, increase mesh resolution, or use a different "
                "recommendation intent."
            ),
        )

    # Apply the formula
    formula = _PARAMETER_FORMULAS.get(parameter)
    if formula is None:
        warnings.append(
            f"no formula registered for parameter {parameter!r} — "
            "MVP supports discharge_cms, slot_width_m, pool_width_m, water_depth_m"
        )
        return ParameterChangeResult(
            parameter=parameter, current_value=current_value,
            proposed_value=float("nan"),
            target_metric_path=target_path,
            target_metric_value=v_target,
            target_metric_current=v_current,
            scale_factor=float("nan"),
            envelope_status="envelope_unknown",
            envelope_min=None, envelope_max=None,
            warnings=warnings,
            text=(f"No deterministic formula for parameter {parameter!r}; "
                  "treating as advisory."),
        )
    proposed_value = float(formula(current_value, v_current, v_target))

    # Direction sanity-check (signal drift, don't override)
    direction_observed = "increase" if proposed_value > current_value else "decrease"
    if direction and direction != direction_observed:
        warnings.append(
            f"LLM declared direction={direction!r} but math implies "
            f"{direction_observed!r} (current={current_value}, proposed={proposed_value:.4f})"
        )

    # Envelope
    env_min, env_max = _get_envelope(geometry_metadata, parameter)
    if env_min is None and env_max is None:
        envelope_status: EnvelopeStatus = "envelope_unknown"
        warnings.append(
            f"geometry_metadata declares no envelope for {parameter!r}; "
            "operational feasibility cannot be verified"
        )
    elif env_max is not None and proposed_value > env_max:
        envelope_status = "exceeds_max"
    elif env_min is not None and proposed_value < env_min:
        envelope_status = "exceeds_min"
    else:
        envelope_status = "within"

    # Scale factor on the target metric (= velocity scale for both formulas)
    scale_factor = v_target / v_current

    side_effects = _project_velocity_side_effects(intent, scale_factor, metrics)

    # ── Subtask 14: shadow verdict on projected metrics ───────────────────────
    # Decide which parameter value to project AT:
    #   - within envelope: use the proposed value (scale = v_target / v_current)
    #   - exceeds_max: project at envelope_max (the realistic "what if you
    #     pushed to the ceiling instead?" question — the proposed-but-infeasible
    #     value's projection isn't actionable)
    #   - exceeds_min: project at envelope_min (symmetric)
    #   - envelope_unknown: skip — we don't know what value is realistic
    shadow_verdict: ShadowVerdictResult | None = None
    if thresholds and envelope_status != "envelope_unknown":
        if envelope_status == "within":
            project_param_value = proposed_value
            shadow_label = "proposed value"
        elif envelope_status == "exceeds_max":
            project_param_value = env_max
            shadow_label = "envelope max"
        elif envelope_status == "exceeds_min":
            project_param_value = env_min
            shadow_label = "envelope min"
        else:  # pragma: no cover — defensive
            project_param_value = proposed_value
            shadow_label = "proposed value"

        # Velocity scale at the projection value
        if parameter == "discharge_cms":
            shadow_v_scale = project_param_value / current_value if current_value else 1.0
        else:
            # inverse-dimension parameters: V scales as current_dim / projected_dim
            shadow_v_scale = current_value / project_param_value if project_param_value else 1.0

        try:
            shadow_verdict = compute_shadow_verdict(
                actual_metrics=metrics,
                thresholds=thresholds,
                velocity_scale=shadow_v_scale,
                actual_verdict_drivers=actual_verdict_drivers,
                sim_fidelity=sim_fidelity,
                projection_value=project_param_value,
                projection_label=shadow_label,
                # Subtask 28: pocket_count rule needs user_parameters
                user_parameters=current_parameters,
            )
        except Exception as e:
            warnings.append(f"shadow verdict computation failed: {e}")

    text = _compose_text(
        parameter=parameter,
        current_value=current_value,
        proposed_value=proposed_value,
        v_current=v_current,
        v_target=v_target,
        target_path=target_path,
        threshold_name=str(threshold_name),
        rationale=rationale,
        scale_factor=scale_factor,
        envelope_status=envelope_status,
        envelope_min=env_min,
        envelope_max=env_max,
        side_effects=side_effects,
        formula_kind="discharge" if parameter == "discharge_cms" else "inverse_dimension",
        shadow_verdict=shadow_verdict,
        thresholds_provided=bool(thresholds),
    )

    return ParameterChangeResult(
        parameter=parameter,
        current_value=current_value,
        proposed_value=proposed_value,
        target_metric_path=target_path,
        target_metric_value=v_target,
        target_metric_current=v_current,
        scale_factor=scale_factor,
        envelope_status=envelope_status,
        envelope_min=env_min,
        envelope_max=env_max,
        side_effects=side_effects,
        warnings=warnings,
        text=text,
        shadow_verdict=shadow_verdict,
    )


def _direction_word(parameter: str, current: float, proposed: float) -> str:
    if proposed > current:
        return "Increase"
    if proposed < current:
        return "Decrease"
    return "Hold"


def _envelope_pct(value: float, env_max: float | None, env_min: float | None) -> str:
    if env_max is not None:
        if env_max == 0:
            return ""
        pct = value / env_max * 100.0
        return f"{pct:.0f}% of max"
    if env_min is not None and env_min > 0:
        return f"{value / env_min * 100.0:.0f}% of min"
    return ""


def _format_shadow_flip(flip: ShadowDriverFlip, units: str = "m/s") -> str:
    return (
        f"{flip.driver_name} ({flip.metric_path} projects "
        f"{flip.actual_value:.3g} → {flip.projected_value:.3g} {units}, "
        f"threshold {flip.threshold:g})"
    )


def _format_shadow_paragraph(
    shadow: ShadowVerdictResult | None,
    *,
    thresholds_provided: bool,
) -> str:
    if shadow is None:
        if not thresholds_provided:
            return "Shadow verdict not computed: thresholds not supplied to the recommendation engine."
        return "Shadow verdict not computed: envelope unknown (no parameter value to project at)."

    parts: list[str] = []
    where = (
        f"at {shadow.projection_label} ({shadow.projection_value:g})"
        if shadow.projection_label and shadow.projection_value is not None
        else ""
    )
    if shadow.flipped_to_fail:
        items = "; ".join(_format_shadow_flip(f) for f in shadow.flipped_to_fail)
        prefix = f"**Caveat**: this recommendation would NEW-FAIL {len(shadow.flipped_to_fail)} driver(s)"
        if where:
            prefix += f" {where}"
        parts.append(f"{prefix}: {items}.")
    if shadow.flipped_to_pass:
        items = "; ".join(_format_shadow_flip(f) for f in shadow.flipped_to_pass)
        parts.append(
            f"Mitigation effect: would resolve {len(shadow.flipped_to_pass)} "
            f"driver(s): {items}."
        )
    if (not shadow.flipped_to_fail) and (not shadow.flipped_to_pass):
        parts.append(
            "Shadow verdict: no velocity-driven driver flips at the projected "
            f"parameter{(' ' + where) if where else ''} (mitigation may be "
            "incomplete; see scaling caveat for non-linear rules below)."
            if shadow.scaling_unreliable
            else f"Shadow verdict: no velocity-driven driver flips at the projected parameter{(' ' + where) if where else ''}."
        )
    if shadow.scaling_unreliable:
        parts.append(
            f"Scaling caveat: {len(shadow.scaling_unreliable)} rule(s) cannot "
            "be projected linearly (turbulence / spatial-percentile / vfat fields): "
            + ", ".join(shadow.scaling_unreliable)
            + ". The actual outcome at the proposed parameter requires a "
            "follow-up CFD run."
        )
    return " ".join(parts)


def _compose_text(
    *,
    parameter: str, current_value: float, proposed_value: float,
    v_current: float, v_target: float, target_path: str,
    threshold_name: str, rationale: str, scale_factor: float,
    envelope_status: EnvelopeStatus,
    envelope_min: float | None, envelope_max: float | None,
    side_effects: list[str],
    formula_kind: str,
    shadow_verdict: ShadowVerdictResult | None = None,
    thresholds_provided: bool = False,
) -> str:
    direction_word = _direction_word(parameter, current_value, proposed_value)
    rationale_text = rationale.strip().rstrip(".")
    threshold_clause = (
        f" (target: {threshold_name})" if threshold_name else ""
    )
    # Skip the rationale clause if it's just rephrasing target_path/threshold_name
    # (the legacy-replay path tends to do this). LLM-emitted rationales will be
    # more substantive and will pass through.
    rationale_is_redundant = (
        not rationale_text
        or (target_path in rationale_text and (not threshold_name or threshold_name in rationale_text))
    )
    rationale_clause = "" if rationale_is_redundant else f" {rationale_text}."

    # Math line
    if formula_kind == "discharge":
        math_line = (
            f"Math: {parameter}_new = {parameter}_current × (V_target / V_current_at_target) "
            f"= {current_value:g} × ({v_target:g} / {v_current:.4g}) "
            f"= {proposed_value:.4g}. Linear scale factor on velocity = {scale_factor:.3f}×."
        )
    else:
        math_line = (
            f"Math: {parameter}_new = {parameter}_current × (V_current_at_target / V_target) "
            f"= {current_value:g} × ({v_current:.4g} / {v_target:g}) "
            f"= {proposed_value:.4g}. Velocity scales as 1/{parameter} for fixed Q "
            f"(cross-section relation). Velocity scale factor = {scale_factor:.3f}×."
        )

    # Envelope line
    if envelope_status == "within":
        env_line = (
            f"Within geometry envelope (max {envelope_max:g}, "
            f"{_envelope_pct(proposed_value, envelope_max, envelope_min)})."
        )
    elif envelope_status == "exceeds_max":
        over_pct = (proposed_value / envelope_max - 1.0) * 100.0 if envelope_max else 0.0
        # Project the metric at the envelope max — what does the engineer get
        # if they push the parameter to the envelope ceiling instead?
        if formula_kind == "discharge":
            v_at_envelope = v_current * (envelope_max / current_value) if current_value else float("nan")
        else:
            v_at_envelope = v_current * (current_value / envelope_max) if envelope_max else float("nan")
        env_line = (
            f"**This recommendation is operationally infeasible at this geometry.** "
            f"Proposed {parameter} = {proposed_value:.4g} exceeds the geometry "
            f"envelope (max {envelope_max:g} — {over_pct:.0f}% over). "
            f"Secondary projection: at envelope max {parameter} = {envelope_max:g}, "
            f"projected {target_path} = {v_at_envelope:.3f} (target was {v_target:g}; "
            f"{'still off-target' if abs(v_at_envelope - v_target) / max(v_target, 1e-9) > 0.05 else 'close to target'})."
        )
    elif envelope_status == "exceeds_min":
        env_line = (
            f"**Below geometry envelope.** Proposed {parameter} = {proposed_value:.4g} "
            f"is below the minimum ({envelope_min:g}). Geometry cannot meet "
            f"{target_path} = {v_target:g} at any operationally feasible "
            f"{parameter}."
        )
    else:  # envelope_unknown
        env_line = (
            f"**Geometry envelope for `{parameter}` not declared in metadata; "
            f"operational feasibility cannot be verified by this tool.** "
            f"Confirm against the original geometry design before committing."
        )

    side_effects_line = ""
    if side_effects:
        side_effects_line = (
            "Linear-scaling side effects: " + "; ".join(side_effects) + "."
        )

    lead = (
        f"{direction_word} {parameter} from {current_value:g} to "
        f"**{proposed_value:.4g}** to bring `{target_path}` from "
        f"{v_current:.4g} to {v_target:g}{threshold_clause}."
        + rationale_clause
    )

    shadow_line = ""
    # Only emit a shadow paragraph when thresholds were supplied (i.e. the
    # caller plugged in the deterministic-arithmetic *and* shadow path);
    # otherwise stay silent so older callers don't get a confusing "not
    # computed" line they didn't ask for.
    if thresholds_provided:
        shadow_line = _format_shadow_paragraph(
            shadow_verdict, thresholds_provided=True,
        )

    parts = [lead, math_line, env_line, side_effects_line, shadow_line]
    out = " ".join(p for p in parts if p)
    # collapse accidental double periods that arise when adjacent parts both
    # end with "." and we join with " " — purely cosmetic.
    return out.replace("..", ".")


# ── Top-level: compose a list of paragraphs from a list of intents ────────────

def compose_recommendations(
    structured_intents: Iterable[dict],
    current_parameters: dict,
    metrics: dict,
    geometry_metadata: dict,
    thresholds: dict,
    actual_verdict_drivers: list | None = None,
    sim_fidelity: float = 0.7,
) -> tuple[list[str], list[ParameterChangeResult], list[str]]:
    """Compose final recommendation paragraphs from structured intents.

    Returns `(texts, parameter_change_results, advisory_warnings)`.
    Unknown intent kinds and slope_pct parameters fall through as advisories.
    """
    texts: list[str] = []
    results: list[ParameterChangeResult] = []
    advisories: list[str] = []

    for intent in structured_intents:
        if not isinstance(intent, dict):
            advisories.append(
                f"recommendation entry was not a JSON object: {intent!r}"
            )
            continue
        kind = intent.get("kind", "advisory")

        if kind == "advisory":
            txt = str(intent.get("rationale", "")).strip()
            if txt:
                category = intent.get("category", "advisory")
                texts.append(f"[{category}] {txt}")
            continue

        if kind != "parameter_change":
            advisories.append(f"unknown recommendation kind: {kind!r}")
            continue

        parameter = intent.get("parameter")
        if parameter == "slope_pct":
            # Slope's effect on V is non-linear — body-force / friction balance.
            # Don't compute; emit as an advisory with a clear note.
            note = str(intent.get("rationale", "review slope")).strip()
            texts.append(
                f"[geometry_review] Slope changes are out of MVP arithmetic scope "
                f"(non-linear effect on velocity via body-force balance). {note} "
                "Confirm with a refined-mesh re-run before committing."
            )
            continue

        result = compute_parameter_change(
            intent, current_parameters, metrics, geometry_metadata, thresholds,
            actual_verdict_drivers=actual_verdict_drivers,
            sim_fidelity=sim_fidelity,
        )
        results.append(result)
        texts.append(result.text)
        for w in result.warnings:
            advisories.append(f"[{result.parameter}] {w}")

    return texts, results, advisories


# ── CLI: replay an existing assess JSON through the new path ──────────────────

def _build_intent_from_legacy_text(
    text: str, drivers: list[dict]
) -> dict | None:
    """Best-effort: turn a legacy free-form recommendation into a structured intent.

    Used only by the `--assess` replay CLI when the assess JSON predates the
    structured schema. Looks for the first failing driver and infers a
    `parameter_change` intent that the recommendation appears to be addressing.
    """
    failing = [d for d in drivers if d.get("status") == "failed"]
    if not failing:
        return None
    drv = failing[0]
    metric = drv.get("metric", "")
    threshold_name = drv.get("threshold_name", "")
    threshold_value = drv.get("threshold_value")
    zone = drv.get("zone_name")

    # Map metric → target_metric_path
    if zone and metric.endswith("_mean"):
        field_name = metric[: -len("_mean")]
        target_path = f"zones.{zone}.{field_name}.mean"
    else:
        # whole-domain stat: e.g. velocity_magnitude_p95
        for stat_kind in ("p95", "p99", "p90", "p50", "max", "mean"):
            if metric.endswith(f"_{stat_kind}"):
                field_name = metric[: -len(stat_kind) - 1]
                target_path = f"{field_name}.{stat_kind}"
                break
        else:
            return None

    # Direction implied by the driver: failed-upper rule → reduce; failed-lower → increase
    # We don't have direction directly; infer from threshold-side comparison
    direction = "decrease"
    val = drv.get("value")
    if val is not None and threshold_value is not None:
        direction = "increase" if val < threshold_value else "decrease"

    return {
        "kind": "parameter_change",
        "parameter": "discharge_cms",
        "direction": direction,
        "rationale": f"to bring {target_path} to the {threshold_name} threshold",
        "target_metric_path": target_path,
        "target_metric_value": float(threshold_value),
        "target_metric_threshold_name": threshold_name,
        "_legacy_replay": True,
    }


def _cli_main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--assess", required=True, type=Path,
                   help="Path to logs/assess/<ts>_assess.json")
    p.add_argument("--geometry", required=True, type=Path,
                   help="Path to a geometry_metadata.json (template-level)")
    p.add_argument("--thresholds", type=Path, default=None,
                   help="Path to species/life_stage thresholds.json. If omitted, "
                        "auto-resolves from knowledge/species/<species>/<life_stage>/"
                        "thresholds.json based on the assess JSON's input section.")
    p.add_argument("--intent-json", type=Path, default=None,
                   help="Optional explicit structured intent JSON to feed in. "
                        "If omitted, a best-effort intent is inferred from the "
                        "legacy free-form recommendations + failing driver.")
    args = p.parse_args(argv)

    summary = json.loads(args.assess.read_text(encoding="utf-8"))
    metrics = summary["metrics"]
    drivers = summary["verdict"]["drivers"]
    current_parameters = summary["input"]["user_parameters"]
    sim_fidelity = float(summary["verdict"].get("sim_fidelity", 0.7))
    geometry_metadata = json.loads(args.geometry.read_text(encoding="utf-8"))

    # Auto-resolve thresholds from species/life_stage if not given. Subtask 14
    # needs them to compute the shadow verdict.
    thresholds: dict = {}
    if args.thresholds is not None:
        thresholds = json.loads(args.thresholds.read_text(encoding="utf-8"))
    else:
        species = summary["input"].get("species")
        life_stage = summary["input"].get("life_stage")
        if species and life_stage:
            repo_root = Path(__file__).resolve().parent.parent.parent
            candidate = (
                repo_root / "knowledge" / "species" / species / life_stage
                / "thresholds.json"
            )
            if candidate.is_file():
                thresholds = json.loads(candidate.read_text(encoding="utf-8"))
            else:
                print(
                    f"WARNING: thresholds.json not found at {candidate}; "
                    "shadow verdict will be skipped.",
                    file=sys.stderr,
                )

    if args.intent_json is not None:
        intents = json.loads(args.intent_json.read_text(encoding="utf-8"))
        if isinstance(intents, dict):
            intents = [intents]
    else:
        intent = _build_intent_from_legacy_text(
            summary["verdict"]["recommendations"][0] if summary["verdict"]["recommendations"] else "",
            drivers,
        )
        if intent is None:
            print("ERROR: could not infer a structured intent from the legacy "
                  "assess JSON. Pass --intent-json explicitly.", file=sys.stderr)
            return 1
        intents = [intent]

    # For the shadow verdict diff we want drivers from the *engine*, not from
    # the assess JSON's stored copy (those are dicts; the engine returns
    # Driver dataclasses with the same data).
    actual_drivers = None
    if thresholds:
        from fishflow.biology.verdict_engine import compute_verdict
        actual_drivers = list(
            compute_verdict(
                metrics, thresholds, sim_fidelity=sim_fidelity,
                user_parameters=current_parameters,   # subtask 28
            ).drivers
        )

    texts, results, advisories = compose_recommendations(
        intents, current_parameters, metrics, geometry_metadata, thresholds,
        actual_verdict_drivers=actual_drivers,
        sim_fidelity=sim_fidelity,
    )

    print(f"Assess: {args.assess}")
    print(f"Geometry envelope: {args.geometry}")
    print(f"Current parameters: {current_parameters}")
    print()
    for i, intent in enumerate(intents):
        print(f"=== intent {i + 1}: {intent.get('kind')} on {intent.get('parameter')} ===")
        print(f"  target: {intent.get('target_metric_path')} → {intent.get('target_metric_value')}")
        print(f"  rationale: {intent.get('rationale', '')!r}")
    print()
    print("=== Composed recommendations ===")
    for t in texts:
        print(f"- {t}")
    if results:
        print()
        print("=== Structured results ===")
        for r in results:
            print(f"  parameter={r.parameter} current={r.current_value} "
                  f"proposed={r.proposed_value:.4g} envelope_status={r.envelope_status} "
                  f"feasible={r.feasible}")
            sv = r.shadow_verdict
            if sv is not None:
                where = (f"{sv.projection_label} {sv.projection_value:g}"
                         if sv.projection_label else "")
                print(f"  shadow @ {where}: "
                      f"flipped_to_fail={[f.driver_name for f in sv.flipped_to_fail]} "
                      f"flipped_to_pass={[f.driver_name for f in sv.flipped_to_pass]} "
                      f"unchanged={[f.driver_name for f in sv.unchanged]} "
                      f"scaling_unreliable={sv.scaling_unreliable}")
            else:
                print("  shadow: none (envelope_unknown or no thresholds)")
    if advisories:
        print()
        print("=== Warnings ===")
        for a in advisories:
            print(f"  {a}")
    return 0


if __name__ == "__main__":
    sys.exit(_cli_main())
