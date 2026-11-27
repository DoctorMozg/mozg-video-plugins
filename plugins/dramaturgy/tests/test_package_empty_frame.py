"""SHT-047 and SHT-048: a generated shot that lists who is in the frame does not empty it."""

from __future__ import annotations

import pytest
from dramakit.cli import EXIT_FAILED, EXIT_OK
from dramakit.findings import FixKind
from dramakit.package_empty_frame import empty_frame_characters, empty_frame_props
from dramakit.subject import Evaluator
from issue_docs import one, paths, skipped
from package_docs import Json, MakeSubject
from report_docs import due, findings_of
from stage_docs import WriteCut, check_at
from stage_docs import write_cut as write_cut  # the fixture

NO_GENERATED_SHOT = "no shot of the package is generated"
NO_STAGING = "no generated shot carries staging"
NO_CHARACTER = "no generated shot that carries staging lists a character"
NO_PROP = "no generated shot that carries staging lists a prop and no character"
# In the harbour example s02 lists the fisherman, s03 the fisherman and the boat, s04 the boat.
FISHERMAN_SHOT, BOTH_SHOT, BOAT_SHOT = 1, 2, 3
BOTH_RULES = pytest.mark.parametrize("rule", ["SHT-047", "SHT-048"])
EVERY_SHOT = range(4)


def stages_nobody(place: int) -> Json:
    return {f"shots[{place}].staging.subjects": []}


def no_staging(*places: int) -> Json:
    return {f"shots[{place}].staging": None for place in places}


def boat_in_the_first_shot() -> Json:
    """The edit that gives the first shot a placed boat, so that a shot of a prop alone is left."""
    boat = {"id": "boat", "screen": "left", "facing": "right"}
    return {"shots[0].props": ["boat"], "shots[0].staging.subjects": [boat]}


class TestShotsThatStageWhatTheyList:
    def test_the_example_stages_somebody_in_every_shot_that_lists_somebody(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject()

        assert (empty_frame_characters(subject), empty_frame_props(subject)) == ([], [])

    def test_a_listed_subject_with_no_sentence_of_its_own_is_not_told(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            f"shots[{BOTH_SHOT}].staging.subjects": [
                {"id": "boat", "screen": "right", "facing": "left"}
            ]
        }
        subject = make_subject(edits)

        assert (empty_frame_characters(subject), empty_frame_props(subject)) == ([], [])

    def test_a_shot_that_lists_nobody_may_declare_an_empty_frame(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(stages_nobody(0))

        assert (empty_frame_characters(subject), empty_frame_props(subject)) == ([], [])


class TestACharacterInAnEmptyFrame:
    def test_it_is_a_finding_at_the_staged_subjects_of_the_shot(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(empty_frame_characters(make_subject(stages_nobody(FISHERMAN_SHOT))))

        assert (issue.path, issue.message) == (
            "shots[1].staging.subjects",
            "The generated shot 's02' lists the character 'fisherman' and stages nobody, so its "
            "prompt sends the identity and the picture of everyone it lists and then says that "
            "nobody is in the frame.",
        )

    def test_the_finding_says_what_is_read_and_what_to_do(self, make_subject: MakeSubject) -> None:
        issue = one(empty_frame_characters(make_subject(stages_nobody(FISHERMAN_SHOT))))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "shots[1].staging.subjects is empty, which says that nobody is in the frame, while "
            "shots[1].characters lists 'fisherman'",
            FixKind.CREATIVE,
            "Place each listed character in shots[1].staging.subjects with a screen side and a "
            "facing, or take the character out of shots[1].characters if nobody is to be seen in "
            "'s02'.",
        )

    def test_several_characters_are_named_together(self, make_subject: MakeSubject) -> None:
        edits = stages_nobody(FISHERMAN_SHOT) | {
            f"shots[{FISHERMAN_SHOT}].characters": ["fisherman", "narrator"]
        }

        issue = one(empty_frame_characters(make_subject(edits)))

        assert "lists the characters 'fisherman' and 'narrator' and stages nobody" in issue.message

    def test_each_shot_is_told_at_its_own_place_in_the_order_of_the_list(
        self, make_subject: MakeSubject
    ) -> None:
        edits = stages_nobody(BOTH_SHOT) | stages_nobody(FISHERMAN_SHOT)

        assert paths(empty_frame_characters(make_subject(edits))) == [
            "shots[1].staging.subjects",
            "shots[2].staging.subjects",
        ]

    def test_a_shot_that_lists_a_prop_as_well_is_told_here_and_not_as_a_prop_shot(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(stages_nobody(BOTH_SHOT))

        assert (paths(empty_frame_characters(subject)), empty_frame_props(subject)) == (
            ["shots[2].staging.subjects"],
            [],
        )


class TestAPropInAnEmptyFrame:
    def test_it_is_a_finding_at_the_staged_subjects_of_the_shot(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(empty_frame_props(make_subject(stages_nobody(BOAT_SHOT))))

        assert (issue.path, issue.message) == (
            "shots[3].staging.subjects",
            "The generated shot 's04' lists the prop 'boat' and stages nobody, so its prompt "
            "describes what it lists and then says that nobody is in the frame.",
        )

    def test_the_finding_says_what_is_read_and_what_to_do(self, make_subject: MakeSubject) -> None:
        issue = one(empty_frame_props(make_subject(stages_nobody(BOAT_SHOT))))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "shots[3].staging.subjects is empty, which says that nobody is in the frame, while "
            "shots[3].props lists 'boat' and shots[3].characters lists none",
            FixKind.CREATIVE,
            "Place each listed prop in shots[3].staging.subjects with a screen side and a facing. "
            "If the frame is meant to hold no person, waive this with that reason.",
        )

    def test_several_props_are_named_together(self, make_subject: MakeSubject) -> None:
        edits = stages_nobody(BOAT_SHOT) | {f"shots[{BOAT_SHOT}].props": ["boat", "net"]}

        issue = one(empty_frame_props(make_subject(edits)))

        assert "lists the props 'boat' and 'net' and stages nobody" in issue.message

    def test_a_shot_with_a_character_in_it_is_left_to_the_rule_of_characters(
        self, make_subject: MakeSubject
    ) -> None:
        edits = stages_nobody(BOAT_SHOT) | {f"shots[{BOAT_SHOT}].characters": ["fisherman"]}
        subject = make_subject(edits)

        assert (
            skipped(lambda: empty_frame_props(subject)),
            paths(empty_frame_characters(subject)),
        ) == (
            NO_PROP,
            ["shots[3].staging.subjects"],
        )


class TestShotsThatSayNothingOfTheirFrame:
    def test_a_shot_with_no_staging_record_is_not_told_for_its_characters(
        self, make_subject: MakeSubject
    ) -> None:
        assert empty_frame_characters(make_subject(no_staging(FISHERMAN_SHOT))) == []

    def test_a_shot_with_no_staging_record_is_not_told_for_its_props(
        self, make_subject: MakeSubject
    ) -> None:
        edits = no_staging(BOAT_SHOT) | boat_in_the_first_shot()

        assert empty_frame_props(make_subject(edits)) == []

    @pytest.mark.parametrize("origin", ["footage", "still", "title"])
    def test_a_shot_that_is_not_generated_has_no_prompt_to_contradict_for_characters(
        self, make_subject: MakeSubject, origin: str
    ) -> None:
        edits = stages_nobody(FISHERMAN_SHOT) | {f"shots[{FISHERMAN_SHOT}].origin": origin}

        assert empty_frame_characters(make_subject(edits)) == []

    @pytest.mark.parametrize("origin", ["footage", "still", "title"])
    def test_a_shot_that_is_not_generated_has_no_prompt_to_contradict_for_props(
        self, make_subject: MakeSubject, origin: str
    ) -> None:
        edits = stages_nobody(BOAT_SHOT) | {f"shots[{BOAT_SHOT}].origin": origin}
        edits |= boat_in_the_first_shot()

        assert empty_frame_props(make_subject(edits)) == []


class TestWhenThereIsNothingToRead:
    @pytest.mark.parametrize("check", [empty_frame_characters, empty_frame_props])
    def test_a_package_with_no_generated_shot_is_skipped(
        self, make_subject: MakeSubject, check: Evaluator
    ) -> None:
        assert skipped(lambda: check(make_subject(base="kitchen"))) == NO_GENERATED_SHOT

    @pytest.mark.parametrize("check", [empty_frame_characters, empty_frame_props])
    def test_a_package_that_stages_no_shot_is_skipped(
        self, make_subject: MakeSubject, check: Evaluator
    ) -> None:
        subject = make_subject(no_staging(*EVERY_SHOT))

        assert skipped(lambda: check(subject)) == NO_STAGING

    def test_no_character_in_any_shot_leaves_nothing_to_read_for_characters(
        self, make_subject: MakeSubject
    ) -> None:
        edits: Json = {f"shots[{place}].characters": [] for place in (FISHERMAN_SHOT, BOTH_SHOT)}

        assert skipped(lambda: empty_frame_characters(make_subject(edits))) == NO_CHARACTER

    def test_no_prop_without_a_character_leaves_nothing_to_read_for_props(
        self, make_subject: MakeSubject
    ) -> None:
        edits: Json = {f"shots[{BOAT_SHOT}].props": []}

        assert skipped(lambda: empty_frame_props(make_subject(edits))) == NO_PROP


class TestAtTheStagesOfTheCommand:
    def test_the_stage_that_writes_the_shots_refuses_a_character_in_an_empty_frame(
        self, write_cut: WriteCut
    ) -> None:
        package = write_cut("shots", edits=stages_nobody(FISHERMAN_SHOT))

        status, report, _ = check_at(package, "--stage", "shots")

        assert (status, findings_of(report, "SHT-047")) == (
            EXIT_FAILED,
            [("shots[1].staging.subjects", "error")],
        )

    def test_a_prop_in_an_empty_frame_is_a_warning_and_does_not_block(
        self, write_cut: WriteCut
    ) -> None:
        package = write_cut("shots", edits=stages_nobody(BOAT_SHOT))

        status, report, _ = check_at(package, "--stage", "shots")

        assert (status, findings_of(report, "SHT-048")) == (
            EXIT_OK,
            [("shots[3].staging.subjects", "warning")],
        )

    def test_the_whole_package_is_told_the_same_once(self, write_cut: WriteCut) -> None:
        _, report, _ = check_at(write_cut(None, edits=stages_nobody(FISHERMAN_SHOT)))

        assert findings_of(report, "SHT-047") == [("shots[1].staging.subjects", "error")]

    @BOTH_RULES
    def test_a_package_that_stages_what_it_lists_passes_the_stage_and_the_rule_ran(
        self, write_cut: WriteCut, rule: str
    ) -> None:
        _, report, _ = check_at(write_cut("shots"), "--stage", "shots")

        ran = [entry["rule"] for entry in report["ran"]]
        assert (findings_of(report, rule), rule in ran) == ([], True)

    @BOTH_RULES
    def test_the_rule_is_due_at_the_shots_stage_and_still_to_come_at_the_bible(
        self, write_cut: WriteCut, rule: str
    ) -> None:
        _, at, _ = check_at(write_cut("shots"), "--stage", "shots")
        _, earlier, _ = check_at(write_cut("bible"), "--stage", "bible")

        assert (rule in due(at), rule in earlier["later"]) == (True, True)

    @BOTH_RULES
    def test_a_footage_piece_is_not_asked_for_a_frame(self, write_cut: WriteCut, rule: str) -> None:
        _, report, _ = check_at(write_cut("shots", base="kitchen"), "--stage", "shots")

        assert rule not in due(report)
