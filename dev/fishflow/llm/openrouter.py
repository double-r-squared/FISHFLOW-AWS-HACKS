"""OpenRouter provider — proxies to many models via a unified OpenAI-compatible API.

Reads OPENROUTER_API_KEY from the environment. Model identifiers use OpenRouter's
naming convention (`<vendor>/<model>`):
    - anthropic/claude-sonnet-4.5
    - openai/gpt-4o
    - deepseek/deepseek-chat
    - meta-llama/llama-3.3-70b-instruct

Same provider class works for any other OpenAI-compatible endpoint (vLLM, ollama,
LM Studio) — just override base_url at construction time.

Cost calculation: fetches `/api/v1/models` once per process, caches it, and
computes per-call cost from token counts × model pricing.
"""

from __future__ import annotations

import os
import time

import httpx
from openai import OpenAI

from fishflow.llm.provider import GenerateResult, LLMProvider, Message


DEFAULT_MODEL = "anthropic/claude-sonnet-4.5"
DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"

# Process-wide cache of {model_id: {"prompt": $/tok, "completion": $/tok}}
_pricing_cache: dict[str, dict[str, float]] | None = None


def _fetch_pricing(base_url: str) -> dict[str, dict[str, float]]:
    """Fetch and parse OpenRouter's model pricing list. ~50KB, no auth needed."""
    global _pricing_cache
    if _pricing_cache is not None:
        return _pricing_cache
    try:
        resp = httpx.get(f"{base_url}/models", timeout=10.0)
        resp.raise_for_status()
        data = resp.json().get("data", [])
        out = {}
        for m in data:
            pricing = m.get("pricing") or {}
            try:
                out[m["id"]] = {
                    "prompt": float(pricing.get("prompt", "0")),
                    "completion": float(pricing.get("completion", "0")),
                }
            except (ValueError, TypeError):
                continue
        _pricing_cache = out
        return out
    except Exception:
        # Network/parse failure — return empty so cost just shows as None
        _pricing_cache = {}
        return {}


class OpenRouterProvider(LLMProvider):
    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        api_key: str | None = None,
        base_url: str = DEFAULT_BASE_URL,
        # Optional metadata OpenRouter shows in their dashboard
        app_name: str = "fishflow",
        app_url: str | None = None,
    ):
        self._model = model
        self._base_url = base_url
        headers = {"X-Title": app_name}
        if app_url:
            headers["HTTP-Referer"] = app_url
        self._client = OpenAI(
            api_key=api_key or os.environ.get("OPENROUTER_API_KEY"),
            base_url=base_url,
            default_headers=headers,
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
        # OpenAI-compatible API uses a single messages list with system as a role.
        oai_messages = []
        if system:
            oai_messages.append({"role": "system", "content": system})
        oai_messages.extend({"role": m.role, "content": m.content} for m in messages)

        start = time.time()
        response = self._client.chat.completions.create(
            model=self._model,
            messages=oai_messages,
            max_tokens=max_tokens,
            temperature=temperature,
        )
        duration = time.time() - start

        choice = response.choices[0]
        in_tokens = response.usage.prompt_tokens if response.usage else 0
        out_tokens = response.usage.completion_tokens if response.usage else 0

        # Compute cost from cached pricing
        cost = None
        pricing = _fetch_pricing(self._base_url).get(self._model)
        if pricing:
            cost = in_tokens * pricing["prompt"] + out_tokens * pricing["completion"]

        return GenerateResult(
            text=choice.message.content or "",
            input_tokens=in_tokens,
            output_tokens=out_tokens,
            model=response.model,
            stop_reason=choice.finish_reason,
            cost_usd=cost,
            duration_seconds=duration,
        )
