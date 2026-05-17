"""FishFlow agents.

Each agent has a single responsibility:
- Translator: user input + knowledge → OpenFOAM case files
- Executor: monitors residuals, decides convergence/divergence (TODO)
- Biology: CFD output + species thresholds → fish-friendliness verdict (TODO)
- Report: verdict → PDF report (TODO)

All agents are stateless functions wrapped in a class for dependency injection.
They never call LLMs directly — only via fishflow.llm.LLMProvider.
"""

from fishflow.agents.biology import BiologyAgent, BiologyVerdict
from fishflow.agents.translator import TranslationResult, TranslatorAgent

__all__ = ["TranslatorAgent", "TranslationResult", "BiologyAgent", "BiologyVerdict"]
