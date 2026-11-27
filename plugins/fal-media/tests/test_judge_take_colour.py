"""The colour a take keeps, measured over its frames: a face gone grey and a picture drained."""

from __future__ import annotations

from datetime import date

import numpy
import pytest
from fakes_faces import ReplayDetector, TableEmbedder
from falkit.face_frames import ColourFrame
from falkit.face_identity import IdentityRules
from falkit.face_models import FaceBox, FaceModels
from falkit.judge_colour import ColourCheck
from falkit.judge_take_colour import TakeColour
from falkit.metrics_file import Method

RULES = IdentityRules("test", date(2026, 11, 9), 0.4, 0.7, 0.9, 40, 0.5)
CHECK = ColourCheck("test", "chosen for the test", date(2026, 11, 9), 0.5, 1.0)
POINTS = ((20.0, 24.0), (44.0, 24.0), (32.0, 34.0), (22.0, 46.0), (42.0, 46.0))
BOX = FaceBox(8.0, 8.0, 48.0, 48.0, POINTS, 0.9)
REFERENCE_SIZE, FACE_SIZE, NO_FACE_SIZE = (64, 64), (64, 65), (64, 66)
RED, GREY, PALE = (30, 30, 200), (100, 100, 100), (60, 60, 170)


def frame(size: tuple[int, int], colour: tuple[int, int, int], seconds: float = 0.0) -> ColourFrame:
    width, height = size
    return ColourFrame(seconds, width, height, bytes(colour) * (width * height))


def with_face(colour: tuple[int, int, int], seconds: float) -> ColourFrame:
    """A red picture whose inner face, the part BOX's points bound, is of the given colour."""
    width, height = FACE_SIZE
    pixels = bytearray(bytes(RED) * (width * height))
    for row in range(24, 46):
        pixels[(row * width + 20) * 3 : (row * width + 44) * 3] = bytes(colour) * 24
    return ColourFrame(seconds, width, height, bytes(pixels))


def measure() -> TakeColour:
    boxes = {REFERENCE_SIZE: (BOX,), FACE_SIZE: (BOX,), NO_FACE_SIZE: ()}
    models = FaceModels(
        ReplayDetector(boxes), TableEmbedder({BOX: "mara"}, {}), (Method("t", "1"),)
    )
    return TakeColour(models, RULES, CHECK, numpy)


MARA = {"Mara": [("R2", frame(REFERENCE_SIZE, RED))]}


class TestTheSaturationOfAFrame:
    def test_grey_is_zero_and_a_pure_colour_is_one(self) -> None:
        assert measure().saturation(frame((8, 8), GREY)) == 0
        assert measure().saturation(frame((8, 8), (0, 0, 255))) == 1

    def test_only_the_region_is_read(self) -> None:
        from falkit.judge_colour import Region

        half = frame((8, 8), GREY)
        coloured = bytearray(half.pixels)
        for row in range(8):
            coloured[row * 24 + 12 : row * 24 + 24] = bytes(RED) * 4
        both = ColourFrame(0.0, 8, 8, bytes(coloured))

        assert measure().saturation(both, Region(0.0, 0.0, 0.5, 1.0)) == 0
        assert measure().saturation(both, Region(0.5, 0.0, 0.5, 1.0)) > 0.8


class TestAFaceThatLostItsColour:
    def test_it_is_named_with_its_reference_and_the_lowest_second(self) -> None:
        take = [with_face(RED, 0.0), with_face(GREY, 0.5), with_face(RED, 1.0)]

        assert measure().lines(take, MARA) == [
            "measured colour: the face of Mara holds 0 percent of the colour of their face in R2 "
            "at 0.5 s, the lowest of 3 frames"
        ]

    def test_a_face_that_keeps_its_colour_gives_no_line(self) -> None:
        take = [with_face(RED, 0.0), with_face(PALE, 0.5)]

        assert measure().lines(take, MARA) == []

    def test_a_grey_reference_has_no_colour_to_lose(self) -> None:
        take = [with_face(GREY, 0.0), with_face(GREY, 0.5)]

        assert measure().lines(take, {"Mara": [("R2", frame(REFERENCE_SIZE, GREY))]}) == []

    def test_a_person_with_no_face_in_the_take_gives_no_line(self) -> None:
        take = [frame(NO_FACE_SIZE, RED, 0.0), frame(NO_FACE_SIZE, RED, 0.5)]

        assert measure().lines(take, MARA) == []


class TestAPictureThatDrained:
    def test_it_is_named_at_its_lowest_second(self) -> None:
        take = [frame(NO_FACE_SIZE, RED, 0.0), frame(NO_FACE_SIZE, PALE, 0.5)]
        take += [frame(NO_FACE_SIZE, GREY, 1.0)]

        assert measure().lines(take, {}) == [
            "measured colour: the whole picture holds 0 percent of the colour of the first frame "
            "at 1 s, the lowest of 3 frames"
        ]

    @pytest.mark.parametrize("colour", [RED, PALE])
    def test_a_picture_that_keeps_its_colour_gives_no_line(
        self, colour: tuple[int, int, int]
    ) -> None:
        take = [frame(NO_FACE_SIZE, RED, 0.0), frame(NO_FACE_SIZE, colour, 0.5)]

        assert measure().lines(take, {}) == []

    def test_a_take_that_starts_grey_has_no_colour_to_lose(self) -> None:
        take = [frame(NO_FACE_SIZE, GREY, 0.0), frame(NO_FACE_SIZE, GREY, 0.5)]

        assert measure().lines(take, {}) == []

    def test_one_frame_gives_nothing_to_compare(self) -> None:
        assert measure().lines([frame(NO_FACE_SIZE, GREY)], {}) == []


class TestWithoutFaceModels:
    def test_the_whole_picture_is_still_measured(self) -> None:
        take = [frame(NO_FACE_SIZE, RED, 0.0), frame(NO_FACE_SIZE, GREY, 0.5)]

        [line] = TakeColour(None, RULES, CHECK, numpy).lines(take, {})

        assert line.startswith("measured colour: the whole picture holds 0 percent")

    def test_faces_cannot_be_measured_without_them(self) -> None:
        with pytest.raises(ValueError, match="face models"):
            TakeColour(None, RULES, CHECK, numpy).lines([frame(NO_FACE_SIZE, RED)], MARA)
