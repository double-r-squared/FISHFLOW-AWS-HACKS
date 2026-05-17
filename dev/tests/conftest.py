"""Pytest fixtures shared across the test suite."""

from pathlib import Path

import pytest
from dotenv import find_dotenv, load_dotenv

from fishflow.knowledge.loader import KnowledgeLoader

# Auto-load .env so integration tests pick up API keys without `export ...`
load_dotenv(find_dotenv(), override=False)


def pytest_addoption(parser):
    parser.addoption(
        "--run-paid", action="store_true", default=False,
        help="Run tests marked @pytest.mark.paid (real LLM API calls; cost money).",
    )


def pytest_collection_modifyitems(config, items):
    if config.getoption("--run-paid"):
        return
    skip_paid = pytest.mark.skip(reason="paid LLM test (use --run-paid to enable)")
    for item in items:
        if "paid" in item.keywords:
            item.add_marker(skip_paid)


REPO_ROOT = Path(__file__).parent.parent
KNOWLEDGE_ROOT = REPO_ROOT / "knowledge"
EXAMPLES_DIR = REPO_ROOT / "examples"


@pytest.fixture
def knowledge_root() -> Path:
    return KNOWLEDGE_ROOT


@pytest.fixture
def loader(knowledge_root) -> KnowledgeLoader:
    return KnowledgeLoader(knowledge_root)


@pytest.fixture
def sample_input() -> dict:
    """The reference input file from examples/."""
    import json
    return json.loads((EXAMPLES_DIR / "sample_input.json").read_text())


class MockLLMProvider:
    """Minimal LLMProvider for tests that exercise agent logic without API calls."""

    def __init__(self, response_text: str = "{}", model: str = "mock"):
        self._response = response_text
        self._model = model
        self.last_messages: list = []
        self.last_max_tokens: int = 0

    @property
    def model_name(self) -> str:
        return self._model

    def generate(self, messages, system=None, max_tokens=4096, temperature=0.7):
        from fishflow.llm.provider import GenerateResult
        self.last_messages = messages
        self.last_max_tokens = max_tokens
        return GenerateResult(
            text=self._response,
            input_tokens=len(str(messages)) // 4,
            output_tokens=len(self._response) // 4,
            model=self._model,
            stop_reason="end_turn",
        )


@pytest.fixture
def mock_llm():
    return MockLLMProvider
