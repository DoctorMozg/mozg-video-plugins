"""SHT-058, SHT-059, SHT-060 and SHT-065: a first frame is the only source of the face its take
shows.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import pytest
from dramakit.catalog import Catalog
from dramakit.check_run import Checker, CheckInputs
from dramakit.check_vocab import EVALUATORS
from dramakit.findings import FixKind, Severity
from dramakit.rules import RuleRegistry
from dramakit.subject import Subject
from dramakit.vocab_face_source import face_sources
from face_source_docs import (
    FACE_SOURCE,
    NO_PERFORMER,
    NO_SOURCE,
    Edits,
    lip_synced,
    on_frame_with,
    sized,
    started,
    synced,
)
from face_view_docs import OPENING_SHOT, combined, turned
from frame_docs import FRAME_ASSET, LAST_FRAME_ASSET
from issue_docs import one, paths, skipped
from vocab_docs import MakeSubject, found

TURN = "vocab.face_source_turn"
DISTANCE = "vocab.face_source_distance"
MOUTH = "vocab.face_source_mouth"
FRAMING = "vocab.face_source_framing"
FACING = f"shots[{OPENING_SHOT}].staging.subjects[0].facing"
TURNED = f"shots[{OPENING_SHOT}].staging.subjects[0].turn"
SIZE = f"shots[{OPENING_SHOT}].camera.size"
START = f"shots[{OPENING_SHOT}].start_state"
# Shot s03 follows s02 and also shows the fisherman, and s04 shows a boat only.
SECOND_ON_FRAME = {"shots[2].first_frame": "frame-1", "shots[2].transition": "cut"}
# The plate of the fisherman names no subject, so the character has no face reference.
NO_REFERENCE = {"assets[1].subject_id": None}
KNEES_DOWN = "The fisherman's boots on the wet planks, framed from the knees down."
# The pre-pose table starts turning around from the back.
TURNING_AROUND = {
    f"shots[{OPENING_SHOT}].action": "The fisherman turns around to face the harbour."
}
FACE_OUT = {f"shots[{OPENING_SHOT}].staging.subjects[0].face": "out_of_frame"}


def frame_brief(text: str) -> Edits:
    """The brief of the frame the opening shot starts on, the last asset of the package."""
    return {"assets": lambda old: [*old[:-1], old[-1] | {"brief": text}]}


def frame_index(subject: Subject) -> int:
    return next(i for i, a in enumerate(subject.package.assets) if a.id == FRAME_ASSET["id"])


def ending_on(brief: str, *, asset_id: str = "frame-2") -> Edits:
    """A last frame with this brief, added after the first frame; the opening shot ends on it."""
    asset = {**LAST_FRAME_ASSET, "id": asset_id, "brief": brief}
    return {
        "assets": lambda old: [*old, asset],
        f"shots[{OPENING_SHOT}].last_frame": asset_id,
    }


def ending_on_next_shot(brief: str) -> Edits:
    """The next shot, a cut away, opens on a frame with this brief; the opening shot ends on it."""
    asset = {**FRAME_ASSET, "id": "frame-3", "brief": brief}
    return {
        "assets": lambda old: [*old, asset],
        f"shots[{OPENING_SHOT + 1}].first_frame": "frame-3",
        f"shots[{OPENING_SHOT + 1}].transition": "cut",
        f"shots[{OPENING_SHOT}].last_frame": "frame-3",
    }


def asset_index(subject: Subject, asset_id: str) -> int:
    return next(i for i, a in enumerate(subject.package.assets) if a.id == asset_id)


class TestWhoIsAFaceSource:
    def test_a_package_with_no_first_frame_has_none(self, make_subject: MakeSubject) -> None:
        assert face_sources(make_subject().package) == []

    def test_a_staged_character_with_a_plate_in_a_shot_on_a_frame_is_one(
        self, make_subject: MakeSubject
    ) -> None:
        [source] = face_sources(make_subject(FACE_SOURCE).package)

        assert (source.shot.id, source.character.id, source.field_path) == (
            "s02",
            "fisherman",
            "shots[1].staging.subjects[0]",
        )

    def test_a_character_without_a_plate_is_not(self, make_subject: MakeSubject) -> None:
        subject = make_subject(combined(FACE_SOURCE, NO_REFERENCE))

        assert face_sources(subject.package) == []

    def test_the_frame_itself_is_not_a_plate_of_the_character(
        self, make_subject: MakeSubject
    ) -> None:
        drawn_from_him = {
            "assets": lambda old: [
                old[0],
                old[1] | {"subject_id": None},
                FRAME_ASSET | {"subject_id": "fisherman"},
            ]
        }

        subject = make_subject(combined(FACE_SOURCE, drawn_from_him))

        assert face_sources(subject.package) == []

    def test_a_shot_that_names_a_plate_for_its_frame_is_not_on_a_frame(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"shots[1].first_frame": "fisherman-ref"})

        assert face_sources(subject.package) == []

    def test_a_shot_with_no_staging_names_no_one_to_judge(self, make_subject: MakeSubject) -> None:
        subject = make_subject(combined(FACE_SOURCE, {"shots[1].staging": None}))

        assert face_sources(subject.package) == []

    def test_a_prop_in_the_staging_is_not_a_character(self, make_subject: MakeSubject) -> None:
        subject = make_subject(combined(FACE_SOURCE, SECOND_ON_FRAME))

        assert [(each.shot.id, each.character.id) for each in face_sources(subject.package)] == [
            ("s02", "fisherman"),
            ("s03", "fisherman"),
        ]

    def test_the_plate_of_the_look_a_shot_wears_is_a_face_reference(
        self, make_subject: MakeSubject
    ) -> None:
        town = {"id": "fisherman-town", "outfit": "dark wool suit"}
        plate = {
            "id": "fisherman-town-ref",
            "kind": "character reference",
            "subject_id": "fisherman-town",
            "brief": "The fisherman in a dark wool suit, full figure.",
            "source": "generate",
        }
        edits = combined(
            FACE_SOURCE,
            NO_REFERENCE,
            {
                "characters[0].looks": lambda _: [town],
                "assets": lambda old: [*old, plate],
                "shots[1].looks": ["fisherman-town"],
            },
        )

        assert len(face_sources(make_subject(edits).package)) == 1


class TestFaceSourceTurn:
    def test_a_package_with_no_face_source_is_skipped(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: found(TURN, make_subject())) == NO_SOURCE

    def test_a_character_without_a_plate_leaves_the_check_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(combined(FACE_SOURCE, NO_REFERENCE, turned("away")))

        assert skipped(lambda: found(TURN, subject)) == NO_SOURCE

    @pytest.mark.parametrize(
        ("facing", "turn"),
        [
            ("camera", None),
            ("left", None),
            ("right", None),
            ("camera", "front"),
            ("camera", "three_quarter"),
            ("right", "three_quarter"),
            ("left", "front"),
        ],
    )
    def test_a_face_to_the_lens_or_three_quarter_to_it_passes(
        self, make_subject: MakeSubject, facing: str, turn: str | None
    ) -> None:
        subject = make_subject(on_frame_with(turned(facing, turn)))

        assert found(TURN, subject) == []

    def test_a_character_who_faces_away_is_flagged_at_the_facing(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(found(TURN, make_subject(on_frame_with(turned("away")))))

        assert (
            issue.path,
            issue.message,
            issue.quote,
            issue.fix_kind,
            issue.suggested_fix,
        ) == (
            FACING,
            "Shot 's02' opens on a first frame in which 'The fisherman' is turned away, so the "
            "lens does not see the face, and its take sends no reference, so the frame is the "
            "only source of the face.",
            f"{FACING} is 'away'",
            FixKind.CREATIVE,
            "Stage 'The fisherman' facing the camera or turned three-quarter to it in this "
            "frame, or keep the turn with a reason and expect the take to invent the face.",
        )

    def test_a_turn_to_the_back_is_flagged_at_the_turn(self, make_subject: MakeSubject) -> None:
        issue = one(found(TURN, make_subject(on_frame_with(turned("left", "back")))))

        assert (issue.path, issue.quote) == (TURNED, f"{TURNED} is 'back'")
        assert "turned away" in issue.message

    def test_a_profile_is_flagged_at_the_turn_and_said_to_show_half_of_the_face(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(found(TURN, make_subject(on_frame_with(turned("right", "profile")))))

        assert (issue.path, issue.quote) == (TURNED, f"{TURNED} is 'profile'")
        assert "in profile, so the lens sees half of the face" in issue.message

    def test_a_profile_that_faces_away_is_flagged_at_the_facing_as_turned_away(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(found(TURN, make_subject(on_frame_with(turned("away", "profile")))))

        assert issue.path == FACING
        assert "turned away" in issue.message

    @pytest.mark.parametrize(
        ("facing", "turn"), [("away", None), ("left", "back")], ids=["away", "back"]
    )
    def test_a_back_before_turning_around_is_the_start_pose_and_passes(
        self, make_subject: MakeSubject, facing: str, turn: str | None
    ) -> None:
        edits = on_frame_with(turned(facing, turn), TURNING_AROUND)

        assert found(TURN, make_subject(edits)) == []

    def test_a_profile_is_not_the_start_pose_of_turning_around(
        self, make_subject: MakeSubject
    ) -> None:
        edits = on_frame_with(turned("right", "profile"), TURNING_AROUND)

        assert paths(found(TURN, make_subject(edits))) == [TURNED]

    def test_a_back_is_flagged_when_the_table_lists_no_action_words(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        families = replace(shipped_catalog.families, actions=None)
        catalog = replace(shipped_catalog, families=families)
        subject = make_subject(on_frame_with(turned("away"), TURNING_AROUND), catalog=catalog)

        assert paths(found(TURN, subject)) == [FACING]

    def test_only_the_shot_on_a_frame_is_judged(self, make_subject: MakeSubject) -> None:
        edits = on_frame_with(turned("away", shot=2))

        assert found(TURN, make_subject(edits)) == []

    def test_each_shot_on_the_frame_is_flagged_at_its_own_place(
        self, make_subject: MakeSubject
    ) -> None:
        edits = on_frame_with(SECOND_ON_FRAME, turned("away"), turned("away", shot=2))

        assert paths(found(TURN, make_subject(edits))) == [
            FACING,
            "shots[2].staging.subjects[0].facing",
        ]


class TestTheTurnOfAWidePerformanceShot:
    """At a wide size the figure carries who sings or speaks, so the turn is staging, not a loss."""

    @pytest.mark.parametrize(
        ("facing", "turn"), [("right", "profile"), ("away", None), ("left", "back")]
    )
    @pytest.mark.parametrize("size", ["wide", "extreme wide"])
    def test_a_wide_singing_shot_from_behind_or_in_profile_passes(
        self, make_subject: MakeSubject, size: str, facing: str, turn: str | None
    ) -> None:
        edits = on_frame_with(synced(OPENING_SHOT), sized(size), turned(facing, turn))

        assert found(TURN, make_subject(edits)) == []

    def test_a_wide_lip_sync_shot_in_profile_passes(self, make_subject: MakeSubject) -> None:
        edits = on_frame_with(lip_synced(OPENING_SHOT), sized("Wide"), turned("right", "profile"))

        assert found(TURN, make_subject(edits)) == []

    @pytest.mark.parametrize("size", ["medium", "close-up", None])
    def test_a_closer_singing_shot_in_profile_is_still_flagged(
        self, make_subject: MakeSubject, size: str | None
    ) -> None:
        edits = on_frame_with(synced(OPENING_SHOT), sized(size), turned("right", "profile"))

        assert paths(found(TURN, make_subject(edits))) == [TURNED]

    def test_a_wide_shot_that_performs_nothing_is_still_flagged(
        self, make_subject: MakeSubject
    ) -> None:
        edits = on_frame_with(sized("wide"), turned("right", "profile"))

        assert paths(found(TURN, make_subject(edits))) == [TURNED]

    def test_the_wide_sizes_are_those_of_the_family_table(
        self,
        make_subject: MakeSubject,
        faces_catalog: Callable[..., Catalog],
    ) -> None:
        catalog = faces_catalog(wide_sizes=frozenset({"medium"}))
        profile = on_frame_with(synced(OPENING_SHOT), turned("right", "profile"))
        medium = make_subject(combined(profile, sized("medium")), catalog=catalog)
        wide = make_subject(combined(profile, sized("wide")), catalog=catalog)

        assert found(TURN, medium) == []
        assert paths(found(TURN, wide)) == [TURNED]


class TestFaceSourceDistance:
    def test_a_package_with_no_face_source_is_skipped(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: found(DISTANCE, make_subject())) == NO_SOURCE

    @pytest.mark.parametrize("size", ["medium", "medium close-up", "close-up", "extreme close-up"])
    def test_a_frame_no_wider_than_medium_passes(
        self, make_subject: MakeSubject, size: str
    ) -> None:
        assert found(DISTANCE, make_subject(on_frame_with(sized(size)))) == []

    def test_a_wide_frame_is_flagged_at_the_size(self, make_subject: MakeSubject) -> None:
        issue = one(found(DISTANCE, make_subject(on_frame_with(sized("wide")))))

        assert (
            issue.path,
            issue.message,
            issue.quote,
            issue.fix_kind,
            issue.suggested_fix,
        ) == (
            SIZE,
            "Shot 's02' opens on a first frame at the size 'wide' with the face of "
            "'The fisherman' in it, and its take sends no reference, so the face is a small "
            "part of the only picture that carries it.",
            f"{SIZE} is 'wide'",
            FixKind.CREATIVE,
            "Frame the first frame no wider than medium, or keep the wide size with a reason "
            "and expect the take to invent the face.",
        )

    @pytest.mark.parametrize("written", ["extreme wide", "Extreme-Wide", "WIDE", " wide  "])
    def test_the_sizes_are_matched_whatever_the_case_hyphens_or_spacing(
        self, make_subject: MakeSubject, written: str
    ) -> None:
        assert paths(found(DISTANCE, make_subject(on_frame_with(sized(written))))) == [SIZE]

    @pytest.mark.parametrize("edit", [sized(None), {"shots[1].camera": None}])
    def test_a_shot_that_tells_no_size_is_not_judged(
        self, make_subject: MakeSubject, edit: dict[str, object]
    ) -> None:
        assert found(DISTANCE, make_subject(on_frame_with(edit))) == []

    def test_a_wide_frame_with_the_back_to_the_lens_is_left_to_the_turn_rule(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(on_frame_with(sized("wide"), turned("away")))

        assert found(DISTANCE, subject) == []

    def test_the_wide_sizes_are_those_of_the_family_table(
        self,
        make_subject: MakeSubject,
        faces_catalog: Callable[..., Catalog],
    ) -> None:
        catalog = faces_catalog(wide_sizes=frozenset({"medium"}))

        assert paths(found(DISTANCE, make_subject(FACE_SOURCE, catalog=catalog))) == [SIZE]
        assert found(DISTANCE, make_subject(on_frame_with(sized("wide")), catalog=catalog)) == []


class TestFaceSourceMouth:
    def test_a_package_with_no_face_source_is_skipped(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: found(MOUTH, make_subject())) == NO_SOURCE

    def test_a_frame_of_a_shot_that_performs_nothing_leaves_the_check_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(on_frame_with(started("her mouth open")))

        assert skipped(lambda: found(MOUTH, subject)) == NO_PERFORMER

    def test_a_performer_with_the_back_to_the_lens_leaves_the_check_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(on_frame_with(lip_synced(1), started("mouth open"), turned("away")))

        assert skipped(lambda: found(MOUTH, subject)) == NO_PERFORMER

    def test_a_start_state_with_the_lips_closed_passes(self, make_subject: MakeSubject) -> None:
        subject = make_subject(on_frame_with(lip_synced(1), started("lips closed, jaw set")))

        assert found(MOUTH, subject) == []

    @pytest.mark.parametrize("text", [None, "", "   "])
    def test_a_start_state_that_says_nothing_passes(
        self, make_subject: MakeSubject, text: str | None
    ) -> None:
        subject = make_subject(on_frame_with(lip_synced(1), started(text)))

        assert found(MOUTH, subject) == []

    def test_a_lip_sync_start_state_that_opens_the_mouth_is_flagged(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(on_frame_with(lip_synced(1), started("he stands, lips parted")))

        issue = one(found(MOUTH, subject))

        assert (
            issue.path,
            issue.message,
            issue.quote,
            issue.fix_kind,
            issue.suggested_fix,
        ) == (
            START,
            "Shot 's02' is lip-synced and opens on a first frame whose start state says "
            "'lips parted'; an open mouth changes the face in the only picture that carries it.",
            f"{START} holds 'lips parted'",
            FixKind.CREATIVE,
            "Open the start state with the lips closed or at rest and let the action open the "
            "mouth, or keep the open mouth with a reason.",
        )

    def test_a_shot_made_against_the_song_is_said_to_be_so(self, make_subject: MakeSubject) -> None:
        subject = make_subject(on_frame_with(synced(1), started("mid-word, chin raised")))

        issue = one(found(MOUTH, subject))

        assert "is made against the song and opens on a first frame" in issue.message
        assert "says 'mid-word'" in issue.message

    @pytest.mark.parametrize(
        "text",
        [
            "Lips-Parted at the mic",
            "LIPS  PARTED",
            "an open-mouthed shout",
            "she is mid word",
            "the mouth wide open",
        ],
    )
    def test_the_phrases_are_matched_whatever_the_case_hyphens_or_spacing(
        self, make_subject: MakeSubject, text: str
    ) -> None:
        subject = make_subject(on_frame_with(lip_synced(1), started(text)))

        assert paths(found(MOUTH, subject)) == [START]

    @pytest.mark.parametrize(
        "text",
        ["the mouth opening slowly", "an open door, his mouth shut", "lips apartment", "mouthful"],
    )
    def test_a_phrase_must_be_whole_words_in_a_row(
        self, make_subject: MakeSubject, text: str
    ) -> None:
        subject = make_subject(on_frame_with(lip_synced(1), started(text)))

        assert found(MOUTH, subject) == []

    def test_a_frame_brief_that_opens_the_mouth_is_flagged_at_the_brief(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            on_frame_with(
                lip_synced(1), started("lips closed"), frame_brief("lips parted, singing")
            )
        )
        brief = f"assets[{frame_index(subject)}].brief"

        issue = one(found(MOUTH, subject))

        assert (issue.path, issue.quote) == (brief, f"{brief} holds 'lips parted'")
        assert "opens on a first frame whose brief says 'lips parted'" in issue.message
        assert issue.suggested_fix == (
            "Open the brief with the lips closed or at rest and let the action open the mouth, "
            "or keep the open mouth with a reason."
        )

    def test_the_start_state_is_named_before_the_brief(self, make_subject: MakeSubject) -> None:
        both = on_frame_with(lip_synced(1), started("mouth open"), frame_brief("lips parted"))

        assert paths(found(MOUTH, make_subject(both))) == [START]

    def test_the_brief_of_another_asset_is_not_read(self, make_subject: MakeSubject) -> None:
        other = {"assets[1].brief": "The fisherman, lips parted, full figure."}
        subject = make_subject(on_frame_with(lip_synced(1), started("lips closed"), other))

        assert found(MOUTH, subject) == []

    def test_a_shot_not_on_a_frame_is_not_judged(self, make_subject: MakeSubject) -> None:
        edits = on_frame_with(lip_synced(1), lip_synced(2), started("mouth open", shot=2))

        assert found(MOUTH, make_subject(edits)) == []

    def test_a_last_frame_with_the_lips_at_rest_passes(self, make_subject: MakeSubject) -> None:
        subject = make_subject(on_frame_with(lip_synced(1), ending_on("lips closed, jaw set")))

        assert found(MOUTH, subject) == []

    def test_the_phrases_are_those_of_the_family_table(
        self,
        make_subject: MakeSubject,
        faces_catalog: Callable[..., Catalog],
    ) -> None:
        catalog = faces_catalog(open_mouth=("grinning",))
        shut = on_frame_with(lip_synced(1), started("mouth open"))
        grin = on_frame_with(lip_synced(1), started("grinning at the lens"))

        assert found(MOUTH, make_subject(shut, catalog=catalog)) == []
        assert paths(found(MOUTH, make_subject(grin, catalog=catalog))) == [START]


class TestFaceSourceMouthOnALastFrame:
    def test_a_last_frame_brief_that_opens_the_mouth_is_flagged_at_the_brief(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            on_frame_with(lip_synced(1), ending_on("the fisherman, lips parted, calling out"))
        )
        brief = f"assets[{asset_index(subject, 'frame-2')}].brief"

        issue = one(found(MOUTH, subject))

        assert (
            issue.path,
            issue.message,
            issue.quote,
            issue.fix_kind,
            issue.suggested_fix,
        ) == (
            brief,
            "Shot 's02' is lip-synced and ends on a last frame whose brief says 'lips parted'; "
            "the lips are to be at rest at the end, and an open mouth in the end image asks the "
            "take to end on one.",
            f"{brief} holds 'lips parted'",
            FixKind.CREATIVE,
            "Write the brief of the last frame with the lips closed or at rest, or keep the "
            "open mouth with a reason.",
        )

    def test_a_shot_made_against_the_song_is_said_to_be_so(self, make_subject: MakeSubject) -> None:
        subject = make_subject(on_frame_with(synced(1), ending_on("mid-word, chin raised")))

        issue = one(found(MOUTH, subject))

        assert "is made against the song and ends on a last frame whose brief says" in issue.message

    def test_the_first_frame_of_the_next_shot_is_read_as_the_last_frame(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(on_frame_with(lip_synced(1), ending_on_next_shot("lips apart")))
        brief = f"assets[{asset_index(subject, 'frame-3')}].brief"

        issue = one(found(MOUTH, subject))

        assert issue.path == brief
        assert "ends on a last frame whose brief says 'lips apart'" in issue.message

    def test_the_start_state_is_named_before_either_frame(self, make_subject: MakeSubject) -> None:
        every = on_frame_with(
            lip_synced(1),
            started("mouth open"),
            frame_brief("lips parted"),
            ending_on("mouth agape"),
        )

        assert paths(found(MOUTH, make_subject(every))) == [START]

    def test_the_first_frame_brief_is_named_before_the_last(
        self, make_subject: MakeSubject
    ) -> None:
        both = on_frame_with(
            lip_synced(1),
            started("lips closed"),
            frame_brief("lips parted"),
            ending_on("mouth agape"),
        )
        subject = make_subject(both)

        issue = one(found(MOUTH, subject))

        assert issue.path == f"assets[{frame_index(subject)}].brief"
        assert "opens on a first frame" in issue.message

    def test_the_brief_of_an_asset_the_shot_does_not_end_on_is_not_read(
        self, make_subject: MakeSubject
    ) -> None:
        other = {
            "assets": lambda old: [
                *old,
                {**LAST_FRAME_ASSET, "id": "frame-9", "brief": "lips parted"},
            ]
        }
        subject = make_subject(on_frame_with(lip_synced(1), ending_on("lips closed"), other))

        assert found(MOUTH, subject) == []

    def test_a_last_frame_of_a_shot_that_performs_nothing_is_not_judged(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(on_frame_with(ending_on("mouth open")))

        assert skipped(lambda: found(MOUTH, subject)) == NO_PERFORMER

    def test_a_last_frame_of_a_shot_not_on_a_first_frame_is_not_judged(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(ending_on("mouth open"), lip_synced(1))

        assert skipped(lambda: found(MOUTH, make_subject(edits))) == NO_SOURCE

    @pytest.mark.parametrize(
        "text", ["Lips-Parted at the mic", "LIPS  PARTED", "an open-mouthed shout"]
    )
    def test_the_phrases_are_matched_whatever_the_case_hyphens_or_spacing(
        self, make_subject: MakeSubject, text: str
    ) -> None:
        subject = make_subject(on_frame_with(lip_synced(1), ending_on(text)))

        assert len(found(MOUTH, subject)) == 1

    def test_the_phrases_are_those_of_the_family_table(
        self, make_subject: MakeSubject, faces_catalog: Callable[..., Catalog]
    ) -> None:
        catalog = faces_catalog(open_mouth=("grinning",))
        grin = on_frame_with(lip_synced(1), ending_on("grinning at the lens"))
        shut = on_frame_with(lip_synced(1), ending_on("mouth open"))

        assert len(found(MOUTH, make_subject(grin, catalog=catalog))) == 1
        assert found(MOUTH, make_subject(shut, catalog=catalog)) == []


class TestFaceSourceFraming:
    def test_a_package_with_no_face_source_is_skipped(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: found(FRAMING, make_subject())) == NO_SOURCE

    def test_a_brief_below_a_face_left_in_the_picture_is_flagged_at_the_brief(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(on_frame_with(frame_brief(KNEES_DOWN)))
        brief = f"assets[{frame_index(subject)}].brief"

        issue = one(found(FRAMING, subject))

        assert (
            issue.path,
            issue.message,
            issue.quote,
            issue.fix_kind,
            issue.suggested_fix,
        ) == (
            brief,
            "Shot 's02' opens on a first frame whose brief is framed below the face ('from the "
            "knees down'), while its staging leaves the face of 'The fisherman' in the picture, "
            "so the prompt of the frame also asks for a face the brief cuts off.",
            f"{brief} holds 'from the knees down'",
            FixKind.CREATIVE,
            "Set `face` to `out_of_frame` on each character the frame cuts off, so that the "
            "exporter asks for no face, or frame the brief on the face when the take needs it.",
        )

    @pytest.mark.parametrize(
        ("text", "phrase"),
        [
            ("seen from the waist down", "from the waist down"),
            ("FROM THE NECK DOWN", "FROM THE NECK DOWN"),
            ("held from the shoulder down", "from the shoulder down"),
            ("a knees-down view", "knees-down"),
        ],
    )
    def test_each_part_below_the_face_is_read_whatever_the_case(
        self, make_subject: MakeSubject, text: str, phrase: str
    ) -> None:
        subject = make_subject(on_frame_with(frame_brief(f"The fisherman on the pier, {text}.")))

        assert one(found(FRAMING, subject)).quote.endswith(f"holds {phrase!r}")

    @pytest.mark.parametrize(
        "text",
        [
            "The fisherman on the pier, framed from the knees up.",
            "The fisherman from the waist up, his face to the lens.",
            "Spray soaks him from the kneecaps downward.",
        ],
    )
    def test_a_frame_held_on_the_face_passes(self, make_subject: MakeSubject, text: str) -> None:
        assert found(FRAMING, make_subject(on_frame_with(frame_brief(text)))) == []

    def test_a_face_ruled_out_takes_the_character_out_of_the_check(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(on_frame_with(frame_brief(KNEES_DOWN), FACE_OUT))

        assert skipped(lambda: found(FRAMING, subject)) == NO_SOURCE

    def test_a_face_turned_away_is_left_to_the_turn_rule(self, make_subject: MakeSubject) -> None:
        subject = make_subject(on_frame_with(frame_brief(KNEES_DOWN), turned("away")))

        assert found(FRAMING, subject) == []

    def test_the_brief_of_a_last_frame_is_not_read(self, make_subject: MakeSubject) -> None:
        assert found(FRAMING, make_subject(on_frame_with(ending_on(KNEES_DOWN)))) == []


class TestTheShippedFramingRule:
    def test_a_brief_below_the_face_is_a_warning_of_the_shots(
        self, make_subject: MakeSubject, shipped_registry: RuleRegistry
    ) -> None:
        assert self._rules(make_subject, shipped_registry, {}) == [
            ("SHT-065", Severity.WARNING, "drama-shots")
        ]

    def test_a_brief_in_another_language_is_not_read(
        self, make_subject: MakeSubject, shipped_registry: RuleRegistry
    ) -> None:
        assert self._rules(make_subject, shipped_registry, {"brief.language": "ru"}) == []

    @staticmethod
    def _rules(
        make_subject: MakeSubject, registry: RuleRegistry, edits: Edits
    ) -> list[tuple[str, Severity, str | None]]:
        subject = make_subject(on_frame_with(frame_brief(KNEES_DOWN), edits))
        checker = Checker(registry, subject.catalog, EVALUATORS)

        run = checker.run(subject.package, CheckInputs(script=subject.script, groups={"vocab"}))

        return [
            (each.rule, each.severity, each.skill)
            for each in run.findings
            if each.rule == "SHT-065"
        ]
