"""`dramakit review page --refresh` and the hook that runs it: the page follows the files on disk,
keeps an open gate, never opens a browser and never touches an approval."""

from __future__ import annotations

import io
import json
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

import pytest
from dramakit.review_page_cli import rebuild
from dramakit.review_page_io import ReviewFolder, run_refresh_hook
from page_docs import ReadSection, RunPage
from page_docs import film as film  # the fixture
from page_docs import read_section as read_section  # the fixture
from page_docs import run_page as run_page  # the fixture
from page_docs import write_film as write_film  # the fixture
from review_cli_docs import Run
from review_cli_docs import run_review as run_review  # the fixture
from review_cli_docs import shipped_review as shipped_review  # the fixture
from review_docs import review_registry as review_registry  # the fixture

LATER = datetime(2026, 10, 19, 9, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def no_browser(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(page: Path) -> bool:
        raise AssertionError(f"opened {page}")

    monkeypatch.setattr("dramakit.review_page_cli.open_page", refuse)


class TestRefreshCommand:
    def test_it_rebuilds_the_section_without_a_gate_and_opens_nothing(
        self, run_page: RunPage, run_review: Run, film: Path, read_section: ReadSection
    ) -> None:
        run_page()
        package = next(film.parent.glob("*.json"))

        status, out, _ = run_review("page", package, "--refresh", now=LATER)

        assert status == 0
        assert out.rstrip().endswith("· not opened")
        assert read_section()["written_at"] == "2026-10-19T09:00:00Z"
        assert "gate" not in read_section()

    def test_an_open_gate_stays_on_the_page_until_it_is_closed(
        self, run_page: RunPage, run_review: Run, film: Path, read_section: ReadSection
    ) -> None:
        run_page("--gate", "G4", "--asks", "Approve the shots")
        package = next(film.parent.glob("*.json"))

        run_review("page", package, "--refresh", now=LATER)
        assert read_section()["gate"] == {"id": "G4", "asks": "Approve the shots"}

        run_review("page", package, "--refresh", "--close-gate", now=LATER)
        assert "gate" not in read_section()

    def test_the_gate_message_is_kept_with_the_gate(
        self, run_page: RunPage, run_review: Run, film: Path, read_section: ReadSection
    ) -> None:
        message = film.parent / "gate.txt"
        message.write_text("line one\nline two\n", encoding="utf-8")
        run_page("--gate", "G4", "--asks", "Approve", "--message", message)
        package = next(film.parent.glob("*.json"))

        run_review("page", package, "--refresh", now=LATER)

        assert read_section()["gate"]["message"] == "line one\nline two"

    @pytest.mark.parametrize(
        "options",
        [("--gate", "G4", "--asks", "x"), ("--approved", "G4"), ("--message", "m.txt")],
    )
    def test_it_takes_no_gate_and_records_no_approval(
        self, run_page: RunPage, run_review: Run, film: Path, options: tuple[str, ...]
    ) -> None:
        run_page()
        package = next(film.parent.glob("*.json"))

        status, _, err = run_review("page", package, "--refresh", *options)

        assert status == 2
        assert "--refresh writes no gate" in err
        assert not (film / "review" / "approved").exists()

    def test_close_gate_needs_refresh(self, run_page: RunPage) -> None:
        status, _, err = run_page("--close-gate")

        assert status == 2
        assert "--close-gate goes with --refresh" in err

    def test_the_approved_copies_are_not_touched(
        self, run_page: RunPage, run_review: Run, film: Path
    ) -> None:
        run_page("--approved", "G4")
        record = film / "review" / "approved" / "G4.json"
        before = record.read_bytes()
        package = next(film.parent.glob("*.json"))

        run_review("page", package, "--refresh", now=LATER)

        assert record.read_bytes() == before
        assert [p.name for p in record.parent.iterdir()] == ["G4.json"]

    def test_every_write_leaves_the_entry_at_the_root_of_the_film(
        self, run_page: RunPage, film: Path
    ) -> None:
        run_page()

        assert (film / "review.html").is_file()


def hook_payload(film: Path, **extra: object) -> io.BytesIO:
    return io.BytesIO(json.dumps({"cwd": str(film.parent), "tool_name": "Bash", **extra}).encode())


class TestRefreshHook:
    @pytest.fixture
    def counted(self) -> list[Mapping[str, object]]:
        return []

    def run_hook(self, film: Path, counted: list[Mapping[str, object]]) -> int:
        def counting(folder: ReviewFolder, args: Mapping[str, object]) -> None:
            counted.append(args)
            rebuild(folder, args)

        return run_refresh_hook("drama", counting, hook_payload(film))

    def test_an_edited_package_is_refreshed_once_and_an_identical_call_does_nothing(
        self,
        run_page: RunPage,
        film: Path,
        counted: list[Mapping[str, object]],
        read_section: ReadSection,
    ) -> None:
        run_page()
        package = next(film.parent.glob("*.json"))
        assert self.run_hook(film, counted) == 0
        assert counted == []

        package.write_text(package.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        assert self.run_hook(film, counted) == 0
        assert len(counted) == 1
        stamp = read_section()["written_at"]

        assert self.run_hook(film, counted) == 0
        assert len(counted) == 1
        assert read_section()["written_at"] == stamp

    def test_a_broken_package_does_not_block_and_is_logged_once(
        self, run_page: RunPage, film: Path, counted: list[Mapping[str, object]]
    ) -> None:
        run_page()
        package = next(film.parent.glob("*.json"))
        package.write_text("{ not json", encoding="utf-8")

        assert self.run_hook(film, counted) == 0
        assert self.run_hook(film, counted) == 0

        assert len(counted) == 1
        log = (film / "review" / "refresh.log").read_text(encoding="utf-8")
        assert log.startswith("drama: ")
        assert len(log.splitlines()) == 1

    def test_a_film_that_was_never_written_is_left_alone(
        self, tmp_path: Path, counted: list[Mapping[str, object]]
    ) -> None:
        assert run_refresh_hook("drama", lambda *_: counted.append({}), hook_payload(tmp_path)) == 0
        assert counted == []

    def test_input_that_is_not_a_payload_is_ignored(self) -> None:
        assert run_refresh_hook("drama", lambda *_: None, io.BytesIO(b"not json")) == 0
