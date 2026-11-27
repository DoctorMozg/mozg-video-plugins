"""The footage checks: what is not built yet, a baseline that only shrinks."""

from __future__ import annotations

from check_docs import not_built_in
from dramakit.rules import RuleRegistry

# A name leaves this set in the commit that ships its check; an empty set means the group is done.
NOT_BUILT: frozenset[str] = frozenset()


class TestTheBaseline:
    def test_the_checks_the_rules_name_and_the_code_lacks_are_those_listed_here(
        self, shipped_registry: RuleRegistry
    ) -> None:
        assert not_built_in(shipped_registry, "footage") == NOT_BUILT
