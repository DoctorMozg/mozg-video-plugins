"""CHR-020: every location has a spec, the sentence that each shot set in it repeats."""

from __future__ import annotations

import pytest
from bare_docs import BARE
from dramakit.findings import FixKind
from dramakit.vocab_specs import location_specs
from issue_docs import one, paths, skipped
from package_docs import MakeSubject

NO_LOCATION = "the package lists no location"


def second_place(spec: str | None) -> dict[str, object]:
    """The edit that adds a place with this spec after the harbour."""
    place = {"id": "pier", "name": "The pier", "spec": spec}
    return {"locations": lambda old: [*old, place]}


class TestLocationsWithASpec:
    def test_the_harbour_example_describes_its_place(self, make_subject: MakeSubject) -> None:
        assert location_specs(make_subject()) == []

    def test_the_kitchen_example_has_no_place_and_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: location_specs(make_subject(base="kitchen"))) == NO_LOCATION

    def test_a_package_with_no_bible_is_skipped_too(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: location_specs(make_subject(BARE))) == NO_LOCATION

    def test_a_second_place_with_a_spec_passes(self, make_subject: MakeSubject) -> None:
        assert location_specs(make_subject(second_place("a long pier of grey planks"))) == []


class TestALocationWithNoSpec:
    @pytest.mark.parametrize("spec", [None, "", "   "])
    def test_a_missing_or_blank_spec_is_a_finding_at_the_spec(
        self, make_subject: MakeSubject, spec: str | None
    ) -> None:
        assert paths(location_specs(make_subject({"locations[0].spec": spec}))) == [
            "locations[0].spec"
        ]

    def test_the_message_names_the_place_and_what_the_prompt_loses(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(location_specs(make_subject({"locations[0].spec": None})))

        assert issue.message == (
            "The location 'harbour' has no spec, so the prompt of each shot set there "
            "describes the place by its name alone."
        )

    def test_the_quote_says_what_the_plan_writes_into_each_prompt(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(location_specs(make_subject({"locations[0].spec": None})))

        assert issue.quote == (
            "locations[0].spec is not set; the plan writes the name, spec, time of day and "
            "lighting of a place into the prompt of every shot set in it"
        )

    def test_the_fix_is_for_a_writer_to_make(self, make_subject: MakeSubject) -> None:
        issue = one(location_specs(make_subject({"locations[0].spec": None})))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Write the spec: what the place is made of and what never moves in it, "
            "in one sentence.",
        )

    def test_only_the_place_without_a_spec_is_a_finding(self, make_subject: MakeSubject) -> None:
        issues = location_specs(make_subject(second_place(None)))

        assert paths(issues) == ["locations[1].spec"]

    def test_every_place_without_a_spec_is_a_finding_in_list_order(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"locations[0].spec": None, **second_place(" ")})

        assert paths(location_specs(subject)) == ["locations[0].spec", "locations[1].spec"]
