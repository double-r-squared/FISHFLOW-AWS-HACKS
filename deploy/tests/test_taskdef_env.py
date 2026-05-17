"""Assert the Fargate task-definition env vars match the entrypoint's required reads.

Background: subtask 06 surfaced a bug where the SAM template scaffolded
container env vars with a `FISHFLOW_`-prefixed naming convention
(FISHFLOW_INPUT_BUCKET / FISHFLOW_OUTPUT_BUCKET) that didn't match the
entrypoint's actual contract (unprefixed INPUT_BUCKET / OUTPUT_BUCKET).
First paid Fargate task exited code 2 on env validation in 66s. This
test catches the same class of drift in unit-test time.

The diff is computed as:
    canonical_required_reads(run.py) - {AWS-auto-injected, per-task overrides}
    must be a subset of declared_names(task definition)

EXCLUDED from the diff:
- REQUEST_ID — per-task override passed via `ecs.run_task --overrides`,
  never declared in the task definition itself.
- AWS_REGION / AWS_DEFAULT_REGION — auto-injected by the Fargate runtime
  (and by boto3 when running locally with a configured profile).
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")


# AWS / per-task variables that the entrypoint reads but that aren't supposed
# to live in the task definition. See module docstring for rationale.
AUTO_OR_OVERRIDE_VARS = {
    "REQUEST_ID",
    "AWS_REGION",
    "AWS_DEFAULT_REGION",
}


def _load_template_safely(template_path: Path) -> dict:
    """yaml.safe_load can't parse SAM/CFN intrinsic tags (!Ref / !Sub /
    !GetAtt / !Join / !Split / etc.); stub them all out with a single
    regex so we don't need a one-line fix every time a new intrinsic
    lands in the template."""
    text = template_path.read_text()
    text = re.sub(r"!([A-Z][A-Za-z0-9]*)\b", r"FN_\1", text)
    return yaml.safe_load(text)


def test_taskdef_env_vars_match_entrypoint_required_reads() -> None:
    repo_root = Path(__file__).parent.parent.parent
    template_path = repo_root / "deploy" / "iac" / "template.yaml"
    runpy_path = repo_root / "deploy" / "handlers" / "pipeline" / "run.py"

    template = _load_template_safely(template_path)
    env_block = (
        template["Resources"]["PipelineTaskDefinition"]
        ["Properties"]["ContainerDefinitions"][0]["Environment"]
    )
    declared_names = {item["Name"] for item in env_block}

    # Required reads: os.environ["X"] — not .get(), which has defaults and
    # would tolerate absence.
    runpy_text = runpy_path.read_text()
    required_reads = set(
        re.findall(r'os\.environ\[["\']([A-Z_][A-Z0-9_]*)["\']\]', runpy_text)
    )
    canonical = required_reads - AUTO_OR_OVERRIDE_VARS

    missing = canonical - declared_names
    assert not missing, (
        f"Entrypoint requires env vars not declared in PipelineTaskDefinition: "
        f"{sorted(missing)}.\n"
        f"Add them to deploy/iac/template.yaml under "
        f"Resources.PipelineTaskDefinition.Properties.ContainerDefinitions[0].Environment, "
        f"or — if they're auto-injected or per-task overrides — add to "
        f"AUTO_OR_OVERRIDE_VARS in this test."
    )


def test_taskdef_declares_bedrock_provider_env_vars() -> None:
    """Subtask 19: the Fargate task def must carry FISHFLOW_DEFAULT_PROVIDER
    + FISHFLOW_DEFAULT_MODEL so the container's _smoke_env helper steers
    subprocess invocations to Bedrock by default. (These are read via
    `env.setdefault(...)` rather than `os.environ[...]`, so the
    required-reads test above wouldn't catch them being missing.)"""
    repo_root = Path(__file__).parent.parent.parent
    template = _load_template_safely(repo_root / "deploy" / "iac" / "template.yaml")
    env_items = (
        template["Resources"]["PipelineTaskDefinition"]
        ["Properties"]["ContainerDefinitions"][0]["Environment"]
    )
    env_map = {item["Name"]: item["Value"] for item in env_items}

    assert "FISHFLOW_DEFAULT_PROVIDER" in env_map, (
        "Task def must declare FISHFLOW_DEFAULT_PROVIDER — the Bedrock "
        "swap is env-var driven; rolling back to OpenRouter is a one-line "
        "task-def edit, but the var must exist first."
    )
    assert env_map["FISHFLOW_DEFAULT_PROVIDER"] == "bedrock", (
        f"Expected provider 'bedrock' for subtask 19; got "
        f"{env_map['FISHFLOW_DEFAULT_PROVIDER']!r}"
    )
    assert "FISHFLOW_DEFAULT_MODEL" in env_map, (
        "Task def must pin the Bedrock model ID — without this, run_*.py's "
        "provider construction would use bedrock.py's DEFAULT_MODEL which "
        "could drift independently of the IAM grant's Resource scope."
    )
    # Either the raw foundation-model ID OR a cross-region inference
    # profile (the `us.` / `global.` prefix). Sonnet 4.x in us-west-2
    # requires the profile form for on-demand invocation.
    model = env_map["FISHFLOW_DEFAULT_MODEL"]
    assert ("anthropic.claude-sonnet-4" in model
            and (model.startswith("anthropic.")
                 or model.startswith("us.anthropic.")
                 or model.startswith("global.anthropic."))), (
        f"Model ID must be a Sonnet 4.x variant (raw or inference profile) "
        f"covered by the IAM grant; got {model!r}"
    )


def test_pipeline_task_role_grants_bedrock_invoke_model() -> None:
    """Subtask 19: PipelineTaskRole must grant bedrock:InvokeModel on the
    Sonnet 4.5 (or family-equivalent) foundation-model ARN. Tight scope —
    the policy should NOT be `Resource: '*'`."""
    repo_root = Path(__file__).parent.parent.parent
    template = _load_template_safely(repo_root / "deploy" / "iac" / "template.yaml")
    task_role = template["Resources"]["PipelineTaskRole"]["Properties"]
    statements = []
    for policy in task_role.get("Policies", []):
        statements.extend(policy["PolicyDocument"]["Statement"])
    bedrock_statements = [
        s for s in statements
        if "bedrock:InvokeModel" in (s.get("Action", []) if isinstance(s.get("Action"), list) else [s.get("Action")])
    ]
    assert bedrock_statements, (
        "PipelineTaskRole must include a Statement granting bedrock:InvokeModel"
    )
    # All bedrock statements must scope Resource (not '*'); should reference
    # an Anthropic foundation-model ARN. Resources may render as either a
    # short-form `!Sub` (regex-stubbed to "FN_Sub" by _load_template_safely)
    # OR a long-form `Fn::Sub: ...` (parsed as `{"Fn::Sub": "..."}`).
    def _flatten(r):
        if isinstance(r, str):
            return r
        if isinstance(r, dict):
            return r.get("Fn::Sub") or r.get("FN_Sub") or ""
        return ""

    for st in bedrock_statements:
        resources = st["Resource"] if isinstance(st["Resource"], list) else [st["Resource"]]
        rendered = " ".join(_flatten(r) for r in resources)
        assert "anthropic" in rendered.lower(), (
            f"Bedrock IAM grant must reference an Anthropic foundation-model ARN; "
            f"resources rendered to {rendered!r}"
        )
        assert "foundation-model" in rendered, (
            f"Bedrock IAM grant must scope to /foundation-model/ (not '*'); "
            f"resources rendered to {rendered!r}"
        )
