"""The cuts of a master against its conform plan, on synthetic pictures: slips, black and held
sides, the still takes that cannot tell, and what the plan's layers and rates leave out."""

from __future__ import annotations

import subprocess
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from conform_model_docs import empty_plan, insert_placement, picture_file, project, shot_segment
from dvrkit.conform_model import ConformPlan
from dvrkit.conform_values import Fit, MediaFile
from dvrkit.cut_frames import (
    SLIP_REACH,
    STILL_DB,
    UNGRADED_DB,
    CutFrames,
    analysis_size,
    load_cut_frames,
    psnr,
    take_shape,
)
from dvrkit.master_frames import FfmpegFrames, Rgb, Shape
from dvrkit.probe_rules import QcFinding
from media_files import requires_ffmpeg
from render_docs import good_master, timeline_facts

WIDTH, HEIGHT = 64, 36
FACTS = replace(good_master(timeline_facts()), width=WIDTH, height=HEIGHT, fps=24.0)
MASTER = Path("/renders/m.mov")
TAKE_FRAMES = 30
GAP = {
    "kind": "gap",
    "media_key": None,
    "source_in": None,
    "source_out": None,
    "reason": "status_missing",
    "wanted_fallback": "hold",
}


def take(seed: int) -> list[Rgb]:
    """Frames of noise, each its own: two different frames score under 10 dB."""
    noise = np.random.default_rng(seed)
    return [noise.integers(0, 256, (HEIGHT, WIDTH, 3), dtype=np.uint8) for _ in range(TAKE_FRAMES)]


def media(name: str, **changes: Any) -> MediaFile:  # noqa: ANN401
    fields = {"key": f"shot:{name}", "path": f"/work/media/{name}.mov", "frames": TAKE_FRAMES}
    return picture_file(**{**fields, "width": WIDTH, "height": HEIGHT, **changes})


def two_shots(*inserts: Any, second: dict[str, Any] | None = None, **plan: Any) -> ConformPlan:  # noqa: ANN401
    """s01 for frames 0-9 from its frame 0, s02 for frames 10-19 from its frame 5."""
    segments = (
        shot_segment(frames=10, source_out=10),
        shot_segment(
            **{
                "shot_id": "s02",
                "media_key": "shot:s02",
                "start_frame": 10,
                "frames": 10,
                "source_in": 5,
                "source_out": 15,
                **(second or {}),
            }
        ),
    )
    files = (media("s01"), media("s02"), *([media("i01")] if inserts else []))
    fields: dict[str, Any] = {
        "media": files,
        "segments": segments,
        "inserts": inserts,
        "project": project(width=WIDTH, height=HEIGHT),
    }
    return empty_plan(**{**fields, **plan})


@dataclass
class Pictures:
    """Takes and a master as arrays, served the way FfmpegFrames serves frames."""

    takes: dict[str, list[Rgb]]
    master: dict[int, Rgb] = field(default_factory=dict)
    asked: list[tuple[str, Shape, list[int]]] = field(default_factory=list)

    @contextmanager
    def frames(
        self, path: Path, shape: Shape, numbers: Iterable[int]
    ) -> Iterator[Iterator[tuple[int, Rgb]]]:
        wanted = sorted(set(numbers))
        self.asked.append((path.name, shape, wanted))
        source = self.master if path == MASTER else dict(enumerate(self.takes[path.stem]))
        yield iter([(number, source[number]) for number in wanted])

    def play(self, plan: ConformPlan, shift: dict[str, int]) -> None:
        """The master as the plan lays it: the top layer's planned frame, black in a gap; a
        shot in `shift` shows its frames that many later."""
        on_top = sorted(plan.inserts, key=lambda insert: -insert.track)
        for frame in range(plan.length):
            layer = next((i for i in on_top if i.start_frame <= frame < i.end_frame), None) or next(
                s for s in plan.segments if s.start_frame <= frame < s.end_frame
            )
            if layer.media_key is None or layer.source_in is None:
                self.master[frame] = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
                continue
            name = layer.media_key.removeprefix("shot:")
            planned = layer.source_in + frame - layer.start_frame
            self.master[frame] = self.takes[name][planned + shift.get(name, 0)]


def world(plan: ConformPlan, shift: dict[str, int] | None = None, **takes: list[Rgb]) -> Pictures:
    pictures = Pictures({"s01": take(1), "s02": take(2), "i01": take(3), **takes})
    pictures.play(plan, shift or {})
    return pictures


def judged(plan: ConformPlan, pictures: Pictures, no_grade: bool = False) -> list[QcFinding]:
    return CutFrames(plan, pictures, no_grade)(MASTER, FACTS)


def codes(findings: list[QcFinding]) -> list[str]:
    return [finding.code for finding in findings]


def nudged(picture: Rgb, share: float, step: int = 4) -> Rgb:
    """The picture with the first `share` of its values raised by `step`, at most to 255."""
    flat = picture.astype(np.int16).reshape(-1)
    flat[: round(flat.size * share)] += step
    return np.clip(flat, 0, 255).astype(np.uint8).reshape(picture.shape)


def still_around(frames: list[Rgb], planned: int, share: float) -> list[Rgb]:
    """A take whose planned frame and its neighbours differ only by `nudged`."""
    still = list(frames)
    still[planned - 1] = nudged(frames[planned], share)
    still[planned + 1] = nudged(frames[planned], share)
    return still


class TestAMasterThatPlaysThePlan:
    def test_has_no_finding_and_reads_each_file_once(self) -> None:
        plan = two_shots()
        pictures = world(plan)

        assert judged(plan, pictures) == []
        # Each take is read SLIP_REACH frames either side of its planned frame, within the file.
        assert [(name, numbers) for name, _, numbers in pictures.asked] == [
            ("m.mov", [8, 9, 10, 11]),
            ("s01.mov", list(range(22))),
            ("s02.mov", list(range(18))),
        ]

    def test_master_and_takes_are_compared_at_the_master_size_scaled_by_area(self) -> None:
        plan = two_shots()
        pictures = world(plan)

        judged(plan, pictures)

        assert {shape for _, shape, _ in pictures.asked} == {
            Shape(WIDTH, HEIGHT, f"scale={WIDTH}:{HEIGHT}:flags=area")
        }


class TestSlips:
    def test_a_one_frame_slip_into_the_next_shot_is_found(self) -> None:
        plan = two_shots()
        pictures = world(plan, shift={"s02": 1})

        (finding,) = judged(plan, pictures)

        assert (finding.level, finding.code) == ("warn", "cut_off_by_frames")
        assert finding.message.startswith(
            "the first frame of shot s02 (master frame 10) shows frame 6 of s02.mov where the "
            "plan has 5 (inf dB against "
        )
        assert finding.message.endswith("): it is +1 frame off")

    def test_a_shot_a_frame_behind_is_found_on_its_last_frame(self) -> None:
        plan = two_shots()
        pictures = world(plan, shift={"s01": -1})

        assert [f.message.split(" shows")[0] for f in judged(plan, pictures)] == [
            "the last frame of shot s01 (master frame 9)"
        ]
        assert judged(plan, pictures)[0].message.endswith("it is -1 frame off")

    def test_a_take_still_at_the_line_cannot_tell_and_one_just_under_is_judged(self) -> None:
        plan = two_shots()
        frames = take(2)
        at_line = world(plan, shift={"s02": 1}, s02=still_around(frames, 5, share=0.1))
        under = world(plan, shift={"s02": 1}, s02=still_around(frames, 5, share=0.11))

        assert STILL_DB <= psnr(at_line.takes["s02"][5], at_line.takes["s02"][6]) < 46.2
        assert STILL_DB - 0.5 < psnr(under.takes["s02"][5], under.takes["s02"][6]) < STILL_DB
        (cannot,) = judged(plan, at_line)
        assert cannot.code == "cut_not_judged"
        assert cannot.message == (
            "the first frame of shot s02 (master frame 10): cannot tell a slip or a hold: the take "
            "moves too little: its frame 5 scores 46.2 dB against a neighbour, at or above 46 dB"
        )
        assert codes(judged(plan, under)) == ["cut_off_by_frames"]

    def test_a_planned_frame_at_the_start_of_its_file_is_judged_on_one_neighbour(self) -> None:
        plan = two_shots(second={"source_in": 0, "source_out": 10})
        pictures = world(plan, shift={"s02": 1})

        assert codes(judged(plan, pictures)) == ["cut_off_by_frames"]
        assert pictures.asked[2][2] == list(range(SLIP_REACH + 1))

    def test_a_five_frame_slip_is_found_as_five(self) -> None:
        plan = two_shots()
        pictures = world(plan, shift={"s02": 5})

        (finding,) = judged(plan, pictures)

        assert finding.code == "cut_off_by_frames"
        assert finding.message.startswith(
            "the first frame of shot s02 (master frame 10) shows frame 10 of s02.mov where the "
            "plan has 5 (inf dB against "
        )
        assert finding.message.endswith("): it is +5 frames off")

    def test_a_slip_past_the_reach_names_no_frame_and_the_best_score(self) -> None:
        plan = two_shots()
        pictures = world(plan, shift={"s02": SLIP_REACH + 1})

        (finding,) = judged(plan, pictures)

        assert finding.code == "cut_not_judged"
        assert finding.message.startswith(
            "the first frame of shot s02 (master frame 10): cannot tell a slip: no frame within "
            f"±{SLIP_REACH} of frame 5 of s02.mov scores the {UNGRADED_DB:g} dB of a match (best "
            "frame "
        )
        assert "frames off" not in finding.message


class TestBlackAndHeld:
    def test_a_black_side_is_named_and_not_compared_further(self) -> None:
        plan = two_shots()
        pictures = world(plan)
        pictures.master[10] = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)

        (finding,) = judged(plan, pictures)

        assert finding.code == "cut_black"
        assert finding.message.startswith(
            "the first frame of shot s02 (master frame 10) is black in the master (luma 0.0 of "
            "255) where frame 5 of s02.mov is not ("
        )

    def test_a_side_that_holds_where_its_take_moves_is_frozen(self) -> None:
        plan = two_shots()
        pictures = world(plan)
        pictures.master[11] = pictures.master[10]

        (finding,) = judged(plan, pictures)

        assert finding.code == "cut_frozen"
        assert finding.message.startswith(
            "the first frame of shot s02 (master frame 10) holds still in the master (inf dB to "
            "the frame next to it) where frames of s02.mov move ("
        )

    def test_a_one_frame_shot_has_no_frame_to_hold_with(self) -> None:
        plan = two_shots(second={"frames": 1, "source_out": 6})
        pictures = world(plan)

        assert judged(plan, pictures) == []
        assert pictures.asked[0][2] == [8, 9, 10]


class TestNoGrade:
    def test_a_graded_master_is_a_colour_change_only_where_no_grade_is_intended(self) -> None:
        plan = two_shots()
        pictures = world(plan)
        for frame, picture in pictures.master.items():
            pictures.master[frame] = (picture // 2 + 64).astype(np.uint8)

        assert judged(plan, pictures) == []
        found = judged(plan, pictures, no_grade=True)
        assert codes(found) == ["cut_colour_changed", "cut_colour_changed"]
        assert found[0].message.startswith("the last frame of shot s01 (master frame 9) scores ")
        assert found[0].message.endswith(
            " dB against s01.mov, under 35 dB, though no grade is intended"
        )


class TestLayers:
    def test_a_dissolve_hides_its_cut(self) -> None:
        plan = two_shots(second={"dissolve_in": 4})
        pictures = world(plan, shift={"s02": 1})

        assert (judged(plan, pictures), pictures.asked) == ([], [])

    def test_a_gap_has_no_planned_frame_to_compare(self) -> None:
        plan = two_shots(second=GAP)
        pictures = world(plan)

        assert (judged(plan, pictures), pictures.asked) == ([], [])

    def test_an_insert_is_judged_where_it_starts_and_ends(self) -> None:
        over = insert_placement(start_frame=4, frames=3, source_in=2, source_out=5)
        plan = two_shots(over)
        pictures = world(plan, shift={"i01": 1})

        found = judged(plan, pictures)

        assert [f.message.split(" where")[0] for f in found] == [
            "the first frame of insert i01 on V2 (master frame 4) shows frame 3 of i01.mov",
            "the last frame of insert i01 on V2 (master frame 6) shows frame 5 of i01.mov",
        ]
        assert [numbers for name, _, numbers in pictures.asked if name == "i01.mov"] == [
            list(range(4 + SLIP_REACH + 1))
        ]

    def test_an_insert_over_the_cut_hides_it_and_its_own_edges_count(self) -> None:
        over = insert_placement(start_frame=8, frames=4, source_in=0, source_out=4)
        plan = two_shots(over)
        pictures = world(plan)
        pictures.master[10] = pictures.takes["s02"][6]

        assert judged(plan, pictures) == []
        assert pictures.asked[0][2] == [6, 7, 8, 9, 10, 11, 12, 13]


class TestCannotTell:
    def test_a_master_at_another_rate_judges_no_cut(self) -> None:
        plan = two_shots()
        pictures = world(plan)

        found = CutFrames(plan, pictures)(MASTER, replace(FACTS, fps=25.0))

        assert [(f.code, f.message) for f in found] == [
            ("cut_not_judged", "the master runs at 25 fps and the plan at 24, so no cut is judged")
        ]
        assert pictures.asked == []

    def test_a_take_at_another_rate_cannot_tell_and_is_not_read(self) -> None:
        plan = two_shots(media=(media("s01"), media("s02", fps="25/1")))
        pictures = world(plan)

        found = judged(plan, pictures)

        assert [(f.code, f.message) for f in found] == [
            (
                "cut_not_judged",
                "the first frame of shot s02 (master frame 10): cannot tell: its file runs at "
                "25/1 fps on a 24 fps timeline",
            )
        ]
        assert [name for name, _, _ in pictures.asked] == ["m.mov", "s01.mov"]

    def test_a_take_of_another_size_without_a_fit_cannot_tell(self) -> None:
        plan = two_shots(media=(media("s01"), media("s02", width=WIDTH * 2, height=HEIGHT * 2)))

        (finding,) = judged(plan, world(plan))

        assert finding.message.endswith(
            "cannot tell: the plan does not say how a take of another size is fitted"
        )


class TestShapes:
    @pytest.mark.parametrize(
        ("fit", "filters"),
        [
            (
                "fill",
                "scale=540:960:force_original_aspect_ratio=increase:flags=area,crop=540:960",
            ),
            (
                "fit",
                "scale=540:960:force_original_aspect_ratio=decrease:flags=area,"
                "pad=540:960:(ow-iw)/2:(oh-ih)/2:black",
            ),
            ("crop", "crop=1080:1080,pad=1080:1920:0:420:black,scale=540:960:flags=area"),
        ],
    )
    def test_a_take_of_another_size_is_laid_as_the_plan_fits_it(
        self,
        fit: Fit,
        filters: str,
    ) -> None:
        square = media("s01", width=1440, height=1080)

        assert take_shape(square, (1080, 1920), fit) == Shape(540, 960, filters)

    def test_a_take_can_be_read_at_a_smaller_long_side(self) -> None:
        wide = media("s01", width=1928, height=1076)

        assert take_shape(wide, (1920, 1080), "fill", 480) == Shape(
            480,
            270,
            "scale=480:270:force_original_aspect_ratio=increase:flags=area,crop=480:270",
        )

    def test_the_long_side_is_brought_to_960_and_never_up(self) -> None:
        assert (analysis_size(1080, 1920), analysis_size(1920, 1080)) == ((540, 960), (960, 540))
        assert analysis_size(WIDTH, HEIGHT) == (WIDTH, HEIGHT)

    @requires_ffmpeg
    @pytest.mark.parametrize("fit", ["fill", "fit", "crop"])
    def test_ffmpeg_takes_each_fit_as_written(self, tmp_path: Path, fit: Fit) -> None:
        clip = tmp_path / "wide.mkv"
        source = ["-f", "lavfi", "-i", "testsrc2=size=96x54:rate=24:duration=0.25"]
        subprocess.run(
            ["ffmpeg", "-v", "error", *source, "-c:v", "ffv1", str(clip)], check=True, timeout=60
        )
        shape = take_shape(media("s01", width=96, height=54), (36, 64), fit)
        assert isinstance(shape, Shape)

        with FfmpegFrames().frames(clip, shape, [2]) as frames:
            ((_, picture),) = list(frames)

        assert picture.shape == (64, 36, 3)


class TestConstruction:
    def test_pictures_of_two_sizes_are_not_compared(self) -> None:
        with pytest.raises(ValueError, match=r"cannot compare pictures of \(2, 2, 3\) and"):
            psnr(np.zeros((2, 2, 3), np.uint8), np.zeros((2, 3, 3), np.uint8))

    @pytest.mark.parametrize(
        ("plan", "reader", "no_grade", "says"),
        [
            ("plan", Pictures({}), False, "the plan must be a ConformPlan"),
            (None, object(), False, "the reader must have frames"),
            (None, Pictures({}), "yes", "no_grade must be true or false"),
        ],
    )
    def test_a_check_takes_a_plan_a_reader_and_a_flag(
        self, plan: object, reader: object, no_grade: object, says: str
    ) -> None:
        with pytest.raises(ValueError, match=says):
            CutFrames(plan or two_shots(), reader, no_grade)  # type: ignore[arg-type]

    def test_the_loader_reads_the_plan_before_anything_renders(self, tmp_path: Path) -> None:
        written = tmp_path / "plan.json"
        written.write_text(two_shots().to_json(), encoding="utf-8")

        assert isinstance(load_cut_frames(written, no_grade=True), CutFrames)
        with pytest.raises(Exception, match=r"gone\.json"):
            load_cut_frames(tmp_path / "gone.json", no_grade=False)
