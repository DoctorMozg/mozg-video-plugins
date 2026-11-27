"""The cutter against the real ffmpeg and ffprobe: what its flags do to real files."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from fal_cut_docs import fetched
from fal_cut_docs import folder as folder  # the fixture
from fal_exif_docs import LATITUDE, LONGITUDE, ExifSpec, chunk, exif_segment
from fal_fetch_docs import media, requires_ffmpeg
from falkit.fetch_probe import Inspection, inspect_file
from falkit.fetch_process import SubprocessRunner
from falkit.media_cut import CutError, MediaCutter
from falkit.media_exif import carries_position
from falkit.media_files import sha256_of
from falkit.media_kinds import PICTURE, SOUND, VIDEO, kind_of
from falkit.media_places import places_in

pytestmark = requires_ffmpeg

PLACE = "+37.3349-122.0090/"
PLACED = ExifSpec(gps=(LATITUDE, LONGITUDE), orientation=1)
LIMIT = 90_000_000
RUNNER = SubprocessRunner()


@pytest.fixture
def cutter(folder: Path) -> MediaCutter:
    return MediaCutter(RUNNER, folder)


def seen(path: Path) -> Inspection:
    return inspect_file(path, RUNNER)


def decodes(path: Path) -> bool:
    """Whether ffmpeg can read every frame and sample of the file without a complaint."""
    command = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-f", "null", "-"]
    done = RUNNER.run(command, 60)
    return done.returncode == 0 and not done.stderr.strip()


def remux(source: Path, target: Path, *options: str) -> Path:
    """The same streams under another container, with a place written into its tags."""
    command = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(source), *options, str(target)]
    subprocess.run(command, check=True, stdin=subprocess.DEVNULL, timeout=60)
    return target


class TestATailOfARealVideo:
    def test_the_cut_is_a_silent_video_of_the_length_asked_for(self, cutter: MediaCutter) -> None:
        made = cutter.cut_tail(fetched(media().moving_clip), "clip", 2)

        found = seen(made.path)
        assert kind_of(found) == VIDEO
        assert found.probe.duration_s == pytest.approx(2.0, abs=0.1)
        assert (found.probe.width, found.probe.height, found.probe.has_audio) == (96, 54, False)
        assert decodes(made.path)

    def test_the_sound_of_the_source_is_left_out(self, cutter: MediaCutter) -> None:
        assert seen(media().clip).probe.has_audio

        made = cutter.cut_tail(fetched(media().clip), "clip", 1)

        assert not seen(made.path).probe.has_audio

    def test_the_same_tail_cut_again_is_the_same_bytes(self, cutter: MediaCutter) -> None:
        source = fetched(media().moving_clip)

        first = cutter.cut_tail(source, "clip", 2)
        second = cutter.cut_tail(source, "clip", 2)

        assert first.record == second.record

    def test_a_tail_longer_than_the_video_is_refused(self, cutter: MediaCutter) -> None:
        with pytest.raises(CutError, match=r"lasts 3.00 s"):
            cutter.cut_tail(fetched(media().moving_clip), "clip", 10)

    def test_a_sound_has_no_end_to_cut(self, cutter: MediaCutter) -> None:
        with pytest.raises(CutError, match=r"is no video that has a length"):
            cutter.cut_tail(fetched(media().tone), "clip", 1)


class TestACopyOfARealVideoOrSound:
    def test_a_located_video_comes_back_without_its_place_and_still_plays(
        self, cutter: MediaCutter
    ) -> None:
        located = media().located_clip
        assert seen(located).location_tags

        copy = cutter.clean_copy(located)

        found = seen(copy.path)
        assert (found.location_tags, kind_of(found)) == ((), VIDEO)
        assert found.probe.duration_s == pytest.approx(seen(located).probe.duration_s, abs=0.05)
        assert decodes(copy.path)

    def test_the_original_is_left_as_it_was(self, cutter: MediaCutter) -> None:
        located = media().located_clip
        before = sha256_of(located)

        cutter.clean_copy(located)

        assert sha256_of(located) == before

    @pytest.mark.parametrize(
        ("name", "source", "options"),
        [
            ("with.mov", "located_clip", ("-c", "copy", "-metadata", f"location={PLACE}")),
            ("with.mkv", "located_clip", ("-c", "copy", "-metadata", f"location={PLACE}")),
            ("with.m4a", "tone", ("-c:a", "aac", "-metadata", f"location={PLACE}")),
            ("with.flac", "tone", ("-c:a", "flac", "-metadata", f"location={PLACE}")),
            ("with.mp3", "song", ("-c", "copy", "-metadata", f"location={PLACE}")),
        ],
    )
    def test_every_container_loses_its_place_and_keeps_its_streams(
        self, cutter: MediaCutter, tmp_path: Path, name: str, source: str, options: tuple[str, ...]
    ) -> None:
        original = remux(getattr(media(), source), tmp_path / name, *options)
        assert seen(original).location_tags

        copy = cutter.clean_copy(original)

        found = seen(copy.path)
        assert found.location_tags == ()
        assert kind_of(found) == kind_of(seen(original))
        assert decodes(copy.path)

    def test_a_sound_with_cover_art_loses_the_cover(self, cutter: MediaCutter) -> None:
        covered = media().covered_song
        assert seen(covered).probe.format_name == "mp3"

        copy = cutter.clean_copy(covered)

        found = seen(copy.path)
        assert (kind_of(found), found.probe.has_video) == (SOUND, False)


class TestACopyOfARealPicture:
    @staticmethod
    def with_exif(picture: bytes, exif: bytes) -> bytes:
        """A JPEG with an EXIF segment put right behind its start-of-image marker."""
        return picture[:2] + exif_segment(exif) + picture[2:]

    def test_a_jpeg_with_a_position_comes_back_without_it_and_still_shows(
        self, cutter: MediaCutter, tmp_path: Path
    ) -> None:
        located = tmp_path / "located.jpg"
        located.write_bytes(self.with_exif(media().jpeg.read_bytes(), PLACED.block()))
        assert carries_position(located.read_bytes())

        copy = cutter.clean_copy(located)

        found = seen(copy.path)
        assert (kind_of(found), found.probe.width, found.probe.height) == (PICTURE, 64, 48)
        assert places_in(copy.path, found, LIMIT) == ""
        assert decodes(copy.path)

    def test_a_png_with_a_position_comes_back_without_it_and_still_shows(
        self, cutter: MediaCutter, tmp_path: Path
    ) -> None:
        plain = media().picture.read_bytes()
        header_end = 8 + 12 + 13
        located = tmp_path / "located.png"
        located.write_bytes(
            plain[:header_end] + chunk(b"eXIf", PLACED.block()) + plain[header_end:]
        )
        assert carries_position(located.read_bytes())

        copy = cutter.clean_copy(located)

        found = seen(copy.path)
        assert (kind_of(found), found.probe.width, found.probe.height) == (PICTURE, 64, 48)
        assert places_in(copy.path, found, LIMIT) == ""
        assert decodes(copy.path)

    def test_a_text_file_under_the_name_of_a_picture_is_refused(
        self, cutter: MediaCutter, tmp_path: Path
    ) -> None:
        notes = tmp_path / "notes.png"
        notes.write_text("not a picture at all", encoding="utf-8")

        with pytest.raises(CutError, match=r"is no picture, video or sound"):
            cutter.clean_copy(notes)
