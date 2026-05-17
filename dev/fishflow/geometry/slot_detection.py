"""Re-export of :mod:`byom.slot_detection`.

The slot-detection algorithm lives in ``byom/`` because BYOM's
``preprocess_stl`` is the canonical producer of ``geometric_descriptors.json``
and the byom package is a deployable artifact that cannot import from
``fishflow.*`` (see ``byom/preprocess.py`` module docstring).

Downstream fishflow consumers (translate, biology, verdict engine,
chamber descriptors) read the resulting JSON from the case directory and
import the dataclasses + JSON helpers through this re-export so the
``fishflow.geometry.slot_detection`` import path stays stable.
"""

from byom.slot_detection import (  # noqa: F401
    GeometricDescriptors,
    SlotMeasurement,
    detect_slots,
    from_json_dict,
    load_geometric_descriptors,
    to_json_dict,
)

__all__ = [
    "GeometricDescriptors",
    "SlotMeasurement",
    "detect_slots",
    "from_json_dict",
    "load_geometric_descriptors",
    "to_json_dict",
]
