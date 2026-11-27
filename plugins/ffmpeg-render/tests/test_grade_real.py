"""Matching, looks and scope checks with the real ffmpeg, on tiny synthetic clips."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from builders import Document, document, make_clip, requires_ffmpeg, shot
from ffkit.cli import main
from ffkit.colour import Lab, Rgb, delta_e, lab_stats
from ffkit.looks import LookSpec
from ffkit.sampling import FrameSampler

pytestmark = requires_ffmpeg

SIZE = {"width": 96, "height": 54}
# A fixed smooth picture: the same pixels on every run, unlike the random `gradients` source.
SCENE = "geq=r='50+170*X/W':g='70+120*(1-Y/H)':b='140-80*X/W*Y/H',format=yuv420p"
CAST = SCENE + ",colorchannelmixer=rr=0.75:gg=0.95:bb=1.3"


def call(*argv: str) -> tuple[int, str]:
    out = io.StringIO()
    return main(list(argv), out, io.StringIO()), out.getvalue()


@pytest.fixture
def clips(tmp_path: Path) -> dict[str, Path]:
    folder = tmp_path / "media"
    folder.mkdir()
    smooth = {"frames": 24, "size": (96, 54), "tone": None, "pattern": "nullsrc"}
    return {
        "plain": make_clip(folder / "plain.mp4", extra=("-vf", SCENE), **smooth),  # type: ignore[arg-type]
        "blue": make_clip(folder / "blue.mp4", extra=("-vf", CAST), **smooth),  # type: ignore[arg-type]
    }


def manifest(tmp_path: Path, clips: dict[str, Path]) -> Path:
    doc: Document = document(
        [
            shot(n, i, file=str(p), planned_s=1, scene_id="sc1")
            for i, (n, p) in enumerate(clips.items(), 1)
        ],
        **SIZE,
    )
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def mean_colour(film: Path, frame: int) -> Lab:
    pixels = FrameSampler().output_frames(film, [frame])[frame]
    return lab_stats(pixels).mean


class TestMatch:
    def test_two_takes_with_different_casts_get_closer_after_the_match(
        self, tmp_path: Path, clips: dict[str, Path]
    ) -> None:
        path = manifest(tmp_path, clips)
        code, text = call("render", str(path), "--out", str(tmp_path / "plain"))
        assert code == 0, text
        before = delta_e(
            mean_colour(tmp_path / "plain" / "manifest_review.mp4", 12),
            mean_colour(tmp_path / "plain" / "manifest_review.mp4", 36),
        )
        code, text = call("match", str(path), "--out", str(tmp_path / "m"), "--strength", "1")
        assert code == 0, text
        assert (tmp_path / "m" / "match" / "blue.cube").is_file()
        grades = tmp_path / "m" / "grades.json"
        code, text = call(
            "render", str(path), "--out", str(tmp_path / "matched"), "--grades", str(grades)
        )
        assert code == 0, text
        film = tmp_path / "matched" / "manifest_review.mp4"
        after = delta_e(mean_colour(film, 12), mean_colour(film, 36))
        assert before > 10
        assert after < before * 0.5

    def test_match_refuses_a_hero_that_is_not_a_shot(
        self, tmp_path: Path, clips: dict[str, Path]
    ) -> None:
        path = manifest(tmp_path, clips)
        code, _ = call("match", str(path), "--out", str(tmp_path / "m"), "--hero", "nope")
        assert code == 1
        assert not (tmp_path / "m" / "grades.json").exists()


class TestLookAndTexture:
    def test_an_identity_look_adds_nothing_to_the_round_trip_through_16_bit_rgb(
        self, tmp_path: Path, clips: dict[str, Path]
    ) -> None:
        path = manifest(tmp_path, {"plain": clips["plain"]})
        identity = tmp_path / "id.cube"
        identity.write_text(LookSpec("id", "none").cube(33))
        grades = {"cube": {"*": {"cube": str(identity)}}, "none": {"*": {"cdl": {}}}}
        call("render", str(path), "--out", str(tmp_path / "base"))
        for name, entry in grades.items():
            (tmp_path / f"{name}.json").write_text(json.dumps(entry))
            args = ["--out", str(tmp_path / name), "--grades", str(tmp_path / f"{name}.json")]
            assert call("render", str(path), *args)[0] == 0
        sampler = FrameSampler()

        def frame(folder: str) -> list[Rgb]:
            return sampler.output_frames(tmp_path / folder / "manifest_master.mov", [6])[6]

        def gaps(first: list[Rgb], second: list[Rgb]) -> list[float]:
            pairs = zip(first, second, strict=True)
            return [abs(a - b) * 255 for p, q in pairs for a, b in zip(p, q, strict=True)]

        # A chroma-rich gradient moves by up to 4 codes through 4:2:0 and back, LUT or not (the
        # identity CDL is the same); the cube itself must add at most a code on top of that.
        against_source = gaps(frame("base"), frame("cube"))
        assert sum(against_source) / len(against_source) < 0.5
        assert max(against_source) < 4.5
        assert max(gaps(frame("none"), frame("cube"))) < 1.5

    def test_a_written_look_loads_in_ffmpeg_and_changes_the_picture(
        self, tmp_path: Path, clips: dict[str, Path]
    ) -> None:
        look = tmp_path / "noir.cube"
        assert call("look", "write", "noir", str(look))[0] == 0
        path = manifest(tmp_path, {"plain": clips["plain"]})
        grades = tmp_path / "grades.json"
        grades.write_text(json.dumps({"*": {"cube": str(look), "texture": "film-print"}}))
        code, text = call(
            "render", str(path), "--out", str(tmp_path / "n"), "--grades", str(grades)
        )
        assert code == 0, text
        frame = FrameSampler().output_frames(tmp_path / "n" / "manifest_review.mp4", [6])[6]
        assert max(max(p) - min(p) for p in frame) < 0.04

    def test_a_texture_for_the_whole_film_renders_and_verifies(
        self, tmp_path: Path, clips: dict[str, Path]
    ) -> None:
        path = manifest(tmp_path, clips)
        code, text = call(
            "render", str(path), "--out", str(tmp_path / "t"), "--texture", "soft-glow"
        )
        assert code == 0, text
        assert "scopes: 2 shot(s) measured" in text


class TestVerifyScopes:
    def test_the_report_and_its_json_carry_the_scope_numbers(
        self, tmp_path: Path, clips: dict[str, Path]
    ) -> None:
        path = manifest(tmp_path, clips)
        code, text = call("render", str(path), "--out", str(tmp_path / "o"))
        assert code == 0, text
        review = tmp_path / "o" / "manifest_review.mp4"
        code, report = call("verify", str(path), str(review), "--json")
        assert code == 0, report
        found = json.loads(report)
        scopes = next(each for each in found["findings"] if each["code"] == "scopes")
        assert [s["shot_id"] for s in scopes["data"]["shots"]] == ["plain", "blue"]
        assert all(0 <= s["brng_pct"] <= 100 for s in scopes["data"]["shots"])
        assert any(each["code"] == "colour_jump" for each in found["findings"])
        code, plain_text = call("verify", str(path), str(review))
        assert "colour_jump" in plain_text
        assert "verdict: passed" in plain_text


class TestLookCommand:
    def test_list_names_every_look_and_write_never_overwrites(self, tmp_path: Path) -> None:
        code, text = call("look", "list")
        assert code == 0
        assert text.count("\n") == 6
        assert "teal-orange" in text
        target = tmp_path / "t.cube"
        assert call("look", "write", "teal-orange", str(target))[0] == 0
        header = target.read_text().splitlines()[:2]
        assert header == ['TITLE "teal-orange"', "LUT_3D_SIZE 33"]
        assert call("look", "write", "teal-orange", str(target))[0] == 1
        assert call("look", "write", "sepia", str(tmp_path / "s.cube"))[0] == 1
