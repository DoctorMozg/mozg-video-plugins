"""The exact input of a step: plan defaults, resolved references, and the marker of an attempt."""

from __future__ import annotations

import copy
import re

import pytest
from fal_plan_docs import Json, plan_of, request, step_of
from falkit.plan_input import (
    MARKER_FIELD,
    MAX_MARKED_ID_CHARS,
    MIN_SEEDS,
    SEED_FIELD,
    SEED_HIGH,
    TEXT_SLOT,
    MarkerSlot,
    Reference,
    SeedRange,
    default_fields,
    marker_seed,
    marker_text,
    parse_marker,
    planned_input,
    references_in,
)
from falkit.plan_model import Defaults
from falkit.request_hash import input_sha256

ALL_DEFAULTS = Defaults("1080p", "9:16", True)
WIDE = SeedRange()
NARROW = SeedRange(1000, 1000 + MIN_SEEDS - 1)


class TestMarker:
    def test_it_holds_the_step_id_and_the_attempt_and_nothing_else(self) -> None:
        assert marker_text("s01", 1) == "s01-a1"
        assert marker_text("harbour-plate", 12) == "harbour-plate-a12"

    @pytest.mark.parametrize(
        ("text", "named"),
        [
            ("s01-a1", ("s01", 1)),
            ("s01-a12", ("s01", 12)),
            ("shot.4-a3", ("shot.4", 3)),
            ("a-a1-a2", ("a-a1", 2)),
            ("x-a9", ("x", 9)),
        ],
    )
    def test_it_reads_back_to_the_step_and_the_attempt(
        self, text: str, named: tuple[str, int]
    ) -> None:
        assert parse_marker(text) == named

    @pytest.mark.parametrize(
        "text",
        [None, "", "s01", "s01-a", "s01-a0", "s01-a01", "-a1", "s01-b1", "s01-a1x", "s01-a-1"],
        ids=[
            "none",
            "empty",
            "no attempt",
            "no number",
            "attempt zero",
            "leading zero",
            "no step",
            "other letter",
            "trailing text",
            "negative",
        ],
    )
    def test_any_other_text_names_no_step(self, text: str | None) -> None:
        assert parse_marker(text) is None

    @pytest.mark.parametrize(
        ("step_id", "attempt", "message"),
        [
            ("", 1, "step_id must be a non-empty text, got ''"),
            ("  ", 1, "step_id must be a non-empty text, got '  '"),
            ("s01", 0, "attempt must be a whole number, 1 or more, got 0"),
            ("s01", -1, "attempt must be a whole number, 1 or more, got -1"),
            ("s01", True, "attempt must be a whole number, 1 or more, got True"),
            ("s01", "1", "attempt must be a whole number, 1 or more, got '1'"),
            ("s01", 1.5, "attempt must be a whole number, 1 or more, got 1.5"),
        ],
    )
    def test_a_marker_that_could_not_be_read_back_is_refused(
        self, step_id: str, attempt: object, message: str
    ) -> None:
        with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
            marker_text(step_id, attempt)  # type: ignore[arg-type]

    @pytest.mark.parametrize("step_id", ["s01", "a-a1", "x.y_z", "9"])
    @pytest.mark.parametrize("attempt", [1, 2, 10])
    def test_what_is_written_is_read_back(self, step_id: str, attempt: int) -> None:
        assert parse_marker(marker_text(step_id, attempt)) == (step_id, attempt)


class TestMarkerLength:
    def test_the_longest_id_still_fits_a_two_digit_take_in_what_the_guard_keeps(self) -> None:
        assert MAX_MARKED_ID_CHARS == 116
        assert len(marker_text("x" * MAX_MARKED_ID_CHARS, 99)) == 120

    def test_a_marker_the_guard_would_cut_is_refused_at_once(self) -> None:
        message = (
            "the marker for '"
            + "x" * 56
            + "... take 99 would be 121 characters, and the guard keeps 120"
        )

        with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
            marker_text("x" * (MAX_MARKED_ID_CHARS + 1), 99)

    def test_a_longer_take_number_uses_up_the_room_sooner(self) -> None:
        assert len(marker_text("x" * MAX_MARKED_ID_CHARS, 1)) == 119
        with pytest.raises(ValueError, match="would be 121 characters"):
            marker_text("x" * MAX_MARKED_ID_CHARS, 999)


class TestSeedMarker:
    def test_the_seed_of_a_take_is_fixed_for_good_because_ledgers_keep_it(self) -> None:
        # Changing the derivation would leave every seed-marked take in a ledger unmatched.
        assert marker_seed("s01", 1, WIDE) == 1561522259
        assert marker_seed("s01", 2, WIDE) == 2040468459
        assert marker_seed("s01", 1, SeedRange(0, MIN_SEEDS - 1)) == 61523
        assert marker_seed("s01", 1, NARROW) == 1000 + 61523

    def test_it_is_recomputed_the_same_from_the_step_and_the_take(self) -> None:
        assert marker_seed("plate-3", 7, WIDE) == marker_seed("plate-3", 7, SeedRange())

    @pytest.mark.parametrize("seeds", [WIDE, NARROW])
    def test_every_take_of_a_request_gets_its_own_seed_inside_the_range(
        self, seeds: SeedRange
    ) -> None:
        found = [marker_seed("s01", attempt, seeds) for attempt in range(1, 100)]

        assert len(set(found)) == len(found)
        assert all(seeds.low <= seed <= seeds.high for seed in found)

    def test_the_same_take_of_two_requests_gets_two_seeds(self) -> None:
        assert marker_seed("s01", 1, WIDE) != marker_seed("s02", 1, WIDE)

    @pytest.mark.parametrize(("step_id", "attempt"), [("", 1), ("s01", 0), ("x" * 200, 1)])
    def test_a_take_that_has_no_marker_has_no_seed(self, step_id: str, attempt: int) -> None:
        with pytest.raises(ValueError, match=r"step_id|attempt|marker"):
            marker_seed(step_id, attempt, WIDE)

    @pytest.mark.parametrize("seeds", [None, (0, 10), 2**31])
    def test_the_range_must_be_a_seed_range(self, seeds: object) -> None:
        with pytest.raises(ValueError, match="seeds must be a SeedRange"):
            marker_seed("s01", 1, seeds)  # type: ignore[arg-type]


class TestSeedRange:
    def test_by_default_it_is_what_every_seed_field_accepts(self) -> None:
        assert (WIDE.low, WIDE.high, WIDE.size) == (0, SEED_HIGH, 2**31)

    def test_the_narrowest_range_still_has_room_for_the_takes(self) -> None:
        assert NARROW.size == MIN_SEEDS

    @pytest.mark.parametrize(
        ("low", "high"),
        [(-1, SEED_HIGH), (0, MIN_SEEDS - 2), (10, 5), (True, SEED_HIGH), (0, 2.0**31), ("0", 9)],
    )
    def test_a_range_that_cannot_hold_the_markers_is_refused(
        self, low: object, high: object
    ) -> None:
        with pytest.raises(ValueError, match=r"whole number|cannot tell the takes apart"):
            SeedRange(low, high)  # type: ignore[arg-type]


class TestMarkerSlot:
    def test_the_text_slot_gives_the_marker_text(self) -> None:
        assert TEXT_SLOT.value("s01", 2) == "s01-a2"
        assert TEXT_SLOT.field == MARKER_FIELD

    def test_the_seed_slot_gives_the_seed_of_its_range(self) -> None:
        slot = MarkerSlot(SEED_FIELD, NARROW)

        assert slot.value("s01", 2) == marker_seed("s01", 2, NARROW)

    @pytest.mark.parametrize(
        ("field", "seeds"),
        [("seed", None), ("end_user_id", WIDE), ("prompt", None), ("prompt", WIDE)],
    )
    def test_a_slot_that_does_not_fit_its_field_is_refused(
        self, field: str, seeds: SeedRange | None
    ) -> None:
        with pytest.raises(ValueError, match=r"field must be|a seed slot needs"):
            MarkerSlot(field, seeds)  # type: ignore[arg-type]


class TestReferences:
    @pytest.mark.parametrize(
        ("given", "found"),
        [
            ({"image_url": "@ref:a"}, [Reference("input/image_url", "a")]),
            (
                {"image_urls": ["@ref:a", "plain", "@ref:b"]},
                [Reference("input/image_urls[0]", "a"), Reference("input/image_urls[2]", "b")],
            ),
            (
                {"extra": {"deep": [{"url": "@ref:a"}]}},
                [Reference("input/extra/deep[0]/url", "a")],
            ),
            ({"note": "see @ref:a"}, []),
            ({"note": "@REF:a"}, []),
            ({"note": "ref:a"}, []),
            ({"@ref:a": "x"}, []),
            ({"count": 5, "flag": True, "none": None, "nested": [1, [2]]}, []),
            ({"image_url": "@ref:"}, [Reference("input/image_url", "")]),
            ({"image_url": "@ref:not an id"}, [Reference("input/image_url", "not an id")]),
            ({}, []),
        ],
        ids=[
            "alone",
            "in a list",
            "nested in an object and a list",
            "not at the start",
            "case matters",
            "no at sign",
            "a key is not scanned",
            "no strings",
            "no target",
            "target that is no id",
            "empty input",
        ],
    )
    def test_a_string_that_starts_with_the_mark_is_a_reference(
        self, given: Json, found: list[Reference]
    ) -> None:
        assert list(references_in(given)) == found

    def test_references_come_in_document_order(self) -> None:
        given = {"a": "@ref:one", "b": ["@ref:two", {"c": "@ref:three"}], "d": "@ref:four"}

        assert [item.target for item in references_in(given)] == ["one", "two", "three", "four"]

    def test_the_same_target_twice_is_found_twice(self) -> None:
        given = {"image_urls": ["@ref:a", "@ref:a"]}

        assert [item.path for item in references_in(given)] == [
            "input/image_urls[0]",
            "input/image_urls[1]",
        ]


class TestANumberedPicture:
    def test_a_number_after_the_target_names_one_picture_of_a_call_that_made_several(self) -> None:
        found = references_in({"image_urls": ["@ref:a#2", "@ref:a", "@ref:a#1"]})

        assert [(each.target, each.image) for each in found] == [("a", 2), ("a", None), ("a", 1)]

    @pytest.mark.parametrize("text", ["a#0", "a#x", "a#", "a#2#3", "a#-1", "a#02"])
    def test_a_number_that_is_not_a_place_stays_in_the_target_so_the_id_check_refuses_it(
        self, text: str
    ) -> None:
        (found,) = references_in({"image_url": f"@ref:{text}"})

        assert (found.target, found.image) == (text, None)

    def test_the_first_picture_is_the_one_the_plain_form_gives(self) -> None:
        assert [each.key for each in references_in({"u": ["@ref:a", "@ref:a#1", "@ref:a#2"]})] == [
            "a",
            "a",
            "a#2",
        ]

    def test_each_number_is_replaced_by_its_own_link(self) -> None:
        step = step_of(input={"image_urls": ["@ref:a#2", "@ref:a", "@ref:a#1"]})
        links = {"a": "https://x/a1.png", "a#2": "https://x/a2.png"}

        found = planned_input(step, links)

        assert found.values["image_urls"] == [
            "https://x/a2.png",
            "https://x/a1.png",
            "https://x/a1.png",
        ]
        assert found.unresolved == ()

    def test_a_picture_the_call_did_not_make_leaves_its_request_unresolved(self) -> None:
        step = step_of(input={"image_urls": ["@ref:a#3"]})

        found = planned_input(step, {"a": "https://x/a1.png"})

        assert found.unresolved == ("a",)
        assert found.values["image_urls"] == ["@ref:a#3"]


class TestDefaultFields:
    @pytest.mark.parametrize(
        ("given", "defaults", "wanted"),
        [
            ({"duration": "4"}, Defaults(resolution="1080p"), {"resolution": "1080p"}),
            (
                {"duration": "4"},
                ALL_DEFAULTS,
                {"resolution": "1080p", "aspect_ratio": "9:16", "generate_audio": True},
            ),
            ({"aspect_ratio": None}, Defaults(aspect_ratio="9:16"), {"aspect_ratio": "9:16"}),
            (
                {"resolution": "480p", "generate_audio": False},
                ALL_DEFAULTS,
                {"aspect_ratio": "9:16"},
            ),
            ({"resolution": "480p"}, Defaults(resolution="1080p"), {}),
            ({"duration": "4"}, Defaults(), {}),
        ],
        ids=[
            "one default",
            "all three",
            "over null",
            "only the empty fields",
            "the request keeps its own",
            "no default set",
        ],
    )
    def test_they_are_the_defaults_set_for_the_fields_the_request_leaves_empty(
        self, given: Json, defaults: Defaults, wanted: Json
    ) -> None:
        assert default_fields(step_of(input=given), defaults) == wanted

    @pytest.mark.parametrize(
        ("kind", "given"),
        [
            ("image", {"prompt": "x"}),
            ("speech", {"text": "x"}),
            ("music", {"music_length_ms": 3000}),
        ],
    )
    def test_a_request_that_is_no_video_would_take_none(self, kind: str, given: Json) -> None:
        step = plan_of(request(id="other", kind=kind, input=given)).steps[0]

        assert default_fields(step, ALL_DEFAULTS) == {}

    @pytest.mark.parametrize("step", [None, "clip", {"id": "clip"}])
    def test_what_is_no_step_is_refused(self, step: object) -> None:
        with pytest.raises(ValueError, match="step must be a Step"):
            default_fields(step, ALL_DEFAULTS)  # type: ignore[arg-type]

    @pytest.mark.parametrize("defaults", [None, {"resolution": "1080p"}, "9:16"])
    def test_what_is_no_defaults_is_refused(self, defaults: object) -> None:
        with pytest.raises(ValueError, match="defaults must be Defaults"):
            default_fields(step_of(), defaults)  # type: ignore[arg-type]

    def test_the_input_of_the_step_is_left_as_it_was(self) -> None:
        step = step_of(input={"duration": "4", "image_urls": ["@ref:a"]})
        before = copy.deepcopy(dict(step.input))

        default_fields(step, ALL_DEFAULTS)

        assert step.input == before


class TestPlannedInput:
    def test_without_urls_the_references_stay_as_written_and_nothing_is_missing(self) -> None:
        step = step_of(input={"image_urls": ["@ref:a"]})

        found = planned_input(step)

        assert found.values == {"image_urls": ["@ref:a"]}
        assert found.unresolved == ()

    def test_a_reference_alone_and_in_a_list_is_replaced_by_the_url_of_its_request(self) -> None:
        step = step_of(input={"image_url": "@ref:a", "image_urls": ["@ref:a", "@ref:b", "keep"]})

        found = planned_input(step, {"a": "https://x/a.png", "b": "https://x/b.png"})

        assert found.values == {
            "image_url": "https://x/a.png",
            "image_urls": ["https://x/a.png", "https://x/b.png", "keep"],
        }
        assert found.unresolved == ()

    def test_a_reference_nested_in_an_object_is_replaced(self) -> None:
        step = step_of(input={"extra": {"deep": [{"url": "@ref:a"}]}})

        found = planned_input(step, {"a": "https://x/a.png"})

        assert found.values == {"extra": {"deep": [{"url": "https://x/a.png"}]}}

    def test_a_request_without_an_output_is_named_once_and_its_reference_stays(self) -> None:
        step = step_of(input={"image_urls": ["@ref:a", "@ref:b", "@ref:a"], "x": "@ref:c"})

        found = planned_input(step, {"b": "https://x/b.png"})

        assert found.unresolved == ("a", "c")
        assert found.values["image_urls"] == ["@ref:a", "https://x/b.png", "@ref:a"]

    def test_requests_without_an_output_are_named_in_the_order_they_first_appear(self) -> None:
        step = step_of(input={"x": "@ref:c", "y": ["@ref:a", "@ref:b", "@ref:c"]})

        assert planned_input(step, {}).unresolved == ("c", "a", "b")

    def test_the_marker_is_set_as_end_user_id(self) -> None:
        found = planned_input(step_of(), marker="clip-a1")

        assert found.values == {"duration": "4", MARKER_FIELD: "clip-a1"}
        assert MARKER_FIELD == "end_user_id"

    def test_the_marker_replaces_an_end_user_id_of_the_plan(self) -> None:
        step = step_of(input={"duration": "4", "end_user_id": "someone"})

        found = planned_input(step, marker="clip-a2")

        assert found.values["end_user_id"] == "clip-a2"

    @pytest.mark.parametrize("marker", ["", "  "])
    def test_a_blank_marker_is_refused(self, marker: str) -> None:
        with pytest.raises(ValueError, match="marker must be a non-empty text"):
            planned_input(step_of(), marker=marker)

    def test_a_seed_marker_is_set_as_seed_over_the_plan_s_seed(self) -> None:
        step = step_of(input={"duration": "4", "seed": 7})

        found = planned_input(step, marker=1561522259)

        assert found.values == {"duration": "4", SEED_FIELD: 1561522259}
        assert SEED_FIELD == "seed"

    @pytest.mark.parametrize("marker", [True, 1.5, ["s01-a1"], {"seed": 1}])
    def test_a_marker_that_is_neither_text_nor_seed_is_refused(self, marker: object) -> None:
        with pytest.raises(ValueError, match="marker must be a text, a seed or None"):
            planned_input(step_of(), marker=marker)  # type: ignore[arg-type]

    def test_another_seed_is_another_input_so_another_hash(self) -> None:
        first = planned_input(step_of(), marker=marker_seed("clip", 1, WIDE))
        second = planned_input(step_of(), marker=marker_seed("clip", 2, WIDE))

        assert first.sha256 != second.sha256

    def test_no_marker_leaves_the_input_without_one(self) -> None:
        assert MARKER_FIELD not in planned_input(step_of()).values

    def test_references_and_marker_work_together(self) -> None:
        step = step_of(input={"image_urls": ["@ref:a"]})

        found = planned_input(step, {"a": "https://x/a.png"}, "clip-a3")

        assert found.values == {"image_urls": ["https://x/a.png"], "end_user_id": "clip-a3"}

    def test_the_hash_is_that_of_the_values_the_hook_will_see(self) -> None:
        found = planned_input(step_of(), marker="clip-a1")

        assert found.sha256 == input_sha256({"duration": "4", "end_user_id": "clip-a1"})

    def test_the_hash_does_not_depend_on_the_order_of_the_fields(self) -> None:
        one = planned_input(step_of(input={"a": 1, "b": 2}))
        other = planned_input(step_of(input={"b": 2, "a": 1}))

        assert one.sha256 == other.sha256

    def test_another_attempt_is_another_input_so_another_hash(self) -> None:
        first = planned_input(step_of(), marker="clip-a1")
        second = planned_input(step_of(), marker="clip-a2")

        assert first.sha256 != second.sha256

    def test_another_url_is_another_input_so_another_hash(self) -> None:
        step = step_of(input={"image_url": "@ref:a"})

        first = planned_input(step, {"a": "https://x/1.png"})
        second = planned_input(step, {"a": "https://x/2.png"})

        assert first.sha256 != second.sha256
