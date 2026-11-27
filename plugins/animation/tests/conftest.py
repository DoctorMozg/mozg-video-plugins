"""Fixtures shared by the animkit tests."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from typing import Any

import pytest

# The repository's pytest settings leave this folder off the path, and the tests share helpers.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from anim_rig import FIXTURES


@pytest.fixture
def pendulum() -> dict[str, Any]:
    """A fresh copy of the pendulum scene that a test may change."""
    data: dict[str, Any] = json.loads((FIXTURES / "pendulum.json").read_text(encoding="utf-8"))
    return copy.deepcopy(data)
