"""SHT-031: every beat of the script map has a shot, and every shot says which beat it serves."""

from __future__ import annotations

import pytest
from bare_docs import BARE
from dramakit.findings import FixKind
from dramakit.package_beats_shot import beats_shot
from issue_docs import one, paths, skipped
from package_docs import MakeSubject

NOTHING = "the package lists no beat and no shot"


class TestBeatsThatEveryShotAndBeatAccountFor:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_examples_give_every_beat_a_shot_and_every_shot_a_beat(
        self, make_subject: MakeSubject, base: str
    ) -> None:
        assert beats_shot(make_subject(base=base)) == []

    def test_a_package_with_no_beat_and_no_shot_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: beats_shot(make_subject(BARE))) == NOTHING

    def test_one_shot_serving_the_one_beat_is_enough(self, make_subject: MakeSubject) -> None:
        subject = make_subject({"script.beats": lambda old: old[:1], "shots": lambda old: old[:1]})

        assert beats_shot(subject) == []

    def test_a_scene_that_lists_a_beat_does_not_give_the_beat_a_shot(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"shots[2].beat_id": "b1", "shots[3].beat_id": "b1"})

        assert paths(beats_shot(subject)) == ["script.beats[1].id"]


class TestAShotThatNamesNoBeat:
    def test_it_is_a_finding_at_the_beat_id(self, make_subject: MakeSubject) -> None:
        issue = one(beats_shot(make_subject({"shots[3].beat_id": None})))

        assert (issue.path, issue.message) == (
            "shots[3].beat_id",
            "Shot 's04' names no beat, so nothing says which beat it serves.",
        )

    def test_the_quote_and_the_fix_say_what_the_beat_is_for(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(beats_shot(make_subject({"shots[3].beat_id": None})))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "shots[3].beat_id is not set; each shot serves one beat of the script map, and the "
            "checks that read the beats of a shot skip it",
            FixKind.CREATIVE,
            "Set beat_id to the beat the shot serves, or cut the shot.",
        )

    def test_every_such_shot_is_a_finding_in_list_order(self, make_subject: MakeSubject) -> None:
        subject = make_subject({"shots[1].beat_id": None, "shots[3].beat_id": None})

        assert paths(beats_shot(subject)) == ["shots[1].beat_id", "shots[3].beat_id"]

    def test_a_footage_shot_of_any_origin_names_its_beat_too(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"shots[2].beat_id": None, "shots[3].beat_id": None}, base="kitchen")

        assert paths(beats_shot(subject)) == [
            "shots[2].beat_id",
            "shots[3].beat_id",
            "script.beats[1].id",
        ]


class TestABeatWithNoShot:
    def test_it_is_a_finding_at_the_beat(self, make_subject: MakeSubject) -> None:
        subject = make_subject({"shots[2].beat_id": "b1", "shots[3].beat_id": "b1"})

        issue = one(beats_shot(subject))

        assert (issue.path, issue.message) == (
            "script.beats[1].id",
            "Beat 'b2' has no shot, so the plan never shows it.",
        )

    def test_the_quote_and_the_fix_say_what_decides_it(self, make_subject: MakeSubject) -> None:
        subject = make_subject({"shots[2].beat_id": "b1", "shots[3].beat_id": "b1"})

        issue = one(beats_shot(subject))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "script.beats[1].id is 'b2'; no shots[].beat_id is 'b2'",
            FixKind.CREATIVE,
            "Add a shot for the beat 'b2', or set beat_id of the shot that shows it.",
        )

    def test_a_shot_that_names_a_beat_nobody_defined_leaves_its_own_beat_without_one(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"shots[2].beat_id": "b9", "shots[3].beat_id": "b9"})

        assert paths(beats_shot(subject)) == ["script.beats[1].id"]

    def test_every_beat_without_a_shot_is_a_finding_in_list_order(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"shots": lambda old: old[:1]})

        assert paths(beats_shot(subject)) == ["script.beats[1].id"]

    def test_a_package_with_beats_and_no_shots_has_a_finding_for_each_beat(
        self, make_subject: MakeSubject
    ) -> None:
        assert paths(beats_shot(make_subject({"shots": []}))) == [
            "script.beats[0].id",
            "script.beats[1].id",
        ]

    def test_the_fault_of_a_shot_is_told_before_the_fault_of_a_beat(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {"shots[0].beat_id": None, "shots[1].beat_id": None, "shots[2].beat_id": None}
        )

        assert paths(beats_shot(subject)) == [
            "shots[0].beat_id",
            "shots[1].beat_id",
            "shots[2].beat_id",
            "script.beats[0].id",
        ]
