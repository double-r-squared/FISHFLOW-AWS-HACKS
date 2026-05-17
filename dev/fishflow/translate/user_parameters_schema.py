"""Validation of the ``user_parameters`` dict loaded from input.json.

Subtask 47 (2026-05-15) split user-supplied parameters into two buckets:

* **Operational**: ``discharge_cms``, ``slope_pct``, ``water_depth_m``,
  ``biological_pool_count``. These are scenario-level knobs the user
  controls and stay in ``user_parameters``.

* **Geometric**: ``slot_width_m``, ``pool_length_m``, ``pool_width_m``,
  ``pool_count``. Pre-47 these were declared in input.json and silently
  drifted from the STL's actual geometry (sketch-2 declared 0.30 m slot;
  STL had 0.381 m). They're now measured from the STL by
  :mod:`byom.slot_detection` and persisted in
  ``geometric_descriptors.json`` alongside the mesh.

This module raises a hard ``ValueError`` if any of the retired fields
appear in a freshly-loaded input.json. The check fires at the input
boundary (translator agent, perturbation evaluator) so a stale fixture
fails immediately with a clear pointer to the new contract.
"""
from __future__ import annotations

_RETIRED_GEOMETRIC_FIELDS: tuple[str, ...] = (
    "slot_width_m",
    "pool_length_m",
    "pool_width_m",
)

_RENAMED_FIELDS: dict[str, str] = {
    "pool_count": "biological_pool_count",
}


def validate_user_parameters(user_parameters: dict) -> None:
    """Raise :class:`ValueError` if ``user_parameters`` contains any retired
    or renamed field from the pre-subtask-47 schema.

    Operational fields (``discharge_cms``, ``slope_pct``, ``water_depth_m``,
    ``biological_pool_count``) are not validated for presence here — that's
    the caller's responsibility per consumer (e.g.
    :func:`fishflow.translate.derived_values.compute_derived_values` checks
    its own required keys). This validator's job is narrowly to refuse the
    pre-47 schema so the silent-drift class of bug stays dead.
    """
    retired = [k for k in _RETIRED_GEOMETRIC_FIELDS if k in user_parameters]
    renamed = [k for k in _RENAMED_FIELDS if k in user_parameters]
    if not retired and not renamed:
        return

    messages: list[str] = []
    if retired:
        messages.append(
            "user_parameters contains retired geometric field(s): "
            f"{retired}. Subtask 47 (2026-05-15) made the STL the single "
            "source of truth for geometric measurements — these fields are "
            "now measured from the STL and written to "
            "geometric_descriptors.json alongside the mesh. Remove them "
            "from input.json.",
        )
    for old_name in renamed:
        new_name = _RENAMED_FIELDS[old_name]
        messages.append(
            f"user_parameters uses retired field name {old_name!r}; "
            f"rename to {new_name!r} (subtask 47, 2026-05-15: makes "
            "biological-vs-geometric grouping explicit).",
        )
    raise ValueError(" | ".join(messages))
