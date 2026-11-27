"""PKG-004 through the command: the files a sealed package names against the hashes it lists."""

from __future__ import annotations

from pathlib import Path

import pytest
from document_edits import Json
from dramakit.cli import EXIT_FAILED, EXIT_OK
from seal_docs import KITCHEN_FILES, WriteWhole, put_files
from seal_docs import write_whole as write_whole  # the fixture
from stage_docs import MakeDocument, check_at, drop_part, run_command

CLIP, PHOTO = "A001_C003.mov", "after-photo.jpg"
FILES = ["--group", "package", "--files"]
# PKG-008, which looks at the clip files, is a check of the footage group.
FILES_AND_CLIPS = ["--group", "package", "--group", "footage", "--files"]


def found(report: Json) -> list[tuple[str, str]]:
    return [(each["rule"], each["path"]) for each in report["findings"]]


@pytest.fixture
def sealed(make_document: MakeDocument, write_whole: WriteWhole) -> Path:
    """The footage example, sealed, with the files it names beside it."""
    package = write_whole(make_document(base="kitchen"), base="kitchen")
    put_files(package.parent, *KITCHEN_FILES)
    status, _, _ = run_command("package", "seal", str(package))
    assert status == EXIT_OK
    return package


class TestAfterTheSeal:
    def test_files_as_they_were_sealed_hold(self, sealed: Path) -> None:
        status, report, _ = check_at(sealed, *FILES)

        assert (status, found(report)) == (EXIT_OK, [])

    @pytest.mark.parametrize("name", KITCHEN_FILES)
    def test_a_file_changed_after_the_seal_is_found_where_the_provenance_lists_it(
        self, sealed: Path, name: str
    ) -> None:
        (sealed.parent / name).write_bytes(b"cut again")

        status, report, _ = check_at(sealed, *FILES)

        assert (status, found(report)) == (
            EXIT_FAILED,
            [("PKG-004", f"tail.provenance.input_hashes.{name}")],
        )

    def test_a_file_taken_away_after_the_seal_is_found_with_the_clip_file_of_the_inventory(
        self, sealed: Path
    ) -> None:
        (sealed.parent / CLIP).unlink()

        status, report, _ = check_at(sealed, *FILES_AND_CLIPS)

        assert (status, found(report)) == (
            EXIT_FAILED,
            [("PKG-008", "footage[0].file"), ("PKG-004", f"tail.provenance.input_hashes.{CLIP}")],
        )

    def test_a_photo_taken_away_after_the_seal_is_found_as_the_file_of_its_asset_and_by_the_hash(
        self, sealed: Path
    ) -> None:
        (sealed.parent / PHOTO).unlink()

        status, report, _ = check_at(sealed, *FILES)

        assert (status, found(report)) == (
            EXIT_FAILED,
            [("CHR-014", "assets[0].file"), ("PKG-004", f"tail.provenance.input_hashes.{PHOTO}")],
        )

    def test_without_the_option_the_files_are_not_looked_at(self, sealed: Path) -> None:
        (sealed.parent / CLIP).write_bytes(b"cut again")

        status, report, _ = check_at(sealed, "--group", "package")

        assert (status, found(report)) == (EXIT_OK, [])


class TestBeforeTheSeal:
    def test_a_run_up_to_an_earlier_stage_has_no_hashes_to_look_at(self, sealed: Path) -> None:
        drop_part(sealed, "tail.provenance")

        status, report, _ = check_at(sealed, "--stage", "audio", "--files")

        assert status == EXIT_OK
        assert [rule for rule, _ in found(report) if rule.startswith("PKG")] == []
        assert "PKG-004" not in {entry["rule"] for entry in report["ran"]}
