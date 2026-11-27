"""The vocabulary checks: what is not built yet, a baseline that only shrinks, and the wiring."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from check_docs import declared_in, not_built_in
from dramakit.check_vocab import EVALUATORS
from dramakit.rules import RuleRegistry

CheckPackage = Callable[..., tuple[int, dict[str, Any], str]]

# A name leaves this set in the commit that ships its check; an empty set means the group is done.
NOT_BUILT: frozenset[str] = frozenset()


class TestTheBaseline:
    def test_the_checks_the_rules_name_and_the_code_lacks_are_those_listed_here(
        self, shipped_registry: RuleRegistry
    ) -> None:
        assert not_built_in(shipped_registry, "vocab") == NOT_BUILT


class TestTheWiring:
    def test_every_check_built_is_one_the_rules_name_in_this_group(
        self, shipped_registry: RuleRegistry
    ) -> None:
        assert set(EVALUATORS) <= declared_in(shipped_registry, "vocab")

    def test_what_is_built_and_what_is_not_make_up_the_checks_the_rules_name(
        self, shipped_registry: RuleRegistry
    ) -> None:
        assert set(EVALUATORS) | NOT_BUILT == declared_in(shipped_registry, "vocab")

    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_an_example_draws_no_finding_from_the_group(
        self, check_package: CheckPackage, base: str
    ) -> None:
        _, report, _ = check_package(base=base, argv=["--group", "vocab"])

        assert report["findings"] == []
