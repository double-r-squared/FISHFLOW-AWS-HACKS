"""Claude provider implementation via the Anthropic Python SDK.

Reads ANTHROPIC_API_KEY from the environment. Defaults to Claude Sonnet 4.6
which is the right balance of cost/quality for case-generation work; switch
to Opus for the Biology agent where reasoning quality matters more.

Cost calculation: small static lookup of $/MTok prices since Anthropic doesn't
expose a public pricing endpoint. Update `_PRICING` when models change. If the
model isn't in the table, cost_usd will be None.
"""

from __future__ import annotations

import os
import time

import anthropic

from fishflow.llm.provider import GenerateResult, LLMProvider, Message


DEFAULT_MODEL = "claude-sonnet-4-6"

# Per-token prices in USD. Source: https://www.anthropic.com/pricing (May 2026).
# Update when Anthropic ships new pricing. Stored as (input_per_tok, output_per_tok).
_PRICING: dict[str, tuple[float, float]] = {
    # Sonnet 4.6: $3 / $15 per MTok
    "claude-sonnet-4-6":              (3.00 / 1_000_000, 15.00 / 1_000_000),
    # Haiku 4.5: $0.80 / $4 per MTok
    "claude-haiku-4-5-20251001":      (0.80 / 1_000_000,  4.00 / 1_000_000),
    "claude-haiku-4-5":               (0.80 / 1_000_000,  4.00 / 1_000_000),
    # Opus 4.7: $15 / $75 per MTok
    "claude-opus-4-7":                (15.00 / 1_000_000, 75.00 / 1_000_000),
}


def _compute_cost(model: str, in_tokens: int, out_tokens: int) -> float | None:
    """Look up pricing and compute cost; None if model not in table."""
    # Anthropic returns versioned model IDs like "claude-sonnet-4-6-20251022".
    # Try exact match first, then prefix match against our table.
    if model in _PRICING:
        in_rate, out_rate = _PRICING[model]
    else:
        prefix_match = next((k for k in _PRICING if model.startswith(k)), None)
        if prefix_match is None:
            return None
        in_rate, out_rate = _PRICING[prefix_match]
    return in_tokens * in_rate + out_tokens * out_rate


class ClaudeProvider(LLMProvider):
    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        api_key: str | None = None,
    ):
        self._model = model
        self._client = anthropic.Anthropic(
            api_key=api_key or os.environ.get("ANTHROPIC_API_KEY"),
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
        anthropic_messages = [
            {"role": m.role, "content": m.content} for m in messages
        ]
        kwargs: dict = {
            "model": self._model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": anthropic_messages,
        }
        if system:
            kwargs["system"] = system

        start = time.time()
        response = self._client.messages.create(**kwargs)
        duration = time.time() - start

        # Anthropic returns content as a list of blocks; we only use text blocks.
        text_parts = [b.text for b in response.content if b.type == "text"]
        text = "".join(text_parts)

        in_tokens = response.usage.input_tokens
        out_tokens = response.usage.output_tokens

        return GenerateResult(
            text=text,
            input_tokens=in_tokens,
            output_tokens=out_tokens,
            model=response.model,
            stop_reason=response.stop_reason,
            cost_usd=_compute_cost(response.model, in_tokens, out_tokens),
            duration_seconds=duration,
        )
