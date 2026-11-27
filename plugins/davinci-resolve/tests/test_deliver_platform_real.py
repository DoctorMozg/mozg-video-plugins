"""dvr-deliver --platform on the real ffmpeg: a tiny master through each shipped preset."""

from __future__ import annotations

import json
import subprocess
from datetime import date
from pathlib import Path

import pytest
from deliver_docs import folder_names
from dvrkit.deliver import DeliveryError, MasterFormatError
from dvrkit.deliver_cli import main
from dvrkit.deliver_platform import accepted_format
from dvrkit.deliver_platform_model import PlatformReport, PlatformRequest
from dvrkit.deliver_platform_run import DeliveryTools, PlatformDeliverer
from dvrkit.mp4_boxes import Mp4BoxWalker
from dvrkit.platform_specs import PLATFORMS, PlatformSpecs
from dvrkit.probe import Rate
from dvrkit.verify_model import Level
from dvrkit.verify_readers import FileMeasures
from dvrkit.verify_ruling import range_text
from dvrkit.verify_run import Services
from media_files import requires_ffmpeg

# One day after the shipped rows were verified, so that the preset is never stale in a run.
TODAY = date(2026, 10, 20)
SECONDS = 3.4
# The audio floor every shipped preset or the master recipe states.
AUDIO_FLOOR = 128_000
# Pink noise at a level a limiter and a gain can work on; flat grey keeps the picture tiny.
SOUNDS = {
    "noise": "anoisesrc=d={s}:c=pink:r=48000:a=0.3:seed=7,aformat=channel_layouts=stereo",
    "silence": "anullsrc=r=48000:cl=stereo:d={s}",
    "none": "",
}
# What the shipped rows of 2026-10-19 make of a 1080x1920 picture at 30 fps: the findings that
# warn, each with the pages that state the limit it breaks. No check fails.
WARNED = {
    "instagram_reels": [],
    "facebook_reels": [],
    "tiktok": [],
    "youtube_shorts": [],
    "x": [("size_max", ("S21", "S22"))],
    "linkedin": [("fps", ("S23", "S24"))],
}
# The space guard has its own tests on a fake disk; here a full disk must not fail a real encode.
NO_RESERVE = ("--min-free-gib", "0")


def run(command: list[str]) -> None:
    subprocess.run(command, capture_output=True, check=True, stdin=subprocess.DEVNULL, timeout=60)


def make_master(
    path: Path, *, sound: str = "noise", fps: int = 30, seconds: float = SECONDS
) -> Path:
    """A grey 1080x1920 master tagged the way Resolve tags its own: a gamma 2.2 transfer."""
    command = ["ffmpeg", "-nostdin", "-v", "error", "-y"]
    command += ["-f", "lavfi", "-i", f"color=c=gray:s=1080x1920:r={fps}:d={seconds}"]
    if SOUNDS[sound]:
        command += ["-f", "lavfi", "-i", SOUNDS[sound].format(s=seconds)]
    command += ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", "-pix_fmt", "yuv420p"]
    command += ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "gamma22"]
    command += [
        "-color_range",
        "tv",
        *(["-c:a", "aac", "-b:a", "256k"] if SOUNDS[sound] else ["-an"]),
    ]
    run([*command, str(path)])
    return path


def real_deliverer() -> PlatformDeliverer:
    return PlatformDeliverer(DeliveryTools(services=Services(today=lambda: TODAY)))


def request_for(
    master: Path, platform: str, folder: Path, name: str | None = None
) -> PlatformRequest:
    stem = name or platform
    out, cover = folder / f"{stem}.mp4", folder / f"{stem}.png"
    return PlatformRequest(master, out, cover, platform, min_free_gib=0)


@pytest.fixture(scope="module")
def folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("platform_delivery")


@pytest.fixture(scope="module")
def master(folder: Path) -> Path:
    return make_master(folder / "master.mov")


@pytest.fixture(scope="module")
def reports(folder: Path, master: Path) -> dict[str, PlatformReport]:
    deliverer = real_deliverer()
    return {name: deliverer.deliver(request_for(master, name, folder)) for name in PLATFORMS}


def measured(report: PlatformReport) -> FileMeasures:
    return FileMeasures(report.request.out)


@requires_ffmpeg
class TestEveryShippedPreset:
    @pytest.mark.parametrize("platform", PLATFORMS)
    def test_no_preset_fails_the_file_that_was_cut_for_it(
        self, reports: dict[str, PlatformReport], platform: str
    ) -> None:
        report = reports[platform]

        assert report.failed_checks == ()
        assert report.ok is True
        assert report.delivery.problems == []

    @pytest.mark.parametrize(("platform", "warned"), WARNED.items())
    def test_only_x_and_linkedin_warn_each_for_the_limit_of_a_warn_only_row(
        self,
        reports: dict[str, PlatformReport],
        platform: str,
        warned: list[tuple[str, tuple[str, ...]]],
    ) -> None:
        findings = [
            finding
            for check in reports[platform].verdict.checks
            for finding in check.findings
            if finding.level is Level.WARN
        ]

        assert [(finding.code, finding.sources) for finding in findings] == warned

    @pytest.mark.parametrize(("platform", "warned"), WARNED.items())
    def test_a_warning_still_fails_the_strict_verdict(
        self,
        reports: dict[str, PlatformReport],
        platform: str,
        warned: list[tuple[str, tuple[str, ...]]],
    ) -> None:
        assert reports[platform].verdict.passes(strict=True) is not bool(warned)

    @pytest.mark.parametrize("platform", PLATFORMS)
    def test_the_picture_is_h264_high_at_level_4_2_progressive_and_30_fps(
        self, reports: dict[str, PlatformReport], platform: str
    ) -> None:
        video = measured(reports[platform]).facts().video

        assert video is not None
        assert (video.codec, video.profile, video.level, video.pix_fmt) == (
            "h264",
            "High",
            42,
            "yuv420p",
        )
        assert video.field_order == "progressive"
        assert video.r_frame_rate == video.avg_frame_rate == Rate(30, 1)

    @pytest.mark.parametrize("platform", PLATFORMS)
    def test_the_file_is_tagged_bt709_limited_range_whatever_the_master_said(
        self, reports: dict[str, PlatformReport], platform: str
    ) -> None:
        video = measured(reports[platform]).facts().video

        assert video is not None
        assert (video.colour_space, video.colour_transfer, video.colour_primaries) == (
            "bt709",
            "bt709",
            "bt709",
        )
        assert video.colour_range == "tv"
        assert reports[platform].plan.master.colour.transfer == "bt470m"
        assert reports[platform].plan.retags is True

    @pytest.mark.parametrize("platform", PLATFORMS)
    def test_keyframes_come_at_the_gap_of_the_preset_and_the_gop_is_closed(
        self, reports: dict[str, PlatformReport], platform: str
    ) -> None:
        gap = reports[platform].plan.recipe.spec.gop_seconds
        file = measured(reports[platform])

        assert gap is not None
        assert file.keyframes() == pytest.approx(
            tuple(i * gap for i in range(int(SECONDS / gap) + 1))
        )
        assert file.open_gop().open is False

    @pytest.mark.parametrize("platform", PLATFORMS)
    def test_the_container_is_plain_two_tracks_index_first_and_no_edit_list(
        self, reports: dict[str, PlatformReport], platform: str
    ) -> None:
        layout = Mp4BoxWalker().walk(reports[platform].request.out)

        assert layout.moov_first is True
        assert layout.edit_list_count == 0
        assert [track.kind for track in layout.tracks] == ["video", "audio"]
        assert (layout.timecode_tracks, layout.uuid_boxes) == ((), ())

    @pytest.mark.parametrize("platform", PLATFORMS)
    def test_the_sound_is_aac_lc_at_48_khz_stereo_between_the_floor_and_the_rate_asked_for(
        self, reports: dict[str, PlatformReport], platform: str
    ) -> None:
        audio = measured(reports[platform]).facts().audio
        asked = reports[platform].plan.recipe.audio_kbps * 1000

        assert audio is not None
        assert (audio.codec, audio.profile, audio.sample_rate, audio.channels) == (
            "aac",
            "LC",
            48000,
            2,
        )
        # The native encoder falls short of a high rate on noise: 384k asked, 275k written.
        assert audio is not None
        assert AUDIO_FLOOR <= (audio.bit_rate or 0) <= asked * 1.05

    @pytest.mark.parametrize("platform", PLATFORMS)
    def test_the_loudness_is_in_the_window_and_the_peaks_are_under_the_cap(
        self, reports: dict[str, PlatformReport], platform: str
    ) -> None:
        loudness = reports[platform].delivery.delivered_loudness
        spec = reports[platform].plan.recipe.spec

        assert loudness.integrated == pytest.approx(spec.target_lufs, abs=spec.lufs_tolerance)
        assert loudness.true_peak <= spec.max_true_peak

    @pytest.mark.parametrize("platform", PLATFORMS)
    def test_the_files_are_where_the_request_says_and_the_json_is_the_report(
        self, reports: dict[str, PlatformReport], platform: str
    ) -> None:
        report = reports[platform]

        assert report.request.out.is_file()
        assert report.delivery.cover.is_file()
        assert json.loads(report.as_json()) == report.as_dict()


@pytest.fixture(scope="module")
def silent_master(folder: Path) -> Path:
    return make_master(folder / "silent.mov", sound="silence")


@pytest.fixture(scope="module")
def silent_report(folder: Path, silent_master: Path) -> PlatformReport:
    return real_deliverer().deliver(request_for(silent_master, "instagram_reels", folder, "silent"))


@requires_ffmpeg
class TestSilentMaster:
    def test_it_is_delivered_but_not_ok_and_the_json_still_parses(
        self, silent_report: PlatformReport
    ) -> None:
        document = json.loads(silent_report.as_json())

        assert silent_report.ok is False
        assert silent_report.delivery.problems == [
            "integrated loudness is -70.0 LUFS, target -14 ± 1"
        ]
        assert document["delivered"]["loudness"] == {
            "integrated_lufs": -70.0,
            "true_peak_dbtp": "-inf",
        }

    def test_the_gate_also_fails_it_because_silence_encodes_far_below_the_audio_floor(
        self, silent_report: PlatformReport
    ) -> None:
        assert silent_report.failed_checks == ("audio",)


@requires_ffmpeg
class TestRefusedMasters:
    def test_a_master_without_sound_is_refused_and_nothing_is_written(self, folder: Path) -> None:
        master = make_master(folder / "mute.mov", sound="none")
        before = folder_names(folder)

        with pytest.raises(DeliveryError) as caught:
            real_deliverer().deliver(request_for(master, "tiktok", folder, "mute"))

        assert str(caught.value) == "mute.mov has no audio stream"
        assert folder_names(folder) == before

    def test_a_master_at_another_rate_is_refused_with_what_the_preset_itself_takes(
        self, folder: Path
    ) -> None:
        master = make_master(folder / "slow.mov", fps=25)
        taken = accepted_format(PlatformSpecs.load().platform("instagram_reels"))

        with pytest.raises(MasterFormatError) as caught:
            real_deliverer().plan(request_for(master, "instagram_reels", folder, "slow"))

        assert "master is 1080x1920 at 25.00 fps, expected 1080x1920 at 30: " in str(caught.value)
        assert f"instagram_reels itself takes {taken}, but this recipe delivers only" in str(
            caught.value
        )

    def test_a_master_shorter_than_the_platform_takes_is_refused_with_its_range(
        self, folder: Path
    ) -> None:
        master = make_master(folder / "brief.mov", seconds=1.0)
        allowed = PlatformSpecs.load().platform("instagram_reels").duration_range()
        assert allowed is not None

        with pytest.raises(DeliveryError) as caught:
            real_deliverer().plan(request_for(master, "instagram_reels", folder, "brief"))

        assert str(caught.value).startswith(
            f"the master is 1.00 s long, but instagram_reels takes {range_text(allowed, ' s')} ("
        )


@requires_ffmpeg
class TestCommandLine:
    def test_the_json_of_a_clean_delivery_comes_out_with_status_zero(
        self, folder: Path, master: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        out = folder / "cli.mp4"

        code = main([str(master), str(out), "--platform", "tiktok", "--json", *NO_RESERVE])

        shown = capsys.readouterr()
        document = json.loads(shown.out)
        assert (code, document["ok"], document["file"]) == (0, True, str(out))
        assert [check["id"] for check in document["checks"]][:2] == ["container", "video"]
        assert out.is_file()
        assert (folder / "cli_cover.png").is_file()

    def test_a_failed_check_ends_with_status_one_and_keeps_the_file(
        self, folder: Path, silent_master: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        out = folder / "cli_silent.mp4"

        code = main([str(silent_master), str(out), "--platform", "instagram_reels", *NO_RESERVE])

        lines = capsys.readouterr().out.splitlines()
        assert code == 1
        assert lines[-1] == (
            "outcome   FAILED: 1 QC problem(s); failed check(s): audio; the files are kept"
        )
        assert out.is_file()

    def test_a_warning_alone_ends_with_status_zero_and_is_printed_before_the_outcome(
        self, folder: Path, master: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        out = folder / "cli_x.mp4"

        code = main([str(master), str(out), "--platform", "x", *NO_RESERVE])

        lines = capsys.readouterr().out.splitlines()
        (warning,) = [line for line in lines if line.startswith("warn video: ")]
        assert code == 0
        assert warning.startswith(
            "warn video: size 1080x1920, wanted at most 1024x1280, either way round; "
            "only warn-only rows (S22) ask for it; "
        )
        assert "1 warn, 0 FAIL" in lines[-2]
        assert lines[-1] == "outcome   ok"

    def test_an_output_that_exists_ends_with_status_two_and_is_not_touched(
        self, folder: Path, master: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        out = folder / "taken.mp4"
        out.write_bytes(b"mine")

        code = main([str(master), str(out), "--platform", "tiktok"])

        shown = capsys.readouterr()
        assert (code, shown.out) == (2, "")
        assert shown.err.splitlines()[-1] == (
            f"dvr-deliver: refusing to overwrite existing file: {out}"
        )
        assert out.read_bytes() == b"mine"
