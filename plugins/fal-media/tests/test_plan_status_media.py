"""Local forms in a plan input: the ledger finds the calls made with their uploads' addresses."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from fal_adopt_docs import adopted_row
from fal_ledger_docs import state_of
from fal_media_plan_docs import (
    CLIP_FILE,
    PLATE_FORM,
    TAIL_FORM,
    Uploads,
    clip_call,
    follow,
    ids_of,
    sent_follow,
    sent_shot,
    shot,
)
from fal_plan_docs import (
    CLIP_A1,
    CLIP_A2,
    FROM_IMAGES,
    LINK,
    PIER,
    PLATE,
    Call,
    MakeFile,
    plan_of,
    plate,
    request,
    rows_of,
    shipped_schemas,
    status_for,
)
from fal_upload_records_docs import (
    FILE_URL,
    OTHER_URL,
    PART_URL,
    VIDEO_URL,
    a_part,
    a_tail,
    an_upload,
    rows_in,
    sha,
    upload_file,
)
from falkit.media_links import FetchedSource, MediaLinks
from falkit.plan_status import PLANNED, status_as_sent
from falkit.upload_records import UploadRecords


class TestFormsBecomeTheAddressesOfTheirUploads:
    def test_a_call_that_sent_the_address_is_a_take_of_the_request(self) -> None:
        uploads = Uploads({PLATE_FORM: FILE_URL})
        call = Call("t1", FROM_IMAGES, sent_shot(FILE_URL))

        status = status_for(plan_of(shot(PLATE_FORM)), call, media=uploads)

        item = status.steps[0]
        assert ids_of(take.entry for take in item.takes) == ["t1"]
        assert item.state == "verified"
        assert item.unrecorded == ()
        assert item.media == {PLATE_FORM: FILE_URL}
        assert status.ad_hoc == ()

    def test_a_form_with_no_upload_leaves_the_request_unmatched_and_named(self) -> None:
        call = Call("t1", FROM_IMAGES, sent_shot(FILE_URL))

        status = status_for(plan_of(shot(PLATE_FORM)), call, media=Uploads({}))

        item = status.steps[0]
        assert item.takes == ()
        assert item.state == PLANNED
        assert item.unrecorded == (PLATE_FORM,)
        assert item.media == {}
        assert ids_of(item.altered) == ["t1"]

    def test_a_call_that_sent_the_form_as_text_is_no_take_of_the_request(self) -> None:
        call = Call("t1", FROM_IMAGES, sent_shot(PLATE_FORM))

        status = status_for(plan_of(shot(PLATE_FORM)), call, media=Uploads({}))

        assert status.steps[0].takes == ()
        assert ids_of(status.steps[0].altered) == ["t1"]

    def test_a_status_read_without_a_resolver_finds_no_upload_at_all(self) -> None:
        call = Call("t1", FROM_IMAGES, sent_shot(FILE_URL))

        status = status_for(plan_of(shot(PLATE_FORM)), call)

        assert status.steps[0].takes == ()
        assert status.steps[0].unrecorded == (PLATE_FORM,)

    def test_one_form_without_an_upload_holds_back_a_request_whatever_the_others_are(self) -> None:
        uploads = Uploads({"@file:one.png": FILE_URL})
        call = Call("t1", FROM_IMAGES, sent_shot(FILE_URL))

        status = status_for(plan_of(shot("@file:one.png", "@file:two.png")), call, media=uploads)

        item = status.steps[0]
        assert item.takes == ()
        assert item.media == {"@file:one.png": FILE_URL}
        assert item.unrecorded == ("@file:two.png",)

    def test_a_form_written_twice_is_looked_up_and_listed_once(self) -> None:
        uploads = Uploads({})

        status = status_for(plan_of(shot(PLATE_FORM, PLATE_FORM)), media=uploads)

        assert [text for text, _ in uploads.asked] == [PLATE_FORM]
        assert status.steps[0].unrecorded == (PLATE_FORM,)

    def test_a_form_deep_in_the_input_is_found(self) -> None:
        nested = request(
            id="shot",
            endpoint=FROM_IMAGES,
            input={"duration": "4", "elements": [{"frontal_image_url": PLATE_FORM}]},
        )

        status = status_for(plan_of(nested), media=Uploads({PLATE_FORM: FILE_URL}))

        assert status.steps[0].media == {PLATE_FORM: FILE_URL}

    @pytest.mark.parametrize(
        "text", ["@file:", "@file:   ", "@tail:clip", "@tail:clip:0", "@tail:clip:soon"]
    )
    def test_a_malformed_form_is_never_looked_up_and_stays_unrecorded(self, text: str) -> None:
        uploads = Uploads({text: FILE_URL})

        status = status_for(plan_of(shot(text)), media=uploads)

        assert status.steps[0].unrecorded == (text,)
        assert uploads.asked == []

    def test_a_request_without_forms_is_not_asked_about_anything(self) -> None:
        uploads = Uploads({})

        status = status_for(plan_of(plate()), Call("t1", PLATE, PIER), media=uploads)

        assert uploads.asked == []
        assert status.steps[0].media == {}
        assert status.steps[0].unrecorded == ()
        assert status.steps[0].state == "verified"

    def test_references_and_forms_resolve_side_by_side(self) -> None:
        document = plan_of(plate(), shot("@ref:plate", PLATE_FORM, depends_on=["plate"]))
        calls = (
            Call("t1", PLATE, PIER, url=LINK),
            Call("t2", FROM_IMAGES, sent_shot(LINK, FILE_URL)),
        )

        status = status_for(document, *calls, media=Uploads({PLATE_FORM: FILE_URL}))

        assert [item.state for item in status.steps] == ["verified", "verified"]

    def test_an_upload_made_again_gives_the_request_a_new_input(self) -> None:
        call = Call("t1", FROM_IMAGES, sent_shot(FILE_URL))

        status = status_for(plan_of(shot(PLATE_FORM)), call, media=Uploads({PLATE_FORM: OTHER_URL}))

        item = status.steps[0]
        assert item.takes == ()
        assert ids_of(item.altered) == ["t1"]
        assert item.unrecorded == ()
        assert item.next_attempt == 2


class TestTheFileATailIsCutFrom:
    def test_the_resolver_gets_the_fetched_file_of_the_request_the_tail_names(self) -> None:
        uploads = Uploads({TAIL_FORM: VIDEO_URL})

        status_for(plan_of(request(), follow(TAIL_FORM)), clip_call(), media=uploads)

        assert uploads.asked == [(TAIL_FORM, {"clip": CLIP_FILE})]

    @pytest.mark.parametrize(
        "call",
        [
            clip_call(state="completed"),
            clip_call(state="fetched", file=None),
            clip_call(state="pending"),
        ],
        ids=["not fetched yet", "fetched without a hash", "still out"],
    )
    def test_a_request_without_a_fetched_file_is_no_source(self, call: Call) -> None:
        uploads = Uploads({})

        status = status_for(plan_of(request(), follow(TAIL_FORM)), call, media=uploads)

        assert uploads.asked == [(TAIL_FORM, {})]
        assert status.steps[1].unrecorded == (TAIL_FORM,)

    def test_a_request_that_comes_later_is_no_source_yet(self) -> None:
        uploads = Uploads({})

        status_for(plan_of(follow(TAIL_FORM, id="early"), request()), clip_call(), media=uploads)

        assert uploads.asked == [(TAIL_FORM, {})]

    def test_the_best_take_of_the_request_is_the_source(self) -> None:
        first = clip_call("t1", CLIP_FILE, CLIP_A1, started=100.0)
        newer = FetchedSource(sha("second take"), "/work/out/second.mp4")
        second = clip_call("t2", newer, CLIP_A2, started=200.0)
        uploads = Uploads({})

        status_for(plan_of(request(), follow(TAIL_FORM)), first, second, media=uploads)

        assert uploads.asked == [(TAIL_FORM, {"clip": newer})]

    def test_a_verified_take_is_the_source_over_a_newer_one_that_is_not_fetched(self) -> None:
        verified = clip_call("t1", CLIP_FILE, CLIP_A1, started=100.0)
        newer = clip_call("t2", None, CLIP_A2, started=200.0, state="completed")
        uploads = Uploads({})

        status_for(plan_of(request(), follow(TAIL_FORM)), verified, newer, media=uploads)

        assert uploads.asked == [(TAIL_FORM, {"clip": CLIP_FILE})]

    def test_a_tail_waits_for_its_source_and_names_the_upload_it_lacks(self) -> None:
        uploads = Uploads({})

        status = status_for(
            plan_of(request(), follow(TAIL_FORM)), clip_call(state="completed"), media=uploads
        )

        assert status.steps[1].waiting_for == ("clip",)
        assert status.steps[1].unrecorded == (TAIL_FORM,)


class TestTheFilesTheStatusKnows:
    def test_each_request_with_a_fetched_file_gives_it_by_its_id(self) -> None:
        status = status_for(plan_of(request(), plate()), clip_call())

        assert status.sources == {"clip": CLIP_FILE}

    @pytest.mark.parametrize(
        "call",
        [
            clip_call(state="completed"),
            clip_call(state="fetched", file=None),
            clip_call(state="pending"),
        ],
        ids=["not fetched yet", "fetched without a hash", "still out"],
    )
    def test_a_request_without_a_fetched_file_gives_none(self, call: Call) -> None:
        assert status_for(plan_of(request()), call).sources == {}

    def test_the_best_take_gives_the_file(self) -> None:
        first = clip_call("t1", CLIP_FILE, CLIP_A1, started=100.0)
        newer = FetchedSource(sha("second take"), "/work/out/second.mp4")
        second = clip_call("t2", newer, CLIP_A2, started=200.0)

        status = status_for(plan_of(request()), first, second)

        assert status.sources == {"clip": newer}

    def test_a_plan_with_no_calls_knows_no_file(self) -> None:
        assert status_for(plan_of(request())).sources == {}


class TestFindingTheUploadsByTheirBytes:
    """The whole chain: a file on the disk, a row of the records, the call in the ledger."""

    @staticmethod
    def links(upload_records: UploadRecords, folder: Path | None) -> MediaLinks:
        return MediaLinks(upload_records.read(), folder)

    def test_a_file_that_went_up_leads_to_the_call_made_with_its_address(
        self, make_file: MakeFile, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        upload_file(upload_records, make_file("film/plate.png", b"the plate"))
        call = Call("t1", FROM_IMAGES, sent_shot(FILE_URL))

        status = status_for(
            plan_of(shot(PLATE_FORM)), call, media=self.links(upload_records, tmp_path / "film")
        )

        assert status.steps[0].state == "verified"
        assert status.steps[0].media == {PLATE_FORM: FILE_URL}

    def test_the_same_file_under_two_paths_is_one_record_and_one_address(
        self, make_file: MakeFile, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        upload_file(upload_records, make_file("film/plate.png", b"the plate"))
        make_file("film/copy/plate.png", b"the plate")
        document = plan_of(shot(PLATE_FORM), shot("@file:copy/plate.png", id="again"))
        calls = (
            Call("t1", FROM_IMAGES, sent_shot(FILE_URL)),
            Call("t2", FROM_IMAGES, sent_shot(FILE_URL, name="again")),
        )

        status = status_for(document, *calls, media=self.links(upload_records, tmp_path / "film"))

        assert [item.state for item in status.steps] == ["verified", "verified"]
        assert len(rows_in(upload_records)) == 1

    def test_two_uploads_of_one_file_give_the_newer_address(
        self, make_file: MakeFile, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        plate_file = make_file("film/plate.png", b"the plate")
        upload_file(upload_records, plate_file, FILE_URL)
        upload_file(upload_records, plate_file, OTHER_URL)
        newer = Call("t2", FROM_IMAGES, sent_shot(OTHER_URL))

        status = status_for(
            plan_of(shot(PLATE_FORM)), newer, media=self.links(upload_records, tmp_path / "film")
        )

        assert status.steps[0].media == {PLATE_FORM: OTHER_URL}
        assert ids_of(take.entry for take in status.steps[0].takes) == ["t2"]

    def test_a_call_made_with_the_older_address_of_the_bytes_is_still_a_take(
        self, make_file: MakeFile, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        plate_file = make_file("film/plate.png", b"the plate")
        upload_file(upload_records, plate_file, FILE_URL)
        upload_file(upload_records, plate_file, OTHER_URL)
        older = Call("t1", FROM_IMAGES, sent_shot(FILE_URL))

        status = status_for(
            plan_of(shot(PLATE_FORM)), older, media=self.links(upload_records, tmp_path / "film")
        )

        assert status.steps[0].state == "verified"
        assert ids_of(take.entry for take in status.steps[0].takes) == ["t1"]
        assert status.steps[0].altered == ()
        # The next call still goes out under the newest address.
        assert status.steps[0].media == {PLATE_FORM: OTHER_URL}

    def test_a_call_under_the_address_of_other_bytes_is_not_a_take(
        self, make_file: MakeFile, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        plate_file = make_file("film/plate.png", b"the plate")
        upload_file(upload_records, plate_file, FILE_URL)
        upload_file(upload_records, plate_file, OTHER_URL)
        upload_file(upload_records, make_file("film/other.png", b"another plate"), PART_URL)
        stranger = Call("t1", FROM_IMAGES, sent_shot(PART_URL))

        status = status_for(
            plan_of(shot(PLATE_FORM)), stranger, media=self.links(upload_records, tmp_path / "film")
        )

        assert status.steps[0].takes == ()
        assert ids_of(status.steps[0].altered) == ["t1"]

    def test_takes_made_under_the_older_and_the_newer_address_are_both_takes(
        self, make_file: MakeFile, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        plate_file = make_file("film/plate.png", b"the plate")
        upload_file(upload_records, plate_file, FILE_URL)
        upload_file(upload_records, plate_file, OTHER_URL)
        calls = (
            Call("t1", FROM_IMAGES, sent_shot(FILE_URL), started=100.0),
            Call("t2", FROM_IMAGES, sent_shot(OTHER_URL), started=200.0),
        )

        status = status_for(
            plan_of(shot(PLATE_FORM)), *calls, media=self.links(upload_records, tmp_path / "film")
        )

        assert sorted(ids_of(take.entry for take in status.steps[0].takes)) == ["t1", "t2"]

    def test_a_call_under_an_older_address_is_claimed_by_one_request_only(
        self, make_file: MakeFile, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        plate_file = make_file("film/plate.png", b"the plate")
        upload_file(upload_records, plate_file, FILE_URL)
        upload_file(upload_records, plate_file, OTHER_URL)
        document = plan_of(shot(PLATE_FORM), shot(PLATE_FORM, id="again"))
        older = Call("t1", FROM_IMAGES, sent_shot(FILE_URL))

        status = status_for(document, older, media=self.links(upload_records, tmp_path / "film"))

        claimed = [ids_of(take.entry for take in item.takes) for item in status.steps]
        assert claimed.count(["t1"]) == 1

    def test_a_form_with_three_uploads_finds_a_call_under_the_oldest(
        self, make_file: MakeFile, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        plate_file = make_file("film/plate.png", b"the plate")
        for url in (FILE_URL, OTHER_URL, PART_URL):
            upload_file(upload_records, plate_file, url)
        oldest = Call("t1", FROM_IMAGES, sent_shot(FILE_URL))

        status = status_for(
            plan_of(shot(PLATE_FORM)), oldest, media=self.links(upload_records, tmp_path / "film")
        )

        assert ids_of(take.entry for take in status.steps[0].takes) == ["t1"]

    def test_an_adoption_made_under_the_older_address_still_stands(
        self, make_file: MakeFile, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        plate_file = make_file("film/plate.png", b"the plate")
        upload_file(upload_records, plate_file, FILE_URL)
        upload_file(upload_records, plate_file, OTHER_URL)
        taken = Call("t1", FROM_IMAGES, {"duration": "4", "image_urls": [FILE_URL], "prompt": "x"})
        made_for: dict[str, object] = {"duration": "4", "image_urls": [FILE_URL]}
        rows = [*rows_of(taken), adopted_row("t1", "shot", made_for, plan_id="demo")]

        status = status_as_sent(
            plan_of(shot(PLATE_FORM)),
            state_of(*rows),
            shipped_schemas(),
            self.links(upload_records, tmp_path / "film"),
        )

        assert ids_of(take.entry for take in status.steps[0].takes) == ["t1"]
        assert status.steps[0].takes[0].adopted is not None

    def test_a_plan_moved_to_another_folder_keeps_finding_its_files(
        self, make_file: MakeFile, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        upload_file(upload_records, make_file("film/plate.png", b"the plate"))
        make_file("moved/plate.png", b"the plate")
        document = replace(plan_of(shot(PLATE_FORM)), folder=tmp_path / "moved")
        call = Call("t1", FROM_IMAGES, sent_shot(FILE_URL))

        status = status_for(document, call, media=self.links(upload_records, document.folder))

        assert status.steps[0].state == "verified"

    def test_a_plan_moved_without_its_files_has_nothing_uploaded(
        self, make_file: MakeFile, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        upload_file(upload_records, make_file("film/plate.png", b"the plate"))
        document = replace(plan_of(shot(PLATE_FORM)), folder=tmp_path / "moved")

        status = status_for(document, media=self.links(upload_records, document.folder))

        assert status.steps[0].unrecorded == (PLATE_FORM,)

    def test_a_file_edited_after_its_upload_is_unrecorded_again(
        self, make_file: MakeFile, upload_records: UploadRecords, tmp_path: Path
    ) -> None:
        upload_file(upload_records, make_file("film/plate.png", b"the plate"))
        make_file("film/plate.png", b"the plate, retouched")
        call = Call("t1", FROM_IMAGES, sent_shot(FILE_URL))

        status = status_for(
            plan_of(shot(PLATE_FORM)), call, media=self.links(upload_records, tmp_path / "film")
        )

        assert status.steps[0].unrecorded == (PLATE_FORM,)
        assert ids_of(status.steps[0].altered) == ["t1"]

    @pytest.mark.parametrize(
        ("form", "recorded"),
        [(TAIL_FORM, True), ("@tail:clip:3.0", True), ("@tail:clip:2.5", False)],
    )
    def test_a_tail_leads_to_the_call_made_with_the_address_of_its_upload(
        self, upload_records: UploadRecords, form: str, recorded: bool
    ) -> None:
        upload_records.add_upload(an_upload(a_tail("clip", 3.0, "clip output"), VIDEO_URL, "tail"))
        calls = (clip_call(), Call("t2", FROM_IMAGES, sent_follow(VIDEO_URL)))

        status = status_for(
            plan_of(request(), follow(form)), *calls, media=self.links(upload_records, None)
        )

        assert (status.steps[1].state == "verified") is recorded
        assert (status.steps[1].unrecorded == ()) is recorded

    def test_a_retaken_source_needs_its_tail_uploaded_again(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_tail("clip", 3.0, "clip output"), VIDEO_URL, "tail"))
        retake = FetchedSource(sha("second take"), "/work/out/second.mp4")
        calls = (
            clip_call("t1", CLIP_FILE, CLIP_A1, started=100.0),
            clip_call("t2", retake, CLIP_A2, started=200.0),
            Call("t3", FROM_IMAGES, sent_follow(VIDEO_URL), started=300.0),
        )

        status = status_for(
            plan_of(request(), follow(TAIL_FORM)), *calls, media=self.links(upload_records, None)
        )

        assert status.steps[1].takes == ()
        assert status.steps[1].unrecorded == (TAIL_FORM,)
        assert ids_of(status.steps[1].altered) == ["t3"]

    @pytest.mark.parametrize(
        ("form", "recorded"),
        [
            ("@part:clip:0.5:4", True),
            ("@part:clip:0.50:4.0", True),
            ("@part:clip:0.5:3.5", False),
            ("@part:clip:1:4", False),
        ],
    )
    def test_a_part_leads_to_the_call_made_with_the_address_of_its_upload(
        self, upload_records: UploadRecords, form: str, recorded: bool
    ) -> None:
        upload_records.add_upload(
            an_upload(a_part("clip", 0.5, 4.0, "clip output"), PART_URL, "part")
        )
        calls = (clip_call(), Call("t2", FROM_IMAGES, sent_follow(PART_URL)))

        status = status_for(
            plan_of(request(), follow(form)), *calls, media=self.links(upload_records, None)
        )

        assert (status.steps[1].state == "verified") is recorded
        assert (status.steps[1].unrecorded == ()) is recorded

    def test_a_retaken_source_needs_its_part_cut_and_uploaded_again(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(
            an_upload(a_part("clip", 0.5, 4.0, "clip output"), PART_URL, "part")
        )
        retake = FetchedSource(sha("second take"), "/work/out/second.mp4")
        calls = (
            clip_call("t1", CLIP_FILE, CLIP_A1, started=100.0),
            clip_call("t2", retake, CLIP_A2, started=200.0),
            Call("t3", FROM_IMAGES, sent_follow(PART_URL), started=300.0),
        )

        status = status_for(
            plan_of(request(), follow("@part:clip:0.5:4")),
            *calls,
            media=self.links(upload_records, None),
        )

        assert status.sources["clip"] == retake
        assert status.steps[1].takes == ()
        assert status.steps[1].state == PLANNED
        assert status.steps[1].unrecorded == ("@part:clip:0.5:4",)
        assert ids_of(status.steps[1].altered) == ["t3"]
