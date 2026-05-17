"""Unit tests for deploy.handlers.pipeline.run helper functions.

main() itself is end-to-end and validated by the paid smoke. These
tests cover the deterministic helper surface so regressions on env
parsing / glob ordering / payload shape fail in CI rather than during a
$0.07 cloud run.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from deploy.handlers.pipeline import run as pipeline_run


# -- RunEnv parsing --------------------------------------------------------

def test_run_env_parses_all_four_required(monkeypatch) -> None:
    monkeypatch.setenv("REQUEST_ID", "r-1")
    monkeypatch.setenv("INPUT_BUCKET", "in")
    monkeypatch.setenv("OUTPUT_BUCKET", "out")
    monkeypatch.setenv("AWS_REGION", "us-west-2")
    env = pipeline_run.RunEnv.from_environ()
    assert env.request_id == "r-1"
    assert env.input_bucket == "in"
    assert env.output_bucket == "out"
    assert env.region == "us-west-2"


def test_run_env_raises_if_missing(monkeypatch) -> None:
    for var in ("REQUEST_ID", "INPUT_BUCKET", "OUTPUT_BUCKET", "AWS_REGION"):
        monkeypatch.delenv(var, raising=False)
    with pytest.raises(SystemExit):
        pipeline_run.RunEnv.from_environ()


# -- scaffold_state lookup -------------------------------------------------

def test_load_scaffold_state_reads_thresholds_json(
    tmp_path: Path, monkeypatch
) -> None:
    # Stand up a fake dev/knowledge tree.
    species_dir = tmp_path / "knowledge" / "species" / "sockeye" / "adult"
    species_dir.mkdir(parents=True)
    (species_dir / "thresholds.json").write_text(
        json.dumps({"_scaffold_state": True, "rules": {}})
    )
    monkeypatch.setattr(pipeline_run, "FISHFLOW_DEV_ROOT", tmp_path)
    assert pipeline_run.load_scaffold_state("sockeye", "adult") is True


def test_load_scaffold_state_defaults_false_when_missing(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(pipeline_run, "FISHFLOW_DEV_ROOT", tmp_path)
    assert pipeline_run.load_scaffold_state("unknown_sp", "adult") is False


def test_load_scaffold_state_defaults_false_on_parse_error(
    tmp_path: Path, monkeypatch
) -> None:
    species_dir = tmp_path / "knowledge" / "species" / "chinook" / "adult"
    species_dir.mkdir(parents=True)
    (species_dir / "thresholds.json").write_text("not json {")
    monkeypatch.setattr(pipeline_run, "FISHFLOW_DEV_ROOT", tmp_path)
    assert pipeline_run.load_scaffold_state("chinook", "adult") is False


# -- output discovery ------------------------------------------------------

def test_find_latest_outputs_picks_most_recent(
    tmp_path: Path, monkeypatch
) -> None:
    reports = tmp_path / "reports"
    assess = tmp_path / "logs" / "assess"
    reports.mkdir(parents=True)
    assess.mkdir(parents=True)

    older_report_dir = reports / "fail-100-report"
    newer_report_dir = reports / "chinook-200-report"
    older_report_dir.mkdir()
    newer_report_dir.mkdir()
    (older_report_dir / "report.pdf").write_bytes(b"old")
    (newer_report_dir / "report.pdf").write_bytes(b"new")
    # Bump mtime so newer is definitively newer (file order is unreliable)
    time.sleep(0.01)
    os.utime(newer_report_dir / "report.pdf", None)

    (assess / "2026-01-01T000000Z_assess.json").write_text("{}")
    time.sleep(0.01)
    latest_assess = assess / "2026-02-01T000000Z_assess.json"
    latest_assess.write_text("{}")
    os.utime(latest_assess, None)

    monkeypatch.setattr(pipeline_run, "FISHFLOW_DEV_ROOT", tmp_path)
    report_pdf, assess_json = pipeline_run.find_latest_outputs()
    assert report_pdf is not None and report_pdf.read_bytes() == b"new"
    assert assess_json == latest_assess


def test_find_latest_outputs_returns_none_when_empty(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(pipeline_run, "FISHFLOW_DEV_ROOT", tmp_path)
    report_pdf, assess_json = pipeline_run.find_latest_outputs()
    assert report_pdf is None
    assert assess_json is None


# -- step timings collection ----------------------------------------------

def test_collect_step_timings_aggregates_all_steps(
    tmp_path: Path, monkeypatch
) -> None:
    logs = tmp_path / "logs"
    for step, sec in (("translate", 2.5), ("solve", 30.0), ("report", 1.1)):
        d = logs / step
        d.mkdir(parents=True)
        (d / f"20260101T000000Z_{step}_timing.json").write_text(
            json.dumps({"step": step, "wall_clock_seconds": sec})
        )
    monkeypatch.setattr(pipeline_run, "FISHFLOW_DEV_ROOT", tmp_path)
    timings = pipeline_run.collect_step_timings()
    assert timings == {"translate": 2.5, "solve": 30.0, "report": 1.1}


def test_collect_step_timings_handles_missing_dirs(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(pipeline_run, "FISHFLOW_DEV_ROOT", tmp_path)
    assert pipeline_run.collect_step_timings() == {}


# -- verdict summary extraction --------------------------------------------

def test_extract_verdict_summary_pulls_all_fields(tmp_path: Path) -> None:
    assess = tmp_path / "assess.json"
    assess.write_text(
        json.dumps(
            {
                "verdict": {
                    "verdict": "MARGINAL",
                    "confidence": 0.5,
                    "scaffold_state": True,
                    "drivers": [
                        {"_provisional": True},
                        {"_provisional": False},
                        {"_provisional": True},
                    ],
                }
            }
        )
    )
    summary = pipeline_run.extract_verdict_summary(assess)
    assert summary["verdict"] == "MARGINAL"
    assert summary["confidence"] == 0.5
    assert summary["scaffold_state"] is True
    assert summary["drivers_count"] == 3
    assert summary["provisional_drivers_count"] == 2


def test_extract_verdict_summary_handles_missing_file() -> None:
    assert pipeline_run.extract_verdict_summary(None) == {}
    assert pipeline_run.extract_verdict_summary(Path("/does/not/exist")) == {}


# -- LLM cost collection ---------------------------------------------------

def test_collect_llm_costs_sums_translate_and_assess(
    tmp_path: Path, monkeypatch
) -> None:
    logs = tmp_path / "logs"
    (logs / "translate").mkdir(parents=True)
    (logs / "assess").mkdir(parents=True)
    (logs / "translate" / "20260101T000000Z_translate.json").write_text(
        json.dumps({"llm": {"cost_usd": 0.018}})
    )
    (logs / "assess" / "20260101T000010Z_assess.json").write_text(
        json.dumps({"llm": {"cost_usd": 0.052}})
    )
    monkeypatch.setattr(pipeline_run, "FISHFLOW_DEV_ROOT", tmp_path)
    costs = pipeline_run.collect_llm_costs()
    assert costs == {"translate": 0.018, "assess": 0.052}


def test_collect_llm_costs_skips_missing_cost_field(
    tmp_path: Path, monkeypatch
) -> None:
    logs = tmp_path / "logs"
    (logs / "assess").mkdir(parents=True)
    # cost_usd=None is a valid provider response — should be skipped, not raise
    (logs / "assess" / "20260101T000000Z_assess.json").write_text(
        json.dumps({"llm": {"cost_usd": None}})
    )
    monkeypatch.setattr(pipeline_run, "FISHFLOW_DEV_ROOT", tmp_path)
    assert pipeline_run.collect_llm_costs() == {}


# -- _run_meta.json shape --------------------------------------------------

def test_build_run_meta_shape() -> None:
    run_env = pipeline_run.RunEnv(
        request_id="r-1",
        input_bucket="in",
        output_bucket="out",
        region="us-west-2",
    )
    input_meta = {
        "carbon_intensity_gco2_per_kwh": 180.0,
        "zone": "US-NW-BPAT",
        "region": "us-west-2",
    }
    timings = {"solve": 30.0}
    llm_costs = {"translate": 0.02, "assess": 0.05}
    verdict_summary = {"verdict": "FISH_FRIENDLY", "confidence": 0.85}
    meta = pipeline_run.build_run_meta(
        run_env=run_env,
        input_meta=input_meta,
        timings=timings,
        llm_costs=llm_costs,
        verdict_summary=verdict_summary,
        total_run_seconds=45.0,
    )
    assert meta["request_id"] == "r-1"
    assert meta["region"] == "us-west-2"
    assert meta["zone"] == "US-NW-BPAT"
    assert meta["carbon_intensity_gco2_per_kwh"] == 180.0
    assert meta["total_run_seconds"] == 45.0
    assert meta["step_timings_seconds"] == {"solve": 30.0}
    assert meta["llm_costs_usd"] == {"translate": 0.02, "assess": 0.05}
    assert meta["llm_cost_total_usd"] == pytest.approx(0.07)
    assert meta["verdict_summary"]["verdict"] == "FISH_FRIENDLY"
