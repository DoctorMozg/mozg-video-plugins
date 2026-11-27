"""upload.md: the fields of each upload screen, filled from the listing or marked DECIDE."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path

import pytest
from dvrkit.upload_listing import Listing, ListingError, read_listing
from dvrkit.upload_notes import CoverNote, NoteFile, UploadNotes

GOLDEN = Path(__file__).parent / "golden"
UPDATE = "DVR_UPDATE_GOLDEN"

TEXT = "A fisherman coils his rope and slips out through the mist.\n\n#harbour #morning"
LISTING = {
    "contract_version": "0.1.0",
    "listing_id": "harbour-l1",
    "package_id": "harbour",
    "language": "en",
    "targets": {
        "youtube_video": {
            "titles": ["A fisherman leaves a misty harbour", "Morning at the harbour"],
            "description": TEXT,
            "hashtags": ["#harbour", "#morning"],
            "tags": ["harbour", "fishing boat"],
            "default_language": "en",
            "ai_use": True,
        },
        "youtube_short": {
            "title": "A fisherman leaves a misty harbour",
            "description": TEXT,
            "hashtags": ["#harbour", "#morning"],
            "related_video": "A fisherman leaves a misty harbour",
            "ai_use": True,
        },
        "instagram_reel": {"caption": TEXT, "hashtags": ["#harbour", "#morning"], "ai_info": True},
        "tiktok": {"caption": TEXT, "hashtags": ["#harbour", "#morning"], "is_aigc": True},
    },
    "sources": [],
}
QC = "1080x1920 30.00 fps, 12.00 s, -14.0 LUFS, true peak -1.8 dBTP; ok"
FILES = [
    NoteFile("youtube_shorts", "youtube_shorts.mp4", QC),
    NoteFile("instagram_reels", "instagram_reels.mp4", QC),
    NoteFile("tiktok", "tiktok.mp4", QC),
    NoteFile("youtube", "youtube.mp4", "1920x1080 30.00 fps, 12.00 s, -14.0 LUFS; ok"),
]


def write_listing(folder: Path, document: Mapping[str, object]) -> Path:
    path = folder / "listing.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


@pytest.fixture
def listing(tmp_path: Path) -> Listing:
    found = read_listing(write_listing(tmp_path, LISTING))
    assert found is not None
    return found


def matches_golden(name: str, text: str) -> None:
    path = GOLDEN / name
    if os.environ.get(UPDATE):
        path.write_text(text, encoding="utf-8")
    assert text == path.read_text(encoding="utf-8")


class TestReadListing:
    def test_a_folder_without_a_listing_gives_none(self, tmp_path: Path) -> None:
        assert read_listing(tmp_path / "listing.json") is None

    def test_every_target_the_listing_has_is_read(self, listing: Listing) -> None:
        assert listing.listing_id == "harbour-l1"
        assert listing.youtube_short is not None
        assert listing.youtube_short.related_video == "A fisherman leaves a misty harbour"
        assert listing.youtube_video is not None
        assert listing.youtube_video.titles[1] == "Morning at the harbour"
        assert listing.tiktok is not None
        assert listing.tiktok.is_aigc is True
        assert listing.instagram_reel is not None
        assert listing.instagram_reel.ai_info is True

    def test_a_target_the_listing_lacks_is_none(self, tmp_path: Path) -> None:
        targets = {"tiktok": LISTING["targets"]["tiktok"]}  # type: ignore[index]
        found = read_listing(write_listing(tmp_path, {**LISTING, "targets": targets}))

        assert found is not None
        assert (found.tiktok is not None, found.youtube_short, found.instagram_reel) == (
            True,
            None,
            None,
        )

    def test_a_version_this_does_not_read_is_refused(self, tmp_path: Path) -> None:
        path = write_listing(tmp_path, {**LISTING, "contract_version": "0.2.0"})

        with pytest.raises(ListingError, match=r"contract_version '0\.2\.0' is not one this reads"):
            read_listing(path)

    def test_a_wrong_field_is_named_with_its_place_and_value(self, tmp_path: Path) -> None:
        bad = {"tiktok": {"caption": "x", "hashtags": ["#a"], "is_aigc": "yes"}}
        path = write_listing(tmp_path, {**LISTING, "targets": bad})

        with pytest.raises(ListingError, match=r"targets\.tiktok\.is_aigc must be true or false"):
            read_listing(path)

    def test_text_that_is_not_json_is_refused(self, tmp_path: Path) -> None:
        path = tmp_path / "listing.json"
        path.write_text("{not json", encoding="utf-8")

        with pytest.raises(ListingError, match="is not JSON"):
            read_listing(path)


class TestUploadNotes:
    def test_a_full_listing_fills_every_text_field(self, listing: Listing) -> None:
        matches_golden("upload_full.golden", UploadNotes(listing).render("cut-v3", FILES))

    def test_a_folder_without_a_listing_says_so_and_decides_every_text_field(self) -> None:
        text = UploadNotes(None).render("cut-v3", FILES)

        matches_golden("upload_none.golden", text)
        assert "There is no listing.json beside the film" in text

    def test_a_target_missing_from_the_listing_is_marked_for_that_platform_only(
        self, tmp_path: Path
    ) -> None:
        targets = {"tiktok": LISTING["targets"]["tiktok"]}  # type: ignore[index]
        found = read_listing(write_listing(tmp_path, {**LISTING, "targets": targets}))

        text = UploadNotes(found).render("cut-v3", FILES)

        assert text.count("no text for this platform in the listing: DECIDE") == 3
        assert "- **Caption:** DECIDE\n- **Hashtags in the text:** DECIDE" in text

    def test_the_ai_toggle_is_on_with_no_listing_and_flags_a_listing_that_says_off(
        self, tmp_path: Path
    ) -> None:
        assert "- **AI label:** On" in UploadNotes(None).render("v", FILES)
        off = {"tiktok": {"caption": "x", "hashtags": ["#a"], "is_aigc": False}}
        found = read_listing(write_listing(tmp_path, {**LISTING, "targets": off}))

        text = UploadNotes(found).render("v", FILES)

        assert "- **AI-generated content:** DECIDE (the listing says off, the rule is on)" in text

    def test_a_cover_is_named_with_its_second_and_the_grid_line(self, listing: Listing) -> None:
        cover = CoverNote("tiktok_cover.jpg", second=4.5, grid="grid band checked")
        files = [NoteFile("tiktok", "tiktok.mp4", QC, cover)]

        text = UploadNotes(listing).render("v", files)

        assert "- **Cover:** `tiktok_cover.jpg`; frame at 4.5 s; grid band checked" in text
        assert "| TikTok | `tiktok.mp4` |" in text

    def test_a_platform_with_no_cover_says_so(self, listing: Listing) -> None:
        text = UploadNotes(listing).render("v", [NoteFile("tiktok", "tiktok.mp4", QC)])

        assert "- **Cover:** DECIDE (none was made)" in text
