"""SHT-046: a generated shot lists at least one causal beat, or is an insert with a reason."""

from __future__ import annotations

import pytest
from dramakit.cli import EXIT_OK
from dramakit.findings import FixKind
from dramakit.package_causal_beats import causal_beats_listed
from issue_docs import one, paths, skipped
from package_docs import Json, MakeSubject
from report_docs import due, findings_of
from stage_docs import WriteCut, check_at
from stage_docs import write_cut as write_cut  # the fixture

NO_GENERATED_SHOT = "no shot of the package is generated"
# In the harbour example every shot lists one causal beat.
SECOND = 1


def beats_of(place: int, value: object) -> Json:
    return {f"shots[{place}].causal_beats": value}


class TestShotsThatListABeat:
    def test_the_generated_example_lists_a_beat_in_every_shot(
        self, make_subject: MakeSubject
    ) -> None:
        assert causal_beats_listed(make_subject()) == []

    def test_a_shot_that_lists_several_beats_passes(self, make_subject: MakeSubject) -> None:
        edits = beats_of(SECOND, ["the boat drifts", "the rope goes slack"])

        assert causal_beats_listed(make_subject(edits)) == []

    def test_a_list_with_one_blank_entry_and_one_beat_passes(
        self, make_subject: MakeSubject
    ) -> None:
        assert causal_beats_listed(make_subject(beats_of(SECOND, [" ", "the boat drifts"]))) == []


class TestAGeneratedShotThatListsNone:
    @pytest.mark.parametrize(
        "listed",
        [
            pytest.param([], id="an empty list"),
            pytest.param(None, id="no list at all"),
            pytest.param([" "], id="a blank entry"),
            pytest.param(["", "  "], id="blank entries"),
        ],
    )
    def test_it_is_a_finding_at_the_causal_beats_of_the_shot(
        self, make_subject: MakeSubject, listed: object
    ) -> None:
        issue = one(causal_beats_listed(make_subject(beats_of(SECOND, listed))))

        assert (issue.path, issue.message) == (
            "shots[1].causal_beats",
            "The generated shot 's02' lists no causal beat, so nothing names what happens in it "
            "or what changes.",
        )

    def test_the_finding_says_what_is_read_and_what_to_do(self, make_subject: MakeSubject) -> None:
        issue = one(causal_beats_listed(make_subject(beats_of(SECOND, []))))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "shots[1].causal_beats lists none; a causal beat is a phrase on who does what and "
            "what changes, and the beat price counts them against the seconds of the shot",
            FixKind.CREATIVE,
            "List the causal beats of 's02', one phrase for each. If it is an insert, say its "
            "class in the action and waive this with that reason.",
        )

    def test_each_shot_is_told_at_its_own_place_in_the_order_of_the_list(
        self, make_subject: MakeSubject
    ) -> None:
        edits = beats_of(3, []) | beats_of(0, None) | beats_of(2, ["the rope goes slack"])

        assert paths(causal_beats_listed(make_subject(edits))) == [
            "shots[0].causal_beats",
            "shots[3].causal_beats",
        ]


class TestShotsThatListNoBeatByDesign:
    def test_a_footage_shot_of_a_mixed_piece_is_not_told(self, make_subject: MakeSubject) -> None:
        edits = {"shots[1].origin": "footage"} | beats_of(SECOND, [])

        assert causal_beats_listed(make_subject(edits)) == []

    @pytest.mark.parametrize("origin", ["still", "title"])
    def test_a_still_and_a_title_are_not_told(self, make_subject: MakeSubject, origin: str) -> None:
        edits = {"shots[1].origin": origin} | beats_of(SECOND, [])

        assert causal_beats_listed(make_subject(edits)) == []


class TestWhenThereIsNothingToRead:
    def test_a_package_with_no_generated_shot_is_skipped(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: causal_beats_listed(make_subject(base="kitchen"))) == (
            NO_GENERATED_SHOT
        )


class TestAtTheStagesOfTheCommand:
    def test_the_stage_that_writes_the_shots_warns_and_does_not_block(
        self, write_cut: WriteCut
    ) -> None:
        package = write_cut("shots", edits=beats_of(SECOND, []))

        status, report, _ = check_at(package, "--stage", "shots")

        assert (status, findings_of(report, "SHT-046")) == (
            EXIT_OK,
            [("shots[1].causal_beats", "warning")],
        )

    def test_the_whole_package_is_told_the_same_once(self, write_cut: WriteCut) -> None:
        package = write_cut(None, edits=beats_of(SECOND, []))

        _, report, _ = check_at(package)

        assert findings_of(report, "SHT-046") == [("shots[1].causal_beats", "warning")]

    def test_a_package_that_lists_its_beats_passes_the_stage_and_the_rule_ran(
        self, write_cut: WriteCut
    ) -> None:
        _, report, _ = check_at(write_cut("shots"), "--stage", "shots")

        ran = [entry["rule"] for entry in report["ran"]]
        assert (findings_of(report, "SHT-046"), "SHT-046" in ran) == ([], True)

    def test_the_rule_is_due_at_the_shots_stage_and_still_to_come_at_the_bible(
        self, write_cut: WriteCut
    ) -> None:
        _, at, _ = check_at(write_cut("shots"), "--stage", "shots")
        _, earlier, _ = check_at(write_cut("bible"), "--stage", "bible")

        assert ("SHT-046" in due(at), "SHT-046" in earlier["later"]) == (True, True)

    def test_a_footage_piece_is_not_asked_for_beats(self, write_cut: WriteCut) -> None:
        _, report, _ = check_at(write_cut("shots", base="kitchen"), "--stage", "shots")

        assert "SHT-046" not in due(report)
