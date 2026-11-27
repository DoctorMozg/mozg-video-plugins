"""Finding the upload of a frame cut from a fetched video: by its source and its second."""

from __future__ import annotations

import pytest
from fal_plan_docs import plan_of, request
from fal_upload_records_docs import FILE_URL, OTHER_URL, VIDEO_URL, a_file, a_tail, an_upload, sha
from falkit.media_forms import FrameForm
from falkit.media_links import FetchedSource, MediaLinks, links_for
from falkit.upload_records import FrameOrigin, UploadRecords

FRAME_URL = "https://v3.fal.media/files/heron/frame.png"
FETCHED = FetchedSource(sha("s02 output"), "/work/out/s02.mp4")
SOURCES = {"s02": FETCHED}


def frame_form(source: str = "s02", seconds: float = 4.5) -> FrameForm:
    return FrameForm(source, seconds, f"@frame:{source}:{seconds:g}")


def a_frame(seconds: float = 4.5, source: str = "s02 output") -> FrameOrigin:
    return FrameOrigin("s02", seconds, sha(source))


@pytest.fixture
def links(upload_records: UploadRecords) -> MediaLinks:
    """Links over records that hold one frame, at 4.5 s of the fetched output of s02."""
    upload_records.add_upload(an_upload(a_frame(), FRAME_URL, "frame"))
    return MediaLinks(upload_records.read(), None)


class TestTheUploadOfAFrame:
    @pytest.mark.parametrize("seconds", [4.5, 4.5004])
    def test_a_frame_is_found_by_the_fetched_file_it_was_cut_from_and_its_second(
        self, links: MediaLinks, seconds: float
    ) -> None:
        assert links.url_of(frame_form(seconds=seconds), SOURCES) == FRAME_URL

    @pytest.mark.parametrize("seconds", [0, 4.49, 4.51, 45])
    def test_another_second_is_another_frame(self, links: MediaLinks, seconds: float) -> None:
        assert links.url_of(frame_form(seconds=seconds), SOURCES) is None

    def test_a_retake_of_the_request_is_another_source_and_so_another_frame(
        self, links: MediaLinks
    ) -> None:
        retaken = {"s02": FetchedSource(sha("a retake of s02"), "/work/out/s02-a2.mp4")}

        assert links.url_of(frame_form(), retaken) is None

    def test_a_request_without_a_fetched_file_has_no_frame(self, links: MediaLinks) -> None:
        assert links.url_of(frame_form(), {}) is None
        assert links.url_of(frame_form("s03"), SOURCES) is None

    def test_a_frame_at_second_0_is_found(self, upload_records: UploadRecords) -> None:
        upload_records.add_upload(an_upload(a_frame(seconds=0), FRAME_URL, "first frame"))

        links = MediaLinks(upload_records.read(), None)

        assert links.url_of(frame_form(seconds=0), SOURCES) == FRAME_URL

    def test_the_same_frame_uploaded_twice_gives_the_newer(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_frame(), FRAME_URL, "first cut"))
        upload_records.add_upload(an_upload(a_frame(), OTHER_URL, "second cut"))

        links = MediaLinks(upload_records.read(), None)

        assert links.url_of(frame_form(), SOURCES) == OTHER_URL

    def test_a_tail_of_the_same_second_is_no_frame_and_a_frame_no_tail(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_tail(seconds=3.0), VIDEO_URL, "tail"))

        links = MediaLinks(upload_records.read(), None)

        assert links.url_of(frame_form(seconds=3.0), SOURCES) is None

    def test_a_file_that_happens_to_have_the_hash_of_the_source_is_no_frame(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_file(source="s02 output"), FILE_URL, "file"))

        links = MediaLinks(upload_records.read(), None)

        assert links.url_of(frame_form(), SOURCES) is None


class TestTheLinksOfAPlanWithAFrame:
    @pytest.mark.parametrize("form", ["@frame:clip:2", "@frame:clip", "@frame:clip:0"])
    def test_a_plan_with_a_frame_gets_links(self, form: str, upload_records: UploadRecords) -> None:
        document = plan_of(request(input={"duration": "4", "image_url": form}))

        assert isinstance(links_for(document, lambda: upload_records), MediaLinks)


class TestEveryUploadOfAFrame:
    def test_each_address_of_the_same_frame_is_listed_newest_first(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_frame(), FRAME_URL, "frame"))
        upload_records.add_upload(an_upload(a_frame(), OTHER_URL, "frame"))
        upload_records.add_upload(an_upload(a_frame(seconds=9), VIDEO_URL, "later frame"))

        links = MediaLinks(upload_records.read(), None)

        assert links.urls_of(frame_form(), SOURCES) == (OTHER_URL, FRAME_URL)
        assert links.url_of(frame_form(), SOURCES) == OTHER_URL

    def test_a_frame_never_uploaded_has_no_address(self, links: MediaLinks) -> None:
        assert links.urls_of(frame_form(seconds=2), SOURCES) == ()
