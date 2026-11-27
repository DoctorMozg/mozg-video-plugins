"""A real ProRes file with PCM sound, read by the real ffprobe, at the size of a test clip."""

from __future__ import annotations

from pathlib import Path

import pytest
from dvrkit.deliver import VERTICAL_1080X1920_30, MediaFacts
from dvrkit.deliver_run import Deliverer
from dvrkit.errors import ResolveError
from dvrkit.render_facts import check_master, probe_finding
from media_files import requires_ffmpeg
from render_docs import codes_of, make_master, tiny_timeline


@requires_ffmpeg
class TestRealMaster:
    @staticmethod
    def read(path: Path) -> MediaFacts:
        return Deliverer(VERTICAL_1080X1920_30).probe(path)

    def test_a_master_made_the_way_resolve_makes_it_passes(self, tmp_path: Path) -> None:
        facts = self.read(make_master(tmp_path))

        assert check_master(tiny_timeline(), facts) == []

    def test_the_frame_count_of_the_timeline_is_held_against_the_file(self, tmp_path: Path) -> None:
        facts = self.read(make_master(tmp_path))

        assert codes_of(tiny_timeline(frames=32), facts) == [
            "master_length",
            "master_sound_length",
            "master_duration",
        ]

    def test_a_file_without_sound_is_told_from_one_that_cannot_be_read(
        self, tmp_path: Path
    ) -> None:
        silent = make_master(tmp_path, "silent.mov", audio_codec=None)
        broken = tmp_path / "broken.mov"
        broken.write_bytes(b"not a movie")

        with pytest.raises(ResolveError) as no_sound:
            self.read(silent)
        with pytest.raises(ResolveError) as unreadable:
            self.read(broken)

        assert probe_finding(no_sound.value).code == "master_no_sound"
        assert probe_finding(unreadable.value).code == "master_unreadable"

    def test_sound_that_fell_back_to_16_bit_is_found(self, tmp_path: Path) -> None:
        facts = self.read(make_master(tmp_path, audio_codec="pcm_s16le"))

        assert codes_of(tiny_timeline(), facts) == ["master_sound"]

    def test_the_tags_of_the_measured_space_are_held_and_others_are_not(
        self, tmp_path: Path
    ) -> None:
        facts = self.read(make_master(tmp_path, colour=("bt2020", "arib-std-b67", "bt2020nc")))

        assert codes_of(tiny_timeline(), facts) == ["master_colour"]
        assert codes_of(tiny_timeline(output_space="Rec.2020"), facts) == []

    @pytest.mark.parametrize("frames", [2, 30, 299])
    def test_an_ntsc_master_of_any_length_passes_whatever_ffmpeg_rounds_its_sound_to(
        self, tmp_path: Path, frames: int
    ) -> None:
        clip = make_master(tmp_path, frames=frames, rate="30000/1001")

        facts = self.read(clip)

        assert check_master(tiny_timeline(rate=29.97, frames=frames), facts) == []
