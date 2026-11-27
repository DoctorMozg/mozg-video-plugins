"""SCR-038: no two beats of the script map share an id."""

from __future__ import annotations

import pytest
from bare_docs import BARE
from dramakit.findings import FixKind
from dramakit.package_beat_ids import beat_ids
from issue_docs import one, paths, skipped
from package_docs import Json, MakeSubject

NO_BEAT = "the script map lists no beat"


def beats_with(*ids: str) -> Json:
    """The edit that rewrites the ids of the first beats of the example."""
    return {f"script.beats[{place}].id": each for place, each in enumerate(ids)}


class TestBeatsWithIdsOfTheirOwn:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_examples_give_each_beat_an_id_of_its_own(
        self, make_subject: MakeSubject, base: str
    ) -> None:
        assert beat_ids(make_subject(base=base)) == []

    def test_a_script_map_with_no_beat_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: beat_ids(make_subject(BARE))) == NO_BEAT

    def test_one_beat_is_enough_to_be_checked(self, make_subject: MakeSubject) -> None:
        assert beat_ids(make_subject(BARE | {"script.beats": lambda old: old[:1]})) == []

    @pytest.mark.parametrize(
        "edits",
        [
            pytest.param(beats_with("B1", "b1"), id="another case"),
            pytest.param(beats_with("b 1", "b1"), id="another spelling"),
            pytest.param(beats_with("s01", "sc1"), id="the id of a shot or a scene"),
        ],
    )
    def test_ids_that_differ_in_any_way_are_two_ids(
        self, make_subject: MakeSubject, edits: Json
    ) -> None:
        assert beat_ids(make_subject(edits)) == []


class TestABeatThatTakesTheIdOfAnother:
    def test_the_later_beat_is_the_finding_and_the_message_says_where_the_id_began(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(beat_ids(make_subject({"script.beats[1].id": "b1"})))

        assert (issue.path, issue.message) == (
            "script.beats[1].id",
            "The beat id 'b1' is already the id of script.beats[0].",
        )

    def test_the_quote_gives_both_places_and_the_condition(self, make_subject: MakeSubject) -> None:
        issue = one(beat_ids(make_subject({"script.beats[1].id": "b1"})))

        assert issue.quote == (
            "script.beats[1].id is 'b1', as script.beats[0].id is; "
            "an id names one record of its list"
        )

    def test_the_fix_is_for_a_writer_to_make(self, make_subject: MakeSubject) -> None:
        issue = one(beat_ids(make_subject({"script.beats[1].id": "b1"})))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Give one of the two beats another id, and point what names it at the right one.",
        )

    def test_a_third_beat_with_the_id_is_reported_against_the_first(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"script.beats": lambda old: [*old, old[0], old[0]]})

        assert [issue.message for issue in beat_ids(subject)] == [
            "The beat id 'b1' is already the id of script.beats[0].",
            "The beat id 'b1' is already the id of script.beats[0].",
        ]

    def test_every_beat_that_repeats_an_id_is_a_finding_in_list_order(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"script.beats": lambda old: [*old, old[1], old[0]]})

        assert paths(beat_ids(subject)) == ["script.beats[2].id", "script.beats[3].id"]

    def test_an_id_in_another_script_is_compared_as_it_is_written(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(beat_ids(make_subject(beats_with("бит", "бит"))))

        assert issue.message == ("The beat id 'бит' is already the id of script.beats[0].")
