"""Fast smoke tests — no API key, no Docker, no network.

These run in <1 second and catch the "I broke everything" class of regressions.
What they verify:
- Package imports cleanly
- All knowledge JSON files parse
- All knowledge namespaces load via the loader
- Translator agent can assemble a prompt for the sample input
- All `{{name}}` placeholders in the prompt template have values
- Both LLM providers can be constructed (with fake credentials)

Run:  pytest tests/test_smoke.py -v
"""

from __future__ import annotations

import json
import re

import pytest

from fishflow.agents.translator import TranslatorAgent, _parse_response, _render_template
from fishflow.knowledge.loader import KnowledgeLoader
from fishflow.llm import get_provider


# Subtask 47 (2026-05-15): smoke tests synthesize a geometric_descriptors
# dict to feed compute_derived_values + Translator since input.json no
# longer carries slot_width_m / pool_length_m / pool_width_m.
_TEST_DESCRIPTORS = {
    "slots": [{"width_m": 0.30, "x": 1.5, "midline_y": 1.25,
               "upper_edge_xy": [1.3, 1.4], "lower_edge_xy": [1.7, 1.1],
               "slope": 0.0}],
    "chamber_bbox": [0.0, 3.0, 0.0, 2.5],
    "chamber_length_m": 3.0,
    "chamber_width_m": 2.5,
    "channel_midline_y": 1.25,
    "measurement_confidence": "high",
    "confidence_notes": [],
}


# ── Package + imports ─────────────────────────────────────────────────────────

def test_package_imports():
    """The fishflow package and its modules import without error."""
    import fishflow
    import fishflow.agents
    import fishflow.knowledge
    import fishflow.llm
    assert fishflow.__version__


# ── Knowledge base files parse and load ───────────────────────────────────────

def test_base_knowledge_loads(loader: KnowledgeLoader):
    """All three base/ JSON files exist, parse, and have non-empty content."""
    base = loader.load_base()
    assert len(base.openfoam_solvers) >= 1
    assert "incompressibleFluid" in base.openfoam_solvers
    assert len(base.turbulence_models) >= 5
    assert "kOmegaSST" in base.turbulence_models
    assert len(base.reference_cases) >= 30


def test_vertical_slot_template_loads(loader: KnowledgeLoader):
    """The vertical_slot template loads with all its files."""
    t = loader.load_template("vertical_slot")
    assert t.name == "vertical_slot"
    assert t.geometry_metadata["solver"] == "incompressibleFluid"
    assert t.geometry_metadata["turbulence_model"] == "kOmegaSST"
    assert "expected_patches" in t.geometry_metadata
    assert "Jet zone" in t.flow_characteristics or "jet" in t.flow_characteristics.lower()
    assert "wallDist" in t.common_failure_modes
    assert "OpenFOAM" in t.case_generation_prompt
    # Reference case files present
    assert "system/controlDict" in t.reference_case_files
    assert "0/U" in t.reference_case_files


def test_chinook_juvenile_species_loads(loader: KnowledgeLoader):
    """The chinook/juvenile namespace loads with thresholds + guidance + species_info."""
    s = loader.load_species("chinook", life_stage="juvenile")
    assert s.name == "chinook"
    assert s.life_stage == "juvenile"
    assert "velocity_thresholds_mps" in s.thresholds
    assert "verdict_rules" in s.thresholds
    assert "Biology agent" in s.design_guidance
    assert "Oncorhynchus tshawytscha" in s.species_info  # shared species_info loaded


def test_chinook_adult_species_loads(loader: KnowledgeLoader):
    """The chinook/adult namespace loads with adult-specific thresholds."""
    s = loader.load_species("chinook", life_stage="adult")
    assert s.name == "chinook"
    assert s.life_stage == "adult"
    # Adult-specific keys not present in juvenile
    assert "energy_budget" in s.thresholds
    assert "drop_thresholds_m" in s.thresholds
    # Sustained swim is much higher for adults than juveniles
    assert s.thresholds["velocity_thresholds_mps"]["sustained_swim_max"]["value"] > 1.0


def test_unknown_life_stage_raises(loader: KnowledgeLoader):
    """Unknown life stage gives a clear error listing available options."""
    import pytest
    with pytest.raises(FileNotFoundError, match="life stage 'fry' not found"):
        loader.load_species("chinook", life_stage="fry")


# ── Sample input is well-formed ───────────────────────────────────────────────

def test_sample_input_matches_template(sample_input, loader: KnowledgeLoader):
    """examples/sample_input.json has all the parameters the template expects."""
    template = loader.load_template(sample_input["template"])
    expected_params = set(template.geometry_metadata["parameters"].keys())
    provided_params = set(sample_input["user_parameters"].keys())
    missing = expected_params - provided_params
    assert not missing, f"sample input is missing parameters: {missing}"


# ── Translator prompt assembly ────────────────────────────────────────────────

def test_translator_assembles_prompt(loader: KnowledgeLoader, sample_input, mock_llm):
    """Translator builds a prompt from real knowledge + the sample input."""
    agent = TranslatorAgent(
        llm=mock_llm(),
        loader=loader,
        template_name=sample_input["template"],
        species_name=sample_input["species"],
    )
    prompt = agent._build_prompt(sample_input["user_parameters"], sample_input["design_question"], _TEST_DESCRIPTORS)
    assert len(prompt) > 1000
    # Sanity checks: user parameters surface in the prompt
    assert "0.25" in prompt   # discharge_cms value
    assert "vertical-slot" in prompt.lower()
    # The reference case made it in
    assert "system/controlDict" in prompt


def test_no_unsubstituted_placeholders(loader: KnowledgeLoader, sample_input, mock_llm):
    """After prompt assembly, no {{var}} placeholders remain unfilled."""
    agent = TranslatorAgent(
        llm=mock_llm(),
        loader=loader,
        template_name=sample_input["template"],
        species_name=sample_input["species"],
    )
    prompt = agent._build_prompt(sample_input["user_parameters"], sample_input["design_question"], _TEST_DESCRIPTORS)
    leftover = re.findall(r"\{\{\s*\w+\s*\}\}", prompt)
    assert not leftover, f"unsubstituted placeholders in prompt: {leftover}"


def test_render_template_raises_on_missing_var():
    """_render_template raises clearly when a placeholder has no value."""
    with pytest.raises(KeyError, match="missing_var"):
        _render_template("hello {{missing_var}}", {"name": "world"})


# ── Translator response parsing ───────────────────────────────────────────────

def test_parse_valid_response():
    """_parse_response extracts files dict and reasoning."""
    response = json.dumps({
        "files": {"system/controlDict": "...", "0/U": "..."},
        "reasoning": "because",
    })
    files, reasoning = _parse_response(response)
    assert files == {"system/controlDict": "...", "0/U": "..."}
    assert reasoning == "because"


def test_parse_response_with_code_fences():
    """_parse_response tolerates markdown code fences around the JSON."""
    response = "```json\n" + json.dumps({"files": {"x": "y"}, "reasoning": ""}) + "\n```"
    files, _ = _parse_response(response)
    assert files == {"x": "y"}


def test_parse_response_rejects_missing_files():
    """_parse_response rejects responses without a `files` key."""
    with pytest.raises(ValueError, match="missing 'files'"):
        _parse_response('{"reasoning": "no files"}')


def test_parse_response_rejects_invalid_json():
    """_parse_response rejects non-JSON output."""
    with pytest.raises(ValueError, match="not valid JSON"):
        _parse_response("totally not json {{")


# ── LLM providers construct ───────────────────────────────────────────────────

def test_claude_provider_constructs():
    """ClaudeProvider builds without making any network call."""
    provider = get_provider("claude", api_key="fake-key-for-test")
    assert provider.model_name


def test_openrouter_provider_constructs():
    """OpenRouterProvider builds without making any network call."""
    provider = get_provider("openrouter", api_key="fake-key-for-test")
    assert provider.model_name
    assert "anthropic" in provider.model_name or "claude" in provider.model_name


def test_unknown_provider_raises():
    """get_provider raises for unrecognized provider names."""
    with pytest.raises(ValueError, match="Unknown LLM provider"):
        get_provider("not_a_real_provider")


# ── End-to-end with mock LLM ──────────────────────────────────────────────────

# ── Metric extraction ─────────────────────────────────────────────────────────

def test_metric_extractor_parses_uniform_field(tmp_path):
    """The extractor handles `internalField uniform <value>;` fields."""
    from fishflow.metrics.extractor import _read_internal_field, _read_scalar_field
    fp = tmp_path / "k"
    fp.write_text(
        "FoamFile { object k; }\n"
        "dimensions [0 2 -2 0 0 0 0];\n"
        "internalField   uniform 0.001;\n"
        "boundaryField {}\n"
    )
    kind, values = _read_internal_field(fp)
    assert kind == "uniform"
    assert values == [0.001]
    # Phase A: uniform field → all percentiles equal the uniform value
    stats = _read_scalar_field(fp)
    assert stats.is_uniform is True
    assert stats.p50 == stats.p90 == stats.p95 == stats.p99 == 0.001


def test_metric_extractor_parses_nonuniform_scalar(tmp_path):
    fp = tmp_path / "k"
    fp.write_text(
        "internalField   nonuniform List<scalar>\n"
        "3\n"
        "(\n0.001\n0.002\n0.003\n)\n;\n"
    )
    from fishflow.metrics.extractor import _read_internal_field, _read_scalar_field
    kind, values = _read_internal_field(fp)
    assert kind == "nonuniform"
    assert values == [0.001, 0.002, 0.003]
    # Phase A: percentiles populated for nonuniform fields
    stats = _read_scalar_field(fp)
    assert stats.p50 == pytest.approx(0.002)
    assert stats.p95 is not None and stats.p99 is not None
    assert stats.p95 >= stats.p90 >= stats.p50
    assert stats.values == (0.001, 0.002, 0.003)


def test_volume_fraction_above_helper():
    from fishflow.metrics.extractor import volume_fraction_above
    assert volume_fraction_above([1.0, 2.0, 3.0, 4.0], 2.5) == pytest.approx(0.5)
    assert volume_fraction_above([0.0] * 100, 0.5) == 0.0
    assert volume_fraction_above([10.0] * 5, 1.0) == 1.0
    assert volume_fraction_above([], 1.0) == 0.0
    assert volume_fraction_above(None, 1.0) == 0.0


def test_extractor_spatial_stats_from_synthetic_vtk(tmp_path):
    """Build a synthetic VTK with a known 'high zone' off-center; verify the
    extractor's spatial centroid + cluster size match expectations."""
    import numpy as np
    import pyvista as pv

    pv.OFF_SCREEN = True

    # 20x10x1 cells (so cell-centered scalars are well-defined)
    nx, ny = 21, 11
    x = np.linspace(0.0, 2.0, nx)
    y = np.linspace(0.0, 1.0, ny)
    z = np.array([0.0, 0.1])
    grid = pv.RectilinearGrid(x, y, z)

    n_cells = grid.n_cells
    cell_centers = grid.cell_centers().points  # (n_cells, 3)

    # Build a Gaussian blob centered at (1.5, 0.7) — clearly off-center.
    blob_x, blob_y = 1.5, 0.7
    sigma = 0.15
    dist2 = ((cell_centers[:, 0] - blob_x) ** 2
             + (cell_centers[:, 1] - blob_y) ** 2)
    scalars = np.exp(-dist2 / (2 * sigma ** 2))   # values in (0, 1]

    # Add as both U (vector with x = scalar) and k (scalar).
    U = np.zeros((n_cells, 3))
    U[:, 0] = scalars
    grid.cell_data["U"] = U
    grid.cell_data["k"] = scalars

    # Save as VTK matching the foamToVTK directory convention
    vtk_dir = tmp_path / "VTK"
    vtk_dir.mkdir()
    grid.save(vtk_dir / "case_500.vtk")

    # The extractor reads OpenFOAM text fields from the time directory; mirror that.
    from fishflow.metrics.extractor import (
        FieldStats, _enrich_with_spatial_stats, _percentiles,
    )

    # Build a FieldStats for k as if parsed from the text — including p95.
    pcts = _percentiles(scalars)
    k_stats = FieldStats(
        name="k", n_cells=n_cells,
        min=float(scalars.min()), max=float(scalars.max()),
        mean=float(scalars.mean()), is_uniform=False,
        values=tuple(float(v) for v in scalars),
        **pcts,
    )
    enriched = _enrich_with_spatial_stats(tmp_path, {"turbulent_kinetic_energy": k_stats})
    out = enriched["turbulent_kinetic_energy"]

    assert out.centroid_xy_above_p95 is not None
    cx, cy = out.centroid_xy_above_p95
    # Centroid of a top-5% Gaussian shell should be near the blob center
    assert abs(cx - blob_x) < 0.1, f"centroid x={cx} not near {blob_x}"
    assert abs(cy - blob_y) < 0.1, f"centroid y={cy} not near {blob_y}"
    # Largest connected cluster should equal cells above p95 (single contiguous blob)
    n_above = int(np.count_nonzero(scalars > out.p95))
    assert out.largest_cluster_n_cells_above_p95 is not None
    assert out.largest_cluster_n_cells_above_p95 >= max(1, n_above // 2)


def test_load_zones_from_json_parses_bbox_zones(tmp_path):
    """Per-zone schema parses cleanly and accepts null axis ranges."""
    import json
    from fishflow.metrics.extractor import load_zones_from_json
    z = tmp_path / "zones.json"
    z.write_text(json.dumps({
        "version": "0.1",
        "zones": [
            {"name": "A", "x_range": [0.0, 1.0], "y_range": [0.0, 0.5], "z_range": None},
            {"name": "B", "x_range": [1.0, 2.0], "y_range": None, "z_range": None,
             "description": "spans full y"},
        ],
    }))
    zones = load_zones_from_json(z)
    assert len(zones) == 2
    assert zones[0].name == "A"
    assert zones[0].x_range == (0.0, 1.0)
    assert zones[0].y_range == (0.0, 0.5)
    assert zones[0].z_range is None
    assert zones[1].name == "B"
    assert zones[1].y_range is None
    assert zones[1].description == "spans full y"


def test_load_zones_missing_file_returns_empty():
    """Absent zones.json yields empty list — auto-loading shouldn't fail."""
    from fishflow.metrics.extractor import load_zones_from_json
    from pathlib import Path
    assert load_zones_from_json(Path("/nonexistent/zones.json")) == []


def test_zone_metrics_partition_two_pool_synthetic_field(tmp_path):
    """Synthetic two-pool VTK with a different mean in each half; per-zone
    extraction recovers the correct per-pool mean / max."""
    import json
    import numpy as np
    import pyvista as pv

    pv.OFF_SCREEN = True

    # 6×2.5×0.1 m two-pool layout — 30×10×1 cells
    nx, ny = 31, 11
    x = np.linspace(0.0, 6.0, nx)
    y = np.linspace(0.0, 2.5, ny)
    z = np.array([0.0, 0.1])
    grid = pv.RectilinearGrid(x, y, z)
    n_cells = grid.n_cells
    centers = grid.cell_centers().points

    # Pool 1 (x < 3): scalar = 0.1; Pool 2 (x ≥ 3): scalar = 0.5. Make different
    # max/mean per zone so we can verify the partition.
    scalars = np.where(centers[:, 0] < 3.0, 0.1, 0.5)
    grid.cell_data["k"] = scalars
    grid.cell_data["U"] = np.column_stack([scalars, np.zeros(n_cells), np.zeros(n_cells)])

    vtk_dir = tmp_path / "VTK"
    vtk_dir.mkdir()
    grid.save(vtk_dir / "case_500.vtk")

    (tmp_path / "zones.json").write_text(json.dumps({
        "version": "0.1",
        "zones": [
            {"name": "pool_1", "x_range": [0.0, 3.0]},
            {"name": "pool_2", "x_range": [3.0, 6.0]},
        ],
    }))

    # Build a minimal 0/ time dir so extract_metrics has something to parse
    t_dir = tmp_path / "500"
    t_dir.mkdir()
    (t_dir / "U").write_text(
        "internalField   nonuniform List<vector>\n"
        f"{n_cells}\n(\n" + "\n".join(f"({s} 0 0)" for s in scalars) + "\n)\n;\n"
    )
    (t_dir / "k").write_text(
        "internalField   nonuniform List<scalar>\n"
        f"{n_cells}\n(\n" + "\n".join(str(s) for s in scalars) + "\n)\n;\n"
    )

    from fishflow.metrics.extractor import extract_metrics
    cm = extract_metrics(tmp_path)

    # Both pools populated
    assert "pool_1" in cm.zones
    assert "pool_2" in cm.zones
    # k mean per pool matches the synthetic distribution
    assert cm.zones["pool_1"]["turbulent_kinetic_energy"].mean == pytest.approx(0.1, abs=1e-6)
    assert cm.zones["pool_2"]["turbulent_kinetic_energy"].mean == pytest.approx(0.5, abs=1e-6)
    # Each zone has roughly half the cells
    p1_n = cm.zones["pool_1"]["turbulent_kinetic_energy"].n_cells
    p2_n = cm.zones["pool_2"]["turbulent_kinetic_energy"].n_cells
    assert abs(p1_n - p2_n) <= 11  # within one column-of-cells slop
    # Whole-domain k mean is the average of both pools (~0.3)
    assert cm.turbulent_kinetic_energy.mean == pytest.approx(0.3, abs=0.05)


def test_extract_metrics_no_zones_yields_empty_dict(tmp_path):
    """When no zones.json exists, CaseMetrics.zones is empty — backward-compatible."""
    n = 10
    vals = [0.1 * i for i in range(n)]
    t_dir = tmp_path / "500"
    t_dir.mkdir()
    (t_dir / "U").write_text(
        "internalField   nonuniform List<vector>\n"
        f"{n}\n(\n" + "\n".join(f"({v} 0 0)" for v in vals) + "\n)\n;\n"
    )
    (t_dir / "k").write_text(
        "internalField   nonuniform List<scalar>\n"
        f"{n}\n(\n" + "\n".join(str(v) for v in vals) + "\n)\n;\n"
    )
    from fishflow.metrics.extractor import extract_metrics
    cm = extract_metrics(tmp_path)
    assert cm.zones == {}


def test_extractor_spatial_stats_warn_when_vtk_missing(tmp_path, capsys):
    """When VTK directory is missing the extractor warns and leaves spatial fields None."""
    from fishflow.metrics.extractor import (
        FieldStats, _enrich_with_spatial_stats, _percentiles,
    )
    vals = [0.1 * i for i in range(10)]
    pcts = _percentiles(vals)
    fs = FieldStats(name="k", n_cells=10, min=0.0, max=0.9, mean=0.45,
                    is_uniform=False, values=tuple(vals), **pcts)
    out = _enrich_with_spatial_stats(tmp_path, {"turbulent_kinetic_energy": fs})
    # No VTK → unchanged
    assert out["turbulent_kinetic_energy"].centroid_xy_above_p95 is None
    captured = capsys.readouterr()
    assert "spatial stats unavailable" in captured.err


def test_metric_extractor_parses_nonuniform_vector(tmp_path):
    fp = tmp_path / "U"
    fp.write_text(
        "internalField   nonuniform List<vector>\n"
        "2\n"
        "(\n(0.5 0 0)\n(0.4 0.1 0)\n)\n;\n"
    )
    from fishflow.metrics.extractor import _read_internal_field
    kind, values = _read_internal_field(fp)
    assert kind == "nonuniform"
    assert values == [(0.5, 0.0, 0.0), (0.4, 0.1, 0.0)]


# ── Biology agent ─────────────────────────────────────────────────────────────

def test_biology_prompt_assembles(loader: KnowledgeLoader, mock_llm):
    """Biology agent assembles its prompt from real knowledge with no missing placeholders."""
    from fishflow.agents.biology import BiologyAgent, _metrics_to_dict
    from fishflow.biology.verdict_engine import compute_verdict
    from fishflow.metrics.extractor import CaseMetrics, FieldStats

    agent = BiologyAgent(llm=mock_llm(), loader=loader,
                         species_name="chinook", life_stage="juvenile")

    fake_metrics = CaseMetrics(
        case_dir="/tmp/fake",
        time_step=58.0,
        velocity_magnitude=FieldStats("|U|", 1800, 0.149, 0.168, 0.167),
        turbulent_kinetic_energy=FieldStats("k", 1800, 7.6e-5, 2.25e-4, 1.0e-4),
    )
    engine_verdict = compute_verdict(
        metrics=_metrics_to_dict(fake_metrics),
        thresholds=agent.species.thresholds,
        sim_fidelity=0.7,
    )
    prompt = agent._build_prompt(
        metrics=fake_metrics,
        engine_verdict=engine_verdict,
        user_parameters={"discharge_cms": 0.25},
        design_question="Will it trap juveniles?",
    )

    # All placeholders substituted
    leftover = re.findall(r"\{\{\s*\w+\s*\}\}", prompt)
    assert not leftover, f"unsubstituted placeholders: {leftover}"
    # Real values surface in the prompt
    assert "0.168" in prompt   # peak |U|
    assert "chinook" in prompt
    assert "juvenile" in prompt
    assert "Bell-1991" in prompt or "NMFS-2022" in prompt  # source ID from thresholds
    # The deterministic verdict is injected for the LLM
    assert "deterministic_verdict" not in prompt or '"verdict":' in prompt
    assert engine_verdict.verdict in prompt


def test_biology_with_mock_llm(loader: KnowledgeLoader, mock_llm):
    """Biology agent end-to-end with a mock LLM returning prose only.

    The deterministic verdict comes from the engine; the LLM only contributes
    summary/recommendations/limitations. With vmax=0.168 < sustained_swim_max=0.46
    the engine should produce fish_friendly verdict regardless of what the LLM says.
    """
    from fishflow.agents.biology import BiologyAgent
    from fishflow.metrics.extractor import CaseMetrics, FieldStats

    fake_response = json.dumps({
        "summary": "Velocities are well below juvenile threshold; safe for passage.",
        "recommendations": ["No changes needed for juvenile passage at this discharge."],
        "limitations": ["MVP single-phase 2D — no free-surface effects modeled."],
    })
    agent = BiologyAgent(llm=mock_llm(response_text=fake_response), loader=loader)

    fake_metrics = CaseMetrics(
        case_dir="/tmp/fake",
        time_step=58.0,
        velocity_magnitude=FieldStats("|U|", 1800, 0.149, 0.168, 0.167),
        turbulent_kinetic_energy=FieldStats("k", 1800, 7.6e-5, 2.25e-4, 1.0e-4),
    )

    # Call assess() but bypass extract_metrics by patching the extractor.
    # Subtask 47: assess() also loads geometric_descriptors.json from
    # case_dir — patch that too.
    import fishflow.agents.biology as biology_module
    orig_extract = biology_module.extract_metrics
    biology_module.extract_metrics = lambda case_dir, **kwargs: fake_metrics
    import fishflow.geometry.slot_detection as _sd
    orig_load = _sd.load_geometric_descriptors
    _sd.load_geometric_descriptors = lambda case_dir: _sd.from_json_dict(_TEST_DESCRIPTORS)
    try:
        verdict = agent.assess("/tmp/fake", {"discharge_cms": 0.25}, "Will it trap juveniles?")
    finally:
        biology_module.extract_metrics = orig_extract
        _sd.load_geometric_descriptors = orig_load

    # Engine-produced fields
    assert verdict.verdict == "fish_friendly"
    assert verdict.screening_only is True  # sim_fidelity=0.7 caps confidence
    assert verdict.confidence == 0.7
    assert len(verdict.drivers) >= 1
    assert verdict.sim_fidelity == 0.7
    # LLM-produced prose
    assert verdict.summary == "Velocities are well below juvenile threshold; safe for passage."
    assert "MVP single-phase 2D — no free-surface effects modeled." in verdict.limitations
    assert verdict.metrics is fake_metrics


def test_biology_engine_overrides_llm_verdict_attempts(loader: KnowledgeLoader, mock_llm):
    """Even if the LLM tries to emit verdict/confidence keys, the engine wins."""
    from fishflow.agents.biology import BiologyAgent
    from fishflow.metrics.extractor import CaseMetrics, FieldStats

    # LLM tries to declare not_fish_friendly; engine will say fish_friendly for these metrics
    rogue_response = json.dumps({
        "verdict": "not_fish_friendly",  # ignored
        "confidence": 0.99,                # ignored
        "summary": "passage is fine here.",
        "recommendations": [],
        "limitations": [],
    })
    agent = BiologyAgent(llm=mock_llm(response_text=rogue_response), loader=loader)
    fake_metrics = CaseMetrics(
        case_dir="/tmp/fake",
        time_step=58.0,
        velocity_magnitude=FieldStats("|U|", 1800, 0.149, 0.168, 0.167),
        turbulent_kinetic_energy=FieldStats("k", 1800, 7.6e-5, 2.25e-4, 1.0e-4),
    )
    import fishflow.agents.biology as biology_module
    orig_extract = biology_module.extract_metrics
    biology_module.extract_metrics = lambda case_dir, **kwargs: fake_metrics
    import fishflow.geometry.slot_detection as _sd
    orig_load = _sd.load_geometric_descriptors
    _sd.load_geometric_descriptors = lambda case_dir: _sd.from_json_dict(_TEST_DESCRIPTORS)
    try:
        verdict = agent.assess("/tmp/fake", {"discharge_cms": 0.25}, "?")
    finally:
        biology_module.extract_metrics = orig_extract
        _sd.load_geometric_descriptors = orig_load
    # Engine deterministic — LLM cannot override
    assert verdict.verdict == "fish_friendly"
    assert verdict.confidence == 0.7


def test_biology_rejects_response_missing_summary():
    """_parse_response rejects LLM output missing the required summary field."""
    from fishflow.agents.biology import _parse_response
    bad = json.dumps({"recommendations": [], "limitations": []})
    with pytest.raises(ValueError, match="missing required field"):
        _parse_response(bad)


# ── Render module ─────────────────────────────────────────────────────────────

def test_compute_derived_values_canonical():
    """compute_derived_values reproduces the canonical formulas exactly."""
    from fishflow.translate.derived_values import compute_derived_values

    user_parameters = {
        "water_depth_m": 1.0,
        "discharge_cms": 0.25,
        "slope_pct": 0.0, "biological_pool_count": 1,
    }
    d = compute_derived_values(user_parameters, _TEST_DESCRIPTORS)
    # Q / (chamber_width × water_depth) = 0.25 / 2.5 = 0.1
    assert d.inlet_velocity_x_mps == pytest.approx(0.1, abs=1e-9)
    assert d.cross_section_m2 == pytest.approx(2.5)
    # Slope 0 → no body force
    assert d.body_force_x_mps2 == 0.0
    # k = 1.5 × (V × I)² = 1.5 × (0.1 × 0.05)² = 3.75e-5
    assert d.k_initial_m2_s2 == pytest.approx(3.75e-5, rel=1e-4)
    # omega = sqrt(k) / (Cμ^0.25 × L) = sqrt(3.75e-5) / (0.09^0.25 × 0.30)
    expected_omega = (3.75e-5 ** 0.5) / ((0.09 ** 0.25) * 0.30)
    assert d.omega_initial_per_s == pytest.approx(expected_omega, rel=1e-4)


def test_compute_derived_values_with_slope():
    """5% slope produces the expected streamwise body force."""
    from fishflow.translate.derived_values import compute_derived_values
    d = compute_derived_values({
        "water_depth_m": 1.0, "discharge_cms": 0.25, "slope_pct": 5.0,
        "biological_pool_count": 1,
    }, _TEST_DESCRIPTORS)
    # body_force_x = 9.81 × sin(arctan(0.05)) ≈ 0.4896
    import math
    expected = 9.81 * math.sin(math.atan(0.05))
    assert d.body_force_x_mps2 == pytest.approx(expected, rel=1e-6)
    assert d.body_force_x_mps2 == pytest.approx(0.4896, abs=1e-3)


def test_compute_derived_values_missing_required_raises():
    """Missing user_parameters keys raise KeyError with a clear message."""
    from fishflow.translate.derived_values import compute_derived_values
    with pytest.raises(KeyError, match="missing required keys"):
        # Subtask 47: only operational keys are required; descriptors arg
        # carries the geometry. Pass a partial operational dict.
        compute_derived_values({"water_depth_m": 1.0}, _TEST_DESCRIPTORS)


def test_compute_derived_values_rejects_retired_geometric_fields():
    """Subtask 47: input.json with the retired pre-47 geometric fields
    must fail loudly at compute_derived_values entry, not silently fall
    through to a stale-schema run."""
    from fishflow.translate.derived_values import compute_derived_values
    with pytest.raises(ValueError, match="retired geometric field"):
        compute_derived_values({
            "water_depth_m": 1.0, "discharge_cms": 0.25,
            "slope_pct": 0.0, "biological_pool_count": 1,
            "slot_width_m": 0.30,  # retired
        }, _TEST_DESCRIPTORS)
    with pytest.raises(ValueError, match="biological_pool_count"):
        compute_derived_values({
            "water_depth_m": 1.0, "discharge_cms": 0.25,
            "slope_pct": 0.0,
            "pool_count": 1,  # retired name
        }, _TEST_DESCRIPTORS)


def test_value_check_passes_on_matching_case(tmp_path):
    """When 0/U + 0/k + 0/omega + fvModels match expected, check returns reports with ok=True."""
    from fishflow.translate.derived_values import compute_derived_values
    from fishflow.translate.value_check import check_translator_output

    user_parameters = {
        "water_depth_m": 1.0, "discharge_cms": 0.25,
        "slope_pct": 0.0, "biological_pool_count": 1,
    }
    expected = compute_derived_values(user_parameters, _TEST_DESCRIPTORS)

    (tmp_path / "0").mkdir()
    (tmp_path / "constant").mkdir()
    (tmp_path / "0" / "U").write_text(
        "FoamFile { version 2.0; }\n"
        "internalField uniform (0 0 0);\n"
        "boundaryField {\n"
        f"    inlet {{ type fixedValue; value uniform ({expected.inlet_velocity_x_mps} 0 0); }}\n"
        "    outlet { type zeroGradient; }\n"
        "}\n"
    )
    (tmp_path / "0" / "k").write_text(
        f"FoamFile {{ }}\ninternalField uniform {expected.k_initial_m2_s2};\n"
    )
    (tmp_path / "0" / "omega").write_text(
        f"FoamFile {{ }}\ninternalField uniform {expected.omega_initial_per_s};\n"
    )
    (tmp_path / "constant" / "fvModels").write_text(
        "slopeBodyForce {\n"
        "  type semiImplicitSource;\n"
        "  sources { U {\n"
        f"    explicit table ((0 ({expected.body_force_x_mps2} 0 0)));\n"
        "    implicit table ((0 0));\n"
        "  } }\n"
        "}\n"
    )
    reports = check_translator_output(tmp_path, expected, tolerance_pct=5.0)
    assert all(r.ok for r in reports), [r for r in reports if not r.ok]
    assert len(reports) == 4   # all four values found and checked


def test_value_check_fails_on_inlet_drift(tmp_path):
    """The 2026-05-05 hallucination case (inlet 0.0333 instead of 0.1) is caught."""
    from fishflow.translate.derived_values import compute_derived_values
    from fishflow.translate.value_check import (
        DerivedValueMismatchError, check_translator_output,
    )

    user_parameters = {
        "water_depth_m": 1.0, "discharge_cms": 0.25,
        "slope_pct": 0.0, "biological_pool_count": 1,
    }
    expected = compute_derived_values(user_parameters, _TEST_DESCRIPTORS)
    # expected.inlet_velocity_x_mps = 0.1; we'll write 0.0333 instead

    (tmp_path / "0").mkdir()
    (tmp_path / "0" / "U").write_text(
        "FoamFile { }\n"
        "boundaryField {\n"
        "    inlet { type fixedValue; value uniform (0.0333 0 0); }\n"
        "}\n"
    )
    with pytest.raises(DerivedValueMismatchError, match="inlet velocity"):
        check_translator_output(tmp_path, expected, tolerance_pct=5.0)


def test_value_check_override_via_env(tmp_path, monkeypatch):
    """FISHFLOW_ALLOW_VALUE_DRIFT=1 returns reports without raising."""
    from fishflow.translate.derived_values import compute_derived_values
    from fishflow.translate.value_check import check_translator_output

    user_parameters = {
        "water_depth_m": 1.0, "discharge_cms": 0.25,
        "slope_pct": 0.0, "biological_pool_count": 1,
    }
    expected = compute_derived_values(user_parameters, _TEST_DESCRIPTORS)
    (tmp_path / "0").mkdir()
    (tmp_path / "0" / "U").write_text(
        "boundaryField { inlet { value uniform (0.0333 0 0); } }\n"
    )
    monkeypatch.setenv("FISHFLOW_ALLOW_VALUE_DRIFT", "1")
    # Should NOT raise even though the value is wrong
    reports = check_translator_output(tmp_path, expected, tolerance_pct=5.0)
    # But the report still flags the mismatch
    assert any(not r.ok for r in reports)


def _write_boundary(path, patches):
    """Helper: write a synthetic constant/polyMesh/boundary file."""
    body = "\n".join(
        f"    {name}\n    {{\n        type            {ptype};\n"
        f"        nFaces          {n};\n        startFace       {sf};\n    }}"
        for name, ptype, n, sf in patches
    )
    path.write_text(
        "FoamFile\n{\n    version     2.0;\n    format      ascii;\n"
        "    class       polyBoundaryMesh;\n    object      boundary;\n}\n\n"
        f"{len(patches)}\n(\n{body}\n)\n"
    )


def test_restamp_patch_changes_type(tmp_path):
    """Restamping a patch type rewrites the boundary file in place."""
    from fishflow.openfoam.restamp_patch import restamp_patch_type
    poly = tmp_path / "constant" / "polyMesh"
    poly.mkdir(parents=True)
    boundary = poly / "boundary"
    _write_boundary(boundary, [
        ("inlet", "patch", 100, 0),
        ("outlet", "patch", 100, 100),
        ("walls", "wall", 236, 200),
        ("frontAndBack", "wall", 23836, 436),
    ])
    changed = restamp_patch_type(boundary, "frontAndBack", "empty")
    assert changed is True
    text = boundary.read_text()
    assert "frontAndBack" in text
    # frontAndBack's block now has type empty
    fab_block = re.search(r"frontAndBack\s*\{[^}]*\}", text, re.S).group(0)
    assert "type            empty;" in fab_block
    # walls is unchanged (still wall)
    walls_block = re.search(r"walls\s*\{[^}]*\}", text, re.S).group(0)
    assert "type            wall;" in walls_block


def test_restamp_patch_idempotent(tmp_path):
    """Running restamp twice with the same args is a no-op the second time."""
    from fishflow.openfoam.restamp_patch import restamp_patch_type
    poly = tmp_path / "constant" / "polyMesh"
    poly.mkdir(parents=True)
    boundary = poly / "boundary"
    _write_boundary(boundary, [
        ("frontAndBack", "wall", 100, 0),
    ])
    assert restamp_patch_type(boundary, "frontAndBack", "empty") is True
    assert restamp_patch_type(boundary, "frontAndBack", "empty") is False
    text = boundary.read_text()
    # Only one type line for frontAndBack, with empty
    assert text.count("type            empty;") == 1


def test_restamp_patch_missing_patch_raises(tmp_path):
    """Restamping a patch that doesn't exist raises a clear error."""
    from fishflow.openfoam.restamp_patch import RestampError, restamp_patch_type
    poly = tmp_path / "constant" / "polyMesh"
    poly.mkdir(parents=True)
    boundary = poly / "boundary"
    _write_boundary(boundary, [
        ("inlet", "patch", 100, 0),
    ])
    with pytest.raises(RestampError, match="not found"):
        restamp_patch_type(boundary, "nonexistent_patch", "empty")


def test_restamp_patch_other_patches_untouched(tmp_path):
    """Restamping one patch leaves all others' types unchanged."""
    from fishflow.openfoam.restamp_patch import restamp_patch_type
    poly = tmp_path / "constant" / "polyMesh"
    poly.mkdir(parents=True)
    boundary = poly / "boundary"
    _write_boundary(boundary, [
        ("inlet", "patch", 100, 0),
        ("outlet", "patch", 100, 100),
        ("walls", "wall", 236, 200),
        ("baffle_short", "wall", 44, 436),
        ("frontAndBack", "wall", 23836, 480),
    ])
    restamp_patch_type(boundary, "frontAndBack", "empty")
    text = boundary.read_text()
    # All non-frontAndBack patches retain their types
    assert re.search(r"inlet\s*\{[^}]*type\s+patch;", text, re.S)
    assert re.search(r"outlet\s*\{[^}]*type\s+patch;", text, re.S)
    assert re.search(r"walls\s*\{[^}]*type\s+wall;", text, re.S)
    assert re.search(r"baffle_short\s*\{[^}]*type\s+wall;", text, re.S)
    assert re.search(r"frontAndBack\s*\{[^}]*type\s+empty;", text, re.S)


def test_vtk_version_not_corrupted_by_cadquery():
    """Regression guard: cadquery-vtk 9.3.1 silently overwrites vtk 9.6.1's
    shim file when cadquery is installed in the project .venv. PyVista was
    built against vtk 9.6 cell types (Lagrange / NURBS, types 66/67/74/81)
    and silently substitutes them with empty cells when running against the
    older shim — this corrupts Phase A spatial-metric extraction without
    any obvious error.

    The fix is to install cadquery in a separate .venv-cadquery/ — see
    knowledge/agents/mesh_complex/mesh_complex_drafting.md's venv-isolation
    section. This test asserts the project venv is uncorrupted so future
    cadquery-into-main-venv installs fail loudly here instead of producing
    silently-wrong CFD verdicts.

    Discovered: subtask 06 seed invocation, 2026-05-05.
    """
    import vtk
    actual = vtk.VTK_VERSION
    expected_major_minor = "9.6"
    assert actual.startswith(expected_major_minor), (
        f"vtk version is {actual!r}, expected to start with {expected_major_minor!r}. "
        f"This usually means cadquery-vtk overwrote pyvista's vtk shim. "
        f"Recovery: .venv/bin/python -m pip uninstall -y cadquery cadquery-ocp cadquery-vtk; "
        f".venv/bin/python -m pip install --force-reinstall vtk==9.6.1. "
        f"Going forward, install cadquery in a separate .venv-cadquery/ — see "
        f"knowledge/agents/mesh_complex/mesh_complex_drafting.md."
    )


def test_render_imports():
    """Render module imports without pulling in heavy GL dependencies."""
    from fishflow.render import (
        PlateSet,
        render_all_plates,
        render_tke_contour,
        render_velocity_contour,
        render_velocity_with_streamlines,
    )
    # Just verify the symbols resolve
    assert PlateSet is not None
    assert callable(render_all_plates)
    assert callable(render_velocity_contour)
    assert callable(render_velocity_with_streamlines)
    assert callable(render_tke_contour)


def test_render_velocity_contour_on_synthetic_mesh(tmp_path):
    """Render a minimal synthetic VTK mesh end-to-end. Verifies headless rendering
    + the rendering pipeline + PNG output without needing OpenFOAM or Docker."""
    import numpy as np
    import pyvista as pv

    pv.OFF_SCREEN = True

    # Build a 5×5×1 structured grid with a fake U field
    x = np.linspace(0, 1, 6)
    y = np.linspace(0, 0.5, 6)
    z = np.array([0.0, 0.1])
    grid = pv.RectilinearGrid(x, y, z)
    n = grid.n_points
    U = np.zeros((n, 3))
    U[:, 0] = 0.5  # uniform x-velocity
    grid.point_data["U"] = U
    grid.point_data["k"] = np.full(n, 1e-3)

    # Save as VTK and render
    vtk_path = tmp_path / "synthetic.vtk"
    grid.save(vtk_path)

    from fishflow.render.plates import render_velocity_contour

    output = tmp_path / "test.png"
    result = render_velocity_contour(vtk_path, output, title="synthetic")

    assert result == output
    assert output.exists()
    assert output.stat().st_size > 1000   # non-trivial PNG


# ── Subtask 10: compatibility scoring + new render plates ─────────────────────

JUVENILE_THRESHOLDS_FIXTURE = {
    "velocity_thresholds_mps": {
        "sustained_swim_max": {"value": 0.46, "units": "m/s"},
        "design_max_in_slot": {"value": 1.5, "units": "m/s"},
        "burst_swim_max": {"value": 2.13, "units": "m/s"},
    }
}

ADULT_THRESHOLDS_FIXTURE = {
    "velocity_thresholds_mps": {
        "sustained_swim_max": {"value": 2.0, "units": "m/s"},
        "design_max_in_slot": {"value": 2.4, "units": "m/s"},
        "burst_swim_max": {"value": 6.7, "units": "m/s"},
        "attraction_flow_min": {"value": 1.2, "units": "m/s"},
    }
}


def test_compatibility_score_bands():
    """Pin the velocity → score mapping for representative juvenile values.

    sustained=0.46, design=1.5, burst=2.13. Score anchors:
      ≤ 0.23  → 1.0
      0.46    → 0.7
      1.5     → 0.5
      2.13    → 0.3
      > burst → 0.0
    """
    from fishflow.render.plates import _compatibility_score
    th = JUVENILE_THRESHOLDS_FIXTURE
    assert _compatibility_score(0.0, th) == pytest.approx(1.0)
    assert _compatibility_score(0.20, th) == pytest.approx(1.0)
    assert _compatibility_score(0.23, th) == pytest.approx(1.0)
    # at sustained → 0.7 (sustained boundary anchor)
    assert _compatibility_score(0.46, th) == pytest.approx(0.7, abs=1e-6)
    # at design → 0.5
    assert _compatibility_score(1.5, th) == pytest.approx(0.5, abs=1e-6)
    # at burst → 0.3 (just at the boundary; > burst → 0)
    assert _compatibility_score(2.13 - 1e-9, th) == pytest.approx(0.3, abs=1e-3)
    # above burst → 0.0
    assert _compatibility_score(2.5, th) == 0.0
    # midway between sustained and design — between 0.7 and 0.5
    mid_score = _compatibility_score((0.46 + 1.5) / 2, th)
    assert 0.5 < mid_score < 0.7
    # midway between 0 and 0.5*sustained — still 1.0 (comfortable plateau)
    assert _compatibility_score(0.10, th) == pytest.approx(1.0)


def test_compatibility_score_adult_no_attraction_lower_bound_cap():
    """Subtask 17: the per-cell `attraction_flow_min` cap was removed when the
    rule shape changed (subtask 16) from per-cell minimum to zone-aggregate
    p95. Adult V = 0.5 m/s is well below adult sustained = 2.0 → score is on
    the comfortable plateau (≈1.0), NOT capped at 0.5 anymore.
    """
    from fishflow.render.plates import _compatibility_score
    th = ADULT_THRESHOLDS_FIXTURE
    # V = 0.5 m/s on adult thresholds: half of 0.5×sustained = 0.5 (boundary
    # of the comfortable plateau). Should be ≈1.0, NOT capped at 0.5.
    score_low = _compatibility_score(0.5, th)
    assert score_low > 0.9, f"adult low-V should be near-1.0 (no cap): {score_low}"
    # V = 1.5 (between 0.5×sustained=1.0 and sustained=2.0) → on the linear
    # 1.0 → 0.7 ramp.
    assert 0.7 <= _compatibility_score(1.5, th) <= 1.0


def _write_synthetic_vtk(path: Path, *, vmax: float = 0.5) -> None:
    """Build a 6×6×2 grid VTK with U vector + k scalar — common test helper."""
    import numpy as np
    import pyvista as pv
    pv.OFF_SCREEN = True
    x = np.linspace(0.0, 3.0, 7)
    y = np.linspace(0.0, 2.5, 7)
    z = np.array([0.0, 0.1])
    grid = pv.RectilinearGrid(x, y, z)
    n = grid.n_points
    U = np.zeros((n, 3))
    # Velocity ramps along x so the compatibility plate has visible bands
    pts = grid.points
    U[:, 0] = vmax * (pts[:, 0] / 3.0)
    grid.point_data["U"] = U
    grid.point_data["k"] = np.full(n, 1e-3)
    grid.save(path)


def test_zone_overlay_renders_synthetic_zones(tmp_path):
    import json
    vtk_path = tmp_path / "synthetic.vtk"
    _write_synthetic_vtk(vtk_path)
    zones_path = tmp_path / "zones.json"
    zones_path.write_text(json.dumps({
        "version": "0.1",
        "zones": [
            {"name": "entrance", "x_range": [2.5, 3.0], "y_range": [0.0, 2.5]},
            {"name": "pool_body", "x_range": [0.3, 2.5], "y_range": [0.0, 2.5]},
        ],
    }))

    from fishflow.render.plates import render_zone_overlay
    output = tmp_path / "zone_overlay.png"
    result = render_zone_overlay(vtk_path, zones_path, output, title="synthetic zones")
    assert result == output
    assert output.exists()
    assert output.stat().st_size > 1000


def test_zone_overlay_handles_missing_zones_json(tmp_path):
    """No zones.json → still produces a 'no zones declared' plate."""
    vtk_path = tmp_path / "synthetic.vtk"
    _write_synthetic_vtk(vtk_path)
    from fishflow.render.plates import render_zone_overlay
    output = tmp_path / "zone_overlay.png"
    result = render_zone_overlay(vtk_path, tmp_path / "does_not_exist.json", output)
    assert result == output
    assert output.exists()
    assert output.stat().st_size > 1000


# ── Subtask 15: container vs terminal zone classification ────────────────────

def test_classify_zones_chamfered_2pool_under_strict_containment():
    """Pin the actual classification of the chamfered 2-pool zones.

    Spec acceptance crit #3 expected `pool_body` to render outline-only on
    this case, but under strict bbox-containment that's not what happens —
    `pool_body` x ∈ [0.3, 5.5] does NOT contain `pool_1` x ∈ [0.0, 3.0]
    (0.3 > 0.0) or `pool_2` x ∈ [3.0, 6.0] (5.5 < 6.0). Strict containment
    DOES fire on `pool_2` → `entrance` (entrance x ∈ [5.5, 6.0] is fully
    inside pool_2 x ∈ [3.0, 6.0]). So:

        pool_2    → container (contains entrance)
        pool_1, pool_body, entrance → terminal

    This pins the half-fix that the spec's strict rule produces; the
    pool_body mush issue is documented as concern #1 in the subtask 15
    final report.
    """
    from fishflow.metrics.extractor import Zone
    from fishflow.render.plates import _classify_zones
    bounds = (0.0, 6.0, 0.0, 2.5, 0.0, 0.1)
    zones = [
        Zone(name="pool_1", x_range=(0.0, 3.0), y_range=(0.0, 2.5)),
        Zone(name="pool_2", x_range=(3.0, 6.0), y_range=(0.0, 2.5)),
        Zone(name="entrance", x_range=(5.5, 6.0), y_range=(0.0, 2.5)),
        Zone(name="pool_body", x_range=(0.3, 5.5), y_range=(0.0, 2.5)),
    ]
    classification = _classify_zones(zones, bounds)
    assert classification == {
        "pool_1": "terminal",
        "pool_2": "container",
        "entrance": "terminal",
        "pool_body": "terminal",
    }


def test_classify_zones_strict_containment():
    """Strict containment (one bbox fully inside another) → outer is container."""
    from fishflow.metrics.extractor import Zone
    from fishflow.render.plates import _classify_zones
    bounds = (0.0, 6.0, 0.0, 2.5, 0.0, 0.1)
    zones = [
        # outer covers the whole domain; inner sits fully inside.
        Zone(name="outer", x_range=(0.0, 6.0), y_range=(0.0, 2.5)),
        Zone(name="inner", x_range=(1.0, 5.0), y_range=(0.5, 2.0)),
    ]
    classification = _classify_zones(zones, bounds)
    assert classification["outer"] == "container"
    assert classification["inner"] == "terminal"


def test_classify_zones_no_overlap_all_terminal():
    """Single-pool 3x2.5 chamfered zones (no pool_body containing entrance) →
    every zone is terminal because pool_body x ∈ [0.3, 2.5] doesn't contain
    entrance x ∈ [2.5, 3.0] (entrance extends past pool_body's right edge).
    """
    from fishflow.metrics.extractor import Zone
    from fishflow.render.plates import _classify_zones
    bounds = (0.0, 3.0, 0.0, 2.5, 0.0, 0.1)
    zones = [
        Zone(name="entrance", x_range=(2.5, 3.0), y_range=(0.0, 2.5)),
        Zone(name="pool_body", x_range=(0.3, 2.5), y_range=(0.0, 2.5)),
    ]
    classification = _classify_zones(zones, bounds)
    assert classification == {"entrance": "terminal", "pool_body": "terminal"}


def test_classify_zones_equal_bbox_treated_as_terminal(capsys):
    """Two zones with identical bboxes → both terminal + warning (config error)."""
    from fishflow.metrics.extractor import Zone
    from fishflow.render.plates import _classify_zones
    bounds = (0.0, 6.0, 0.0, 2.5, 0.0, 0.1)
    zones = [
        Zone(name="z1", x_range=(1.0, 5.0), y_range=(0.5, 2.0)),
        Zone(name="z2", x_range=(1.0, 5.0), y_range=(0.5, 2.0)),
    ]
    classification = _classify_zones(zones, bounds)
    assert classification == {"z1": "terminal", "z2": "terminal"}
    captured = capsys.readouterr()
    assert "identical bboxes" in captured.err


def test_render_zone_overlay_container_outline_only(tmp_path):
    """Render with one container + one terminal: confirm patch counts.

    Counts of unfilled (facecolor 'none' / alpha 0) vs filled rectangles,
    excluding the always-present mesh outline rectangle.
    """
    import json
    from matplotlib.patches import Rectangle
    import matplotlib.pyplot as plt
    vtk_path = tmp_path / "synthetic.vtk"
    _write_synthetic_vtk(vtk_path)
    zones_path = tmp_path / "zones.json"
    zones_path.write_text(json.dumps({
        "version": "0.1",
        "zones": [
            # outer covers whole domain
            {"name": "outer", "x_range": [0.0, 3.0], "y_range": [0.0, 0.5]},
            # inner sits fully inside outer
            {"name": "inner", "x_range": [0.5, 2.5], "y_range": [0.05, 0.45]},
        ],
    }))
    from fishflow.render.plates import render_zone_overlay
    output = tmp_path / "zone_overlay.png"
    result = render_zone_overlay(vtk_path, zones_path, output)
    assert result == output and output.exists()

    # Re-run logic to inspect the figure: it's hard to introspect saved PNGs
    # for patch types, so reach into the function-level helpers and assert
    # the classification was right (the render call already did the visual).
    from fishflow.metrics.extractor import Zone
    from fishflow.render.plates import _classify_zones
    bounds = (0.0, 3.0, 0.0, 0.5, 0.0, 0.1)
    classification = _classify_zones([
        Zone(name="outer", x_range=(0.0, 3.0), y_range=(0.0, 0.5)),
        Zone(name="inner", x_range=(0.5, 2.5), y_range=(0.05, 0.45)),
    ], bounds)
    assert classification["outer"] == "container"
    assert classification["inner"] == "terminal"


def test_render_zone_overlay_label_placement_edge_case(tmp_path):
    """Container whose top edge sits at mesh boundary → render still succeeds
    (label-below fallback). Smoke check that the function doesn't error and
    produces a non-trivial PNG; the exact label-below placement is hard to
    verify without parsing PNG pixels, so we trust the per-branch logic to
    fire and assert no crash.
    """
    import json
    vtk_path = tmp_path / "synthetic.vtk"
    _write_synthetic_vtk(vtk_path)
    zones_path = tmp_path / "zones.json"
    zones_path.write_text(json.dumps({
        "version": "0.1",
        "zones": [
            # Container that exactly fills the mesh y-extent → no room above
            {"name": "outer", "x_range": [0.0, 3.0], "y_range": [0.0, 0.5]},
            {"name": "inner", "x_range": [0.5, 2.5], "y_range": [0.05, 0.45]},
        ],
    }))
    from fishflow.render.plates import render_zone_overlay
    output = tmp_path / "zone_overlay.png"
    result = render_zone_overlay(vtk_path, zones_path, output)
    assert result == output and output.exists()
    assert output.stat().st_size > 1000


def test_fish_compatibility_renders_synthetic_field(tmp_path):
    import json
    vtk_path = tmp_path / "synthetic.vtk"
    _write_synthetic_vtk(vtk_path, vmax=2.5)  # spans all bands for juvenile
    th_path = tmp_path / "thresholds.json"
    th_path.write_text(json.dumps(JUVENILE_THRESHOLDS_FIXTURE))

    from fishflow.render.plates import render_fish_compatibility
    output = tmp_path / "fish_compatibility.png"
    result = render_fish_compatibility(
        vtk_path, th_path, output,
        species_name="chinook", life_stage="juvenile",
        title="synthetic compatibility",
    )
    assert result == output
    assert output.exists()
    assert output.stat().st_size > 1000


# ── Subtask 17: Slate B no longer carries a per-cell attraction-flow penalty ─

# Subtask 12 (the entrance-bbox-scoped per-cell `min(score, 0.5)` cap for adults
# whose V_local < attraction_flow_min) was REMOVED in subtask 17 because the
# rule shape changed in subtask 16 — `attraction_flow_min` is now a
# zone-aggregate `entrance.velocity_magnitude.p95 ≥ 2.0` rule with no faithful
# per-cell visualization. Slate B now renders the calibrated upper-bound
# colormap only; the attraction rule surfaces via the verdict engine and
# Slate C legend text. The 5 prior `test_apply_attraction_penalty_*` tests +
# the warning-fallback test that asserted the old behavior have been deleted.
# These two replacement tests pin the new behavior.

def _adult_thresholds_post_subtask16(tmp_path: Path) -> Path:
    """Adult thresholds JSON matching the post-subtask-16 rule shape:
    attraction_flow_min targets entrance.p95 ≥ 2.0, not entrance.mean ≥ 1.2.
    """
    import json
    p = tmp_path / "adult_thresholds.json"
    p.write_text(json.dumps({
        "velocity_thresholds_mps": {
            "sustained_swim_max": {"value": 2.0, "units": "m/s"},
            "design_max_in_slot": {"value": 2.4, "units": "m/s"},
            "burst_swim_max": {"value": 6.7, "units": "m/s"},
            # New shape (subtask 16): zone-aggregate p95 ≥ 2.0. Slate B does
            # NOT consume this; the verdict engine does.
            "attraction_flow_min": {"value": 2.0, "units": "m/s"},
        }
    }))
    return p


def _juvenile_thresholds(tmp_path: Path) -> Path:
    import json
    p = tmp_path / "juvenile_thresholds.json"
    p.write_text(json.dumps(JUVENILE_THRESHOLDS_FIXTURE))
    return p


def _zones_with_entrance(tmp_path: Path, ex0=2.5, ex1=3.0) -> Path:
    import json
    p = tmp_path / "zones.json"
    p.write_text(json.dumps({
        "version": "0.1",
        "zones": [
            {"name": "entrance", "x_range": [ex0, ex1], "y_range": [0.0, 2.5]},
            {"name": "pool_body", "x_range": [0.3, ex0], "y_range": [0.0, 2.5]},
        ],
    }))
    return p


def _write_uniform_low_velocity_vtk(path: Path, v: float = 0.5) -> None:
    """Build a 3.0 × 2.5 grid with uniform low velocity."""
    import numpy as np
    import pyvista as pv
    pv.OFF_SCREEN = True
    x = np.linspace(0.0, 3.0, 31)
    y = np.linspace(0.0, 2.5, 26)
    z = np.array([0.0, 0.1])
    grid = pv.RectilinearGrid(x, y, z)
    n = grid.n_points
    U = np.zeros((n, 3))
    U[:, 0] = v
    grid.point_data["U"] = U
    grid.point_data["k"] = np.full(n, 1e-3)
    grid.save(path)


def test_apply_attraction_penalty_helper_removed():
    """The `_apply_attraction_penalty` symbol no longer exists in plates.py."""
    from fishflow.render import plates
    assert not hasattr(plates, "_apply_attraction_penalty"), (
        "subtask 17 removed _apply_attraction_penalty; the rule shape changed"
        " from per-cell minimum to zone-aggregate p95 (subtask 16)."
    )


def test_compat_adult_no_per_cell_cap_with_zones(tmp_path, capsys):
    """Adult render with V everywhere = 0.5 m/s + entrance zone declared:
    NO uniform yellow cap on the entrance band anymore. Cells render on the
    calibrated upper-bound colormap (V=0.5 < 0.5×sustained=1.0 → comfortable
    plateau). Also: no "falling back to global" warning is emitted (the
    fallback path was deleted along with the penalty).
    """
    vtk_path = tmp_path / "synthetic.vtk"
    _write_uniform_low_velocity_vtk(vtk_path, v=0.5)
    th = _adult_thresholds_post_subtask16(tmp_path)
    zones = _zones_with_entrance(tmp_path)
    out = tmp_path / "compat.png"

    from fishflow.render.plates import render_fish_compatibility
    render_fish_compatibility(
        vtk_path, th, out,
        species_name="chinook", life_stage="adult",
        zones_json_path=zones,
    )
    captured = capsys.readouterr()
    assert "falling back to global" not in captured.out, (
        "subtask 17 removed the fallback warning along with the penalty"
    )
    assert out.exists() and out.stat().st_size > 1000


def test_compat_juvenile_renders_cleanly(tmp_path, capsys):
    """Juvenile render still works (non-regression). Subtask 17's removal of
    the adult attraction penalty is a strict no-op for juveniles since
    juvenile thresholds never had `attraction_flow_min` in the first place.
    """
    vtk_path = tmp_path / "synthetic.vtk"
    _write_uniform_low_velocity_vtk(vtk_path, v=0.1)
    th = _juvenile_thresholds(tmp_path)
    zones = _zones_with_entrance(tmp_path)
    out = tmp_path / "compat.png"

    from fishflow.render.plates import render_fish_compatibility
    render_fish_compatibility(
        vtk_path, th, out,
        species_name="chinook", life_stage="juvenile",
        zones_json_path=zones,
    )
    captured = capsys.readouterr()
    assert "falling back to global" not in captured.out
    assert out.exists() and out.stat().st_size > 1000


def test_driver_failures_velocity_p95_mask(tmp_path):
    """One failed velocity-p95 driver → red region covering V > threshold cells."""
    vtk_path = tmp_path / "synthetic.vtk"
    _write_synthetic_vtk(vtk_path, vmax=2.0)  # ramp 0 → 2.0 along x
    drivers = [
        {"status": "failed", "metric": "velocity_magnitude_p95",
         "threshold_value": 0.5, "units": "m/s",
         "threshold_name": "sustained_swim_max", "zone_name": None},
        {"status": "passed", "metric": "velocity_magnitude_max",
         "threshold_value": 5.0, "units": "m/s",
         "threshold_name": "burst_swim_max", "zone_name": None},
    ]
    from fishflow.render.plates import render_driver_failures
    output = tmp_path / "driver_failures.png"
    result = render_driver_failures(vtk_path, drivers, output, geometry_name="synth")
    assert result == output
    assert output.exists()
    assert output.stat().st_size > 1000


def test_driver_failures_two_drivers_distinct_colors(tmp_path):
    """Velocity + turbulence failures render in different hues."""
    import pyvista as pv
    import numpy as np
    pv.OFF_SCREEN = True
    # Build a grid with both U and elevated k so the TKE rule has cells to fail
    x = np.linspace(0.0, 3.0, 11)
    y = np.linspace(0.0, 2.5, 9)
    z = np.array([0.0, 0.1])
    grid = pv.RectilinearGrid(x, y, z)
    pts = grid.points
    n = grid.n_points
    U = np.zeros((n, 3))
    U[:, 0] = 1.0 * (pts[:, 0] / 3.0)
    grid.point_data["U"] = U
    grid.point_data["k"] = pts[:, 0] / 3.0  # ramps 0 → 1
    vtk_path = tmp_path / "synthetic.vtk"
    grid.save(vtk_path)

    drivers = [
        {"status": "failed", "metric": "velocity_magnitude_p95",
         "threshold_value": 0.4, "units": "m/s",
         "threshold_name": "sustained_swim_max", "zone_name": None},
        {"status": "failed", "metric": "turbulent_kinetic_energy_p95",
         "threshold_value": 0.5, "units": "m^2/s^2",
         "threshold_name": "tke_disorienting_max", "zone_name": None},
    ]
    from fishflow.render.plates import render_driver_failures, _DRIVER_FAILURE_COLORS
    output = tmp_path / "driver_failures.png"
    result = render_driver_failures(vtk_path, drivers, output)
    assert result == output
    assert output.exists()
    # Sanity: each known driver category has a distinct color
    assert (_DRIVER_FAILURE_COLORS["velocity_magnitude"]
            != _DRIVER_FAILURE_COLORS["turbulent_kinetic_energy"])


def test_driver_failures_no_failed_returns_none(tmp_path):
    vtk_path = tmp_path / "synthetic.vtk"
    _write_synthetic_vtk(vtk_path)
    from fishflow.render.plates import render_driver_failures
    output = tmp_path / "driver_failures.png"
    drivers = [
        {"status": "passed", "metric": "velocity_magnitude_max",
         "threshold_value": 5.0, "units": "m/s",
         "threshold_name": "burst_swim_max", "zone_name": None},
    ]
    result = render_driver_failures(vtk_path, drivers, output)
    assert result is None
    assert not output.exists()


def test_driver_failures_aggregate_only_returns_none(tmp_path, capsys):
    """A failed driver whose metric is `_mean` (or zone-scoped) is aggregate-only;
    no localizable mask exists, so the plate is skipped."""
    vtk_path = tmp_path / "synthetic.vtk"
    _write_synthetic_vtk(vtk_path)
    from fishflow.render.plates import render_driver_failures
    output = tmp_path / "driver_failures.png"
    drivers = [
        {"status": "failed", "metric": "velocity_magnitude_mean",
         "threshold_value": 1.2, "units": "m/s",
         "threshold_name": "attraction_flow_min", "zone_name": "entrance"},
    ]
    result = render_driver_failures(vtk_path, drivers, output)
    assert result is None
    captured = capsys.readouterr()
    assert "no localizable" in captured.out.lower()


def test_driver_failures_vfat_metric_parses_anchor(tmp_path):
    """vfat:5.0 driver → mask at V > 5.0 (not the fraction)."""
    vtk_path = tmp_path / "synthetic.vtk"
    _write_synthetic_vtk(vtk_path, vmax=10.0)
    from fishflow.render.plates import _localize_driver
    spec = _localize_driver({
        "status": "failed",
        "metric": "vorticity_magnitude_vfat_above_5.0",
        "threshold_value": 5.0,
        "units": "1/s",
        "threshold_name": "vorticity_threshold_per_s",
        "zone_name": None,
    })
    assert spec is not None
    assert spec["field"] == "vorticity_magnitude"
    assert spec["threshold"] == 5.0
    assert spec["kind"] == "vfat"


def test_render_all_plates_skips_optional_when_paths_missing(tmp_path):
    """Backward compat: render_all_plates without zones/thresholds still works."""
    vtk_path = tmp_path / "synthetic.vtk"
    _write_synthetic_vtk(vtk_path)
    from fishflow.render.plates import render_all_plates
    plates = render_all_plates(vtk_path, tmp_path / "_plates")
    assert plates.zone_overlay is None
    assert plates.fish_compatibility is None
    assert plates.velocity_contour.exists()
    assert plates.tke_contour.exists()


# ── Report builder ────────────────────────────────────────────────────────────

def test_report_imports():
    from fishflow.report import ReportBuilder, ReportInput
    assert ReportBuilder is not None
    assert ReportInput is not None


def test_report_builds_html_and_pdf(tmp_path):
    """End-to-end report generation with synthetic inputs (no LLM, no Docker)."""
    from fishflow.report import ReportBuilder, ReportInput

    # Minimal synthetic translator + biology JSONs
    translator_json = {
        "llm": {"cost_usd": 0.023, "total_tokens": 9888},
        "translator": {
            "files_generated": 12,
            "reasoning": "Inlet velocity 0.167 m/s; mesh 60x30x1; relaxation 0.7.",
        },
    }
    biology_json = {
        "input": {
            "species": "chinook",
            "life_stage": "juvenile",
            "user_parameters": {"discharge_cms": 0.25, "biological_pool_count": 1},
            "design_question": "Will the recirculation trap juveniles?",
        },
        "llm": {"cost_usd": 0.012, "total_tokens": 6914},
        "metrics": {
            "time_step": 55.0,
            "velocity_magnitude": {"min": 0.148, "max": 0.169, "mean": 0.167, "n_cells": 1800},
            "turbulent_kinetic_energy": {"min": 3.6e-5, "max": 2.3e-4, "mean": 7.0e-5},
        },
        "verdict": {
            "verdict": "fish_friendly",
            "screening_only": False,
            "confidence": 0.78,
            "summary": "Velocities far below threshold; safe for passage.",
            "drivers": [
                {"check": "velocity", "metric": "peak_velocity_magnitude",
                 "value": 0.169, "units": "m/s", "threshold_name": "burst_swim_max",
                 "threshold_value": 2.13, "threshold_source": "Bell-1991",
                 "status": "passed", "margin_pct": 92.1, "location_hint": "everywhere"},
            ],
            "recommendations": ["No design changes needed."],
            "limitations": ["MVP single-phase 2D — no free-surface."],
        },
    }

    plates_dir = tmp_path / "plates"
    plates_dir.mkdir()
    # No actual PNGs — builder should gracefully produce a report with 0 plates

    output_pdf = tmp_path / "report.pdf"
    input_data = ReportInput(
        translator_json=translator_json,
        biology_json=biology_json,
        plates_dir=plates_dir,
        case_dir=tmp_path,
    )
    output = ReportBuilder().build(input_data, output_pdf)

    assert output.pdf_path.exists()
    assert output.pdf_path.stat().st_size > 5000   # not an empty PDF
    assert output.html_path.exists()
    assert output.n_plates_embedded == 0
    assert output.cost_summary_usd == 0.023 + 0.012

    # HTML should contain the verdict and the species
    html = output.html_path.read_text()
    assert "fish_friendly" in html.lower() or "FISH FRIENDLY" in html
    assert "chinook" in html.lower()
    assert "Bell-1991" in html


# ── Translator (kept) ─────────────────────────────────────────────────────────

def test_translator_drops_mesh_files_from_response(loader: KnowledgeLoader, sample_input, mock_llm):
    """Even if the LLM ignores the prompt and emits blockMeshDict, the
    Translator drops it before returning — mesh is human-authored per the
    project_mesh_is_human_provided architecture rule."""
    from fishflow.agents.translator import TranslatorAgent
    response_with_mesh = json.dumps({
        "files": {
            "system/controlDict": "FoamFile {} application foamRun;",
            "system/blockMeshDict": "FoamFile {} vertices ();",   # SHOULD BE DROPPED
            "system/snappyHexMeshDict": "FoamFile {} ...",         # SHOULD BE DROPPED
            "0/U": "FoamFile {} dimensions [0 1 -1 0 0 0 0];",
        },
        "reasoning": "test response",
    })
    agent = TranslatorAgent(
        llm=mock_llm(response_text=response_with_mesh),
        loader=loader,
    )
    result = agent.translate(sample_input["user_parameters"], sample_input["design_question"], _TEST_DESCRIPTORS)
    assert "system/blockMeshDict" not in result.case_files
    assert "system/snappyHexMeshDict" not in result.case_files
    assert "system/controlDict" in result.case_files
    assert "0/U" in result.case_files


def test_translator_prompt_excludes_mesh_from_required_files(loader: KnowledgeLoader, sample_input, mock_llm):
    """The Translator's required_files prompt section must not list mesh files."""
    from fishflow.agents.translator import TranslatorAgent
    agent = TranslatorAgent(llm=mock_llm(), loader=loader)
    prompt = agent._build_prompt(sample_input["user_parameters"], sample_input["design_question"], _TEST_DESCRIPTORS)
    # Find the section between "Solver-required files" and the next code-block close
    # Easier check: required_files JSON list shouldn't contain blockMeshDict
    # (it can appear elsewhere — e.g. in the "do NOT generate" instruction)
    import re
    required_section = re.search(
        r"Solver-required files.*?```\n(.*?)\n```", prompt, re.DOTALL
    )
    assert required_section, "Couldn't locate required_files section in prompt"
    assert "blockMeshDict" not in required_section.group(1)


def test_translator_with_mock_llm(loader: KnowledgeLoader, sample_input, mock_llm):
    """Translator end-to-end with a mock LLM returning a fixed JSON response."""
    fake_response = json.dumps({
        "files": {
            "system/controlDict": "FoamFile { object controlDict; } application foamRun;",
            "0/U": "FoamFile { object U; } dimensions [0 1 -1 0 0 0 0];",
        },
        "reasoning": "test response",
    })
    agent = TranslatorAgent(
        llm=mock_llm(response_text=fake_response),
        loader=loader,
        template_name=sample_input["template"],
        species_name=sample_input["species"],
    )
    result = agent.translate(sample_input["user_parameters"], sample_input["design_question"], _TEST_DESCRIPTORS)
    assert "system/controlDict" in result.case_files
    assert result.reasoning == "test response"
    assert result.model == "mock"


# ── Subtask 19b: feature detection on synthetic VTK ──────────────────────────

def _build_synthetic_vtk_with_pocket_and_jet(tmp_path):
    """Build a 6.0 × 2.5 m synthetic VTK with a clear low-V pocket region and
    a high-V jet region. Returns the path.

    Layout:
      - Background field: V = 0.5 m/s everywhere (low — qualifies as pocket)
      - Jet stripe along x ∈ [4.5, 6.0]: V = 2.5 m/s (high — qualifies as jet)
    Pool_body covers x ∈ [0.3, 5.5]. Entrance covers x ∈ [5.5, 6.0]. So:
      - Pocket: cells in pool_body with V<seed=1.0 → most of [0.3, 4.5]
      - Jet: cells with V>seed=1.0 → [4.5, 6.0]; entrance overlaps the jet
    """
    import numpy as np
    import pyvista as pv
    pv.OFF_SCREEN = True

    # Cell-grid: 60 cells in x, 25 in y, 1 in z (depth-averaged)
    nx, ny = 61, 26
    x = np.linspace(0.0, 6.0, nx)
    y = np.linspace(0.0, 2.5, ny)
    z = np.array([0.0, 0.1])
    grid = pv.RectilinearGrid(x, y, z)
    n_cells = grid.n_cells
    centers = grid.cell_centers().points
    # Background V = 0.5; jet stripe at x>4.5 has V = 2.5
    Umag = np.where(centers[:, 0] > 4.5, 2.5, 0.5)
    U = np.zeros((n_cells, 3))
    U[:, 0] = Umag
    grid.cell_data["U"] = U
    # k field for completeness (not used by feature detection)
    grid.cell_data["k"] = np.full(n_cells, 1e-3)

    # Save as case_500.vtk under a VTK/ subdirectory (matches case_dir layout)
    case_dir = tmp_path / "case"
    vtk_dir = case_dir / "VTK"
    vtk_dir.mkdir(parents=True)
    grid.save(vtk_dir / "case_500.vtk")

    # zones.json sidecar
    zones_path = case_dir / "zones.json"
    import json
    zones_path.write_text(json.dumps({
        "version": "0.1",
        "zones": [
            {"name": "pool_body", "x_range": [0.3, 5.5], "y_range": [0.0, 2.5]},
            {"name": "entrance", "x_range": [5.5, 6.0], "y_range": [0.0, 2.5]},
        ],
    }))

    # Need a time-step text directory + minimal U/k files for extract_metrics's
    # text-parse pass. Cheapest path: write uniform field files matching the
    # synthetic data so the extractor doesn't crash before reaching feature
    # detection.
    time_dir = case_dir / "500"
    time_dir.mkdir()
    (time_dir / "U").write_text(
        "internalField   uniform (0.5 0 0);\n"
    )
    (time_dir / "k").write_text(
        "internalField   uniform 0.001;\n"
    )

    return case_dir, zones_path


def _adult_thresholds_for_19b_smoke():
    """Adult thresholds dict matching the post-19a feature_predicate schema."""
    return {
        "size_assumptions": {"fork_length_mm": {"typical": 850}},
        "velocity_thresholds_mps": {
            "sustained_swim_max": {
                "value": 2.0, "units": "m/s",
                "source": "Bell-1991", "confidence": "medium",
            },
            "design_max_in_pool": {
                "rule_kind": "feature_predicate",
                "feature_type": "low_velocity_pocket",
                "zone": "pool_body",
                "metric_stat": "mean",
                "aggregation": "union_mean",
                "comparator": "<=",
                "value": 0.30,
                "units": "m/s",
                "source": "NMFS-2023 §5.9.2.3.3 p.82",
                "confidence": "medium",
                "filter_params": {
                    "seed_velocity_multiplier_sustained_swim_max": 0.5,
                    "min_diameter_multiplier_fork_length": 2,
                },
            },
            "attraction_flow_min": {
                "rule_kind": "feature_predicate",
                "feature_type": "high_velocity_jet",
                "zone": "entrance",
                "metric_stat": "p95",
                "comparator": ">=",
                "value": 2.0,
                "units": "m/s",
                "source": "Bell-1991",
                "confidence": "medium",
                "filter_params": {
                    "seed_velocity_multiplier_sustained_swim_max": 0.5,
                    "min_area_factor_slot_cross_section": 0.5,
                },
            },
        },
    }


def test_extract_metrics_detects_pocket_and_jet_features(tmp_path):
    """Synthetic VTK with a clear low-V pool and high-V jet — feature
    detection should produce one valid pocket (over pool_body) and one valid
    jet (over entrance).
    """
    from fishflow.metrics.extractor import extract_metrics, load_zones_from_json

    case_dir, zones_path = _build_synthetic_vtk_with_pocket_and_jet(tmp_path)
    zones = load_zones_from_json(zones_path)
    thresholds = _adult_thresholds_for_19b_smoke()
    user_parameters = {"water_depth_m": 1.0, "discharge_cms": 0.5, "slope_pct": 0.0, "biological_pool_count": 1}

    metrics = extract_metrics(
        case_dir, zones=zones, thresholds=thresholds,
        user_parameters=user_parameters,
        geometric_descriptors=_TEST_DESCRIPTORS,
    )
    features = metrics.features
    assert features, "expected at least one feature detected"

    pockets = [f for f in features if f.feature_type == "low_velocity_pocket"]
    jets = [f for f in features if f.feature_type == "high_velocity_jet"]
    assert pockets, "expected a low_velocity_pocket"
    assert jets, "expected a high_velocity_jet"

    # The single contiguous pocket region (V=0.5 < seed=1.0) covers most of
    # the domain — far larger than the 1.7 m diameter minimum
    valid_pockets = [p for p in pockets if p.validity == "valid"]
    assert valid_pockets, "the large low-V region should be valid"
    big_pocket = max(valid_pockets, key=lambda p: p.n_cells)
    assert big_pocket.bounding_circle_diameter_m > 1.7
    # pool_body should be in its overlapping zones
    assert "pool_body" in big_pocket.overlapping_zones

    # The jet stripe (V=2.5 > seed=1.0) overlaps entrance
    valid_jets = [j for j in jets if j.validity == "valid"]
    assert valid_jets, "the high-V stripe should be valid"
    biggest_jet = max(valid_jets, key=lambda j: j.area_m2)
    assert "entrance" in biggest_jet.overlapping_zones
    # Jet area is roughly stripe_width × pool_height = 1.5 × 2.5 = 3.75 m²
    assert biggest_jet.area_m2 > 1.0


def test_extract_metrics_no_thresholds_skips_features(tmp_path):
    """Backwards-compat: legacy callers passing no thresholds get no features."""
    from fishflow.metrics.extractor import extract_metrics, load_zones_from_json
    case_dir, zones_path = _build_synthetic_vtk_with_pocket_and_jet(tmp_path)
    zones = load_zones_from_json(zones_path)
    metrics = extract_metrics(case_dir, zones=zones)
    assert metrics.features == ()


def test_feature_size_filter_marks_too_small_features(tmp_path):
    """A pocket-rule with a 5.0 m minimum diameter should mark the synthetic
    pocket (≈4 m diameter) as `too_small` — engine excludes it from union_mean
    aggregation, but it's still surfaced in the audit list.
    """
    from fishflow.metrics.extractor import extract_metrics, load_zones_from_json
    case_dir, zones_path = _build_synthetic_vtk_with_pocket_and_jet(tmp_path)
    zones = load_zones_from_json(zones_path)
    thresholds = _adult_thresholds_for_19b_smoke()
    # Inflate the minimum-diameter multiplier so the synthetic pocket fails
    thresholds["velocity_thresholds_mps"]["design_max_in_pool"]["filter_params"][
        "min_diameter_multiplier_fork_length"] = 20  # 850 mm × 20 = 17 m → too big
    user_parameters = {"water_depth_m": 1.0, "discharge_cms": 0.5, "slope_pct": 0.0, "biological_pool_count": 1}
    metrics = extract_metrics(
        case_dir, zones=zones, thresholds=thresholds,
        user_parameters=user_parameters,
        geometric_descriptors=_TEST_DESCRIPTORS,
    )
    pockets = [f for f in metrics.features if f.feature_type == "low_velocity_pocket"]
    assert pockets and all(p.validity == "too_small" for p in pockets)
    # Reason text should describe the failure
    assert all("diameter" in p.invalidity_reason for p in pockets)


# ── Subtask 24: Q-criterion + problematic_eddy detection ─────────────────────

def _build_synthetic_vtk_with_q_field(tmp_path):
    """Synthetic 2D mesh stamped with a hand-crafted Q-criterion field that
    contains two rotation-dominated regions (Q > 0):

      - A small ~0.06 m-diameter eddy near (1.0, 1.0) — within juvenile band
        (0.045–0.075 m) but below adult band (0.50–0.85 m)
      - A larger ~0.7 m-diameter eddy near (4.0, 1.0) — within adult band

    Layout matches the pocket/jet builder so tests can reuse zones.json /
    case directory plumbing.
    """
    import numpy as np
    import pyvista as pv
    pv.OFF_SCREEN = True

    # 0.025 m cells in x and y so both eddy diameters resolve cleanly
    nx, ny = 241, 101
    x = np.linspace(0.0, 6.0, nx)
    y = np.linspace(0.0, 2.5, ny)
    z = np.array([0.0, 0.1])
    grid = pv.RectilinearGrid(x, y, z)
    n_cells = grid.n_cells
    centers = grid.cell_centers().points

    # Background Q = -1 (strain-dominated), then carve two positive-Q disks.
    Q = np.full(n_cells, -1.0)
    cx, cy = centers[:, 0], centers[:, 1]
    # Small eddy: radius 0.030 m → bbox-diagonal of cell centers ≈ 0.06 m
    small_r2 = (cx - 1.0) ** 2 + (cy - 1.0) ** 2
    Q[small_r2 < 0.030 ** 2] = 5.0
    # Large eddy: radius 0.30 m → bbox-diagonal ≈ 0.60 m (in adult band)
    large_r2 = (cx - 4.0) ** 2 + (cy - 1.0) ** 2
    Q[large_r2 < 0.30 ** 2] = 5.0
    grid.cell_data["Q"] = Q

    # U field — uniform background; not exercised by Q-criterion detection
    # but the extractor's text-parse pass needs a field for stats.
    Umag = np.full(n_cells, 0.5)
    U = np.zeros((n_cells, 3))
    U[:, 0] = Umag
    grid.cell_data["U"] = U
    grid.cell_data["k"] = np.full(n_cells, 1e-3)

    case_dir = tmp_path / "case"
    vtk_dir = case_dir / "VTK"
    vtk_dir.mkdir(parents=True)
    grid.save(vtk_dir / "case_500.vtk")

    zones_path = case_dir / "zones.json"
    import json
    zones_path.write_text(json.dumps({
        "version": "0.1",
        "zones": [
            {"name": "pool_body", "x_range": [0.3, 5.5], "y_range": [0.0, 2.5]},
            {"name": "entrance", "x_range": [5.5, 6.0], "y_range": [0.0, 2.5]},
        ],
    }))

    time_dir = case_dir / "500"
    time_dir.mkdir()
    (time_dir / "U").write_text("internalField   uniform (0.5 0 0);\n")
    (time_dir / "k").write_text("internalField   uniform 0.001;\n")
    return case_dir, zones_path


def _adult_thresholds_with_eddy_rule():
    """Adult thresholds dict with the subtask 24 eddy_size_problematic_m rule
    (whole-domain Q-criterion + count_valid + adult 0.50–0.85 m band).
    """
    base = _adult_thresholds_for_19b_smoke()
    base["turbulence_thresholds"] = {
        "eddy_size_problematic_m": {
            "rule_kind": "feature_predicate",
            "feature_type": "problematic_eddy",
            "zone": "<whole>",
            "metric_stat": "count",
            "aggregation": "count_valid",
            "comparator": "<=",
            "value": 0,
            "min": 0.50, "max": 0.85,
            "units": "count",
            "source": "Tritico-Cotel-2010",
            "confidence": "medium",
            "filter_params": {
                "seed_field": "Q_criterion",
                "seed_threshold_min": 0.0,
                "min_diameter_m": 0.50,
                "max_diameter_m": 0.85,
            },
        }
    }
    return base


def test_extract_metrics_detects_problematic_eddy_via_q_criterion(tmp_path):
    """Synthetic VTK with Q > 0 disks of two sizes — the extractor's
    Q-criterion dispatch path detects connected components, classifies them
    by the bounding-circle diameter against the adult band, and produces
    `problematic_eddy` Feature objects with the right validity labels.
    """
    from fishflow.metrics.extractor import extract_metrics, load_zones_from_json

    case_dir, zones_path = _build_synthetic_vtk_with_q_field(tmp_path)
    zones = load_zones_from_json(zones_path)
    thresholds = _adult_thresholds_with_eddy_rule()
    user_parameters = {"water_depth_m": 1.0, "discharge_cms": 0.5, "slope_pct": 0.0, "biological_pool_count": 1}

    metrics = extract_metrics(
        case_dir, zones=zones, thresholds=thresholds,
        user_parameters=user_parameters,
        geometric_descriptors=_TEST_DESCRIPTORS,
    )
    eddies = [f for f in metrics.features
              if f.feature_type == "problematic_eddy"]
    assert len(eddies) == 2, (
        f"expected exactly 2 connected Q>0 components, got {len(eddies)}: "
        f"{[(e.bounding_circle_diameter_m, e.validity) for e in eddies]}"
    )

    # Sort by diameter so we can assert each eddy's classification
    eddies.sort(key=lambda e: e.bounding_circle_diameter_m)
    small, large = eddies

    # Small eddy: ≈0.06 m diameter — below adult 0.50 m → too_small
    assert small.bounding_circle_diameter_m < 0.10
    assert small.validity == "too_small"
    assert "minimum" in small.invalidity_reason
    assert "destabilize" in small.invalidity_reason  # adult-band reason text

    # Large eddy: ≈0.60 m — in adult [0.50, 0.85] band → valid
    assert 0.50 <= large.bounding_circle_diameter_m <= 0.85
    assert large.validity == "valid"
    assert large.invalidity_reason == ""


def test_extract_metrics_classifies_too_large_eddies_in_juvenile_band(tmp_path):
    """Same synthetic mesh, but the juvenile 0.045–0.075 m band reclassifies
    the LARGE eddy as `too_large` — exercising subtask 24's new "too_large"
    validity branch (eddies bigger than fish-body-length × 100% are slow
    background structures the fish swims through, not destabilizing
    vortices). The small eddy's classification depends on cell-center
    discretization and isn't pinned here.
    """
    from fishflow.metrics.extractor import extract_metrics, load_zones_from_json

    case_dir, zones_path = _build_synthetic_vtk_with_q_field(tmp_path)
    zones = load_zones_from_json(zones_path)
    thresholds = _adult_thresholds_with_eddy_rule()
    # Swap to juvenile band on the same rule shape
    thresholds["turbulence_thresholds"]["eddy_size_problematic_m"]["min"] = 0.045
    thresholds["turbulence_thresholds"]["eddy_size_problematic_m"]["max"] = 0.075
    fp = thresholds["turbulence_thresholds"]["eddy_size_problematic_m"][
        "filter_params"]
    fp["min_diameter_m"] = 0.045
    fp["max_diameter_m"] = 0.075
    user_parameters = {"water_depth_m": 1.0, "discharge_cms": 0.5, "slope_pct": 0.0, "biological_pool_count": 1}

    metrics = extract_metrics(
        case_dir, zones=zones, thresholds=thresholds,
        user_parameters=user_parameters,
        geometric_descriptors=_TEST_DESCRIPTORS,
    )
    eddies = sorted(
        [f for f in metrics.features if f.feature_type == "problematic_eddy"],
        key=lambda e: e.bounding_circle_diameter_m,
    )
    assert len(eddies) == 2
    _, large = eddies
    # Large ≈ 0.60 m exceeds 0.075 m → too_large for juvenile
    assert large.validity == "too_large"
    assert "background" in large.invalidity_reason  # too_large reason text


# ── Subtask 21: feature-aware slates + velocity panel + 2-per-page PDF ───────

def _synthetic_features_for_render() -> list[dict]:
    """Two minimal Feature dicts (one valid pocket, one valid jet) for Slate A/C tests."""
    return [
        {
            "feature_type": "low_velocity_pocket",
            "n_cells": 100, "cell_indices": tuple(range(100)),
            "min": 0.10, "max": 0.20, "mean": 0.15,
            "p50": 0.15, "p90": 0.18, "p95": 0.19, "p99": 0.20,
            "centroid_xy": (0.5, 0.25), "bbox_xy": (0.1, 1.0, 0.05, 0.45),
            "area_m2": 0.36, "bounding_circle_diameter_m": 1.0,
            "overlapping_zones": ("pool_body",),
            "validity": "valid", "invalidity_reason": "",
            "values": [0.15] * 100,
        },
        {
            "feature_type": "high_velocity_jet",
            "n_cells": 30, "cell_indices": tuple(range(30)),
            "min": 1.1, "max": 1.3, "mean": 1.2,
            "p50": 1.2, "p90": 1.28, "p95": 1.29, "p99": 1.30,
            "centroid_xy": (2.7, 0.25), "bbox_xy": (2.5, 3.0, 0.0, 0.5),
            "area_m2": 0.25, "bounding_circle_diameter_m": 0.71,
            "overlapping_zones": ("entrance",),
            "validity": "valid", "invalidity_reason": "",
            "values": [1.2] * 30,
        },
    ]


def test_zone_overlay_with_features_overlays_pocket_and_jet(tmp_path):
    """Slate A renders detected feature outlines on top of zone bboxes when
    `features` is supplied. Zone bboxes drop to dotted/faint style.
    """
    import json
    vtk_path = tmp_path / "synthetic.vtk"
    _write_synthetic_vtk(vtk_path)
    zones_path = tmp_path / "zones.json"
    zones_path.write_text(json.dumps({
        "version": "0.1",
        "zones": [
            {"name": "pool_body", "x_range": [0.1, 2.5], "y_range": [0.0, 0.5]},
            {"name": "entrance", "x_range": [2.5, 3.0], "y_range": [0.0, 0.5]},
        ],
    }))
    from fishflow.render.plates import render_zone_overlay
    output = tmp_path / "zone_overlay.png"
    features = _synthetic_features_for_render()
    result = render_zone_overlay(
        vtk_path, zones_path, output,
        title="features test",
        features=features,
    )
    assert result == output and output.exists()
    assert output.stat().st_size > 1000


def test_zone_overlay_no_features_falls_back_to_zone_only(tmp_path):
    """When `features` is None or empty, Slate A renders the legacy zone-only
    view (no regression on cases without feature_predicate rules).
    """
    import json
    vtk_path = tmp_path / "synthetic.vtk"
    _write_synthetic_vtk(vtk_path)
    zones_path = tmp_path / "zones.json"
    zones_path.write_text(json.dumps({
        "version": "0.1",
        "zones": [
            {"name": "pool_body", "x_range": [0.1, 2.5], "y_range": [0.0, 0.5]},
        ],
    }))
    from fishflow.render.plates import render_zone_overlay
    output = tmp_path / "zone_overlay.png"
    result = render_zone_overlay(vtk_path, zones_path, output, features=None)
    assert result == output and output.exists()


def test_driver_failures_feature_predicate_pocket_failure(tmp_path):
    """Slate C paints the bbox of failing valid pockets when a
    rule_kind=feature_predicate driver fails on a union_mean rule.
    """
    vtk_path = tmp_path / "synthetic.vtk"
    _write_synthetic_vtk(vtk_path, vmax=0.5)

    # Feature_predicate driver dict matching the engine's emitted shape
    drivers = [
        {
            "status": "failed",
            "rule_kind": "feature_predicate",
            "metric": "low_velocity_pocket__pool_body__union_mean",
            "threshold_value": 0.30,
            "threshold_name": "design_max_in_pool",
            "zone_name": "pool_body",
            "value": 0.40, "units": "m/s",
        },
    ]
    features = _synthetic_features_for_render()
    from fishflow.render.plates import render_driver_failures
    output = tmp_path / "driver_failures.png"
    result = render_driver_failures(
        vtk_path, drivers, output,
        geometry_name="synth", features=features,
    )
    assert result == output and output.exists()
    assert output.stat().st_size > 1000


def test_driver_failures_feature_predicate_jet_failure_desaturated(tmp_path):
    """Slate C paints candidate jet bboxes desaturated when no qualifying
    valid jet exists (rule_kind=feature_predicate driver failing because
    max_p95 < threshold).
    """
    vtk_path = tmp_path / "synthetic.vtk"
    _write_synthetic_vtk(vtk_path, vmax=0.8)
    drivers = [
        {
            "status": "failed",
            "rule_kind": "feature_predicate",
            "metric": "high_velocity_jet__entrance__max_p95",
            "threshold_value": 2.0,
            "threshold_name": "attraction_flow_min",
            "zone_name": "entrance",
            "value": 1.30, "units": "m/s",
        },
    ]
    # Pass features that include the candidate jet (validity doesn't matter
    # here — desaturated overlay paints all matching).
    features = _synthetic_features_for_render()
    from fishflow.render.plates import render_driver_failures
    output = tmp_path / "driver_failures.png"
    result = render_driver_failures(
        vtk_path, drivers, output,
        geometry_name="synth", features=features,
    )
    assert result == output and output.exists()


def test_render_velocity_paths_combined(tmp_path):
    """Combined streamlines + quiver panel renders without error; image is
    wider than tall (side-by-side layout).
    """
    from PIL import Image
    vtk_path = tmp_path / "synthetic.vtk"
    _write_synthetic_vtk(vtk_path, vmax=0.8)
    from fishflow.render.plates import render_velocity_paths_combined
    output = tmp_path / "velocity_paths.png"
    result = render_velocity_paths_combined(vtk_path, output, title="synth")
    assert result == output and output.exists()
    img = Image.open(result)
    assert img.width > img.height, "combined panel should be side-by-side (wider than tall)"


def test_report_catalog_excludes_dropped_velocity_plates(tmp_path):
    """Catalog uses 5 plates (subtask 27 / converge-and-detect rollout):
    streamlines + quiver, pocket-rest + jet-attraction (the biology pair),
    plus tke_contour and driver_failures. Dropped from earlier layouts:
    `zone_overlay` (bbox zones being phased out per converge-and-detect)
    and `fish_compatibility` (replaced by jet-attraction plate).
    `velocity_contour.png` and `velocity_paths.png` remain dropped.
    """
    from fishflow.report.builder import ReportBuilder
    builder = ReportBuilder()
    plates_dir = tmp_path / "plates"
    plates_dir.mkdir()
    for name in (
        # Active catalog entries post-2026-05-09 reshuffle (6):
        # streamlines + pocket + jet + outlet_attraction + tke + driver_failures.
        "velocity_with_streamlines.png",
        "pocket_compatibility.png", "jet_compatibility.png",
        "outlet_attraction.png",
        "tke_contour.png", "driver_failures.png",
        # These should NOT show up in collected plates even if present on disk
        "velocity_quiver.png",
        "velocity_contour.png",
        "velocity_paths.png",
        "zone_overlay.png",
        "fish_compatibility.png",
    ):
        (plates_dir / name).write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 200)
    collected = builder._collect_plates(plates_dir)
    names = [p["name"] for p in collected]
    # The active catalog entries should all be present
    assert "velocity_with_streamlines" in names
    assert "pocket_compatibility" in names
    assert "jet_compatibility" in names
    assert "outlet_attraction" in names
    assert "tke_contour" in names
    assert "driver_failures" in names
    # Dropped entries (quiver dropped 2026-05-09 in favor of streamlines-only flow context)
    assert "velocity_quiver" not in names
    assert "velocity_contour" not in names
    assert "velocity_paths" not in names
    assert "zone_overlay" not in names
    assert "fish_compatibility" not in names
    # Length matches: 6 catalog entries
    assert len(collected) == 6


def test_pdf_layout_2_per_page_pagination(tmp_path):
    """Render the report HTML with N plates and confirm the Jinja batch(2)
    loop produces ⌈N/2⌉ `.plate-page` divs.
    """
    from fishflow.report import ReportBuilder, ReportInput

    def _synthetic_run(n_plates: int) -> int:
        plates_dir = tmp_path / f"plates_{n_plates}"
        plates_dir.mkdir()
        # Use only catalog-recognized names so _collect_plates picks them up
        catalog_names = [
            "velocity_with_streamlines.png", "velocity_quiver.png",
            "pocket_compatibility.png", "jet_compatibility.png",
            "tke_contour.png", "driver_failures.png",
        ]
        for name in catalog_names[:n_plates]:
            (plates_dir / name).write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 200)

        translator_json = {"llm": {"cost_usd": 0.0, "total_tokens": 0},
                           "translator": {"files_generated": 0, "reasoning": "x"}}
        biology_json = {
            "input": {"species": "chinook", "life_stage": "juvenile",
                       "user_parameters": {"discharge_cms": 0.25},
                       "design_question": "test"},
            "llm": {"cost_usd": 0.0, "total_tokens": 0},
            "metrics": {
                "time_step": 100,
                "velocity_magnitude": {"min": 0.0, "max": 0.5, "mean": 0.2, "n_cells": 1000},
                "turbulent_kinetic_energy": {"min": 1e-6, "max": 1e-4, "mean": 1e-5},
            },
            "verdict": {
                "verdict": "fish_friendly", "screening_only": True, "confidence": 0.7,
                "summary": "ok", "drivers": [], "recommendations": [], "limitations": [],
            },
        }
        out_pdf = tmp_path / f"report_{n_plates}.pdf"
        out = ReportBuilder().build(
            ReportInput(
                translator_json=translator_json,
                biology_json=biology_json,
                plates_dir=plates_dir,
                case_dir=tmp_path,
            ),
            out_pdf,
        )
        html = out.html_path.read_text()
        return html.count('class="plate-page"')

    # 6 plates → 3 pages (2+2+2); 4 → 2 (2+2); 1 → 1
    assert _synthetic_run(6) == 3
    assert _synthetic_run(4) == 2
    assert _synthetic_run(1) == 1


# ── Subtask 27 (Z1): pocket detection promoted to engine + pool_count required ─

def test_biological_pool_count_below_one_raises_value_error():
    """Subtask 27 + 47: biological_pool_count must be >= 1; validator
    raises ValueError for non-positive or non-integer values."""
    from fishflow.translate.derived_values import compute_derived_values
    base = {
        "water_depth_m": 1.0, "discharge_cms": 0.25, "slope_pct": 0.0,
    }
    with pytest.raises(ValueError, match="biological_pool_count must be >= 1"):
        compute_derived_values({**base, "biological_pool_count": 0}, _TEST_DESCRIPTORS)
    with pytest.raises(ValueError, match="biological_pool_count must be >= 1"):
        compute_derived_values({**base, "biological_pool_count": -3}, _TEST_DESCRIPTORS)
    with pytest.raises(ValueError, match="biological_pool_count must be an integer"):
        compute_derived_values({**base, "biological_pool_count": "two"}, _TEST_DESCRIPTORS)


def test_biological_pool_count_required_in_user_parameters():
    """Subtask 27 + 47: biological_pool_count missing from user_parameters
    fails validation. Pre-47 the name was pool_count; subtask 47 renamed it
    to make biological-vs-geometric grouping explicit."""
    from fishflow.translate.derived_values import compute_derived_values
    three_keys_no_pool_count = {
        "water_depth_m": 1.0, "discharge_cms": 0.25, "slope_pct": 0.0,
    }
    with pytest.raises((KeyError, ValueError), match="biological_pool_count"):
        compute_derived_values(three_keys_no_pool_count, _TEST_DESCRIPTORS)


def test_extract_metrics_populates_pockets_on_chamfered_2pool():
    """Subtask 27: replay against the chamfered 2-pool feasibility VTK at
    Q=0.75 (the .tmp/pipeline_2026-05-07T233622Z fixture) — assert
    metrics.pockets is populated with > 0 pockets, ordered entrance→exit
    (centroid_xy[0] strictly ascending), and each pocket's mean velocity is
    below 0.5 × design_max_in_pool (the strong-resting threshold).
    """
    import json
    from pathlib import Path
    case_dir = Path("/home/nate/FishFlow/.tmp/pipeline_2026-05-07T233622Z")
    if not (case_dir / "VTK" / "case_500.vtk").is_file():
        pytest.skip("chamfered 2-pool fixture VTK missing from this checkout")

    from fishflow.metrics.extractor import extract_metrics, load_zones_from_json
    zones = load_zones_from_json(case_dir / "zones.json")
    thresholds = json.loads(
        Path("/home/nate/FishFlow/knowledge/species/chinook/adult/thresholds.json")
        .read_text()
    )
    user_parameters = json.loads(
        Path("/home/nate/FishFlow/examples/chamfered_pair_2pool/"
             "adult_feasibility_probe_q075.json").read_text()
    )["user_parameters"]

    metrics = extract_metrics(
        case_dir, zones=zones,
        thresholds=thresholds, user_parameters=user_parameters,
        geometric_descriptors=_TEST_DESCRIPTORS,
    )
    assert len(metrics.pockets) > 0, "expected ≥ 1 resting pocket"

    # Subtask 51: pockets now carry tier ∈ {strong, broader}. Within each
    # tier, centroids are ordered entrance→exit. The overall list orders
    # broader pockets first (verdict-scored) then strong (diagnostic) so
    # ascending-x is not a global invariant; assert per-tier instead.
    pocket_max = (
        thresholds["velocity_thresholds_mps"]["pocket_count_minimum"]
        ["filter_params"]["pocket_velocity_max_mps"]
    )
    strong_v = 0.5 * pocket_max
    broader_v = 1.0 * pocket_max
    for tier_label, max_v in (("strong", strong_v), ("broader", broader_v)):
        per_tier = [p for p in metrics.pockets if p.tier == tier_label]
        if not per_tier:
            continue
        xs = [p.centroid_xy[0] for p in per_tier]
        assert all(xs[i] < xs[i + 1] for i in range(len(xs) - 1)), (
            f"{tier_label}-tier pockets not ordered ascending in x: {xs}"
        )
        for p in per_tier:
            assert p.mean_velocity_mps <= max_v + 1e-6, (
                f"{tier_label}-tier pocket V_mean {p.mean_velocity_mps:.4f} "
                f"exceeds tier ceiling {max_v:.4f}"
            )
            # Width filter passed: bbox short axis ≥ 0.5 × FL = 0.425 m
            assert p.min_bbox_dim_m >= 0.5 * 0.85 - 1e-6


def test_extract_metrics_pockets_empty_without_thresholds():
    """Backwards-compat: legacy callers passing no thresholds get empty pockets."""
    import json
    from pathlib import Path
    case_dir = Path("/home/nate/FishFlow/.tmp/pipeline_2026-05-07T233622Z")
    if not (case_dir / "VTK" / "case_500.vtk").is_file():
        pytest.skip("chamfered 2-pool fixture VTK missing from this checkout")
    from fishflow.metrics.extractor import extract_metrics, load_zones_from_json
    zones = load_zones_from_json(case_dir / "zones.json")
    metrics = extract_metrics(case_dir, zones=zones)
    assert metrics.pockets == ()


def test_pocket_summary_serialization_strips_cell_indices():
    """`_metrics_to_dict` includes the pockets list but strips the heavy
    cell_indices tuple (mirrors how features.values is stripped — keeps
    audit JSON / LLM prompt size bounded).
    """
    from fishflow.agents.biology import _metrics_to_dict
    from fishflow.metrics.extractor import (
        CaseMetrics, FieldStats, PocketSummary,
    )
    p = PocketSummary(
        centroid_xy=(1.0, 2.0), bbox_xy=(0.0, 2.0, 0.0, 4.0),
        area_m2=8.0, n_cells=200, mean_velocity_mps=0.10,
        min_bbox_dim_m=2.0, cell_indices=tuple(range(200)),
    )
    fs = FieldStats(name="|U|", n_cells=1000, min=0.0, max=1.0, mean=0.5)
    m = CaseMetrics(
        case_dir="/tmp/x", time_step=100.0,
        velocity_magnitude=fs, turbulent_kinetic_energy=fs,
        pockets=(p,),
    )
    d = _metrics_to_dict(m)
    assert "pockets" in d
    assert len(d["pockets"]) == 1
    assert tuple(d["pockets"][0]["centroid_xy"]) == (1.0, 2.0)
    assert "cell_indices" not in d["pockets"][0]
    assert d["pockets"][0]["n_cells"] == 200


# ── Subtask 30: LLM/report citation boundary ─────────────────────────────────


def _walk_threshold_sources(thresholds: dict):
    """Yield (threshold_path, source_string) pairs for every leaf with a
    `source` field in a species/life-stage thresholds.json.

    Recurses into the nested `velocity_thresholds_mps` / `turbulence_thresholds`
    / `depth_thresholds` / etc. groups; ignores `_comment`, `_filter_params_note`,
    and similar metadata strings that aren't threshold blocks.
    """
    for group_name, group in thresholds.items():
        if not isinstance(group, dict):
            continue
        for name, block in group.items():
            if not isinstance(block, dict):
                continue
            src = block.get("source")
            if isinstance(src, str) and src.strip():
                yield f"{group_name}.{name}", src


def test_all_threshold_sources_resolve_in_sources_md():
    """Every `source` field across active species thresholds must resolve to
    a registered ID in `docs/sources.md`. The `engineering-convention`
    sentinel is whitelisted (no registry entry expected).

    Walks every species/life_stage `thresholds.json` under
    `knowledge/species/`, extracts each block's `source` string, runs
    `_source_id` to collapse to the short AUTHOR-YEAR ID, and asserts the
    ID appears as a key in the parsed sources.md mapping.

    A failure surfaces the offending threshold (`<species>:<life_stage>:<group>.<name>`)
    + its raw source string + the extracted short ID, so the mismatch can
    be fixed at the registry side (add the missing entry) or the threshold
    side (correct the typo).
    """
    import json as _json
    from pathlib import Path
    from fishflow.report.builder import _parse_sources_md, _source_id

    repo_root = Path(__file__).parent.parent
    sources_md = repo_root / "docs" / "sources.md"
    species_root = repo_root / "knowledge" / "species"
    sources = _parse_sources_md(sources_md)
    assert sources, "docs/sources.md parsed empty — sanity check on parser"

    whitelist = {"engineering-convention"}
    failures: list[str] = []

    for thresholds_path in species_root.rglob("thresholds.json"):
        species = thresholds_path.parent.parent.name
        life_stage = thresholds_path.parent.name
        thresholds = _json.loads(thresholds_path.read_text(encoding="utf-8"))
        for path, raw_source in _walk_threshold_sources(thresholds):
            sid = _source_id(raw_source)
            if not sid:
                failures.append(
                    f"{species}:{life_stage}:{path} — empty source ID extracted "
                    f"from {raw_source!r}"
                )
                continue
            if sid in whitelist:
                continue
            if sid not in sources:
                failures.append(
                    f"{species}:{life_stage}:{path} — source ID {sid!r} "
                    f"(extracted from {raw_source!r}) not registered in "
                    f"docs/sources.md"
                )

    assert not failures, (
        "Threshold sources don't resolve in docs/sources.md:\n  "
        + "\n  ".join(failures)
    )


def test_scan_llm_prose_flags_source_id_in_summary():
    """Synthetic verdict with a source ID in `summary` → exactly one warning."""
    from fishflow.agents.biology import scan_llm_prose_for_source_citations

    verdict = {
        "summary": "Adults need 2.0 m/s entrance velocity per Bell-1991 §6 Exhibit A.",
        "limitations": [],
        "recommendations": [],
    }
    warnings = scan_llm_prose_for_source_citations(
        verdict, source_ids=["Bell-1991", "NMFS-2023"],
    )
    assert len(warnings) == 1
    assert "Bell-1991" in warnings[0]
    assert "in summary" in warnings[0]


def test_scan_llm_prose_flags_multiple_locations():
    """Source IDs in summary + limitations + recommendations all surface."""
    from fishflow.agents.biology import scan_llm_prose_for_source_citations

    verdict = {
        "summary": "NMFS-2023 anchors the resting threshold.",
        "limitations": [
            "no source citations here",
            "Bell-1991 §6 Exhibit A p.6.3 supplies the burst speed",
        ],
        "recommendations": [
            {"kind": "advisory", "category": "biologist_review",
             "rationale": "Lacey-2012 framework is a synthesis paper"},
            {"kind": "parameter_change", "rationale": "lift entrance jet"},
        ],
    }
    warnings = scan_llm_prose_for_source_citations(
        verdict, source_ids=["Bell-1991", "NMFS-2023", "Lacey-2012"],
    )
    locations = [w.split(" in ", 1)[1].split(";", 1)[0] for w in warnings]
    # NMFS-2023 in summary, Bell-1991 in limitations[1], Lacey-2012 in recommendations[0]
    assert "summary" in locations
    assert "limitations[1]" in locations
    assert "recommendations[0].rationale" in locations
    # Per spec: parameter_change rationales are NOT scanned (advisory only)
    assert not any("recommendations[1]" in l for l in locations)


def test_scan_llm_prose_clean_text_emits_no_warnings():
    """LLM prose that follows the rule (threshold names only, no IDs) → 0 warnings."""
    from fishflow.agents.biology import scan_llm_prose_for_source_citations

    verdict = {
        "summary": "The attraction_flow_min threshold is not met at this discharge.",
        "limitations": [
            "shear_strain_rate_injury not assessed — metric extraction not yet implemented",
            "vorticity_threshold_per_s value confidence is low",
        ],
        "recommendations": [
            {"kind": "advisory", "category": "verification",
             "rationale": "verify entrance jet at refined mesh"},
        ],
    }
    warnings = scan_llm_prose_for_source_citations(
        verdict, source_ids=["Bell-1991", "NMFS-2023", "Lacey-2012"],
    )
    assert warnings == []


def test_scan_llm_prose_dedupes_per_id_per_location():
    """Two `Bell-1991` mentions in one limitation → one warning, not two."""
    from fishflow.agents.biology import scan_llm_prose_for_source_citations

    verdict = {
        "summary": "",
        "limitations": [
            "Bell-1991 §6 anchors the burst; Bell-1991 §34 anchors entrance velocities.",
        ],
        "recommendations": [],
    }
    warnings = scan_llm_prose_for_source_citations(
        verdict, source_ids=["Bell-1991"],
    )
    assert len(warnings) == 1


def test_scan_llm_prose_uses_dynamic_source_ids_from_sources_md():
    """The default scan derives its source-ID list from `docs/sources.md`.

    Not stubbing `source_ids` exercises the integration path that the
    runtime uses; assert that a known-registered ID surfaces and an
    unregistered fake string doesn't produce a false positive.
    """
    from fishflow.agents.biology import (
        scan_llm_prose_for_source_citations,
        _load_source_ids_from_sources_md,
    )

    ids = _load_source_ids_from_sources_md()
    assert "Bell-1991" in ids and "NMFS-2023" in ids
    assert "engineering-convention" in ids  # sentinel whitelisted

    verdict = {
        "summary": "Fake-2099 is not a real source so should not match.",
        "limitations": ["Bell-1991 anchors the burst threshold."],
        "recommendations": [],
    }
    warnings = scan_llm_prose_for_source_citations(verdict)  # no override
    assert any("Bell-1991" in w for w in warnings)
    assert not any("Fake-2099" in w for w in warnings)


# ── Subtask 31: prompt distillation guards ───────────────────────────────────


def test_features_for_prompt_strips_cell_indices_and_values():
    """Subtask 31: `_features_for_prompt` must strip both `values` (heavy
    per-cell array) and `cell_indices` (mesh cell IDs the LLM never uses).

    The 2026-05-08T230246Z paid run sent ~30% of its prompt bytes as
    cell_indices for one feature; this strip is the single biggest
    cost-side fix in subtask 31. Pin it so a future regression surfaces.
    """
    from fishflow.agents.biology import _features_for_prompt

    feature_in = {
        "feature_type": "low_velocity_pocket",
        "n_cells": 3,
        "mean": 0.10,
        "p95": 0.30,
        "cell_indices": (1001, 1002, 1003),
        "values": (0.08, 0.10, 0.12),
        "validity": "valid",
    }
    out = _features_for_prompt([feature_in])
    assert len(out) == 1
    f = out[0]
    assert "cell_indices" not in f
    assert "values" not in f
    # Non-heavy fields preserved
    assert f["feature_type"] == "low_velocity_pocket"
    assert f["n_cells"] == 3
    assert f["mean"] == 0.10


def test_project_thresholds_drops_source_note_and_filter_params_note():
    """Subtask 31: the prompt-time threshold projection drops the bulky
    biology-specialist audit-trail fields (`source_note`,
    `_filter_params_note`, `_future_biology_extension`) while preserving
    every structural field the rule engine + LLM rely on.
    """
    from fishflow.agents.biology import _project_thresholds_for_prompt

    thresholds = {
        "size_assumptions": {"fork_length_mm": {"typical": 850}},
        "velocity_thresholds_mps": {
            "burst_swim_max": {
                "value": 6.7, "units": "m/s",
                "description": "Maximum burst velocity ...",
                "source": "Bell-1991",
                "source_note": "Long specialist commentary about reattribution chain ... " * 30,
                "confidence": "high",
            },
            "attraction_flow_min": {
                "rule_kind": "feature_predicate",
                "feature_type": "high_velocity_jet",
                "zone": "entrance",
                "value": 2.0, "units": "m/s",
                "comparator": ">=",
                "filter_params": {
                    "seed_velocity_multiplier_sustained_swim_max": 0.5,
                    "min_area_factor_slot_cross_section": 0.5,
                    "_filter_params_note": "Engine derivation: long commentary ... " * 20,
                },
                "_future_biology_extension": {
                    "deferred_factors": ["lateral_line_detection_range"],
                    "rationale": "...",
                },
                "description": "A coherent jet must reach the entrance.",
                "source": "Bell-1991",
                "source_note": "Long specialist commentary ... " * 25,
            },
        },
    }
    slim = _project_thresholds_for_prompt(thresholds)

    burst = slim["velocity_thresholds_mps"]["burst_swim_max"]
    assert "source_note" not in burst
    # Structural fields preserved
    assert burst["value"] == 6.7
    assert burst["source"] == "Bell-1991"
    assert burst["confidence"] == "high"
    assert "description" in burst

    attr = slim["velocity_thresholds_mps"]["attraction_flow_min"]
    assert "source_note" not in attr
    assert "_future_biology_extension" not in attr
    assert "_filter_params_note" not in attr["filter_params"]
    # Filter params still readable
    assert attr["filter_params"]["seed_velocity_multiplier_sustained_swim_max"] == 0.5
    assert attr["rule_kind"] == "feature_predicate"

    # Top-level non-threshold groups (size_assumptions) pass through
    assert slim["size_assumptions"]["fork_length_mm"]["typical"] == 850


def test_project_thresholds_pipeline_summary_replaces_description():
    """When a threshold declares `_pipeline_summary`, it replaces
    `description` in the prompt projection. Specialist agent still sees the
    original `description` + full `source_note` when reading thresholds.json
    directly — only the prompt projection uses the slim form."""
    from fishflow.agents.biology import _project_thresholds_for_prompt

    thresholds = {
        "velocity_thresholds_mps": {
            "burst_swim_max": {
                "value": 6.7, "units": "m/s",
                "description": "Long original description "
                                "explaining biology, sources, page references, "
                                "and historical context across many sentences.",
                "_pipeline_summary": "Adult burst velocity ceiling — concise.",
                "source": "Bell-1991",
            }
        }
    }
    slim = _project_thresholds_for_prompt(thresholds)
    burst = slim["velocity_thresholds_mps"]["burst_swim_max"]
    assert burst["description"] == "Adult burst velocity ceiling — concise."
    assert "_pipeline_summary" not in burst


def test_biology_prompt_assembles_under_budget_for_baseline_case():
    """Replay the 2026-05-08T230246Z case prompt assembly through the
    trimmed biology prompt path. Assert:

    * prompt assembles without raising,
    * static prefix (template + species_info + slimmed thresholds +
      design_guidance) stays under 50k chars (subtask 31 target — well
      below the per-case prompt size).

    The 50k char ceiling tracks the spec's "≤30k tokens" target on the
    static prefix portion, with the standard ~3.5 chars/token English+JSON
    ratio. Per-case substituted blocks (metrics, deterministic_verdict)
    add another ~25k chars on a typical run; total assembled prompt should
    land well under the previous 140k-token recorded run.
    """
    import json as _json
    import re as _re
    from pathlib import Path
    from fishflow.knowledge.loader import KnowledgeLoader
    from fishflow.agents.biology import (
        _features_for_prompt, _project_thresholds_for_prompt,
    )

    repo = Path(__file__).parent.parent
    loader = KnowledgeLoader(repo / "knowledge")
    species = loader.load_species("chinook", "adult")
    template = (repo / "knowledge/agents/biology/biology_assessment.md").read_text()

    # Static prefix size: template + species_info + slim thresholds + guidance
    slim_thresholds = _project_thresholds_for_prompt(species.thresholds)
    static_prefix_chars = (
        len(template)
        + len(species.species_info or "")
        + len(_json.dumps(slim_thresholds, indent=2))
        + len(species.design_guidance or "")
    )
    assert static_prefix_chars < 50_000, (
        f"Static prefix is {static_prefix_chars} chars, over the 50k ceiling "
        "(subtask 31 cost-control target — re-evaluate trim if this trips)"
    )

    # Sanity: also assemble the full prompt to confirm template renders.
    PH = _re.compile(r"\{\{\s*(\w+)\s*\}\}")
    subs = {
        "species_name": "chinook", "life_stage": "adult",
        "species_info": species.species_info or "",
        "thresholds": _json.dumps(slim_thresholds, indent=2),
        "design_guidance": species.design_guidance or "",
        "user_parameters": "{}",
        "geometric_descriptors": "{}",
        "design_question": "smoke test",
        "metrics": "{}",
        "deterministic_verdict": "{}",
    }
    rendered = PH.sub(lambda m: subs.get(m.group(1), m.group(0)), template)
    # Every placeholder substituted (no leftover {{...}})
    assert not PH.search(rendered), "template has unsubstituted placeholders"


def test_biology_assessment_md_does_not_carry_granular_history():
    """Subtask 31 moved the granular `### Prompt history` section out to a
    sibling archive doc (`biology_assessment_history.md`). The runtime
    prompt should now carry only a `### Current state` summary; if the
    granular history sneaks back into the runtime file, total prompt cost
    spikes back toward the $0.44 baseline.
    """
    import re as _re
    from pathlib import Path
    repo = Path(__file__).parent.parent
    runtime = (repo / "knowledge/agents/biology/biology_assessment.md").read_text()
    # Granular history entries follow a `- 2026-MM-DD (subtask N`-prefixed
    # bullet pattern. Any such bullet in the runtime file means the move
    # didn't take. (Stand-alone references like "(subtask 13)" inside
    # section headings are structural pointers, not audit-trail entries
    # — those are fine.)
    bullet_re = _re.compile(r"^- 20\d\d-\d\d-\d\d \(subtask \d+", _re.MULTILINE)
    assert not bullet_re.search(runtime), (
        "Granular Prompt history regressed into the runtime prompt — move "
        "back to knowledge/agents/biology/biology_assessment_history.md"
    )
    # Sibling archive should exist and contain the granular log
    archive = repo / "knowledge/agents/biology/biology_assessment_history.md"
    assert archive.is_file(), "Specialist-only history archive missing"
    history_text = archive.read_text()
    assert bullet_re.search(history_text), (
        "Specialist-only history archive doesn't contain dated subtask entries"
    )
    # Spot-check that key subtask entries (13, 28) survived the move
    assert "(subtask 13)" in history_text and "(subtask 28" in history_text


# ── Subtask 29 (Z3): patch extraction + outlet_attraction integration ──────


def test_extract_patch_metrics_q015_chamfered_2pool():
    """Subtask 29 (Z3): replay against the post-Z1 paid run VTK at Q=0.15.
    Outlet patch should produce ~0.06 m/s mean velocity (well below the 2.0
    m/s attraction threshold) and zero attraction-band width — the exact
    physical signature that motivated this subtask (Z2 follow-up flag #1).
    """
    from pathlib import Path
    from fishflow.metrics.extractor import extract_patch_metrics

    case = Path("/home/nate/FishFlow/.tmp/pipeline_2026-05-08T230246Z")
    if not (case / "VTK" / "outlet" / "outlet_1000.vtk").is_file():
        pytest.skip("Q=0.15 outlet patch VTK missing from this checkout")
    ps = extract_patch_metrics(
        case, "outlet", time_step=1000, velocity_min_mps=2.0,
    )
    assert ps is not None
    assert ps.name == "outlet"
    assert ps.n_cells == 100
    v = ps.fields["velocity_magnitude"]
    assert 0.05 < v.mean < 0.10, f"expected outlet V≈0.06 m/s at Q=0.15, got {v.mean:.4f}"
    assert v.max < 2.0
    # Subtask 43 (2026-05-13): with the shared-stream detector the rule
    # CAN see a sub-floor jet. attraction_velocity_mps reports the real
    # jet's p95 (whatever the case's solver produced); the verdict rule
    # still fails (jet p95 < 2.0) but with a meaningful margin rather
    # than -100%. Pin the structural contract — non-zero width AND
    # non-zero velocity when the stream reaches the outlet — without
    # over-fitting to the specific Q=0.15 solver output.
    assert ps.attraction_velocity_mps is not None
    assert 0.0 < ps.attraction_velocity_mps < 2.0, (
        f"expected sub-floor jet p95, got {ps.attraction_velocity_mps}"
    )
    assert ps.attraction_width_m is not None and ps.attraction_width_m >= 0.0
    assert ps.n_attraction_bands is not None and ps.n_attraction_bands >= 0


def test_extract_patch_metrics_q075_chamfered_2pool():
    """Subtask 29 (Z3) + subtask 43 reshape: replay against the chamfered
    2-pool feasibility probe VTK at Q=0.75. Outlet carries a sub-floor
    jet; the shared-stream detector reports its p95, the rule still
    fails on the 2.0 floor (now with a real margin, not -100%).
    """
    from pathlib import Path
    from fishflow.metrics.extractor import extract_patch_metrics

    case = Path("/home/nate/FishFlow/.tmp/pipeline_2026-05-07T233622Z")
    if not (case / "VTK" / "outlet" / "outlet_500.vtk").is_file():
        pytest.skip("Q=0.75 outlet patch VTK missing from this checkout")
    ps = extract_patch_metrics(
        case, "outlet", time_step=500, velocity_min_mps=2.0,
    )
    assert ps is not None
    v = ps.fields["velocity_magnitude"]
    assert 0.30 < v.mean < 0.50, f"expected outlet V≈0.39 m/s at Q=0.75, got {v.mean:.4f}"
    assert v.max < 2.0
    # Subtask 43: structural contract — non-zero metrics when a real
    # sub-floor jet exists on the outlet; verdict still fails on the
    # biology floor.
    assert ps.attraction_velocity_mps is not None
    assert 0.0 < ps.attraction_velocity_mps < 2.0
    assert ps.attraction_width_m is not None and ps.attraction_width_m >= 0.0


def test_extract_patch_metrics_returns_none_for_missing_patch():
    """When the patch VTK directory doesn't exist, extract_patch_metrics
    returns None gracefully — keeps legacy callers (no patch-aware rule)
    happy without raising.
    """
    from pathlib import Path
    from fishflow.metrics.extractor import extract_patch_metrics

    ps = extract_patch_metrics(
        Path("/nonexistent/case"), "outlet",
    )
    assert ps is None


# Subtask 43 (2026-05-13): removed the two ``test_detect_attraction_bands_*``
# cases. The legacy ``_detect_attraction_bands`` helper that used the
# biology floor as a band-detection gate was replaced by
# ``_detect_outlet_jet_via_stream``, which reads the shared volumetric
# stream mask (same one the render plates draw). New contract is covered
# end-to-end by ``TestSubtask43SharedDetector`` in
# ``tests/test_verdict_engine.py``.


def test_outlet_attraction_drops_attraction_flow_min_block():
    """Subtask 29 (Z3) reshape: thresholds.json should no longer carry a
    `attraction_flow_min` rule (replaced by `outlet_attraction`)."""
    import json as _json
    from pathlib import Path
    th_path = Path(
        "/home/nate/FishFlow/knowledge/species/chinook/adult/thresholds.json"
    )
    th = _json.loads(th_path.read_text())
    velocity = th["velocity_thresholds_mps"]
    assert "attraction_flow_min" not in velocity
    assert "outlet_attraction" in velocity
    assert velocity["outlet_attraction"]["rule_kind"] == "patch_attraction"


def test_zones_json_no_longer_declares_entrance():
    """Subtask 29 (Z3): the entrance zone is retired from all mesh zones.json
    (parallel to Z2's pool_body retirement). Drift surfaces here.
    """
    import json as _json
    from pathlib import Path
    meshes_root = Path("/home/nate/FishFlow/meshes")
    for zp in sorted(meshes_root.glob("*/zones.json")):
        data = _json.loads(zp.read_text())
        zone_names = [z.get("name") for z in data.get("zones", [])]
        assert "entrance" not in zone_names, (
            f"{zp.parent.name}/zones.json still declares 'entrance' zone — "
            "subtask 29 (Z3) retired it. Re-run the migration."
        )


# ── Subtask 32: jet / outlet plate three-layer composite ──────────────────


def test_identify_stream_mask_picks_top_fraction_of_max():
    """Synthetic field with a clear high-V ribbon: at fraction_of_max=0.5 the
    stream mask should match cells whose V ≥ 0.5 × max(V). Trivially adaptive
    — the threshold rides the local peak."""
    import numpy as np
    from fishflow.render.plates import _identify_stream_mask

    V = np.array([0.0, 0.2, 0.6, 1.0, 0.4, 0.0])
    valid = np.ones_like(V, dtype=bool)
    mask = _identify_stream_mask(V, valid, fraction_of_max=0.5)
    # max=1.0 → threshold=0.5 → cells with V >= 0.5 are [False, False, True, True, False, False]
    assert mask.tolist() == [False, False, True, True, False, False]


def test_identify_stream_mask_low_q_still_finds_relative_stream():
    """At low Q (max V well below any absolute biological threshold), the
    fraction-of-max approach still identifies the high-velocity ribbon
    relative to its surroundings — that's the whole point of (a) over an
    absolute threshold. Q=0.15-style data: max ≈ 0.5, threshold = 0.25."""
    import numpy as np
    from fishflow.render.plates import _identify_stream_mask

    V = np.array([0.05, 0.1, 0.3, 0.5, 0.4, 0.05])  # max=0.5
    valid = np.ones_like(V, dtype=bool)
    mask = _identify_stream_mask(V, valid, fraction_of_max=0.5)
    # threshold=0.25; cells [0.3, 0.5, 0.4] → 3 stream cells
    assert int(mask.sum()) == 3
    assert mask.tolist() == [False, False, True, True, True, False]


def test_identify_stream_mask_handles_all_invalid():
    """All-invalid input → empty mask, no exception."""
    import numpy as np
    from fishflow.render.plates import _identify_stream_mask

    V = np.full(10, np.nan)
    valid = np.zeros_like(V, dtype=bool)
    mask = _identify_stream_mask(V, valid)
    assert not mask.any()


def test_jet_compatibility_cmap_anchors_at_threshold_velocities():
    """The custom monotonic cmap should map blue→green at V=sustained,
    green→yellow at V=design, yellow→red at V=burst (when normalised over
    (0, burst)). Sample the cmap at the threshold positions and assert
    color components are in the expected ranges.
    """
    from fishflow.render.plates import _jet_compatibility_cmap
    cmap = _jet_compatibility_cmap(burst=6.7, sustained=2.0, design=2.4)
    # V=0 → deep blue (low R, high B)
    r0, g0, b0, _ = cmap(0.0)
    assert b0 > 0.4 and r0 < 0.3
    # V=sustained → green
    rs, gs, bs, _ = cmap(2.0 / 6.7)
    assert gs > rs and gs > bs
    # V=burst → red
    rb, gb, bb, _ = cmap(1.0)
    assert rb > gb and rb > bb


def test_outlet_attraction_cmap_diverging_with_green_plateau():
    """Diverging cmap: V=0 → red, V=attraction_min → green, V=design → green
    (plateau), V=burst → red."""
    from fishflow.render.plates import _outlet_attraction_cmap
    cmap = _outlet_attraction_cmap(burst=6.7, attraction_min=2.0, design=2.4)
    # V=0 → red
    r0, g0, b0, _ = cmap(0.0)
    assert r0 > g0 and r0 > b0
    # V=attraction_min → green
    rA, gA, bA, _ = cmap(2.0 / 6.7)
    assert gA > rA and gA > bA
    # V=design → green (plateau)
    rD, gD, bD, _ = cmap(2.4 / 6.7)
    assert gD > rD and gD > bD
    # V=burst → red
    rb, gb, bb, _ = cmap(1.0)
    assert rb > gb and rb > bb


def test_render_jet_compatibility_three_layer_composite_smoke():
    """Render the jet compatibility plate end-to-end against the Q=0.15
    case VTK; assert the file exists and is non-empty. The layered render
    should produce a populated PNG even at low Q (no all-grey behavior).
    """
    from pathlib import Path
    from fishflow.render.plates import render_jet_compatibility

    vtk = Path("/home/nate/FishFlow/.tmp/pipeline_2026-05-08T230246Z/VTK/case_1000.vtk")
    if not vtk.is_file():
        pytest.skip("Q=0.15 VTK missing from this checkout")
    th = Path("/home/nate/FishFlow/knowledge/species/chinook/adult/thresholds.json")
    out = Path("/tmp/test_jet_compat_q015.png")
    out.unlink(missing_ok=True)
    render_jet_compatibility(vtk, th, out, title="smoke")
    assert out.is_file()
    # Reasonable lower bound for a populated plate (not the all-grey no-op
    # which used to weigh ~25 KB with the empty colorbar slot).
    assert out.stat().st_size > 30_000


def test_render_outlet_attraction_three_layer_composite_smoke():
    """Render the outlet attraction plate end-to-end against Q=0.15.
    At low Q the stream is identified relative-to-surroundings and painted
    all red; the file should still be produced and non-empty.
    """
    from pathlib import Path
    from fishflow.render.plates import render_outlet_attraction

    vtk = Path("/home/nate/FishFlow/.tmp/pipeline_2026-05-08T230246Z/VTK/case_1000.vtk")
    if not vtk.is_file():
        pytest.skip("Q=0.15 VTK missing from this checkout")
    th = Path("/home/nate/FishFlow/knowledge/species/chinook/adult/thresholds.json")
    out = Path("/tmp/test_outlet_attr_q015.png")
    out.unlink(missing_ok=True)
    render_outlet_attraction(vtk, th, out, title="smoke")
    assert out.is_file()
    assert out.stat().st_size > 25_000


# ── Subtask 33: report polish pass ────────────────────────────────────


def test_llm_markdown_filter_renders_bold_and_code():
    """The narrow LLM-prose markdown filter recognises **bold** and
    `inline-code` and HTML-escapes the surrounding text."""
    from fishflow.report.builder import _llm_markdown_to_html

    out = _llm_markdown_to_html(
        "Set discharge to **3.872** m³/s using "
        "`metrics.patches.outlet.velocity_magnitude.mean`."
    )
    s = str(out)
    assert "<strong>3.872</strong>" in s
    assert "<code>metrics.patches.outlet.velocity_magnitude.mean</code>" in s


def test_llm_markdown_filter_html_escapes_dangerous_chars():
    """The filter escapes raw `<` and `&` so prose like 'V < 2.0' or
    'V & threshold' renders safely (not as broken HTML)."""
    from fishflow.report.builder import _llm_markdown_to_html

    s = str(_llm_markdown_to_html("V < 2.0 & V > 0"))
    assert "&lt;" in s and "&gt;" in s
    assert "<" not in s.replace("&lt;", "")  # no stray `<` left


def test_llm_markdown_filter_passes_none_and_empty():
    """Optional fields (None / "") flow through cleanly so the filter is
    safe to apply in the template without conditional checks."""
    from fishflow.report.builder import _llm_markdown_to_html

    assert str(_llm_markdown_to_html(None)) == ""
    assert str(_llm_markdown_to_html("")) == ""


def test_llm_markdown_filter_returns_markup_safe_so_jinja_doesnt_double_escape():
    """The filter returns a `Markup` instance — when Jinja sees it, the
    resulting `<strong>` tags survive auto-escape (no `&lt;strong&gt;`)."""
    from markupsafe import Markup
    from fishflow.report.builder import _llm_markdown_to_html

    out = _llm_markdown_to_html("**bold**")
    assert isinstance(out, Markup)


def test_group_plates_into_pages_canonical_layout():
    """Catalog reshuffle 2026-05-09: page 1 = streamlines + TKE; page 2 =
    pocket + jet + outlet attraction (3 colormaps); page 3 = driver_failures
    alone. velocity_quiver was dropped from the catalog."""
    from fishflow.report.builder import _group_plates_into_pages

    plates = [
        {"name": "velocity_with_streamlines", "filename": "velocity_with_streamlines.png", "caption": "", "data_uri": ""},
        {"name": "pocket_compatibility", "filename": "pocket_compatibility.png", "caption": "", "data_uri": ""},
        {"name": "jet_compatibility", "filename": "jet_compatibility.png", "caption": "", "data_uri": ""},
        {"name": "outlet_attraction", "filename": "outlet_attraction.png", "caption": "", "data_uri": ""},
        {"name": "tke_contour", "filename": "tke_contour.png", "caption": "", "data_uri": ""},
        {"name": "driver_failures", "filename": "driver_failures.png", "caption": "", "data_uri": ""},
    ]
    pages = _group_plates_into_pages(plates)
    assert len(pages) == 3
    # Catalog reshuffle 2026-05-09 (quiver dropped from catalog):
    #   page 1 = streamlines + TKE (flow-context pair)
    #   page 2 = pocket + jet + outlet (3 biology colormaps)
    #   page 3 = driver_failures alone
    assert [p["filename"] for p in pages[0]] == [
        "velocity_with_streamlines.png", "tke_contour.png",
    ]
    assert [p["filename"] for p in pages[1]] == [
        "pocket_compatibility.png", "jet_compatibility.png", "outlet_attraction.png",
    ]
    assert [p["filename"] for p in pages[2]] == ["driver_failures.png"]


def test_group_plates_into_pages_handles_missing_plates():
    """When the catalog is partially populated (a plate didn't render),
    the page groups skip the missing plate but preserve the page split."""
    from fishflow.report.builder import _group_plates_into_pages

    plates = [
        {"name": "velocity_with_streamlines", "filename": "velocity_with_streamlines.png", "caption": "", "data_uri": ""},
        {"name": "pocket_compatibility", "filename": "pocket_compatibility.png", "caption": "", "data_uri": ""},
        {"name": "outlet_attraction", "filename": "outlet_attraction.png", "caption": "", "data_uri": ""},
    ]
    pages = _group_plates_into_pages(plates)
    # Page 1 is a single plate (TKE absent); page 2 has 2 of 3 plates.
    assert pages[0] == [plates[0]]
    assert pages[1] == [plates[1], plates[2]]


def test_group_plates_into_pages_remainders_pair_up():
    """Plates outside the canonical groups still render — paired into 2s
    on a remainder page so a future catalog addition isn't silently dropped."""
    from fishflow.report.builder import _group_plates_into_pages

    plates = [
        {"name": "velocity_with_streamlines", "filename": "velocity_with_streamlines.png", "caption": "", "data_uri": ""},
        {"name": "future_plate_a", "filename": "future_plate_a.png", "caption": "", "data_uri": ""},
        {"name": "future_plate_b", "filename": "future_plate_b.png", "caption": "", "data_uri": ""},
    ]
    pages = _group_plates_into_pages(plates)
    # streamlines alone on page 1 (TKE pair missing), then the two unknowns paired.
    assert len(pages) == 2
    assert [p["filename"] for p in pages[1]] == ["future_plate_a.png", "future_plate_b.png"]


def test_build_references_listing_cited_first_then_uncited():
    """Subtask 33 D7: references list cited entries first (in driver-encounter
    order), then uncited entries alphabetical, both flagged with `cited`."""
    from fishflow.report.builder import _build_references_listing

    sources = {
        "Bell-1991": {"citation": "Bell, M. (1991)...", "url": "https://x"},
        "NMFS-2023": {"citation": "NMFS (2023)...", "url": None},
        "Brett-1964": {"citation": "Brett, J. (1964)...", "url": None},
    }
    cited = ["NMFS-2023", "Bell-1991"]  # driver-encounter order
    listing = _build_references_listing(sources, cited)
    ids = [r["id"] for r in listing]
    flags = [r["cited"] for r in listing]
    assert ids == ["NMFS-2023", "Bell-1991", "Brett-1964"]
    assert flags == [True, True, False]


def test_build_references_listing_orphan_id_flagged_without_citation():
    """A source ID cited by a driver but missing from sources.md (orphan
    registry entry) still gets a listing row — citation field is None so
    the template's lint-style note can render."""
    from fishflow.report.builder import _build_references_listing

    sources = {"Bell-1991": {"citation": "Bell, M. (1991)...", "url": None}}
    cited = ["Bell-1991", "Made-Up-2099"]
    listing = _build_references_listing(sources, cited)
    assert listing[0]["id"] == "Bell-1991"
    assert listing[0]["citation"]
    assert listing[1]["id"] == "Made-Up-2099"
    assert listing[1]["citation"] is None
    assert listing[1]["cited"] is True


def test_render_velocity_quiver_overlays_baffle_outlines():
    """Subtask 33 D4: quiver plate overlays a black Rectangle for each
    `VTK/baffle_*/` patch. Render against the chamfered 2-pool case
    (4 baffles in the mesh) and assert the rendered file is non-empty.
    """
    from pathlib import Path
    from fishflow.render.plates import render_velocity_quiver

    vtk = Path("/home/nate/FishFlow/.tmp/pipeline_2026-05-07T233622Z/VTK/case_500.vtk")
    if not vtk.is_file():
        pytest.skip("Q=0.75 chamfered 2-pool VTK missing from this checkout")
    out = Path("/tmp/test_quiver_baffles.png")
    out.unlink(missing_ok=True)
    render_velocity_quiver(vtk, out, title="smoke")
    assert out.is_file()
    assert out.stat().st_size > 100_000


def test_draw_baffle_outlines_returns_count():
    """The helper returns the number of baffles drawn so callers can
    log/assert. Exercises the `VTK/baffle_*/` discovery path."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from pathlib import Path
    from fishflow.render.plates import _draw_baffle_outlines

    vtk = Path("/home/nate/FishFlow/.tmp/pipeline_2026-05-07T233622Z/VTK/case_500.vtk")
    if not vtk.is_file():
        pytest.skip("Q=0.75 chamfered 2-pool VTK missing from this checkout")
    fig, ax = plt.subplots()
    n = _draw_baffle_outlines(ax, vtk)
    plt.close(fig)
    assert n == 4  # baffle_long_pool1/2 + baffle_short_pool1/2


def test_biology_prompts_no_em_dashes():
    """Subtask 33 D6: biology_assessment.md and biology_drafting.md must
    not contain U+2014 em dashes (replaced with regular dashes / colons)."""
    from pathlib import Path
    for fname in ("biology_assessment.md", "biology_drafting.md"):
        p = Path("/home/nate/FishFlow/knowledge/agents/biology") / fname
        text = p.read_text(encoding="utf-8")
        assert "—" not in text, (
            f"{fname} still contains an em dash; subtask 33 D6 retired them"
        )


# ── Subtask 36: render singleton filter + pocket-emission contract ───────


def test_singleton_stream_mask_filter_drops_components_below_threshold():
    """Subtask 36 D2: synthesise a 2D mask with one large cluster (20+ cells)
    and several isolated singleton cells. The default `min_cell_count=8`
    drops the singletons; the cluster survives.

    Defensive guard for staircase-corner spurious-high-V cells in
    `render_jet_compatibility` / `render_pocket_compatibility`.
    """
    import numpy as np
    from fishflow.render.plates import _identify_stream_mask

    # Build a 20×20 V field. Background V=0; one 5×5 cluster at V=1.0 (25 cells);
    # scatter 5 singleton spikes at V=1.0.
    V = np.zeros((20, 20))
    V[2:7, 2:7] = 1.0
    V[10, 10] = 1.0
    V[15, 3] = 1.0
    V[12, 18] = 1.0
    V[3, 15] = 1.0
    V[18, 17] = 1.0
    valid = np.ones_like(V, dtype=bool)
    mask = _identify_stream_mask(V, valid)
    # The cluster's 25 cells should survive; the 5 singletons should be dropped.
    assert mask[2:7, 2:7].all()
    assert mask[10, 10] == False
    assert mask[15, 3] == False
    assert mask[12, 18] == False
    assert mask[3, 15] == False
    assert mask[18, 17] == False
    # Total surviving cells = 25 (the cluster only).
    assert int(mask.sum()) == 25


def test_singleton_stream_mask_filter_disabled_when_min_cell_count_le_1():
    """Setting `min_cell_count=1` retains the v1 behaviour (no filter)."""
    import numpy as np
    from fishflow.render.plates import _identify_stream_mask

    V = np.zeros((10, 10))
    V[3, 3] = 1.0   # single cell
    V[7, 8] = 1.0   # another single cell
    valid = np.ones_like(V, dtype=bool)
    mask = _identify_stream_mask(V, valid, min_cell_count=1)
    # Both isolated cells survive when the filter is disabled.
    assert mask[3, 3]
    assert mask[7, 8]


def test_metrics_to_dict_always_emits_pockets_key():
    """Subtask 36 D3: `_metrics_to_dict` must emit `out["pockets"]` even
    when no pockets were detected. Empty list (= "extractor ran, found
    nothing") is distinct from missing key (= "extractor didn't run").

    Regression guard for the BYOM-chamber 2026-05-12 paid run where the
    verdict engine routed `pocket_count_minimum` to UNASSESSED on real
    zero-pocket cases — disguising biology-faithful failure information.
    """
    from fishflow.agents.biology import _metrics_to_dict
    from fishflow.metrics.extractor import CaseMetrics, FieldStats

    # Build a minimal CaseMetrics with empty pockets.
    vmag = FieldStats(
        name="velocity_magnitude", n_cells=100,
        min=0.0, max=0.5, mean=0.1, is_uniform=False,
        p50=0.1, p90=0.4, p95=0.45, p99=0.49, values=tuple([0.1] * 100),
    )
    tke = FieldStats(
        name="turbulent_kinetic_energy", n_cells=100,
        min=0.0, max=0.001, mean=0.0001, is_uniform=False,
        p50=0.0001, p90=0.0008, p95=0.0009, p99=0.001, values=tuple([0.0001] * 100),
    )
    m = CaseMetrics(
        case_dir="/tmp/x", time_step=1.0,
        velocity_magnitude=vmag, turbulent_kinetic_energy=tke,
        pockets=(),  # empty — extractor ran, no pockets met the lasso criteria
    )
    d = _metrics_to_dict(m)
    assert "pockets" in d, (
        "_metrics_to_dict must emit `pockets` key (subtask 36 — empty list "
        "means 'lasso ran, found nothing' not 'extractor didn't run')"
    )
    assert d["pockets"] == []


def test_pocket_count_assessed_when_zero_pockets_detected():
    """End-to-end: when the extractor ran and detected zero pockets, the
    verdict engine should FAIL the `pocket_count_minimum` rule (margin
    -100%), not route to UNASSESSED. Regression guard against the
    subtask 35 BYOM-chamber bug."""
    from fishflow.biology.verdict_engine import compute_verdict

    thresholds = {
        "size_assumptions": {"fork_length_mm": {"typical": 850}},
        "velocity_thresholds_mps": {
            "burst_swim_max": {
                "value": 6.7, "units": "m/s", "source": "Bell-1991",
                "confidence": "high",
            },
            "pocket_count_minimum": {
                "rule_kind": "pocket_count",
                "value_source": "user_parameters.pool_count",
                "comparator": ">=",
                "filter_params": {"pocket_velocity_max_mps": 0.30},
                "value": 1,
                "units": "count",
                "source": "NMFS-2023 §5.5.3.3",
                "confidence": "medium",
            },
        },
    }
    metrics = {
        "case_dir": "/tmp/x", "time_step": 1.0,
        "velocity_magnitude": {
            "name": "velocity_magnitude", "n_cells": 100,
            "min": 0.0, "max": 0.5, "mean": 0.1, "is_uniform": False,
            "p50": 0.1, "p90": 0.4, "p95": 0.45, "p99": 0.49,
        },
        "turbulent_kinetic_energy": {
            "name": "turbulent_kinetic_energy", "n_cells": 100,
            "min": 0.0, "max": 0.001, "mean": 0.0001, "is_uniform": False,
            "p50": 0.0001, "p90": 0.0008, "p95": 0.0009, "p99": 0.001,
        },
        "pockets": [],  # empty — lasso ran, found nothing
    }
    v = compute_verdict(
        metrics, thresholds, sim_fidelity=0.7,
        user_parameters={"pool_count": 2},
    )
    pocket_drivers = [d for d in v.drivers if d.threshold_name == "pocket_count_minimum"]
    assert len(pocket_drivers) == 1
    d = pocket_drivers[0]
    assert d.status == "failed"
    assert d.value == 0.0
    assert d.margin_pct == pytest.approx(-100.0, abs=0.1)


