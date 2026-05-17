"""Unit tests for deploy.handlers.common.secrets."""
from __future__ import annotations

import boto3
import pytest

from deploy.handlers.common import secrets

moto = pytest.importorskip("moto")
mock_aws = moto.mock_aws


def _seed_secret(client, name: str, value: str) -> None:
    client.create_secret(Name=name, SecretString=value)


def test_get_openrouter_key_returns_secret_value() -> None:
    with mock_aws():
        sm = boto3.client("secretsmanager", region_name="us-west-2")
        _seed_secret(sm, "fishflow/llm/openrouter", "sk-or-test-12345")
        assert secrets.get_openrouter_key(sm_client=sm) == "sk-or-test-12345"


def test_get_openrouter_key_honors_env_override(monkeypatch) -> None:
    with mock_aws():
        sm = boto3.client("secretsmanager", region_name="us-west-2")
        _seed_secret(sm, "fishflow/custom/llm", "sk-or-override")
        monkeypatch.setenv("FISHFLOW_LLM_SECRET_ID", "fishflow/custom/llm")
        assert secrets.get_openrouter_key(sm_client=sm) == "sk-or-override"


def test_get_electricitymap_key_returns_secret_value() -> None:
    with mock_aws():
        sm = boto3.client("secretsmanager", region_name="us-west-2")
        _seed_secret(sm, "fishflow/electricitymap/api_key", "emap-test-abc")
        assert secrets.get_electricitymap_key(sm_client=sm) == "emap-test-abc"


def test_missing_secret_raises_client_error() -> None:
    with mock_aws():
        sm = boto3.client("secretsmanager", region_name="us-west-2")
        # No secret created — get_secret_value should raise.
        from botocore.exceptions import ClientError
        with pytest.raises(ClientError):
            secrets.get_openrouter_key(sm_client=sm)
