"""Fixtures for the command line: data sources, a run of the command, broken data files."""

from __future__ import annotations

import io
from collections.abc import Callable, Mapping
from collections.abc import Set as AbstractSet
from dataclasses import replace
from datetime import date

import pytest
from check_docs import finds_nothing
from dramakit.app import build_command_line
from dramakit.errors import DataFileError
from dramakit.families import Families
from dramakit.families_loader import FamiliesSource
from dramakit.gates_loader import GatesSource
from dramakit.names import NameSet
from dramakit.names_loader import NamesSource
from dramakit.profiles import Profiles
from dramakit.profiles_loader import ProfilesSource
from dramakit.rates import RatePack
from dramakit.rates_loader import RatePackSource
from dramakit.review_data import ReviewData
from dramakit.review_loader import ReviewSource
from dramakit.rules import RuleRegistry
from dramakit.rules_loader import RegistrySource
from dramakit.sources import Sources
from dramakit.subject import Evaluator
from fixtures_rules import TODAY
from gates_docs import one_gate_plan

Run = Callable[..., tuple[int, str, str]]


@pytest.fixture
def make_sources(
    small_registry: RuleRegistry,
    small_pack: RatePack,
    small_families: Families,
    small_profiles: Profiles,
    small_names: NameSet,
    small_review: ReviewData,
) -> Callable[..., Sources]:
    """The small data files as sources; a keyword (`names=...`) swaps in another source."""

    def make(
        *,
        registry: RegistrySource | None = None,
        rates: RatePackSource | None = None,
        families: FamiliesSource | None = None,
        profiles: ProfilesSource | None = None,
        names: NamesSource | None = None,
        review: ReviewSource | None = None,
        gates: GatesSource | None = None,
    ) -> Sources:
        return Sources(
            registry=registry or (lambda: small_registry),
            rates=rates or (lambda: small_pack),
            families=families or (lambda pack: small_families),
            profiles=profiles or (lambda pack: small_profiles),
            names=names or (lambda: small_names),
            review=review or (lambda: small_review),
            gates=gates or one_gate_plan,
        )

    return make


@pytest.fixture
def run_dramakit(small_registry: RuleRegistry, make_sources: Callable[..., Sources]) -> Run:
    """Runs the dramakit command line; the code has the small registry's checks, none of which
    finds anything, unless `implemented` names others or `evaluators` are given.
    """

    def run(
        *argv: str,
        load: RegistrySource | None = None,
        pack: RatePackSource | None = None,
        sources: Sources | None = None,
        today: date = TODAY,
        implemented: AbstractSet[str] | None = None,
        evaluators: Mapping[str, Evaluator] | None = None,
    ) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        base = sources or make_sources()
        names = small_registry.scripted_checks() if implemented is None else implemented
        command_line = build_command_line(
            replace(base, registry=load or base.registry, rates=pack or base.rates),
            lambda: today,
            {name: finds_nothing for name in names} if evaluators is None else evaluators,
        )
        status = command_line.run(argv, out, err)
        return status, out.getvalue(), err.getvalue()

    return run


@pytest.fixture
def broken_load() -> RegistrySource:
    def load() -> RuleRegistry:
        raise DataFileError("the rules registry is broken: rules[0] has no statement")

    return load


@pytest.fixture
def broken_pack() -> RatePackSource:
    def load() -> RatePack:
        raise DataFileError("the rates file is broken: rates[0] has no unit")

    return load
