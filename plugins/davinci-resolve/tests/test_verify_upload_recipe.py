"""The three delivery folder platforms hold a file to the recipe's size, pixel shape and rate."""

from __future__ import annotations

import re
import subprocess
from datetime import date
from pathlib import Path

import pytest
import verify_docs as vd
from dvrkit.deliver_cli import main
from dvrkit.platform_specs import PLATFORMS, UPLOAD_PLATFORMS, PlatformSpecs
from dvrkit.probe import Rate
from dvrkit.verify_claims import Claims
from dvrkit.verify_model import Level, Measures, Verdict
from dvrkit.verify_run import Services, verify_file
from media_files import requires_ffmpeg
from test_deliver_platform_real import NO_RESERVE, make_master

DAY = date(2026, 11, 8)
SPECS = PlatformSpecs.load()
NTSC = Rate(30000, 1001)


def verdict_of(platform: str, on: Measures) -> Verdict:
    services = Services(lambda path: on, lambda: SPECS, lambda: DAY)
    return verify_file(Path("final.mp4"), platform, Claims(), services)


def findings_of(verdict: Verdict, check_id: str) -> dict[str, Level]:
    check = next(each for each in verdict.checks if each.id == check_id)
    return {finding.code: finding.level for finding in check.findings}


def with_video(**changes: object) -> Measures:
    return vd.measures(facts=vd.facts_with(changes))


@pytest.mark.parametrize("platform", UPLOAD_PLATFORMS)
class TestOneRulePerLessonOfTheDeliveryRecipe:
    def test_a_file_of_the_recipe_passes_the_picture_check(self, platform: str) -> None:
        found = findings_of(verdict_of(platform, vd.measures()), "video")

        assert Level.FAIL not in found.values()

    def test_a_post_pass_at_29_97_fps_is_refused(self, platform: str) -> None:
        verdict = verdict_of(platform, with_video(r_frame_rate=NTSC, avg_frame_rate=NTSC))

        assert findings_of(verdict, "video")["fps"] is Level.FAIL

    def test_a_pixel_shape_that_is_not_square_is_refused(self, platform: str) -> None:
        verdict = verdict_of(platform, with_video(sample_aspect_ratio=Rate(81, 80)))

        assert findings_of(verdict, "video")["pixel_aspect"] is Level.FAIL

    @pytest.mark.parametrize(("width", "height"), [(1080, 1914), (720, 1280), (1088, 1920)])
    def test_a_size_that_is_not_exactly_1080_by_1920_is_refused(
        self, platform: str, width: int, height: int
    ) -> None:
        verdict = verdict_of(platform, with_video(width=width, height=height))

        assert findings_of(verdict, "video")["size"] is Level.FAIL


@pytest.mark.parametrize("platform", UPLOAD_PLATFORMS)
def test_a_picture_that_outlasts_its_sound_is_refused(platform: str) -> None:
    # The looped still of an overlay without shortest=1 keeps the video running on. TikTok's page
    # states no audio row, so the recipe's audio rows are what let its audio check say this.
    verdict = verdict_of(platform, vd.measures(facts=vd.facts_with({"duration_s": 5.0})))

    assert findings_of(verdict, "audio")["av_sync"] is Level.FAIL


class TestOtherPlatformsStayAsTheirPagesSayThem:
    @pytest.mark.parametrize("platform", [p for p in PLATFORMS if p not in UPLOAD_PLATFORMS])
    def test_their_rows_are_not_extended(self, platform: str) -> None:
        assert SPECS.judged_preset(platform).rows == SPECS.platform(platform).rows

    @pytest.mark.parametrize("platform", UPLOAD_PLATFORMS)
    def test_the_recipe_rows_are_added_to_the_platforms_own(self, platform: str) -> None:
        own = {row.id for row in SPECS.platform(platform).rows}
        added = {row.field for row in SPECS.judged_preset(platform).rows if row.id not in own}

        assert added <= {
            "size",
            "pixel_aspect_ratio",
            "fps_range",
            "frame_rate_mode",
            "audio_codecs",
            "audio_profile",
            "audio_sample_rates",
            "audio_channels",
            "audio_bitrate_min",
        }
        assert "size" in added

    def test_tiktok_gets_the_recipes_audio_rows_because_its_page_states_none(self) -> None:
        added = {row.field for row in SPECS.judged_preset("tiktok").rows}

        assert {"audio_codecs", "audio_sample_rates", "audio_channels"} <= added

    def test_a_platform_that_states_an_audio_field_keeps_only_its_own_row(self) -> None:
        rows = [row for row in SPECS.judged_preset("youtube_shorts").rows]

        codec_rows = [row for row in rows if row.field == "audio_codecs"]
        assert len(codec_rows) == 1


@requires_ffmpeg
def test_a_master_with_non_square_pixels_fails_its_delivery_for_tiktok(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    master = make_master(tmp_path / "master.mov")
    skewed = tmp_path / "skewed.mov"
    command = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(master), "-vf", "setsar=81/80"]
    subprocess.run([*command, "-c:a", "copy", str(skewed)], check=True, timeout=60)

    code = main([str(skewed), str(tmp_path / "out.mp4"), "--platform", "tiktok", *NO_RESERVE])

    shown = capsys.readouterr().out
    assert code == 1
    wanted = r"^FAIL video: pixel aspect ratio 81:80, wanted 1:1"
    assert re.search(wanted, shown, re.MULTILINE), shown
