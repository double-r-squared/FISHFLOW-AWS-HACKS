"""Pytest config — make `deploy.handlers...` imports work from this dir.

Run from the repo root with:
    ( cd deploy && python3 -m pytest tests/ -v )

or directly:
    python3 -m pytest deploy/tests/ -v
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
