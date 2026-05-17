"""End-to-end integration tests — real LLM call + Docker validation.

These cost money (LLM API tokens) and require:
- An OPENROUTER_API_KEY or ANTHROPIC_API_KEY env var
- Docker with the fishflow/openfoam:12 image built
- Network access to the LLM provider

Marked ``@pytest.mark.paid`` — skipped by default. Opt in explicitly:
    pytest tests/test_integration.py --run-paid -v -s

To run only the LLM call (no OpenFOAM validation):
    pytest tests/test_integration.py::test_translator_real_llm --run-paid -v -s
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from fishflow.agents.translator import TranslatorAgent
from fishflow.knowledge.loader import KnowledgeLoader
from fishflow.llm import get_provider


REPO_ROOT = Path(__file__).parent.parent
KNOWLEDGE_ROOT = REPO_ROOT / "knowledge"


def _have_api_key() -> tuple[str, str] | None:
    """Return (provider_name, default_model) if any LLM API key is set."""
    if os.environ.get("OPENROUTER_API_KEY"):
        # Cheap model for smoke testing — picks up most issues without burning $
        return "openrouter", "anthropic/claude-haiku-4.5"
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "claude", "claude-haiku-4-5-20251001"
    return None


def _have_docker_image() -> bool:
    """Check the fishflow/openfoam:12 image is present."""
    if not shutil.which("docker"):
        return False
    result = subprocess.run(
        ["docker", "image", "inspect", "fishflow/openfoam:12"],
        capture_output=True,
    )
    return result.returncode == 0


# ── Pytest marks ──────────────────────────────────────────────────────────────

requires_api_key = pytest.mark.skipif(
    _have_api_key() is None,
    reason="needs OPENROUTER_API_KEY or ANTHROPIC_API_KEY",
)
requires_docker = pytest.mark.skipif(
    not _have_docker_image(),
    reason="needs fishflow/openfoam:12 Docker image",
)


# ── Tests ─────────────────────────────────────────────────────────────────────

@pytest.mark.paid
@requires_api_key
def test_translator_real_llm(sample_input):
    """Translator produces parseable JSON with a real LLM. ~$0.01 per run.

    Per project_mesh_is_human_provided.md the Translator must NOT emit mesh
    files; the pipeline copies a human-authored blockMeshDict in separately.
    This test exercises both halves of that contract.
    """
    provider_name, model = _have_api_key()
    llm = get_provider(provider_name, model=model)
    loader = KnowledgeLoader(KNOWLEDGE_ROOT)
    agent = TranslatorAgent(
        llm=llm,
        loader=loader,
        template_name=sample_input["template"],
        species_name=sample_input["species"],
    )
    result = agent.translate(
        sample_input["user_parameters"],
        sample_input["design_question"],
    )

    print(f"\n  Model: {result.model}")
    print(f"  Tokens: {result.input_tokens} in / {result.output_tokens} out")
    print(f"  Files generated: {sorted(result.case_files.keys())}")

    # Minimum viable case files (mesh excluded by design)
    assert "system/controlDict" in result.case_files
    assert "system/fvSchemes" in result.case_files
    assert "system/fvSolution" in result.case_files
    assert "0/U" in result.case_files
    assert "0/p" in result.case_files
    assert "0/k" in result.case_files
    assert "0/omega" in result.case_files

    # Mesh-definition files MUST be absent — Translator drops them defensively.
    forbidden_mesh_files = {
        "system/blockMeshDict",
        "system/snappyHexMeshDict",
        "constant/polyMesh/blockMeshDict",
    }
    leaked = forbidden_mesh_files & set(result.case_files.keys())
    assert not leaked, f"Translator leaked mesh files it should have dropped: {leaked}"

    # Canonical patches must appear in BC files for the human mesh to mate up.
    for canonical_patch in ("inlet", "outlet", "walls", "frontAndBack"):
        assert canonical_patch in result.case_files["0/U"], (
            f"0/U missing patch '{canonical_patch}' — would break against the human mesh"
        )

    # The user's discharge value should have informed something
    assert any("0.25" in v or "0.167" in v or "0.083" in v
               for v in result.case_files.values()), \
        "expected the LLM to derive inlet velocity from discharge=0.25"


@pytest.mark.paid
@requires_api_key
@requires_docker
def test_translator_generates_runnable_case(sample_input):
    """End-to-end: LLM case + human mesh actually meshes + patch-completes.

    Mirrors what scripts/smoke_test.sh:step_mesh() does:
      1. Translator emits BC files (no mesh).
      2. Pipeline copies human blockMeshDict from the template into the case.
      3. blockMesh writes constant/polyMesh/boundary.
      4. patch_completer backfills any wall patches the LLM didn't enumerate.

    ~$0.01 per run.
    """
    from fishflow.openfoam.patch_completer import complete_boundary_conditions

    provider_name, model = _have_api_key()
    llm = get_provider(provider_name, model=model)
    loader = KnowledgeLoader(KNOWLEDGE_ROOT)
    agent = TranslatorAgent(
        llm=llm,
        loader=loader,
        template_name=sample_input["template"],
        species_name=sample_input["species"],
    )
    result = agent.translate(
        sample_input["user_parameters"],
        sample_input["design_question"],
    )

    template_mesh = (KNOWLEDGE_ROOT / "templates" / sample_input["template"]
                     / "mesh" / "blockMeshDict")
    assert template_mesh.is_file(), (
        f"Template mesh not found at {template_mesh} — test setup is wrong"
    )

    # Use REPO_ROOT/.tmp/ to match smoke_test.sh — Docker Desktop typically
    # only shares specific host paths, and /tmp may not be in the allowlist.
    # Putting the case under the repo root works for any Docker setup that
    # already runs the pipeline.
    test_root = REPO_ROOT / ".tmp"
    test_root.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="integration_", dir=str(test_root)) as tmpdir:
        case_dir = Path(tmpdir) / "generated"
        case_dir.mkdir()
        for relpath, contents in result.case_files.items():
            out = case_dir / relpath
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(contents)

        # Mirror the pipeline: copy the human mesh in
        (case_dir / "system").mkdir(exist_ok=True)
        shutil.copy(template_mesh, case_dir / "system" / "blockMeshDict")

        # blockMesh
        rc = subprocess.run(
            ["docker", "run", "--rm",
             "-v", f"{case_dir}:/case", "-w", "/case",
             "fishflow/openfoam:12", "blockMesh"],
            capture_output=True, text=True, timeout=60,
        )
        assert rc.returncode == 0, f"blockMesh failed:\n{rc.stderr or rc.stdout}"
        print(f"\n  blockMesh succeeded for LLM-generated case")

        # patch_completer — must run cleanly (i.e. either nothing to do, or it
        # successfully backfills wall patches without raising on a 'patch'-type
        # entry the Translator dropped).
        summary = complete_boundary_conditions(case_dir, verbose=True)
        if summary:
            print(f"  patch_completer backfilled: {summary}")
        else:
            print(f"  patch_completer: nothing to do (Translator covered all patches)")
