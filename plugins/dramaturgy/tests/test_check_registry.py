"""The checks the code has, gathered from one module a group, and the ratchet on the registry."""

from __future__ import annotations

import importlib

import pytest
from check_docs import breaks, finds_nothing
from dramakit.check_names import group_of
from dramakit.check_registry import EVALUATORS, GROUPS, IMPLEMENTED, gather
from dramakit.rules import RuleRegistry


class TestGather:
    def test_the_checks_of_every_group_are_gathered(self) -> None:
        gathered = gather(
            {"speech": {"speech.band": finds_nothing}, "plan": {"plan.runs": finds_nothing}}
        )

        assert set(gathered) == {"speech.band", "plan.runs"}

    def test_a_check_is_the_function_the_group_lists(self) -> None:
        gathered = gather({"speech": {"speech.band": finds_nothing, "speech.runs": breaks}})

        assert (gathered["speech.band"], gathered["speech.runs"]) == (finds_nothing, breaks)

    def test_no_group_gathers_nothing(self) -> None:
        assert gather({"speech": {}}) == {}

    def test_a_check_listed_by_another_group_is_refused(self) -> None:
        with pytest.raises(ValueError, match=r"'plan\.runs' is listed by the group 'speech'"):
            gather({"speech": {"plan.runs": finds_nothing}})

    @pytest.mark.parametrize(
        "name", ["band", "speech.", ".band", "Speech.band", "speech.Band", "speech.band.x", "a b.c"]
    )
    def test_a_name_that_is_not_a_group_a_dot_and_a_check_is_refused(self, name: str) -> None:
        with pytest.raises(ValueError, match="a check name is the group, a dot and the check"):
            gather({"speech": {name: finds_nothing}})

    def test_the_message_gives_an_example_of_a_name_in_the_group(self) -> None:
        with pytest.raises(ValueError, match=r"such as vocab\.example"):
            gather({"vocab": {"band": finds_nothing}})

    def test_the_gathered_checks_cannot_be_changed(self) -> None:
        gathered = gather({"speech": {"speech.band": finds_nothing}})

        with pytest.raises(TypeError):
            gathered["speech.extra"] = finds_nothing  # type: ignore[index]


class TestTheChecksOfTheCode:
    def test_every_group_has_a_module(self) -> None:
        assert set(GROUPS) == {
            "fountain",
            "speech",
            "budget",
            "vocab",
            "plan",
            "ledger",
            "footage",
            "package",
            "cut",
            "canon",
        }

    def test_the_evaluators_are_those_of_the_groups(self) -> None:
        listed = {name for evaluators in GROUPS.values() for name in evaluators}

        assert set(EVALUATORS) == listed

    @pytest.mark.parametrize("group", GROUPS)
    def test_a_group_reads_the_module_of_its_name(self, group: str) -> None:
        module = importlib.import_module(f"dramakit.check_{group}")

        assert GROUPS[group] is module.EVALUATORS

    @pytest.mark.parametrize("group", GROUPS)
    def test_a_group_module_offers_its_checks_read_only(self, group: str) -> None:
        with pytest.raises(TypeError):
            GROUPS[group][f"{group}.extra"] = finds_nothing  # type: ignore[index]

    @pytest.mark.parametrize("group", GROUPS)
    def test_a_group_lists_only_checks_of_its_own(self, group: str) -> None:
        assert {group_of(name) for name in GROUPS[group]} <= {group}

    def test_the_implemented_names_are_those_of_the_evaluators(self) -> None:
        assert frozenset(EVALUATORS) == IMPLEMENTED

    def test_the_evaluators_cannot_be_changed_at_run_time(self) -> None:
        with pytest.raises(TypeError):
            EVALUATORS["fountain.extra"] = finds_nothing  # type: ignore[index]


class TestTheRatchet:
    def test_every_implemented_check_is_named_by_a_rule(
        self, shipped_registry: RuleRegistry
    ) -> None:
        assert IMPLEMENTED - shipped_registry.scripted_checks() == set()

    def test_the_groups_of_the_registry_are_those_that_have_a_module(
        self, shipped_registry: RuleRegistry
    ) -> None:
        groups = {group_of(name) for name in shipped_registry.scripted_checks()}

        assert groups == set(GROUPS)
