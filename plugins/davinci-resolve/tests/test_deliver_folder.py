"""dvr-deliver --profile platforms: a folder per video with one file for each platform."""

from __future__ import annotations

import io
import json
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest
from deliver_platform_world import build_world
from dvrkit.deliver import DeliveryError
from dvrkit.deliver_cli import execute_folder, main
from dvrkit.deliver_cli_args import parse_args
from dvrkit.deliver_folder import (
    DeliveredFile,
    FolderDeliverer,
    FolderReport,
    FolderRequest,
    place_folder,
    qc_line,
)
from dvrkit.deliver_platform_model import PlatformReport, PlatformRequest
from dvrkit.film_folder import FilmFolderError
from dvrkit.upload_listing import ListingError
from dvrkit.verify_model import DecodeResult
from media_files import requires_ffmpeg
from PIL import Image
from test_deliver_cli import MASTER_PATH, REPORT, StubDeliverer
from test_deliver_platform_real import NO_RESERVE, make_master
from verify_docs import measures

VIDEO = "cut-v3"
PROFILE = ["--profile", "simple"]
SIMPLE = [str(MASTER_PATH), "out.mp4", *PROFILE]


def picture(path: Path, size: tuple[int, int] = (108, 192)) -> Path:
    Image.new("RGB", size, (30, 90, 160)).save(path)
    return path


class StubPlatforms:
    """Hands back one prepared report for every platform and notes each request."""

    def __init__(self, outcomes: dict[str, PlatformReport | Exception]) -> None:
        self.outcomes = outcomes
        self.default = next(iter(outcomes.values()))
        self.requests: list[PlatformRequest] = []

    def deliver(self, request: PlatformRequest) -> PlatformReport:
        self.requests.append(request)
        # The real deliverer leaves the frame it grabbed for the cover here.
        picture(request.cover)
        outcome = self.outcomes.get(request.platform, self.default)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class WritingPlatforms(StubPlatforms):
    """Like the stub, and a delivered file lands on disk as a real delivery would put it."""

    def deliver(self, request: PlatformRequest) -> PlatformReport:
        report = super().deliver(request)
        request.out.write_text("video", encoding="utf-8")
        return report


@pytest.fixture
def good(tmp_path: Path) -> PlatformReport:
    world = build_world(tmp_path / "good")
    world.folder.mkdir()
    return world.deliverer().deliver(world.request(world.master()))


@pytest.fixture
def bad(tmp_path: Path) -> PlatformReport:
    world = build_world(tmp_path / "bad")
    world.folder.mkdir()
    world.file = measures(decode=DecodeResult(1, ("moov atom not found",), 1))
    return world.deliverer().deliver(world.request(world.master()))


@pytest.fixture
def film(tmp_path: Path) -> Path:
    folder = tmp_path / "film"
    folder.mkdir()
    return folder.resolve()


def request_for(film: Path, **changes: object) -> FolderRequest:
    return FolderRequest(**{"master": Path(f"/media/{VIDEO}.mov"), "film": film, **changes})  # type: ignore[arg-type]


class TestPlaceFolder:
    def test_the_folder_is_named_for_the_video_inside_delivery(self, film: Path) -> None:
        folder = place_folder(film, VIDEO)

        assert folder == film / "delivery" / VIDEO
        assert folder.is_dir()

    def test_a_second_run_gets_a_new_name_and_leaves_the_first_alone(self, film: Path) -> None:
        first = place_folder(film, VIDEO)
        (first / "tiktok.mp4").write_text("earlier", encoding="utf-8")

        second = place_folder(film, VIDEO)

        assert second == film / "delivery" / f"{VIDEO}_v2"
        assert (first / "tiktok.mp4").read_text(encoding="utf-8") == "earlier"

    def test_a_film_that_is_not_a_folder_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(FilmFolderError, match="is not a folder"):
            place_folder(tmp_path / "gone", VIDEO)


class TestFolderDeliverer:
    def test_each_platform_gets_one_file_named_for_it_in_the_folder(
        self, film: Path, good: PlatformReport
    ) -> None:
        platforms = StubPlatforms({"any": good})

        report = FolderDeliverer(platforms, StubDeliverer()).deliver(request_for(film))

        wanted = ["youtube_shorts", "instagram_reels", "tiktok"]
        assert [each.platform for each in report.files] == wanted
        assert [r.out for r in platforms.requests] == [
            film / "delivery" / VIDEO / f"{name}.mp4" for name in wanted
        ]
        assert [r.platform for r in platforms.requests] == wanted
        assert report.ok

    def test_a_horizontal_cut_is_one_more_plain_file_called_youtube(
        self, film: Path, good: PlatformReport
    ) -> None:
        plain = StubDeliverer()
        horizontal = Path("/media/wide.mov")

        report = FolderDeliverer(StubPlatforms({"any": good}), plain).deliver(
            request_for(film, horizontal=horizontal)
        )

        ((master, out, _, _),) = plain.calls
        assert (master, out) == (horizontal, film / "delivery" / VIDEO / "youtube.mp4")
        assert [each.platform for each in report.files][-1] == "youtube"

    def test_without_a_horizontal_cut_there_is_no_plain_file(
        self, film: Path, good: PlatformReport
    ) -> None:
        plain = StubDeliverer()

        FolderDeliverer(StubPlatforms({"any": good}), plain).deliver(request_for(film))

        assert plain.calls == []

    def test_a_failed_check_keeps_the_file_and_the_other_platforms_are_still_made(
        self, film: Path, good: PlatformReport, bad: PlatformReport
    ) -> None:
        platforms = StubPlatforms({"youtube_shorts": good, "instagram_reels": bad, "tiktok": good})

        report = FolderDeliverer(platforms, StubDeliverer()).deliver(request_for(film))

        assert [each.ok for each in report.files] == [True, False, True]
        assert not report.ok

    def test_a_plain_file_with_problems_fails_the_folder(
        self, film: Path, good: PlatformReport
    ) -> None:
        plain = StubDeliverer(replace(REPORT, problems=["true peak is -0.2 dBTP, limit -1"]))

        report = FolderDeliverer(StubPlatforms({"any": good}), plain).deliver(
            request_for(film, horizontal=Path("/media/wide.mov"))
        )

        assert not report.ok

    def test_a_refusal_before_any_file_leaves_no_folder_behind(self, film: Path) -> None:
        refusal = DeliveryError("master is 1280x720 at 30.00 fps, expected 1080x1920 at 30")
        platforms = StubPlatforms({"any": refusal})

        with pytest.raises(DeliveryError, match="expected 1080x1920"):
            FolderDeliverer(platforms, StubDeliverer()).deliver(request_for(film))

        assert list((film / "delivery").iterdir()) == []

    def test_a_refusal_after_a_file_keeps_what_was_made(
        self, film: Path, good: PlatformReport
    ) -> None:
        refusal = DeliveryError("disk full")
        platforms = WritingPlatforms({"youtube_shorts": good, "instagram_reels": refusal})

        with pytest.raises(DeliveryError, match="disk full"):
            FolderDeliverer(platforms, StubDeliverer()).deliver(request_for(film))

        kept = sorted(p.name for p in (film / "delivery" / VIDEO).iterdir())
        assert kept == ["youtube_shorts.mp4", "youtube_shorts_cover.jpg"]


class TestFolderCommand:
    def test_the_default_profile_is_platforms_and_needs_the_film(self, capsys: object) -> None:
        with pytest.raises(SystemExit):
            parse_args([str(MASTER_PATH), "out.mp4"])

        assert "the platforms profile writes a folder of its own" in capsys.readouterr().err  # type: ignore[attr-defined]

    def test_simple_still_writes_one_plain_file(self) -> None:
        args = parse_args(SIMPLE)

        assert (args.profile, args.out) == ("simple", Path("out.mp4"))

    def test_a_film_alone_means_the_platforms_profile(self, film: Path) -> None:
        args = parse_args([str(MASTER_PATH), "--film", str(film), "--horizontal", "wide.mov"])

        assert (args.profile, args.horizontal) == ("platforms", Path("wide.mov"))

    def test_a_horizontal_cut_belongs_to_the_platforms_profile(self) -> None:
        with pytest.raises(SystemExit):
            parse_args([*SIMPLE, "--horizontal", "w.mov"])

    def test_a_platform_has_its_own_preset_and_takes_no_profile(self) -> None:
        with pytest.raises(SystemExit):
            parse_args([str(MASTER_PATH), "out.mp4", "--platform", "tiktok", *PROFILE])

    def test_the_report_names_the_folder_and_each_file_and_is_kept_beside_it(
        self, film: Path, good: PlatformReport
    ) -> None:
        folder = film / "delivery" / VIDEO
        out, err = io.StringIO(), io.StringIO()
        args = parse_args([str(MASTER_PATH), "--film", str(film)])

        code = execute_folder(args, FixedFolder(folder, good), out, err)

        printed = out.getvalue()
        assert code == 0
        head = f"folder    {folder}\nnotes     {folder / 'upload.md'}\n== youtube_shorts\n"
        assert printed.startswith(head)
        assert printed.rstrip().endswith("outcome   ok")
        assert (folder / "tiktok_qc.txt").is_file()

    def test_a_failed_check_ends_with_status_one(self, film: Path, bad: PlatformReport) -> None:
        folder = film / "delivery" / VIDEO
        out, err = io.StringIO(), io.StringIO()
        args = parse_args([str(MASTER_PATH), "--film", str(film)])

        code = execute_folder(args, FixedFolder(folder, bad), out, err)

        assert code == 1
        assert "outcome   FAILED" in out.getvalue()

    def test_a_refusal_ends_with_status_two_and_prints_nothing(self, film: Path) -> None:
        out, err = io.StringIO(), io.StringIO()
        args = parse_args([str(MASTER_PATH), "--film", str(film)])

        code = execute_folder(args, RefusingFolder(), out, err)

        assert (code, out.getvalue()) == (2, "")
        assert err.getvalue() == "dvr-deliver: master not found: /media/master.mov\n"


class FixedFolder:
    """A folder deliverer that makes the folder and reports every platform with one report."""

    def __init__(self, folder: Path, report: PlatformReport) -> None:
        self.folder, self.report = folder, report

    def deliver(self, request: FolderRequest) -> FolderReport:
        self.folder.mkdir(parents=True)
        files = tuple(
            DeliveredFile(name, self.folder / f"{name}.mp4", self.report)
            for name in ("youtube_shorts", "instagram_reels", "tiktok")
        )
        return FolderReport(self.folder, files, self.folder / "upload.md")


class RefusingFolder:
    def deliver(self, request: FolderRequest) -> FolderReport:
        raise DeliveryError("master not found: /media/master.mov")


def probe_size(path: Path) -> str:
    command = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries"]
    command += ["stream=width,height", "-of", "csv=s=x:p=0", str(path)]
    done = subprocess.run(command, capture_output=True, text=True, check=True, timeout=60)
    return done.stdout.strip()


def make_wide_master(path: Path) -> Path:
    command = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i"]
    command += ["color=c=gray:s=1920x1080:r=30:d=3.4", "-f", "lavfi", "-i"]
    command += ["anoisesrc=d=3.4:c=pink:r=48000:a=0.3:seed=7,aformat=channel_layouts=stereo"]
    command += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac"]
    subprocess.run([*command, str(path)], capture_output=True, check=True, timeout=60)
    return path


@requires_ffmpeg
class TestOnRealFiles:
    def test_the_command_writes_a_file_for_each_platform_and_a_plain_youtube_file(
        self, tmp_path: Path
    ) -> None:
        film = tmp_path / "film"
        film.mkdir()
        master = make_master(tmp_path / "cut-v3.mov")
        wide = make_wide_master(tmp_path / "wide.mov")

        code = main([str(master), "--film", str(film), "--horizontal", str(wide), *NO_RESERVE])

        folder = film / "delivery" / "cut-v3"
        assert code == 0
        names = ("youtube_shorts", "instagram_reels", "tiktok", "youtube")
        wanted = [f"{name}.mp4" for name in names] + [f"{name}_qc.txt" for name in names]
        wanted += [f"{name}_cover.jpg" for name in names[:3]]
        wanted += ["youtube_cover.png", "upload.md"]
        assert sorted(p.name for p in folder.iterdir()) == sorted(wanted)
        facts = probe_size(folder / "youtube.mp4")
        assert facts == "1920x1080"
        assert probe_size(folder / "tiktok.mp4") == "1080x1920"


class TestUploadNotesInTheFolder:
    def test_the_notes_are_written_beside_the_files_from_the_listing_of_the_film(
        self, film: Path, good: PlatformReport
    ) -> None:
        delivery = film / "delivery"
        delivery.mkdir()
        tiktok_text = {"caption": "A boat leaves.", "hashtags": ["#a"], "is_aigc": True}
        listing = {
            "contract_version": "0.1.0",
            "listing_id": "l1",
            "package_id": "p",
            "language": "en",
            "targets": {"tiktok": tiktok_text},
            "sources": [],
        }
        (delivery / "listing.json").write_text(json.dumps(listing), encoding="utf-8")

        report = FolderDeliverer(StubPlatforms({"any": good}), StubDeliverer()).deliver(
            request_for(film)
        )

        text = report.notes.read_text(encoding="utf-8")
        assert report.notes == film / "delivery" / VIDEO / "upload.md"
        assert text.startswith(f"# {VIDEO}: upload fields")
        assert "A boat leaves." in text
        assert "| TikTok | `tiktok.mp4` |" in text

    def test_a_film_without_a_listing_still_gets_notes_that_say_so(
        self, film: Path, good: PlatformReport
    ) -> None:
        report = FolderDeliverer(StubPlatforms({"any": good}), StubDeliverer()).deliver(
            request_for(film)
        )

        assert "There is no listing.json beside the film" in report.notes.read_text("utf-8")

    def test_a_listing_that_cannot_be_read_stops_the_run_and_keeps_the_files(
        self, film: Path, good: PlatformReport
    ) -> None:
        (film / "delivery").mkdir()
        (film / "delivery" / "listing.json").write_text("{not json", encoding="utf-8")
        platforms = WritingPlatforms({"any": good})

        with pytest.raises(ListingError, match="is not JSON"):
            FolderDeliverer(platforms, StubDeliverer()).deliver(request_for(film))

        assert (film / "delivery" / VIDEO / "tiktok.mp4").is_file()


class TestQcLine:
    def test_a_passing_file_says_what_it_measured_and_ok(self, good: PlatformReport) -> None:
        line = qc_line(DeliveredFile("tiktok", Path("tiktok.mp4"), good))

        assert line.endswith("; ok")
        assert " fps, " in line
        assert " LUFS, true peak " in line

    def test_a_failed_check_is_named(self, bad: PlatformReport) -> None:
        line = qc_line(DeliveredFile("tiktok", Path("tiktok.mp4"), bad))

        assert line.endswith("; FAILED: decode")

    def test_a_plain_file_with_problems_counts_them(self) -> None:
        report = replace(REPORT, problems=["a", "b"])

        line = qc_line(DeliveredFile("youtube", Path("youtube.mp4"), report))

        assert line.endswith("; FAILED: 2 QC problem(s)")
