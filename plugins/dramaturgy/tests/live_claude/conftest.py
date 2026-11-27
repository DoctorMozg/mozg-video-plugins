"""Fixtures of the live judge runs: the cap, the model and a round folder written by dramakit."""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

import pytest
from live_claude.runner import PLUGIN_DIR, Round, write_round

EXAMPLES = PLUGIN_DIR.parents[1] / "contracts" / "production-package" / "examples"
# Earlier rounds spent about 40-45k tokens a pass (n = 2); the cap above that is UNTESTED.
DEFAULT_CAP_USD = 2.0
CAP_VARIABLE = "DRAMA_JUDGE_CAP_USD"
MODEL_VARIABLE = "DRAMA_JUDGE_MODEL"


@pytest.fixture
def cap_usd() -> float:
    """The most one run may spend: DRAMA_JUDGE_CAP_USD, else 2 dollars."""
    return float(os.environ.get(CAP_VARIABLE, DEFAULT_CAP_USD))


@pytest.fixture
def judge_model() -> str | None:
    """DRAMA_JUDGE_MODEL, else None: the session default, as drama-review starts its judges."""
    return os.environ.get(MODEL_VARIABLE) or None


@pytest.fixture
def make_round(tmp_path: Path) -> Callable[[str, str], Round]:
    """A copy of a contract example and the round folder of one of its passes."""

    def make(example: str, pass_name: str) -> Round:
        package = tmp_path / f"{example}.json"
        package.write_bytes((EXAMPLES / f"{example}.json").read_bytes())
        return write_round(package, tmp_path / "round", pass_name)

    return make
