"""SCR-006, SCR-007 and SCR-008: what the beat checks flag and what they let through."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from dramakit.catalog import Catalog
from dramakit.families import Families, FamilyParams, Template
from dramakit.findings import FixKind
from dramakit.subject import Unavailable
from issue_docs import paths
from vocab_docs import MakeSubject, found

STATE_CHANGE = "vocab.beat_state_change"
CARRIED_BY = "vocab.beat_carried_by"
FUNCTION = "vocab.beat_function"
SECOND = "script.beats[1]"


class TestBeatStateChange:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_an_example_states_what_changes_in_every_beat(
        self, make_subject: MakeSubject, base: str
    ) -> None:
        assert found(STATE_CHANGE, make_subject(base=base)) == []

    @pytest.mark.parametrize("blank", [None, "", "  \t"])
    def test_a_beat_with_no_change_stated_is_flagged_at_that_field(
        self, make_subject: MakeSubject, blank: str | None
    ) -> None:
        issues = found(STATE_CHANGE, make_subject({f"{SECOND}.state_change": blank}))

        assert paths(issues) == [f"{SECOND}.state_change"]

    def test_every_beat_without_a_change_is_flagged_in_list_order(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {"script.beats[0].state_change": None, f"{SECOND}.state_change": None}
        )

        assert paths(found(STATE_CHANGE, subject)) == [
            "script.beats[0].state_change",
            f"{SECOND}.state_change",
        ]

    def test_the_finding_names_the_beat_and_the_condition_checked(
        self, make_subject: MakeSubject
    ) -> None:
        [issue] = found(STATE_CHANGE, make_subject({f"{SECOND}.state_change": None}))

        assert (issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "Beat 'b2' does not say what changes in it.",
            f"{SECOND}.state_change is empty, and every beat states its change",
            FixKind.CREATIVE,
            "Write one phrase for what is true at the end of the beat and was not at its start.",
        )


class TestBeatCarriedBy:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_an_example_says_what_carries_every_beat(
        self, make_subject: MakeSubject, base: str
    ) -> None:
        assert found(CARRIED_BY, make_subject(base=base)) == []

    @pytest.mark.parametrize("carrier", ["visual", "dialogue", "sound", "narration"])
    def test_each_carrier_the_contract_knows_is_accepted(
        self, make_subject: MakeSubject, carrier: str
    ) -> None:
        assert found(CARRIED_BY, make_subject({f"{SECOND}.carried_by": carrier})) == []

    def test_a_beat_that_says_nothing_about_its_carrier_is_flagged_at_that_field(
        self, make_subject: MakeSubject
    ) -> None:
        issues = found(CARRIED_BY, make_subject({f"{SECOND}.carried_by": None}))

        assert paths(issues) == [f"{SECOND}.carried_by"]

    def test_every_beat_without_a_carrier_is_flagged_in_list_order(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"script.beats[0].carried_by": None, f"{SECOND}.carried_by": None})

        assert paths(found(CARRIED_BY, subject)) == [
            "script.beats[0].carried_by",
            f"{SECOND}.carried_by",
        ]

    def test_the_finding_names_the_beat_and_lists_the_carriers_it_may_have(
        self, make_subject: MakeSubject
    ) -> None:
        [issue] = found(CARRIED_BY, make_subject({f"{SECOND}.carried_by": None}))

        assert (issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "Beat 'b2' does not say what carries it.",
            f"{SECOND}.carried_by is not set, and it is one of visual, dialogue, sound, narration",
            FixKind.CREATIVE,
            "Set carried_by to the one of visual, dialogue, sound, narration that tells the beat "
            "to the viewer.",
        )


@pytest.fixture
def social_families(
    make_families: Callable[..., Families],
    make_params: Callable[..., FamilyParams],
    make_template: Callable[..., Template],
) -> Families:
    """The family social with two templates of its own, so no test reads the shipped stages."""
    one_act = make_template(id="one-act", families=("social",))
    recap = make_template(
        id="recap",
        families=("social",),
        stages=("teardown", "work", "result"),
        hook_stage="teardown",
        catalyst=None,
        exposition=None,
    )
    return make_families(
        names=("social",),
        params={"social": make_params(family="social")},
        templates=(one_act, recap),
    )


@pytest.fixture
def social_catalog(make_catalog: Callable[..., Catalog], social_families: Families) -> Catalog:
    return make_catalog(families=social_families)


class TestBeatFunction:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_an_example_gives_every_beat_a_function_of_its_template(
        self, make_subject: MakeSubject, base: str
    ) -> None:
        assert found(FUNCTION, make_subject(base=base)) == []

    @pytest.mark.parametrize("stage", ["hook", "catalyst", "development", "turn", "ending"])
    def test_a_stage_of_the_named_template_is_accepted(
        self, make_subject: MakeSubject, social_catalog: Catalog, stage: str
    ) -> None:
        subject = make_subject({f"{SECOND}.function": stage}, catalog=social_catalog)

        assert found(FUNCTION, subject) == []

    @pytest.mark.parametrize("name", ["plant", "payoff"])
    def test_planting_and_paying_off_are_fields_of_a_beat_and_no_function(
        self, make_subject: MakeSubject, social_catalog: Catalog, name: str
    ) -> None:
        subject = make_subject({f"{SECOND}.function": name}, catalog=social_catalog)

        assert paths(found(FUNCTION, subject)) == [f"{SECOND}.function"]

    def test_a_beat_that_plants_keeps_a_stage_for_its_function(
        self, make_subject: MakeSubject, social_catalog: Catalog
    ) -> None:
        edits = {f"{SECOND}.function": "hook", f"{SECOND}.plants": ["a wet rope"]}

        assert found(FUNCTION, make_subject(edits, catalog=social_catalog)) == []

    def test_a_stage_of_another_template_is_flagged_when_the_brief_names_its_template(
        self, make_subject: MakeSubject, social_catalog: Catalog
    ) -> None:
        subject = make_subject({f"{SECOND}.function": "teardown"}, catalog=social_catalog)

        assert paths(found(FUNCTION, subject)) == [f"{SECOND}.function"]

    @pytest.mark.parametrize("stage", ["teardown", "work", "hook"])
    def test_the_stages_of_every_template_of_the_family_are_accepted_when_none_is_named(
        self, make_subject: MakeSubject, social_catalog: Catalog, stage: str
    ) -> None:
        subject = make_subject(
            {f"{SECOND}.function": stage, "brief.structure_template": None},
            catalog=social_catalog,
        )

        assert found(FUNCTION, subject) == []

    def test_a_template_the_plugin_lacks_leaves_the_family_to_judge_and_is_not_an_error(
        self, make_subject: MakeSubject, social_catalog: Catalog
    ) -> None:
        subject = make_subject(
            {"brief.structure_template": "no-such@9", f"{SECOND}.function": "work"},
            catalog=social_catalog,
        )

        assert found(FUNCTION, subject) == []

    @pytest.mark.parametrize("function", ["flashback", "Hook", "hook-"])
    def test_a_word_that_is_no_function_name_is_flagged_even_when_it_looks_close(
        self, make_subject: MakeSubject, social_catalog: Catalog, function: str
    ) -> None:
        subject = make_subject({f"{SECOND}.function": function}, catalog=social_catalog)

        assert paths(found(FUNCTION, subject)) == [f"{SECOND}.function"]

    @pytest.mark.parametrize("blank", [None, "", "  "])
    def test_a_beat_with_no_function_is_flagged_as_naming_none(
        self, make_subject: MakeSubject, social_catalog: Catalog, blank: str | None
    ) -> None:
        subject = make_subject({f"{SECOND}.function": blank}, catalog=social_catalog)

        [issue] = found(FUNCTION, subject)

        assert (issue.path, issue.message, issue.quote) == (
            f"{SECOND}.function",
            "Beat 'b2' names no function; it takes a function name of the template one-act@1.",
            f"{SECOND}.function is not set, and the function names of the template one-act@1 "
            "are catalyst, development, ending, hook, turn",
        )

    def test_the_finding_names_the_template_and_lists_its_function_names_in_order(
        self, make_subject: MakeSubject, social_catalog: Catalog
    ) -> None:
        subject = make_subject({f"{SECOND}.function": "teardown"}, catalog=social_catalog)

        [issue] = found(FUNCTION, subject)

        assert (issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "Beat 'b2' has the function 'teardown', which is not a function name of "
            "the template one-act@1.",
            f"{SECOND}.function is 'teardown', and the function names of the template "
            "one-act@1 are catalyst, development, ending, hook, turn",
            FixKind.CREATIVE,
            "Give the beat one of the function names: catalyst, development, ending, hook, turn.",
        )

    def test_the_finding_names_the_family_when_the_brief_names_no_template(
        self, make_subject: MakeSubject, social_catalog: Catalog
    ) -> None:
        subject = make_subject(
            {f"{SECOND}.function": "flashback", "brief.structure_template": None},
            catalog=social_catalog,
        )

        [issue] = found(FUNCTION, subject)

        assert "the templates of the family social" in issue.message

    def test_every_beat_with_a_wrong_function_is_flagged_in_list_order(
        self, make_subject: MakeSubject, social_catalog: Catalog
    ) -> None:
        subject = make_subject(
            {"script.beats[0].function": "x", f"{SECOND}.function": "y"}, catalog=social_catalog
        )

        assert paths(found(FUNCTION, subject)) == [
            "script.beats[0].function",
            f"{SECOND}.function",
        ]


class TestAScriptMapWithoutBeats:
    @pytest.mark.parametrize("check", [STATE_CHANGE, CARRIED_BY, FUNCTION])
    def test_every_beat_check_is_skipped_not_passed(
        self, make_subject: MakeSubject, check: str
    ) -> None:
        with pytest.raises(Unavailable, match="the script map has no beat"):
            found(check, make_subject({"script.beats": []}))
