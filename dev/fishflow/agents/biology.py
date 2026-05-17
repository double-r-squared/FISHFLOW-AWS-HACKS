"""Biology agent — converged CFD case + species thresholds → fish-friendliness verdict.

Three-stage architecture:

1. **Deterministic metric extraction** (fishflow.metrics.extractor) parses
   OpenFOAM field files for |U|, k, vorticity stats.
2. **Deterministic verdict computation** (fishflow.biology.verdict_engine)
   compares metrics against species thresholds and produces verdict +
   confidence + drivers + screening_only flag. The LLM cannot influence
   any of these — they are pure function of metrics + thresholds.
3. **LLM interpretation** writes the *prose* layer: recommendations,
   limitations, summary. The LLM is given the deterministic verdict as
   input and may not contradict it.

Why split the work this way:
  Past failure modes from LLM-driven verdict logic (margin_pct sign errors,
  hydraulic-relationship inversions in recommendations, lead-number
  contradictions, verdict-rule violations) were architecture problems, not
  prompt problems. Each was an attempt to coerce probabilistic LLM output
  into deterministic behavior. The fix is to do deterministic things in
  code and keep the LLM scoped to interpretive work where probabilistic
  output is appropriate.
"""

from __future__ import annotations

import dataclasses
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from fishflow.agents.translator import _PLACEHOLDER_RE, _strip_code_fences
from fishflow.biology.verdict_engine import DeterministicVerdict, compute_verdict
from fishflow.knowledge.loader import KnowledgeLoader, SpeciesKnowledge
from fishflow.llm.provider import LLMProvider, Message
from fishflow.metrics.extractor import CaseMetrics, extract_metrics


@dataclass
class BiologyVerdict:
    """Structured outcome of a Biology agent run.

    The verdict/confidence/drivers/screening_only/unassessed_thresholds fields
    are produced deterministically by the verdict engine. The recommendations/
    limitations/summary fields are interpretive prose from the LLM.
    """
    verdict: str                          # fish_friendly | marginal | not_fish_friendly
    screening_only: bool
    confidence: float
    drivers: list[dict]                   # per-threshold comparisons (from engine)
    unassessed_thresholds: list[str]      # placeholders / missing metrics (from engine)
    sim_fidelity: float                   # cap used by engine
    recommendations: list[str]
    limitations: list[str]
    summary: str
    metrics: CaseMetrics                  # what we extracted (for the run log)
    raw_response: str
    input_tokens: int
    output_tokens: int
    model: str
    cost_usd: float | None = None
    duration_seconds: float | None = None
    stop_reason: str | None = None
    # Subtask 30: source-citation drift scan over LLM prose. None when the
    # scan didn't run (legacy callers, tests stubbing the agent); empty dict
    # when it ran and found no matches.
    llm_prose_audit: dict | None = None


class BiologyAgent:
    def __init__(
        self,
        llm: LLMProvider,
        loader: KnowledgeLoader,
        species_name: str = "chinook",
        life_stage: str = "juvenile",
    ):
        self.llm = llm
        self.species: SpeciesKnowledge = loader.load_species(species_name, life_stage)
        self.prompt_template = loader.load_agent_prompt("biology", "biology_assessment")

    def assess(
        self,
        case_dir: Path | str,
        user_parameters: dict,
        design_question: str,
        max_tokens: int = 2000,
        temperature: float = 0.2,
        sim_fidelity: float = 0.7,
    ) -> BiologyVerdict:
        # Subtask 47: load STL-measured geometric descriptors from case_dir
        # so the patch_attraction width threshold and feature jet-area
        # filter source slot_width from the STL instead of user_parameters.
        from fishflow.geometry.slot_detection import (
            load_geometric_descriptors,
            to_json_dict,
        )
        descriptors = load_geometric_descriptors(case_dir)
        descriptors_dict = to_json_dict(descriptors)

        # Subtask 19b: pass thresholds + user_parameters into the extractor so
        # feature_predicate rules get their detected features. Backwards-
        # compatible: legacy callers / tests passing nothing fall through.
        metrics = extract_metrics(
            case_dir,
            thresholds=self.species.thresholds,
            user_parameters=user_parameters,
            geometric_descriptors=descriptors_dict,
        )

        # 1. Deterministic verdict — cannot be overridden by the LLM
        engine_verdict = compute_verdict(
            metrics=_metrics_to_dict(metrics),
            thresholds=self.species.thresholds,
            sim_fidelity=sim_fidelity,
            raw_values=_extract_raw_values(metrics),
            # Subtask 28: pocket_count rule reads user_parameters.biological_pool_count
            user_parameters=user_parameters,
            # Subtask 47: patch_attraction width threshold reads STL-measured slot
            geometric_descriptors=descriptors_dict,
        )

        # 2. LLM interprets the deterministic facts into prose
        prompt = self._build_prompt(
            metrics=metrics,
            engine_verdict=engine_verdict,
            user_parameters=user_parameters,
            design_question=design_question,
            geometric_descriptors=descriptors_dict,
        )
        result = self.llm.generate(
            messages=[Message(role="user", content=prompt)],
            max_tokens=max_tokens,
            temperature=temperature,
        )
        prose = _parse_response(result.text)

        # 3. Merge: engine wins on numeric verdict, LLM wins on prose.
        # Unassessed thresholds always surface in limitations (deterministically),
        # ahead of any LLM-supplied limitations, with dedupe in case the LLM
        # also mentioned them.
        llm_limitations = list(prose.get("limitations", []))
        merged_limitations = list(engine_verdict.unassessed_thresholds)
        for item in llm_limitations:
            if item not in merged_limitations:
                merged_limitations.append(item)

        # 4. Subtask 30: scan LLM prose for source-ID drift. The scan reads
        # the LLM-authored fields only — engine-supplied unassessed
        # limitations don't get scanned (they don't carry source IDs).
        # Non-blocking: warnings are logged + persisted under
        # `verdict._llm_prose_audit`; the verdict still ships.
        prose_audit = self._scan_prose_for_citations(
            summary=prose.get("summary", ""),
            limitations=llm_limitations,
            recommendations=prose.get("recommendations") or [],
        )

        return BiologyVerdict(
            verdict=engine_verdict.verdict,
            screening_only=engine_verdict.screening_only,
            confidence=engine_verdict.confidence,
            drivers=[d.to_dict() for d in engine_verdict.drivers],
            unassessed_thresholds=engine_verdict.unassessed_thresholds,
            sim_fidelity=engine_verdict.sim_fidelity,
            recommendations=prose.get("recommendations", []),
            limitations=merged_limitations,
            summary=prose.get("summary", ""),
            metrics=metrics,
            raw_response=result.text,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            model=result.model,
            cost_usd=result.cost_usd,
            duration_seconds=result.duration_seconds,
            stop_reason=result.stop_reason,
            llm_prose_audit=prose_audit,
        )

    def _scan_prose_for_citations(
        self,
        summary: str,
        limitations: list,
        recommendations: list,
    ) -> dict:
        """Run the source-citation drift scan and emit warnings to stderr.

        Returns the `verdict._llm_prose_audit` payload regardless of whether
        any matches surfaced — downstream consumers (assess JSON, lint
        tooling) can rely on the field's presence to confirm the scan ran.
        """
        verdict_shaped = {
            "summary": summary,
            "limitations": limitations,
            "recommendations": recommendations,
        }
        source_ids = _load_source_ids_from_sources_md()
        warnings = scan_llm_prose_for_source_citations(
            verdict_shaped, source_ids=source_ids,
        )
        for w in warnings:
            print(f"WARNING: {w}", file=sys.stderr)
        return _audit_block_from_warnings(warnings, source_ids)

    def _build_prompt(
        self,
        metrics: CaseMetrics,
        engine_verdict: DeterministicVerdict,
        user_parameters: dict,
        design_question: str,
        geometric_descriptors: dict | None = None,
    ) -> str:
        # Subtask 19b: strip Feature.values (heavy per-cell array) before
        # JSON-serializing into the LLM prompt — the engine path keeps
        # values for union_mean aggregation, but the LLM doesn't need them.
        # Subtask 31: also strip cell_indices (was ~30% of prompt bytes
        # for runs with large features; LLM never used them).
        metrics_dict = _metrics_to_dict(metrics)
        if "features" in metrics_dict:
            metrics_dict = dict(metrics_dict)
            metrics_dict["features"] = _features_for_prompt(metrics_dict["features"])
        # Subtask 31: project thresholds to slim form for the prompt. Drops
        # `source_note` (specialist audit trail; biology specialist agent
        # reads from disk), `_filter_params_note` (engine derivation
        # commentary), and `_future_biology_extension` (deferred-factors
        # catalog for future biology subtasks). Where a threshold declares
        # a `_pipeline_summary` field, that 1-2 sentence summary replaces
        # `description`; otherwise `description` carries through unchanged.
        slim_thresholds = _project_thresholds_for_prompt(self.species.thresholds)
        substitutions = {
            "species_name": self.species.name,
            "life_stage": self.species.life_stage,
            "species_info": self.species.species_info or "(no shared species_info.md)",
            "thresholds": json.dumps(slim_thresholds, indent=2),
            "design_guidance": self.species.design_guidance,
            "user_parameters": json.dumps(user_parameters, indent=2),
            "design_question": design_question,
            "metrics": json.dumps(metrics_dict, indent=2),
            "deterministic_verdict": json.dumps(engine_verdict.to_dict(), indent=2),
            # Subtask 47: STL-measured slot widths + chamber dimensions
            # render in the prompt alongside user_parameters so the LLM has
            # the geometric ground truth for any biology-vs-geometry framing.
            "geometric_descriptors": json.dumps(geometric_descriptors or {}, indent=2),
        }
        return _render_template(self.prompt_template, substitutions)


def _field_to_dict(fs) -> dict:
    """asdict(FieldStats) minus the heavy `values` array (kept out of JSON logs)."""
    d = dataclasses.asdict(fs)
    d.pop("values", None)
    return d


def _metrics_to_dict(m: CaseMetrics) -> dict:
    """Convert CaseMetrics to a plain dict for JSON serialization.

    Only includes fields that were actually computed. The engine treats the
    absence of a field as "not measured" — so don't add stub keys for missing
    fields (it would make unassessed_thresholds wrongly empty).

    The raw per-cell `values` tuple is stripped — it bloats the prompt and run
    logs. The engine receives raw values via the separate raw_values argument.
    """
    out = {
        "case_dir": m.case_dir,
        "time_step": m.time_step,
        "velocity_magnitude": _field_to_dict(m.velocity_magnitude),
        "turbulent_kinetic_energy": _field_to_dict(m.turbulent_kinetic_energy),
    }
    if m.omega:
        out["omega"] = _field_to_dict(m.omega)
    if m.nut:
        out["nut"] = _field_to_dict(m.nut)
    if m.pressure:
        out["pressure"] = _field_to_dict(m.pressure)
    if m.vorticity_magnitude:
        out["vorticity_magnitude"] = _field_to_dict(m.vorticity_magnitude)
    if m.q_criterion:
        out["q_criterion"] = _field_to_dict(m.q_criterion)
    if m.zones:
        out["zones"] = {
            zone_name: {field_name: _field_to_dict(fs) for field_name, fs in field_dict.items()}
            for zone_name, field_dict in m.zones.items()
        }
    # Subtask 19b — surface detected features (low_velocity_pocket /
    # high_velocity_jet) so the verdict engine can dispatch
    # rule_kind=feature_predicate rules. Each Feature is a dict; the engine
    # consumes `feature_type`, `validity`, `overlapping_zones`, the
    # per-feature stats, AND the raw `values` tuple (used by union_mean
    # aggregation). For the JSON-serialized prompt path, `values` would
    # bloat the prompt — we keep it on the engine path and strip on prompt
    # serialization in `_build_prompt` (caller-side; the engine still sees
    # the full Feature).
    if m.features:
        out["features"] = [dataclasses.asdict(f) for f in m.features]
    # Subtask 27 (Z1): surface detected pockets. Strip the heavy
    # `cell_indices` tuple from the JSON-serialized output (it bloats logs
    # and the LLM prompt — engine-side consumers can re-derive it from the
    # extractor's `metrics.pockets` if Z2 needs cell-level scoring).
    #
    # Subtask 36: ALWAYS emit `out["pockets"]` so the verdict engine can
    # distinguish "extractor ran the lasso, zero pockets meet the criteria"
    # (empty list → rule FAILS with margin -100%) from "extractor wasn't
    # asked to detect" (key absent → rule UNASSESSED). The earlier
    # `if m.pockets:` short-circuit conflated the two and produced a
    # misleading "metrics.pockets not produced" message on real
    # zero-pocket cases. The 2026-05-12 BYOM-chamber paid run hit this:
    # the staircase walls produced spurious high-velocity peaks, the
    # lasso correctly found zero strong-resting pockets, but the rule
    # routed to UNASSESSED instead of FAILED — disguising real
    # passage-failure information.
    out["pockets"] = [_pocket_to_dict(p) for p in m.pockets]
    # Subtask 29 (Z3): per-patch metrics. Verdict engine reads
    # ``metrics.patches.<name>.fields.velocity_magnitude.mean`` and
    # ``metrics.patches.<name>.attraction_width_m`` from this surface.
    # Strip the heavy per-cell `values` tuple from each FieldStats — same
    # convention as `_metrics_summary` for the persisted log.
    if m.patches:
        out["patches"] = {
            name: _patch_to_dict(ps) for name, ps in m.patches.items()
        }
    # Subtask 44 (2026-05-14): chamber-level descriptors. asdict() on the
    # frozen dataclasses produces a clean nested dict — no heavy tuples
    # to strip. None on the legacy / no-thresholds path; downstream
    # consumers (verdict prompt, report template) skip the section when
    # the key is absent.
    if m.chamber_descriptors is not None:
        out["chamber_descriptors"] = dataclasses.asdict(m.chamber_descriptors)
    # Subtask 45 (2026-05-14): chamber-type categorical label from the
    # deterministic literature-anchored categorizer. asdict produces a
    # clean dict; tuples become lists.
    if m.chamber_category is not None:
        out["chamber_category"] = dataclasses.asdict(m.chamber_category)
    return out


def _patch_to_dict(ps) -> dict:
    """asdict(PatchStats) minus the heavy per-cell `values` tuples."""
    d = dataclasses.asdict(ps)
    fields = d.get("fields") or {}
    for fname, fdict in fields.items():
        if isinstance(fdict, dict):
            fdict.pop("values", None)
    return d


def _pocket_to_dict(p) -> dict:
    """asdict(PocketSummary) minus the heavy `cell_indices` tuple."""
    d = dataclasses.asdict(p)
    d.pop("cell_indices", None)
    return d


# Fields stripped from each threshold block in `_project_thresholds_for_prompt`.
# - `source_note` and `_filter_params_note` are biology-specialist audit-trail
#   prose; they bloat the pipeline-time prompt without informing the LLM's
#   interpretive task.
# - `_future_biology_extension` is a deferred-factors catalog for future
#   biology subtasks; not load-bearing at runtime.
_PROMPT_STRIPPED_THRESHOLD_FIELDS = (
    "source_note", "_filter_params_note", "_future_biology_extension",
)


def _project_thresholds_for_prompt(thresholds: dict) -> dict:
    """Project the thresholds registry to the slim form the LLM prompt sees.

    Subtask 31: ``thresholds.json`` carries verbose ``source_note`` fields
    (biology-specialist audit trail), ``_filter_params_note`` blocks (engine
    derivation commentary), and a ``_future_biology_extension`` catalog. None
    are load-bearing for the pipeline-time agent's interpretive task — its
    job is to translate deterministic verdict drivers into prose, not to
    re-derive thresholds from sources. The projection drops those fields and,
    where a threshold declares ``_pipeline_summary`` (a 1–2 sentence essence
    of what the rule scores), substitutes that for the longer ``description``.

    The projection preserves every structural field the rule engine reads
    (`value`, `units`, `source`, `comparator`, `rule_kind`, `value_source`,
    `feature_type`, `zone`, `metric_stat`, `aggregation`, `confidence`, etc.)
    so the audit trail in the assess JSON's drivers list still cross-references
    cleanly. The full ``source_note`` stays in the on-disk thresholds.json for
    the biology-specialist agent and the report builder's References section.
    """
    out: dict = {}
    for group_name, group in thresholds.items():
        if not isinstance(group, dict):
            out[group_name] = group
            continue
        # Determine if this group looks like a threshold collection (children are
        # dicts with `value` / `rule_kind` / similar) vs a config block
        # (`size_assumptions`, `verdict_rules` — flat dicts of constants).
        has_threshold_children = any(
            isinstance(v, dict) and (
                "source" in v or "rule_kind" in v or "value" in v
            )
            for v in group.values()
        )
        if not has_threshold_children:
            out[group_name] = group
            continue
        out_group: dict = {}
        for name, block in group.items():
            if not isinstance(block, dict):
                out_group[name] = block
                continue
            slim = {
                k: v for k, v in block.items()
                if k not in _PROMPT_STRIPPED_THRESHOLD_FIELDS
            }
            if "filter_params" in slim and isinstance(slim["filter_params"], dict):
                slim["filter_params"] = {
                    k: v for k, v in slim["filter_params"].items()
                    if k != "_filter_params_note"
                }
            # `_pipeline_summary` (when authored) replaces `description` — same
            # role for the LLM, fewer tokens. Surface as `description` in the
            # projection so the prompt schema doesn't change.
            if "_pipeline_summary" in slim:
                slim["description"] = slim.pop("_pipeline_summary")
            out_group[name] = slim
        out[group_name] = out_group
    return out


def _features_for_prompt(features: list[dict]) -> list[dict]:
    """Strip the heavy per-cell arrays before injecting features into the LLM prompt.

    Subtask 31: also strips ``cell_indices`` (the LLM has no use for mesh
    cell IDs — they're for engine-side aggregation and render-side overlays).
    A single feature with ``n_cells=23116`` was contributing ~240k chars /
    ~30% of total prompt bytes through ``cell_indices`` alone in the
    2026-05-08T230246Z paid run; this strip is semantic-neutral cost
    reduction.
    """
    out = []
    for f in features:
        d = dict(f)
        d.pop("values", None)
        d.pop("cell_indices", None)
        out.append(d)
    return out


def _extract_raw_values(m: CaseMetrics) -> dict:
    """Build {field_name: tuple_of_values} for the verdict engine's vfat rules."""
    pairs = [
        ("velocity_magnitude", m.velocity_magnitude),
        ("turbulent_kinetic_energy", m.turbulent_kinetic_energy),
        ("omega", m.omega),
        ("nut", m.nut),
        ("pressure", m.pressure),
        ("vorticity_magnitude", m.vorticity_magnitude),
        ("q_criterion", m.q_criterion),
    ]
    return {name: fs.values for name, fs in pairs if fs is not None and fs.values is not None}


def _render_template(text: str, substitutions: dict[str, str]) -> str:
    """Replace {{name}} with substitutions[name]. Missing keys raise."""
    def repl(match: re.Match) -> str:
        key = match.group(1)
        if key not in substitutions:
            raise KeyError(f"prompt placeholder {{{{ {key} }}}} has no value")
        return substitutions[key]
    return _PLACEHOLDER_RE.sub(repl, text)


def _parse_response(text: str) -> dict:
    """Parse the prose JSON from the LLM response.

    The LLM's narrowed scope: recommendations, limitations, summary.
    Verdict / confidence / drivers come from the engine and the LLM cannot
    author them. If the LLM emits those keys we silently drop them.
    """
    cleaned = _strip_code_fences(text)
    try:
        obj = json.loads(cleaned)
    except json.JSONDecodeError as e:
        raise ValueError(
            f"Biology LLM response is not valid JSON: {e}\n--- response ---\n{text[:500]}"
        ) from e
    if "summary" not in obj:
        raise ValueError("Biology response missing required field: 'summary'")
    return {
        "recommendations": list(obj.get("recommendations", [])),
        "limitations": list(obj.get("limitations", [])),
        "summary": str(obj["summary"]),
    }


# ── Subtask 30: source-citation drift scan ──────────────────────────────────
#
# Hard constraint #6 in `biology_assessment.md` forbids the LLM from naming
# source IDs (`Bell-1991`, `NMFS-2023`, etc.) in `summary` / `limitations` /
# `recommendations.rationale` prose. The deterministic References section in
# the report (rendered from `docs/sources.md` + threshold registry) is the
# single canonical citation surface; LLM duplication of that data is drift.
#
# This scan is non-blocking — matches surface as warnings in the run log and
# under `verdict._llm_prose_audit` in the assess JSON. Persistent drift
# triggers a prompt revision; the deterministic verdict still ships.

# Whitelisted "not from a source" sentinel — appears in thresholds.json
# `source` fields where no external source is claimed. Not registered in
# sources.md by design.
_SOURCE_ID_WHITELIST = ("engineering-convention",)


def _load_source_ids_from_sources_md(sources_md: Path | None = None) -> list[str]:
    """Derive the set of known short source IDs from `docs/sources.md`.

    Reuses `_parse_sources_md` from `report/builder.py` — the same parser the
    deterministic References section uses, so the scan stays in lockstep with
    the canonical citation surface. The `engineering-convention` sentinel is
    appended (it isn't in sources.md but appears in `thresholds.json`
    `source` fields and would surface in LLM paraphrase the same way).

    Returns IDs sorted by descending length so multi-segment IDs like
    ``Tritico-Cotel-2010`` match before their substrings (regex alternation
    is greedy left-to-right, so longest-first prevents ``Brett-1964`` from
    swallowing matches that should be ``Brett-1965``).
    """
    from fishflow.report.builder import _parse_sources_md

    if sources_md is None:
        sources_md = Path(__file__).parent.parent.parent / "docs" / "sources.md"
    sources = _parse_sources_md(Path(sources_md))
    ids = list(sources.keys()) + list(_SOURCE_ID_WHITELIST)
    return sorted(set(ids), key=lambda s: (-len(s), s))


def _build_source_id_regex(source_ids: Iterable[str]) -> re.Pattern[str]:
    """Build a `\\b<id1>|<id2>|...\\b` regex matching any known source ID.

    Each ID is regex-escaped so dotted / dashed / parenthesised variants
    don't accidentally form metacharacters. Word-boundary anchors stop
    `Brett-1964` from matching inside `Brett-19641` and similar.
    """
    escaped = [re.escape(sid) for sid in source_ids]
    if not escaped:
        # Empty alternation `()` matches everywhere; fall back to a pattern
        # that never matches.
        return re.compile(r"(?!x)x")
    return re.compile(r"\b(?:" + "|".join(escaped) + r")\b")


def scan_llm_prose_for_source_citations(
    verdict: dict,
    source_ids: Iterable[str] | None = None,
) -> list[str]:
    """Return warnings for source-ID matches in LLM-emitted prose fields.

    Scans the `verdict` dict's prose surfaces — `summary` (str), every entry
    in `limitations` (list[str]), and the `rationale` field of every
    recommendation that has `kind == "advisory"` (per the spec; legacy
    string-only recommendations are also scanned, since the old runner
    folded both intent shapes into a single `list[str]` post-compose).

    Each match yields a warning of the form:

        LLM prose cited source ID 'Bell-1991' in limitations[2]; the
        deterministic References section handles citations. Prompt drift?

    `source_ids` defaults to the IDs registered in `docs/sources.md` plus
    the `engineering-convention` sentinel — pass an explicit list for
    tests that want to pin the regex against a fixed set.
    """
    if source_ids is None:
        source_ids = _load_source_ids_from_sources_md()
    pattern = _build_source_id_regex(source_ids)

    warnings: list[str] = []

    def _scan(text: str, location: str) -> None:
        if not isinstance(text, str) or not text:
            return
        seen: set[str] = set()
        for match in pattern.finditer(text):
            sid = match.group(0)
            if sid in seen:
                continue  # one warning per (id, location)
            seen.add(sid)
            warnings.append(
                f"LLM prose cited source ID {sid!r} in {location}; "
                "the deterministic References section handles citations. "
                "Prompt drift?"
            )

    _scan(verdict.get("summary", ""), "summary")

    for i, item in enumerate(verdict.get("limitations") or []):
        _scan(item if isinstance(item, str) else "", f"limitations[{i}]")

    for i, rec in enumerate(verdict.get("recommendations") or []):
        if isinstance(rec, dict):
            # Per spec: scan the rationale only when this is an advisory.
            if rec.get("kind") == "advisory":
                _scan(rec.get("rationale", ""), f"recommendations[{i}].rationale")
        elif isinstance(rec, str):
            # Legacy / post-compose path — recommendations are flat strings
            # by the time they reach the assess JSON. Scan as prose.
            _scan(rec, f"recommendations[{i}]")

    return warnings


def _audit_block_from_warnings(
    warnings: list[str],
    source_ids: Iterable[str],
) -> dict:
    """Shape the scan results into the `verdict._llm_prose_audit` payload.

    Pure formatting — runs even when `warnings` is empty so consumers can
    rely on the field's presence to confirm the scan ran.
    """
    return {
        "source_citations_found": list(warnings),
        "match_count": len(warnings),
        "source_ids_scanned": sorted(source_ids),
    }
