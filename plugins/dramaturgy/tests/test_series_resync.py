"""`dramakit series resync`: an open episode's package records the bible it opened with, and the
command brings that sha up to the bible as it stands."""

from __future__ import annotations

import hashlib
import io
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from document_edits import Json
from dramakit.app import build_command_line
from dramakit.cli import EXIT_FAILED, EXIT_OK, EXIT_USAGE
from series_docs import WriteSeries, example_bible
from series_docs import write_series as write_series  # the fixture

NOW = datetime(2026, 11, 6, 12, 0, tzinfo=UTC)


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    status = build_command_line(now=lambda: NOW, only="series").run(["series", *argv], out, err)
    return status, out.getvalue(), err.getvalue()


def read(path: Path) -> Json:
    found: Json = json.loads(path.read_text(encoding="utf-8"))
    return found


def sha_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def bible_path(write_series: WriteSeries) -> Path:
    return write_series(example_bible("fiction"))


@pytest.fixture
def series(bible_path: Path) -> list[str]:
    return ["--series", str(bible_path.parents[1])]


@pytest.fixture
def package(bible_path: Path, series: list[str]) -> Path:
    assert run("open", "3", "--day", "5", "--words", "Open three.", *series)[0] == EXIT_OK
    return bible_path.parents[1] / "episodes" / "e03-the-letter" / "drama" / "package.json"


def record_plate(bible_path: Path, series: list[str]) -> None:
    picture = bible_path.parents[1] / "library" / "noor-side.png"
    picture.parent.mkdir(parents=True, exist_ok=True)
    picture.write_bytes(b"noor from the side")
    words = ["--words", "A side view."]
    done = run(
        "plates",
        "add",
        str(picture),
        "--subject",
        "noor",
        "--state",
        "base",
        "--view",
        "side",
        *words,
        *series,
    )
    assert done[0] == EXIT_OK, done


class TestResync:
    def test_a_package_opened_against_a_bible_that_changed_since_is_brought_up_to_date(
        self, bible_path: Path, series: list[str], package: Path
    ) -> None:
        opened_with = read(package)["brief"]["series"]["bible_sha"]
        record_plate(bible_path, series)
        before = read(package)

        status, out, _ = run("resync", "3", *series)

        assert status == EXIT_OK
        after = read(package)
        assert after["brief"]["series"]["bible_sha"] == sha_of(bible_path) != opened_with
        before["brief"]["series"]["bible_sha"] = after["brief"]["series"]["bible_sha"]
        assert after == before
        assert (
            out.splitlines()[0] == f"e03: bible_sha {opened_with[:12]} to {sha_of(bible_path)[:12]}"
        )
        assert "  library.plates: added noor-base-side" in out
        assert "  log: 1 more writes" in out

    def test_a_current_package_is_left_alone(self, series: list[str], package: Path) -> None:
        before = package.read_bytes()

        status, out, _ = run("resync", "3", *series)

        assert (status, out) == (EXIT_OK, "e03 already records the bible as it stands\n")
        assert package.read_bytes() == before

    @pytest.mark.parametrize("number", ["2", "9"])
    def test_an_episode_that_is_not_open_is_refused(
        self, series: list[str], package: Path, number: str
    ) -> None:
        status, _, err = run("resync", number, *series)

        assert status == EXIT_USAGE
        assert "only an open episode is resynced" in err


class TestTheCheckNamesAStaleSha:
    def test_a_stale_open_episode_is_a_warning_with_the_fix(
        self, bible_path: Path, series: list[str], package: Path
    ) -> None:
        assert "[ok  ] episodes: each open episode" in run("check", *series)[1]
        record_plate(bible_path, series)

        out = run("check", *series)[1]

        line = next(each for each in out.splitlines() if "e03 records the bible at" in each)
        assert f"and it is {sha_of(bible_path)[:12]} now" in line
        assert "dramakit series resync N" in out

    def test_after_the_resync_it_is_current_again(
        self, bible_path: Path, series: list[str], package: Path
    ) -> None:
        record_plate(bible_path, series)
        run("resync", "3", *series)

        assert "each open episode records the bible as it stands" in run("check", *series)[1]

    def test_an_unreadable_package_is_a_failed_check_and_the_rest_still_runs(
        self, series: list[str], package: Path
    ) -> None:
        package.write_text('{"brief": {"series": ', encoding="utf-8")

        status, out, err = run("check", *series)

        assert (status, err) == (EXIT_FAILED, "")
        line = next(each for each in out.splitlines() if each.startswith("[FAIL] episodes: "))
        assert "e03: " in line
        assert "is not valid JSON" in line
        assert "] order: " in out
