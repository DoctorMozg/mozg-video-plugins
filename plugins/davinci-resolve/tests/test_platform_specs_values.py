"""Platform specs: the field catalog, the units and what each kind of value accepts."""

from __future__ import annotations

import re

import pytest
from dvrkit.spec_fields import FIELDS, ZONE_FIELDS, FieldSpec, Range, Size
from platform_docs import load, make_row, preset_of, refuses, row_id, row_of, with_rows

BYTES = {"B": 1.0, "KB": 1e3, "MB": 1e6, "GB": 1e9}
BITS = {"bps": 1.0, "kbps": 1e3, "Mbps": 1e6}
SECONDS = {"s": 1.0}
PIXELS = {"px": 1.0}
FPS = {"fps": 1.0}
HZ = {"Hz": 1.0}
LUFS = {"LUFS": 1.0}
NONE: dict[str, float] = {}
SIGNED = {
    "loudness_target_lufs",
    "true_peak_max_dbtp",
    "loudness_ref_target_lufs",
    "loudness_ref_short_term_max_lufs",
    "loudness_ref_streaming_range_lufs",
    "loudness_ref_speech_lufs",
    "loudness_ref_music_lufs",
}
WHOLE = {"audio_sample_rates", "audio_channels"}
# Field: kind, how two rows are merged, and the units with their factor to the base unit.
CATALOG = {
    "container_formats": ("texts", "intersect", NONE),
    "container_recommended": ("text", "agree", NONE),
    "moov_first": ("bool", "any", NONE),
    "edit_lists_allowed": ("bool", "all", NONE),
    "extra_tracks_allowed": ("bool", "all", NONE),
    "video_codecs": ("texts", "intersect", NONE),
    "video_codecs_recommended": ("texts", "intersect", NONE),
    "video_profile": ("text", "agree", NONE),
    "level_max": ("number", "lowest", NONE),
    "pix_fmt": ("text", "agree", NONE),
    "chroma_subsampling": ("text", "agree", NONE),
    "scan_type": ("text", "agree", NONE),
    "pixel_aspect_ratio": ("text", "agree", NONE),
    "frame_rate_mode": ("text", "agree", NONE),
    "closed_gop": ("bool", "any", NONE),
    "keyframe_gap_s": ("number", "lowest", SECONDS),
    "keyframe_gap_recommended_s": ("range", "intersect", SECONDS),
    "fps_range": ("range", "intersect", FPS),
    "fps_recommended_range": ("range", "intersect", FPS),
    "fps_recommended_values": ("numbers", "intersect", FPS),
    "size": ("size", "agree", PIXELS),
    "size_min": ("size", "highest", PIXELS),
    "size_max": ("size", "lowest", PIXELS),
    "size_recommended": ("size", "lowest", PIXELS),
    "width_min": ("number", "highest", PIXELS),
    "width_max": ("number", "lowest", PIXELS),
    "aspect_ratio_range": ("ratio_range", "intersect", NONE),
    "aspect_ratio_recommended": ("text", "agree", NONE),
    "resolution_class_max": ("text", "agree", NONE),
    "duration_s": ("range", "intersect", SECONDS),
    "duration_extended_max_s": ("number", "lowest", SECONDS),
    "duration_policy": ("text", "agree", NONE),
    "file_size_max": ("number", "lowest", BYTES),
    "file_size_min": ("number", "highest", BYTES),
    "video_bitrate_max": ("number", "lowest", BITS),
    "video_bitrate_min": ("number", "highest", BITS),
    "video_bitrate_recommended": ("number", "agree", BITS),
    "video_bitrate_recommended_high_fps": ("number", "agree", BITS),
    "bitrate_range": ("range", "intersect", BITS),
    "audio_codecs": ("texts", "intersect", NONE),
    "audio_profile": ("text", "agree", NONE),
    "audio_sample_rates": ("numbers", "intersect", HZ),
    "audio_sample_rate_max": ("number", "lowest", HZ),
    "audio_channels": ("numbers", "intersect", NONE),
    "audio_bitrate_min": ("number", "highest", BITS),
    "audio_bitrate_recommended": ("number", "agree", BITS),
    "color_range": ("text", "agree", NONE),
    "color_primaries": ("text", "agree", NONE),
    "color_matrix": ("text", "agree", NONE),
    "color_transfer": ("text", "agree", NONE),
    "hdr_accepted": ("bool", "all", NONE),
    "loudness_target_lufs": ("number", "agree", LUFS),
    "loudness_tolerance_lu": ("number", "lowest", {"LU": 1.0}),
    "true_peak_max_dbtp": ("number", "lowest", {"dBTP": 1.0}),
    "loudness_ref_target_lufs": ("number", "agree", LUFS),
    "loudness_ref_short_term_max_lufs": ("number", "agree", LUFS),
    "loudness_ref_streaming_range_lufs": ("range", "intersect", LUFS),
    "loudness_ref_speech_lufs": ("number", "agree", LUFS),
    "loudness_ref_music_lufs": ("number", "agree", LUFS),
    "stable_volume_default_on": ("bool", "any", NONE),
    "srt_accepted": ("bool", "all", NONE),
    "srt_encoding": ("text", "agree", NONE),
    "srt_name_pattern": ("text", "agree", NONE),
    "cover_formats": ("texts", "intersect", NONE),
    "cover_size_max": ("number", "lowest", BYTES),
    "cover_size_recommended": ("size", "agree", PIXELS),
    "cover_height_min": ("number", "highest", PIXELS),
    "cover_aspect_recommended": ("text", "agree", NONE),
    "reencodes_uploads": ("bool", "any", NONE),
}
VALID_COMBOS = [
    ("number", "lowest"),
    ("number", "highest"),
    ("number", "agree"),
    ("range", "intersect"),
    ("size", "lowest"),
    ("size", "highest"),
    ("size", "agree"),
    ("ratio_range", "intersect"),
    ("text", "agree"),
    ("texts", "intersect"),
    ("numbers", "intersect"),
    ("bool", "all"),
    ("bool", "any"),
]
INVALID_COMBOS = [
    ("number", "intersect"),
    ("number", "all"),
    ("number", "any"),
    ("range", "lowest"),
    ("range", "agree"),
    ("size", "intersect"),
    ("size", "any"),
    ("ratio_range", "agree"),
    ("text", "lowest"),
    ("text", "intersect"),
    ("texts", "agree"),
    ("texts", "any"),
    ("numbers", "lowest"),
    ("numbers", "agree"),
    ("bool", "lowest"),
    ("bool", "agree"),
    ("bool", "intersect"),
]


class TestCatalog:
    @pytest.mark.parametrize("field", list(CATALOG))
    def test_each_field_is_as_documented(self, field: str) -> None:
        spec = FIELDS[field]
        kind, merge, units = CATALOG[field]

        assert (spec.kind, spec.merge, dict(spec.units)) == (kind, merge, units)
        assert spec.signed is (field in SIGNED)
        assert spec.whole is (field in WHOLE)

    def test_the_catalog_has_no_other_fields(self) -> None:
        assert list(FIELDS) == list(CATALOG)

    def test_the_zone_fields_are_whole_pixels(self) -> None:
        names = ["top", "bottom", "left", "right", "bottom_with_disclaimer", "right_below_y840"]

        assert list(ZONE_FIELDS) == names
        assert {(s.kind, s.merge, s.signed, s.whole) for s in ZONE_FIELDS.values()} == {
            ("number", "agree", False, True)
        }
        assert {tuple(s.units.items()) for s in ZONE_FIELDS.values()} == {(("px", 1.0),)}

    def test_no_name_is_both_a_field_and_a_zone_field(self) -> None:
        assert set(FIELDS) & set(ZONE_FIELDS) == set()

    @pytest.mark.parametrize(("kind", "merge"), VALID_COMBOS)
    def test_a_kind_takes_the_merges_that_fit_it(self, kind: str, merge: str) -> None:
        assert FieldSpec(kind, merge).merge == merge  # type: ignore[arg-type]

    @pytest.mark.parametrize(("kind", "merge"), INVALID_COMBOS)
    def test_a_kind_refuses_the_merges_that_do_not_fit(self, kind: str, merge: str) -> None:
        with pytest.raises(ValueError, match=f"^a {kind} field cannot be merged by {merge}$"):
            FieldSpec(kind, merge)  # type: ignore[arg-type]

    def test_rows_are_listed_in_catalog_order(self) -> None:
        preset = preset_of(
            make_row("scan_type"), make_row("container_formats"), make_row("moov_first")
        )

        assert [row.field for row in preset.rows] == [
            "container_formats",
            "moov_first",
            "scan_type",
        ]
        assert preset.fields() == ("container_formats", "moov_first", "scan_type")


UNIT_CASES = [
    ("file_size_max", 700, "B", 700),
    ("file_size_max", 512, "KB", 512_000),
    ("file_size_max", 300, "MB", 300_000_000),
    ("file_size_max", 4, "GB", 4_000_000_000),
    ("video_bitrate_max", 8_000_000, "bps", 8_000_000),
    ("video_bitrate_max", 500, "kbps", 500_000),
    ("video_bitrate_max", 25, "Mbps", 25_000_000),
    ("keyframe_gap_s", 0.5, "s", 0.5),
    ("width_min", 720, "px", 720),
    ("audio_sample_rate_max", 48_000, "Hz", 48_000),
    ("loudness_target_lufs", -14, "LUFS", -14),
    ("loudness_tolerance_lu", 1, "LU", 1),
    ("true_peak_max_dbtp", -1, "dBTP", -1),
    ("cover_size_max", 8, "MB", 8_000_000),
    ("level_max", 4.2, None, 4.2),
]
WRONG_UNITS = [
    ("file_size_max", "kbps", "B, KB, MB, GB"),
    ("file_size_max", "mb", "B, KB, MB, GB"),
    ("file_size_max", "MB ", "B, KB, MB, GB"),
    ("video_bitrate_max", "MB", "bps, kbps, Mbps"),
    ("keyframe_gap_s", "ms", "s"),
    ("fps_range", "Hz", "fps"),
    ("loudness_target_lufs", "dBFS", "LUFS"),
    ("audio_sample_rates", "kHz", "Hz"),
    ("true_peak_max_dbtp", "dB", "dBTP"),
    ("loudness_tolerance_lu", "LUFS", "LU"),
    ("size", "mm", "px"),
]
UNIT_FOR_NO_UNIT_FIELD = [
    "moov_first",
    "level_max",
    "container_formats",
    "aspect_ratio_range",
    "video_profile",
]


class TestUnits:
    @pytest.mark.parametrize(("field", "value", "unit", "expected"), UNIT_CASES)
    def test_a_number_is_scaled_to_the_base_unit(
        self, field: str, value: float, unit: str | None, expected: float
    ) -> None:
        assert preset_of(make_row(field, value=value, unit=unit)).number(field) == expected

    def test_a_range_is_scaled_at_both_bounds(self) -> None:
        row = make_row("bitrate_range", value={"min": 192, "max": 30000}, unit="kbps")

        assert preset_of(row).range_of("bitrate_range") == Range(192_000, 30_000_000)

    def test_a_list_of_numbers_is_scaled_item_by_item(self) -> None:
        row = make_row("audio_sample_rates", value=[48, 44], unit="Hz")

        assert preset_of(row).numbers("audio_sample_rates") == (48, 44)

    def test_a_size_is_not_scaled(self) -> None:
        row = make_row("size_min", value={"width": 540, "height": 960}, unit="px")

        assert preset_of(row).size_of("size_min") == Size(540, 960)

    @pytest.mark.parametrize(("field", "unit", "allowed"), WRONG_UNITS)
    def test_a_unit_the_field_does_not_take(self, field: str, unit: str, allowed: str) -> None:
        with refuses(f"{row_id(field)}: unit '{unit}' is not one of {allowed}$"):
            preset_of(make_row(field, unit=unit))

    @pytest.mark.parametrize("field", UNIT_FOR_NO_UNIT_FIELD)
    def test_a_unit_on_a_field_without_units(self, field: str) -> None:
        with refuses(f"{row_id(field)}: unit must be null for this field, got 'px'$"):
            preset_of(make_row(field, unit="px"))


def _scalar(field: str, value: object, unit: str | None = None) -> object:
    return preset_of(make_row(field, value=value, unit=unit)).value(field)


class TestNumbers:
    @pytest.mark.parametrize("value", [0, 0.0, 1, 0.5, 1e300])
    def test_an_unsigned_number_from_zero_up(self, value: float) -> None:
        assert _scalar("file_size_max", value, "B") == value

    @pytest.mark.parametrize("value", [-14, -0.5, 0, 6])
    def test_a_signed_number_may_be_below_zero(self, value: float) -> None:
        assert _scalar("loudness_target_lufs", value, "LUFS") == value

    @pytest.mark.parametrize("value", [-1, -0.5, -1e-9])
    def test_an_unsigned_number_below_zero(self, value: float) -> None:
        with refuses(f"{row_id('file_size_max')}: value {value!r} is negative$"):
            _scalar("file_size_max", value, "B")

    @pytest.mark.parametrize(
        ("value", "shown"),
        [
            (True, "True"),
            (False, "False"),
            ("5", "'5'"),
            (None, "None"),
            ([5], "[5]"),
            ({"a": 1}, "{'a': 1}"),
        ],
    )
    def test_a_value_that_is_no_number(self, value: object, shown: str) -> None:
        with refuses(
            f"{row_id('file_size_max')}: value {re.escape(shown)} is not a finite number$"
        ):
            _scalar("file_size_max", value, "B")

    def test_an_integer_too_large_for_a_float_is_refused_in_the_text(self) -> None:
        with refuses(
            "the platform specs are not valid JSON: "
            + re.escape("100000000000... (401 characters) is not a finite JSON number")
            + "$"
        ):
            load(with_rows(make_row("file_size_max", value=10**400, unit="B")))

    @pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
    def test_a_number_that_is_not_finite_is_refused_in_the_text(self, value: float) -> None:
        with refuses("the platform specs are not valid JSON: .* is not a finite JSON number$"):
            load(with_rows(make_row("file_size_max", value=value, unit="B")))

    def test_a_number_too_large_once_scaled(self) -> None:
        with refuses(f"{row_id('file_size_max')}: value 1e\\+300 is too large$"):
            _scalar("file_size_max", 1e300, "GB")

    def test_the_largest_float_is_fine_in_the_base_unit(self) -> None:
        assert _scalar("file_size_max", 1.7976931348623157e308, "B") == 1.7976931348623157e308

    def test_a_count_must_be_whole(self) -> None:
        with refuses(f"{row_id('audio_channels')}: value\\[0\\] 1.5 must be a whole number$"):
            _scalar("audio_channels", [1.5])

    def test_a_whole_count_written_as_a_float_is_refused_too(self) -> None:
        with refuses(
            f"{row_id('audio_sample_rates')}: value\\[0\\] 48000.0 must be a whole number$"
        ):
            _scalar("audio_sample_rates", [48000.0], "Hz")

    @pytest.mark.parametrize(
        ("value", "message"), [(-1, "-1 is negative"), (True, "True is not a finite number")]
    )
    def test_a_count_is_checked_item_by_item(self, value: object, message: str) -> None:
        with refuses(f"{row_id('audio_channels')}: value\\[1\\] {message}$"):
            _scalar("audio_channels", [2, value])


RANGES = [
    ({"min": 23, "max": 60}, Range(23, 60)),
    ({"min": 3}, Range(3, None)),
    ({"max": 180}, Range(None, 180)),
    ({"above": 10, "below": 30}, Range(10, 30, True, True)),
    ({"min": 10, "below": 30}, Range(10, 30, False, True)),
    ({"above": 10, "max": 30}, Range(10, 30, True, False)),
    ({"min": 5, "max": 5}, Range(5, 5)),
    ({"min": 0.5, "max": 1200}, Range(0.5, 1200)),
]
EMPTY = "the range is empty: its lower bound is past its upper bound"
BAD_RANGES = [
    ({}, "value must be an object with some of min, above, max, below"),
    ([], "value must be an object with some of min, above, max, below"),
    (5, "value must be an object with some of min, above, max, below"),
    (None, "value must be an object with some of min, above, max, below"),
    ({"low": 1}, "value must be an object with some of min, above, max, below"),
    ({"min": 1, "low": 1}, "value must be an object with some of min, above, max, below"),
    ({"min": 1, "above": 0}, "value has both min and above"),
    ({"max": 5, "below": 6}, "value has both max and below"),
    ({"min": 9, "max": 1}, EMPTY),
    ({"above": 5, "max": 5}, EMPTY),
    ({"min": 5, "below": 5}, EMPTY),
    ({"above": 5, "below": 5}, EMPTY),
    ({"min": "1"}, "value.min '1' is not a finite number"),
    ({"max": True}, "value.max True is not a finite number"),
    ({"min": -1}, "value.min -1 is negative"),
]


class TestRanges:
    @pytest.mark.parametrize(("value", "expected"), RANGES)
    def test_each_form_of_a_range(self, value: dict[str, float], expected: Range) -> None:
        assert _scalar("duration_s", value, "s") == expected

    @pytest.mark.parametrize(("value", "message"), BAD_RANGES)
    def test_a_range_that_is_damaged(self, value: object, message: str) -> None:
        with refuses(f"{row_id('duration_s')}: {re.escape(message)}$"):
            _scalar("duration_s", value, "s")

    def test_a_signed_range_may_lie_below_zero(self) -> None:
        value = _scalar("loudness_ref_streaming_range_lufs", {"min": -20, "max": -16}, "LUFS")

        assert value == Range(-20, -16)

    def test_a_signed_range_with_the_bounds_swapped_is_empty(self) -> None:
        with refuses(f"{row_id('loudness_ref_streaming_range_lufs')}: {EMPTY}$"):
            _scalar("loudness_ref_streaming_range_lufs", {"min": -16, "max": -20}, "LUFS")

    def test_a_bound_too_large_once_scaled(self) -> None:
        with refuses(f"{row_id('bitrate_range')}: value.max 1e\\+303 is too large$"):
            _scalar("bitrate_range", {"max": 1e303}, "Mbps")


RATIOS = [
    ({"min": "9:16", "max": "16:9"}, Range(9 / 16, 16 / 9)),
    ({"min": "1.91:1"}, Range(1.91, None)),
    ({"max": "0.01:1"}, Range(None, 0.01)),
    ({"min": "9:16", "max": "9:16"}, Range(9 / 16, 9 / 16)),
    ({"min": "1:2.39", "max": "2.39:1"}, Range(1 / 2.39, 2.39)),
]
BAD_RATIOS = [
    "9/16",
    "9 : 16",
    " 9:16",
    "9:16 ",
    "9:16:1",
    ":",
    "9:",
    ":16",
    "a:b",
    "-1:2",
    "1e3:1",
    "9.:16",
    "9:16.",
    ".5:1",
    "",
    1.5,
    None,
    True,
]


class TestRatioRanges:
    @pytest.mark.parametrize(("value", "expected"), RATIOS)
    def test_each_form_of_a_ratio_range(self, value: dict[str, str], expected: Range) -> None:
        assert _scalar("aspect_ratio_range", value) == expected

    @pytest.mark.parametrize("ratio", BAD_RATIOS)
    def test_a_ratio_that_is_not_w_colon_h(self, ratio: object) -> None:
        shown = re.escape(repr(ratio))

        with refuses(
            f"{row_id('aspect_ratio_range')}: value.min {shown} must be a ratio written W:H$"
        ):
            _scalar("aspect_ratio_range", {"min": ratio})

    @pytest.mark.parametrize("ratio", ["9:0", "0:16", "0:0", "0.0:1"])
    def test_a_ratio_needs_two_positive_sides(self, ratio: str) -> None:
        with refuses(
            f"{row_id('aspect_ratio_range')}: value.max '{ratio}' must have two positive sides$"
        ):
            _scalar("aspect_ratio_range", {"max": ratio})

    def test_the_bounds_must_be_in_order(self) -> None:
        with refuses(f"{row_id('aspect_ratio_range')}: {EMPTY}$"):
            _scalar("aspect_ratio_range", {"min": "16:9", "max": "9:16"})

    @pytest.mark.parametrize(
        "value", [{}, [], 5, None, {"above": "9:16"}, {"min": "9:16", "x": "1:1"}]
    )
    def test_a_ratio_range_needs_min_or_max(self, value: object) -> None:
        with refuses(
            f"{row_id('aspect_ratio_range')}: value must be an object with some of min, max$"
        ):
            _scalar("aspect_ratio_range", value)


class TestSizes:
    def test_a_size_in_whole_pixels(self) -> None:
        assert _scalar("size_min", {"width": 540, "height": 960}, "px") == Size(540, 960)

    def test_a_size_is_a_named_pair(self) -> None:
        size = Size(1080, 1920)

        assert (size.width, size.height) == (1080, 1920)
        assert tuple(size) == (1080, 1920)

    @pytest.mark.parametrize(
        "value",
        [
            {},
            {"width": 1},
            {"height": 1},
            {"width": 1, "height": 2, "depth": 3},
            [],
            [1, 2],
            5,
            None,
        ],
    )
    def test_a_size_needs_width_and_height_only(self, value: object) -> None:
        with refuses(f"{row_id('size_min')}: value must be an object with width and height$"):
            _scalar("size_min", value, "px")

    @pytest.mark.parametrize(
        "value",
        [
            {"width": 1080.0, "height": 1920},
            {"width": 1080, "height": 1920.5},
            {"width": True, "height": 1920},
            {"width": "1080", "height": 1920},
            {"width": None, "height": 1920},
        ],
    )
    def test_a_size_in_anything_but_whole_numbers(self, value: dict[str, object]) -> None:
        shown = re.escape(repr(value))

        with refuses(f"{row_id('size_min')}: width and height must be whole numbers, got {shown}$"):
            _scalar("size_min", value, "px")

    @pytest.mark.parametrize(
        "value",
        [
            {"width": 0, "height": 1920},
            {"width": 1080, "height": 0},
            {"width": -1, "height": 1920},
            {"width": 1080, "height": -5},
        ],
    )
    def test_a_size_needs_at_least_one_pixel_each_way(self, value: dict[str, int]) -> None:
        shown = re.escape(repr(value))

        with refuses(f"{row_id('size_min')}: width and height must be at least 1, got {shown}$"):
            _scalar("size_min", value, "px")

    def test_one_pixel_is_enough(self) -> None:
        assert _scalar("size_min", {"width": 1, "height": 1}, "px") == Size(1, 1)


class TestTexts:
    @pytest.mark.parametrize("value", [[], "h264", None, {"a": 1}, 5])
    def test_a_list_of_texts_needs_a_non_empty_list(self, value: object) -> None:
        with refuses(f"{row_id('video_codecs')}: value must be a non-empty list$"):
            _scalar("video_codecs", value)

    def test_the_order_of_the_file_is_kept(self) -> None:
        assert _scalar("video_codecs", ["vp9", "h264", "av1"]) == ("vp9", "h264", "av1")

    def test_texts_that_differ_only_by_case_are_two_texts(self) -> None:
        assert _scalar("video_codecs", ["H264", "h264"]) == ("H264", "h264")

    def test_a_text_listed_twice(self) -> None:
        with refuses(f"{row_id('video_codecs')}: value lists an item twice$"):
            _scalar("video_codecs", ["h264", "hevc", "h264"])

    @pytest.mark.parametrize(
        ("item", "message"),
        [
            ("", "is empty"),
            (" h264", "must be one trimmed line of printable characters"),
            ("h264\n", "must be one trimmed line of printable characters"),
            ("a" * 81, "is 81 characters, the limit is 80"),
            ("h" + chr(0xE9), "must be ASCII"),
            ("h`264`", "must not contain a backtick"),
            (5, "must be a string, got 5"),
            (None, "must be a string, got None"),
        ],
    )
    def test_each_text_is_checked_with_its_position(self, item: object, message: str) -> None:
        with refuses(f"{row_id('video_codecs')}: value\\[1\\] {message}$"):
            _scalar("video_codecs", ["h264", item])

    def test_a_text_of_80_characters_is_fine(self) -> None:
        assert _scalar("video_profile", "a" * 80) == "a" * 80

    @pytest.mark.parametrize(
        ("value", "message"),
        [
            ("", "value is empty"),
            (" x", "value must be one trimmed line of printable characters"),
            ("a" * 81, "value is 81 characters, the limit is 80"),
            ("caf" + chr(0xE9), "value must be ASCII"),
            ("`high`", "value must not contain a backtick"),
            (5, "value must be a string, got 5"),
            (None, "value must be a string, got None"),
            (["a"], "value must be a string, got ['a']"),
        ],
    )
    def test_a_single_text(self, value: object, message: str) -> None:
        with refuses(f"{row_id('video_profile')}: {re.escape(message)}$"):
            _scalar("video_profile", value)

    def test_a_list_of_numbers_needs_a_non_empty_list(self) -> None:
        with refuses(f"{row_id('audio_channels')}: value must be a non-empty list$"):
            _scalar("audio_channels", [])

    def test_a_number_listed_twice(self) -> None:
        with refuses(f"{row_id('audio_channels')}: value lists a number twice$"):
            _scalar("audio_channels", [2, 1, 2])

    def test_a_number_in_a_list_that_is_no_number(self) -> None:
        with refuses(f"{row_id('audio_channels')}: value\\[0\\] '2' is not a finite number$"):
            _scalar("audio_channels", ["2"])


class TestBools:
    @pytest.mark.parametrize("value", [True, False])
    def test_true_and_false(self, value: bool) -> None:
        assert _scalar("moov_first", value) is value

    @pytest.mark.parametrize(
        ("value", "shown"), [(1, "1"), (0, "0"), ("true", "'true'"), (None, "None"), ([], "[]")]
    )
    def test_anything_else(self, value: object, shown: str) -> None:
        with refuses(
            f"{row_id('moov_first')}: value must be true or false, got {re.escape(shown)}$"
        ):
            _scalar("moov_first", value)


STATED = [
    ("moov_first", True, None, "yes"),
    ("moov_first", False, None, "no"),
    ("file_size_max", 300, "MB", "300 MB"),
    ("file_size_max", 300.0, "MB", "300 MB"),
    ("file_size_max", 1234567, "B", "1234567 B"),
    ("file_size_max", 0.1234567891, "MB", "0.1234567891 MB"),
    ("level_max", 4.2, None, "4.2"),
    ("loudness_target_lufs", -14, "LUFS", "-14 LUFS"),
    ("keyframe_gap_s", 0.5, "s", "0.5 s"),
    ("video_profile", "high", None, "high"),
    ("container_formats", ["mov", "mp4"], None, "mov, mp4"),
    ("audio_sample_rates", [48000, 96000], "Hz", "48000, 96000 Hz"),
    ("fps_range", {"min": 23, "max": 60}, "fps", "23 to 60 fps"),
    ("duration_s", {"max": 180}, "s", "<=180 s"),
    ("duration_s", {"min": 3}, "s", ">=3 s"),
    ("fps_range", {"above": 10, "below": 30}, "fps", ">10 and <30 fps"),
    ("fps_range", {"min": 10, "below": 30}, "fps", ">=10 and <30 fps"),
    ("loudness_ref_streaming_range_lufs", {"min": -20, "max": -16}, "LUFS", "-20 to -16 LUFS"),
    ("size", {"width": 1080, "height": 1920}, "px", "1080x1920 px"),
    ("aspect_ratio_range", {"min": "9:16", "max": "1.91:1"}, None, "9:16 to 1.91:1"),
    ("aspect_ratio_range", {"min": "9:16"}, None, "from 9:16"),
    ("aspect_ratio_range", {"max": "1:1"}, None, "up to 1:1"),
]


class TestStatedForm:
    @pytest.mark.parametrize(("field", "value", "unit", "stated"), STATED)
    def test_the_value_as_a_person_writes_it(
        self, field: str, value: object, unit: str | None, stated: str
    ) -> None:
        assert row_of(field, value=value, unit=unit).stated == stated

    def test_the_stated_form_is_not_rescaled(self) -> None:
        assert row_of("file_size_max", value=4, unit="GB").stated == "4 GB"
