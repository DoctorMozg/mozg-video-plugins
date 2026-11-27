"""Uploading with the real ffprobe on tiny files, served by a fake PUT transport."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from fal_fetch_docs import FakeReply, media, requires_ffmpeg
from fal_upload_docs import FAL_URL, PuttingTransport, a_file, putting
from falkit.fetch_process import SubprocessRunner
from falkit.upload import Uploaded, Uploader, UploadJob, UploadRefusedError

REFUSED = r"^only a picture, a video or a sound is uploaded, and "


def upload(path: Path, transport: PuttingTransport | None = None) -> Uploaded:
    sender = transport or putting(FakeReply(200))
    return Uploader(sender, SubprocessRunner()).upload(UploadJob(path, FAL_URL))


@requires_ffmpeg
class TestMediaThatIsSent:
    def test_a_clip_goes_whole_and_is_described_by_what_ffprobe_saw(self) -> None:
        clip = media().clip
        transport = putting(FakeReply(200))

        uploaded = upload(clip, transport)

        assert transport.puts[0].body == clip.read_bytes()
        assert uploaded.sha256 == hashlib.sha256(clip.read_bytes()).hexdigest()
        probe = uploaded.probe
        assert (probe.has_video, probe.has_audio) == (True, True)
        assert (probe.width, probe.height) == (128, 72)
        assert probe.duration_s == pytest.approx(1.0, abs=0.2)

    @pytest.mark.parametrize(
        ("name", "has_video", "has_audio"),
        [
            ("silent_clip", True, False),
            ("picture", True, False),
            ("tone", False, True),
            ("song", False, True),
            ("covered_song", False, True),
        ],
    )
    def test_pictures_and_sounds_are_media_too(
        self, name: str, has_video: bool, has_audio: bool
    ) -> None:
        path: Path = getattr(media(), name)
        transport = putting(FakeReply(200))

        uploaded = upload(path, transport)

        assert (uploaded.probe.has_video, uploaded.probe.has_audio) == (has_video, has_audio)
        assert transport.puts[0].body == path.read_bytes()
        assert transport.puts[0].length == path.stat().st_size


@requires_ffmpeg
class TestWhatIsNotMedia:
    def test_text_under_a_media_name_is_refused_and_nothing_is_sent(self, tmp_path: Path) -> None:
        notes = a_file(tmp_path, b"private notes\n" * 50, "clip.mp4")
        transport = putting()

        with pytest.raises(UploadRefusedError, match=REFUSED + "ffprobe cannot read 'clip.mp4'"):
            upload(notes, transport)

        assert transport.puts == []

    def test_a_playlist_is_refused_because_it_names_other_files(self) -> None:
        transport = putting()

        with pytest.raises(UploadRefusedError, match=REFUSED + ".*hls list that points at other"):
            upload(media().playlist, transport)

        assert transport.puts == []

    def test_a_list_of_files_to_join_is_refused_whatever_ffprobe_makes_of_it(
        self, tmp_path: Path
    ) -> None:
        concat = a_file(tmp_path, b"ffconcat version 1.0\nfile '/etc/hostname'\n", "list.txt")
        transport = putting()

        with pytest.raises(UploadRefusedError, match=REFUSED):
            upload(concat, transport)

        assert transport.puts == []

    def test_a_clip_cut_short_is_refused(self, tmp_path: Path) -> None:
        cut = a_file(tmp_path, media().clip.read_bytes()[:6000], "cut.mp4")
        transport = putting()

        with pytest.raises(UploadRefusedError, match=REFUSED + "ffprobe cannot read 'cut.mp4'"):
            upload(cut, transport)

        assert transport.puts == []

    def test_an_empty_file_is_refused_before_ffprobe_is_asked(self, tmp_path: Path) -> None:
        empty = a_file(tmp_path, b"", "empty.mp4")

        with pytest.raises(UploadRefusedError, match="is empty"):
            upload(empty)
