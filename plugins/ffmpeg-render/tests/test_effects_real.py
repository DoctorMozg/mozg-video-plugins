"""Effects and transitions end to end on tiny synthetic clips, with the real ffmpeg."""

from __future__ import annotations

import array
import io
import json
import subprocess
from itertools import pairwise
from pathlib import Path

import numpy as np
import pytest
from builders import Document, document, make_clip, requires_ffmpeg, shot
from ffkit.cli import main
from ffkit.effects import Catalogue

pytestmark = requires_ffmpeg

SIZE = {"width": 96, "height": 54}


@pytest.fixture
def media(tmp_path: Path) -> dict[str, Path]:
    folder = tmp_path / "media"
    folder.mkdir()
    size = (96, 54)
    return {
        "red": make_clip(
            folder / "red.mp4",
            frames=72,
            size=size,
            tone=440,
            pattern="color",
            pattern_args="c=red",
        ),
        "blue": make_clip(
            folder / "blue.mp4",
            frames=72,
            size=size,
            tone=1003,
            pattern="color",
            pattern_args="c=blue",
        ),
        "moving": make_clip(folder / "moving.mp4", frames=72, size=size, tone=440),
        "grey": make_clip(
            folder / "grey.mp4",
            frames=72,
            size=size,
            tone=440,
            pattern="color",
            pattern_args="c=0x808080",
        ),
    }


def two_shots(
    media: dict[str, Path], first: str, second: str, second_in: float = 0.5, **second_fields: object
) -> Document:
    """Each shot plays one second from the middle of a three-second take."""
    return document(
        [
            shot("a", 1, file=str(media[first]), in_s=0.5, out_s=1.5, planned_s=1),
            shot(
                "b",
                2,
                file=str(media[second]),
                in_s=second_in,
                out_s=second_in + 1,
                planned_s=1,
                **second_fields,
            ),
        ],
        **SIZE,
    )


def render(
    tmp_path: Path, doc: Document, *args: str, effects: dict[str, object] | None = None
) -> tuple[int, str, Path]:
    folder = tmp_path / f"run{len(list(tmp_path.glob('run*')))}"
    folder.mkdir()
    manifest = folder / "manifest.json"
    manifest.write_text(json.dumps(doc), encoding="utf-8")
    extra = list(args)
    if effects is not None:
        side = folder / "effects.json"
        side.write_text(json.dumps(effects), encoding="utf-8")
        extra += ["--effects", str(side)]
    out, stdout = folder / "out", io.StringIO()
    code = main(["render", str(manifest), "--out", str(out), *extra], stdout, io.StringIO())
    return code, stdout.getvalue(), out / "manifest_master.mov"


def frame_rgb(path: Path, number: int) -> tuple[int, int, int]:
    """The mean colour of frame `number`."""
    done = subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(path),
            "-vf",
            f"select=eq(n\\,{number}),scale=1:1:flags=area",
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ],
        capture_output=True,
        check=True,
    )
    return done.stdout[0], done.stdout[1], done.stdout[2]


def frames_of(path: Path) -> int:
    done = subprocess.run(
        [
            *("ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0"),
            *("-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", str(path)),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return int(done.stdout.strip())


def framemd5(path: Path) -> str:
    done = subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(path),
            "-map",
            "0:v",
            "-f",
            "framemd5",
            "-",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return "".join(line for line in done.stdout.splitlines(keepends=True) if line[0] != "#")


def samples(path: Path) -> array.array[int]:
    done = subprocess.run(
        [
            *("ffmpeg", "-nostdin", "-v", "error", "-i", str(path)),
            *("-vn", "-ac", "1"),
            *("-f", "s16le", "-"),
        ],
        capture_output=True,
        check=True,
    )
    data: array.array[int] = array.array("h")
    data.frombytes(done.stdout)
    return data


class TestDissolve:
    def test_the_overlap_adds_no_time_and_the_cut_frame_is_a_mix(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        doc = two_shots(media, "red", "blue", transition_in="dissolve")
        code, text, master = render(tmp_path, doc)
        assert code == 0, text
        assert frames_of(master) == 48
        assert frame_rgb(master, 0)[0] > 200
        assert frame_rgb(master, 47)[2] > 200
        red, _, blue = frame_rgb(master, 24)
        assert 60 < red < 200
        assert 60 < blue < 200
        assert abs(red - blue) < 60

    def test_without_a_dissolve_the_same_frame_is_one_picture_or_the_other(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        code, text, master = render(tmp_path, two_shots(media, "red", "blue"))
        assert code == 0, text
        red, _, blue = frame_rgb(master, 24)
        assert blue > 200
        assert red < 60


class TestCutFades:
    def step(self, master: Path) -> int:
        """The largest jump between neighbouring samples within 10 ms of the cut at 1 s."""
        data = samples(master)
        around = data[48000 - 480 : 48000 + 480]
        return max(abs(a - b) for a, b in pairwise(around))

    def test_the_cut_between_two_tones_has_no_step_with_the_fade_and_one_without(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        # The second take starts where its tone is far from zero, the first ends on a zero.
        doc = two_shots(media, "red", "blue", second_in=0.625)
        code, text, faded = render(tmp_path, doc)
        assert code == 0, text
        code, text, bare = render(tmp_path, doc, "--cut-fade-ms", "0")
        assert code == 0, text
        assert self.step(faded) < 1000
        assert self.step(bare) > 1500


class TestShotEffects:
    def test_a_shake_renders_the_same_frames_twice_and_changes_the_picture(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        doc = two_shots(media, "moving", "moving")
        effects: dict[str, object] = {"a": "shake"}
        code, text, first = render(tmp_path, doc, effects=effects)
        assert code == 0, text
        code, text, second = render(tmp_path, doc, effects=effects)
        assert code == 0, text
        code, text, plain = render(tmp_path, doc)
        assert code == 0, text
        assert framemd5(first) == framemd5(second)
        assert framemd5(first) != framemd5(plain)


class TestCatalogue:
    @pytest.mark.parametrize("effect", [each.effect_id for each in Catalogue.load()])
    def test_every_entry_renders_the_frames_the_plan_counts(
        self, tmp_path: Path, media: dict[str, Path], effect: str
    ) -> None:
        kind = Catalogue.load().get(effect, "test").kind
        effects: dict[str, object] = {"a>b": effect} if kind == "transition" else {"a": effect}
        code, text, master = render(tmp_path, two_shots(media, "moving", "moving"), effects=effects)
        assert code == 0, text
        assert frames_of(master) == 48


def frame_errors(first: Path, second: Path) -> list[float]:
    """The mean absolute difference of each pair of frames, in 8-bit levels."""
    raw = []
    for path in (first, second):
        done = subprocess.run(
            [
                *("ffmpeg", "-nostdin", "-v", "error", "-i", str(path)),
                *("-f", "rawvideo", "-pix_fmt", "rgb24", "-"),
            ],
            capture_output=True,
            check=True,
        )
        raw.append(np.frombuffer(done.stdout, dtype=np.uint8).reshape(-1, 54 * 96 * 3))
    return [float(np.abs(a.astype(int) - b.astype(int)).mean()) for a, b in zip(*raw, strict=True)]


class TestNewAccents:
    def test_a_glitch_tears_the_first_frames_of_its_shot_and_then_stops(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        doc = two_shots(media, "moving", "moving")
        code, text, glitched = render(tmp_path, doc, effects={"b": "glitch"})
        assert code == 0, text
        code, text, plain = render(tmp_path, doc)
        assert code == 0, text
        errors = frame_errors(glitched, plain)
        # Shot b starts at frame 24 and the accent is 0.13 s, 4 frames at 24 fps. The colour round
        # trip of the effect leaves a steady difference of about 4 levels on the rest of the shot.
        assert max(errors[:24]) < 1
        assert min(errors[24:28]) > 20
        assert max(errors[28:]) < 10

    def test_a_dip_to_black_is_darkest_on_the_cut(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        doc = two_shots(media, "red", "blue")
        code, text, master = render(tmp_path, doc, effects={"a>b": "dip-black"})
        assert code == 0, text
        brightness = [sum(frame_rgb(master, number)) for number in range(18, 31)]
        darkest = 18 + brightness.index(min(brightness))
        assert abs(darkest - 24) <= 1


def gray_frames(path: Path) -> np.ndarray:
    """Every frame of the file as 8-bit luma, shape (frames, 54, 96)."""
    done = subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(path),
            "-f",
            "rawvideo",
            "-pix_fmt",
            "gray",
            "-",
        ],
        capture_output=True,
        check=True,
    )
    return np.frombuffer(done.stdout, dtype=np.uint8).reshape(-1, 54, 96)


# Shot b starts at frame 24; the cut frame is where the picture changes in a hard cut.
CUT = 24


class TestTransitionBehaviour:
    @pytest.mark.parametrize(
        ("effect", "extreme"),
        [
            ("dip-black", 0),
            ("fadeblack", 0),
            ("dip-white", 255),
            ("fadewhite", 255),
            ("flash", 255),
            ("card-flip", 0),
            ("venetian-blind", 0),
        ],
    )
    @pytest.mark.parametrize("fps", [24, 30])
    def test_a_dip_peaks_within_half_a_frame_of_the_cut_and_is_symmetric(
        self, tmp_path: Path, media: dict[str, Path], effect: str, extreme: int, fps: int
    ) -> None:
        doc = two_shots(media, "grey", "grey")
        doc["project"]["timeline_fps"] = fps
        code, text, master = render(tmp_path, doc, effects={"a>b": effect})
        assert code == 0, text
        luma = gray_frames(master).mean(axis=(1, 2))
        depth = np.abs(luma - luma[0])
        # The peak is the depth-weighted middle of the frames near the deepest, so that an odd
        # joint, whose true peak falls between two frames, does not depend on a tie. The cut is
        # at second 1.
        near = np.flatnonzero(depth >= 0.7 * depth.max())
        peak = float((near * depth[near]).sum() / depth[near].sum())
        # Half a frame, and a little for the rounding of 8-bit levels.
        assert abs(peak - fps) <= 0.55, (effect, peak)
        assert abs(luma[fps - 1 : fps + 2] - extreme).min() <= 0.3 * abs(luma[0] - extreme)
        inside = np.flatnonzero(depth > 0.25 * depth.max())
        assert abs(int((inside < peak).sum()) - int((inside > peak).sum())) <= 1

    @pytest.mark.parametrize(
        "effect",
        [
            *("dip-black", "fadeblack", "dip-white", "fadewhite", "flash", "zoom-punch"),
            *("card-flip", "ripple", "venetian-blind"),
        ],
    )
    def test_the_last_picture_leads_into_the_cut_and_the_next_leaves_it(
        self, tmp_path: Path, media: dict[str, Path], effect: str
    ) -> None:
        # Two grey shots cannot show which picture plays first; red into blue can.
        doc = two_shots(media, "red", "blue")
        code, text, master = render(tmp_path, doc, effects={"a>b": effect})
        assert code == 0, text
        for number in (CUT - 2, CUT - 1):
            red, _, blue = frame_rgb(master, number)
            assert red >= blue, (effect, number, red, blue)
        for number in (CUT + 1, CUT + 2):
            red, _, blue = frame_rgb(master, number)
            assert blue >= red, (effect, number, red, blue)

    @pytest.mark.parametrize(
        ("effect", "enters_from"),
        [
            ("wipeleft", "right"),
            ("wiperight", "left"),
            ("wipeup", "bottom"),
            ("wipedown", "top"),
            ("slideleft", "right"),
            ("slideright", "left"),
            ("slideup", "bottom"),
            ("slidedown", "top"),
            ("smoothleft", "right"),
            ("smoothright", "left"),
            ("smoothup", "bottom"),
            ("smoothdown", "top"),
            ("whip-left", "right"),
            ("whip-right", "left"),
        ],
    )
    def test_a_directional_transition_brings_the_next_picture_from_the_stated_side(
        self, tmp_path: Path, media: dict[str, Path], effect: str, enters_from: str
    ) -> None:
        code, text, master = render(
            tmp_path, two_shots(media, "red", "blue"), effects={"a>b": effect}
        )
        assert code == 0, text
        sides = {"left": (slice(None), slice(0, 48)), "right": (slice(None), slice(48, None))}
        sides |= {"top": (slice(0, 27), slice(None)), "bottom": (slice(27, None), slice(None))}
        for number in range(CUT - 8, CUT + 8):
            frame = frame_rgb_full(master, number)
            blue = frame[..., 2].astype(int) > frame[..., 0].astype(int) + 60
            red = frame[..., 0].astype(int) > frame[..., 2].astype(int) + 60
            if blue.any() and red.any():
                share = {side: blue[window].mean() for side, window in sides.items()}
                assert max(share, key=share.__getitem__) == enters_from, share
                return
        raise AssertionError("no frame shows both pictures")

    def test_the_cut_frame_of_a_zoom_punch_keeps_the_picture(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        code, text, master = render(
            tmp_path, two_shots(media, "moving", "moving"), effects={"a>b": "zoom-punch"}
        )
        assert code == 0, text
        frames = gray_frames(master).astype(float)

        def detail(frame: np.ndarray) -> float:
            return float(np.abs(np.diff(frame, axis=1)).mean())

        outside = [frames[n] for n in (CUT - 6, CUT - 5, CUT + 4, CUT + 5)]
        for number in range(CUT - 3, CUT + 3):
            assert detail(frames[number]) > 0.5 * np.median([detail(f) for f in outside]), number
            assert abs(frames[number].mean() - outside[0].mean()) < 15, number

    @pytest.mark.parametrize(
        "effect",
        ["dip-white", "zoom-punch", "card-flip", "spin-away", "ripple", "venetian-blind"],
    )
    def test_a_written_out_transition_renders_the_same_every_time(
        self, tmp_path: Path, media: dict[str, Path], effect: str
    ) -> None:
        doc = two_shots(media, "moving", "moving")
        runs = []
        for _ in range(4):
            code, text, master = render(tmp_path, doc, effects={"a>b": effect})
            assert code == 0, text
            runs.append(gray_frames(master)[CUT - 4 : CUT + 4].tobytes())
        assert len(set(runs)) == 1

    def test_a_spin_away_shrinks_the_last_picture_to_nothing_over_the_next(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        code, text, master = render(
            tmp_path, two_shots(media, "red", "blue"), effects={"a>b": "spin-away"}
        )
        assert code == 0, text
        shares = []
        for number in range(CUT - 10, CUT + 11):
            frame = frame_rgb_full(master, number).astype(int)
            shares.append(float((frame[..., 0] > frame[..., 2] + 60).mean()))
        assert shares[0] > 0.95, shares
        assert shares[-1] < 0.01, shares
        # The picture leaves the frame for good: its share never grows back by more than a sliver.
        assert all(later <= earlier + 0.03 for earlier, later in pairwise(shares)), shares

    def test_a_venetian_blind_closes_the_picture_into_black_slats_before_the_cut(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        code, text, master = render(
            tmp_path, two_shots(media, "grey", "grey"), effects={"a>b": "venetian-blind"}
        )
        assert code == 0, text
        row = gray_frames(master)[CUT - 2, 27].astype(int)
        dark = row < 40
        # 8 strips over 96 px: every strip shows a lit slat with black beside it.
        starts = int((dark[1:] & ~dark[:-1]).sum())
        assert 7 <= starts <= 8, row.tolist()
        assert 0.2 < dark.mean() < 0.95, row.tolist()

    def test_a_ripple_bends_the_pictures_where_a_dissolve_only_mixes_them(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        doc = two_shots(media, "moving", "moving")
        mixes = {}
        for effect in ("ripple", "dissolve"):
            code, text, master = render(tmp_path, doc, effects={"a>b": effect})
            assert code == 0, text
            mixes[effect] = gray_frames(master).astype(float)
        gap = np.abs(mixes["ripple"] - mixes["dissolve"]).mean(axis=(1, 2))
        assert gap[CUT] > 4 * max(gap[CUT - 12], gap[CUT + 12], 0.25), gap[CUT - 12 : CUT + 13]

    def test_a_planned_fade_to_black_is_not_reported_as_unplanned_black(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        doc = two_shots(media, "grey", "grey", second_in=1.0)
        fade = {"effect": "fadeblack", "duration_s": 1.5}
        code, text, _ = render(tmp_path, doc, effects={"a>b": fade})
        assert code == 0, text
        assert "unplanned_black" not in text


def frame_rgb_full(path: Path, number: int) -> np.ndarray:
    """Frame `number` as an RGB array of shape (54, 96, 3)."""
    done = subprocess.run(
        [
            *("ffmpeg", "-nostdin", "-v", "error", "-i", str(path)),
            *("-vf", f"select=eq(n\\,{number})", "-frames:v", "1"),
            *("-f", "rawvideo", "-pix_fmt", "rgb24", "-"),
        ],
        capture_output=True,
        check=True,
    )
    return np.frombuffer(done.stdout, dtype=np.uint8).reshape(54, 96, 3)
