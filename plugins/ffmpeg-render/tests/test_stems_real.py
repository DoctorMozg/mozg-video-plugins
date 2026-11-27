"""Stem processing end to end on tiny synthetic files, with the real ffmpeg."""

from __future__ import annotations

import io
import json
import re
import subprocess
from pathlib import Path

import pytest
from builders import Document, document, make_clip, make_wav, requires_ffmpeg, shot, stem
from ffkit.cli import main

pytestmark = requires_ffmpeg

FILM_S = 4


@pytest.fixture
def media(tmp_path: Path) -> dict[str, Path]:
    folder = tmp_path / "media"
    folder.mkdir()
    return {
        "picture": make_clip(folder / "p.mp4", frames=FILM_S * 24, size=(96, 54), tone=None),
        "tone": make_wav(folder / "tone.wav", seconds=4, tone=1000, volume=0.5),
        "short": make_wav(folder / "short.wav", seconds=1, tone=1000, volume=0.5),
        "low": make_wav(folder / "low.wav", seconds=4, tone=1000, volume=0.05),
    }


def render(tmp_path: Path, media: dict[str, Path], *stems: Document) -> Path:
    film = document(
        [shot("s1", 1, file=str(media["picture"]), planned_s=FILM_S, audio_content="none")],
        list(stems),
        width=96,
        height=54,
    )
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(film), encoding="utf-8")
    out = tmp_path / "out"
    report = io.StringIO()
    code = main(["render", str(path), "--out", str(out)], report, io.StringIO())
    assert code == 0, report.getvalue()
    return out / "manifest_review.mp4"


def meter(path: Path, start: float = 0.0, length: float = FILM_S) -> float:
    """Integrated loudness in LUFS of a stretch of the sound; -70 stands for silence."""
    done = subprocess.run(
        [
            *("ffmpeg", "-nostdin", "-hide_banner", "-ss", str(start), "-t", str(length)),
            *("-i", str(path), "-vn", "-af", "ebur128", "-f", "null", "-"),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    found = re.findall(r"I:\s+(-?[\d.]+|-inf) LUFS", done.stderr)
    return -70.0 if not found or found[-1] == "-inf" else float(found[-1])


class TestTargetLoudness:
    @pytest.mark.parametrize("source", ["tone", "low"], ids=["a loud file", "a quiet file"])
    def test_a_stem_alone_in_the_mix_lands_within_a_unit_of_its_target(
        self, tmp_path: Path, media: dict[str, Path], source: str
    ) -> None:
        review = render(tmp_path, media, stem("m", file=str(media[source]), target_lufs=-30))

        assert meter(review) == pytest.approx(-30, abs=1)

    def test_the_gain_of_the_stem_is_added_to_the_target(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        review = render(
            tmp_path,
            media,
            stem("m", file=str(media["tone"]), target_lufs=-30, gain_db=-6),
        )

        assert meter(review) == pytest.approx(-36, abs=1)

    def test_the_target_is_measured_through_the_filter(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        # A 1 kHz tone sits in the middle of the phone band, so the filter hardly moves it, and a
        # stem measured before its filter would still come out right; the 100 Hz tone does not.
        low = make_wav(tmp_path / "hum.wav", seconds=4, tone=100, volume=0.5)
        review = render(tmp_path, media, stem("m", file=str(low), filter="phone", target_lufs=-30))

        assert meter(review) == pytest.approx(-30, abs=1)


class TestTrimLoopFade:
    def test_a_loop_fills_the_film_where_the_file_alone_would_fall_silent(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        review = render(tmp_path, media, stem("m", file=str(media["short"]), loop=True))

        assert meter(review, start=2.5, length=1.0) > -30

    def test_without_a_loop_the_file_ends_with_its_length(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        review = render(tmp_path, media, stem("m", file=str(media["short"])))

        assert meter(review, start=2.5, length=1.0) == -70.0

    def test_a_trim_drops_the_start_of_the_file(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        review = render(
            tmp_path, media, stem("m", file=str(media["tone"]), trim_from_s=3, loop=False)
        )

        assert meter(review, start=0.0, length=0.9) > -30
        assert meter(review, start=1.5, length=1.0) == -70.0

    def test_a_fade_out_brings_the_end_down_and_a_fade_in_the_start_up(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        review = render(
            tmp_path,
            media,
            stem("m", file=str(media["tone"]), fade_in_s=1.5, fade_out_s=1.5),
        )

        middle = meter(review, start=1.5, length=1.0)
        assert meter(review, start=0.0, length=0.5) < middle - 6
        assert meter(review, start=3.5, length=0.5) < middle - 6
