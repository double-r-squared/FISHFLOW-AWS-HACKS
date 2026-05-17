"""Geometry helpers for FishFlow.

Subtask 47 (2026-05-15): STL becomes the source of truth for geometric
measurements (slot widths, chamber bbox, pool count). Replaces the
previous practice of trusting ``user_parameters.slot_width_m`` etc.,
which silently drifted from the STL's actual geometry on sketch-2.stl.

Public API: :func:`fishflow.geometry.slot_detection.detect_slots` — a
re-export of :mod:`byom.slot_detection`. The algorithm itself lives in
``byom/`` so that BYOM's deployable artifact can produce
``geometric_descriptors.json`` at preprocess time without taking a
dependency on the larger fishflow codebase.
"""
