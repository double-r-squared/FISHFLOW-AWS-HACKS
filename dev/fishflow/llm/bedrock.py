"""AWS Bedrock provider — Anthropic Claude family in a single AWS region.

Subtask 19: closes the carbon story end-to-end. CFD compute already runs in
us-west-2 / BPAT; with this provider, the LLM compute does too. Every Joule
of the pipeline now traces to one grid zone.

IAM-based auth (no API key). The Fargate task role grants `bedrock:InvokeModel`
on the specific model ARN; no secret to provision. `api_key` kwarg is
accepted for signature compatibility with `OpenRouterProvider` /
`ClaudeProvider` but is ignored.

Cost computation uses a small `BEDROCK_PRICING` dict updated when Bedrock /
Anthropic publish new rates. Sonnet 4.5 on Bedrock is priced identically to
direct-Anthropic Sonnet 4.5 ($3/MTok input + $15/MTok output as of May 2026).
"""

from __future__ import annotations

import json
import os
import time

import boto3
from botocore.exceptions import ClientError

from fishflow.llm.provider import GenerateResult, LLMProvider, Message


# Cross-region US inference profile for Sonnet 4.5. Bedrock now requires
# inference profiles for Sonnet 4.x family in us-west-2; raw foundation-
# model IDs return ValidationException ("Invocation of model ID ... with
# on-demand throughput isn't supported. Retry ... with the ID or ARN of
# an inference profile"). The `us.` prefix routes between us-east-1,
# us-east-2, us-west-2 for capacity, but billing/compute still attribute
# to us-west-2 when invoked from there. Per
# https://docs.aws.amazon.com/bedrock/latest/userguide/cross-region-inference.html
DEFAULT_MODEL = "us.anthropic.claude-sonnet-4-5-20250929-v1:0"
DEFAULT_REGION = "us-west-2"

# Bedrock invoke_model body wrapper required for Anthropic models.
# Per https://docs.aws.amazon.com/bedrock/latest/userguide/model-parameters-anthropic-claude-messages.html
ANTHROPIC_BEDROCK_VERSION = "bedrock-2023-05-31"

# Per-token prices in USD. Bedrock passes through Anthropic's list pricing
# (no markup, unlike OpenRouter's 5%). Source: AWS Bedrock pricing page,
# May 2026. Stored as (input_per_tok, output_per_tok). Inference-profile
# IDs are billed at the same rate as the underlying foundation model.
BEDROCK_PRICING: dict[str, tuple[float, float]] = {
    # Sonnet 4.5 — inference profiles (the supported invoke path) + raw IDs
    "us.anthropic.claude-sonnet-4-5-20250929-v1:0":     (3.00 / 1_000_000, 15.00 / 1_000_000),
    "global.anthropic.claude-sonnet-4-5-20250929-v1:0": (3.00 / 1_000_000, 15.00 / 1_000_000),
    "anthropic.claude-sonnet-4-5-20250929-v1:0":        (3.00 / 1_000_000, 15.00 / 1_000_000),
    # Sonnet 4.6 (newer; same pricing tier)
    "us.anthropic.claude-sonnet-4-6":                   (3.00 / 1_000_000, 15.00 / 1_000_000),
    "anthropic.claude-sonnet-4-6":                      (3.00 / 1_000_000, 15.00 / 1_000_000),
    # Sonnet 4 (LEGACY but kept here for cost-attribution if older runs surface)
    "anthropic.claude-sonnet-4-20250514-v1:0":          (3.00 / 1_000_000, 15.00 / 1_000_000),
}


class BedrockError(RuntimeError):
    """Raised on any Bedrock invoke_model failure (ClientError, parse error,
    or schema mismatch). Single class so callers can catch one type and
    decide to fall back to another provider."""


def _compute_cost(model: str, in_tokens: int, out_tokens: int) -> float | None:
    """Look up pricing and compute cost; None if model not in table."""
    rates = BEDROCK_PRICING.get(model)
    if rates is None:
        return None
    in_rate, out_rate = rates
    return in_tokens * in_rate + out_tokens * out_rate


class BedrockProvider(LLMProvider):
    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        api_key: str | None = None,  # accepted for parity; IAM auth in practice
        region: str | None = None,
        bedrock_client=None,  # injectable for tests
    ):
        self._model = model
        self._region = region or os.environ.get("AWS_REGION") or DEFAULT_REGION
        # Override via the env var the smoke runner sets; final fallback is us-west-2.
        self._client = bedrock_client or boto3.client(
            "bedrock-runtime", region_name=self._region
        )

    @property
    def model_name(self) -> str:
        return self._model

    def generate(
        self,
        messages: list[Message],
        system: str | None = None,
        max_tokens: int = 4096,
        temperature: float = 0.7,
    ) -> GenerateResult:
        body: dict = {
            "anthropic_version": ANTHROPIC_BEDROCK_VERSION,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
        }
        if system:
            body["system"] = system

        start = time.time()
        try:
            response = self._client.invoke_model(
                modelId=self._model,
                contentType="application/json",
                accept="application/json",
                body=json.dumps(body).encode("utf-8"),
            )
        except ClientError as exc:
            raise BedrockError(
                f"bedrock-runtime.invoke_model failed for model {self._model!r}: {exc}"
            ) from exc
        duration = time.time() - start

        try:
            payload = json.loads(response["body"].read())
        except (KeyError, ValueError) as exc:
            raise BedrockError(f"could not parse Bedrock response body: {exc}") from exc

        # Anthropic Messages content is a list of blocks; concat text blocks.
        content_blocks = payload.get("content") or []
        text_parts = [
            b.get("text", "")
            for b in content_blocks
            if isinstance(b, dict) and b.get("type") == "text"
        ]
        text = "".join(text_parts)

        usage = payload.get("usage") or {}
        in_tokens = int(usage.get("input_tokens", 0))
        out_tokens = int(usage.get("output_tokens", 0))

        # Bedrock returns model in the response (matches modelId we sent);
        # fall back to the configured model if absent.
        response_model = payload.get("model") or self._model

        return GenerateResult(
            text=text,
            input_tokens=in_tokens,
            output_tokens=out_tokens,
            model=response_model,
            stop_reason=payload.get("stop_reason"),
            cost_usd=_compute_cost(self._model, in_tokens, out_tokens),
            duration_seconds=duration,
        )
