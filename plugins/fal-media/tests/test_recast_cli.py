"""`falkit recast`: the one-request plan it writes, what it prints, and what it turns down."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fal_fetch_docs import probe_document, probed, video_stream
from fal_media_check_docs import A_CLIP, TEXT_AS_PICTURE, UNREADABLE
from fal_recast_docs import (
    A_JPEG,
    H3_TEXT,
    PHOTO,
    REQUEST,
    Rig,
    Try,
    plan_document,
)
from falkit.command import EXIT_OK, EXIT_REFUSED, EXIT_USAGE
from falkit.ledger import Ledger

MakeRig = Callable[..., Rig]
RECAST = "minimax/h3-max/recast"


def written(rig: Rig, name: str = "recast.json") -> dict[str, Any]:
    document = json.loads((rig.film.folder / name).read_text())
    assert isinstance(document, dict)
    return document


def the_request(rig: Rig, name: str = "recast.json") -> dict[str, Any]:
    request = written(rig, name)["requests"][0]
    assert isinstance(request, dict)
    return request


def points_at(rig: Rig, form: object, target: Path) -> bool:
    """Whether an `@file:` text of the written plan names the file, counted from the new plan."""
    assert isinstance(form, str)
    return (rig.film.folder / form.removeprefix("@file:")).resolve() == target.resolve()


@pytest.fixture
def rig(make_rig: MakeRig) -> Rig:
    return make_rig(tries=(Try(seconds=10.0),))


class TestTheWrittenPlan:
    def test_it_holds_one_recast_request_named_after_the_take(self, rig: Rig) -> None:
        result = rig.recast()

        request = the_request(rig)
        assert result.status == EXIT_OK
        assert (request["id"], request["kind"], request["endpoint"]) == (
            f"{REQUEST}-recast",
            "video",
            RECAST,
        )
        assert len(written(rig)["requests"]) == 1

    def test_the_take_and_the_photo_are_local_forms_that_resolve_to_the_files(
        self, rig: Rig
    ) -> None:
        rig.recast()

        fields = the_request(rig)["input"]
        assert points_at(rig, fields["video_url"], rig.film.takes[1])
        assert len(fields["reference_image_urls"]) == 1
        assert points_at(rig, fields["reference_image_urls"][0], rig.film.photo)

    def test_the_result_is_filed_beside_the_take_and_linked_to_its_shot(self, rig: Rig) -> None:
        rig.recast()

        request = the_request(rig)
        document = written(rig)
        assert request["out"] == "media/takes/s09"
        assert request["links"] == {"shot_id": REQUEST}
        assert (rig.film.folder / str(document["film_folder"])).resolve() == rig.film.root.resolve()

    def test_the_plan_keeps_the_project_and_names_itself_after_the_request(self, rig: Rig) -> None:
        rig.recast()

        document = written(rig)
        assert document["project"] == "harbour"
        assert document["plan_id"] == "harbour-s09-recast"
        assert document["contract_version"] == "0.2.0"

    def test_the_defaults_of_the_plan_are_not_carried_over(self, rig: Rig) -> None:
        rig.recast()

        assert "defaults" not in written(rig)
        assert "aspect_ratio" not in the_request(rig)["input"]

    def test_the_safety_checker_is_never_named(self, rig: Rig) -> None:
        rig.recast("--prompt", "keep the coat")

        assert "safety" not in (rig.film.folder / "recast.json").read_text()

    @pytest.mark.parametrize("resolution", ["768P", "1080P"])
    def test_the_resolution_is_written_as_asked(self, rig: Rig, resolution: str) -> None:
        rig.recast(resolution=resolution)

        assert the_request(rig)["input"]["resolution"] == resolution

    def test_a_prompt_is_written_when_given_and_left_out_when_not(self, make_rig: MakeRig) -> None:
        rig = make_rig()
        rig.recast("--prompt", "the man in the coat becomes the woman in the photo", out="a.json")
        rig.recast(out="b.json")

        assert the_request(rig, "a.json")["input"]["prompt"] == (
            "the man in the coat becomes the woman in the photo"
        )
        assert "prompt" not in the_request(rig, "b.json")["input"]

    def test_the_new_plan_does_not_touch_the_one_it_came_from(self, rig: Rig) -> None:
        before = rig.film.plan.read_text()

        rig.recast()

        assert rig.film.plan.read_text() == before

    def test_a_take_without_a_shot_gets_no_link(self, make_rig: MakeRig) -> None:
        rig = make_rig(document=plan_document(shot_id=None))

        result = rig.recast()

        assert result.status == EXIT_OK
        assert "links" not in the_request(rig)
        assert "links.shot_id" in result.out

    def test_a_take_with_a_shot_prints_no_note_about_the_link(self, rig: Rig) -> None:
        assert "links.shot_id" not in rig.recast().out


class TestWhatItPrints:
    def test_the_request_the_take_and_the_photo_are_named(self, rig: Rig) -> None:
        out = rig.recast().out

        assert f"request {REQUEST}-recast" in out
        assert str(rig.film.takes[1]) in out
        assert str(rig.film.photo) in out
        assert "try 1" in out

    def test_the_price_is_for_the_seconds_of_the_take_at_the_rate_of_the_resolution(
        self, rig: Rig
    ) -> None:
        out = rig.recast(resolution="768P").out

        assert "10 s x $0.30 per second (768P) = $3.00" in out
        assert "expected $3.00, worst case $3.15" in out

    def test_the_dearer_resolution_costs_more(self, rig: Rig) -> None:
        assert "expected $4.50, worst case $4.725" in rig.recast(resolution="1080P").out

    def test_it_says_where_the_result_will_land(self, rig: Rig) -> None:
        out = rig.recast().out

        assert f"the result lands in {rig.film.root / 'media/takes/s09'}" in out
        assert f"{REQUEST}-recast-t<N>" in out

    def test_it_says_that_lip_sync_and_wardrobe_are_untested(self, rig: Rig) -> None:
        out = rig.recast().out

        assert "UNTESTED" in out
        assert "lip-sync" in out
        assert "wardrobe" in out

    def test_it_reminds_that_the_photo_goes_up_in_public(self, rig: Rig) -> None:
        out = rig.recast().out
        assert "public to anyone who has the" in out
        assert "consent to upload is given by default" in out

    def test_it_warns_that_a_plan_check_counts_the_limit_before_the_upload(self, rig: Rig) -> None:
        assert "30 s limit" in rig.recast().out

    @pytest.mark.parametrize(("seconds", "warned"), [(15.0, False), (15.5, True), (28.0, True)])
    def test_a_take_longer_than_one_shot_may_be_gets_a_note(
        self, make_rig: MakeRig, seconds: float, warned: bool
    ) -> None:
        rig = make_rig(tries=(Try(seconds=seconds),))

        assert ("no single shot over 15 s" in rig.recast().out) is warned

    def test_fresh_price_rows_raise_no_warning(self, rig: Rig) -> None:
        assert rig.recast().err == ""

    def test_price_rows_that_aged_are_warned_about(self, rig: Rig) -> None:
        later = replace(rig.sources, today=lambda: date(2027, 3, 1))

        result = replace(rig, sources=later).recast()

        assert result.status == EXIT_OK
        assert "older than 90 days" in result.err
        assert "usd_per_second.1080P" in result.err


class TestWhichTakeIsRecast:
    def test_the_newest_verified_try_is_the_default(self, make_rig: MakeRig) -> None:
        rig = make_rig(tries=(Try(seconds=6.0), Try(seconds=7.0), Try(seconds=8.0)))

        rig.recast()

        fields = the_request(rig)["input"]
        assert points_at(rig, fields["video_url"], rig.film.takes[3])

    def test_a_try_that_is_not_verified_is_passed_over(self, make_rig: MakeRig) -> None:
        rig = make_rig(tries=(Try(), Try(seconds=7.0), Try(state="failed")))

        rig.recast()

        assert points_at(rig, the_request(rig)["input"]["video_url"], rig.film.takes[2])

    def test_attempt_names_an_older_try(self, make_rig: MakeRig) -> None:
        rig = make_rig(tries=(Try(seconds=6.0), Try(seconds=7.0)))

        result = rig.recast("--attempt", "1")

        assert result.status == EXIT_OK
        assert points_at(rig, the_request(rig)["input"]["video_url"], rig.film.takes[1])
        assert "try 1" in result.out
        assert "6 s x $0.45" in result.out

    def test_attempt_that_does_not_exist_is_refused_and_names_the_verified_ones(
        self, make_rig: MakeRig
    ) -> None:
        rig = make_rig(tries=(Try(), Try()))

        result = rig.recast("--attempt", "3")

        assert result.status == EXIT_REFUSED
        assert "has no try 3" in result.err
        assert "verified tries are 1, 2" in result.err
        assert not (rig.film.folder / "recast.json").exists()

    def test_attempt_that_was_not_verified_is_refused(self, make_rig: MakeRig) -> None:
        rig = make_rig(tries=(Try(), Try(state="fetched")))

        result = rig.recast("--attempt", "2")

        assert result.status == EXIT_REFUSED
        assert "try 2 of s09 is fetched" in result.err

    @pytest.mark.parametrize("attempt", ["0", "-1"])
    def test_attempt_below_one_is_a_usage_error(self, rig: Rig, attempt: str) -> None:
        result = rig.recast("--attempt", attempt)

        assert result.status == EXIT_USAGE
        assert not (rig.film.folder / "recast.json").exists()

    def test_tries_of_a_request_no_marker_names_are_numbered_by_their_files(
        self, make_rig: MakeRig
    ) -> None:
        rig = make_rig(
            tries=(Try(seconds=6.0), Try(seconds=7.0)), document=plan_document(endpoint=H3_TEXT)
        )

        result = rig.recast("--attempt", "1")

        assert result.status == EXIT_OK
        assert points_at(rig, the_request(rig)["input"]["video_url"], rig.film.takes[1])

    def test_two_recasts_of_one_shot_are_two_plans_that_do_not_collide(
        self, make_rig: MakeRig
    ) -> None:
        rig = make_rig(tries=(Try(seconds=6.0), Try(seconds=7.0)))

        first = rig.recast("--attempt", "1", out="first.json")
        second = rig.recast("--attempt", "2", out="second.json")

        assert (first.status, second.status) == (EXIT_OK, EXIT_OK)
        one, two = the_request(rig, "first.json"), the_request(rig, "second.json")
        assert one["id"] == two["id"] == f"{REQUEST}-recast"
        assert one["input"]["video_url"] != two["input"]["video_url"]
        assert one["out"] == two["out"]


class TestTheSourceWindow:
    @pytest.mark.parametrize("seconds", [4.99, 4.0, 0.5, 30.01, 31.0, 90.0])
    def test_a_take_outside_five_to_thirty_seconds_is_refused(
        self, make_rig: MakeRig, seconds: float
    ) -> None:
        rig = make_rig(tries=(Try(seconds=seconds),))

        result = rig.recast()

        assert result.status == EXIT_REFUSED
        assert "takes a source of 5 to 30 s" in result.err
        assert not (rig.film.folder / "recast.json").exists()

    @pytest.mark.parametrize("seconds", [5.0, 5.01, 29.99, 30.0])
    def test_a_take_on_or_inside_the_edges_is_accepted(
        self, make_rig: MakeRig, seconds: float
    ) -> None:
        rig = make_rig(tries=(Try(seconds=seconds),))

        assert rig.recast().status == EXIT_OK

    def test_the_refusal_names_the_length_it_found(self, make_rig: MakeRig) -> None:
        rig = make_rig(tries=(Try(seconds=4.99),))

        assert "lasts 4.99 s" in rig.recast().err

    def test_a_take_whose_length_ffprobe_cannot_tell_is_no_video(self, make_rig: MakeRig) -> None:
        silent = probed(probe_document([video_stream(duration="N/A")], duration="N/A"))
        rig = make_rig(tries=(Try(probe=silent),))

        result = rig.recast()

        assert result.status == EXIT_REFUSED
        assert "is a picture, not a video" in result.err


class TestTheTakeMustBeThere:
    def test_a_request_the_plan_does_not_have_is_refused_and_the_requests_are_listed(
        self, rig: Rig
    ) -> None:
        result = rig.recast(take="s77")

        assert result.status == EXIT_REFUSED
        assert "has no request 's77'" in result.err
        assert "its requests are s09" in result.err

    def test_a_request_with_no_call_in_the_ledger_is_refused(self, make_rig: MakeRig) -> None:
        rig = make_rig(tries=())

        result = rig.recast()

        assert result.status == EXIT_REFUSED
        assert "no verified take" in result.err

    @pytest.mark.parametrize("state", ["fetched", "completed", "failed", "refused", "pending"])
    def test_a_request_with_no_verified_try_is_refused(self, make_rig: MakeRig, state: str) -> None:
        rig = make_rig(tries=(Try(state=state),))

        result = rig.recast()

        assert result.status == EXIT_REFUSED
        assert "no verified take" in result.err

    def test_a_file_that_is_gone_is_refused_and_named(self, rig: Rig) -> None:
        rig.film.takes[1].unlink()

        result = rig.recast()

        assert result.status == EXIT_REFUSED
        assert "does not exist" in result.err
        assert "s09-t1.mp4" in result.err

    def test_a_file_that_is_not_a_video_is_refused(self, make_rig: MakeRig) -> None:
        rig = make_rig(tries=(Try(probe=A_JPEG),))

        result = rig.recast()

        assert result.status == EXIT_REFUSED
        assert "is a picture, not a video" in result.err

    def test_a_verified_call_that_recorded_no_file_is_refused(self, make_rig: MakeRig) -> None:
        rig = make_rig(tries=(Try(recorded=False),))

        result = rig.recast()

        assert result.status == EXIT_REFUSED
        assert "the ledger records no file" in result.err

    def test_a_plan_that_does_not_say_where_the_take_lies_is_refused(
        self, make_rig: MakeRig
    ) -> None:
        rig = make_rig(document=plan_document(out=None))

        result = rig.recast()

        assert result.status == EXIT_REFUSED
        assert "no out" in result.err

    def test_a_request_that_makes_no_video_is_refused(self, make_rig: MakeRig) -> None:
        document = plan_document()
        document["requests"][0]["kind"] = "image"  # type: ignore[index]
        rig = make_rig(document=document)

        assert rig.recast().status == EXIT_REFUSED

    def test_a_request_id_too_long_for_the_suffix_is_refused(self, make_rig: MakeRig) -> None:
        # H3 marks a take by a seed made from the id, so the plan check stops such an id first.
        long_id = "s" * 125
        document = plan_document(endpoint=H3_TEXT)
        document["requests"][0]["id"] = long_id  # type: ignore[index]
        rig = make_rig(document=document)

        result = rig.recast(take=long_id)

        assert result.status == EXIT_REFUSED
        assert "has problems that stop it; `falkit plan check` lists them" in result.err


class TestThePhoto:
    @pytest.mark.parametrize(
        ("answer", "reason"),
        [
            (A_CLIP, "is a video, and a recast takes a photo"),
            (TEXT_AS_PICTURE, "is no picture, video or sound"),
            (UNREADABLE, "cannot read"),
        ],
        ids=["a video", "a text file named like a picture", "a file ffprobe cannot read"],
    )
    def test_anything_that_is_not_a_picture_is_refused(
        self, make_rig: MakeRig, answer: object, reason: str
    ) -> None:
        rig = make_rig(photo_probe=answer)

        result = rig.recast()

        assert result.status == EXIT_REFUSED
        assert reason in result.err
        assert not (rig.film.folder / "recast.json").exists()

    def test_a_jpeg_that_ffprobe_reads_through_image2_is_a_picture(self, rig: Rig) -> None:
        result = rig.recast()

        assert result.status == EXIT_OK
        assert PHOTO in rig.probe.asked

    def test_a_photo_that_does_not_exist_is_refused(self, rig: Rig) -> None:
        result = rig.recast(photo=rig.film.root / "nobody.jpg")

        assert result.status == EXIT_REFUSED
        assert "does not exist" in result.err

    def test_a_folder_is_not_a_photo(self, rig: Rig) -> None:
        result = rig.recast(photo=rig.film.root)

        assert result.status == EXIT_REFUSED
        assert "not a regular file" in result.err

    def test_an_empty_file_is_not_a_photo(self, rig: Rig) -> None:
        empty = rig.film.root / "empty.jpg"
        empty.write_bytes(b"")

        result = rig.recast(photo=empty)

        assert result.status == EXIT_REFUSED
        assert "is empty" in result.err

    def test_a_photo_over_the_upload_limit_is_refused(
        self, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("falkit.recast_cli.UPLOAD_MAX_BYTES", 4)

        result = rig.recast()

        assert result.status == EXIT_REFUSED
        assert "over the limit" in result.err


class TestTheNewFile:
    def test_a_file_that_exists_is_never_replaced(self, rig: Rig) -> None:
        target = rig.film.folder / "recast.json"
        target.write_text("keep me")

        result = rig.recast()

        assert result.status == EXIT_REFUSED
        assert "already exists" in result.err
        assert target.read_text() == "keep me"

    def test_a_second_run_with_the_same_file_name_is_refused(self, rig: Rig) -> None:
        assert rig.recast().status == EXIT_OK

        again = rig.recast()

        assert again.status == EXIT_REFUSED
        assert "already exists" in again.err

    def test_a_missing_folder_is_a_usage_error(self, rig: Rig) -> None:
        result = rig.recast(out="nowhere/recast.json")

        assert result.status == EXIT_USAGE
        assert "does not exist" in result.err

    def test_a_file_that_exists_is_refused_before_anything_is_looked_at(self, rig: Rig) -> None:
        (rig.film.folder / "recast.json").write_text("keep me")
        before = len(rig.probe.asked)

        rig.recast()

        assert len(rig.probe.asked) == before


class TestTheOptions:
    @pytest.mark.parametrize("resolution", ["480P", "720p", "4K", "", "1080p"])
    def test_a_resolution_with_no_price_is_a_usage_error(self, rig: Rig, resolution: str) -> None:
        result = rig.recast(resolution=resolution)

        assert result.status == EXIT_USAGE
        assert "768P, 1080P" in result.err
        assert not (rig.film.folder / "recast.json").exists()

    @pytest.mark.parametrize("prompt", ["", "   "])
    def test_a_blank_prompt_is_a_usage_error(self, rig: Rig, prompt: str) -> None:
        result = rig.recast("--prompt", prompt)

        assert result.status == EXIT_USAGE
        assert "--prompt" in result.err

    def test_a_plan_that_does_not_exist_is_a_usage_error(self, rig: Rig) -> None:
        rig.film.plan.unlink()

        assert rig.recast().status == EXIT_USAGE


class TestNothingElseIsChanged:
    def test_the_takes_and_the_ledger_stay_as_they_were(self, rig: Rig, ledger: Ledger) -> None:
        files = [*rig.film.takes.values(), rig.film.photo, rig.film.plan]
        before = [path.read_bytes() for path in files]
        rows = ledger.path.read_bytes()

        rig.recast()

        assert [path.read_bytes() for path in files] == before
        assert ledger.path.read_bytes() == rows
