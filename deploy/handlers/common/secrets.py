"""Secrets Manager hydration.

Hard constraint (aws.md §10): LLM + ElectricityMap keys live in Secrets
Manager. Never in env vars, never in the image, never logged, never on
disk inside the container.
"""
from __future__ import annotations

import logging
import os
from typing import Any

import boto3

logger = logging.getLogger(__name__)

LLM_SECRET_ID_ENV = "FISHFLOW_LLM_SECRET_ID"
ELECTRICITYMAP_SECRET_ID_ENV = "FISHFLOW_ELECTRICITYMAP_SECRET_ID"

LLM_ENV_VAR = "OPENROUTER_API_KEY"
ELECTRICITYMAP_ENV_VAR = "ELECTRICITYMAP_API_KEY"

_DEFAULT_LLM_SECRET_ID = "fishflow/llm/openrouter"
_DEFAULT_ELECTRICITYMAP_SECRET_ID = "fishflow/electricitymap/api_key"


def _fetch(secret_id: str, *, sm_client: Any = None) -> str:
    # Explicit region: don't depend on boto3 default resolution. Fargate
    # task sets AWS_REGION; local docker runs pass it via -e. Both env
    # names are checked because boto3 historically preferred AWS_DEFAULT_REGION.
    sm = sm_client or boto3.client(
        "secretsmanager",
        region_name=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION"),
    )
    response = sm.get_secret_value(SecretId=secret_id)
    value = response.get("SecretString")
    if value is None:
        raise RuntimeError(f"SecretString missing for {secret_id}")
    return value


def get_openrouter_key(*, sm_client: Any = None) -> str:
    secret_id = os.environ.get(LLM_SECRET_ID_ENV, _DEFAULT_LLM_SECRET_ID)
    return _fetch(secret_id, sm_client=sm_client)


def get_electricitymap_key(*, sm_client: Any = None) -> str:
    secret_id = os.environ.get(
        ELECTRICITYMAP_SECRET_ID_ENV, _DEFAULT_ELECTRICITYMAP_SECRET_ID
    )
    return _fetch(secret_id, sm_client=sm_client)
