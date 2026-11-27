"""The skin of a face in a*/b*: the colour conversion, the patch it reads, and its drift."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from fal_fetch_docs import requires_ffmpeg
from falkit.face_frames import CHANNELS, ColourFrame, face_frames
from falkit.face_models import FaceBox
from falkit.face_skin import Skin, face_skin, lab_of, skin_entry
from falkit.fetch_process import SubprocessRunner

WIDTH, HEIGHT = 160, 120
EYES_AT = 40
POINTS = ((60.0, 40.0), (100.0, 40.0), (80.0, 60.0), (65.0, 85.0), (95.0, 85.0))
FACE = FaceBox(40.0, 20.0, 80.0, 90.0, POINTS, 0.9)
SKIN_BGR = (140, 172, 224)
BLACK = (0, 0, 0)


def frame(rows: list[tuple[int, int, int]], seconds: float = 0.0) -> ColourFrame:
    """A frame whose every row is one colour, given top to bottom."""
    pixels = b"".join(bytes(colour) * WIDTH for colour in rows)
    return ColourFrame(seconds, WIDTH, HEIGHT, pixels)


def solid(colour: tuple[int, int, int] = SKIN_BGR) -> ColourFrame:
    return frame([colour] * HEIGHT)


def skin_of(colour: tuple[int, int, int]) -> Skin:
    _, a, b = lab_of(*colour)
    return Skin(a, b)


class TestTheColourConversion:
    @pytest.mark.parametrize(
        ("bgr", "lab"),
        [
            ((255, 255, 255), (100.0, 0.0, 0.0)),
            ((128, 128, 128), (53.585, 0.0, 0.0)),
            # sRGB red under D65, as the CIE formulas give it.
            ((0, 0, 255), (53.241, 80.092, 67.203)),
            ((255, 0, 0), (32.297, 79.188, -107.86)),
        ],
    )
    def test_known_colours(
        self, bgr: tuple[int, int, int], lab: tuple[float, float, float]
    ) -> None:
        assert lab_of(*bgr) == pytest.approx(lab, abs=0.01)

    def test_a_dark_grey_takes_the_linear_part_of_both_curves(self) -> None:
        light, a, b = lab_of(3, 3, 3)

        assert light == pytest.approx(0.821, abs=0.01)
        assert (a, b) == pytest.approx((0.0, 0.0), abs=1e-5)


class TestThePatch:
    def test_a_face_of_one_colour_reads_as_that_colour(self) -> None:
        assert face_skin(solid(), FACE) == skin_of(SKIN_BGR)

    def test_the_patch_lies_below_the_eyes_and_above_the_lips(self) -> None:
        # Only the rows from 30 to 90 percent of the way down to the mouth line hold skin.
        top, bottom = EYES_AT + 13, EYES_AT + 41
        rows = [BLACK] * top + [SKIN_BGR] * (bottom - top) + [BLACK] * (HEIGHT - bottom)

        assert face_skin(frame(rows), FACE) == skin_of(SKIN_BGR)

    def test_the_rows_at_the_eyes_are_not_read(self) -> None:
        rows = [SKIN_BGR] * (EYES_AT + 13) + [BLACK] * (HEIGHT - EYES_AT - 13)

        assert face_skin(frame(rows), FACE) == skin_of(BLACK)

    def test_a_face_mostly_outside_the_frame_has_no_reading(self) -> None:
        shifted = tuple((x + 110.0, y) for x, y in POINTS)
        outside = FaceBox(150.0, 20.0, 80.0, 90.0, shifted, 0.9)

        assert face_skin(solid(), outside) is None


class TestTheEntry:
    def test_a_still_has_its_colour_and_no_drift(self) -> None:
        assert skin_entry([(0.0, Skin(18.04, 14.46))], []) == {"a": 18.0, "b": 14.5}

    def test_drift_is_the_farthest_sample_from_the_first_seconds_faces(self) -> None:
        found = [(0.0, Skin(18, 14)), (0.5, Skin(18, 14)), (3.0, Skin(21, 18))]

        assert skin_entry(found, []) == {"a": 18.0, "b": 14.0, "drift": 5.0}

    def test_the_sheet_drift_is_the_distance_from_the_sheet_crops(self) -> None:
        sheet = [Skin(10, 10), Skin(15, 10), Skin(30, 30)]

        assert skin_entry([(0.0, Skin(18, 14))], sheet) == {
            "a": 18.0,
            "b": 14.0,
            "sheet_drift": 5.0,
        }

    def test_no_sample_no_entry(self) -> None:
        assert skin_entry([], [Skin(1, 1)]) is None


@requires_ffmpeg
class TestAHueTurnInATake:
    @pytest.fixture(scope="class")
    def turned(self, tmp_path_factory: pytest.TempPathFactory) -> Path:
        """Five seconds of one skin colour whose hue turns a quarter round at 3 s."""
        path = tmp_path_factory.mktemp("skin") / "turn.mkv"
        colour = f"color=c=0xE0AC8C:s={WIDTH}x{HEIGHT}:d=5:r=10"
        command = ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", colour]
        command += ["-vf", "hue=H='if(gte(t,3),PI/2,0)'", "-c:v", "ffv1", str(path)]
        subprocess.run(command, check=True, stdin=subprocess.DEVNULL, timeout=60)
        return path

    def test_the_turn_shows_as_drift_from_3_s_on(self, turned: Path) -> None:
        found = []
        for decoded in face_frames(turned, SubprocessRunner()):
            assert len(decoded.pixels) == decoded.width * decoded.height * CHANNELS
            skin = face_skin(decoded, FACE)
            assert skin is not None
            found.append((decoded.seconds, skin))
        first = found[0][1]

        moved = [seconds for seconds, skin in found if skin.distance(first) > 1]
        entry = skin_entry(found, [])

        assert moved == [3.0, 3.5, 4.0, 4.5]
        assert entry is not None
        drift = entry["drift"]
        assert isinstance(drift, float)
        assert drift > 10
