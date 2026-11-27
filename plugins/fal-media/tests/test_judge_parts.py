"""The question of the parts a picture's prompt places: an ornament on the bonnet, a handle on
the lid."""

from __future__ import annotations

import pytest
from fal_judge_docs import a_clip_request, still
from fal_motion_docs import scan_of, sheet_for
from falkit.judge_parts import PARTS_KEY, placed_parts
from falkit.judge_sheet import Sheet

SEDAN = (
    "A rusted sedan on a plain grey ground: a chrome jet-fin bonnet ornament, whitewall tyres, "
    "no bonnet and no engine, two wooden shafts bolted to its front bumper for a draught "
    "animal, and a chrome bulb horn on the driver's door. On a seamless grey backdrop."
)


def sheet(prompt: str, kind: str = "image") -> Sheet:
    if kind == "video":
        request = a_clip_request(input={"duration": "4", "prompt": prompt})
        return sheet_for(request, scan=scan_of(48))
    return sheet_for(still(input={"prompt": prompt, "resolution": "2K"}))


def parts_question(found: Sheet) -> list[str]:
    return [q.ask for q in found.questions if q.key == PARTS_KEY]


class TestPlacedParts:
    def test_it_quotes_each_part_with_its_place(self) -> None:
        assert placed_parts(SEDAN) == [
            "two wooden shafts bolted to its front bumper for a draught animal",
            "a chrome bulb horn on the driver's door",
        ]

    @pytest.mark.parametrize(
        "prompt",
        [
            "Mara stands on the pier at dawn",
            "A sedan centred on a plain grey ground, on the grey backdrop",
            "a badge on a coat",
            "",
        ],
        ids=["a scene", "a backdrop", "no article of its own", "empty"],
    )
    def test_it_finds_none_in_a_scene_or_a_backdrop(self, prompt: str) -> None:
        assert placed_parts(prompt) == []


class TestThePartsQuestion:
    def test_a_picture_with_placed_parts_is_asked_where_each_one_sits(self) -> None:
        [question] = [q for q in sheet(SEDAN).questions if q.key == PARTS_KEY]

        assert '"a chrome bulb horn on the driver\'s door"' in question.ask
        assert (question.severity, question.tag) == ("major", "other")
        assert "on the roof" in question.look_for
        assert "bonnet ornament" in question.look_for

    def test_a_part_that_moved_to_a_place_the_spec_excludes_is_still_a_fail(self) -> None:
        """A spec with no bonnet gave an ornament no place, and the car wore it on the roof."""
        [question] = [q for q in sheet(SEDAN).questions if q.key == PARTS_KEY]

        assert "the part is not at the place the prompt names" in question.look_for
        assert "the component does not exist" in question.look_for

    def test_a_prompt_without_placed_parts_asks_nothing(self) -> None:
        assert parts_question(sheet("a lone pine on a hill")) == []

    def test_a_take_is_not_asked(self) -> None:
        assert parts_question(sheet(SEDAN, kind="video")) == []
