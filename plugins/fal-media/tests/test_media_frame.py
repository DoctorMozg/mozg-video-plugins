"""The frame a take opens on: the one shown at a second of another take, refused past its end or
in black, and cut from a real video as a PNG."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from fal_cut_docs import fetched
from fal_cut_docs import folder as folder  # the fixture
from fal_fetch_docs import requires_ffmpeg
from falkit.config import SHA_SHOWN
from falkit.fetch_probe import inspect_file
from falkit.fetch_process import SubprocessRunner
from falkit.judge_raster import Frame, Raster, decode_raster
from falkit.media_cut import MediaCutter
from falkit.media_frame import (
    FrameAsked,
    FramePicker,
    FrameRefused,
    PickedFrame,
    frame_args,
    pick_frame,
)
from falkit.media_kinds import PICTURE, kind_of
from falkit.upload_records import FrameOrigin

RATE = 24
BLACK = 6.0
BRIGHT = 100
DARK = 2
RUNNER = SubprocessRunner()
# 48 frames at 24 fps whose grey climbs by 4 a frame, black from frame 42 on.
CLIP_FILTER = "color=c=gray:s=64x36:r=24:d=2,geq=lum=if(gte(N\\,42)\\,2\\,40+N*4):cb=128:cr=128"
# Frame 41 is the last bright one of the clip: 41 / 24 s, as a plan writes it.
LAST_BRIGHT = "1.708"


def raster_of(*levels: int | tuple[int, ...]) -> Raster:
    """Frames at 24 fps of 2x2 pixels: a level for all four, or the four levels one by one."""
    frames = []
    for number, level in enumerate(levels):
        pixels = bytes(level) if isinstance(level, tuple) else bytes([level] * 4)
        frames.append(Frame(number + 1, round(number / RATE, 6), pixels))
    return Raster(tuple(frames))


def asked(seconds: float, request: str = "s01") -> FrameAsked:
    return FrameAsked(request, seconds)


def refusal(raster: Raster, seconds: float) -> FrameRefused:
    with pytest.raises(FrameRefused) as caught:
        pick_frame(raster, asked(seconds), BLACK)
    return caught.value


def outcome(raster: Raster, seconds: float) -> PickedFrame | FrameRefused:
    try:
        return pick_frame(raster, asked(seconds), BLACK)
    except FrameRefused as refused:
        return refused


BRIGHT_CLIP = raster_of(*[BRIGHT] * 48)
# Bright for 40 frames, then black: the end an H3 clip can have.
FADING = raster_of(*[BRIGHT] * 40, *[DARK] * 8)


class TestTheFrameShownAtASecond:
    @pytest.mark.parametrize(
        ("seconds", "index"),
        [(0, 0), (0.04, 0), (0.042, 1), (1, 24), (1.02, 24), (1.957, 46), (1.958, 47), (2, 47)],
        ids=[
            "the first frame",
            "before the second frame",
            "the second frame written to the millisecond",
            "a whole second",
            "between two frames",
            "a hair before the last",
            "the last frame written to the millisecond",
            "the end of the video",
        ],
    )
    def test_it_is_the_last_frame_shown_at_or_before_it(self, seconds: float, index: int) -> None:
        picked = pick_frame(BRIGHT_CLIP, asked(seconds), BLACK)

        assert picked == PickedFrame(index, round(index / RATE, 6), BRIGHT)

    def test_a_second_just_past_the_end_is_the_last_frame(self) -> None:
        assert pick_frame(BRIGHT_CLIP, asked(2.04), BLACK).index == 47

    @pytest.mark.parametrize("seconds", [2.06, 9, 99999.999])
    def test_a_second_past_the_end_is_refused_with_the_length(self, seconds: float) -> None:
        refused = refusal(BRIGHT_CLIP, seconds)

        assert str(refused).endswith("cannot be cut: the video lasts 2.00 s")
        assert refused.offer_s is None

    def test_a_video_of_one_frame_has_that_frame_at_0(self) -> None:
        assert pick_frame(raster_of(BRIGHT), asked(0), BLACK).index == 0


class TestANearBlackFrame:
    def test_it_is_refused_and_the_last_bright_frame_before_it_is_offered(self) -> None:
        refused = refusal(FADING, 1.9)

        assert str(refused) == (
            "the frame at 1.9 s of request s01 is near black (mean grey 2.0 of 255, below 6), "
            "and a take that opens on it opens on black: the last bright frame before it is at "
            "1.625 s, so move the out point there and write @frame:s01:1.625"
        )
        assert refused.offer_s == 39 / RATE

    def test_the_offered_second_picks_a_bright_frame(self) -> None:
        offer = refusal(FADING, 1.9).offer_s

        assert offer is not None
        assert pick_frame(FADING, asked(round(offer, 3)), BLACK).index == 39

    def test_a_bright_frame_after_the_dark_one_is_never_offered(self) -> None:
        raster = raster_of(BRIGHT, BRIGHT, DARK, DARK, BRIGHT)

        assert refusal(raster, 3 / RATE).offer_s == round(1 / RATE, 6)

    def test_a_video_dark_from_its_start_has_nothing_to_offer(self) -> None:
        refused = refusal(raster_of(DARK, DARK, DARK), 2 / RATE)

        assert str(refused).endswith("; no frame before it is bright either")
        assert refused.offer_s is None

    @pytest.mark.parametrize(
        ("level", "dark"),
        [(6, False), ((5, 6, 6, 6), True), ((6, 6, 6, 7), False), (0, True), (255, False)],
        ids=["the black level itself", "a hair below", "a hair above", "black", "white"],
    )
    def test_a_frame_below_the_black_level_is_dark_and_one_at_it_is_not(
        self, level: int | tuple[int, ...], dark: bool
    ) -> None:
        raster = raster_of(BRIGHT, level)

        assert isinstance(outcome(raster, 1 / RATE), FrameRefused) is dark


class TestWhatIsRefused:
    @pytest.mark.parametrize("raster", [None, Raster(()), (Frame(1, 0.0, b"\x00"),)])
    def test_a_raster_with_no_frames_or_no_raster_is_refused(self, raster: object) -> None:
        with pytest.raises(ValueError, match=r"^raster must be a Raster with frames"):
            pick_frame(raster, asked(0), BLACK)  # type: ignore[arg-type]

    def test_the_frame_asked_must_be_a_frame_asked(self) -> None:
        with pytest.raises(ValueError, match=r"^asked must be a FrameAsked"):
            pick_frame(BRIGHT_CLIP, 1.0, BLACK)  # type: ignore[arg-type]

    @pytest.mark.parametrize("level", [-1, float("nan"), float("inf"), True, "6", None])
    def test_the_black_level_is_a_number_0_or_more(self, level: object) -> None:
        with pytest.raises(ValueError, match=r"^black_luma must be a number, 0 or more"):
            pick_frame(BRIGHT_CLIP, asked(0), level)  # type: ignore[arg-type]

    @pytest.mark.parametrize(("request_id", "seconds"), [("", 1.0), ("  ", 1.0), (None, 1.0)])
    def test_the_request_is_a_non_empty_text(self, request_id: object, seconds: float) -> None:
        with pytest.raises(ValueError, match=r"^request must be a non-empty text"):
            FrameAsked(request_id, seconds)  # type: ignore[arg-type]

    @pytest.mark.parametrize("seconds", [-0.001, float("nan"), True, "1", None])
    def test_the_second_is_a_number_0_or_more(self, seconds: object) -> None:
        with pytest.raises(ValueError, match=r"^seconds must be a number, 0 or more"):
            FrameAsked("s01", seconds)  # type: ignore[arg-type]


class TestTheCutOfOneFrame:
    def test_the_frame_is_picked_by_its_number_and_written_as_a_png_without_tags(self) -> None:
        args = frame_args(Path("/films/s01.mp4"), 7, Path("/media/out.png"))

        assert args[args.index("-vf") + 1] == "select=eq(n\\,7)"
        assert args[args.index("-map_metadata") + 1] == "-1"
        assert args[args.index("-c:v") + 1] == "png"
        assert args[-3:] == ["-f", "image2", "/media/out.png"]

    @pytest.mark.parametrize("index", [-1, 1.5, True, None])
    def test_a_frame_number_is_a_whole_number_from_0(self, index: object) -> None:
        with pytest.raises(ValueError, match=r"^index must be a whole number, 0 or more"):
            frame_args(Path("/a.mp4"), index, Path("/b.png"))  # type: ignore[arg-type]


@pytest.fixture(scope="module")
def clip(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Two seconds whose frames each have a grey of their own, then black from frame 42."""
    path = tmp_path_factory.mktemp("frames") / "fading.mp4"
    command = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", CLIP_FILTER]
    command += ["-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv420p", str(path)]
    subprocess.run(command, check=True, stdin=subprocess.DEVNULL, timeout=60)
    return path


@pytest.fixture
def cutter(folder: Path) -> MediaCutter:
    return MediaCutter(RUNNER, folder)


def grey_of(path: Path, number: int = 0) -> float:
    """The mean grey of one frame of a file, shrunk as the scan shrinks it."""
    return decode_raster(path, RUNNER, 64, 36).frames[number].luma


@requires_ffmpeg
class TestARealFrame:
    @pytest.mark.parametrize(("seconds", "number"), [(1, 24), (0, 0), (1.02, 24), (0.5, 12)])
    def test_the_png_is_the_frame_shown_at_that_second(
        self, cutter: MediaCutter, clip: Path, seconds: float, number: int
    ) -> None:
        made = cutter.cut_frame(fetched(clip), "s01", seconds)

        assert kind_of(inspect_file(made.path, RUNNER)) == PICTURE
        assert grey_of(made.path) == pytest.approx(grey_of(clip, number), abs=1)
        assert abs(grey_of(made.path) - grey_of(clip, number + 1)) > 2

    def test_the_record_names_the_request_the_second_and_the_fetched_file(
        self, cutter: MediaCutter, clip: Path, folder: Path
    ) -> None:
        source = fetched(clip)

        made = cutter.cut_frame(source, "s01", 1.5)

        assert made.record.origin == FrameOrigin("s01", 1.5, source.sha256)
        assert made.path == folder / f"frame-{source.sha256[:SHA_SHOWN]}-1.5s.png"
        assert sorted(each.name for each in folder.iterdir()) == [made.path.name]

    def test_the_same_frame_cut_again_is_the_same_bytes(
        self, cutter: MediaCutter, clip: Path
    ) -> None:
        first = cutter.cut_frame(fetched(clip), "s01", 1)
        second = cutter.cut_frame(fetched(clip), "s01", 1)

        assert first.record == second.record

    def test_a_black_frame_is_refused_with_the_last_bright_one_and_nothing_is_left(
        self, cutter: MediaCutter, clip: Path, folder: Path
    ) -> None:
        with pytest.raises(FrameRefused) as caught:
            cutter.cut_frame(fetched(clip), "s01", 1.9)

        assert str(caught.value).endswith(f"write @frame:s01:{LAST_BRIGHT}")
        assert not folder.exists() or not list(folder.iterdir())

    def test_the_offered_frame_is_cut(self, cutter: MediaCutter, clip: Path) -> None:
        made = cutter.cut_frame(fetched(clip), "s01", float(LAST_BRIGHT))

        assert grey_of(made.path) == pytest.approx(grey_of(clip, 41), abs=1)

    def test_a_second_past_the_end_is_refused(self, cutter: MediaCutter, clip: Path) -> None:
        with pytest.raises(FrameRefused, match=r"the video lasts 2.00 s$"):
            cutter.cut_frame(fetched(clip), "s01", 2.5)

    def test_the_picker_finds_the_frame_in_the_decoded_video(self, clip: Path) -> None:
        picked = FramePicker(RUNNER).pick(clip, asked(1))

        assert (picked.index, picked.seconds) == (24, 1.0)
