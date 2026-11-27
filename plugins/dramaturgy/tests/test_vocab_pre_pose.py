"""SHT-068's detector: a first frame that leaves out the pose the move of its take starts from."""

from __future__ import annotations

from dataclasses import replace

import pytest
from document_edits import Json
from dramakit.catalog import Catalog
from dramakit.errors import Unavailable
from dramakit.families import Families
from dramakit.family_terms import ActionWords
from dramakit.findings import FixKind
from dramakit.package_terms import Turn
from dramakit.vocab_pre_pose import pre_pose, pre_poses_in, start_turns
from fixtures_package import MakeSubject
from frame_docs import FRAME_ASSET
from issue_docs import one, paths

STANDS_UP = "The fisherman stands up from the crate and takes the rope."
TURNS_AROUND = "The fisherman turns around to face the harbour."


@pytest.fixture(scope="module")
def actions(shipped_families: Families) -> ActionWords:
    assert shipped_families.actions is not None
    return shipped_families.actions


def on_frame(action: str, *, brief: str | None = None, **shot: object) -> Json:
    """Shot s02 opens on a first frame, this brief in place of its own, and holds the action."""
    frame = FRAME_ASSET if brief is None else FRAME_ASSET | {"brief": brief}
    edits: Json = {
        "assets": lambda old: [*old, frame],
        "shots[1].first_frame": FRAME_ASSET["id"],
        "shots[1].action": action,
    }
    return edits | {f"shots[1].{name}": value for name, value in shot.items()}


def facing(side: str) -> Json:
    return {"shots[1].staging.subjects[0].facing": side}


class TestPrePosesIn:
    @pytest.mark.parametrize(
        ("action", "verbs"),
        [
            pytest.param(STANDS_UP, ["stands up"], id="one verb"),
            pytest.param("She stands upright.", [], id="part of a longer word"),
            pytest.param("He walks in and sits down.", ["walks in", "sits down"], id="two"),
            pytest.param(
                "She sits down. He walks in.", ["walks in", "sits down"], id="table order"
            ),
            pytest.param("HE OPENS THE DOOR", ["opens the door"], id="spelling"),
            pytest.param("He opens the box.", [], id="another object"),
            pytest.param(None, [], id="no action"),
        ],
    )
    def test_the_verbs_of_the_table_are_found_as_whole_words(
        self, actions: ActionWords, action: str | None, verbs: list[str]
    ) -> None:
        assert [pose.verb for pose in pre_poses_in(action, actions)] == verbs

    @pytest.mark.parametrize(
        ("action", "turns"),
        [(TURNS_AROUND, {Turn.BACK}), (STANDS_UP, set()), (None, set())],
        ids=["turning around", "standing up", "no action"],
    )
    def test_only_a_pose_with_a_turn_starts_from_one(
        self, actions: ActionWords, action: str | None, turns: set[Turn]
    ) -> None:
        assert start_turns(action, actions) == turns

    def test_a_table_with_no_action_words_starts_from_no_turn(self) -> None:
        assert start_turns(TURNS_AROUND, None) == frozenset()


class TestPrePose:
    def test_a_package_with_no_first_frame_cannot_be_checked(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="no generated shot opens on a first frame"):
            pre_pose(make_subject())

    def test_a_frame_of_a_take_with_no_verb_of_the_table_passes(
        self, make_subject: MakeSubject
    ) -> None:
        assert pre_pose(make_subject(on_frame("The fisherman coils a wet rope."))) == []

    def test_a_frame_that_does_not_name_the_start_pose_is_found(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(pre_pose(make_subject(on_frame(STANDS_UP))))

        assert (issue.path, issue.fix_kind) == ("shots[1].first_frame", FixKind.CREATIVE)
        assert issue.message == (
            "Shot 's02' opens on the first frame 'frame-1' and its action 'stands up' starts "
            "'seated', but neither the frame nor the start state names that pose, so the frame "
            "may hold the move already made and leave the take nothing to play."
        )
        assert issue.quote == (
            "shots[1].action holds 'stands up'; neither the brief of 'frame-1' nor "
            "shots[1].start_state names 'seated'"
        )
        assert issue.suggested_fix == (
            "Write the pose the move starts from into the brief of the frame, such as 'seated' "
            "before 'stands up', and leave the moment of the move to plates and inserts; keep the "
            "frame with a reason when it says that pose in other words."
        )

    @pytest.mark.parametrize(
        "edits",
        [
            on_frame(STANDS_UP, brief="The fisherman, seated on a crate at the end of the pier."),
            on_frame(STANDS_UP, start_state="He is SEATED on a crate, the rope at his feet."),
        ],
        ids=["the brief", "the start state"],
    )
    def test_a_start_pose_named_in_the_frame_or_the_start_state_passes(
        self, make_subject: MakeSubject, edits: Json
    ) -> None:
        assert pre_pose(make_subject(edits)) == []

    @pytest.mark.parametrize(
        "edits",
        [
            on_frame(TURNS_AROUND) | facing("away"),
            on_frame(TURNS_AROUND, brief="The fisherman on the pier, his back to camera."),
        ],
        ids=["staged with the back", "linking words left out"],
    )
    def test_a_back_before_turning_around_passes(
        self, make_subject: MakeSubject, edits: Json
    ) -> None:
        assert pre_pose(make_subject(edits)) == []

    def test_a_pose_with_a_turn_offers_the_turn_as_a_fix(self, make_subject: MakeSubject) -> None:
        fix = one(pre_pose(make_subject(on_frame(TURNS_AROUND)))).suggested_fix
        offered = (
            "'back to the camera' before 'turns around', or stage the one who moves turned back"
        )

        assert offered in (fix or "")

    def test_each_verb_of_the_take_is_found_in_the_order_of_the_table(
        self, make_subject: MakeSubject
    ) -> None:
        issues = pre_pose(make_subject(on_frame("He sits down, then looks up at the gulls.")))

        assert [issue.quote.split(";")[0] for issue in issues] == [
            "shots[1].action holds 'looks up'",
            "shots[1].action holds 'sits down'",
        ]

    def test_a_shot_whose_first_frame_is_a_plate_is_not_on_a_frame(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"shots[1].first_frame": "fisherman-ref", "shots[1].action": STANDS_UP}

        with pytest.raises(Unavailable, match="no generated shot opens on a first frame"):
            pre_pose(make_subject(edits))

    def test_only_the_shot_on_the_frame_is_judged(self, make_subject: MakeSubject) -> None:
        edits = on_frame(STANDS_UP, brief="The fisherman, seated.") | {"shots[2].action": STANDS_UP}

        assert paths(pre_pose(make_subject(edits))) == []

    def test_a_table_with_no_action_words_cannot_check(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        catalog = replace(shipped_catalog, families=replace(shipped_catalog.families, actions=None))

        with pytest.raises(Unavailable, match="the family table lists no action words"):
            pre_pose(make_subject(on_frame(STANDS_UP), catalog=catalog))

    def test_a_package_with_no_generated_shot_cannot_be_checked(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="no shot of the package is generated"):
            pre_pose(make_subject(base="kitchen"))
