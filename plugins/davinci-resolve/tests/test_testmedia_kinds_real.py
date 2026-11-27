"""Real clips keep the claims of their kinds, checked by an ffprobe reading written apart."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest
from dvrkit.testmedia_kinds import (
    AIGC_KEY,
    AIGC_VALUE,
    AUDIO_OFFSET_TOLERANCE_S,
    DRIFT_FPS_RANGE,
    Scale,
    kind_named,
    plan_clip,
)
from media_files import requires_ffmpeg
from testmedia_docs import (
    AUDIO_CLAIMS,
    TASK_KINDS,
    ClipShelf,
    gray_frames,
    integrated_lufs,
    probe_clip,
)

PLAIN = kind_named("plain-24n1")


@pytest.fixture(scope="module")
def shelf(tmp_path_factory: pytest.TempPathFactory) -> ClipShelf:
    return ClipShelf(tmp_path_factory.mktemp("kinds"))


@requires_ffmpeg
class TestRealClipsKeepTheirClaims:
    @pytest.mark.parametrize("name", TASK_KINDS)
    def test_the_picture_is_what_the_kind_says(self, shelf: ClipShelf, name: str) -> None:
        expected = plan_clip(kind_named(name), Scale.SMALL).expected()

        video = probe_clip(shelf.clip(name)).video

        assert video["codec_name"] == expected.video_codec
        assert video["profile"] == expected.profile
        assert video["pix_fmt"] == expected.pix_fmt
        assert (video["width"], video["height"]) == (expected.width, expected.height)
        assert video["r_frame_rate"] == expected.r_frame_rate
        assert int(video["nb_frames"]) == expected.frames

    @pytest.mark.parametrize("name", [name for name in TASK_KINDS if name != "damaged"])
    def test_every_frame_decodes(self, shelf: ClipShelf, name: str) -> None:
        expected = plan_clip(kind_named(name), Scale.SMALL).expected()

        assert int(probe_clip(shelf.clip(name)).video["nb_read_frames"]) == expected.frames

    @pytest.mark.parametrize(
        "name", [name for name in TASK_KINDS if name not in ("drift", "damaged")]
    )
    def test_the_average_rate_is_the_container_rate(self, shelf: ClipShelf, name: str) -> None:
        video = probe_clip(shelf.clip(name)).video

        assert video["avg_frame_rate"] == video["r_frame_rate"]

    @pytest.mark.parametrize("name", TASK_KINDS)
    def test_the_pixels_are_square(self, shelf: ClipShelf, name: str) -> None:
        assert probe_clip(shelf.clip(name)).video["sample_aspect_ratio"] == "1:1"

    @pytest.mark.parametrize("scale", [Scale.SMALL, Scale.FULL])
    def test_the_camera_clip_keeps_square_pixels_through_its_zoom_at_any_size(
        self, tmp_path_factory: pytest.TempPathFactory, scale: Scale
    ) -> None:
        folder = ClipShelf(tmp_path_factory.mktemp("camera"))

        video = probe_clip(folder.clip("footage-like", scale)).video

        assert video["sample_aspect_ratio"] == "1:1"

    def test_the_drifting_clip_keeps_24_but_averages_below_it(self, shelf: ClipShelf) -> None:
        video = probe_clip(shelf.clip("drift")).video
        average = float(Fraction(video["avg_frame_rate"]))

        assert video["r_frame_rate"] == "24/1"
        assert DRIFT_FPS_RANGE[0] <= average <= DRIFT_FPS_RANGE[1]
        assert int(video["nb_read_frames"]) == 25

    @pytest.mark.parametrize("seconds", [0.5, 1, 4, 10])
    def test_the_drifting_average_holds_at_any_length(
        self, tmp_path_factory: pytest.TempPathFactory, seconds: float
    ) -> None:
        folder = ClipShelf(tmp_path_factory.mktemp("drift"))

        video = probe_clip(folder.clip("drift", Scale.SMALL, seconds)).video
        average = float(Fraction(video["avg_frame_rate"]))

        assert video["r_frame_rate"] == "24/1"
        assert DRIFT_FPS_RANGE[0] <= average <= DRIFT_FPS_RANGE[1]

    @pytest.mark.parametrize("name", TASK_KINDS)
    def test_the_colour_tags_are_there_or_not_there(self, shelf: ClipShelf, name: str) -> None:
        video = probe_clip(shelf.clip(name)).video
        expected = plan_clip(kind_named(name), Scale.SMALL).expected().colour

        found = tuple(
            video.get(key)
            for key in ("color_range", "color_space", "color_transfer", "color_primaries")
        )

        assert found == (expected or (None, None, None, None))

    @pytest.mark.parametrize("name", TASK_KINDS)
    def test_the_audio_is_what_the_kind_says(self, shelf: ClipShelf, name: str) -> None:
        audio = probe_clip(shelf.clip(name)).audio
        claim = AUDIO_CLAIMS[name]

        assert (audio is None) == (claim is None)

    @pytest.mark.parametrize("name", [name for name in TASK_KINDS if AUDIO_CLAIMS[name]])
    def test_the_audio_format_and_length_offset(self, shelf: ClipShelf, name: str) -> None:
        probed = probe_clip(shelf.clip(name))
        claim = AUDIO_CLAIMS[name]
        assert probed.audio is not None
        assert claim is not None

        assert probed.audio["codec_name"] == "aac"
        assert (int(probed.audio["sample_rate"]), probed.audio["channels"]) == claim[:2]
        assert probed.audio_offset_s == pytest.approx(claim[2], abs=AUDIO_OFFSET_TOLERANCE_S)

    def test_the_two_offset_kinds_differ_from_the_plain_clip_by_their_defect(
        self, shelf: ClipShelf
    ) -> None:
        plain = probe_clip(shelf.clip("plain-24n1")).audio_offset_s
        long = probe_clip(shelf.clip("audio-long")).audio_offset_s
        short = probe_clip(shelf.clip("audio-short")).audio_offset_s

        assert long - plain == pytest.approx(0.199, abs=0.005)
        assert short - plain == pytest.approx(-0.087, abs=0.005)

    def test_the_container_tag_survives_with_its_exact_value(self, shelf: ClipShelf) -> None:
        assert probe_clip(shelf.clip("aigc-tag")).tags[AIGC_KEY] == AIGC_VALUE

    @pytest.mark.parametrize("name", [name for name in TASK_KINDS if name != "aigc-tag"])
    def test_no_other_kind_carries_the_aigc_tag(self, shelf: ClipShelf, name: str) -> None:
        assert AIGC_KEY not in probe_clip(shelf.clip(name)).tags

    def test_the_damaged_clip_opens_but_decodes_fewer_frames_than_it_claims(
        self, shelf: ClipShelf
    ) -> None:
        probed = probe_clip(shelf.clip("damaged"))

        assert probed.returncode == 0
        assert int(probed.video["nb_frames"]) == 25
        assert 1 <= int(probed.video["nb_read_frames"]) < 25
        assert probed.stderr.strip() != ""

    def test_a_full_size_clip_is_small_enough_for_a_scarce_disk(
        self, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        folder = ClipShelf(tmp_path_factory.mktemp("full"))

        size = folder.clip("plain-24n1", Scale.FULL).stat().st_size

        assert 20_000 < size < 1_000_000

    @pytest.mark.parametrize("name", [name for name in TASK_KINDS if name != "damaged"])
    def test_the_picture_moves_slowly_without_flashes_or_cuts(
        self, shelf: ClipShelf, name: str
    ) -> None:
        plan = plan_clip(kind_named(name), Scale.SMALL)
        frames = gray_frames(shelf.clip(name), list(range(plan.frames)), plan.size)

        steps = abs(frames[1:] - frames[:-1]).mean(axis=(1, 2))
        brightness_jumps = abs(frames.mean(axis=(1, 2))[1:] - frames.mean(axis=(1, 2))[:-1])

        assert brightness_jumps.max() < 1.0
        # A camera sways, so its steps are larger; a cut would change the whole picture at once.
        assert steps.max() < (12.0 if plan.kind.handheld else 1.0)

    def test_the_picture_is_not_frozen(self, shelf: ClipShelf) -> None:
        plan = plan_clip(PLAIN, Scale.SMALL)
        frames = gray_frames(shelf.clip("plain-24n1"), [0, plan.frames - 1], plan.size)

        assert abs(frames[1] - frames[0]).mean() > 0.5

    @pytest.mark.parametrize("name", ["plain-24n1", "aac-32k-mono"])
    def test_the_sound_is_a_quiet_pad_at_about_minus_26_lufs(
        self, shelf: ClipShelf, name: str
    ) -> None:
        assert integrated_lufs(shelf.clip(name)) == pytest.approx(-26.0, abs=1.5)

    def test_a_path_with_spaces_and_unicode_is_fine(self, tmp_path: Path) -> None:
        folder = tmp_path / "séquence one"
        folder.mkdir()

        assert probe_clip(ClipShelf(folder).clip("silent")).returncode == 0
