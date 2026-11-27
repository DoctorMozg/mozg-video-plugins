"""Holds: a shot without a picture whose fallback is a hold gets the frame shown before it."""

from __future__ import annotations

from pathlib import Path

import pytest
from dvrkit.prepare_model import Made
from dvrkit.prepare_select import Candidate, Selection, select_manifest
from manifest_docs import Doc, insert, manifest, shot
from prepare_docs import CLIPS, FPS, fine_clip
from prepare_fakes import Rig
from test_prepare_made import FRAMES, FREEZE, made_recipe
from test_prepare_select import ok_shot, write_manifest

# Four seconds at 24 fps, the planned length of every shot of `manifest_docs`.
PLANNED = 96
NOTHING_TO_HOLD = "shot: status 'missing' has no usable file"


def held(shot_id: str = "s2", order: int = 2, **fields: object) -> Doc:
    return shot(shot_id, order, **{"status": "missing", "fallback": "hold", **fields})


def select(
    tmp_path: Path, *shots: Doc, timeline_fps: float = 24, gap_policy: str = "black"
) -> Selection:
    document = manifest(list(shots), timeline_fps=timeline_fps, gap_policy=gap_policy)
    return select_manifest(write_manifest(tmp_path, document))


def made_for(selection: Selection) -> dict[str, tuple[str, Made | None]]:
    return {each.key: (each.path.name, each.made) for each in selection.candidates}


def skipped_for(selection: Selection) -> dict[str, str]:
    return {each.key: each.reason for each in selection.skipped}


def freeze(until: int, frames: int = PLANNED) -> Made:
    return Made("freeze", frames, until_frame=until)


class TestSelected:
    def test_a_missing_shot_holds_the_last_frame_the_shot_before_shows(
        self, tmp_path: Path
    ) -> None:
        selection = select(tmp_path, ok_shot("s1"), held())

        assert made_for(selection) == {
            "s1": ("s1.mp4", None),
            "s2": ("s1.mp4", freeze(PLANNED)),
        }
        assert selection.skipped == ()

    def test_the_held_clip_keeps_the_origin_and_none_of_the_sound_of_its_source(
        self, tmp_path: Path
    ) -> None:
        source = ok_shot("s1", origin="footage", audio_content="speech_lipsync")

        candidate = select(tmp_path, source, held()).candidates[1]

        assert (candidate.kind, candidate.origin, candidate.audio_content) == (
            "shot",
            "footage",
            "none",
        )

    @pytest.mark.parametrize(
        ("source", "until"),
        [
            pytest.param(ok_shot("s1", in_s=1, out_s=3, planned_s=2), 72, id="window"),
            pytest.param(
                ok_shot("s1", source_in_frame=10, source_out_frame=50), PLANNED, id="ignored-frames"
            ),
            pytest.param(
                ok_shot("s1", origin="footage", source_in_frame=10, source_out_frame=50),
                50,
                id="footage-frames",
            ),
            pytest.param(
                ok_shot("s1", origin="footage", in_s=0.5, out_s=2.01), 48, id="footage-seconds"
            ),
            pytest.param(ok_shot("s1", origin="footage"), PLANNED, id="footage-no-range"),
            pytest.param(ok_shot("s1", origin="still", file="s1.png"), PLANNED, id="still"),
        ],
    )
    def test_the_held_frame_is_the_one_before_the_end_the_conform_shows(
        self, tmp_path: Path, source: Doc, until: int
    ) -> None:
        selection = select(tmp_path, source, held())

        assert made_for(selection)["s2"][1] == freeze(until)

    @pytest.mark.parametrize(
        ("fps", "planned_s", "frames"), [(24, 2, 48), (29.97, 0.5, 15), (25, 0.01, 1)]
    )
    def test_the_held_clip_is_as_long_as_its_own_shot_at_the_whole_rate(
        self, tmp_path: Path, fps: float, planned_s: float, frames: int
    ) -> None:
        selection = select(
            tmp_path, ok_shot("s1", planned_s=1), held(planned_s=planned_s), timeline_fps=fps
        )

        assert made_for(selection)["s2"][1] == freeze(round(fps), frames)

    def test_the_gap_policy_asks_for_a_hold_where_a_shot_states_no_fallback(
        self, tmp_path: Path
    ) -> None:
        missing = shot("s2", 2, status="missing")

        selection = select(tmp_path, ok_shot("s1"), missing, gap_policy="hold")

        assert made_for(selection)["s2"] == ("s1.mp4", freeze(PLANNED))

    def test_holds_in_a_row_hold_the_same_frame(self, tmp_path: Path) -> None:
        selection = select(tmp_path, ok_shot("s1"), held(), held("s3", 3))

        assert made_for(selection)["s3"] == made_for(selection)["s2"]

    def test_a_skipped_shot_is_passed_over(self, tmp_path: Path) -> None:
        skipped = shot("s2", 2, status="missing", fallback="skip")

        selection = select(tmp_path, ok_shot("s1"), skipped, held("s3", 3))

        assert made_for(selection)["s3"] == ("s1.mp4", freeze(PLANNED))
        assert skipped_for(selection) == {"s2": NOTHING_TO_HOLD}

    def test_the_shot_before_is_the_one_before_in_play_order(self, tmp_path: Path) -> None:
        selection = select(tmp_path, held("s2", 2), ok_shot("s1", 3), ok_shot("s0", 1))

        assert made_for(selection)["s2"] == ("s0.mp4", freeze(PLANNED))

    def test_an_insert_is_no_picture_to_hold_and_is_never_held(self, tmp_path: Path) -> None:
        over = insert("i1", 2, "s1", status="ok", file="i1.mp4", sha256="a" * 64)
        unbound = insert("i2", 3, "s1", status="missing", fallback="hold")

        selection = select(tmp_path, ok_shot("s1"), over, unbound, held("s2", 4))

        assert made_for(selection)["s2"] == ("s1.mp4", freeze(PLANNED))
        assert skipped_for(selection) == {"i2": NOTHING_TO_HOLD}


class TestNothingToHold:
    @pytest.mark.parametrize(
        "before",
        [
            pytest.param([], id="first-shot"),
            pytest.param([shot("s1", status="missing", fallback="black")], id="after-black"),
            pytest.param([shot("s1", origin="title", status="ok")], id="after-a-title"),
            pytest.param(
                [ok_shot("s0"), shot("s1", 2, status="missing", fallback="title")],
                id="after-a-title-card",
            ),
            pytest.param(
                [ok_shot("s0"), held("s1", 2, criticality="must", fallback="skip")],
                id="after-a-stop",
            ),
        ],
    )
    def test_a_hold_with_no_picture_shown_before_it_is_skipped(
        self, tmp_path: Path, before: list[Doc]
    ) -> None:
        selection = select(tmp_path, *before, held("s2", 3))

        assert "s2" not in made_for(selection)
        assert skipped_for(selection)["s2"] == NOTHING_TO_HOLD

    def test_a_shot_that_must_be_in_the_film_gets_no_hold(self, tmp_path: Path) -> None:
        selection = select(tmp_path, ok_shot("s1"), held(criticality="must"))

        assert skipped_for(selection) == {"s2": NOTHING_TO_HOLD}

    @pytest.mark.parametrize("fallback", ["black", "title", "skip"])
    def test_another_fallback_asks_for_no_held_clip(self, tmp_path: Path, fallback: str) -> None:
        selection = select(tmp_path, ok_shot("s1"), held(fallback=fallback))

        assert list(made_for(selection)) == ["s1"]


class TestPlanned:
    @pytest.fixture
    def rig(self, tmp_path: Path) -> Rig:
        rig = Rig(tmp_path)
        rig.add(CLIPS / "s1.mov", fine_clip())
        return rig

    def hold(self, key: str, until: int = 31) -> Candidate:
        return Candidate(key, "shot", CLIPS / "s1.mov", made=freeze(until, FRAMES))

    def test_a_hold_is_planned_as_its_own_file_beside_the_shot_it_holds(self, rig: Rig) -> None:
        shown = Candidate("s1", "shot", CLIPS / "s1.mov")

        items = rig.plan(shown, self.hold("s2"), fps=FPS).items

        assert [(item.key, item.outcome, item.recipe) for item in items] == [
            ("s1", "unchanged", None),
            ("s2", "prepare", FREEZE),
        ]
        assert items[1].target == rig.out / "s2.mov"

    def test_two_holds_of_one_frame_share_one_file(self, rig: Rig) -> None:
        items = rig.plan(self.hold("s2"), self.hold("s3"), fps=FPS).items

        assert [(item.key, item.shares, item.target) for item in items] == [
            ("s2", None, rig.out / "s2.mov"),
            ("s3", "s2", rig.out / "s2.mov"),
        ]

    def test_holds_of_two_frames_are_two_files(self, rig: Rig) -> None:
        items = rig.plan(self.hold("s2"), self.hold("s3", 40), fps=FPS).items

        assert [item.recipe for item in items] == [
            FREEZE,
            made_recipe(freeze(40, FRAMES)),
        ]
