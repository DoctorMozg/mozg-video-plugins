"""CHR-001 to CHR-004: what the cast checks flag before the shots and the narration are written."""

from __future__ import annotations

from collections.abc import Callable, Mapping

import pytest
from document_edits import Json
from dramakit.findings import FixKind
from dramakit.subject import Subject
from issue_docs import paths, skipped
from stage_docs import cut, staged
from vocab_docs import MakeSubject, add_character, cue_place, found, script_with

EXISTS = "vocab.characters_exist"
IDENTICAL = "vocab.names_identical"
ANCHORS = "vocab.anchors_complete"
HOOK = "vocab.silhouette_hook_filled"

FIVE_ANCHORS = "sex, age_range, hair, outfit, base_expression"
NO_DRAWN_CHARACTER = (
    "no declared character is placed in a generated or still shot or has an identity anchor"
)

MakeDocument = Callable[..., Json]
AtStage = Callable[..., Subject]


@pytest.fixture
def at_stage(make_subject: MakeSubject, make_document: MakeDocument) -> AtStage:
    """The example as it stands when a stage is written: its package cut there, its script kept."""

    def build(
        stage: str, edits: Mapping[str, object] | None = None, *, base: str = "harbour", **more: str
    ) -> Subject:
        subject = make_subject(edits, base=base, **more)
        return staged(subject, cut(make_document(edits, base=base), stage), stage)

    return build


class TestAnchorsBeforeTheShots:
    def test_a_complete_character_and_one_with_no_anchors_pass(self, at_stage: AtStage) -> None:
        assert found(ANCHORS, at_stage("bible")) == []

    def test_a_character_with_some_of_the_anchors_is_flagged_before_a_shot_places_it(
        self, at_stage: AtStage
    ) -> None:
        subject = at_stage("bible", {"characters[0].identity_anchors.hair": None})

        [issue] = found(ANCHORS, subject)

        assert (issue.path, issue.message, issue.quote, issue.fix_kind) == (
            "characters[0].identity_anchors",
            "Character 'fisherman' has some identity anchors and lacks: hair.",
            f"characters[0].identity_anchors must hold {FIVE_ANCHORS}, and hair is empty; "
            "the character has identity anchors, so it is meant to be drawn",
            FixKind.CREATIVE,
        )

    def test_a_character_with_no_anchors_is_not_known_to_be_drawn_until_a_shot_places_it(
        self, at_stage: AtStage
    ) -> None:
        subject = at_stage("bible", {"characters[0].identity_anchors": None})

        assert skipped(lambda: found(ANCHORS, subject)) == NO_DRAWN_CHARACTER

    def test_the_same_gap_is_found_at_the_same_place_once_the_shots_are_written(
        self, at_stage: AtStage, make_subject: MakeSubject
    ) -> None:
        edits = {"characters[0].identity_anchors.outfit": None}

        assert paths(found(ANCHORS, at_stage("bible", edits))) == paths(
            found(ANCHORS, make_subject(edits))
        )

    def test_a_character_no_shot_places_is_held_to_all_five_anchors_it_began_with(
        self, make_subject: MakeSubject
    ) -> None:
        extra = add_character(id="extra", name="Extra", identity_anchors={"sex": "female"})

        [issue] = found(ANCHORS, make_subject(extra))

        assert (issue.path, issue.message) == (
            "characters[2].identity_anchors",
            "Character 'extra' has some identity anchors and lacks: age_range, hair, outfit, "
            "base_expression.",
        )

    def test_anchors_of_blanks_do_not_make_a_character_drawn(
        self, make_subject: MakeSubject
    ) -> None:
        extra = add_character(id="extra", name="Extra", identity_anchors={"sex": "  ", "hair": ""})

        assert found(ANCHORS, make_subject(extra)) == []


class TestHooksBeforeTheShots:
    def test_the_example_passes_before_its_shots_are_written(self, at_stage: AtStage) -> None:
        assert found(HOOK, at_stage("bible")) == []

    def test_a_character_with_anchors_and_no_hook_is_flagged_before_a_shot_places_it(
        self, at_stage: AtStage
    ) -> None:
        subject = at_stage("bible", {"characters[0].silhouette_hook": None})

        [issue] = found(HOOK, subject)

        assert (issue.path, issue.message, issue.quote) == (
            "characters[0].silhouette_hook",
            "Character 'fisherman' has identity anchors and no silhouette hook.",
            "characters[0].silhouette_hook is empty; "
            "the character has identity anchors, so it is meant to be drawn",
        )

    def test_a_character_with_some_anchors_needs_a_hook_too(self, at_stage: AtStage) -> None:
        subject = at_stage(
            "bible",
            {"characters[0].identity_anchors.hair": None, "characters[0].silhouette_hook": None},
        )

        assert paths(found(HOOK, subject)) == ["characters[0].silhouette_hook"]

    def test_a_voice_with_no_anchors_and_no_hook_is_not_held_to_one(
        self, at_stage: AtStage
    ) -> None:
        assert found(HOOK, at_stage("bible", {"characters[1].silhouette_hook": None})) == []

    def test_a_cast_with_no_anchors_at_all_is_skipped_before_the_shots(
        self, at_stage: AtStage
    ) -> None:
        subject = at_stage("bible", {"characters[0].identity_anchors": None})

        assert skipped(lambda: found(HOOK, subject)) == NO_DRAWN_CHARACTER


class TestTheNamesCheckedAtTheShotsStage:
    SHOTS_NOT_WRITTEN = "shots is not written yet: the stage shots (skill drama-shots) writes it"

    def test_the_example_passes_before_its_narration_is_written(self, at_stage: AtStage) -> None:
        subject = at_stage("shots")

        assert (found(EXISTS, subject), found(IDENTICAL, subject)) == ([], [])

    def test_a_shot_that_places_nobody_declared_is_flagged_before_the_narration_is_written(
        self, at_stage: AtStage
    ) -> None:
        subject = at_stage("shots", {"shots[1].characters": ["fisherman", "ghost"]})

        assert paths(found(EXISTS, subject)) == ["shots[1].characters[1]"]

    def test_a_misspelt_character_of_a_shot_is_flagged_before_the_narration_is_written(
        self, at_stage: AtStage
    ) -> None:
        subject = at_stage("shots", {"shots[1].characters": ["Fisherman"]})

        assert paths(found(IDENTICAL, subject)) == ["shots[1].characters[0]"]

    def test_a_cue_of_the_script_is_read_before_the_narration_is_written(
        self, at_stage: AtStage
    ) -> None:
        subject = at_stage("shots", script=script_with("GHOST"))

        assert paths(found(EXISTS, subject)) == [cue_place(0)]

    @pytest.mark.parametrize("stage", ["bible", "script"])
    @pytest.mark.parametrize("check", [EXISTS, IDENTICAL])
    def test_the_shots_are_still_needed_before_they_are_written(
        self, at_stage: AtStage, stage: str, check: str
    ) -> None:
        subject = at_stage(stage)

        assert skipped(lambda: found(check, subject)) == self.SHOTS_NOT_WRITTEN
