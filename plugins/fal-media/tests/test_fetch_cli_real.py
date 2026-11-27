"""The fetch command end to end: the real ffprobe and ffmpeg on tiny files, a fake network."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date
from pathlib import Path

import pytest
from fal_fetch_cli_docs import entry_of, finished
from fal_fetch_docs import (
    CLIP_URL,
    MIB,
    FakeTransport,
    downloader_for,
    media,
    media_reply,
    names,
    requires_ffmpeg,
)
from fal_fetch_run_docs import Result, fetch_command, run
from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_REFUSED
from falkit.fetch import Fetcher
from falkit.fetch_download import Limits
from falkit.fetch_process import SubprocessRunner
from falkit.ledger import Ledger
from falkit.models import Models

PutRows = Callable[..., None]
SEEDANCE = "bytedance/seedance-2.5/text-to-video"
TONE_URL = "https://v3.fal.media/files/abc/out.wav"
LIMITS = Limits(max_bytes=50 * MIB, margin_bytes=0, unknown_bytes=MIB, deadline_s=60.0)
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
SHIPPED_DAY = date(2026, 10, 24)


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "out"


def real_run(ledger: Ledger, body: bytes, content_type: str, *argv: str) -> Result:
    transport = FakeTransport([media_reply(body, content_type)])
    fetcher = Fetcher(downloader_for(transport, limits=LIMITS), SubprocessRunner())
    command = fetch_command(ledger, Models.load, lambda: fetcher, SHIPPED_DAY)
    return run(command, *argv)


@requires_ffmpeg
class TestACallOnTheShippedPriceData:
    def test_a_real_clip_is_probed_recorded_and_charged_less_than_its_reservation(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=SEEDANCE, usd_reserved=2.0))

        result = real_run(
            ledger, media().clip.read_bytes(), "video/mp4", "toolu_1", "--out", str(folder)
        )

        assert result.status == EXIT_OK
        found = entry_of(ledger)
        assert found.state == "verified"
        probe = found.files[0]["probe"]
        assert isinstance(probe, dict)
        assert (probe["width"], probe["height"], probe["fps"], probe["has_audio"]) == (
            128,
            72,
            24.0,
            True,
        )
        assert (probe["video_codec"], probe["audio_codec"]) == ("h264", "aac")
        assert found.verified_usd is not None
        assert 0 < found.verified_usd < 2.0

    def test_a_clip_that_is_not_what_the_endpoint_makes_is_set_aside(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=SEEDANCE))

        result = real_run(
            ledger, media().tone.read_bytes(), "video/mp4", "toolu_1", "--out", str(folder)
        )

        assert result.status == EXIT_REFUSED
        assert "it has no picture, but a video was asked for" in result.out
        assert names(folder) == ["toolu_1.mp4.rejected"]
        assert entry_of(ledger).state == "completed"


@requires_ffmpeg
class TestTheLastFrame:
    def test_the_frame_is_saved_beside_the_video_and_shown(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=SEEDANCE))

        result = real_run(
            ledger,
            media().moving_clip.read_bytes(),
            "video/mp4",
            "toolu_1",
            "--out",
            str(folder),
            "--last-frame",
        )

        assert result.status == EXIT_OK
        assert names(folder) == ["toolu_1.last.png", "toolu_1.mp4"]
        assert (folder / "toolu_1.last.png").read_bytes().startswith(PNG_SIGNATURE)
        assert f"last frame {folder / 'toolu_1.last.png'}" in result.out

    def test_a_frame_name_that_is_taken_fails_the_run_but_not_the_video(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=SEEDANCE))
        folder.mkdir()
        (folder / "toolu_1.last.png").write_bytes(b"not mine to overwrite")

        result = real_run(
            ledger,
            media().moving_clip.read_bytes(),
            "video/mp4",
            "toolu_1",
            "--out",
            str(folder),
            "--last-frame",
        )

        assert result.status == EXIT_FAILED
        assert "no last frame:" in result.out
        assert (folder / "toolu_1.last.png").read_bytes() == b"not mine to overwrite"
        assert entry_of(ledger).state == "verified"

    def test_the_json_document_names_the_frame(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=SEEDANCE))

        result = real_run(
            ledger,
            media().moving_clip.read_bytes(),
            "video/mp4",
            "toolu_1",
            "--out",
            str(folder),
            "--last-frame",
            "--json",
        )

        (file,) = json.loads(result.out)["files"]
        assert file["last_frame"] == str(folder / "toolu_1.last.png")
        assert file["last_frame_problem"] is None


@requires_ffmpeg
class TestLinksByHandWithTheRealTools:
    def test_a_tone_is_kept_for_speech(self, ledger: Ledger, folder: Path) -> None:
        result = real_run(
            ledger,
            media().tone.read_bytes(),
            "audio/wav",
            "--url",
            TONE_URL,
            "--kind",
            "speech",
            "--out",
            str(folder),
        )

        assert result.status == EXIT_OK
        assert names(folder) == ["fetched.wav"]
        assert "with sound" in result.out
        assert not ledger.path.exists()
