"""Fixtures shared by the pubkit tests; a factory takes keyword changes to its valid default."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from pubkit.rules import RuleRegistry, load_rules

# The repository's pytest settings leave this folder off the path, and the tests share helpers.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fixtures_package import (  # noqa: F401
    examples_dir,
    make_document,
    suite_example,
    write_package,
)


@pytest.fixture(scope="session")
def shipped_registry() -> RuleRegistry:
    return load_rules()
