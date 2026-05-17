"""Translator agent — user input + knowledge base → OpenFOAM case files.

Loads the relevant knowledge namespaces (base + template + species), substitutes
runtime values into the prompt template, calls the LLM, parses the JSON
response, and returns the resulting case-file dict.

This is the highest-leverage agent in the system — its accuracy determines
how often the downstream pipeline has to retry. Per the architecture decision,
it depends only on the abstract LLMProvider, not on a concrete model.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from fishflow.knowledge.loader import (
    BaseKnowledge,
    KnowledgeLoader,
    SpeciesKnowledge,
    TemplateKnowledge,
)
from fishflow.llm.provider import LLMProvider, Message


# Limit how much reference-case content we put in the prompt. The full base
# database is ~1.6MB — way too large. We trust that the template's own baseline
# case is the most important reference; base/reference_cases/ is for v1.0
# similarity-search retrieval that we haven't built yet.
INCLUDE_BASE_REFERENCE_CASES = False

# Mesh-definition files. The Translator must NOT generate these
# (project_mesh_is_human_provided.md). Filtered both from the prompt's
# required-files list and defensively from the LLM's output if it ignores
# the prompt instruction.
MESH_FILES_TO_EXCLUDE = frozenset({
    "system/blockMeshDict",
    "system/snappyHexMeshDict",
    "system/extrudeMeshDict",
    "system/createPatchDict",
    "system/topoSetDict",
    "system/refineMeshDict",
})


@dataclass
class TranslationResult:
    """Outcome of a Translator agent run."""
    case_files: dict[str, str]      # path -> file contents
    reasoning: str                  # LLM's explanation of parameter choices
    raw_response: str               # full LLM output (for debugging)
    input_tokens: int
    output_tokens: int
    model: str
    cost_usd: float | None = None
    duration_seconds: float | None = None
    stop_reason: str | None = None


class TranslatorAgent:
    def __init__(
        self,
        llm: LLMProvider,
        loader: KnowledgeLoader,
        template_name: str = "vertical_slot",
        species_name: str = "chinook",
        life_stage: str = "juvenile",
    ):
        self.llm = llm
        self.template = loader.load_template(template_name)
        self.species = loader.load_species(species_name, life_stage)
        self.base = loader.load_base()

    def translate(
        self,
        user_parameters: dict,
        design_question: str,
        geometric_descriptors: dict,
        max_tokens: int = 8000,
        temperature: float = 0.2,
    ) -> TranslationResult:
        """Generate OpenFOAM case files from user inputs.

        ``geometric_descriptors`` is the STL-measured descriptors dict
        (subtask 47): see :func:`byom.slot_detection.detect_slots`. The
        translator's :func:`compute_derived_values` consumer reads
        ``slots[0].width_m`` for the kOmegaSST mixing length and the
        chamber bbox dimensions for the cross-section formula. Callers
        load this from ``<case_dir>/geometric_descriptors.json`` if a
        BYOM mesh override is in play, otherwise from the template's
        hand-authored ``knowledge/templates/<name>/geometric_descriptors.json``.
        """
        prompt = self._build_prompt(user_parameters, design_question, geometric_descriptors)
        result = self.llm.generate(
            messages=[Message(role="user", content=prompt)],
            max_tokens=max_tokens,
            temperature=temperature,
        )
        case_files, reasoning = _parse_response(result.text)
        return TranslationResult(
            case_files=case_files,
            reasoning=reasoning,
            raw_response=result.text,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            model=result.model,
            cost_usd=result.cost_usd,
            duration_seconds=result.duration_seconds,
            stop_reason=result.stop_reason,
        )

    def _build_prompt(
        self,
        user_parameters: dict,
        design_question: str,
        geometric_descriptors: dict,
    ) -> str:
        """Substitute runtime values into the template's case_generation prompt."""
        solver_files = self.base.openfoam_solvers.get(
            self.template.geometry_metadata["solver"], {}
        ).get("required_files", [])
        # Mesh files are human-authored per project_mesh_is_human_provided.md —
        # filter them out so the LLM doesn't see them in its required-files list.
        solver_files = [f for f in solver_files if f not in MESH_FILES_TO_EXCLUDE]
        turb_extras = self.base.turbulence_models.get(
            self.template.geometry_metadata["turbulence_model"], {}
        ).get("extra_fields", [])

        # Compute derived values deterministically from user_parameters. The LLM
        # is told to use these EXACTLY in the appropriate places (no "however"
        # pivots, no "more conservative" alternatives). value_check.py verifies
        # the LLM's output against these after the fact.
        from fishflow.translate.derived_values import compute_derived_values
        derived = compute_derived_values(user_parameters, geometric_descriptors)

        substitutions = {
            "template_name": self.template.name,
            "geometry_metadata": json.dumps(self.template.geometry_metadata, indent=2),
            "flow_characteristics": self.template.flow_characteristics,
            "common_failure_modes": self.template.common_failure_modes,
            "user_parameters": json.dumps(user_parameters, indent=2),
            "design_question": design_question,
            "required_files": json.dumps(solver_files, indent=2),
            "turbulence_extra_fields": json.dumps(turb_extras, indent=2),
            "reference_case": json.dumps(self.template.reference_case_files, indent=2),
            "derived_values": json.dumps(derived.to_prompt_dict(), indent=2),
            # Subtask 47: STL-measured geometry made available to the prompt
            # so the LLM has the ground truth alongside operational params.
            "geometric_descriptors": json.dumps(geometric_descriptors, indent=2),
        }
        return _render_template(self.template.case_generation_prompt, substitutions)


# Match Jinja-style {{name}} placeholders. Single-line names only.
_PLACEHOLDER_RE = re.compile(r"\{\{\s*(\w+)\s*\}\}")


def _render_template(text: str, substitutions: dict[str, str]) -> str:
    """Replace {{name}} with substitutions[name]. Missing keys raise."""
    def repl(match: re.Match) -> str:
        key = match.group(1)
        if key not in substitutions:
            raise KeyError(f"prompt placeholder {{{{ {key} }}}} has no value")
        return substitutions[key]
    return _PLACEHOLDER_RE.sub(repl, text)


def _parse_response(text: str) -> tuple[dict[str, str], str]:
    """Extract case_files dict and reasoning string from the LLM response.

    Tolerates markdown code fences around the JSON in case the LLM ignores
    the no-fences instruction. Validates that the parsed structure has the
    expected `files` and `reasoning` fields.

    Defensively drops any mesh-definition files even if the LLM emits them,
    per project_mesh_is_human_provided.md — mesh is human-authored, never
    LLM-generated.
    """
    cleaned = _strip_code_fences(text)
    try:
        obj = json.loads(cleaned)
    except json.JSONDecodeError as e:
        raise ValueError(
            f"LLM response is not valid JSON: {e}\n--- response ---\n{text[:500]}"
        ) from e

    if "files" not in obj:
        raise ValueError(f"LLM response missing 'files' key. Got keys: {list(obj.keys())}")
    files = obj["files"]
    if not isinstance(files, dict) or not all(isinstance(v, str) for v in files.values()):
        raise ValueError("'files' must be a dict mapping path strings to content strings")

    # Defensive: drop mesh files if the LLM included them anyway
    dropped = [k for k in files if k in MESH_FILES_TO_EXCLUDE]
    if dropped:
        import sys
        print(f"WARNING: Translator emitted mesh files despite prompt; dropping: {dropped}",
              file=sys.stderr)
        files = {k: v for k, v in files.items() if k not in MESH_FILES_TO_EXCLUDE}

    reasoning = obj.get("reasoning", "")
    return files, reasoning


_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*\n(.*?)\n```\s*$", re.DOTALL)


def _strip_code_fences(text: str) -> str:
    match = _FENCE_RE.match(text.strip())
    return match.group(1) if match else text.strip()
