"""`pubkit listing view`: the listing as Markdown to read and to copy from."""

from __future__ import annotations

import io
from collections.abc import Callable
from pathlib import Path

import pytest
from listing_docs import (
    MakeListing,
    WriteListing,
    make_listing,
    make_listing_document,
    write_listing,
)
from pubkit.app import main
from pubkit.cli import EXIT_OK, EXIT_USAGE
from pubkit.listing_view import MARK, listing_view

__all__ = ["make_listing", "make_listing_document", "write_listing"]

Run = Callable[..., tuple[int, str, str]]


@pytest.fixture
def run_view(write_listing: WriteListing) -> Run:
    def run(*argv: str, whole: bool = False) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        status = main(["listing", "view", str(write_listing(whole=whole)), *argv], out, err)
        return status, out.getvalue(), err.getvalue()

    return run


class TestTheText:
    def test_it_begins_with_the_mark_and_names_the_listing(self, make_listing: MakeListing) -> None:
        lines = listing_view(make_listing()).splitlines()

        assert lines[0] == MARK
        assert lines[2] == "# harbour-morning-l1: upload text (en)"

    def test_each_target_has_a_section_in_the_order_of_the_contract(
        self, make_listing: MakeListing
    ) -> None:
        text = listing_view(make_listing(whole=True))

        headings = [line for line in text.splitlines() if line.startswith("## ")]
        assert headings[:4] == [
            "## YouTube video",
            "## YouTube Short",
            "## Instagram Reel",
            "## TikTok",
        ]

    def test_a_description_is_copied_whole_inside_a_fence(self, make_listing: MakeListing) -> None:
        listing = make_listing()
        text = listing_view(listing)

        assert listing.youtube_short is not None
        assert f"```text\n{listing.youtube_short.description}\n```" in text

    def test_a_fence_is_longer_than_any_run_of_backticks_in_the_text(
        self, make_listing: MakeListing
    ) -> None:
        text = listing_view(make_listing({"targets.tiktok.caption": "a ``` b #harbour"}))

        assert "````text\na ``` b #harbour\n````" in text

    def test_the_labels_the_sources_the_words_and_the_rejected_are_listed(
        self, make_listing: MakeListing
    ) -> None:
        text = listing_view(make_listing())

        assert "AI label: on" in text
        assert "- A fisherman coils his rope before the town wakes. (b1, narration_s01)" in text
        assert "- harbour (user)" in text
        assert "- youtube_short title: You will not believe what leaves this harbour" in text
        assert "promises a surprise the script does not hold" in text

    def test_a_listing_without_a_long_video_has_no_section_for_it(
        self, make_listing: MakeListing
    ) -> None:
        assert "## YouTube video" not in listing_view(make_listing())


class TestTheCommand:
    def test_it_prints_the_view(self, run_view: Run) -> None:
        status, out, err = run_view()

        assert (status, err) == (EXIT_OK, "")
        assert out.splitlines()[0] == MARK

    def test_it_writes_a_new_file_and_leaves_an_unchanged_one(
        self, run_view: Run, tmp_path: Path
    ) -> None:
        target = tmp_path / "listing.md"

        first = run_view("--out", str(target))
        second = run_view("--out", str(target))

        assert (first[0], second[0]) == (EXIT_OK, EXIT_OK)
        assert first[1].startswith("created")
        assert second[1].startswith("unchanged")
        assert target.read_text(encoding="utf-8").splitlines()[0] == MARK

    def test_it_replaces_a_file_it_generated(self, run_view: Run, tmp_path: Path) -> None:
        target = tmp_path / "listing.md"
        run_view("--out", str(target))

        status, out, _ = run_view("--out", str(target), whole=True)

        assert (status, out.split()[0]) == (EXIT_OK, "replaced")

    def test_it_never_replaces_a_file_it_did_not_generate(
        self, run_view: Run, tmp_path: Path
    ) -> None:
        target = tmp_path / "listing.md"
        target.write_text("my own notes\n", encoding="utf-8")

        status, out, err = run_view("--out", str(target))

        assert (status, out) == (3, "")
        assert "not replaced" in err
        assert target.read_text(encoding="utf-8") == "my own notes\n"

    def test_a_missing_folder_for_the_file_is_a_usage_error(
        self, run_view: Run, tmp_path: Path
    ) -> None:
        status, _, err = run_view("--out", str(tmp_path / "none" / "listing.md"))

        assert status == EXIT_USAGE
        assert "folder" in err


class TestUploadFields:
    def test_a_short_shows_its_tags_and_category_id(self, make_listing: MakeListing) -> None:
        listing = make_listing(
            {
                "targets.youtube_short.tags": ["harbour", "morning"],
                "targets.youtube_short.category_id": "24",
            }
        )

        text = listing_view(listing)

        assert "Tags: harbour, morning" in text
        assert "Category id: 24" in text

    def test_a_video_shows_its_category_id(self, make_listing: MakeListing) -> None:
        text = listing_view(make_listing({"targets.youtube_video.category_id": "22"}, whole=True))

        assert "Category id: 22" in text

    def test_nothing_is_shown_when_none_is_set(self, make_listing: MakeListing) -> None:
        text = listing_view(make_listing())

        assert "Category id" not in text
        assert "Tags:" not in text
