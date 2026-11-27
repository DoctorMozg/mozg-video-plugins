"""Platform specs: merging rows to the strictest reading, the typed accessors, ranges."""

from __future__ import annotations

import logging
import re
from dataclasses import replace
from typing import Any

import pytest
from dvrkit.platform_specs import PlatformPreset
from dvrkit.spec_fields import ColourTagSpec, Range, Size
from platform_docs import load, make_doc, make_row, preset_of, refuses, row_of, with_delivery

AGREE = "the field takes one value, but the rows differ"
NO_COMMON = "no value is accepted by all of the rows"


def merged(field: str, readings: list[tuple[Any, str | None]]) -> PlatformPreset:
    """A platform whose rows for one field come from the sources S1, S2, ... in this order."""
    rows = [
        make_row(field, value=value, unit=unit, source_id=f"S{n}")
        for n, (value, unit) in enumerate(readings, start=1)
    ]
    return preset_of(*rows)


def px(width: int, height: int) -> dict[str, int]:
    return {"width": width, "height": height}


MERGES = [
    pytest.param("file_size_max", [(300, "MB"), (4, "GB")], 3e8, id="lowest-number"),
    pytest.param("file_size_max", [(4, "GB"), (300, "MB"), (500, "MB")], 3e8, id="lowest-of-three"),
    pytest.param("audio_bitrate_min", [(128, "kbps"), (192, "kbps")], 192e3, id="highest-number"),
    pytest.param("width_min", [(500, "px"), (720, "px"), (250, "px")], 720, id="highest-of-three"),
    pytest.param(
        "size_max",
        [(px(1280, 1024), "px"), (px(1920, 1200), "px")],
        Size(1280, 1024),
        id="lowest-size",
    ),
    pytest.param(
        "size_max",
        [(px(1000, 2000), "px"), (px(1500, 1500), "px")],
        Size(1000, 1500),
        id="lowest-size-each-way",
    ),
    pytest.param(
        "size_min", [(px(540, 960), "px"), (px(360, 640), "px")], Size(540, 960), id="highest-size"
    ),
    pytest.param(
        "size_min",
        [(px(300, 900), "px"), (px(400, 800), "px")],
        Size(400, 900),
        id="highest-size-each-way",
    ),
    pytest.param(
        "loudness_target_lufs", [(-14, "LUFS"), (-14, "LUFS")], -14, id="agreeing-numbers"
    ),
    pytest.param(
        "size",
        [(px(1080, 1920), "px"), (px(1080, 1920), "px")],
        Size(1080, 1920),
        id="agreeing-sizes",
    ),
    pytest.param("video_profile", [("high", None), ("high", None)], "high", id="agreeing-texts"),
    pytest.param("moov_first", [(True, None), (False, None)], True, id="any-true-first"),
    pytest.param("moov_first", [(False, None), (False, None)], False, id="any-all-false"),
    pytest.param(
        "moov_first", [(False, None), (False, None), (True, None)], True, id="any-last-true"
    ),
    pytest.param("edit_lists_allowed", [(True, None), (False, None)], False, id="all-false-last"),
    pytest.param("edit_lists_allowed", [(True, None), (True, None)], True, id="all-all-true"),
    pytest.param(
        "edit_lists_allowed",
        [(True, None), (True, None), (False, None)],
        False,
        id="all-last-false",
    ),
    pytest.param(
        "video_codecs",
        [(["h264", "hevc"], None), (["hevc", "h264", "vp9"], None)],
        ("h264", "hevc"),
        id="common-texts-in-the-order-of-the-first-row",
    ),
    pytest.param(
        "video_codecs",
        [(["vp9", "h264"], None), (["h264", "vp9", "av1"], None), (["av1", "vp9"], None)],
        ("vp9",),
        id="common-texts-of-three",
    ),
    pytest.param(
        "audio_sample_rates",
        [([44100, 48000], "Hz"), ([48000, 96000], "Hz")],
        (48000,),
        id="common-numbers",
    ),
    pytest.param(
        "fps_range",
        [({"min": 23, "max": 60}, "fps"), ({"min": 30}, "fps")],
        Range(30, 60),
        id="range-lower-bound",
    ),
    pytest.param(
        "fps_range",
        [({"min": 23, "max": 60}, "fps"), ({"max": 40}, "fps")],
        Range(23, 40),
        id="range-upper-bound",
    ),
    pytest.param(
        "fps_range",
        [({"min": 10, "below": 30}, "fps"), ({"min": 23, "max": 60}, "fps")],
        Range(23, 30, False, True),
        id="range-open-bound-kept",
    ),
    pytest.param(
        "fps_range",
        [({"min": 10, "max": 60}, "fps"), ({"above": 10, "max": 60}, "fps")],
        Range(10, 60, True, False),
        id="range-open-wins-at-equal-bounds",
    ),
    pytest.param(
        "fps_range",
        [({"max": 60}, "fps"), ({"min": 10}, "fps"), ({"min": 20, "max": 50}, "fps")],
        Range(20, 50),
        id="range-of-three",
    ),
    pytest.param(
        "aspect_ratio_range",
        [({"min": "9:16", "max": "1.91:1"}, None), ({"min": "9:16", "max": "16:9"}, None)],
        Range(9 / 16, 16 / 9),
        id="ratio-ranges",
    ),
]
CONFLICTS = [
    pytest.param(
        "video_profile", [("high", None), ("main", None)], "S1, S2", AGREE, id="texts-differ"
    ),
    pytest.param(
        "video_profile",
        [("high", None), ("high", None), ("main", None)],
        "S1, S2, S3",
        AGREE,
        id="third-text-differs",
    ),
    pytest.param(
        "loudness_target_lufs", [(-14, "LUFS"), (-16, "LUFS")], "S1, S2", AGREE, id="numbers-differ"
    ),
    pytest.param(
        "size", [(px(1080, 1920), "px"), (px(720, 1280), "px")], "S1, S2", AGREE, id="sizes-differ"
    ),
    pytest.param(
        "video_codecs",
        [(["h264"], None), (["vp9"], None)],
        "S1, S2",
        NO_COMMON,
        id="no-common-text",
    ),
    pytest.param(
        "video_codecs",
        [(["a", "b"], None), (["b", "c"], None), (["c"], None)],
        "S1, S2, S3",
        NO_COMMON,
        id="third-row-leaves-nothing",
    ),
    pytest.param(
        "audio_channels", [([1], None), ([2], None)], "S1, S2", NO_COMMON, id="no-common-number"
    ),
    pytest.param(
        "fps_range",
        [({"max": 20}, "fps"), ({"min": 30}, "fps")],
        "S1, S2",
        NO_COMMON,
        id="disjoint-ranges",
    ),
    pytest.param(
        "fps_range",
        [({"max": 20}, "fps"), ({"min": 30}, "fps"), ({"min": 10, "max": 50}, "fps")],
        "S1, S2, S3",
        NO_COMMON,
        id="third-range-after-an-empty-overlap",
    ),
    pytest.param(
        "fps_range",
        [({"below": 30}, "fps"), ({"min": 30}, "fps")],
        "S1, S2",
        NO_COMMON,
        id="ranges-touching-at-an-open-end",
    ),
    pytest.param(
        "aspect_ratio_range",
        [({"max": "9:16"}, None), ({"min": "1:1"}, None)],
        "S1, S2",
        NO_COMMON,
        id="disjoint-ratio-ranges",
    ),
]


class TestMerge:
    @pytest.mark.parametrize(("field", "readings", "expected"), MERGES)
    def test_rows_merge_to_the_strictest_reading(
        self, field: str, readings: list[tuple[Any, str | None]], expected: object
    ) -> None:
        assert merged(field, readings).value(field) == expected

    @pytest.mark.parametrize(("field", "readings", "ids", "reason"), CONFLICTS)
    def test_rows_that_cannot_hold_together_are_refused_with_their_sources(
        self, field: str, readings: list[tuple[Any, str | None]], ids: str, reason: str
    ) -> None:
        with refuses(f"instagram_reels.{field}: rows {ids} cannot be merged: {reason}$"):
            merged(field, readings)

    def test_the_master_is_merged_by_the_same_rules(self) -> None:
        doc = with_delivery(
            make_row("video_profile", value="a"),
            make_row("video_profile", value="b", source_id="S4"),
        )

        with refuses(f"delivery.video_profile: rows S3, S4 cannot be merged: {AGREE}$"):
            load(doc)

    def test_one_row_is_its_own_reading(self) -> None:
        assert merged("size_max", [(px(1280, 1024), "px")]).value("size_max") == Size(1280, 1024)

    def test_a_merge_does_not_change_the_rows(self) -> None:
        preset = merged("file_size_max", [(300, "MB"), (4, "GB")])

        assert [row.stated for row in preset.readings("file_size_max")] == ["300 MB", "4 GB"]

    def test_the_sources_are_listed_in_source_order_not_text_order(self) -> None:
        rows = [
            make_row("fps_range", source_id=source)
            for source in ("S10", "S3", "S16b", "S16a", "S2")
        ]

        readings = preset_of(*rows).readings("fps_range")

        assert [row.source_id for row in readings] == ["S2", "S3", "S10", "S16a", "S16b"]

    def test_an_id_that_is_no_source_number_comes_before_the_numbered_ones(self) -> None:
        rows = [row_of("fps_range", source_id="S3"), replace(row_of("fps_range"), source_id="Z9")]

        readings = PlatformPreset("p", rows).readings("fps_range")

        assert [row.source_id for row in readings] == ["Z9", "S3"]

    def test_only_a_merge_of_several_rows_is_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        rows = [
            make_row("fps_range"),
            make_row("fps_range", source_id="S4"),
            make_row("closed_gop"),
        ]

        with caplog.at_level(logging.DEBUG, logger="dvrkit.platform_specs"):
            preset_of(*rows)

        merges = [text for text in caplog.messages if "merged from" in text]
        assert merges == ["instagram_reels.fps_range merged from 2 rows (intersect)"]

    def test_the_rows_of_a_preset_come_in_the_same_order(self) -> None:
        rows = [make_row("fps_range", source_id=s) for s in ("S10", "S3")] + [
            make_row("closed_gop")
        ]

        assert [row.id for row in preset_of(*rows).rows] == [
            "instagram_reels.closed_gop[S3]",
            "instagram_reels.fps_range[S3]",
            "instagram_reels.fps_range[S10]",
        ]


ACCESSORS = [
    ("container_formats", "container_formats", ["mp4", "mov"], None, ("mp4", "mov")),
    ("moov_first", "moov_first", True, None, True),
    ("edit_lists_allowed", "edit_lists_allowed", False, None, False),
    ("video_codecs", "video_codecs", ["h264"], None, ("h264",)),
    ("level_cap", "level_max", 4.2, None, 4.2),
    ("fps_range", "fps_range", {"min": 23, "max": 60}, "fps", Range(23, 60)),
    ("exact_size", "size", px(1080, 1920), "px", Size(1080, 1920)),
    ("min_size", "size_min", px(540, 960), "px", Size(540, 960)),
    ("max_size", "size_max", px(4096, 4096), "px", Size(4096, 4096)),
    (
        "aspect_range",
        "aspect_ratio_range",
        {"min": "9:16", "max": "16:9"},
        None,
        Range(9 / 16, 16 / 9),
    ),
    ("closed_gop", "closed_gop", True, None, True),
    ("keyframe_gap_s", "keyframe_gap_s", 2, "s", 2.0),
    ("audio_codecs", "audio_codecs", ["aac", "opus"], None, ("aac", "opus")),
    ("audio_sample_rates", "audio_sample_rates", [48000, 44100], "Hz", (48000, 44100)),
    ("audio_channels", "audio_channels", [2, 1], None, (2, 1)),
    ("audio_bitrate_floor", "audio_bitrate_min", 128, "kbps", 128_000),
    ("loudness_target", "loudness_target_lufs", -14, "LUFS", -14.0),
    ("loudness_tolerance", "loudness_tolerance_lu", 1, "LU", 1.0),
    ("true_peak_cap", "true_peak_max_dbtp", -1, "dBTP", -1.0),
    ("duration_range", "duration_s", {"min": 3, "max": 900}, "s", Range(3, 900)),
    ("byte_cap", "file_size_max", 300, "MB", 300_000_000),
]
KINDS = [
    ("number", "level_max", 4.2, None, 4.2),
    ("flag", "moov_first", True, None, True),
    ("text", "video_profile", "high", None, "high"),
    ("texts", "video_codecs", ["h264"], None, ("h264",)),
    ("numbers", "fps_recommended_values", [30, 60], "fps", (30.0, 60.0)),
    ("range_of", "fps_range", {"min": 1}, "fps", Range(1, None)),
    ("range_of", "aspect_ratio_range", {"max": "1:1"}, None, Range(None, 1.0)),
    ("size_of", "size_min", px(1, 2), "px", Size(1, 2)),
]
WRONG_KIND = [
    ("number", "moov_first", True, None, "bool"),
    ("flag", "level_max", 4.2, None, "number"),
    ("text", "video_codecs", ["h264"], None, "texts"),
    ("texts", "video_profile", "high", None, "text"),
    ("numbers", "fps_range", {"min": 1}, "fps", "range"),
    ("range_of", "size", px(1, 2), "px", "size"),
    ("size_of", "fps_range", {"min": 1}, "fps", "range"),
]


class TestAccessors:
    @pytest.mark.parametrize(("method", "field", "value", "unit", "expected"), ACCESSORS)
    def test_each_named_accessor(
        self, method: str, field: str, value: object, unit: str | None, expected: object
    ) -> None:
        preset = preset_of(make_row(field, value=value, unit=unit))

        assert getattr(preset, method)() == expected

    @pytest.mark.parametrize("method", [entry[0] for entry in ACCESSORS] + ["colour_tags"])
    def test_without_a_row_an_accessor_answers_none(self, method: str) -> None:
        assert getattr(preset_of(make_row("scan_type")), method)() is None

    @pytest.mark.parametrize(
        ("method", "unit"), [("audio_sample_rates", "Hz"), ("audio_channels", None)]
    )
    def test_counts_come_back_as_integers(self, method: str, unit: str | None) -> None:
        counts = getattr(preset_of(make_row(method, value=[48000, 44100], unit=unit)), method)()

        assert [type(count) for count in counts] == [int, int]

    @pytest.mark.parametrize(
        ("method", "field", "unit"),
        [("audio_bitrate_floor", "audio_bitrate_min", "kbps"), ("byte_cap", "file_size_max", "MB")],
    )
    def test_a_floor_and_a_cap_come_back_as_integers(
        self, method: str, field: str, unit: str
    ) -> None:
        preset = preset_of(make_row(field, value=1.5, unit=unit))

        assert type(getattr(preset, method)()) is int

    @pytest.mark.parametrize(
        ("method", "field", "value", "unit", "expected"),
        [
            ("audio_bitrate_floor", "audio_bitrate_min", 128.2, "kbps", 128_200),
            ("byte_cap", "file_size_max", 4.1, "MB", 4_100_000),
        ],
    )
    def test_a_scaled_value_just_below_a_whole_number_is_rounded_not_cut(
        self, method: str, field: str, value: float, unit: str, expected: int
    ) -> None:
        # 128.2 * 1e3 is 128199.99999999999 and 4.1 * 1e6 is 4099999.9999999995 in floating point.
        preset = preset_of(make_row(field, value=value, unit=unit))

        assert getattr(preset, method)() == expected

    @pytest.mark.parametrize(("accessor", "field", "value", "unit", "expected"), KINDS)
    def test_each_generic_accessor(
        self, accessor: str, field: str, value: object, unit: str | None, expected: object
    ) -> None:
        preset = preset_of(make_row(field, value=value, unit=unit))

        assert getattr(preset, accessor)(field) == expected

    @pytest.mark.parametrize(("accessor", "field", "value", "unit", "kind"), WRONG_KIND)
    def test_an_accessor_refuses_a_field_of_another_kind(
        self, accessor: str, field: str, value: object, unit: str | None, kind: str
    ) -> None:
        preset = preset_of(make_row(field, value=value, unit=unit))

        with pytest.raises(
            ValueError, match=f"^{field} holds a {kind}, which this accessor does not read$"
        ):
            getattr(preset, accessor)(field)

    @pytest.mark.parametrize(("accessor", "field", "_value", "_unit", "_expected"), KINDS)
    def test_a_generic_accessor_answers_none_for_a_field_without_rows(
        self, accessor: str, field: str, _value: object, _unit: str | None, _expected: object
    ) -> None:
        assert getattr(preset_of(make_row("scan_type")), accessor)(field) is None


COLOUR_FIELDS = ["color_range", "color_primaries", "color_matrix", "color_transfer"]


COLOUR_TAGS = dict(zip(COLOUR_FIELDS, ["tv", "bt709", "smpte170m", "iec61966-2-1"], strict=True))


def colour_rows(*left_out: str) -> list[dict[str, Any]]:
    return [make_row(name, value=tag) for name, tag in COLOUR_TAGS.items() if name not in left_out]


class TestColourTags:
    def test_the_four_tags_are_read_together(self) -> None:
        tags = preset_of(*colour_rows()).colour_tags()

        assert tags == ColourTagSpec("tv", "bt709", "smpte170m", "iec61966-2-1")
        assert (tags.range, tags.primaries, tags.matrix, tags.transfer) == tuple(tags)

    @pytest.mark.parametrize("missing", COLOUR_FIELDS)
    def test_three_tags_are_no_spec(self, missing: str) -> None:
        assert preset_of(*colour_rows(missing)).colour_tags() is None


class TestFieldLookups:
    def test_fields_lists_only_the_fields_with_rows(self) -> None:
        preset = preset_of(make_row("scan_type"), make_row("moov_first"))

        assert preset.fields() == ("moov_first", "scan_type")

    def test_fields_come_in_catalog_order_not_alphabetical_order(self) -> None:
        preset = preset_of(make_row("closed_gop"), make_row("container_formats"))

        assert preset.fields() == ("container_formats", "closed_gop")

    def test_absent_keeps_a_name_given_twice(self) -> None:
        preset = preset_of(make_row("scan_type"))

        assert preset.absent(["closed_gop", "scan_type", "closed_gop"]) == (
            "closed_gop",
            "closed_gop",
        )

    def test_absent_names_the_fields_without_rows_in_the_order_given(self) -> None:
        preset = preset_of(make_row("scan_type"), make_row("moov_first"))

        assert preset.absent(["video_codecs", "scan_type", "closed_gop", "moov_first"]) == (
            "video_codecs",
            "closed_gop",
        )

    def test_absent_of_nothing_is_nothing(self) -> None:
        assert preset_of(make_row("scan_type")).absent([]) == ()

    def test_a_field_with_a_row_is_not_absent(self) -> None:
        assert preset_of(make_row("scan_type")).absent(iter(["scan_type"])) == ()

    def test_the_value_of_a_field_without_rows_is_none(self) -> None:
        assert preset_of(make_row("scan_type")).value("video_codecs") is None

    def test_readings_of_a_field_without_rows_is_empty(self) -> None:
        assert preset_of(make_row("scan_type")).readings("video_codecs") == ()

    @pytest.mark.parametrize("method", ["value", "readings", "number", "flag", "range_of"])
    @pytest.mark.parametrize("name", ["bogus", "top", "", "Fps_range"])
    def test_an_unknown_field_name(self, method: str, name: str) -> None:
        with refuses(re.escape(repr(name)) + " is not a known field$"):
            getattr(preset_of(make_row()), method)(name)

    @pytest.mark.parametrize("method", ["value", "readings", "number", "flag", "range_of"])
    @pytest.mark.parametrize("name", [5, None, ["fps_range"]])
    def test_a_field_name_must_be_a_string(self, method: str, name: object) -> None:
        shown = re.escape(repr(name))

        with pytest.raises(ValueError, match=f"^a field name must be a str, got {shown}$"):
            getattr(preset_of(make_row()), method)(name)

    def test_absent_checks_every_name(self) -> None:
        with refuses("'bogus' is not a known field$"):
            preset_of(make_row()).absent(["scan_type", "bogus"])

    def test_absent_checks_that_the_names_are_strings(self) -> None:
        with pytest.raises(ValueError, match=r"^a field name must be a str, got 5$"):
            preset_of(make_row()).absent(["scan_type", 5])  # type: ignore[list-item]

    def test_absent_refuses_a_single_text_for_a_list_of_names(self) -> None:
        with pytest.raises(
            ValueError, match=r"^fields must be a collection of names, got the text 'scan_type'$"
        ):
            preset_of(make_row()).absent("scan_type")


class TestPresetFromRows:
    def rows(self) -> tuple[Any, ...]:
        return load(make_doc()).platform("tiktok").rows

    def test_a_preset_can_be_rebuilt_from_its_rows(self) -> None:
        original = load(make_doc()).platform("tiktok")

        copy = PlatformPreset("copy", original.rows)

        assert copy.name == "copy"
        assert copy.rows == original.rows
        assert copy.fps_range() == original.fps_range()

    def test_a_preset_may_hold_no_rows(self) -> None:
        assert PlatformPreset("empty", []).fields() == ()

    @pytest.mark.parametrize(
        ("name", "shown"), [("", "''"), ("   ", "'   '"), (5, "5"), (None, "None")]
    )
    def test_a_preset_needs_a_name(self, name: object, shown: str) -> None:
        with pytest.raises(ValueError, match=rf"^name must be a non-empty text, got {shown}$"):
            PlatformPreset(name, self.rows())  # type: ignore[arg-type]

    def test_a_preset_holds_rows_and_nothing_else(self) -> None:
        with pytest.raises(ValueError, match=r"^a preset holds rows of catalog fields, got 5$"):
            PlatformPreset("p", [*self.rows(), 5])  # type: ignore[list-item]

    def test_a_zone_row_is_no_preset_row(self) -> None:
        zone_row = load(make_doc()).zones["zone_one"].rows[0]

        with pytest.raises(ValueError, match=r"^a preset holds rows of catalog fields, got Row\("):
            PlatformPreset("p", [zone_row])

    def test_a_preset_checks_that_its_rows_hold_together(self) -> None:
        rows = [
            row_of("video_profile", value="a"),
            row_of("video_profile", value="b", source_id="S4"),
        ]

        with refuses(rf"p\.video_profile: rows S3, S4 cannot be merged: {AGREE}$"):
            PlatformPreset("p", rows)

    def test_a_preset_refuses_one_row_twice(self) -> None:
        row = row_of("fps_range")

        with refuses(r"instagram_reels\.fps_range\[S3\]: the row appears twice$"):
            PlatformPreset("p", [row, row])

    def test_the_same_field_from_two_sources_is_no_repeat(self) -> None:
        rows = [row_of("fps_range"), row_of("fps_range", source_id="S4")]

        assert len(PlatformPreset("p", rows).readings("fps_range")) == 2


INTERSECTIONS = [
    (Range(1, 5), Range(3, 9), Range(3, 5)),
    (Range(1, 5), Range(6, 9), None),
    (Range(1, 5), Range(5, 9), Range(5, 5)),
    (Range(1, 5, False, True), Range(5, 9), None),
    (Range(1, 5, True, False), Range(1, 9), Range(1, 5, True, False)),
    (Range(1, 5), Range(1, 9, True, False), Range(1, 5, True, False)),
    (Range(1, 5, False, True), Range(1, 5), Range(1, 5, False, True)),
    (Range(None, 60), Range(30, None), Range(30, 60)),
    (Range(), Range(), Range()),
    (Range(10, 30, False, True), Range(23, 60), Range(23, 30, False, True)),
    (Range(None, 30), Range(None, 20), Range(None, 20)),
    (Range(2, None), Range(5, None), Range(5, None)),
    (Range(5, 5), Range(5, 5), Range(5, 5)),
]


class TestRange:
    @pytest.mark.parametrize(
        ("bounds", "number", "inside"),
        [
            (Range(1, 5), 1, True),
            (Range(1, 5), 5, True),
            (Range(1, 5), 3, True),
            (Range(1, 5), 0.999, False),
            (Range(1, 5), 5.001, False),
            (Range(1, 5, True, True), 1, False),
            (Range(1, 5, True, True), 5, False),
            (Range(1, 5, True, True), 3, True),
            (Range(10, 30, False, True), 10, True),
            (Range(10, 30, False, True), 30, False),
            (Range(10, 30, False, True), 29.99, True),
            (Range(10, 30, False, True), 9.99, False),
            (Range(10, 30, True, False), 10, False),
            (Range(10, 30, True, False), 30, True),
            (Range(3, None), 3, True),
            (Range(3, None), 2.99, False),
            (Range(3, None), 1e9, True),
            (Range(None, 180), 180, True),
            (Range(None, 180), 180.1, False),
            (Range(None, 180), -5, True),
            (Range(), 0, True),
            (Range(), -1e30, True),
            (Range(5, 5), 5, True),
            (Range(5, 5), 4.9, False),
        ],
    )
    def test_contains(self, bounds: Range, number: float, inside: bool) -> None:
        assert bounds.contains(number) is inside

    @pytest.mark.parametrize("number", [float("nan"), float("inf"), True, "5", None])
    def test_contains_wants_a_finite_number(self, number: object) -> None:
        shown = re.escape(repr(number))

        with pytest.raises(ValueError, match=f"^number must be a finite number, got {shown}$"):
            Range(1, 5).contains(number)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("bounds", "empty"),
        [
            (Range(5, 5), False),
            (Range(5, 5, True, False), True),
            (Range(5, 5, False, True), True),
            (Range(5, 5, True, True), True),
            (Range(6, 5), True),
            (Range(5, 6), False),
            (Range(5, 6, True, True), False),
            (Range(None, 5), False),
            (Range(5, None), False),
            (Range(), False),
        ],
    )
    def test_is_empty(self, bounds: Range, empty: bool) -> None:
        assert bounds.is_empty() is empty

    @pytest.mark.parametrize(("left", "right", "common"), INTERSECTIONS)
    def test_intersect(self, left: Range, right: Range, common: Range | None) -> None:
        assert left.intersect(right) == common

    @pytest.mark.parametrize(("left", "right", "common"), INTERSECTIONS)
    def test_intersect_does_not_care_about_the_order(
        self, left: Range, right: Range, common: Range | None
    ) -> None:
        assert right.intersect(left) == common
