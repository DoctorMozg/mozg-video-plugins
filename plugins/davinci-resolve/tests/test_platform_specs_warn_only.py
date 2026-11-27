"""Platform specs: rows that only warn, as the loader reads them and as a preset sets them aside."""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Any

import pytest
from dvrkit.platform_specs import PlatformPreset
from dvrkit.spec_fields import Size
from dvrkit.spec_reading import PlatformSpecsError
from platform_docs import (
    load,
    make_row,
    make_zone,
    preset_of,
    refuses,
    row_id,
    row_of,
    with_zones,
)

NOTE = "The same page contradicts it, so a checker should warn only."
BOX = {"width": 1280, "height": 1024}
WIDE_BOX = {"width": 1920, "height": 1200}
FLAG = re.escape(".warn_only") + ": "


def box_row(source_id: str, box: dict[str, int] = BOX, **changes: object) -> dict[str, Any]:
    return make_row("size_max", value=box, source_id=source_id, **changes)


def warn_row(source_id: str) -> dict[str, Any]:
    return box_row(source_id, note=NOTE, warn_only=True)


class TestReadingTheFlag:
    def test_a_row_without_the_key_is_enforced(self) -> None:
        assert row_of("size_max").warn_only is False

    def test_the_key_marks_the_row_warn_only_and_leaves_the_rest_alone(self) -> None:
        plain = row_of("size_max", note=NOTE)
        flagged = row_of("size_max", note=NOTE, warn_only=True)

        assert flagged.warn_only is True
        assert flagged == replace(plain, warn_only=True)

    def test_false_is_the_same_as_leaving_the_key_out_and_needs_no_note(self) -> None:
        assert row_of("size_max", warn_only=False).warn_only is False

    @pytest.mark.parametrize("bad", ["yes", "true", 1, 0, None, [], {}])
    def test_the_flag_must_be_true_or_false(self, bad: object) -> None:
        with refuses(row_id("size_max") + FLAG + "value must be true or false, got "):
            row_of("size_max", note=NOTE, warn_only=bad)

    def test_a_warn_only_row_without_a_note_is_refused(self) -> None:
        with refuses(row_id("size_max") + ": a warn-only row needs a note that says why"):
            row_of("size_max", warn_only=True)

    def test_a_safe_zone_row_cannot_be_warn_only(self) -> None:
        zone = make_zone()
        zone["rows"][0].update(note=NOTE, warn_only=True)

        with refuses(
            re.escape("safe_zones.zone_one.top[S4]") + ": a safe-zone row cannot be warn-only"
        ):
            load(with_zones(zone_one=zone))


class TestWarnOnlySources:
    def test_they_are_the_pages_of_the_warn_only_rows_of_the_given_fields(self) -> None:
        preset = preset_of(warn_row("S22"), box_row("S21", WIDE_BOX))

        assert preset.warn_only_sources(["size_max"]) == ("S22",)

    def test_a_field_with_no_warn_only_row_has_none(self) -> None:
        preset = preset_of(warn_row("S22"), make_row("fps_range"))

        assert preset.warn_only_sources(["fps_range", "size_min"]) == ()

    def test_they_come_in_source_order_not_in_text_order(self) -> None:
        preset = preset_of(warn_row("S10"), warn_row("S9"), warn_row("S22"))

        assert preset.warn_only_sources(["size_max"]) == ("S9", "S10", "S22")

    def test_a_page_with_two_warn_only_rows_is_named_once(self) -> None:
        small = make_row(
            "size_min",
            value={"width": 32, "height": 32},
            source_id="S22",
            note=NOTE,
            warn_only=True,
        )
        preset = preset_of(warn_row("S22"), small)

        assert preset.warn_only_sources(["size_min", "size_max"]) == ("S22",)

    def test_no_fields_name_no_pages(self) -> None:
        assert preset_of(warn_row("S22")).warn_only_sources([]) == ()

    @pytest.mark.parametrize(
        ("fields", "error", "message"),
        [
            ("size_max", ValueError, "fields must be a collection of names, got the text"),
            (["size_maxx"], PlatformSpecsError, "'size_maxx' is not a known field"),
            ([7], ValueError, "a field name must be a str, got 7"),
        ],
    )
    def test_the_fields_are_checked(
        self, fields: object, error: type[Exception], message: str
    ) -> None:
        with pytest.raises(error, match=message):
            preset_of(make_row("fps_range")).warn_only_sources(fields)  # type: ignore[arg-type]


class TestPresetWithoutWarnOnlyRows:
    @pytest.fixture
    def preset(self) -> PlatformPreset:
        return preset_of(warn_row("S22"), box_row("S21", WIDE_BOX))

    def test_only_the_rows_that_can_fail_a_file_are_left(self, preset: PlatformPreset) -> None:
        assert [row.source_id for row in preset.without_warn_only().rows] == ["S21"]

    def test_the_merged_reading_is_then_the_one_of_the_remaining_rows(
        self, preset: PlatformPreset
    ) -> None:
        assert preset.value("size_max") == Size(1280, 1024)
        assert preset.without_warn_only().value("size_max") == Size(1920, 1200)

    def test_a_field_with_only_warn_only_rows_is_absent(self) -> None:
        trusted = preset_of(warn_row("S22"), make_row("fps_range")).without_warn_only()

        assert trusted.absent(["size_max", "fps_range"]) == ("size_max",)

    def test_the_name_stays_and_the_original_is_not_touched(self, preset: PlatformPreset) -> None:
        trusted = preset.without_warn_only()

        assert (trusted.name, trusted is preset) == (preset.name, False)
        assert [row.source_id for row in preset.rows] == ["S21", "S22"]

    def test_a_preset_without_warn_only_rows_keeps_every_row(self) -> None:
        plain = preset_of(make_row("fps_range"), make_row("closed_gop"))

        assert plain.without_warn_only().rows == plain.rows

    def test_a_preset_of_warn_only_rows_alone_is_left_empty(self) -> None:
        assert preset_of(warn_row("S22")).without_warn_only().rows == ()
