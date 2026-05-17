"""LLM provider abstraction layer.

All agents call LLMs through a `LLMProvider` interface so the underlying model
is swappable via configuration. This keeps the system model-agnostic per
project_llm_architecture_decision.md.

Usage:
    from fishflow.llm import get_provider, Message

    llm = get_provider("claude")
    result = llm.generate(
        messages=[Message(role="user", content="Hello")],
        system="You are a helpful assistant.",
    )
    print(result.text)
"""

from fishflow.llm.provider import GenerateResult, LLMProvider, Message


def get_provider(name: str, **kwargs) -> LLMProvider:
    """Factory: instantiate a provider by short name.

    Supported names:
        - 'claude' / 'anthropic' — direct Anthropic API (needs ANTHROPIC_API_KEY)
        - 'openrouter' — OpenRouter unified API (needs OPENROUTER_API_KEY).
            Model name uses vendor/model format, e.g. 'anthropic/claude-sonnet-4.5'.
        - 'bedrock' — AWS Bedrock in `AWS_REGION` (IAM-based auth; no API key).
            Model ID uses Bedrock dotted-versioned form, e.g.
            'anthropic.claude-sonnet-4-5-20250929-v1:0'. Closes the carbon
            story end-to-end (CFD + LLM both attribute to one region).

    Future: 'openai', 'gemini', 'fine_tuned_hydraulics', generic 'openai_compatible'
    for self-hosted vLLM / ollama / LM Studio.
    """
    name = name.lower()
    if name in ("claude", "anthropic"):
        from fishflow.llm.claude import ClaudeProvider
        return ClaudeProvider(**kwargs)
    if name == "openrouter":
        from fishflow.llm.openrouter import OpenRouterProvider
        return OpenRouterProvider(**kwargs)
    if name == "bedrock":
        from fishflow.llm.bedrock import BedrockProvider
        return BedrockProvider(**kwargs)
    raise ValueError(
        f"Unknown LLM provider: {name!r}. Supported: claude, anthropic, openrouter, bedrock."
    )


__all__ = ["LLMProvider", "Message", "GenerateResult", "get_provider"]
