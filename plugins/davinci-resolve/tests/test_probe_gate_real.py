"""The gate on real tiny files: what ffprobe prints for each defect, run through the rules."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from dvrkit.probe import MediaProber
from dvrkit.probe_rules import Expectation
from media_files import ClipSpec, make_clip, requires_ffmpeg
from probe_docs import remux_with_rotation, truncated_copy
from rules_docs import codes


@pytest.fixture(scope="session")
def real(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """Tiny real files that carry the defects the rules look for, made once."""
    folder = tmp_path_factory.mktemp("rule_clips")
    plain = make_clip(folder, ClipSpec(name="plain.mp4"))
    fast = make_clip(
        folder, ClipSpec(name="fast.mp4", frames=96, output_args=("-movflags", "+faststart"))
    )
    # A gap in the timestamps leaves the container rate at 24 while the average falls to 23.5.
    gap = "setpts='PTS+if(gte(N,24),0.05/TB,0)'"
    crop = "format=yuv444p,crop=65:37"
    interlaced = ("-flags", "+ildct+ilme", "-x264-params", "tff=1:interlaced=1")
    generator = ClipSpec(
        name="generator.mp4", frames=25, audio_codec="aac", audio_rate=32000, audio_channels=1
    )
    return {
        "plain": plain,
        "generator": make_clip(folder, generator),
        "tagged": make_clip(
            folder, ClipSpec(name="tagged.mp4", colour=("bt709", "bt709", "bt709"))
        ),
        "drifted": make_clip(
            folder,
            ClipSpec(name="drifted.mp4", frames=48, video_args=("-vf", gap, "-fps_mode", "vfr")),
        ),
        "odd": make_clip(
            folder,
            ClipSpec(name="odd.mp4", size=(66, 38), pix_fmt="yuv444p", video_args=("-vf", crop)),
        ),
        "interlaced": make_clip(folder, ClipSpec(name="interlaced.mp4", video_args=interlaced)),
        "hdr": make_clip(
            folder, ClipSpec(name="hdr.mp4", colour=("bt2020", "smpte2084", "bt2020nc"))
        ),
        "turned": remux_with_rotation(plain, "turned.mp4", 270),
        "cut": truncated_copy(fast, "cut.mp4", 0.75),
        "png": make_clip(
            folder, ClipSpec(name="still.png", frames=1, video_codec="png", pix_fmt="rgb24")
        ),
        "flac": make_clip(
            folder, ClipSpec(name="song.flac", audio_codec="flac", output_args=("-vn",))
        ),
    }


def gate_real(path: Path, **changes: Any) -> list[str]:  # noqa: ANN401
    """The codes a real file earns against a 1 s, 24 fps, 64x36 shot with these changes."""
    plan = replace(Expectation(planned_s=1.0, fps=24.0, size=(64, 36)), **changes)
    return codes(MediaProber().probe(path), plan)


@requires_ffmpeg
class TestRealFiles:
    def test_a_tagged_clip_of_the_planned_length_and_size_earns_nothing(
        self, real: dict[str, Path]
    ) -> None:
        assert gate_real(real["tagged"]) == []

    def test_an_untagged_clip_is_told_so(self, real: dict[str, Path]) -> None:
        assert gate_real(real["plain"]) == ["colour_untagged"]

    def test_a_generator_clip_of_25_frames_with_aac_at_32_khz_is_flagged_for_its_sound(
        self, real: dict[str, Path]
    ) -> None:
        found = gate_real(real["generator"], audio_content="ambience")

        assert found == ["colour_untagged", "aac_audio", "audio_rate"]

    def test_a_drifted_clip_is_flagged(self, real: dict[str, Path]) -> None:
        assert gate_real(real["drifted"], planned_s=2.0) == ["frame_rate_drift", "colour_untagged"]

    def test_a_clip_planned_at_another_length_fails(self, real: dict[str, Path]) -> None:
        assert gate_real(real["tagged"], planned_s=2.0) == ["frames_off_plan"]

    def test_an_odd_size_is_flagged(self, real: dict[str, Path]) -> None:
        found = gate_real(real["odd"])

        assert found == ["size_nonstandard", "size_odd", "aspect_differs", "colour_untagged"]

    def test_a_turned_clip_is_flagged(self, real: dict[str, Path]) -> None:
        found = gate_real(real["turned"], size=(36, 64))

        assert found == ["colour_untagged", "rotated"]

    def test_an_interlaced_clip_is_flagged(self, real: dict[str, Path]) -> None:
        assert gate_real(real["interlaced"]) == ["colour_untagged", "interlaced"]

    def test_an_hdr_clip_is_flagged(self, real: dict[str, Path]) -> None:
        assert gate_real(real["hdr"]) == ["colour_hdr"]

    def test_a_cut_off_file_is_flagged_for_its_claim_and_its_length(
        self, real: dict[str, Path]
    ) -> None:
        found = gate_real(real["cut"], planned_s=4.0)

        assert found == ["frames_off_plan", "colour_untagged", "frame_count_claim"]

    def test_a_picture_file_fails_for_a_generated_shot_and_passes_for_a_still(
        self, real: dict[str, Path]
    ) -> None:
        assert gate_real(real["png"]) == ["no_video"]
        assert gate_real(real["png"], origin="still", size=(64, 36)) == []

    def test_a_sound_file_fails(self, real: dict[str, Path]) -> None:
        assert gate_real(real["flac"]) == ["no_video"]
