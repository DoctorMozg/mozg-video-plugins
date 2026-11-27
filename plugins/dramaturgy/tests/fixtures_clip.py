"""Fixtures for the clip planner tests."""

from __future__ import annotations

import pytest
from clip_docs import MakePackage, PlanOf, planner
from dramakit.catalog import Catalog


@pytest.fixture
def plan_of(make_package: MakePackage, shipped_catalog: Catalog) -> PlanOf:
    """The clip plan of the example package with edits, by the shipped data or another catalog."""
    return planner(make_package, shipped_catalog)
