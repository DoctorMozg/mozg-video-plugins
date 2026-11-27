"""CHR-014: an asset to generate has a brief and no file; one that is supplied has its file."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

import pytest
from bare_docs import BARE
from dramakit.findings import FixKind
from dramakit.footage_files import FileFacts, gather_file_facts
from dramakit.package_asset_sources import asset_sources
from dramakit.subject import Subject
from issue_docs import one, paths, skipped
from package_docs import Json, MakeSubject

NO_ASSET = "the package lists no asset"
NOT_LOOKED_AT = "the asset files on disk were not looked at in this run"
PHOTO = "after-photo.jpg"


def looked_at(subject: Subject, supplied: Mapping[str, str] | None = None) -> Subject:
    """The subject of a run that asked for `--files`, with the problems the disk gave."""
    return replace(subject, files=FileFacts({}, supplied=supplied or {}))


def without(key: str, index: int = 0) -> dict[str, object]:
    """The edit that takes one key out of the asset at `index`, for a field that is just absent."""
    return {
        "assets": lambda old: [
            {name: value for name, value in each.items() if place != index or name != key}
            for place, each in enumerate(old)
        ]
    }


def supplied_by(source: str) -> dict[str, object]:
    return {"assets[0].source": source, "assets[0].file": "plate.png"}


class TestAssetsWhoseSourceIsKept:
    def test_the_harbour_example_generates_both_from_a_brief_and_names_no_file(
        self, make_subject: MakeSubject
    ) -> None:
        assert asset_sources(make_subject()) == []

    def test_a_package_with_no_asset_is_skipped_not_passed(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: asset_sources(make_subject(BARE))) == NO_ASSET

    def test_the_kitchen_example_names_a_file_that_nobody_looked_for_and_is_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: asset_sources(make_subject(base="kitchen"))) == NOT_LOOKED_AT

    def test_once_the_disk_is_looked_at_the_file_is_there(self, make_subject: MakeSubject) -> None:
        subject = looked_at(make_subject(base="kitchen"))

        assert asset_sources(subject) == []

    def test_a_fault_in_the_package_is_told_without_a_look_at_the_disk(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"assets[0].file": None}, base="kitchen")

        assert paths(asset_sources(subject)) == ["assets[0].file"]


class TestAnAssetToGenerate:
    def test_without_a_brief_it_is_a_finding_at_the_brief(self, make_subject: MakeSubject) -> None:
        issue = one(asset_sources(make_subject(without("brief"))))

        assert (issue.path, issue.message) == (
            "assets[0].brief",
            "The asset 'harbour-plate' is to be generated and has no brief, which is its prompt.",
        )

    def test_a_brief_of_blanks_is_no_brief(self, make_subject: MakeSubject) -> None:
        assert paths(asset_sources(make_subject({"assets[1].brief": "  "}))) == ["assets[1].brief"]

    def test_the_quote_and_the_fix_say_what_the_brief_is_for(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(asset_sources(make_subject(without("brief"))))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "assets[0].brief is not set; an asset to generate is drawn from its brief",
            FixKind.CREATIVE,
            "Write the brief: what the picture shows, and for a plate the spec of its subject "
            "word for word.",
        )

    def test_naming_a_file_is_a_finding_at_the_file(self, make_subject: MakeSubject) -> None:
        issue = one(asset_sources(make_subject({"assets[0].file": "plate.png"})))

        assert (issue.path, issue.message) == (
            "assets[0].file",
            "The asset 'harbour-plate' is to be generated and names the file 'plate.png'; "
            "only an asset the user or the library gives names a file.",
        )

    def test_the_quote_gives_the_file_and_the_source(self, make_subject: MakeSubject) -> None:
        issue = one(asset_sources(make_subject({"assets[0].file": "plate.png"})))

        assert issue.quote == "assets[0].file is 'plate.png' and assets[0].source is generate"

    def test_both_faults_are_told_the_brief_first(self, make_subject: MakeSubject) -> None:
        edits = {**without("brief"), "assets[0].file": "plate.png"}

        assert paths(asset_sources(make_subject(edits))) == ["assets[0].brief", "assets[0].file"]

    def test_the_disk_is_not_asked_about_a_file_it_should_not_have(
        self, make_subject: MakeSubject
    ) -> None:
        subject = looked_at(make_subject({"assets[0].file": "plate.png"}), {"plate.png": "is gone"})

        assert one(asset_sources(subject)).message.startswith(
            "The asset 'harbour-plate' is to be generated and names the file 'plate.png'"
        )


class TestAnAssetTheUserOrTheLibraryGives:
    @pytest.mark.parametrize("source", ["user", "library"])
    def test_without_a_file_it_is_a_finding_at_the_file(
        self, make_subject: MakeSubject, source: str
    ) -> None:
        subject = make_subject({"assets[0].source": source})

        issue = one(asset_sources(subject))

        assert (issue.path, issue.message) == (
            "assets[0].file",
            f"The asset 'harbour-plate' comes from the {source} and names no file.",
        )

    def test_the_quote_and_the_fix_say_where_the_file_is_counted_from(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(asset_sources(make_subject({"assets[0].source": "user"})))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "assets[0].file is not set and assets[0].source is user",
            FixKind.CREATIVE,
            "Set file to the path of the picture, counted from the folder of the package.",
        )

    def test_a_file_of_blanks_is_no_file(self, make_subject: MakeSubject) -> None:
        edits = {"assets[0].source": "user", "assets[0].file": " "}

        assert paths(asset_sources(make_subject(edits))) == ["assets[0].file"]

    def test_it_needs_no_brief(self, make_subject: MakeSubject) -> None:
        subject = looked_at(make_subject({**supplied_by("user"), **without("brief")}))

        assert asset_sources(subject) == []

    def test_a_file_the_disk_could_not_find_is_a_finding_at_the_file(
        self, make_subject: MakeSubject
    ) -> None:
        subject = looked_at(
            make_subject(base="kitchen"), {PHOTO: "was not found at '/media/after-photo.jpg'"}
        )

        issue = one(asset_sources(subject))

        assert (issue.path, issue.message) == (
            "assets[0].file",
            "The file 'after-photo.jpg' of the asset 'after-photo' "
            "was not found at '/media/after-photo.jpg'.",
        )

    def test_the_quote_and_the_fix_say_that_the_file_has_to_be_there(
        self, make_subject: MakeSubject
    ) -> None:
        subject = looked_at(make_subject(base="kitchen"), {PHOTO: "was not found at '/x'"})

        issue = one(asset_sources(subject))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "assets[0].file is 'after-photo.jpg'; "
            "a file the user or the library gives has to be there",
            FixKind.CREATIVE,
            "Put the file at that path, or point the asset at the file.",
        )

    def test_a_problem_of_another_file_is_not_this_assets(self, make_subject: MakeSubject) -> None:
        subject = looked_at(make_subject(base="kitchen"), {"other.jpg": "was not found at '/x'"})

        assert asset_sources(subject) == []

    def test_the_files_it_is_told_of_are_found_by_the_name_the_package_gives(
        self, make_subject: MakeSubject
    ) -> None:
        subject = looked_at(make_subject({**supplied_by("library")}), {"plate.png": "is gone"})

        assert [issue.path for issue in asset_sources(subject)] == ["assets[0].file"]


class TestTheDiskItself:
    @staticmethod
    def facts(make_subject: MakeSubject, folder: Path, edits: Json | None = None) -> Subject:
        subject = make_subject(edits, base="kitchen")
        return replace(subject, files=gather_file_facts(subject.package, folder))

    def test_a_file_beside_the_package_is_found(
        self, make_subject: MakeSubject, tmp_path: Path
    ) -> None:
        (tmp_path / PHOTO).write_bytes(b"x")

        assert asset_sources(self.facts(make_subject, tmp_path)) == []

    def test_a_file_that_is_not_there_is_a_finding_that_says_where_it_looked(
        self, make_subject: MakeSubject, tmp_path: Path
    ) -> None:
        issue = one(asset_sources(self.facts(make_subject, tmp_path)))

        assert issue.message == (
            f"The file 'after-photo.jpg' of the asset 'after-photo' "
            f"was not found at {str(tmp_path / PHOTO)!r}."
        )

    def test_a_folder_in_place_of_the_file_is_not_a_file(
        self, make_subject: MakeSubject, tmp_path: Path
    ) -> None:
        (tmp_path / PHOTO).mkdir()

        issue = one(asset_sources(self.facts(make_subject, tmp_path)))

        assert issue.message.endswith(f"is not a regular file at {str(tmp_path / PHOTO)!r}.")

    def test_a_path_inside_a_subfolder_is_read_from_the_folder_of_the_package(
        self, make_subject: MakeSubject, tmp_path: Path
    ) -> None:
        (tmp_path / "assets").mkdir()
        (tmp_path / "assets" / PHOTO).write_bytes(b"x")

        subject = self.facts(make_subject, tmp_path, {"assets[0].file": f"assets/{PHOTO}"})

        assert asset_sources(subject) == []
