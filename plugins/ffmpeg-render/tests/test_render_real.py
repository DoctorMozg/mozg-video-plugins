"""The render end to end on tiny synthetic clips, with the real ffmpeg and ffprobe."""

from __future__ import annotations

import io
import json
import re
import subprocess
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest
from builders import Document, document, make_clip, make_wav, requires_ffmpeg, shot, stem
from ffkit.cli import main
from ffkit.manifest import Manifest
from ffkit.titles import DEFAULT_FONT

pytestmark = requires_ffmpeg

Write = Callable[[Document], Manifest]
SIZE = {"width": 96, "height": 54}


@pytest.fixture
def media(tmp_path: Path) -> dict[str, Path]:
    folder = tmp_path / "media"
    folder.mkdir()
    return {
        "a": make_clip(folder / "a.mp4", frames=48, size=(96, 54), tone=440),
        "b": make_clip(folder / "b.mp4", frames=48, size=(96, 54), tone=None),
        "wide": make_clip(folder / "wide.mp4", frames=48, size=(160, 54), tone=880),
        "i": make_clip(folder / "i.mp4", frames=48, size=(96, 54), tone=1000),
        "music": make_wav(folder / "music.wav", seconds=4, tone=220, volume=0.5),
        # Nearly silent, so the level of the music under it is what the test measures.
        "voice": make_wav(folder / "voice.wav", seconds=1, tone=660, volume=0.001),
        "smooth": make_clip(
            folder / "smooth.mp4",
            frames=24,
            size=(96, 54),
            tone=None,
            pattern="gradients",
            # Fixed colours and line: the source is random unless every one is pinned, and the
            # grade test's PSNR moves with how steep the random gradient happens to be.
            pattern_args=(
                "seed=3:c0=0x305070:c1=0xB0A090:nb_colors=2:x0=0:y0=0:x1=96:y1=54:speed=0.00001"
            ),
        ),
    }


def entry(media: dict[str, Path], key: str, shot_id: str, order: int, **fields: object) -> Document:
    return shot(shot_id, order, file=str(media[key]), **fields)


def run(
    tmp_path: Path, doc: Document, *args: str, command: str = "render"
) -> tuple[int, str, Path]:
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    out = tmp_path / "out"
    stdout = io.StringIO()
    extra = ["--out", str(out)] if command == "render" else []
    code = main([command, str(path), *extra, *args], stdout, io.StringIO())
    return code, stdout.getvalue(), out


def captioned_black(tmp_path: Path, kinds: list[str]) -> Document:
    """A second of black with one cue of each kind over it, so burned text is the only light."""
    black = make_clip(
        tmp_path / "black.mp4", frames=24, size=(320, 180), tone=None, pattern="color",
        pattern_args="color=black",
    )  # fmt: skip
    doc = document([shot("s1", 1, file=str(black))], width=320, height=180)
    doc["cues"] = [
        {
            "cue_id": "said",
            "kind": kind,
            "text": "Deep in the server's paper town",
            "start_s": 0,
            "end_s": 1,
            "timing_source": "alignment",
        }
        for kind in kinds
    ]
    return doc


def brightest(video: Path, crop: str | None = None) -> int:
    """The highest luma of the frame at 0.5 s, in the crop when one is given."""
    chain = ",".join([*([crop] if crop else []), "signalstats", "metadata=print"])
    done = subprocess.run(
        [
            "ffmpeg", "-nostdin", "-hide_banner", "-ss", "0.5", "-i", str(video),
            "-frames:v", "1", "-vf", chain, "-f", "null", "-",
        ],
        capture_output=True,
        text=True,
        check=True,
    )  # fmt: skip
    found = re.search(r"lavfi.signalstats.YMAX=(\d+)", done.stderr)
    assert found is not None, done.stderr[-400:]
    return int(found[1])


def probe(path: Path, stream: str, entries: str) -> dict[str, str]:
    done = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            stream,
            "-show_entries",
            entries,
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    (found,) = json.loads(done.stdout)["streams"]
    return {k: str(v) for k, v in found.items()}


def mean_volume(path: Path, start: float, length: float) -> float:
    """The mean level in dB of a stretch of the sound; -91 stands for silence."""
    done = subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-hide_banner",
            "-ss",
            str(start),
            "-t",
            str(length),
            "-i",
            str(path),
            "-vn",
            "-af",
            "volumedetect",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    found = re.search(r"mean_volume: (-?[\d.]+|-inf) dB", done.stderr)
    assert found is not None
    return -91.0 if found[1] == "-inf" else float(found[1])


class TestFilm:
    def film(self, media: dict[str, Path]) -> Document:
        return document(
            [
                entry(media, "a", "s1", 1, planned_s=1),
                entry(media, "wide", "s2", 2, planned_s=1, audio_content="none"),
                entry(media, "b", "s3", 3, planned_s=1),
            ],
            **SIZE,
        )

    def test_it_writes_a_master_and_a_review_file_that_match_the_plan(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        code, text, out = run(tmp_path, self.film(media))
        assert code == 0, text
        master, review = out / "manifest_master.mov", out / "manifest_review.mp4"
        assert (out / "manifest.graph.txt").read_text().startswith("[0:v:0]")
        fields = "stream=codec_name,profile,pix_fmt,width,height,color_space,color_primaries"
        video = probe(master, "v:0", fields + ",color_transfer,nb_frames")
        assert (video["codec_name"], video["profile"], video["pix_fmt"]) == (
            "prores",
            "HQ",
            "yuv422p10le",
        )
        assert (video["width"], video["height"], video["nb_frames"]) == ("96", "54", "72")
        assert (
            video["color_space"] == video["color_primaries"] == video["color_transfer"] == "bt709"
        )
        sound = probe(master, "a:0", "stream=codec_name,sample_rate,channels")
        assert (sound["codec_name"], sound["sample_rate"], sound["channels"]) == (
            "pcm_s24le",
            "48000",
            "2",
        )
        small = probe(review, "v:0", "stream=codec_name,pix_fmt,color_range,color_space")
        assert (small["codec_name"], small["color_range"], small["color_space"]) == (
            "h264",
            "tv",
            "bt709",
        )
        assert probe(review, "a:0", "stream=codec_name")["codec_name"] == "aac"
        assert "verdict: passed" in text

    def test_a_second_render_gets_a_new_name_and_leaves_the_first_alone(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        doc = self.film(media)
        run(tmp_path, doc)
        first = (tmp_path / "out" / "manifest_review.mp4").stat()
        code, text, out = run(tmp_path, doc)
        assert code == 0, text
        assert (out / "manifest-r2_master.mov").exists()
        assert (out / "manifest_review.mp4").stat().st_mtime_ns == first.st_mtime_ns

    def test_the_sound_of_a_take_marked_none_is_muted_and_a_silent_take_stays_silent(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        _, _, out = run(tmp_path, self.film(media))
        master = out / "manifest_master.mov"
        assert mean_volume(master, 0.1, 0.8) > -40
        assert mean_volume(master, 1.1, 0.8) < -80
        assert mean_volume(master, 2.1, 0.8) < -80

    def test_the_verdict_against_another_plan_names_the_difference(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        _, _, out = run(tmp_path, self.film(media))
        longer = document(
            [entry(media, "a", "s1", 1, planned_s=1), entry(media, "b", "s2", 2, planned_s=3)],
            **SIZE,
        )
        other = tmp_path / "longer.json"
        other.write_text(json.dumps(longer), encoding="utf-8")
        report = io.StringIO()
        status = main(
            ["verify", str(other), str(out / "manifest_master.mov")], report, io.StringIO()
        )
        assert status == 1
        assert "duration" in report.getvalue()


class TestWindows:
    def psnr_against_source(self, master: Path, source: Path, seek: float) -> float:
        done = subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-hide_banner",
                "-i",
                str(master),
                "-ss",
                str(seek),
                "-i",
                str(source),
                "-lavfi",
                "[0:v]trim=end_frame=1[a];[1:v]trim=end_frame=1[b];[a][b]psnr",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        found = re.search(r"average:([\d.]+|inf)", done.stderr)
        assert found is not None
        return float("inf") if found[1] == "inf" else float(found[1])

    def test_a_shot_starts_on_the_frame_its_window_names(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        doc = document([entry(media, "a", "s1", 1, in_s=1, out_s=2)], **SIZE)
        _, _, out = run(tmp_path, doc)
        master = out / "manifest_master.mov"
        right = self.psnr_against_source(master, media["a"], 1.0)
        wrong = self.psnr_against_source(master, media["a"], 0.0)
        assert right > 35
        assert right > wrong + 10


class TestPlanCommand:
    def test_it_prints_the_graph_and_writes_nothing(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        doc = document([entry(media, "a", "s1", 1, planned_s=1)], **SIZE)
        code, text, out = run(tmp_path, doc, command="plan")
        assert code == 0
        assert text.startswith("[0:v:0]")
        assert text.rstrip().endswith("split=2[vmaster][vreview]")
        assert not out.exists()


class TestInsertsAndStems:
    def base(self, media: dict[str, Path], sound: str) -> Document:
        return document(
            [
                entry(media, "b", "s1", 1, planned_s=2),
                entry(
                    media, "i", "ins", 2, insert_over="s1", at_s=1, planned_s=1, insert_sound=sound
                ),
            ],
            **SIZE,
        )

    @pytest.mark.parametrize(("sound", "loud"), [("under", False), ("own", True), ("add", True)])
    def test_an_insert_is_heard_only_when_its_sound_policy_plays_it(
        self, tmp_path: Path, media: dict[str, Path], sound: str, loud: bool
    ) -> None:
        code, text, out = run(tmp_path, self.base(media, sound))
        assert code == 0, text
        master = out / "manifest_master.mov"
        assert (mean_volume(master, 1.1, 0.8) > -40) is loud
        assert mean_volume(master, 0.1, 0.8) < -80

    def test_an_own_insert_replaces_the_sound_under_it(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        doc = document(
            [
                entry(media, "a", "s1", 1, planned_s=2),
                entry(
                    media, "i", "ins", 2, insert_over="s1", at_s=1, planned_s=1, insert_sound="own"
                ),
            ],
            **SIZE,
        )
        _, _, out = run(tmp_path, doc)
        master = out / "manifest_master.mov"
        # The take's tone is 440 Hz at full level, the insert's 1000 Hz; the under-sound is gone.
        add_doc = json.loads(json.dumps(doc))
        add_doc["shots"][1]["insert_sound"] = "add"
        (tmp_path / "again").mkdir()
        _, _, out_add = run(tmp_path / "again", add_doc)
        assert (
            mean_volume(out_add / "manifest_master.mov", 1.1, 0.8)
            > mean_volume(master, 1.1, 0.8) + 2
        )

    def test_music_dips_under_the_voice_and_comes_back(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        doc = document(
            [entry(media, "b", "s1", 1, planned_s=4)],
            [
                stem("music", file=str(media["music"]), duck_priority=1),
                stem(
                    "voice",
                    kind="voice",
                    file=str(media["voice"]),
                    shot_id="s1",
                    offset_s=2,
                    duck_priority=3,
                ),
            ],
            **SIZE,
        )
        code, text, out = run(tmp_path, doc)
        assert code == 0, text
        master = out / "manifest_master.mov"
        before = mean_volume(master, 0.3, 1.0)
        during = mean_volume(master, 2.2, 0.6)
        after = mean_volume(master, 3.4, 0.5)
        assert before - during == pytest.approx(8, abs=1.5)
        assert after == pytest.approx(before, abs=1.0)

    def test_a_stem_gain_is_applied(self, tmp_path: Path, media: dict[str, Path]) -> None:
        loud = document(
            [entry(media, "b", "s1", 1, planned_s=2)],
            [stem("music", file=str(media["music"]))],
            **SIZE,
        )
        quiet = json.loads(json.dumps(loud))
        quiet["stems"][0]["gain_db"] = -12
        _, _, out_loud = run(tmp_path, loud)
        (tmp_path / "q").mkdir()
        _, _, out_quiet = run(tmp_path / "q", quiet)
        gap = mean_volume(out_loud / "manifest_master.mov", 0.2, 1.5) - mean_volume(
            out_quiet / "manifest_master.mov", 0.2, 1.5
        )
        assert gap == pytest.approx(12, abs=1.0)


class TestTakeGain:
    def level(
        self,
        tmp_path: Path,
        media: dict[str, Path],
        gains: dict[str, float] | None,
        *args: str,
        lip_sync: bool = False,
    ) -> float:
        fields: dict[str, object] = {"audio_content": "speech_lipsync"} if lip_sync else {}
        stems = [stem("v", kind="voice", shot_id="s1", lip_sync=True)] if lip_sync else None
        doc = document([entry(media, "a", "s1", 1, planned_s=1, **fields)], stems, **SIZE)
        folder = tmp_path / f"gain_{gains}_{args}_{lip_sync}".replace("/", "_")[:80]
        folder.mkdir()
        extra = list(args)
        if gains is not None:
            side = folder / "take_gain.json"
            side.write_text(json.dumps(gains))
            extra += ["--take-gain", str(side)]
        code, text, out = run(folder, doc, *extra)
        assert code == 0, text
        return mean_volume(out / "manifest_master.mov", 0.1, 0.8)

    def test_a_negative_take_gain_lowers_the_take_sound_by_that_much(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        plain = self.level(tmp_path, media, None)
        lowered = self.level(tmp_path, media, {"s1": -9})
        assert plain - lowered == pytest.approx(9, abs=1.0)

    def test_the_gain_reaches_a_lip_sync_voice_that_plays_from_the_take(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        plain = self.level(tmp_path, media, None, lip_sync=True)
        lowered = self.level(tmp_path, media, {"s1": -9}, lip_sync=True)
        assert plain - lowered == pytest.approx(9, abs=1.0)

    def test_the_gain_applies_to_a_retimed_take(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        ramp = tmp_path / "effects.json"
        ramp.write_text(json.dumps({"s1": {"effect": "speed-ramp", "retime": [[1.0, 0.8]]}}))
        plain = self.level(tmp_path, media, None, "--effects", str(ramp))
        lowered = self.level(tmp_path, media, {"s1": -9}, "--effects", str(ramp))
        assert plain - lowered == pytest.approx(9, abs=1.0)

    def test_a_shot_the_manifest_lacks_stops_the_plan_naming_it(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        doc = document([entry(media, "a", "s1", 1, planned_s=1)], **SIZE)
        side = tmp_path / "take_gain.json"
        side.write_text(json.dumps({"s1": -3, "ghost": -3}))
        path = tmp_path / "manifest.json"
        path.write_text(json.dumps(doc), encoding="utf-8")
        errors = io.StringIO()
        code = main(["plan", str(path), "--take-gain", str(side)], io.StringIO(), errors)
        assert code != 0
        assert "ghost" in errors.getvalue()
        assert "s1" not in errors.getvalue().split("lacks:")[1]


class TestGapsAndCards:
    def test_a_planned_black_gap_and_a_hold_pass_the_checks(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        doc = document(
            [
                entry(media, "a", "s1", 1, planned_s=1),
                shot("hold", 2, status="missing", file=None, fallback="hold", planned_s=1),
                shot("gap", 3, status="missing", file=None, planned_s=1),
                entry(media, "a", "s4", 4, planned_s=1),
            ],
            **SIZE,
        )
        code, text, _ = run(tmp_path, doc)
        assert code == 0, text
        assert "unplanned" not in text

    def test_black_that_the_plan_does_not_expect_is_a_warning(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        planned_black = document(
            [
                entry(media, "a", "s1", 1, planned_s=1),
                shot("gap", 2, status="missing", file=None, planned_s=1),
            ],
            **SIZE,
        )
        _, _, out = run(tmp_path, planned_black)
        as_take = document(
            [entry(media, "a", "s1", 1, planned_s=1), entry(media, "a", "gap", 2, planned_s=1)],
            **SIZE,
        )
        path = tmp_path / "as_take.json"
        path.write_text(json.dumps(as_take), encoding="utf-8")
        report = io.StringIO()
        main(["verify", str(path), str(out / "manifest_review.mp4")], report, io.StringIO())
        assert "unplanned_black" in report.getvalue()

    @pytest.mark.skipif(not DEFAULT_FONT.is_file(), reason="the DejaVu font is not installed")
    def test_a_title_card_is_drawn_on_black(self, tmp_path: Path, media: dict[str, Path]) -> None:
        doc = document(
            [
                shot("t", 1, origin="title", status="planned", file=None, planned_s=1),
                entry(media, "a", "s2", 2),
            ],
            width=320,
            height=180,
        )
        doc["cues"] = [
            {
                "cue_id": "c",
                "kind": "title",
                "text": "A title",
                "shot_id": "t",
                "start_s": 0,
                "end_s": 1,
            }
        ]
        code, text, out = run(tmp_path, doc)
        assert code == 0, text
        done = subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-hide_banner",
                "-ss",
                "0.5",
                "-i",
                str(out / "manifest_review.mp4"),
                "-frames:v",
                "1",
                "-vf",
                "signalstats,metadata=print",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        ymax = re.search(r"lavfi.signalstats.YMAX=(\d+)", done.stderr)
        assert ymax is not None
        assert int(ymax[1]) > 150

    @pytest.mark.parametrize(("cues", "lit"), [([], False), (["caption"], True)])
    def test_a_caption_cue_of_the_manifest_is_burned_over_the_picture(
        self, tmp_path: Path, cues: list[str], lit: bool
    ) -> None:
        doc = captioned_black(tmp_path, cues)

        code, text, out = run(tmp_path, doc)

        assert code == 0, text
        assert (brightest(out / "manifest_review.mp4") > 150) is lit

    def test_a_caption_placed_at_the_top_lights_the_top_half_only(self, tmp_path: Path) -> None:
        doc = captioned_black(tmp_path, ["caption"])
        places = tmp_path / "places.json"
        places.write_text(json.dumps({"cues": {"said": {"position": "top"}}}), encoding="utf-8")

        code, text, out = run(tmp_path, doc, "--caption-places", str(places))

        assert code == 0, text
        review = out / "manifest_review.mp4"
        assert brightest(review, "crop=iw:ih/2:0:0") > 150
        assert brightest(review, "crop=iw:ih/2:0:ih/2") < 60

    def test_a_cube_grade_that_does_nothing_leaves_the_picture_within_a_code_value_or_two(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        lines = ["LUT_3D_SIZE 17"]
        steps = [i / 16 for i in range(17)]
        lines += [f"{r:.6f} {g:.6f} {b:.6f}" for b in steps for g in steps for r in steps]
        cube = tmp_path / "identity.cube"
        cube.write_text("\n".join(lines) + "\n")
        doc = document([entry(media, "smooth", "s1", 1, planned_s=1)], **SIZE)
        _, _, plain = run(tmp_path, doc)
        (tmp_path / "g").mkdir()
        grades = tmp_path / "g" / "grades.json"
        grades.write_text(json.dumps({"*": {"cube": str(cube)}}))
        code, text, graded = run(tmp_path / "g", doc, "--grades", str(grades))
        assert code == 0, text
        done = subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-hide_banner",
                "-i",
                str(plain / "manifest_review.mp4"),
                "-i",
                str(graded / "manifest_review.mp4"),
                "-lavfi",
                "psnr",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        average = re.search(r"average:([\d.]+|inf)", done.stderr)
        assert average is not None
        assert (
            average[1] == "inf" or float(average[1]) > 45
        )  # 4:2:0 to RGB and back is lossless on smooth ground


HLG_TAGS = ("-color_trc", "arib-std-b67", "-colorspace", "bt2020nc", "-color_primaries", "bt2020")
SDR_TAGS = ("-color_trc", "bt709", "-colorspace", "bt709", "-color_primaries", "bt709")


class TestHdrSource:
    def render_one(self, tmp_path: Path, clip: Path) -> tuple[Path, str]:
        doc = document([shot("a", 1, file=str(clip), in_s=0, out_s=1, planned_s=1)], **SIZE)
        code, text, out = run(tmp_path, doc)
        assert code == 0, text
        return out / "manifest_master.mov", text

    @staticmethod
    def picture(master: Path) -> np.ndarray:
        done = subprocess.run(
            [
                *("ffmpeg", "-nostdin", "-v", "error", "-i", str(master), "-frames:v", "1"),
                *("-f", "rawvideo", "-pix_fmt", "rgb24", "-"),
            ],
            capture_output=True,
            check=True,
        )
        return np.frombuffer(done.stdout, dtype=np.uint8).reshape(54, 96, 3).astype(float)

    def test_an_hlg_source_is_tone_mapped_to_sdr_not_just_relabelled(self, tmp_path: Path) -> None:
        folder = tmp_path / "clips"
        folder.mkdir()
        # The same pixels twice; only the tags differ.
        hlg = make_clip(folder / "hlg.mp4", size=(96, 54), tone=None, extra=HLG_TAGS)
        sdr = make_clip(folder / "sdr.mp4", size=(96, 54), tone=None, extra=SDR_TAGS)
        (tmp_path / "h").mkdir()
        (tmp_path / "s").mkdir()
        hlg_master, text = self.render_one(tmp_path / "h", hlg)
        sdr_master, _ = self.render_one(tmp_path / "s", sdr)
        assert "colour_tags" not in text
        converted, plain = self.picture(hlg_master), self.picture(sdr_master)

        def saturation(image: np.ndarray) -> float:
            return float(((image.max(axis=2) - image.min(axis=2)) / (image.max(axis=2) + 1)).mean())

        # Read as bt709 the HLG pixels are washed out and bright; mapped, they are darker and
        # more saturated (measured once on testsrc2: luma 83 against 104, saturation 0.99 to 0.94).
        luma = np.array([0.2126, 0.7152, 0.0722])
        assert (converted @ luma).mean() < (plain @ luma).mean() - 5
        assert saturation(converted) > saturation(plain)
