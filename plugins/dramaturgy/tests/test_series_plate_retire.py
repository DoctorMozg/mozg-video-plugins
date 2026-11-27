"""`series plates retire` and `replace`: a plate leaves use and its record stays, so a rejected
likeness can be redone from new photos without breaking the check of files."""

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
from dramakit.package import StoryTime
from dramakit.series_canon import CanonIndex
from dramakit.series_loader import SeriesBibleError, load_bible
from dramakit.series_write import bible_text
from series_docs import WriteSeries, example_bible
from series_docs import write_series as write_series  # the fixture
from test_series_cli import with_files

NOW = datetime(2026, 11, 28, 11, 0, tzinfo=UTC)
WORDS = "The likeness is wrong; start again from the new photos."
OLD = "noor-base-front"


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    status = build_command_line(now=lambda: NOW, only="series").run(["series", *argv], out, err)
    return status, out.getvalue(), err.getvalue()


def read(path: Path) -> Json:
    found: Json = json.loads(path.read_text(encoding="utf-8"))
    return found


def plate_of(bible: Json, plate_id: str) -> Json:
    [found] = [each for each in bible["library"]["plates"] if each["id"] == plate_id]
    return found  # type: ignore[no-any-return]


@pytest.fixture
def bible_path(write_series: WriteSeries) -> Path:
    path = write_series(example_bible("fiction"))
    path.write_text(bible_text(with_files(example_bible("fiction"), path)), encoding="utf-8")
    return path


@pytest.fixture
def series(bible_path: Path) -> str:
    return str(bible_path.parents[1])


@pytest.fixture
def photo(bible_path: Path) -> Path:
    path = bible_path.parents[1] / "library" / "plates" / "noor" / "base" / "new-front.png"
    path.write_bytes(b"noor, drawn from the new photos")
    return path


def retire(series: str, plate: str = OLD) -> tuple[int, str, str]:
    return run("plates", "retire", plate, "--words", WORDS, "--series", series)


def replace(series: str, photo: Path, plate: str = OLD) -> tuple[int, str, str]:
    return run("plates", "replace", plate, str(photo), "--words", WORDS, "--series", series)


class TestRetire:
    def test_a_retired_plate_keeps_its_record_and_its_words(
        self, bible_path: Path, series: str
    ) -> None:
        status, out, _ = retire(series)

        assert status == EXIT_OK
        assert out == f"retired the plate {OLD}\n"
        found = plate_of(read(bible_path), OLD)
        assert found["retired"] == {"words": WORDS}
        recorded = hashlib.sha256(b"../library/plates/noor/base/front.png").hexdigest()
        assert found["sha256"] == recorded

    def test_a_retired_plate_is_no_longer_offered_to_an_episode(
        self, bible_path: Path, series: str
    ) -> None:
        before = CanonIndex(load_bible(bible_path)).plates_of("noor", StoryTime(day=1))
        retire(series)

        after = CanonIndex(load_bible(bible_path)).plates_of("noor", StoryTime(day=1))

        assert OLD in {each.id for each in before}
        assert OLD not in {each.id for each in after}

    def test_a_plate_retired_with_its_file_archived_passes_the_check_of_files(
        self, bible_path: Path, series: str
    ) -> None:
        retire(series)
        (bible_path.parent / "../library/plates/noor/base/front.png").resolve().unlink()

        status, out, _ = run("check", "--series", series)

        assert status == EXIT_OK, out
        assert "[ok  ] files:" in out

    def test_a_plate_still_in_use_with_its_file_gone_fails_the_check_of_files(
        self, bible_path: Path, series: str
    ) -> None:
        (bible_path.parent / "../library/plates/noor/base/front.png").resolve().unlink()

        status, out, _ = run("check", "--series", series)

        assert status == EXIT_FAILED
        assert "[FAIL] files:" in out

    def test_a_plate_is_retired_once(self, series: str) -> None:
        retire(series)

        status, _, err = retire(series)

        assert status == EXIT_USAGE
        assert f"the plate {OLD} is retired already" in err

    def test_an_unknown_plate_is_refused(self, series: str) -> None:
        status, _, err = retire(series, "noor-base-profile")

        assert status == EXIT_USAGE
        assert "the library has no plate noor-base-profile" in err


class TestReplace:
    def test_the_old_plate_is_retired_and_the_new_one_records_the_same_subject_state_and_view(
        self, bible_path: Path, series: str, photo: Path
    ) -> None:
        status, out, _ = replace(series, photo)

        assert status == EXIT_OK
        assert out == f"retired the plate {OLD} and recorded {OLD}-v2 in its place\n"
        bible = read(bible_path)
        assert plate_of(bible, OLD)["retired"] == {"words": WORDS, "replaced_by": f"{OLD}-v2"}
        new = plate_of(bible, f"{OLD}-v2")
        assert (new["subject"], new["state"], new["view"]) == ("noor", "base", "front")
        assert new["sha256"] == hashlib.sha256(photo.read_bytes()).hexdigest()
        assert "retired" not in new

    def test_the_replacement_is_what_the_canon_offers(
        self, bible_path: Path, series: str, photo: Path
    ) -> None:
        replace(series, photo)

        offered = CanonIndex(load_bible(bible_path)).plates_of("noor", StoryTime(day=1))

        assert {each.id for each in offered} == {f"{OLD}-v2"}

    def test_a_second_replacement_takes_the_next_number(
        self, bible_path: Path, series: str, photo: Path
    ) -> None:
        replace(series, photo)
        other = photo.with_name("newer-front.png")
        other.write_bytes(b"noor, once more")

        status, out, _ = replace(series, other, f"{OLD}-v2")

        assert status == EXIT_OK
        assert out == f"retired the plate {OLD}-v2 and recorded {OLD}-v3 in its place\n"

    def test_a_missing_file_leaves_the_old_plate_in_use(
        self, bible_path: Path, series: str, tmp_path: Path
    ) -> None:
        status, _, _ = replace(series, tmp_path / "nothing.png")

        assert status == EXIT_USAGE
        assert "retired" not in plate_of(read(bible_path), OLD)

    def test_a_retired_plate_cannot_be_replaced(self, series: str, photo: Path) -> None:
        retire(series)

        status, _, err = replace(series, photo)

        assert status == EXIT_USAGE
        assert f"the plate {OLD} is retired already" in err


class TestARetiredPlateInTheBible:
    def test_a_replacement_the_library_lacks_is_named(self, bible_path: Path) -> None:
        document = read(bible_path)
        plate_of(document, OLD)["retired"] = {"words": WORDS, "replaced_by": "noor-ghost"}
        bible_path.write_text(bible_text(document), encoding="utf-8")

        with pytest.raises(SeriesBibleError, match=r"retired\.replaced_by.*noor-ghost"):
            load_bible(bible_path)
