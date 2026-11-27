"""Fetching with the real ffprobe and ffmpeg on tiny files, served by a fake transport."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from pathlib import Path

import pytest
from fal_fetch_docs import (
    CLIP_BODY,
    CLIP_URL,
    MIB,
    FakeReply,
    FakeTransport,
    a_job,
    downloader_for,
    media,
    media_reply,
    real_frame,
    requires_ffmpeg,
)
from falkit.expect import Expect
from falkit.fetch import Failed, Fetched, Fetcher, Job, Outcome, Rejected
from falkit.fetch_download import Limits
from falkit.fetch_process import SubprocessRunner, ToolMissingError

LIMITS = Limits(max_bytes=50 * MIB, margin_bytes=0, unknown_bytes=MIB, deadline_s=60.0)
PICTURE_URL = "https://v3.fal.media/files/abc/out.png"
TONE_URL = "https://v3.fal.media/files/abc/out.wav"
SONG_URL = "https://v3.fal.media/files/abc/out.mp3"
PLAYLIST_URL = "https://v3.fal.media/files/abc/out.m3u8"
PLAYLIST_REFUSALS = (
    r"ffprobe cannot read 'call\.mp4\.part'"
    r"|'call\.mp4\.part' is a hls list that points at other files"
)


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "out"


def fetch_all(replies: Sequence[FakeReply], job: Job) -> list[Outcome]:
    fetcher = Fetcher(
        downloader_for(FakeTransport(list(replies)), limits=LIMITS), SubprocessRunner()
    )
    return list(fetcher.fetch(job))


def fetch_one(
    path: Path, content_type: str, folder: Path, url: str = CLIP_URL, **settings: object
) -> Outcome:
    job = a_job(folder, url, **settings)  # type: ignore[arg-type]
    (outcome,) = fetch_all([media_reply(path.read_bytes(), content_type)], job)
    return outcome


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@requires_ffmpeg
class TestAClip:
    def test_the_file_is_kept_whole_and_described_by_what_ffprobe_sees(self, folder: Path) -> None:
        clip = media().clip

        outcome = fetch_one(clip, "video/mp4", folder, kind="video")

        assert isinstance(outcome, Fetched)
        assert outcome.path == folder / "call.mp4"
        assert sha256_of(outcome.path) == sha256_of(clip) == outcome.sha256
        assert outcome.size == clip.stat().st_size
        probe = outcome.probe
        assert (probe.width, probe.height, probe.fps, probe.has_audio) == (128, 72, 24.0, True)
        assert probe.duration_s == pytest.approx(1.0, abs=0.1)
        assert (probe.video_codec, probe.audio_codec) == ("h264", "aac")

    def test_it_passes_the_plan_it_was_made_for(self, folder: Path) -> None:
        wanted = Expect(duration_s=1.0, width=128, height=72, fps=24.0, has_audio=True)

        outcome = fetch_one(media().clip, "video/mp4", folder, kind="video", expect=wanted)

        assert isinstance(outcome, Fetched)

    def test_it_fails_a_plan_that_wants_it_silent_and_is_kept_aside_whole(
        self, folder: Path
    ) -> None:
        clip = media().clip

        outcome = fetch_one(clip, "video/mp4", folder, kind="video", expect=Expect(has_audio=False))

        assert isinstance(outcome, Rejected)
        assert outcome.problems == ("it has sound, but the plan expects none",)
        assert outcome.path == folder / "call.mp4.rejected"
        assert sha256_of(outcome.path) == sha256_of(clip)
        assert [path.name for path in folder.iterdir()] == ["call.mp4.rejected"]

    def test_a_silent_clip_fails_a_plan_that_wants_sound(self, folder: Path) -> None:
        outcome = fetch_one(
            media().silent_clip, "video/mp4", folder, kind="video", expect=Expect(has_audio=True)
        )

        assert isinstance(outcome, Rejected)
        assert outcome.problems == ("it has no sound, but the plan expects some",)

    def test_a_clip_of_another_length_than_planned_is_set_aside_with_both_lengths(
        self, folder: Path
    ) -> None:
        outcome = fetch_one(
            media().moving_clip, "video/mp4", folder, kind="video", expect=Expect(duration_s=5.0)
        )

        assert isinstance(outcome, Rejected)
        assert outcome.problems == (
            "length is 3.00 s, the plan expects 5 s (at most 0.50 s apart)",
        )


@requires_ffmpeg
class TestWhatIsNotWhatWasAskedFor:
    def test_bytes_that_are_not_media_are_set_aside(self, folder: Path, tmp_path: Path) -> None:
        junk = tmp_path / "junk.bin"
        junk.write_bytes(b"<html>this is not a video</html>" * 4)

        outcome = fetch_one(junk, "video/mp4", folder, kind="video")

        assert isinstance(outcome, Rejected)
        assert outcome.problems[0].startswith("ffprobe cannot read 'call.mp4.part'")
        assert outcome.path.read_bytes() == junk.read_bytes()

    def test_a_still_picture_is_no_video(self, folder: Path) -> None:
        outcome = fetch_one(media().picture, "image/png", folder, PICTURE_URL, kind="video")

        assert isinstance(outcome, Rejected)
        assert outcome.problems == (
            "the server calls it 'image/png', but a video file is video/*",
            "it is a still picture or has no length, but a video was asked for",
        )
        assert outcome.path == folder / "call.png.rejected"

    def test_a_sound_is_no_video(self, folder: Path) -> None:
        outcome = fetch_one(media().tone, "audio/wav", folder, TONE_URL, kind="video")

        assert isinstance(outcome, Rejected)
        assert "it has no picture, but a video was asked for" in outcome.problems

    def test_a_playlist_under_a_media_name_is_not_read_at_all(self, folder: Path) -> None:
        playlist = media().playlist

        outcome = fetch_one(playlist, "video/mp4", folder, PLAYLIST_URL, kind="video")

        assert isinstance(outcome, Rejected)
        # Current ffmpeg takes a playlist for HLS only by its extension, older ones by content too.
        assert re.match(PLAYLIST_REFUSALS, outcome.problems[0])
        assert outcome.path.read_bytes() == playlist.read_bytes()

    def test_a_clip_cut_short_in_transit_is_set_aside(self, folder: Path, tmp_path: Path) -> None:
        cut = tmp_path / "cut.bin"
        cut.write_bytes(media().clip.read_bytes()[:6000])

        outcome = fetch_one(cut, "video/mp4", folder, kind="video")

        assert isinstance(outcome, Rejected)
        assert outcome.problems[0].startswith("ffprobe cannot read 'call.mp4.part'")
        assert outcome.size == 6000


@requires_ffmpeg
class TestOtherKinds:
    def test_a_picture_is_kept_for_an_image(self, folder: Path) -> None:
        outcome = fetch_one(media().picture, "image/png", folder, PICTURE_URL, kind="image")

        assert isinstance(outcome, Fetched)
        assert (outcome.probe.width, outcome.probe.height) == (64, 48)
        assert outcome.probe.duration_s is None

    def test_a_tone_is_kept_for_speech(self, folder: Path) -> None:
        outcome = fetch_one(media().tone, "audio/wav", folder, TONE_URL, kind="speech")

        assert isinstance(outcome, Fetched)
        assert outcome.probe.has_audio
        assert not outcome.probe.has_video

    def test_a_song_with_cover_art_is_kept_for_music(self, folder: Path) -> None:
        outcome = fetch_one(media().covered_song, "audio/mpeg", folder, SONG_URL, kind="music")

        assert isinstance(outcome, Fetched)
        assert not outcome.probe.has_video

    def test_a_picture_is_no_music(self, folder: Path) -> None:
        outcome = fetch_one(media().picture, "image/png", folder, PICTURE_URL, kind="music")

        assert isinstance(outcome, Rejected)
        assert "it has no sound, but music was asked for" in outcome.problems

    def test_two_different_files_of_one_call_are_named_in_order(self, folder: Path) -> None:
        replies = [
            media_reply(media().clip.read_bytes(), "video/mp4"),
            media_reply(media().picture.read_bytes(), "image/png"),
        ]

        outcomes = fetch_all(replies, a_job(folder, CLIP_URL, PICTURE_URL))

        assert [type(o) for o in outcomes] == [Fetched, Fetched]
        assert sorted(path.name for path in folder.iterdir()) == ["call-1.mp4", "call-2.png"]


@requires_ffmpeg
class TestTheLastFrame:
    def test_the_frame_beside_the_video_is_the_real_last_one(
        self, folder: Path, tmp_path: Path
    ) -> None:
        reference = tmp_path / "reference.png"

        outcome = fetch_one(media().moving_clip, "video/mp4", folder, kind="video", last_frame=True)

        assert isinstance(outcome, Fetched)
        assert outcome.frame == folder / "call.last.png"
        assert outcome.frame_problem is None
        real_frame(outcome.path, 71, reference)
        assert sha256_of(outcome.frame) == sha256_of(reference)

    def test_a_picture_has_no_last_frame_but_is_still_kept(self, folder: Path) -> None:
        outcome = fetch_one(
            media().picture, "image/png", folder, PICTURE_URL, kind="image", last_frame=True
        )

        assert isinstance(outcome, Fetched)
        assert outcome.frame is None
        assert outcome.frame_problem == "only a video has a last frame"


@requires_ffmpeg
class TestWhatIsRefusedBeforeTheNetwork:
    def test_a_name_that_is_taken_is_refused_and_the_file_is_not_touched(
        self, folder: Path
    ) -> None:
        folder.mkdir()
        (folder / "call.mp4").write_bytes(b"mine")

        outcome = fetch_one(media().clip, "video/mp4", folder, kind="video")

        assert isinstance(outcome, Failed)
        assert outcome.refused
        assert (folder / "call.mp4").read_bytes() == b"mine"


class TestWithoutTheTools:
    def test_a_machine_without_ffprobe_is_told_before_any_link_is_used(
        self, folder: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        empty = tmp_path / "empty-path"
        empty.mkdir()
        monkeypatch.setenv("PATH", str(empty))
        transport = FakeTransport([media_reply(CLIP_BODY)])
        fetcher = Fetcher(downloader_for(transport, limits=LIMITS), SubprocessRunner())

        with pytest.raises(ToolMissingError, match="ffprobe is not on the PATH of this run"):
            fetcher.fetch(a_job(folder))

        assert transport.requests == []
        assert not folder.exists()
