"""Loads namespaced knowledge artifacts from disk.

Each namespace (base, template, species, shared_hydraulics) loads into a
typed dataclass that the agents read. Files are JSON for structured data,
markdown for narrative the LLM reads as-is.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


# Reference cases inside templates can be very large (full file contents
# inlined). Cap how many we include in any single prompt to keep token usage
# bounded — pick the most relevant via the case selector when more than this
# are available.
MAX_REFERENCE_CASES_IN_PROMPT = 3


@dataclass(frozen=True)
class BaseKnowledge:
    """Mechanical knowledge: how OpenFOAM works."""
    openfoam_solvers: dict
    turbulence_models: dict
    reference_cases: dict          # full case database (filterable)


@dataclass(frozen=True)
class TemplateKnowledge:
    """Per-geometry scoped knowledge."""
    name: str
    geometry_metadata: dict
    flow_characteristics: str       # markdown
    common_failure_modes: str       # markdown
    case_generation_prompt: str     # markdown with {{var}} placeholders
    reference_case_files: dict      # filename -> contents (the canonical baseline)


@dataclass(frozen=True)
class SpeciesKnowledge:
    """Per-species, per-life-stage scoped knowledge.

    Knowledge is partitioned per (species, life_stage) because juvenile and
    adult salmonids have radically different swimming capabilities — conflating
    them would be the architectural blind spot Nate explicitly called out.
    """
    name: str
    life_stage: str
    thresholds: dict
    design_guidance: str            # markdown — life-stage-specific
    species_info: str               # markdown — general biology shared across stages


class KnowledgeLoader:
    """Loads knowledge artifacts from a knowledge/ directory tree."""

    def __init__(self, knowledge_root: Path):
        self.root = Path(knowledge_root)
        if not self.root.is_dir():
            raise FileNotFoundError(f"knowledge root not found: {self.root}")

    def load_base(self) -> BaseKnowledge:
        base = self.root / "base"
        return BaseKnowledge(
            openfoam_solvers=_read_json(base / "openfoam_solvers.json"),
            turbulence_models=_read_json(base / "turbulence_models.json"),
            reference_cases=_read_json(base / "reference_cases.json"),
        )

    def load_template(self, name: str) -> TemplateKnowledge:
        tdir = self.root / "templates" / name
        if not tdir.is_dir():
            raise FileNotFoundError(f"template not found: {tdir}")

        return TemplateKnowledge(
            name=name,
            geometry_metadata=_read_json(tdir / "geometry_metadata.json"),
            flow_characteristics=_read_text(tdir / "flow_characteristics.md"),
            common_failure_modes=_read_text(tdir / "common_failure_modes.md"),
            case_generation_prompt=_read_prompt(tdir / "prompts" / "case_generation.md"),
            reference_case_files=_read_case_files(tdir / "reference_cases" / "baseline"),
        )

    def load_agent_prompt(self, agent_name: str, prompt_name: str) -> str:
        """Load an agent's prompt template from knowledge/agents/<agent>/<prompt>.md.

        Strips the developer-facing preamble (everything before `## System prompt`)
        the same way template prompts do.
        """
        path = self.root / "agents" / agent_name / f"{prompt_name}.md"
        if not path.is_file():
            raise FileNotFoundError(f"agent prompt not found: {path}")
        return _read_prompt(path)

    def load_species(self, name: str, life_stage: str = "juvenile") -> SpeciesKnowledge:
        """Load thresholds + guidance for a (species, life_stage) pair.

        Layout: knowledge/species/<name>/<life_stage>/{thresholds.json, design_guidance.md}
        Plus shared knowledge/species/<name>/species_info.md if present.
        """
        species_dir = self.root / "species" / name
        if not species_dir.is_dir():
            raise FileNotFoundError(f"species not found: {species_dir}")
        stage_dir = species_dir / life_stage
        if not stage_dir.is_dir():
            available = sorted(p.name for p in species_dir.iterdir() if p.is_dir())
            raise FileNotFoundError(
                f"life stage '{life_stage}' not found for species '{name}'. "
                f"Available: {available}"
            )
        info_path = species_dir / "species_info.md"
        return SpeciesKnowledge(
            name=name,
            life_stage=life_stage,
            thresholds=_read_json(stage_dir / "thresholds.json"),
            design_guidance=_read_text(stage_dir / "design_guidance.md"),
            species_info=_read_text(info_path) if info_path.is_file() else "",
        )


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _read_prompt(path: Path) -> str:
    """Read a prompt markdown file, stripping the developer-facing preamble.

    Prompt files have a documentation header at the top (placeholder list,
    notes for maintainers) followed by `## System prompt` which marks the
    start of the actual prompt content. Only the content from `## System prompt`
    onward is returned.
    """
    text = path.read_text(encoding="utf-8")
    marker = "## System prompt"
    idx = text.find(marker)
    if idx == -1:
        # No marker — return whole file (caller responsibility)
        return text
    return text[idx + len(marker):].lstrip("\n")


def _read_case_files(case_dir: Path) -> dict[str, str]:
    """Read all OpenFOAM files in a case directory as {relative_path: contents}."""
    if not case_dir.is_dir():
        return {}
    out = {}
    for subdir in ("system", "constant", "0"):
        d = case_dir / subdir
        if not d.is_dir():
            continue
        for fp in sorted(d.glob("*")):
            if fp.is_file() and not fp.name.startswith("."):
                out[f"{subdir}/{fp.name}"] = fp.read_text(encoding="utf-8")
    return out
