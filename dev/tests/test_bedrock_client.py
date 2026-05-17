"""Unit tests for fishflow.llm.bedrock.BedrockProvider.

Uses a MagicMock for the bedrock-runtime client (avoids moto's evolving
Bedrock support + matches the rest of the suite's dependency-injection
style). The provider's bedrock_client kwarg is the injection seam.
"""
from __future__ import annotations

import io
import json
from unittest.mock import MagicMock

import pytest
from botocore.exceptions import ClientError

from fishflow.llm import get_provider
from fishflow.llm.bedrock import (
    BEDROCK_PRICING,
    BedrockError,
    BedrockProvider,
    _compute_cost,
)
from fishflow.llm.provider import Message


SONNET = "us.anthropic.claude-sonnet-4-5-20250929-v1:0"


def _fake_invoke_response(text: str, in_tokens: int = 100, out_tokens: int = 50,
                          model: str = SONNET, stop_reason: str = "end_turn") -> dict:
    """Mirror Bedrock's invoke_model response shape — a dict whose `body`
    is a `StreamingBody`-like object with `.read()` returning JSON bytes."""
    body_payload = {
        "id": "msg_test_001",
        "type": "message",
        "role": "assistant",
        "content": [{"type": "text", "text": text}],
        "model": model,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": in_tokens, "output_tokens": out_tokens},
    }
    return {"body": io.BytesIO(json.dumps(body_payload).encode("utf-8"))}


# -- happy paths ---------------------------------------------------------

def test_generate_returns_text_and_usage() -> None:
    client = MagicMock()
    client.invoke_model.return_value = _fake_invoke_response(
        "fish ladder verdict prose", in_tokens=1234, out_tokens=567
    )
    provider = BedrockProvider(model=SONNET, bedrock_client=client)
    result = provider.generate(
        messages=[Message(role="user", content="Assess this case.")],
        max_tokens=2048,
        temperature=0.2,
    )
    assert result.text == "fish ladder verdict prose"
    assert result.input_tokens == 1234
    assert result.output_tokens == 567
    assert result.model == SONNET
    assert result.stop_reason == "end_turn"
    # Cost: 1234 * 3/M + 567 * 15/M = 0.003702 + 0.008505 = 0.012207
    assert result.cost_usd == pytest.approx(0.012207, abs=1e-6)
    # And the call shape was correct (Anthropic Messages on Bedrock)
    kwargs = client.invoke_model.call_args.kwargs
    assert kwargs["modelId"] == SONNET
    body = json.loads(kwargs["body"])
    assert body["anthropic_version"] == "bedrock-2023-05-31"
    assert body["max_tokens"] == 2048
    assert body["temperature"] == 0.2
    assert body["messages"] == [{"role": "user", "content": "Assess this case."}]
    assert "system" not in body  # no system prompt this call


def test_generate_with_system_includes_system_in_body() -> None:
    """system kwarg → body.system field per Anthropic Messages spec."""
    client = MagicMock()
    client.invoke_model.return_value = _fake_invoke_response("ok")
    provider = BedrockProvider(model=SONNET, bedrock_client=client)
    provider.generate(
        messages=[Message(role="user", content="Hello")],
        system="You are a biology assistant.",
    )
    body = json.loads(client.invoke_model.call_args.kwargs["body"])
    assert body["system"] == "You are a biology assistant."


def test_text_concats_multiple_content_blocks() -> None:
    """Anthropic Messages content is a list of typed blocks — sum the
    text-typed ones, ignore others."""
    client = MagicMock()
    body_payload = {
        "content": [
            {"type": "text", "text": "part-1 "},
            {"type": "tool_use", "name": "x"},  # non-text block ignored
            {"type": "text", "text": "part-2"},
        ],
        "model": SONNET,
        "stop_reason": "end_turn",
        "usage": {"input_tokens": 10, "output_tokens": 20},
    }
    client.invoke_model.return_value = {
        "body": io.BytesIO(json.dumps(body_payload).encode("utf-8"))
    }
    provider = BedrockProvider(model=SONNET, bedrock_client=client)
    result = provider.generate(messages=[Message(role="user", content="hi")])
    assert result.text == "part-1 part-2"


# -- error paths ---------------------------------------------------------

def test_client_error_raises_bedrock_error() -> None:
    """botocore.ClientError (e.g., AccessDeniedException, ThrottlingException)
    surfaces as BedrockError — single exception class for the caller's
    fallback path."""
    client = MagicMock()
    client.invoke_model.side_effect = ClientError(
        {"Error": {"Code": "AccessDeniedException", "Message": "no access"}},
        "InvokeModel",
    )
    provider = BedrockProvider(model=SONNET, bedrock_client=client)
    with pytest.raises(BedrockError, match="invoke_model failed"):
        provider.generate(messages=[Message(role="user", content="hi")])


def test_malformed_body_raises_bedrock_error() -> None:
    """Garbled response body parses to a non-JSON error → BedrockError."""
    client = MagicMock()
    client.invoke_model.return_value = {"body": io.BytesIO(b"not json")}
    provider = BedrockProvider(model=SONNET, bedrock_client=client)
    with pytest.raises(BedrockError, match="could not parse"):
        provider.generate(messages=[Message(role="user", content="hi")])


# -- cost computation ----------------------------------------------------

def test_compute_cost_known_model() -> None:
    """1M input tokens at $3/M + 1M output at $15/M = $18.00."""
    cost = _compute_cost(SONNET, in_tokens=1_000_000, out_tokens=1_000_000)
    assert cost == pytest.approx(18.0, abs=1e-6)


def test_compute_cost_unknown_model_returns_none() -> None:
    """Models not in BEDROCK_PRICING produce cost=None rather than raising —
    the rest of the pipeline tolerates None and surfaces it as "unknown"."""
    assert _compute_cost("anthropic.something-not-in-table", 100, 100) is None


def test_pricing_table_has_default_model() -> None:
    """Guardrail: the default model must always carry a price entry,
    otherwise every smoke run logs cost=None."""
    from fishflow.llm.bedrock import DEFAULT_MODEL
    assert DEFAULT_MODEL in BEDROCK_PRICING


# -- factory dispatch ----------------------------------------------------

def test_get_provider_bedrock_builds_without_network_call() -> None:
    """`get_provider("bedrock", ...)` returns a BedrockProvider. boto3 is
    lazy — constructing the client doesn't hit the network."""
    provider = get_provider(
        "bedrock",
        model=SONNET,
        # Inject a stub client so we don't even construct a real boto3 one.
        bedrock_client=MagicMock(),
    )
    assert isinstance(provider, BedrockProvider)
    assert provider.model_name == SONNET
