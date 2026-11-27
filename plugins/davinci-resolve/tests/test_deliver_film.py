"""dvr-deliver --film: the names in the delivery/ folder of a film and the QC report kept there."""

from __future__ import annotations

import io
import json
import logging
from dataclasses import replace
from pathlib import Path

import pytest
from deliver_platform_docs import PLATFORM
from deliver_platform_world import build_world
from dvrkit import deliver_cli
from dvrkit.deliver import DeliveryError
from dvrkit.deliver_cli import execute, execute_platform, main
from dvrkit.deliver_cli_args import parse_args
from dvrkit.deliver_cli_report import format_platform_report
from dvrkit.deliver_film import FilmPlacement, place_in_film
from dvrkit.deliver_platform_model import PlatformReport, PlatformRequest
from dvrkit.deliver_platform_run import GateError
from dvrkit.film_folder import FilmFolderError
from dvrkit.verify_model import DecodeResult
from test_deliver_cli import CLEAN_TEXT, MASTER_PATH, REPORT, StubDeliverer
from test_deliver_platform_cli import StubPlatformDeliverer
from verify_docs import measures

FILM_NAME = "My Film"
ANNOUNCED = "dvr-deliver: no OUT given, so the video goes to "


@pytest.fixture
def film(tmp_path: Path) -> Path:
    folder = tmp_path / FILM_NAME
    folder.mkdir()
    return folder.resolve()


@pytest.fixture
def delivery(film: Path) -> Path:
    return film / "delivery"


@pytest.fixture
def platform_report(tmp_path: Path) -> PlatformReport:
    world = build_world(tmp_path / "world")
    world.folder.mkdir()
    return world.deliverer().deliver(world.request(world.master()))


@pytest.fixture
def failing_report(tmp_path: Path) -> PlatformReport:
    world = build_world(tmp_path / "failing")
    world.folder.mkdir()
    world.file = measures(decode=DecodeResult(1, ("moov atom not found",), 1))
    return world.deliverer().deliver(world.request(world.master()))


def take(delivery: Path, *names: str) -> None:
    """Puts files into the delivery folder, as an earlier delivery would have."""
    delivery.mkdir(exist_ok=True)
    for name in names:
        (delivery / name).write_text("earlier", encoding="utf-8")


def run_film(
    film: Path, *extra: str, stub: StubDeliverer | None = None
) -> tuple[int, str, str, StubDeliverer]:
    stub = stub or StubDeliverer()
    out, err = io.StringIO(), io.StringIO()
    args = parse_args([str(MASTER_PATH), "--film", str(film), "--profile", "simple", *extra])
    code = execute(args, stub, out, err)
    return code, out.getvalue(), err.getvalue(), stub


def run_film_platform(
    film: Path, outcome: PlatformReport | Exception, *extra: str
) -> tuple[int, str, str, StubPlatformDeliverer]:
    stub = StubPlatformDeliverer(outcome)
    out, err = io.StringIO(), io.StringIO()
    args = parse_args([str(MASTER_PATH), "--film", str(film), "--platform", PLATFORM, *extra])
    code = execute_platform(args, stub, out, err)
    return code, out.getvalue(), err.getvalue(), stub


class TestPlaceInFilm:
    def test_the_files_are_named_after_the_film_and_sit_side_by_side(
        self, film: Path, delivery: Path
    ) -> None:
        assert place_in_film(film) == FilmPlacement(
            out=delivery / f"{FILM_NAME}.mp4",
            cover=delivery / f"{FILM_NAME}_cover.png",
            report=delivery / f"{FILM_NAME}_qc.txt",
        )

    def test_the_delivery_folder_is_made_and_a_folder_that_is_there_is_kept(
        self, film: Path, delivery: Path
    ) -> None:
        take(delivery, "other.mp4")

        place_in_film(film)

        assert sorted(each.name for each in delivery.iterdir()) == ["other.mp4"]

    def test_the_folder_is_made_when_it_is_not_there(self, film: Path, delivery: Path) -> None:
        place_in_film(film)

        assert delivery.is_dir()

    def test_a_json_report_has_its_own_suffix(self, film: Path, delivery: Path) -> None:
        assert place_in_film(film, as_json=True).report == delivery / f"{FILM_NAME}_qc.json"

    def test_a_platform_is_part_of_the_name_so_each_one_has_its_own_files(
        self, film: Path, delivery: Path
    ) -> None:
        placed = place_in_film(film, "tiktok")

        assert placed.out == delivery / f"{FILM_NAME}_tiktok.mp4"
        assert placed.cover == delivery / f"{FILM_NAME}_tiktok_cover.png"

    @pytest.mark.parametrize(
        "taken",
        [
            f"{FILM_NAME}.mp4",
            f"{FILM_NAME}_cover.png",
            f"{FILM_NAME}_qc.txt",
            f"{FILM_NAME}_qc.json",
        ],
    )
    def test_a_name_with_any_of_its_files_taken_moves_all_three_to_the_next_version(
        self, film: Path, delivery: Path, taken: str
    ) -> None:
        take(delivery, taken)

        placed = place_in_film(film)

        assert placed.out == delivery / f"{FILM_NAME}_v2.mp4"
        assert placed.cover == delivery / f"{FILM_NAME}_v2_cover.png"
        assert placed.report == delivery / f"{FILM_NAME}_v2_qc.txt"

    def test_a_dangling_link_counts_as_taken(self, film: Path, delivery: Path) -> None:
        delivery.mkdir()
        (delivery / f"{FILM_NAME}.mp4").symlink_to(film / "nowhere")

        assert place_in_film(film).out.name == f"{FILM_NAME}_v2.mp4"

    def test_a_relative_path_to_the_film_gives_the_name_of_the_folder(
        self, film: Path, delivery: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(film)

        assert place_in_film(Path(".")).out == delivery / f"{FILM_NAME}.mp4"

    def test_a_link_to_the_film_is_followed_to_its_real_name(
        self, tmp_path: Path, film: Path, delivery: Path
    ) -> None:
        (tmp_path / "shortcut").symlink_to(film)

        assert place_in_film(tmp_path / "shortcut").out == delivery / f"{FILM_NAME}.mp4"

    def test_a_folder_that_is_not_there_is_refused_and_not_made(self, tmp_path: Path) -> None:
        with pytest.raises(FilmFolderError, match="is not a folder"):
            place_in_film(tmp_path / "Gone")

        assert not (tmp_path / "Gone").exists()

    def test_a_file_is_no_film_folder(self, tmp_path: Path) -> None:
        (tmp_path / "notes.txt").write_text("x", encoding="utf-8")

        with pytest.raises(FilmFolderError, match="is not a folder"):
            place_in_film(tmp_path / "notes.txt")

    def test_a_delivery_that_is_a_file_is_refused_with_the_way_out(
        self, film: Path, delivery: Path
    ) -> None:
        delivery.write_text("in the way", encoding="utf-8")

        with pytest.raises(FilmFolderError, match=r"cannot be made.*name the output file"):
            place_in_film(film)

    def test_the_root_has_no_name_to_name_a_delivery_by(self) -> None:
        with pytest.raises(FilmFolderError, match="has no name"):
            place_in_film(Path("/"))

    def test_the_film_must_be_a_path(self) -> None:
        with pytest.raises(ValueError, match="film must be a Path"):
            place_in_film("film")  # type: ignore[arg-type]


class TestParsing:
    def test_a_film_stands_in_for_the_output_file(self) -> None:
        args = parse_args(["in.mov", "--film", "films/mine"])

        assert (args.out, args.film) == (None, Path("films/mine"))

    @pytest.mark.parametrize(
        ("argv", "complaint"),
        [
            (
                ["in.mov", "--profile", "simple"],
                "name the file to write (OUT), or the folder of the film (--film DIR)",
            ),
            (
                ["in.mov", "out.mp4", "--film", "f", "--profile", "simple"],
                "OUT and --film DIR are two ways",
            ),
            (["in.mov", "--film"], "expected one argument"),
        ],
    )
    def test_a_call_without_a_place_or_with_two_is_a_usage_mistake(
        self, capsys: pytest.CaptureFixture[str], argv: list[str], complaint: str
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            parse_args(argv)

        shown = capsys.readouterr()
        assert (stop.value.code, shown.out) == (2, "")
        assert shown.err.startswith("usage: dvr-deliver ")
        assert complaint in shown.err

    def test_the_help_describes_the_option(self, capsys: pytest.CaptureFixture[str]) -> None:
        with pytest.raises(SystemExit):
            parse_args(["--help"])

        text = " ".join(capsys.readouterr().out.split())
        assert "[--film DIR]" in text
        assert "deliver to a new name in DIR/delivery/ instead of OUT" in text
        assert "the QC report is kept there as a file beside the .mp4" in text


class TestDeliveringIntoAFilm:
    def test_the_deliverer_gets_the_new_names(self, film: Path, delivery: Path) -> None:
        *_, stub = run_film(film)

        assert stub.calls == [
            (MASTER_PATH, delivery / f"{FILM_NAME}.mp4", delivery / f"{FILM_NAME}_cover.png", None)
        ]

    def test_the_report_is_printed_as_ever_and_kept_beside_the_video(
        self, film: Path, delivery: Path
    ) -> None:
        code, printed, err, _ = run_film(film)

        kept = delivery / f"{FILM_NAME}_qc.txt"
        assert (code, printed) == (0, CLEAN_TEXT + "\n")
        assert kept.read_text(encoding="utf-8") == CLEAN_TEXT + "\n"
        assert err.splitlines() == [
            f"{ANNOUNCED}'{delivery / f'{FILM_NAME}.mp4'}'",
            f"dvr-deliver: QC report written to '{kept}'",
        ]

    def test_problems_end_with_status_one_and_are_in_the_kept_report(
        self, film: Path, delivery: Path
    ) -> None:
        stub = StubDeliverer(replace(REPORT, problems=["true peak is -0.2 dBTP, limit -1"]))

        code, _, _, _ = run_film(film, stub=stub)

        kept = (delivery / f"{FILM_NAME}_qc.txt").read_text(encoding="utf-8")
        assert code == 1
        assert kept.endswith("PROBLEM   true peak is -0.2 dBTP, limit -1\n")

    def test_a_cover_named_on_the_command_line_wins_over_the_default(self, film: Path) -> None:
        *_, stub = run_film(film, "--cover", "elsewhere/poster.png", "--cover-at", "0.5")

        ((_, _, cover, cover_at),) = stub.calls
        assert (cover, cover_at) == (Path("elsewhere/poster.png"), 0.5)

    def test_an_earlier_delivery_is_never_touched_and_the_next_one_is_a_new_version(
        self, film: Path, delivery: Path
    ) -> None:
        take(delivery, f"{FILM_NAME}.mp4", f"{FILM_NAME}_qc.txt")

        *_, stub = run_film(film)

        ((_, out, _, _),) = stub.calls
        assert out == delivery / f"{FILM_NAME}_v2.mp4"
        assert (delivery / f"{FILM_NAME}_qc.txt").read_text(encoding="utf-8") == "earlier"
        assert (delivery / f"{FILM_NAME}_v2_qc.txt").is_file()

    def test_a_film_folder_that_is_not_there_ends_with_status_two_before_anything_is_encoded(
        self, tmp_path: Path
    ) -> None:
        code, printed, err, stub = run_film(tmp_path / "Gone")

        assert (code, printed, stub.calls) == (2, "", [])
        assert err.startswith("dvr-deliver: the film folder ")
        assert "is not a folder" in err

    def test_a_delivery_that_failed_leaves_no_report_behind(
        self, film: Path, delivery: Path
    ) -> None:
        stub = StubDeliverer(DeliveryError("master not found: /media/master.mov"))

        code, printed, err, _ = run_film(film, stub=stub)

        assert (code, printed) == (2, "")
        assert err.endswith("dvr-deliver: master not found: /media/master.mov\n")
        assert not list(delivery.glob("*_qc.*"))

    def test_a_report_that_cannot_be_kept_is_a_warning_and_the_status_stays(
        self, film: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        def refuse(path: Path, text: str) -> None:
            raise PermissionError(13, "Permission denied", str(path))

        monkeypatch.setattr(deliver_cli, "write_new_text", refuse)

        with caplog.at_level(logging.WARNING, logger=deliver_cli.__name__):
            code, printed, err, _ = run_film(film)

        assert (code, printed) == (0, CLEAN_TEXT + "\n")
        assert "the QC report could not be written to " in err
        assert "Permission denied" in err
        assert "QC report written" not in err
        assert "could not be written" in caplog.text

    def test_without_a_film_nothing_is_announced_and_no_report_is_kept(
        self, tmp_path: Path
    ) -> None:
        stub, out, err = StubDeliverer(), io.StringIO(), io.StringIO()
        target = tmp_path / "cut.mp4"

        code = execute(
            parse_args([str(MASTER_PATH), str(target), "--profile", "simple"]), stub, out, err
        )

        assert (code, err.getvalue()) == (0, "")
        assert list(tmp_path.iterdir()) == []

    def test_main_goes_through_the_same_places(
        self, film: Path, delivery: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        stub = StubDeliverer()
        monkeypatch.setattr(deliver_cli, "Deliverer", lambda spec: stub)
        monkeypatch.setattr(logging, "basicConfig", lambda **kwargs: None)

        code = main([str(MASTER_PATH), "--film", str(film), "--profile", "simple"])

        assert code == 0
        assert [call[1] for call in stub.calls] == [delivery / f"{FILM_NAME}.mp4"]
        assert (delivery / f"{FILM_NAME}_qc.txt").is_file()


class TestDeliveringIntoAFilmForAPlatform:
    def test_the_request_names_the_platform_in_the_files(
        self, film: Path, delivery: Path, platform_report: PlatformReport
    ) -> None:
        *_, stub = run_film_platform(film, platform_report)

        assert stub.requests == [
            PlatformRequest(
                MASTER_PATH,
                delivery / f"{FILM_NAME}_{PLATFORM}.mp4",
                delivery / f"{FILM_NAME}_{PLATFORM}_cover.png",
                PLATFORM,
            )
        ]

    def test_the_text_report_is_printed_and_kept(
        self, film: Path, delivery: Path, platform_report: PlatformReport
    ) -> None:
        code, printed, err, _ = run_film_platform(film, platform_report)

        text = format_platform_report(platform_report) + "\n"
        assert (code, printed) == (0, text)
        assert (delivery / f"{FILM_NAME}_{PLATFORM}_qc.txt").read_text(encoding="utf-8") == text
        assert err.startswith(ANNOUNCED)

    def test_the_json_is_kept_as_json_and_still_goes_to_stdout(
        self, film: Path, delivery: Path, platform_report: PlatformReport
    ) -> None:
        code, printed, _, _ = run_film_platform(film, platform_report, "--json")

        kept = (delivery / f"{FILM_NAME}_{PLATFORM}_qc.json").read_text(encoding="utf-8")
        assert code == 0
        assert printed == kept == platform_report.as_json()
        assert json.loads(kept)["ok"] is True
        assert not (delivery / f"{FILM_NAME}_{PLATFORM}_qc.txt").exists()

    def test_a_report_with_a_failed_check_is_kept_too(
        self, film: Path, delivery: Path, failing_report: PlatformReport
    ) -> None:
        code, printed, _, _ = run_film_platform(film, failing_report)

        assert code == 1
        kept = delivery / f"{FILM_NAME}_{PLATFORM}_qc.txt"
        assert kept.read_text(encoding="utf-8") == printed

    def test_a_gate_that_could_not_run_keeps_no_report(self, film: Path, delivery: Path) -> None:
        error = GateError("the gate could not run: no ffprobe")

        code, printed, err, _ = run_film_platform(film, error)

        assert (code, printed) == (1, "")
        assert err.endswith(f"dvr-deliver: {error}\n")
        assert not list(delivery.glob("*_qc.*"))

    def test_a_film_folder_that_is_not_there_asks_nothing_of_the_deliverer(
        self, tmp_path: Path, platform_report: PlatformReport
    ) -> None:
        code, printed, err, stub = run_film_platform(tmp_path / "Gone", platform_report)

        assert (code, printed, stub.requests) == (2, "", [])
        assert "is not a folder" in err
