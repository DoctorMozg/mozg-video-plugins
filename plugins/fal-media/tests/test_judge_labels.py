"""The R numbers of the pictures a request is made from."""

from __future__ import annotations

import pytest
from fal_judge_docs import a_clip_request, still, toy_plan
from fal_plan_docs import IMAGE_TO_VIDEO, Json, parsed
from falkit.judge_labels import (
    SentFrames,
    first_frame_request,
    label_at,
    reference_labels,
    reference_texts,
    root_text,
    sent_frames,
)
from falkit.plan_model import Plan, Step


def step_with(input: Json) -> Step:
    plan = parsed(toy_plan(still("a"), still("b"), still("scene", input=input, depends_on=["a"])))
    found = plan.step("scene")
    assert found is not None
    return found


class TestWhichStringsAreNumbered:
    def test_requests_and_local_files_are_numbered_in_the_order_the_input_names_them(self) -> None:
        step = step_with({"prompt": "x", "image_urls": ["@file:p/one.png", "@ref:a", "@ref:b"]})

        assert reference_labels(step) == {"@file:p/one.png": "R1", "@ref:a": "R2", "@ref:b": "R3"}

    def test_a_string_named_twice_is_numbered_once(self) -> None:
        step = step_with({"prompt": "x", "image_urls": ["@ref:a", "@ref:b", "@ref:a"]})

        assert reference_texts(step) == ("@ref:a", "@ref:b")

    def test_a_cut_of_a_take_is_no_picture(self) -> None:
        step = step_with({"prompt": "x", "video_urls": ["@tail:b:2"], "image_urls": ["@ref:a"]})

        assert reference_labels(step) == {"@ref:a": "R1"}

    def test_a_request_with_no_such_string_has_no_labels(self) -> None:
        assert reference_labels(step_with({"prompt": "x"})) == {}


class TestTheRootOfAnEdit:
    def chain(self) -> Plan:
        return parsed(
            toy_plan(
                still("a"),
                still("a-fix1", fixes="a", input={"prompt": "x", "image_urls": ["@ref:a"]}),
                still(
                    "a-fix2",
                    fixes="a-fix1",
                    input={"prompt": "x", "image_urls": ["@ref:a-fix1"]},
                ),
            )
        )

    def test_the_root_comes_after_the_pictures_of_the_input(self) -> None:
        plan = self.chain()
        step = plan.step("a-fix2")
        assert step is not None

        assert root_text(plan, step) == "@ref:a"
        assert reference_labels(step, "@ref:a") == {"@ref:a-fix1": "R1", "@ref:a": "R2"}

    def test_a_root_the_input_holds_keeps_its_label(self) -> None:
        plan = self.chain()
        step = plan.step("a-fix1")
        assert step is not None

        assert reference_labels(step, root_text(plan, step)) == {"@ref:a": "R1"}

    def test_a_request_that_fixes_nothing_has_no_root(self) -> None:
        plan = self.chain()
        step = plan.step("a")
        assert step is not None

        assert root_text(plan, step) is None


class TestAFrameCutFromATake:
    """A take can start from a frame cut from another take, which it is sent as a picture."""

    def take_sent(self, **frames: str) -> Step:
        shot = {"id": "shot", "kind": "video", "endpoint": IMAGE_TO_VIDEO}
        sent = {"prompt": "she turns", **frames}
        plan = parsed(toy_plan(still("a"), a_clip_request("before"), shot | {"input": sent}))
        found = plan.step("shot")
        assert found is not None
        return found

    def test_it_is_numbered_with_the_pictures_in_the_order_the_input_names_them(self) -> None:
        step = self.take_sent(image_url="@frame:before:3.5", end_image_url="@ref:a")

        assert reference_labels(step) == {"@frame:before:3.5": "R1", "@ref:a": "R2"}

    def test_the_take_is_known_to_have_been_sent_it_as_its_first_or_last_frame(self) -> None:
        first = self.take_sent(image_url="@frame:before:3.5")
        last = self.take_sent(image_url="@ref:a", end_image_url="@frame:before:0")

        assert sent_frames(first) == SentFrames("R1", None)
        assert sent_frames(last) == SentFrames("R1", "R2")

    @pytest.mark.parametrize(
        ("frames", "source"),
        [
            ({"image_url": "@frame:before:3.5"}, "before"),
            ({"image_url": "@ref:a"}, "a"),
            ({"end_image_url": "@frame:before:3.5"}, None),
            ({"image_url": "@frame:before"}, None),
            ({}, None),
        ],
        ids=["cut frame", "still", "last frame only", "no seconds", "none"],
    )
    def test_the_first_frame_comes_from_the_take_it_is_cut_from(
        self, frames: dict[str, str], source: str | None
    ) -> None:
        assert first_frame_request(self.take_sent(**frames)) == source


class TestFacePicturesTheInputLacks:
    def person_with(self, *references: str) -> Json:
        return {"name": "Tom", "references": list(references)}

    def step_listing(self, input: Json, *references: str) -> Step:
        shown = {"people": [self.person_with(*references)]}
        plan = parsed(
            toy_plan(still("a"), still("scene", input=input, depends_on=["a"], shows=shown))
        )
        found = plan.step("scene")
        assert found is not None
        return found

    def test_they_are_numbered_after_the_pictures_of_the_input(self) -> None:
        step = self.step_listing(
            {"prompt": "x", "image_urls": ["@ref:a"]}, "@file:p/tom.png", "@ref:b"
        )

        assert reference_labels(step) == {"@ref:a": "R1", "@file:p/tom.png": "R2", "@ref:b": "R3"}

    def test_one_the_input_holds_keeps_its_place_in_the_input(self) -> None:
        step = self.step_listing(
            {"prompt": "x", "image_urls": ["@ref:a", "@file:p/tom.png"]}, "@file:p/tom.png"
        )

        assert reference_texts(step) == ("@ref:a", "@file:p/tom.png")

    def test_a_listed_string_that_is_no_picture_form_is_still_numbered_to_be_reported(self) -> None:
        step = self.step_listing({"prompt": "x"}, "https://example.test/tom.png")

        assert reference_labels(step) == {"https://example.test/tom.png": "R1"}


class TestOneLabel:
    @pytest.mark.parametrize(("place", "label"), [(0, "R1"), (8, "R9"), (9, "R10")])
    def test_the_first_place_is_one(self, place: int, label: str) -> None:
        assert label_at(place) == label

    def test_a_place_before_the_first_is_refused(self) -> None:
        with pytest.raises(ValueError, match="must not be negative"):
            label_at(-1)
