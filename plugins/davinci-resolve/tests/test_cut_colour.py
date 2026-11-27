"""Colour across cuts and continuity joints, on flat synthetic pictures whose shifts are known."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from conform_model_docs import (
    empty_plan,
    insert_file,
    insert_placement,
    manifest_ref,
    picture_file,
    project,
    shot_segment,
)
from dvrkit.conform_model import ConformPlan
from dvrkit.cut_colour import (
    CutColour,
    WindowColour,
    continuity_of,
    delta_e2000,
    joints,
    load_cut_colour,
)
from dvrkit.cut_frames import PlannedPictures
from dvrkit.master_frames import Rgb, Shape
from dvrkit.picture_metrics import lab, saturation
from dvrkit.probe_rules import QcFinding
from render_docs import good_master, timeline_facts

WIDTH, HEIGHT = 16, 9
FACTS = replace(good_master(timeline_facts()), width=WIDTH, height=HEIGHT, fps=24.0)
MASTER = Path("/renders/m.mov")
GREY = (100, 100, 100)


def flat(colour: tuple[int, int, int]) -> Rgb:
    return np.full((HEIGHT, WIDTH, 3), colour, dtype=np.uint8)


def segment(shot: str, scene: str, start: int, **changes: Any) -> Any:  # noqa: ANN401
    fields = {"shot_id": shot, "scene_id": scene, "media_key": f"shot:{shot}"}
    return shot_segment(
        **{
            **fields,
            "start_frame": start,
            "frames": 20,
            "source_in": 0,
            "source_out": 20,
            **changes,
        }
    )


def take(n: int, **changes: Any) -> Any:  # noqa: ANN401
    """The 97 frame take of shot s0n, at the master's size and rate."""
    fields = {"key": f"shot:s0{n}", "path": f"/work/s0{n}.mov", "width": WIDTH, "height": HEIGHT}
    return picture_file(**{**fields, **changes})


def three_shots(*inserts: Any, **plan: Any) -> ConformPlan:  # noqa: ANN401
    """s01 and s02 in scene sc1, then s03 in sc2, 20 frames each at 24 fps."""
    files = tuple(take(n) for n in (1, 2, 3))
    fields: dict[str, Any] = {
        "media": (*files, *([insert_file()] if inserts else [])),
        "segments": (
            segment("s01", "sc1", 0),
            segment("s02", "sc1", 20),
            segment("s03", "sc2", 40),
        ),
        "inserts": inserts,
        "project": project(width=WIDTH, height=HEIGHT),
    }
    return empty_plan(**{**fields, **plan})


Colour = tuple[int, int, int]


@dataclass
class Reels:
    """A master and its takes, flat colours by frame and file, served the way FfmpegFrames serves
    frames: a frame a file does not hold is not served."""

    colours: dict[str, dict[int, Colour]]
    asked: list[tuple[str, Shape, list[int]]] = field(default_factory=list)

    @contextmanager
    def frames(
        self, path: Path, shape: Shape, numbers: Iterable[int]
    ) -> Iterator[Iterator[tuple[int, Rgb]]]:
        wanted = sorted(set(numbers))
        self.asked.append((path.name, shape, wanted))
        reel = self.colours.get(path.name, {})
        yield iter([(number, flat(reel[number])) for number in wanted if number in reel])


def painted(takes: dict[str, Colour] | None = None, **shots: Colour) -> Reels:
    """Each shot of three_shots in one colour on the master, grey where none is given; each take
    shows what the master shows of it, ungraded, unless `takes` paints it otherwise."""
    starts = {"s01": 0, "s02": 20, "s03": 40}
    master = {
        frame: shots.get(shot, GREY)
        for shot, start in starts.items()
        for frame in range(start, start + 20)
    }
    own = takes or {}
    reels = {
        f"{shot}.mov": dict.fromkeys(range(97), own.get(shot, shots.get(shot, GREY)))
        for shot in starts
    }
    return Reels({"m.mov": master, **reels})


def judged(plan: ConformPlan, reels: Reels, *pairs: tuple[str, str]) -> list[QcFinding]:
    return CutColour(plan, reels, pairs)(MASTER, FACTS)


class TestMeasures:
    @pytest.mark.parametrize(
        ("one", "other", "expected"),
        [
            ((50.0, 2.6772, -79.7751), (50.0, 0.0, -82.7485), 2.0425),
            ((50.0, 0.0, 0.0), (50.0, -1.0, 2.0), 2.3669),
            ((50.0, 2.5, 0.0), (73.0, 25.0, -18.0), 27.1492),
            ((60.2574, -34.0099, 36.2677), (60.4626, -34.1751, 39.4387), 1.2644),
        ],
    )
    def test_delta_e2000_matches_the_published_pairs(
        self, one: tuple[float, ...], other: tuple[float, ...], expected: float
    ) -> None:
        assert delta_e2000(one, other) == pytest.approx(expected, abs=1e-4)
        assert delta_e2000(other, one) == pytest.approx(expected, abs=1e-4)

    def test_lab_of_white_black_and_red(self) -> None:
        picture = np.array([[[255, 255, 255], [0, 0, 0], [255, 0, 0]]], dtype=np.uint8)

        assert lab(picture) == pytest.approx(
            np.array([[100.0, 0.0, 0.0], [0.0, 0.0, 0.0], [53.24, 80.09, 67.20]]), abs=0.02
        )

    def test_saturation_of_grey_black_and_a_half_colour(self) -> None:
        picture = np.array([[[90, 90, 90], [0, 0, 0], [200, 100, 100]]], dtype=np.uint8)

        assert saturation(picture).tolist() == [[0.0, 0.0, 0.5]]

    def test_a_window_counts_every_pixel_of_every_frame(self) -> None:
        window = WindowColour()
        window.add(flat((200, 100, 100)))
        dark = flat(GREY)
        dark[:, : WIDTH // 2] = 0
        window.add(dark)

        stats = window.stats()

        assert (stats.frames, stats.luma_p5, stats.luma_p50, stats.luma_p95) == (2, 0, 100, 121)
        assert stats.saturation_p90 == 0.5
        assert stats.lab_spread[0] > 0

    def test_a_window_without_a_frame_has_no_colour(self) -> None:
        with pytest.raises(ValueError, match="a window without a frame has no colour"):
            WindowColour().stats()


class TestJoints:
    def test_only_the_cut_inside_a_scene_is_a_joint_with_half_a_second_each_side(self) -> None:
        found, notes = joints(PlannedPictures(three_shots()), [], window=12)

        assert notes == []
        assert [(j.kind, j.before.shot_id, j.after.shot_id) for j in found] == [
            ("cut", "s01", "s02")
        ]
        assert (found[0].before_frames, found[0].after_frames) == (
            tuple(range(8, 20)),
            tuple(range(20, 32)),
        )

    def test_a_continuity_joint_joins_shots_of_two_scenes_once(self) -> None:
        found, _ = joints(
            PlannedPictures(three_shots()), [("s02", "s03"), ("s01", "s02")], window=12
        )

        assert [(j.kind, j.before.shot_id, j.after.shot_id) for j in found] == [
            ("cut", "s01", "s02"),
            ("continuity", "s02", "s03"),
        ]

    def test_frames_an_insert_covers_or_a_dissolve_mixes_are_left_out(self) -> None:
        plan = three_shots(
            insert_placement(start_frame=18, frames=4, source_in=0, source_out=4),
            segments=(
                segment("s01", "sc1", 0),
                segment("s02", "sc1", 20, source_in=12, source_out=32, dissolve_in=4),
                segment("s03", "sc2", 40),
            ),
        )

        ((joint,), _) = joints(PlannedPictures(plan), [], window=12)

        assert (joint.before_frames, joint.after_frames) == (
            tuple(range(8, 18)),
            tuple(range(22, 32)),
        )

    def test_a_joint_to_a_shot_without_a_picture_is_noted(self) -> None:
        found, notes = joints(PlannedPictures(three_shots()), [("s09", "s03")], window=12)

        assert len(found) == 1
        assert [(n.code, n.message) for n in notes] == [
            (
                "cut_colour_not_judged",
                "shot s03 continues from shot s09, but shot s09 has no picture in the plan",
            )
        ]


AREA = Shape(WIDTH, HEIGHT, f"scale={WIDTH}:{HEIGHT}:flags=area")
UNGRADED = {"s01": GREY, "s02": GREY, "s03": GREY}


class TestGrades:
    def test_a_master_whose_grade_runs_on_has_no_finding_and_reads_each_take_once(self) -> None:
        reels = painted(s03=(20, 200, 40))
        # The joint's windows, and twelve frames spread over each shot of the scene for its CDL.
        spread = {start + n * 20 // 12 for start in (0, 20) for n in range(12)}

        assert judged(three_shots(), reels) == []
        assert reels.asked == [
            ("m.mov", AREA, sorted(set(range(8, 32)) | spread)),
            ("s01.mov", AREA, list(range(8, 20))),
            ("s02.mov", AREA, list(range(12))),
        ]

    def test_takes_that_differ_without_a_grade_get_a_proposal_and_no_jump(self) -> None:
        (cdl,) = judged(three_shots(), painted(s01=(120, 100, 100), s02=(100, 100, 120)))

        assert cdl.code == "cut_colour_cdl"
        assert "SetCDL slope 1.2000 1.0000 0.8333 on node 1 brings it toward s01" in cdl.message

    def test_a_cast_over_five_percent_against_the_takes_is_flagged(self) -> None:
        found = judged(three_shots(), painted(UNGRADED, s02=(110, 100, 90)))

        jump = next(finding for finding in found if finding.code == "cut_colour_jump")
        assert jump.message.startswith(
            "cut s01 to s02 at frame 20, scene sc1: the grade changes: R G B of the master over "
            "its take 1.000 1.000 1.000 before, 1.100 1.000 0.900 after, a cast of 10.0% (limit "
            "5%); median luma +0 to +"
        )

    def test_a_cast_of_five_percent_or_less_passes(self) -> None:
        found = judged(three_shots(), painted(UNGRADED, s02=(104, 100, 96)))

        assert [finding.code for finding in found] == []

    def test_a_luma_step_over_five_code_values_against_the_takes_is_flagged(self) -> None:
        jump, cdl = judged(three_shots(), painted(UNGRADED, s02=(106, 106, 106)))

        assert (jump.code, cdl.code) == ("cut_colour_jump", "cut_colour_cdl")
        assert (
            "a cast of 0.0% (limit 5%); median luma +0 to +6 code values over the take (+6, "
            in (jump.message)
        )
        assert "(ΔE2000 2.3 and luma P50 106 to 100)" in cdl.message

    def test_a_luma_step_of_five_code_values_or_less_passes(self) -> None:
        assert judged(three_shots(), painted(UNGRADED, s02=(105, 105, 105))) == []

    def test_a_continuity_joint_across_scenes_is_judged(self) -> None:
        found = judged(three_shots(), painted(UNGRADED, s03=(60, 50, 40)), ("s02", "s03"))

        assert [f.message.split(":")[0] for f in found] == ["joint s03 continues from s02"]

    def test_a_master_at_another_rate_judges_no_joint(self) -> None:
        reels = painted()

        found = CutColour(three_shots(), reels)(MASTER, replace(FACTS, fps=30.0))

        assert [f.message for f in found] == [
            "the master runs at 30 fps and the plan at 24: no joint judged"
        ]
        assert reels.asked == []


class TestATakeThatCannotTell:
    @pytest.mark.parametrize(
        ("changes", "why"),
        [
            ({"fps": "30/1"}, "its file runs at 30/1 fps on a 24 fps timeline"),
            ({"width": 32}, "the plan does not say how a take of another size is fitted"),
        ],
        ids=["another-rate", "another-size"],
    )
    def test_the_joint_is_noted_with_the_reason(self, changes: dict[str, Any], why: str) -> None:
        plan = three_shots(media=(take(1, **changes), take(2), take(3)))

        found = judged(plan, painted())

        assert [(f.code, f.message) for f in found] == [
            (
                "cut_colour_not_judged",
                f"cut s01 to s02 at frame 20, scene sc1: cannot tell the grade of shot s01: {why}",
            )
        ]

    def test_a_file_that_ends_before_the_frames_it_plans_is_noted(self) -> None:
        reels = painted()
        reels.colours["s01.mov"] = {frame: GREY for frame in range(5)}

        (note,) = judged(three_shots(), reels)

        assert note.message.endswith(
            "cannot tell the grade of shot s01: its file holds none of the frames the plan shows "
            "there"
        )

    def test_a_side_too_dark_for_a_gain_is_noted(self) -> None:
        (note,) = judged(three_shots(), painted(s01=(3, 3, 3), s02=(3, 3, 3)))

        assert note.message == (
            "cut s01 to s02 at frame 20, scene sc1: cannot tell the grade: a channel mean is "
            "under 0.02 of full scale"
        )


def write_manifest(folder: Path, shots: list[dict[str, Any]]) -> tuple[Path, str]:
    path = folder / "manifest.json"
    raw = json.dumps({"shots": shots}).encode()
    path.write_bytes(raw)
    return path, hashlib.sha256(raw).hexdigest()


class TestManifest:
    def test_the_continuity_of_the_plan_s_manifest_is_read(self, tmp_path: Path) -> None:
        shots = [{"shot_id": "s02"}, {"shot_id": "s03", "continuity_from": "s02"}]
        path, digest = write_manifest(tmp_path, shots)
        plan = three_shots(manifest=manifest_ref(path=str(path), sha256=digest))

        assert continuity_of(plan) == ([("s02", "s03")], [])

    def test_a_manifest_changed_since_the_plan_gives_no_joint_and_a_note(
        self, tmp_path: Path
    ) -> None:
        path, _ = write_manifest(tmp_path, [{"shot_id": "s03", "continuity_from": "s02"}])
        plan = three_shots(manifest=manifest_ref(path=str(path)))

        pairs, (note,) = continuity_of(plan)

        assert (pairs, note.code) == ([], "cut_colour_not_judged")
        assert note.message == (
            f"continuity joints are not judged: {path} changed since the plan was made"
        )

    def test_a_manifest_that_is_gone_gives_a_note_that_reaches_the_findings(
        self, tmp_path: Path
    ) -> None:
        plan = three_shots(manifest=manifest_ref(path=str(tmp_path / "gone.json")))
        written = tmp_path / "plan.json"
        written.write_text(plan.to_json(), encoding="utf-8")

        # A master at another rate is not read, so the loaded check needs no ffmpeg here.
        found = load_cut_colour(written)(MASTER, replace(FACTS, fps=30.0))

        assert [f.code for f in found] == ["cut_colour_not_judged", "cut_colour_not_judged"]
        assert found[0].message.startswith("continuity joints are not judged: the manifest ")
        assert "gone.json" in found[0].message


class TestConstruction:
    @pytest.mark.parametrize(
        ("plan", "reader", "says"),
        [
            ("plan", Reels({}), "the plan must be a ConformPlan"),
            (None, object(), "the reader must have frames"),
        ],
    )
    def test_a_check_takes_a_plan_and_a_reader(
        self, plan: object, reader: object, says: str
    ) -> None:
        with pytest.raises(ValueError, match=says):
            CutColour(plan or three_shots(), reader)  # type: ignore[arg-type]
