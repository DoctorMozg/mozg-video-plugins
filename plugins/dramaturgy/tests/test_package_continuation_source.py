"""SHT-045: a generated shot that continues another continues from a generated shot."""

from __future__ import annotations

from dataclasses import replace

import pytest
from dramakit.cli import EXIT_FAILED, EXIT_OK
from dramakit.findings import FixKind
from dramakit.package_continuation_source import PLAN_CHECK, continuation_source
from dramakit.rules import RuleRegistry
from issue_docs import one, paths, skipped
from package_docs import Json, MakeSubject
from report_docs import due, findings_of, reasons
from stage_docs import WriteCut, check_at
from stage_docs import write_cut as write_cut  # the fixture

NOTHING = "no generated shot continues a shot that its engine did not make"
PLAN_MADE = "the generation plan is made in this run, and PKG-006 refuses the same shot there"
# In the harbour example s02 plays before s03, which continues from it; s04 is a cut.
SOURCE, CONTINUING, LAST = 1, 2, 3


def source_is(origin: str) -> Json:
    """The edit that makes the shot which s03 continues from a shot of another origin."""
    return {f"shots[{SOURCE}].origin": origin}


def animated(*places: int) -> Json:
    """The edit that has animkit, not fal, make the takes of these shots."""
    edits: Json = {}
    for place in places:
        edits[f"shots[{place}].engine"] = "animated"
        edits[f"shots[{place}].animation"] = {"technique": "cutout"}
    return edits


class TestAContinuationThatKeepsToGeneratedClips:
    def test_the_example_continues_from_a_generated_shot_so_there_is_nothing_to_judge(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: continuation_source(make_subject())) == NOTHING

    def test_a_shot_that_continues_a_generated_one_which_continues_footage_is_not_told(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **source_is("footage"),
            f"shots[{LAST}].transition": "continuous",
            f"shots[{LAST}].continuity_from": "s03",
        }

        assert paths(continuation_source(make_subject(edits))) == ["shots[2].continuity_from"]


class TestAContinuationFromAShotWithNoGeneratedClip:
    @pytest.mark.parametrize("origin", ["footage", "still", "title"])
    def test_the_continuing_shot_is_told_at_the_shot_it_names(
        self, make_subject: MakeSubject, origin: str
    ) -> None:
        issue = one(continuation_source(make_subject(source_is(origin))))

        assert (issue.path, issue.message) == (
            "shots[2].continuity_from",
            f"The generated shot 's03' continues from the {origin} shot 's02', "
            "which has no generated clip to take the end of.",
        )

    def test_the_finding_says_what_is_read_and_what_to_do(self, make_subject: MakeSubject) -> None:
        issue = one(continuation_source(make_subject(source_is("footage"))))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "shots[2].continuity_from is 's02' and shots[1].origin is footage; a continuous shot "
            "starts from the end of the generated clip that it continues",
            FixKind.CREATIVE,
            "Change the transition of 's03' to a cut, or continue it from a generated shot.",
        )

    def test_each_continuing_shot_is_told_in_the_order_of_the_list(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **source_is("title"),
            f"shots[{LAST}].transition": "continuous",
            f"shots[{LAST}].continuity_from": "s02",
        }

        assert paths(continuation_source(make_subject(edits))) == [
            "shots[2].continuity_from",
            "shots[3].continuity_from",
        ]

    def test_a_source_that_plays_after_the_shot_is_told_as_well(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {f"shots[{LAST}].origin": "footage", f"shots[{CONTINUING}].continuity_from": "s04"}

        issue = one(continuation_source(make_subject(edits)))

        assert issue.message.startswith("The generated shot 's03' continues from the footage shot")


class TestAContinuationAcrossTheEngines:
    def test_a_fal_shot_that_continues_an_animated_one_is_told_what_fal_lacks(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(continuation_source(make_subject(animated(SOURCE))))

        assert (issue.path, issue.message, issue.quote, issue.suggested_fix) == (
            "shots[2].continuity_from",
            "The generated shot 's03' continues from the animated shot 's02', "
            "which has no fal clip to take the end of.",
            "shots[2].continuity_from is 's02' and shots[1].engine is animated; a continuous "
            "shot starts from the end of the generated clip that it continues",
            "Change the transition of 's03' to a cut, or continue it from a fal shot.",
        )

    @pytest.mark.parametrize(
        ("edits", "kind"),
        [
            pytest.param(animated(CONTINUING), "fal", id="a fal shot"),
            pytest.param({**animated(CONTINUING), **source_is("footage")}, "footage", id="footage"),
        ],
    )
    def test_an_animated_shot_that_continues_a_clip_is_told_animkit_cannot_start_from_it(
        self, make_subject: MakeSubject, edits: Json, kind: str
    ) -> None:
        issue = one(continuation_source(make_subject(edits)))

        assert (issue.message, issue.suggested_fix) == (
            f"The animated shot 's03' continues from the {kind} shot 's02', but animkit renders "
            "it from a scene and cannot start from the end of that clip.",
            "Change the transition of 's03' to a cut, or continue it from an animated shot.",
        )

    def test_an_animated_shot_that_continues_an_animated_one_is_not_told(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(animated(SOURCE, CONTINUING))

        assert skipped(lambda: continuation_source(subject)) == NOTHING


class TestWhatIsLeftToTheOtherChecks:
    @pytest.mark.parametrize(
        "edits",
        [
            pytest.param(
                {**source_is("footage"), f"shots[{CONTINUING}].transition": "cut"},
                id="a cut that names a footage shot, which the plan does not read",
            ),
            pytest.param(
                {**source_is("footage"), f"shots[{CONTINUING}].continuity_from": None},
                id="a continuous shot that names no source",
            ),
            pytest.param(
                {**source_is("footage"), f"shots[{CONTINUING}].continuity_from": "s99"},
                id="a source that is no shot",
            ),
            pytest.param(
                {**source_is("footage"), f"shots[{CONTINUING}].continuity_from": "s03"},
                id="a shot that names itself",
            ),
            pytest.param(
                {**source_is("footage"), f"shots[{CONTINUING}].origin": "title"},
                id="a title that names a footage shot",
            ),
            pytest.param(
                {**source_is("footage"), f"shots[{CONTINUING}].origin": "footage"},
                id="a footage shot that names a footage shot",
            ),
        ],
    )
    def test_nothing_is_told_here(self, make_subject: MakeSubject, edits: Json) -> None:
        assert skipped(lambda: continuation_source(make_subject(edits))) == NOTHING


class TestWhenThePlanIsMadeInTheRun:
    def test_the_refusal_of_the_plan_is_the_only_finding(self, make_subject: MakeSubject) -> None:
        subject = replace(make_subject(source_is("footage")), scheduled=frozenset({PLAN_CHECK}))

        assert skipped(lambda: continuation_source(subject)) == PLAN_MADE

    def test_a_run_without_the_plan_tells_the_shot(self, make_subject: MakeSubject) -> None:
        subject = replace(
            make_subject(source_is("footage")), scheduled=frozenset({"package.schema"})
        )

        assert paths(continuation_source(subject)) == ["shots[2].continuity_from"]

    def test_a_fal_shot_after_an_animated_one_is_left_to_the_plan(
        self, make_subject: MakeSubject
    ) -> None:
        subject = replace(make_subject(animated(SOURCE)), scheduled=frozenset({PLAN_CHECK}))

        assert skipped(lambda: continuation_source(subject)) == PLAN_MADE

    def test_an_animated_shot_after_a_fal_one_is_told_since_the_plan_does_not_ask_for_it(
        self, make_subject: MakeSubject
    ) -> None:
        subject = replace(make_subject(animated(CONTINUING)), scheduled=frozenset({PLAN_CHECK}))

        assert paths(continuation_source(subject)) == ["shots[2].continuity_from"]

    def test_a_package_with_nothing_to_tell_is_skipped_for_that_reason_in_a_run_with_the_plan(
        self, make_subject: MakeSubject
    ) -> None:
        subject = replace(make_subject(), scheduled=frozenset({PLAN_CHECK}))

        assert skipped(lambda: continuation_source(subject)) == NOTHING

    def test_the_check_that_it_leaves_to_is_the_one_of_the_plan_rule(
        self, shipped_registry: RuleRegistry
    ) -> None:
        assert shipped_registry.get("PKG-006").check == PLAN_CHECK


class TestAtTheStagesOfTheCommand:
    @pytest.mark.parametrize("stage", ["shots", "audio"])
    def test_the_stages_before_the_plan_tell_the_shot_as_a_warning(
        self, write_cut: WriteCut, stage: str
    ) -> None:
        package = write_cut(stage, edits=source_is("title"))

        _, report, _ = check_at(package, "--stage", stage)

        assert findings_of(report, "SHT-045") == [("shots[2].continuity_from", "warning")]

    def test_the_whole_package_is_told_by_the_plan_alone_as_an_error(
        self, write_cut: WriteCut
    ) -> None:
        package = write_cut(None, edits=source_is("title"))

        status, report, _ = check_at(package)

        assert (
            status,
            findings_of(report, "PKG-006"),
            findings_of(report, "SHT-045"),
            reasons(report)["SHT-045"],
        ) == (EXIT_FAILED, [("shots[2].continuity_from", "error")], [], PLAN_MADE)

    def test_the_whole_package_tells_an_animated_shot_after_a_fal_one_as_a_warning(
        self, write_cut: WriteCut
    ) -> None:
        package = write_cut(None, edits=animated(CONTINUING))

        status, report, _ = check_at(package)

        assert (
            status,
            findings_of(report, "SHT-045"),
            findings_of(report, "PKG-006"),
        ) == (EXIT_OK, [("shots[2].continuity_from", "warning")], [])

    def test_the_package_group_alone_is_told_by_the_plan_too(self, write_cut: WriteCut) -> None:
        package = write_cut(None, edits=source_is("title"))

        _, report, _ = check_at(package, "--group", "package")

        assert (findings_of(report, "PKG-006"), findings_of(report, "SHT-045")) == (
            [("shots[2].continuity_from", "error")],
            [],
        )

    def test_a_package_that_continues_generated_clips_has_the_rule_skipped_with_its_reason(
        self, write_cut: WriteCut
    ) -> None:
        _, report, _ = check_at(write_cut("shots"), "--stage", "shots")

        assert (findings_of(report, "SHT-045"), reasons(report)["SHT-045"]) == ([], NOTHING)

    def test_the_rule_is_due_at_the_shots_stage_and_still_to_come_at_the_bible(
        self, write_cut: WriteCut
    ) -> None:
        _, at, _ = check_at(write_cut("shots"), "--stage", "shots")
        _, earlier, _ = check_at(write_cut("bible"), "--stage", "bible")

        assert ("SHT-045" in due(at), "SHT-045" in earlier["later"]) == (True, True)
