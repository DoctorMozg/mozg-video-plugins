"""The motion of each bound window: the measure, the near-static value it is held to, and the
ffmpeg reading of clips made in the test."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from cut_docs import cut, lavfi_clip, shot
from data_hygiene import PERSONAL
from dramakit.cut_manifest import Window
from dramakit.cut_motion import (
    GREY_HEIGHT,
    GREY_WIDTH,
    MotionData,
    ffmpeg_grey,
    load_motion_data,
    mean_difference,
    measure_cut,
    parse_motion_data,
)
from dramakit.errors import DataFileError

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")

PIXELS = GREY_WIDTH * GREY_HEIGHT
DATA = MotionData(0.4, "grey levels", ())


def frame(level: int) -> bytes:
    return bytes([level]) * PIXELS


class TestTheMeasure:
    def test_the_mean_difference_of_neighbouring_frames(self) -> None:
        assert mean_difference([frame(10), frame(20), frame(20)]) == pytest.approx(5.0)

    def test_fewer_than_two_frames_have_no_value(self) -> None:
        assert mean_difference([frame(10)]) is None
        assert mean_difference([]) is None

    def test_each_placed_shot_is_read_in_its_window_and_held_to_the_value(self) -> None:
        asked: list[tuple[str, Window]] = []
        levels = {"s01.mp4": [frame(0), frame(0)], "s03.mp4": [frame(0), frame(9)]}

        def read(source: Path, window: Window) -> list[bytes]:
            asked.append((source.name, window))
            return levels[source.name]

        bound = cut(
            shot("s01", 1, window=Window(1.0, 3.0)),
            shot("s02", 2, status="missing", file=None),
            shot("s03", 3),
        )
        found = measure_cut(bound, DATA, read)
        assert asked == [("s01.mp4", Window(1.0, 3.0)), ("s03.mp4", Window(0.0, 2.0))]
        assert [(m.shot_id, m.value, m.near_static) for m in found] == [
            ("s01", 0.0, True),
            ("s03", 9.0, False),
        ]

    def test_an_unmeasured_window_is_not_called_near_static(self) -> None:
        found = measure_cut(cut(shot("s01", 1)), DATA, lambda source, window: [frame(0)])
        assert (found[0].value, found[0].near_static) == (None, False)


class TestTheShippedValue:
    def test_the_row_loads_with_its_evidence(self) -> None:
        data = load_motion_data()
        assert data.near_static == 0.4
        (entry,) = data.evidence
        assert entry.n == 139
        assert entry.verified_on is None
        assert entry.note is not None
        assert "UNTESTED" in entry.note
        texts = [data.unit, entry.source, entry.population, entry.note]
        assert [text for text in texts if PERSONAL.search(text)] == []

    def test_a_value_of_zero_and_no_evidence_are_both_named(self) -> None:
        raw = {"motion": {"near_static": 0, "unit": "grey levels", "evidence": []}}
        with pytest.raises(DataFileError) as caught:
            parse_motion_data(raw, "cut.json")
        assert "near_static must be above 0" in str(caught.value)
        assert "names no source" in str(caught.value)

    def test_a_file_that_is_no_json_is_refused(self, tmp_path: Path) -> None:
        path = tmp_path / "cut.json"
        path.write_text(json.dumps({"motion": []}), encoding="utf-8")
        with pytest.raises(DataFileError, match="motion must be an object"):
            load_motion_data(path)


@needs_ffmpeg
class TestOnAClip:
    def test_a_still_clip_reads_near_static(self, tmp_path: Path) -> None:
        clip = lavfi_clip(tmp_path / "still.mp4", "color=c=gray")
        frames = ffmpeg_grey(clip, Window(0.0, 1.0))
        assert len(frames) == 6
        value = mean_difference(frames)
        assert value is not None
        assert value < load_motion_data().near_static

    def test_a_moving_test_pattern_does_not(self, tmp_path: Path) -> None:
        clip = lavfi_clip(tmp_path / "moving.mp4")
        value = mean_difference(ffmpeg_grey(clip, Window(0.0, 1.0)))
        assert value is not None
        assert value > 10 * load_motion_data().near_static

    def test_only_the_window_is_read(self, tmp_path: Path) -> None:
        clip = lavfi_clip(tmp_path / "moving.mp4", seconds=2.0)
        assert len(ffmpeg_grey(clip, Window(1.5, 2.0))) == 3
