"""What the edit repeats from the picture it repairs: its shape and its size, when offered."""

from __future__ import annotations

import pytest
from fal_plan_docs import shipped_schemas
from fal_plan_schema_docs import MemorySchemas
from falkit.judge_edit import (
    EDIT_ENDPOINT,
    EDIT_MAX_IMAGES,
    THINKING_ENDPOINT,
    edit_settings,
    thinking_fields,
)
from falkit.plan_schema import PlanSchemas


class TestWhatIsCopied:
    def test_the_aspect_ratio_and_the_resolution_are_repeated(self) -> None:
        found = edit_settings({"aspect_ratio": "16:9", "resolution": "2K"}, shipped_schemas())

        assert found.fields == {"aspect_ratio": "16:9", "resolution": "2K"}
        assert found.notes == ()

    def test_a_value_the_edit_does_not_offer_is_left_out_with_a_note(self) -> None:
        found = edit_settings({"resolution": "8K"}, shipped_schemas())

        assert found.fields == {"aspect_ratio": "auto"}
        assert found.notes == (
            "resolution '8K' is not copied: the edit endpoint does not offer it",
        )

    def test_an_aspect_ratio_the_picture_does_not_set_is_said_as_auto(self) -> None:
        # Research (Nano Banana edit): the endpoint matches the input's shape on `auto`, and a
        # ratio left out leaves that to a default instead of a stated choice.
        assert edit_settings({"prompt": "a pier"}, shipped_schemas()).fields == {
            "aspect_ratio": "auto"
        }

    def test_other_fields_of_the_original_are_not_carried(self) -> None:
        found = edit_settings(
            {"prompt": "a pier", "seed": 7, "resolution": "1K"}, shipped_schemas()
        )

        assert found.fields == {"aspect_ratio": "auto", "resolution": "1K"}

    def test_a_null_is_no_value(self) -> None:
        assert edit_settings({"resolution": None}, shipped_schemas()).fields == {
            "aspect_ratio": "auto"
        }


class TestThinking:
    def test_nano_banana_21_thinks_high_from_two_pictures(self) -> None:
        assert thinking_fields(THINKING_ENDPOINT, 2) == {"thinking_level": "high"}
        assert thinking_fields(THINKING_ENDPOINT, 3) == {"thinking_level": "high"}

    def test_one_picture_keeps_the_default(self) -> None:
        assert thinking_fields(THINKING_ENDPOINT, 1) == {}

    def test_pro_is_left_to_its_own_default(self) -> None:
        assert thinking_fields(EDIT_ENDPOINT, 5) == {}


class TestWithoutASchema:
    def test_nothing_is_copied_and_the_note_says_why(self) -> None:
        found = edit_settings({"resolution": "2K"}, PlanSchemas(MemorySchemas({})))

        assert found.fields == {}
        assert found.notes == ("resolution '2K' is not copied: no pinned schema of the edit",)


def test_the_edit_goes_to_the_pro_edit_endpoint() -> None:
    assert EDIT_ENDPOINT == "fal-ai/nano-banana-pro/edit"
    assert shipped_schemas().find(EDIT_ENDPOINT) is not None


def test_the_cap_on_pictures_is_not_zero() -> None:
    assert EDIT_MAX_IMAGES >= 2


def test_something_that_is_not_an_input_is_refused() -> None:
    with pytest.raises(ValueError, match="original must be an input object"):
        edit_settings("resolution", shipped_schemas())  # type: ignore[arg-type]
