"""Which request runs next with local media: the uploads it waits for, the input it sends."""

from __future__ import annotations

from collections.abc import Mapping

import pytest
from fal_media_plan_docs import (
    CLIP_FILE,
    PLATE_FORM,
    TAIL_FORM,
    Uploads,
    clip_call,
    follow,
    sent_follow,
    sent_shot,
    shot,
)
from fal_plan_docs import (
    FROM_IMAGES,
    LINK,
    PIER,
    PLATE,
    Call,
    Json,
    plan_of,
    plate,
    request,
    shipped_estimator,
    status_for,
)
from fal_upload_records_docs import FILE_URL, OTHER_URL, VIDEO_URL
from falkit.media_links import MediaResolver
from falkit.plan_next import NextStep, NextStepError, Standing, choose, retake, standings
from falkit.request_hash import input_sha256

ESTIMATOR = shipped_estimator()
PLATE_DONE = Call("p1", PLATE, PIER, url=LINK)
WAITS_FOR_THE_PLATE = "waits for an upload of @file:plate.png"


def next_of(
    document: tuple[Json, ...],
    uploads: MediaResolver,
    *calls: Call,
    wrong: Mapping[str, tuple[str, ...]] | None = None,
) -> NextStep:
    status = status_for(plan_of(*document), *calls, input_problems=wrong, media=uploads)
    return choose(status, ESTIMATOR)


class TestARequestWhoseFileWasNotUploaded:
    def test_it_stands_as_waiting_for_the_upload_and_names_the_form(self) -> None:
        status = status_for(plan_of(shot(PLATE_FORM)), media=Uploads({}))

        assert standings(status) == (Standing("shot", "upload", WAITS_FOR_THE_PLATE),)

    def test_every_form_it_lacks_is_named_in_the_order_of_the_input(self) -> None:
        status = status_for(plan_of(shot("@file:b.png", "@file:a.png")), media=Uploads({}))

        assert standings(status)[0].reason == "waits for an upload of @file:b.png, @file:a.png"

    def test_a_form_that_is_uploaded_is_not_named(self) -> None:
        status = status_for(
            plan_of(shot("@file:one.png", "@file:two.png")),
            media=Uploads({"@file:one.png": FILE_URL}),
        )

        assert standings(status)[0].reason == "waits for an upload of @file:two.png"

    def test_a_very_long_path_is_cut_to_a_line_of_the_listing(self) -> None:
        long_form = "@file:" + "a" * 300 + ".png"

        status = status_for(plan_of(shot(long_form)), media=Uploads({}))

        reason = standings(status)[0].reason
        assert reason.startswith("waits for an upload of @file:aaaa")
        assert reason.endswith("...")
        assert len(reason) < 120

    def test_it_is_not_offered(self) -> None:
        result = next_of((shot(PLATE_FORM),), Uploads({}))

        assert result.offer is None

    def test_a_plan_that_only_waits_for_an_upload_is_waiting_and_not_stuck(self) -> None:
        assert next_of((shot(PLATE_FORM),), Uploads({})).verdict == "waiting"

    def test_a_request_that_waits_for_it_is_blocked_and_the_plan_still_waits(self) -> None:
        document = (
            shot(PLATE_FORM),
            request(id="after", input={"duration": "4"}, depends_on=["shot"]),
        )

        result = next_of(document, Uploads({}))

        assert [now.kind for now in result.standings] == ["upload", "blocked"]
        assert result.verdict == "waiting"

    def test_another_request_that_is_ready_is_offered_meanwhile(self) -> None:
        result = next_of((shot(PLATE_FORM), plate()), Uploads({}))

        assert result.verdict == "offer"
        assert result.offer is not None
        assert result.offer.step.id == "plate"
        assert [now.kind for now in result.standings] == ["upload", "ready"]

    def test_a_request_with_only_some_of_its_files_uploaded_is_not_offered(self) -> None:
        uploads = Uploads({"@file:one.png": FILE_URL})

        result = next_of((shot("@file:one.png", "@file:two.png"),), uploads)

        assert result.offer is None


class TestWhatComesBeforeTheUpload:
    def test_a_wrong_input_is_told_first(self) -> None:
        wrong = {"shot": ("input/image_urls[0] is not a picture",)}

        result = next_of((shot(PLATE_FORM),), Uploads({}), wrong=wrong)

        assert result.standings[0].kind == "stuck"
        assert result.standings[0].reason.startswith("its input has 1 problem(s)")

    def test_a_request_waiting_for_another_is_told_blocked_even_with_a_file_to_upload(self) -> None:
        document = (plate(), shot("@ref:plate", PLATE_FORM, depends_on=["plate"]))

        result = next_of(document, Uploads({}))

        assert result.standings[1] == Standing("shot", "blocked", "waits for plate")

    def test_a_lost_link_is_told_before_the_upload(self) -> None:
        document = (plate(), shot("@ref:plate", PLATE_FORM, depends_on=["plate"]))
        no_output = Call("p1", PLATE, PIER, url=None)

        result = next_of(document, Uploads({}), no_output)

        assert result.standings[1].kind == "stuck"
        assert result.standings[1].reason == "the output of plate has no recorded link"

    def test_a_tail_waits_for_the_request_it_is_cut_from(self) -> None:
        running = clip_call(state="pending")

        result = next_of((request(), follow(TAIL_FORM)), Uploads({}), running)

        assert result.standings[1] == Standing("next", "blocked", "waits for clip")

    def test_a_tail_of_a_verified_request_waits_for_its_upload(self) -> None:
        result = next_of((request(), follow(TAIL_FORM)), Uploads({}), clip_call())

        assert result.standings[1] == Standing(
            "next", "upload", "waits for an upload of @tail:clip:3"
        )
        assert result.verdict == "waiting"


class TestTheInputOfARequestWhoseFilesAreUploaded:
    def test_the_offer_carries_the_addresses_and_the_hash_a_call_will_be_matched_by(self) -> None:
        uploads = Uploads({PLATE_FORM: FILE_URL})

        offer = next_of((shot(PLATE_FORM),), uploads).offer

        assert offer is not None
        assert offer.values == sent_shot(FILE_URL)
        assert offer.sha256 == input_sha256(sent_shot(FILE_URL))

    def test_references_and_files_are_both_replaced(self) -> None:
        document = (plate(), shot("@ref:plate", PLATE_FORM, depends_on=["plate"]))

        offer = next_of(document, Uploads({PLATE_FORM: FILE_URL}), PLATE_DONE).offer

        assert offer is not None
        assert offer.values == sent_shot(LINK, FILE_URL)

    def test_a_tail_is_replaced_by_the_address_of_its_upload(self) -> None:
        uploads = Uploads({TAIL_FORM: VIDEO_URL})

        offer = next_of((request(), follow(TAIL_FORM)), uploads, clip_call()).offer

        assert offer is not None
        assert offer.values == sent_follow(VIDEO_URL)
        assert uploads.asked == [(TAIL_FORM, {"clip": CLIP_FILE})]

    def test_the_call_made_with_the_offered_input_is_found_again_and_nothing_more_is_offered(
        self,
    ) -> None:
        uploads = Uploads({PLATE_FORM: FILE_URL})
        made = Call("t1", FROM_IMAGES, sent_shot(FILE_URL))

        result = next_of((shot(PLATE_FORM),), uploads, made)

        assert result.verdict == "done"

    def test_a_file_uploaded_again_is_a_new_input_and_a_new_take(self) -> None:
        old_call = Call("t1", FROM_IMAGES, sent_shot(FILE_URL), "failed")

        offer = next_of((shot(PLATE_FORM),), Uploads({PLATE_FORM: OTHER_URL}), old_call).offer

        assert offer is not None
        assert (offer.attempt, offer.values) == (2, sent_shot(OTHER_URL, take=2))

    def test_the_price_is_estimated_on_the_addresses(self) -> None:
        offer = next_of((shot(PLATE_FORM),), Uploads({PLATE_FORM: FILE_URL})).offer

        assert offer is not None
        assert offer.estimate.worst_case_usd > 0


class TestAnotherTakeOnPurpose:
    def test_it_is_refused_while_a_file_waits_for_its_upload(self) -> None:
        status = status_for(plan_of(shot(PLATE_FORM)), media=Uploads({}))

        with pytest.raises(NextStepError, match=rf"^shot: {WAITS_FOR_THE_PLATE}$"):
            retake(status, "shot", ESTIMATOR)

    def test_it_is_offered_once_the_upload_is_there(self) -> None:
        made = Call("t1", FROM_IMAGES, sent_shot(FILE_URL), "failed")
        status = status_for(plan_of(shot(PLATE_FORM)), made, media=Uploads({PLATE_FORM: FILE_URL}))

        offer = retake(status, "shot", ESTIMATOR)

        assert (offer.attempt, offer.values) == (2, sent_shot(FILE_URL, take=2))
