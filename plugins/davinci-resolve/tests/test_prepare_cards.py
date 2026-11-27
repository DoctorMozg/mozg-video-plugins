"""Title cards in a manifest: a title shot, or a shot without a picture whose fallback asks one."""

from __future__ import annotations

from pathlib import Path

import pytest
from dvrkit.prepare_model import Made
from dvrkit.prepare_select import Selection, select_manifest
from manifest_docs import Doc, cue, manifest, shot
from test_prepare_holds import PLANNED, made_for, skipped_for
from test_prepare_select import ok_shot, write_manifest

NO_CUE = "shot: a title card needs a title cue on the shot, and it has none"
PORTRAIT = (1080, 1920)


def title_cue(cue_id: str, shot_id: str | None = "t1", **fields: object) -> Doc:
    base: Doc = {"kind": "title", "text": "Day one"}
    if shot_id is not None:
        base["shot_id"] = shot_id
    return cue(cue_id, **{**base, **fields})


def select(
    tmp_path: Path,
    shots: list[Doc],
    cues: list[Doc],
    *,
    timeline_fps: float = 24,
    gap_policy: str = "black",
    width: int = 1080,
) -> Selection:
    document = manifest(
        shots, cues=cues, timeline_fps=timeline_fps, gap_policy=gap_policy, width=width
    )
    return select_manifest(write_manifest(tmp_path, document))


def card(text: str = "Day one", frames: int = PLANNED, size: tuple[int, int] = PORTRAIT) -> Made:
    return Made("title", frames, text=text, size=size)


class TestCardSelected:
    def test_a_title_shot_asks_for_a_card_of_its_cue_drawn_from_the_manifest(
        self, tmp_path: Path
    ) -> None:
        selection = select(tmp_path, [shot("t1", origin="title")], [title_cue("c1")])

        (candidate,) = selection.candidates
        assert (candidate.key, candidate.kind, candidate.origin) == ("t1", "shot", "title")
        assert (candidate.path, candidate.made) == ((tmp_path / "manifest.json").resolve(), card())

    def test_the_cues_of_a_shot_are_its_lines_in_the_order_they_start(self, tmp_path: Path) -> None:
        cues = [
            title_cue("c3", text="Third", start_s=2, end_s=3),
            title_cue("c1", text="First", start_s=0),
            title_cue("c2", text="Second", start_s=2, end_s=3),
        ]

        selection = select(tmp_path, [shot("t1", origin="title")], cues)

        assert made_for(selection)["t1"][1] == card("First\nThird\nSecond")

    @pytest.mark.parametrize(
        "cues",
        [
            pytest.param([], id="no-cue"),
            pytest.param([title_cue("c1", shot_id=None)], id="cue-on-the-timeline"),
            pytest.param([title_cue("c1", shot_id="s0")], id="cue-on-another-shot"),
            pytest.param([title_cue("c1", kind="caption")], id="a-caption"),
            pytest.param([title_cue("c1", kind="on_screen_text")], id="on-screen-text"),
        ],
    )
    def test_a_title_shot_without_a_title_cue_of_its_own_gets_no_card(
        self, tmp_path: Path, cues: list[Doc]
    ) -> None:
        shots = [ok_shot("s0"), shot("t1", 2, origin="title")]

        selection = select(tmp_path, shots, cues)

        assert skipped_for(selection) == {"t1": NO_CUE}

    @pytest.mark.parametrize(
        ("missing", "policy"),
        [
            pytest.param(shot("t1", status="missing", fallback="title"), "black", id="fallback"),
            pytest.param(shot("t1", status="missing"), "title", id="gap-policy"),
        ],
    )
    def test_a_shot_without_a_picture_shows_the_card_its_fallback_asks_for(
        self, tmp_path: Path, missing: Doc, policy: str
    ) -> None:
        selection = select(tmp_path, [missing], [title_cue("c1")], gap_policy=policy)

        assert made_for(selection)["t1"][1] == card()

    def test_a_title_shot_whose_picture_is_not_usable_gets_its_card(self, tmp_path: Path) -> None:
        title = ok_shot("t1", origin="title", status="missing")

        selection = select(tmp_path, [title], [title_cue("c1")])

        assert made_for(selection)["t1"][1] == card()

    def test_a_title_shot_that_must_be_in_the_film_gets_its_card(self, tmp_path: Path) -> None:
        selection = select(
            tmp_path, [shot("t1", origin="title", criticality="must")], [title_cue("c1")]
        )

        assert made_for(selection)["t1"][1] == card()

    @pytest.mark.parametrize(("fps", "planned_s", "frames"), [(29.97, 0.5, 15), (25, 0.01, 1)])
    def test_the_card_lasts_its_shot_at_the_whole_rate(
        self, tmp_path: Path, fps: float, planned_s: float, frames: int
    ) -> None:
        title = shot("t1", origin="title", planned_s=planned_s)

        selection = select(tmp_path, [title], [title_cue("c1", end_s=0.01)], timeline_fps=fps)

        assert made_for(selection)["t1"][1] == card(frames=frames)


class TestNoCard:
    def test_a_shot_that_must_be_in_the_film_has_no_stand_in(self, tmp_path: Path) -> None:
        missing = shot("t1", status="missing", fallback="title", criticality="must")

        selection = select(tmp_path, [missing], [title_cue("c1")])

        assert skipped_for(selection) == {"t1": "shot: status 'missing' has no usable file"}

    def test_a_shot_with_its_file_shows_the_file(self, tmp_path: Path) -> None:
        selection = select(tmp_path, [ok_shot("t1", fallback="title")], [title_cue("c1")])

        assert made_for(selection)["t1"] == ("t1.mp4", None)

    def test_a_title_shot_with_a_picture_of_its_own_shows_it_for_its_length(
        self, tmp_path: Path
    ) -> None:
        title = ok_shot("t1", origin="title", file="plates/t1.png")

        selection = select(tmp_path, [title], [title_cue("c1")])

        assert made_for(selection)["t1"] == ("t1.png", Made("loop", PLANNED))

    def test_a_project_with_an_odd_side_gets_no_card(self, tmp_path: Path) -> None:
        selection = select(tmp_path, [shot("t1", origin="title")], [title_cue("c1")], width=1081)

        assert skipped_for(selection) == {
            "t1": "shot: a title card needs even sides, and the project is 1081x1920"
        }
