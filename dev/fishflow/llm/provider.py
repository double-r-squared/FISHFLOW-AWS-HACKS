"""Abstract LLM provider interface.

Any model integration (Claude, GPT, fine-tuned local, etc.) implements this
interface. Agent code only depends on the interface, never on a concrete
provider — that's what makes the system model-agnostic.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Literal


Role = Literal["user", "assistant"]


@dataclass(frozen=True)
class Message:
    """One turn in a conversation."""
    role: Role
    content: str


@dataclass(frozen=True)
class GenerateResult:
    """Outcome of a single LLM generation call."""
    text: str
    input_tokens: int
    output_tokens: int
    model: str
    stop_reason: str | None = None
    cost_usd: float | None = None
    duration_seconds: float | None = None


class LLMProvider(ABC):
    """Abstract base. Subclass to add a new model integration."""

    @abstractmethod
    def generate(
        self,
        messages: list[Message],
        system: str | None = None,
        max_tokens: int = 4096,
        temperature: float = 0.7,
    ) -> GenerateResult:
        """Generate a completion from messages.

        Args:
            messages: Conversation history. System prompt is separate.
            system: Optional system-role instructions.
            max_tokens: Maximum tokens in the generated response.
            temperature: Sampling temperature, 0.0 = deterministic.

        Returns:
            GenerateResult with the response text and token usage.
        """
        ...

    @property
    @abstractmethod
    def model_name(self) -> str:
        """Identifier of the underlying model. Used for logging and audit."""
        ...
