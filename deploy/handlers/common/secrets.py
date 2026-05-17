"""Secrets Manager helpers.

Hard constraint (aws.md §10): LLM API keys + ElectricityMap key live in Secrets
Manager. Never in container images, never in Lambda env vars.

Convention: secret names are the env-var name the dev/ pipeline expects.
Handlers fetch + inject into os.environ before importing dev/ modules.
"""
from __future__ import annotations

import os
from typing import Iterable

# Secret IDs (the SecretsManager `SecretId` value).
# Default LLM provider is OpenRouter (project convention — user has no
# Anthropic key). The translator + biology agent SDKs in dev/ read these
# env vars at module import time.
LLM_SECRET_ID = "fishflow/llm/openrouter"
ELECTRICITYMAP_SECRET_ID = "fishflow/electricitymap/api_key"

LLM_ENV_VAR = "OPENROUTER_API_KEY"
ELECTRICITYMAP_ENV_VAR = "ELECTRICITYMAP_API_KEY"


def hydrate_env(secret_ids: Iterable[tuple[str, str]]) -> None:
    """Fetch each (secret_id, env_var) and set os.environ[env_var].

    Stub — wire to boto3 secretsmanager client on first deploy. Idempotent:
    re-hydrating in a warm Lambda is fine.
    """
    raise NotImplementedError("Wire to boto3 secretsmanager client on first deploy")


def hydrate_llm_env() -> None:
    hydrate_env([(LLM_SECRET_ID, LLM_ENV_VAR)])


def hydrate_electricitymap_env() -> None:
    hydrate_env([(ELECTRICITYMAP_SECRET_ID, ELECTRICITYMAP_ENV_VAR)])
