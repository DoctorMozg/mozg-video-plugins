"""Reading a listing file: the contract holds it, and the typed model keeps what checks read."""

from __future__ import annotations

from pathlib import Path

import pytest
from listing_docs import MakeListing, MakeListingDocument, WriteListing
from listing_docs import make_listing as make_listing  # the fixture
from listing_docs import make_listing_document as make_listing_document  # the fixture
from listing_docs import write_listing as write_listing  # the fixture
from pubkit.listing_loader import ListingError, listing_of, read_listing
from pubkit.listing_model import Origin, Target


class TestReading:
    def test_the_example_is_read_into_its_targets(self, make_listing: MakeListing) -> None:
        listing = make_listing()

        assert (listing.listing_id, listing.package_id, listing.language) == (
            "harbour-morning-l1",
            "harbour-morning",
            "en",
        )
        assert listing.targets == (Target.YOUTUBE_SHORT, Target.INSTAGRAM_REEL, Target.TIKTOK)

    def test_a_whole_listing_keeps_the_chapters_and_the_titles(
        self, make_listing: MakeListing
    ) -> None:
        video = make_listing(whole=True).youtube_video

        assert video is not None
        assert [(each.at_s, each.title) for each in video.chapters] == [
            (0, "The pier at dawn"),
            (12, "The boat leaves"),
            (24, "Open water"),
        ]
        assert len(video.titles) == 1
        assert video.ai_use is True

    def test_the_provenance_is_kept(self, make_listing: MakeListing) -> None:
        listing = make_listing()

        assert listing.keywords[0].origin is Origin.USER
        assert listing.sources[1].refs == ("b2", "f2", "f3")
        assert listing.rejected[0].target is Target.YOUTUBE_SHORT

    def test_a_file_is_read_from_disk(self, write_listing: WriteListing) -> None:
        assert read_listing(write_listing()).package_id == "harbour-morning"


SERIES = {"title": "Harbour Days", "episode": 7, "episodes": 10}


class TestSeriesAndCategories:
    def test_the_series_is_kept(self, make_listing: MakeListing) -> None:
        listing = make_listing({"series": SERIES})

        assert listing.series is not None
        assert (listing.series.title, listing.series.episode, listing.series.episodes) == (
            "Harbour Days",
            7,
            10,
        )

    def test_a_listing_outside_a_series_has_none(self, make_listing: MakeListing) -> None:
        assert make_listing().series is None

    def test_a_series_without_a_count_keeps_none(self, make_listing: MakeListing) -> None:
        listing = make_listing({"series": {"title": "Harbour Days", "episode": 7}})

        assert listing.series is not None
        assert listing.series.episodes is None

    def test_a_short_keeps_its_tags_and_a_category_id(self, make_listing: MakeListing) -> None:
        listing = make_listing(
            {
                "targets.youtube_short.tags": ["harbour", "morning"],
                "targets.youtube_short.category_id": "24",
            },
            whole=True,
        )

        assert listing.youtube_short is not None
        assert listing.youtube_short.tags == ("harbour", "morning")
        assert listing.youtube_short.category_id == "24"
        assert listing.youtube_video is not None
        assert listing.youtube_video.category_id is None


class TestTheVersion:
    def test_an_older_minor_of_the_same_major_is_read(
        self, make_listing_document: MakeListingDocument
    ) -> None:
        document = make_listing_document({"contract_version": "0.1.0"})

        assert listing_of(document, "old.json").package_id == "harbour-morning"

    def test_an_older_minor_is_still_held_to_the_shape(
        self, make_listing_document: MakeListingDocument
    ) -> None:
        document = make_listing_document(
            {"contract_version": "0.1.0", "targets.tiktok.hashtags": "#a"}
        )

        with pytest.raises(ListingError, match="hashtags"):
            listing_of(document, "old.json")

    def test_a_newer_minor_is_refused_with_the_remedy(
        self, make_listing_document: MakeListingDocument
    ) -> None:
        document = make_listing_document({"contract_version": "0.9.0"})

        with pytest.raises(
            ListingError, match=r"newer than this plugin reads .*update the publish"
        ):
            listing_of(document, "new.json")

    def test_another_major_is_refused(self, make_listing_document: MakeListingDocument) -> None:
        document = make_listing_document({"contract_version": "1.0.0"})

        with pytest.raises(ListingError, match="another major"):
            listing_of(document, "other.json")

    @pytest.mark.parametrize("version", ["0.2", "latest", 2])
    def test_a_version_that_is_not_three_numbers_is_refused(
        self, make_listing_document: MakeListingDocument, version: object
    ) -> None:
        document = make_listing_document({"contract_version": version})

        with pytest.raises(ListingError, match="three numbers"):
            listing_of(document, "odd.json")


class TestRefusing:
    def test_a_document_that_breaks_the_contract_is_refused_with_its_place(
        self, make_listing_document: MakeListingDocument
    ) -> None:
        document = make_listing_document({"targets.tiktok.hashtags": "#a"})

        with pytest.raises(ListingError, match=r"breaks the upload-listing contract: .*hashtags"):
            listing_of(document, "listing.json")

    def test_a_file_that_is_not_json_is_refused(self, tmp_path: Path) -> None:
        path = tmp_path / "listing.json"
        path.write_text("{not json", encoding="utf-8")

        with pytest.raises(ListingError, match=r"listing\.json"):
            read_listing(path)

    def test_a_missing_file_is_refused_by_name(self, tmp_path: Path) -> None:
        with pytest.raises(ListingError, match=r"missing\.json"):
            read_listing(tmp_path / "missing.json")

    def test_the_path_must_be_a_path(self) -> None:
        with pytest.raises(ValueError, match="path must be a Path"):
            read_listing("listing.json")  # type: ignore[arg-type]
