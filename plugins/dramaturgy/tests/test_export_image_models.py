"""What a plate request asks of each picture model: the 2.1 model reasons longer over several
references (fal's guide to Nano Banana 2.1), the Pro model takes no such field; both are always
told the ratio. The wording is UNTESTED against the models.
"""

from __future__ import annotations

import pytest
from export_docs import Json, MakeSubject, plan_of, request
from look_docs import LOOKS, TOWN, look_plate, with_plate

TWO_PARENTS: Json = {
    **LOOKS,
    **with_plate(TOWN, depends_on=["fisherman-ref", "harbour-plate"]),
}
ONE_PARENT: Json = {**LOOKS, **with_plate(TOWN)}
NANO_21: Json = {"brief.image_profile": "nano-banana-2.1@1"}
TOWN_PLATE = str(look_plate(TOWN)["id"])


def plate(make_subject: MakeSubject, edits: Json, plate_id: str = TOWN_PLATE) -> Json:
    return request(plan_of(make_subject, edits), plate_id)


class TestNanoBanana21:
    def test_an_edit_from_several_pictures_thinks_at_the_high_level(
        self, make_subject: MakeSubject
    ) -> None:
        sent = plate(make_subject, {**NANO_21, **TWO_PARENTS})

        assert sent["endpoint"] == "google/nano-banana-2.1/edit"
        assert sent["input"]["thinking_level"] == "high"
        assert sent["input"]["aspect_ratio"]

    def test_an_edit_from_one_picture_leaves_the_level_to_the_model(
        self, make_subject: MakeSubject
    ) -> None:
        sent = plate(make_subject, {**NANO_21, **ONE_PARENT})

        assert "thinking_level" not in sent["input"]

    def test_a_plate_drawn_from_words_goes_to_the_plain_endpoint_with_its_ratio(
        self, make_subject: MakeSubject
    ) -> None:
        sent = plate(make_subject, NANO_21, "harbour-plate")

        assert sent["endpoint"] == "google/nano-banana-2.1"
        assert "image_urls" not in sent["input"]
        assert sent["input"]["aspect_ratio"]


class TestNanoBananaPro:
    @pytest.mark.parametrize("edits", [TWO_PARENTS, ONE_PARENT])
    def test_it_is_never_sent_the_field(self, make_subject: MakeSubject, edits: Json) -> None:
        sent = plate(make_subject, edits)

        assert sent["endpoint"] == "fal-ai/nano-banana-pro/edit"
        assert "thinking_level" not in sent["input"]
        assert sent["input"]["aspect_ratio"]
