"""The shared parts of the exports: problems, left-out parts, ids and the contract versions."""

from __future__ import annotations

from collections.abc import Callable, Mapping

import pytest
from dramakit.export_model import (
    WHOLE_PACKAGE,
    Export,
    ExportKind,
    ExportProblem,
    IdBook,
    LeftOut,
    Tally,
    contract_version,
    manifest_id,
    needed,
    plan_id,
)
from dramakit.subject import Unavailable

SuiteExample = Callable[[str, str], dict[str, object]]


class TestIdentifiers:
    def test_the_plan_and_the_manifest_of_a_package_are_named_after_it(self) -> None:
        assert plan_id("harbour-morning") == "harbour-morning-plan"
        assert manifest_id("harbour-morning") == "harbour-morning-skeleton"

    @pytest.mark.parametrize("make", [plan_id, manifest_id])
    def test_an_empty_package_id_is_refused(self, make: Callable[[str], str]) -> None:
        with pytest.raises(ValueError, match="the package id"):
            make(" ")


class TestKinds:
    @pytest.mark.parametrize(
        ("kind", "label"),
        [
            (ExportKind.GENERATION_PLAN, "generation plan"),
            (ExportKind.ASSEMBLY_MANIFEST, "assembly manifest"),
        ],
    )
    def test_a_kind_is_named_for_people_by_its_contract_without_the_dash(
        self, kind: ExportKind, label: str
    ) -> None:
        assert kind.label == label


class TestContractVersion:
    @pytest.mark.parametrize("kind", list(ExportKind))
    def test_it_is_the_version_the_examples_of_the_contract_carry(
        self, kind: ExportKind, suite_example: SuiteExample
    ) -> None:
        name = "harbour-morning" if kind is ExportKind.GENERATION_PLAN else "generated-skeleton"
        assert contract_version(kind) == suite_example(kind.value, name)["contract_version"]


class TestProblems:
    def test_a_problem_reads_as_its_place_and_its_reason(self) -> None:
        problem = ExportProblem("shots[2].planned_s", "40 s is too long")
        assert problem.line == "shots[2].planned_s: 40 s is too long"
        assert problem.as_dict() == {"path": "shots[2].planned_s", "message": "40 s is too long"}

    @pytest.mark.parametrize(("path", "message"), [("", "a reason"), ("shots[0]", " ")])
    def test_a_problem_without_a_place_or_a_reason_is_refused(
        self, path: str, message: str
    ) -> None:
        with pytest.raises(ValueError, match="non-empty text"):
            ExportProblem(path, message)

    def test_a_left_out_part_reads_as_its_place_and_its_reason(self) -> None:
        part = LeftOut("audio_cues[1]", "the sound comes from the library")
        assert part.as_dict() == {
            "path": "audio_cues[1]",
            "reason": "the sound comes from the library",
        }

    @pytest.mark.parametrize(("path", "reason"), [("", "a reason"), ("audio_cues[1]", "")])
    def test_a_left_out_part_without_a_place_or_a_reason_is_refused(
        self, path: str, reason: str
    ) -> None:
        with pytest.raises(ValueError, match="non-empty text"):
            LeftOut(path, reason)


class TestTally:
    def test_problems_and_left_out_parts_keep_the_order_they_were_met_in(self) -> None:
        tally = Tally()
        tally.problem("b", "second place first")
        tally.leave_out("x", "one reason")
        tally.problem("a", "then this")
        tally.leave_out("y", "another reason")
        assert [problem.path for problem in tally.problems] == ["b", "a"]
        assert [part.path for part in tally.left_out] == ["x", "y"]
        assert tally.problem_count == 2

    def test_the_same_problem_at_the_same_place_is_told_once(self) -> None:
        tally = Tally()
        tally.problem("characters[1].voice.voice_id", "has no voice_id")
        tally.problem("characters[1].voice.voice_id", "has no voice_id")
        assert tally.problem_count == 1

    @pytest.mark.parametrize(
        ("again_path", "again_message"),
        [("characters[2].voice.voice_id", "has no voice_id"), ("characters[1]", "another reason")],
    )
    def test_a_different_place_or_reason_is_a_problem_of_its_own(
        self, again_path: str, again_message: str
    ) -> None:
        tally = Tally()
        tally.problem("characters[1]", "has no voice_id")
        tally.problem(again_path, again_message)
        assert tally.problem_count == 2


class TestIdBook:
    def test_the_first_claim_of_an_id_holds(self) -> None:
        tally = Tally()
        assert IdBook("request", tally).claim("s01", "shots[0]")
        assert tally.problem_count == 0

    def test_the_part_that_owns_an_id_may_claim_it_again(self) -> None:
        book = IdBook("request", Tally())
        book.claim("s01", "shots[0]")
        assert book.claim("s01", "shots[0]")

    def test_a_second_part_with_the_same_id_has_a_problem_that_names_the_owner(self) -> None:
        tally = Tally()
        book = IdBook("request", tally)
        book.claim("s01", "shots[0]")
        assert not book.claim("s01", "assets[3]")
        assert [problem.line for problem in tally.problems] == [
            "assets[3]: the id s01 is also the id of shots[0], and each request takes its own"
        ]

    def test_two_books_do_not_share_ids(self) -> None:
        tally = Tally()
        assert IdBook("stem", tally).claim("a", "narration[0]")
        assert IdBook("cue", tally).claim("a", "overlays[0]")
        assert tally.problem_count == 0


class TestNeeded:
    def test_a_lookup_that_succeeds_gives_its_value(self) -> None:
        tally = Tally()
        assert (
            needed(tally, "brief.music_profile", lambda: 7, "the plan cannot compose 2 cues") == 7
        )
        assert tally.problem_count == 0

    def test_a_lookup_that_fails_is_a_problem_that_says_what_cannot_be_made(self) -> None:
        def missing() -> int:
            raise Unavailable("the brief names no music profile")

        tally = Tally()
        assert (
            needed(tally, "brief.music_profile", missing, "the plan cannot compose 2 cues") is None
        )
        assert [problem.line for problem in tally.problems] == [
            "brief.music_profile: the brief names no music profile, "
            "so the plan cannot compose 2 cues"
        ]


class TestExport:
    def make(self, counts: Mapping[str, int], problems: tuple[ExportProblem, ...] = ()) -> Export:
        return Export(ExportKind.GENERATION_PLAN, {}, problems, (), counts)

    def test_an_export_without_problems_is_ok(self) -> None:
        assert self.make({"requests": 1}).ok

    def test_an_export_with_a_problem_is_not_ok(self) -> None:
        assert not self.make({}, (ExportProblem(WHOLE_PACKAGE, "nothing"),)).ok

    @pytest.mark.parametrize(
        ("counts", "empty"),
        [({}, True), ({"requests": 0, "video": 0}, True), ({"requests": 2, "video": 2}, False)],
    )
    def test_it_is_empty_when_nothing_was_mapped(self, counts: dict[str, int], empty: bool) -> None:
        assert self.make(counts).is_empty is empty
