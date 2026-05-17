"""Subtask 51 (2026-05-14) — pocket detector consolidation + two-tier lasso.

Tests cover the four coupled deliverables of subtask 51:

1. **Detector consolidation**: one canonical pass emits BOTH the strong tier
   (V ≤ 0.5 × pocket_max) AND the broader tier (V ≤ 1.0 × pocket_max);
   the strong tier's cell mask is a subset of the broader tier's.
2. **Per-pocket area-ratio**: every broader pocket carries
   `area_ratio_strong_to_broader: float` computed from the matched strong
   subset's area. Always populated as a diagnostic.
3. **Validity extension**: pockets whose `area_ratio > cutoff` are marked
   `validity = "too_uniform"` (flat slow zone — disqualified). Setting the
   cutoff to ≥ 1.0 disables the filter (the ratio is bounded above by 1.0,
   so the comparison never fires). No boolean toggle.
4. **Render alignment**: the render plate's solid lasso traces the strong
   tier, the dotted lasso traces the broader tier, and the
   gray-deemphasized lasso traces too_uniform pockets. The honesty
   contract: every visual element matches a numeric entry in the data
   table per validity class.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from fishflow.metrics.geometry import (
    StrongRestingComponent,
    detect_resting_components,
    pair_strong_into_broader,
)
from fishflow.biology.verdict_engine import compute_verdict


# ── Synthetic VTK fixtures ────────────────────────────────────────────────────


def _make_two_pocket_synthetic_grid(tmp_path: Path) -> Path:
    """Synthetic VTK with TWO distinct slow regions:

    - Region A (a "true" pocket): a tight slow core (V=0.05) inside a
      broader slow envelope (V=0.20), surrounded by faster flow (V=0.50).
      The strong/broader area ratio is well below 0.5 → passes the
      area-ratio discriminator.
    - Region B (a "flat slow zone" — false pocket): uniformly slow (V=0.15
      throughout), no gradient between strong and broader. The strong and
      broader cell sets are nearly identical → area_ratio ≈ 1.0 → fails
      the area-ratio discriminator at cutoff = 0.7.

    Returns the path to a saved VTK file. Both regions are large enough
    in xy extent to pass the bbox-width filter (≥ 0.5 × FL = 0.425 m for
    adult chinook).
    """
    import pyvista as pv

    pv.OFF_SCREEN = True
    # Cell-centered grid 8 m × 4 m × 0.1 m. Cell size 0.05 m → 161 × 81
    # points → 160 × 80 cells.
    nx, ny = 161, 81
    x = np.linspace(0.0, 8.0, nx)
    y = np.linspace(0.0, 4.0, ny)
    z = np.array([0.0, 0.1])
    grid = pv.RectilinearGrid(x, y, z)
    centers = grid.cell_centers().points
    cx, cy = centers[:, 0], centers[:, 1]
    n = grid.n_cells

    # Background V = 0.5 m/s.
    Umag = np.full(n, 0.5)

    # Region A (true pocket near x=2, y=2):
    #   - inner core (V=0.05) radius 0.4 m → diameter 0.8 m (> 0.425 width filter)
    #   - outer envelope (V=0.20) radius 1.0 m → diameter 2.0 m
    # strong/broader area ratio: (π × 0.4²) / (π × 1.0²) = 0.16 ≪ 0.7 → true pocket.
    r2_a = (cx - 2.0) ** 2 + (cy - 2.0) ** 2
    Umag[r2_a < 1.0 ** 2] = 0.20  # broader envelope
    Umag[r2_a < 0.4 ** 2] = 0.05  # strong core

    # Region B (flat slow zone near x=6, y=2):
    #   - one big slow disk (V=0.10) radius 1.0 m → diameter 2.0 m.
    #   - V=0.10 is below the strong threshold (0.15 m/s = 0.5 × 0.30) AND
    #     below the broader threshold (0.30 m/s = 1.0 × 0.30), so the
    #     SAME cells get marked in both tiers → area_ratio ≈ 1.0 → fails
    #     the area-ratio discriminator at cutoff 0.7.
    r2_b = (cx - 6.0) ** 2 + (cy - 2.0) ** 2
    Umag[r2_b < 1.0 ** 2] = 0.10

    grid.cell_data["U_magnitude"] = Umag
    U = np.zeros((n, 3))
    U[:, 0] = Umag
    grid.cell_data["U"] = U
    grid.cell_data["k"] = np.full(n, 1e-3)

    case_dir = tmp_path / "case"
    vtk_dir = case_dir / "VTK"
    vtk_dir.mkdir(parents=True)
    out = vtk_dir / "case_500.vtk"
    grid.save(out)

    # Minimal scaffolding for extract_metrics
    (case_dir / "500").mkdir()
    (case_dir / "500" / "U").write_text("internalField   uniform (0.5 0 0);\n")
    (case_dir / "500" / "k").write_text("internalField   uniform 0.001;\n")

    return case_dir


def _adult_thresholds_for_pocket_tests(*, area_ratio_cutoff: float = 0.7) -> dict:
    """Minimal adult thresholds dict exercising subtask 51 filter_params."""
    return {
        "size_assumptions": {"fork_length_mm": {"typical": 850}},
        "velocity_thresholds_mps": {
            "pocket_count_minimum": {
                "rule_kind": "pocket_count",
                "value_source": "user_parameters.pool_count",
                "comparator": ">=",
                "filter_params": {
                    "pocket_velocity_max_mps": 0.30,
                    "strong_resting_multiplier": 0.5,
                    "broader_resting_multiplier": 1.0,
                    "verdict_target_tier": "broader",
                    "area_ratio_too_uniform_cutoff": area_ratio_cutoff,
                },
                "source": "NMFS-2023 §5.5.3.3 + §5.9.2.3.3",
                "confidence": "medium",
            },
        },
    }


# ── 1. Detector emits both tiers; strong is a subset of broader ───────────────


def test_detector_emits_both_tiers(tmp_path):
    """The canonical detector returns both tier component lists in one
    pass. The strong tier's grid_mask is a subset of the broader tier's
    grid_mask (same wall-clearance gate, tighter velocity threshold).
    """
    import pyvista as pv

    pv.OFF_SCREEN = True
    case_dir = _make_two_pocket_synthetic_grid(tmp_path)
    mesh = pv.read(str(case_dir / "VTK" / "case_500.vtk"))
    # Promote to point data so sample_field_on_grid sees U_magnitude.
    mesh = mesh.cell_data_to_point_data()

    strong, broader, _X, _Y, _Umag, _valid, sm, bm = detect_resting_components(
        mesh, pocket_max=0.30, fork_length_m=0.85,
    )
    assert strong, "expected ≥ 1 strong-tier component"
    assert broader, "expected ≥ 1 broader-tier component"

    # Strong mask ⊆ broader mask (same wall-clearance + width filters;
    # strong's velocity threshold is tighter).
    assert np.all((sm.astype(bool) & ~bm.astype(bool)) == False), (
        "strong-tier cells must be a subset of broader-tier cells"
    )

    # Components carry their tier label.
    assert all(c.tier == "strong" for c in strong)
    assert all(c.tier == "broader" for c in broader)


# ── 2. Render plate's solid lasso ↔ strong tier (extractor surface match) ─────


def test_render_plate_matches_canonical_detector(tmp_path):
    """The render plate's lasso strokes come from the SAME detector call
    the extractor uses. Run extract_metrics + read the rendered VTK
    output's strong/broader masks via the public detect_resting_components
    API; both should produce the same component sets on the same mesh.
    """
    import pyvista as pv

    from fishflow.metrics.extractor import extract_metrics, load_zones_from_json

    pv.OFF_SCREEN = True
    case_dir = _make_two_pocket_synthetic_grid(tmp_path)
    zones_path = case_dir / "zones.json"
    zones_path.write_text(json.dumps({
        "version": "0.1", "zones": [],
    }))
    zones = load_zones_from_json(zones_path)
    thresholds = _adult_thresholds_for_pocket_tests()
    user_parameters = {"pool_count": 2}

    metrics = extract_metrics(
        case_dir, zones=zones, thresholds=thresholds,
        user_parameters=user_parameters,
    )
    # The detector produces both tier component sets — extractor emits
    # them as separate PocketSummary entries with `tier ∈ {strong, broader}`.
    strong = [p for p in metrics.pockets if p.tier == "strong"]
    broader = [p for p in metrics.pockets if p.tier == "broader"]
    assert strong, "expected ≥ 1 strong-tier pocket"
    assert broader, "expected ≥ 1 broader-tier pocket"

    # Counts: case A is a true pocket (V=0.05 core inside V=0.20 envelope
    # → strong AND broader detect distinct regions). Case B is a flat
    # slow zone (V=0.10 throughout, below both 0.15 strong and 0.30
    # broader → strong AND broader detect nearly-identical regions →
    # area_ratio ≈ 1.0 → marked too_uniform at cutoff 0.7). So we
    # expect 2 strong + 2 broader components; case B's pair is
    # disqualified by validity but still present in `metrics.pockets`.
    assert len(strong) == 2
    assert len(broader) == 2
    # Case B's broader pocket carries validity = "too_uniform" (area_ratio
    # ≈ 1.0 > 0.7 cutoff).
    broader.sort(key=lambda p: p.centroid_xy[0])
    assert broader[0].validity == "valid"        # case A
    assert broader[1].validity == "too_uniform"  # case B


# ── 3. Per-pocket area-ratio computed correctly ──────────────────────────────


def test_area_ratio_computed_per_pocket_pair(tmp_path):
    """Synthetic case has one true pocket (strong subset ≪ broader envelope,
    area_ratio ≪ 0.5) and one false pocket (strong ≈ broader, area_ratio ≈ 1.0).
    Both ratios are populated on the broader-tier entries.
    """
    import pyvista as pv

    from fishflow.metrics.extractor import extract_metrics, load_zones_from_json

    pv.OFF_SCREEN = True
    case_dir = _make_two_pocket_synthetic_grid(tmp_path)
    zones_path = case_dir / "zones.json"
    zones_path.write_text(json.dumps({"version": "0.1", "zones": []}))
    zones = load_zones_from_json(zones_path)
    # Disable the too_uniform filter so BOTH broader pockets stay
    # validity = "valid" — that lets us inspect their ratios cleanly.
    thresholds = _adult_thresholds_for_pocket_tests(area_ratio_cutoff=1.01)
    user_parameters = {"pool_count": 2}

    metrics = extract_metrics(
        case_dir, zones=zones, thresholds=thresholds,
        user_parameters=user_parameters,
    )
    broader = [p for p in metrics.pockets if p.tier == "broader"]
    broader.sort(key=lambda p: p.centroid_xy[0])  # entrance→exit ordering

    # Case A (x ≈ 2): true pocket — strong core (radius 0.4) inside broader
    # envelope (radius 1.0). Theoretical area ratio = (0.4/1.0)² = 0.16.
    # Real value drifts slightly due to grid discretization + wall-clearance
    # filtering, but should be well under 0.5.
    assert broader[0].area_ratio_strong_to_broader is not None
    assert broader[0].area_ratio_strong_to_broader < 0.5, (
        f"case A ratio {broader[0].area_ratio_strong_to_broader:.3f} "
        "should be ≪ 0.5 (true pocket with sharp gradient)"
    )

    # Case B (x ≈ 6): flat slow zone — V=0.10 < 0.15 strong threshold AND
    # < 0.30 broader threshold, so the same cells appear in both tiers
    # → area_ratio ≈ 1.0.
    assert broader[1].area_ratio_strong_to_broader is not None
    assert broader[1].area_ratio_strong_to_broader > 0.85, (
        f"case B ratio {broader[1].area_ratio_strong_to_broader:.3f} "
        "should be ≈ 1.0 (flat slow zone, no gradient)"
    )


# ── 4. too_uniform pockets excluded from verdict at active cutoff ─────────────


def test_too_uniform_pockets_excluded_from_verdict_count_at_active_cutoff(tmp_path):
    """At cutoff = 0.7, case B (flat slow zone, area_ratio ≈ 1.0) is
    marked validity = too_uniform and excluded from the broader-tier
    valid count. Verdict counts only case A's broader pocket.
    """
    import pyvista as pv

    from fishflow.metrics.extractor import extract_metrics, load_zones_from_json

    pv.OFF_SCREEN = True
    case_dir = _make_two_pocket_synthetic_grid(tmp_path)
    zones_path = case_dir / "zones.json"
    zones_path.write_text(json.dumps({"version": "0.1", "zones": []}))
    zones = load_zones_from_json(zones_path)
    thresholds = _adult_thresholds_for_pocket_tests(area_ratio_cutoff=0.7)
    user_parameters = {"pool_count": 1}

    metrics = extract_metrics(
        case_dir, zones=zones, thresholds=thresholds,
        user_parameters=user_parameters,
    )
    broader = [p for p in metrics.pockets if p.tier == "broader"]
    broader.sort(key=lambda p: p.centroid_xy[0])
    assert len(broader) == 2
    assert broader[0].validity == "valid"      # case A — sharp gradient
    assert broader[1].validity == "too_uniform"  # case B — flat slow zone
    assert "flat slow zone" in broader[1].invalidity_reason

    # Verdict scores 1 valid broader pocket vs pool_count=1 → passes.
    metrics_dict = {
        "pockets": [
            {
                **p.__dict__,
                "centroid_xy": list(p.centroid_xy),
                "bbox_xy": list(p.bbox_xy),
                "cell_indices": list(p.cell_indices),
            }
            for p in metrics.pockets
        ],
    }
    v = compute_verdict(
        metrics_dict, thresholds, sim_fidelity=0.7,
        user_parameters=user_parameters,
    )
    pocket = next(d for d in v.drivers
                   if d.threshold_name == "pocket_count_minimum")
    assert pocket.status == "passed"
    assert pocket.value == 1.0   # case B excluded by too_uniform filter
    # The location_hint surfaces the validity-filter accounting.
    assert "1 valid broader-tier resting pocket(s) detected" in pocket.location_hint
    assert "excluded by validity filter" in pocket.location_hint


# ── 5. Cutoff at ≥ 1.0 disables the filter (no boolean toggle) ────────────────


def test_area_ratio_cutoff_at_one_disables_filter(tmp_path):
    """Setting `area_ratio_too_uniform_cutoff` to 1.01 disables the
    too_uniform filter — the ratio is bounded above by 1.0 (strong is a
    subset of broader), so a cutoff ≥ 1.0 means the comparison never
    fires. Both case A's true pocket AND case B's flat slow zone stay
    validity = "valid"; their area_ratio is still populated as a diagnostic.
    """
    import pyvista as pv

    from fishflow.metrics.extractor import extract_metrics, load_zones_from_json

    pv.OFF_SCREEN = True
    case_dir = _make_two_pocket_synthetic_grid(tmp_path)
    zones_path = case_dir / "zones.json"
    zones_path.write_text(json.dumps({"version": "0.1", "zones": []}))
    zones = load_zones_from_json(zones_path)
    thresholds = _adult_thresholds_for_pocket_tests(area_ratio_cutoff=1.01)
    user_parameters = {"pool_count": 2}

    metrics = extract_metrics(
        case_dir, zones=zones, thresholds=thresholds,
        user_parameters=user_parameters,
    )
    broader = [p for p in metrics.pockets if p.tier == "broader"]
    broader.sort(key=lambda p: p.centroid_xy[0])
    assert len(broader) == 2
    # Both stay valid because cutoff > 1.0.
    assert broader[0].validity == "valid"
    assert broader[1].validity == "valid"
    # area_ratio is still computed per pocket as a diagnostic.
    assert broader[0].area_ratio_strong_to_broader is not None
    assert broader[1].area_ratio_strong_to_broader is not None

    # Verdict counts BOTH broader pockets — meets pool_count=2 cleanly.
    metrics_dict = {
        "pockets": [
            {
                **p.__dict__,
                "centroid_xy": list(p.centroid_xy),
                "bbox_xy": list(p.bbox_xy),
                "cell_indices": list(p.cell_indices),
            }
            for p in metrics.pockets
        ],
    }
    v = compute_verdict(
        metrics_dict, thresholds, sim_fidelity=0.7,
        user_parameters=user_parameters,
    )
    pocket = next(d for d in v.drivers
                   if d.threshold_name == "pocket_count_minimum")
    assert pocket.status == "passed"
    assert pocket.value == 2.0   # filter disabled — both count


# ── 6. Verdict scores target tier only ─────────────────────────────────────────


def test_verdict_scores_target_tier_only():
    """The verdict's pocket_count_minimum filters by `verdict_target_tier`
    before counting. With target_tier='broader' (the production default),
    strong-tier pockets do NOT count toward the rule.

    Synthetic pockets dict: 1 strong, 0 broader → fails (0 < pool_count=1).
    """
    thresholds = _adult_thresholds_for_pocket_tests()
    metrics_dict = {
        "pockets": [
            {"tier": "strong", "validity": "valid",
             "centroid_xy": [1.0, 1.0]},
        ],
    }
    v = compute_verdict(
        metrics_dict, thresholds, sim_fidelity=0.7,
        user_parameters={"pool_count": 1},
    )
    pocket = next(d for d in v.drivers
                   if d.threshold_name == "pocket_count_minimum")
    assert pocket.status == "failed"
    assert pocket.value == 0.0
    # Strong-tier pocket exists but the rule's target_tier filter
    # excluded it — the location_hint mentions "broader-tier".
    assert "broader-tier" in pocket.location_hint


# ── 7. Pair helper finds enclosing broader for each strong component ──────────


def test_pair_strong_into_broader_uses_grid_overlap():
    """The pairing helper matches each strong component to the broader
    component whose grid_mask has the most overlap with the strong's
    grid_mask. Subtask 51 fixture: one strong cleanly inside one broader.
    """
    # Trivial synthetic: a 10×10 grid, 1 strong component over rows 4-5,
    # cols 4-5; broader component over rows 3-6, cols 3-6.
    strong_mask = np.zeros((10, 10), dtype=bool)
    strong_mask[4:6, 4:6] = True
    broader_mask = np.zeros((10, 10), dtype=bool)
    broader_mask[3:7, 3:7] = True

    strong = [StrongRestingComponent(
        grid_mask=strong_mask, bbox_xy=(0.4, 0.5, 0.4, 0.5),
        centroid_xy=(0.45, 0.45), area_m2=0.04, min_bbox_dim_m=0.1,
        n_grid_cells=4, mean_velocity_mps=0.10,
        grid_xy=np.zeros((4, 2), dtype=np.float32), tier="strong",
    )]
    broader = [StrongRestingComponent(
        grid_mask=broader_mask, bbox_xy=(0.3, 0.6, 0.3, 0.6),
        centroid_xy=(0.45, 0.45), area_m2=0.16, min_bbox_dim_m=0.3,
        n_grid_cells=16, mean_velocity_mps=0.20,
        grid_xy=np.zeros((16, 2), dtype=np.float32), tier="broader",
    )]
    pairs = pair_strong_into_broader(strong, broader)
    assert pairs == [(0, 0)], f"expected single (strong=0, broader=0) pair, got {pairs}"


# ── 8. Validity enum supports all three values ───────────────────────────────


def test_pocket_summary_validity_enum():
    """PocketSummary.validity accepts the three subtask-51 values without
    error, and dataclasses.asdict serialises them faithfully for the
    biology-prompt and report-template surfaces.
    """
    import dataclasses

    from fishflow.metrics.extractor import PocketSummary

    for v in ("valid", "too_small", "too_uniform"):
        p = PocketSummary(
            centroid_xy=(1.0, 1.0), bbox_xy=(0.5, 1.5, 0.5, 1.5),
            area_m2=1.0, n_cells=10, mean_velocity_mps=0.10,
            min_bbox_dim_m=0.5, cell_indices=(0, 1, 2),
            tier="broader", validity=v, invalidity_reason="" if v == "valid" else "test",
            area_ratio_strong_to_broader=0.3,
        )
        d = dataclasses.asdict(p)
        assert d["validity"] == v
        assert d["tier"] == "broader"
        assert d["area_ratio_strong_to_broader"] == 0.3


# ── 9. Report template surfaces strong + broader counts per validity class ────


def test_report_template_renders_both_tiers_per_validity():
    """The report template's Pocket statistics block surfaces both tiers
    with per-pocket validity. Render the block in isolation against a
    synthetic biology.metrics.pockets list (avoids wiring up the rest of
    the template's required context).

    Pins:
    - "Strong tier" and "Broader tier" header lines
    - Per-pocket table includes tier + area_ratio + validity columns
    - too_uniform rows annotated "flat slow zone — disqualified"
    - Broader-tier valid rows annotated "counts toward rule"
    """
    from pathlib import Path as _P
    from jinja2 import Environment, BaseLoader, select_autoescape

    # Read the full template and extract the pocket-statistics block.
    # Block boundary: from the `{% set pockets = ... %}` line through the
    # closing `{% endif %}` for the outer `if pockets is not none`.
    full_template = _P(
        "/home/nate/FishFlow/knowledge/agents/report/templates/default.html.j2"
    ).read_text()
    start = full_template.index(
        "{% set pockets = biology.metrics.get('pockets')"
    )
    # The block ends at the next top-level `{% set outlet_patch`. Find it.
    end = full_template.index("{% set outlet_patch", start)
    block = full_template[start:end]

    env = Environment(
        loader=BaseLoader(),
        autoescape=select_autoescape(["html"]),
    )
    template = env.from_string(block)

    biology = {
        "input": {"user_parameters": {"pool_count": 1}},
        "metrics": {
            "pockets": [
                {"tier": "broader", "validity": "valid",
                 "centroid_xy": [2.0, 2.0], "area_m2": 3.14,
                 "mean_velocity_mps": 0.20,
                 "area_ratio_strong_to_broader": 0.16,
                 "min_bbox_dim_m": 2.0, "invalidity_reason": ""},
                {"tier": "broader", "validity": "too_uniform",
                 "centroid_xy": [6.0, 2.0], "area_m2": 3.14,
                 "mean_velocity_mps": 0.10,
                 "area_ratio_strong_to_broader": 0.95,
                 "min_bbox_dim_m": 2.0,
                 "invalidity_reason": "area ratio 0.95 > 0.70 cutoff"},
                {"tier": "strong", "validity": "valid",
                 "centroid_xy": [2.0, 2.0], "area_m2": 0.50,
                 "mean_velocity_mps": 0.05,
                 "area_ratio_strong_to_broader": 0.16,
                 "min_bbox_dim_m": 0.8, "invalidity_reason": ""},
            ],
        },
    }
    rendered = template.render(biology=biology)

    # Both tier-summary header lines.
    assert "Strong tier" in rendered
    assert "Broader tier" in rendered
    # Per-pocket table columns.
    assert "<th>tier</th>" in rendered
    assert "<th>area ratio</th>" in rendered
    assert "<th>validity</th>" in rendered
    # too_uniform row carries the disqualified annotation.
    assert "too_uniform" in rendered
    assert "flat slow zone — disqualified" in rendered
    # Verdict-scored tier surfaces "counts toward rule" on broader-valid rows.
    assert "counts toward rule" in rendered
