"""A prop plate that forbids text is drawn, not edited, from the source photo of a printed item."""

from __future__ import annotations

import pytest
from export_docs import Json, MakeSubject, adding, plan_of, request

PHOTO_MARKER = "@file:photos/card.jpg"
BRIEF = (
    "The card, a printed card like the card of picture 1, front view, flat on a plain grey "
    "ground. Only the subject, no props, text, captions or labels."
)


def card_edits(
    brief: str = BRIEF,
    *,
    subject: str = "card",
    photo_kind: str = "source photo",
    product: bool = False,
) -> Json:
    photo = {"id": "card-photo", "kind": photo_kind, "source": "user", "file": "photos/card.jpg"}
    plate = {
        "id": "card-ref",
        "kind": "prop reference",
        "subject_id": subject,
        "source": "generate",
        "depends_on": ["card-photo"],
        "brief": brief,
    }
    card = {"id": "card", "name": "Card", "size_cm": 9, "size_axis": "width", "product": product}
    props = adding("props", card)
    return {**props, **adding("assets", photo, plate)}


class TestATextFreePropPlateIsDrawn:
    def test_it_is_a_text_to_image_request_that_sends_no_photo(
        self, make_subject: MakeSubject
    ) -> None:
        drawn = request(plan_of(make_subject, card_edits()), "card-ref")

        assert drawn["endpoint"] == "fal-ai/nano-banana-pro"
        assert "image_urls" not in drawn["input"]
        assert PHOTO_MARKER not in str(drawn)

    def test_no_wording_points_at_a_picture_that_is_not_sent(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = request(plan_of(make_subject, card_edits()), "card-ref")["input"]["prompt"]

        assert "picture 1" not in prompt
        assert "Image 1" not in prompt
        assert "a printed card, front view" in prompt

    def test_the_export_says_why_it_is_drawn(self, make_subject: MakeSubject) -> None:
        export = plan_of(make_subject, card_edits())

        assert any(
            "card-ref" in note.text and "drawn" in note.text and "blank" in note.text
            for note in export.notes
        )


class TestOtherPlatesStayEdits:
    @pytest.mark.parametrize(
        "brief", ["The card, front view, flat, with the name printed on it, like picture 1."]
    )
    def test_a_brief_that_does_not_forbid_text_edits_the_photo(
        self, make_subject: MakeSubject, brief: str
    ) -> None:
        drawn = request(plan_of(make_subject, card_edits(brief)), "card-ref")

        assert drawn["endpoint"] == "fal-ai/nano-banana-pro/edit"
        assert drawn["input"]["image_urls"] == [PHOTO_MARKER]

    def test_a_prop_that_is_no_printed_item_edits_the_photo_under_the_plain_ground_words(
        self, make_subject: MakeSubject
    ) -> None:
        # Every prop plate ends with "no props, text, captions or labels"; a car is no print.
        brief = (
            "The car of picture 1 as a whole car on its wheels, on a plain grey ground. "
            "Only the subject on a plain grey ground, no props, text, captions or labels."
        )

        drawn = request(plan_of(make_subject, card_edits(brief)), "card-ref")

        assert drawn["endpoint"] == "fal-ai/nano-banana-pro/edit"
        assert drawn["input"]["image_urls"] == [PHOTO_MARKER]

    def test_a_photo_of_any_other_kind_is_left_alone(self, make_subject: MakeSubject) -> None:
        edits = card_edits(photo_kind="character photo")

        drawn = request(plan_of(make_subject, edits), "card-ref")

        assert drawn["endpoint"] == "fal-ai/nano-banana-pro/edit"


class TestTheProductOfAnAd:
    """The label is what an ad sells, so the product's plate edits the photo and keeps its words."""

    def test_its_plate_edits_the_photo_though_the_brief_forbids_text(
        self, make_subject: MakeSubject
    ) -> None:
        drawn = request(plan_of(make_subject, card_edits(product=True)), "card-ref")

        assert drawn["endpoint"] == "fal-ai/nano-banana-pro/edit"
        assert drawn["input"]["image_urls"] == [PHOTO_MARKER]

    def test_the_prompt_keeps_the_label_and_asks_no_plain_surfaces(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = request(plan_of(make_subject, card_edits(product=True)), "card-ref")["input"][
            "prompt"
        ]

        assert "Keep the product exactly as Image 1 shows it" in prompt
        assert "label and every printed word" in prompt
        assert "unlabelled" not in prompt
