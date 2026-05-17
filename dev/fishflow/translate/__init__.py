"""Deterministic computations for the Translator stage.

Per the architectural rule "arithmetic in Python, judgment in LLM", this
package owns:

- Derived-value computation from user_parameters (inlet velocity, k, omega,
  slope body force) — the formulas have no judgment in them, only the
  conventions for parameters like turbulence intensity.
- Verification that the Translator's output uses these derived values
  exactly, without the "however / more conservative / more realistic"
  hallucination pivots that have produced wrong physics in past runs.

The Translator (LLM) gets the derived values pre-computed and is told to
use them verbatim. After the LLM emits case files, a deterministic check
parses them and confirms the values match. Mismatches fail the pipeline
loudly with a clear explanation, analogous to mesh_param_check.
"""

from fishflow.translate.derived_values import DerivedValues, compute_derived_values
from fishflow.translate.value_check import (
    DerivedValueMismatchError,
    check_translator_output,
)

__all__ = [
    "DerivedValues",
    "compute_derived_values",
    "DerivedValueMismatchError",
    "check_translator_output",
]
