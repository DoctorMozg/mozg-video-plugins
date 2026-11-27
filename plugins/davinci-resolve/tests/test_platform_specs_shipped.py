"""Platform specs: what the shipped data file says and how its parts hold together."""

from __future__ import annotations

import json
from datetime import date, timedelta
from urllib.parse import urlsplit

import pytest
from dvrkit.platform_specs import (
    DEFAULT_PATH,
    PLATFORMS,
    SCHEMA_VERSION,
    PlatformPreset,
    PlatformSpecs,
)
from dvrkit.spec_fields import FIELDS, ColourTagSpec, FieldValue, Range, Size
from dvrkit.spec_rows import Row

VERIFIED_ON = date(2026, 10, 19)
REPORT_SOURCES = ["S1", "S20", "S21", "S28"]
# Vendor and standards pages, plus the three secondary pages that carry low confidence.
VENDOR_HOSTS = {
    "developers.facebook.com",
    "developers.tiktok.com",
    "docs.x.com",
    "engineering.fb.com",
    "help.instagram.com",
    "help.x.com",
    "ads.tiktok.com",
    "aes.org",
    "support.google.com",
    "tech.ebu.ch",
    "www.facebook.com",
    "www.linkedin.com",
}
SECONDARY_HOSTS = {"adchecklab.com", "en.wikipedia.org", "www.izotope.com"}
# Where the master recipe departs from a platform limit on purpose; each has a recipe note.
EXPECTED_MISFITS = {
    "instagram_reels": {"keyframe_gap_s"},
    "facebook_reels": set(),
    "tiktok": set(),
    "youtube_shorts": {"keyframe_gap_s"},
    "x": set(),
    "linkedin": {"fps_range"},
}
CHECKED_AGAINST_PLATFORMS = (
    "container_formats",
    "moov_first",
    "edit_lists_allowed",
    "video_codecs",
    "video_profile",
    "level_max",
    "pix_fmt",
    "chroma_subsampling",
    "scan_type",
    "pixel_aspect_ratio",
    "frame_rate_mode",
    "closed_gop",
    "keyframe_gap_s",
    "fps_range",
    "size",
    "aspect_ratio_range",
    "audio_codecs",
    "audio_profile",
    "audio_sample_rates",
    "audio_channels",
    "audio_bitrate_min",
    "color_range",
    "color_primaries",
    "color_matrix",
    "color_transfer",
)


@pytest.fixture(scope="module")
def specs() -> PlatformSpecs:
    return PlatformSpecs.load()


def report_rows(specs: PlatformSpecs) -> tuple[Row, ...]:
    """Rows kept from desk research because their page could not be read again."""
    return tuple(row for row in specs.rows() if row.evidence == "report")


def fits(field: str, wanted: FieldValue, limit: FieldValue) -> bool:
    """Whether a master value satisfies the merged limit a platform states for the field."""
    merge = FIELDS[field].merge
    if isinstance(wanted, Range) and isinstance(limit, Range):
        return wanted.low is not None and limit.contains(wanted.low)
    if isinstance(wanted, bool) and isinstance(limit, bool):
        return (wanted or not limit) if merge == "any" else (not wanted or limit)
    if isinstance(wanted, float) and isinstance(limit, float) and merge in ("lowest", "highest"):
        return wanted <= limit if merge == "lowest" else wanted >= limit
    if isinstance(wanted, tuple) and isinstance(limit, tuple) and not isinstance(wanted, Size):
        allowed: set[object] = set(limit)
        return set[object](wanted) <= allowed
    return wanted == limit


def misfits(delivery: PlatformPreset, platform: PlatformPreset) -> set[str]:
    return {
        field
        for field in CHECKED_AGAINST_PLATFORMS
        if (wanted := delivery.value(field)) is not None
        and (limit := platform.value(field)) is not None
        and not fits(field, wanted, limit)
    }


def stated_fields(specs: PlatformSpecs) -> set[str]:
    presets = [specs.delivery, *(specs.platform(name) for name in PLATFORMS)]
    return {field for preset in presets for field in preset.fields()}


def natural_key(source_id: str) -> tuple[int, str]:
    return int(source_id[1:].rstrip("abcdefghijklmnopqrstuvwxyz")), source_id


class TestShippedFile:
    def test_the_default_path_is_the_data_file_next_to_the_other_data(self) -> None:
        assert DEFAULT_PATH.is_absolute()
        assert DEFAULT_PATH.name == "platform-specs.json"
        assert DEFAULT_PATH.parent.name == "data"
        assert DEFAULT_PATH.is_file()

    def test_loading_by_path_gives_the_same_rows_as_loading_the_default(
        self, specs: PlatformSpecs
    ) -> None:
        assert PlatformSpecs.load(DEFAULT_PATH).rows() == specs.rows()

    def test_the_text_is_what_the_json_formatter_of_the_repo_writes(self) -> None:
        text = DEFAULT_PATH.read_text(encoding="utf-8")

        assert text == json.dumps(json.loads(text), indent=2) + "\n"

    def test_the_text_is_ascii(self) -> None:
        assert DEFAULT_PATH.read_text(encoding="utf-8").isascii()

    def test_the_header(self, specs: PlatformSpecs) -> None:
        header = json.loads(DEFAULT_PATH.read_text(encoding="utf-8"))

        assert header["schema_version"] == SCHEMA_VERSION
        assert (specs.verified_on, specs.max_age_days) == (VERIFIED_ON, 90)

    def test_the_six_platforms_come_in_the_documented_order(self, specs: PlatformSpecs) -> None:
        assert specs.platform_names() == PLATFORMS
        assert PLATFORMS == (
            "instagram_reels",
            "facebook_reels",
            "tiktok",
            "youtube_shorts",
            "x",
            "linkedin",
        )

    @pytest.mark.parametrize("platform", PLATFORMS)
    def test_each_platform_states_some_fields_and_leaves_gaps(
        self, specs: PlatformSpecs, platform: str
    ) -> None:
        preset = specs.platform(platform)

        assert 10 <= len(preset.fields()) < len(FIELDS)

    def test_the_gaps_stay_visible(self, specs: PlatformSpecs) -> None:
        gate_fields = [field for rule in specs.qa_gate() for field in rule.fields]

        assert "color_range" in specs.platform("instagram_reels").absent(gate_fields)
        assert "color_range" not in specs.platform("youtube_shorts").absent(gate_fields)


class TestProvenance:
    def test_every_page_row_was_read_on_the_day_of_verification(self, specs: PlatformSpecs) -> None:
        page_days = {row.fetched_on for row in specs.rows() if row.evidence == "page"}

        assert page_days == {VERIFIED_ON}

    def test_every_report_row_is_from_the_day_before(self, specs: PlatformSpecs) -> None:
        report_days = {row.fetched_on for row in report_rows(specs)}

        assert report_days == {VERIFIED_ON - timedelta(days=1)}

    def test_four_pages_could_not_be_read_again(self, specs: PlatformSpecs) -> None:
        sources = [source.source_id for source in specs.sources() if source.evidence == "report"]

        assert sources == REPORT_SOURCES
        assert sorted({row.source_id for row in report_rows(specs)}) == REPORT_SOURCES

    def test_a_report_row_says_what_could_not_be_checked(self, specs: PlatformSpecs) -> None:
        quotes = [row.quote for row in report_rows(specs)]

        assert all(quote.startswith("Not re-checked") for quote in quotes)

    def test_a_page_row_quotes_the_page(self, specs: PlatformSpecs) -> None:
        page_quotes = [row.quote for row in specs.rows() if row.evidence == "page"]

        assert not any(quote.startswith("Not re-checked") for quote in page_quotes)

    def test_the_sources_are_in_source_order_and_count_every_row(
        self, specs: PlatformSpecs
    ) -> None:
        sources = specs.sources()
        ids = [source.source_id for source in sources]

        assert ids == sorted(ids, key=natural_key)
        assert sum(source.rows for source in sources) == len(specs.rows())

    def test_the_sources_are_the_pages_of_the_vendors_and_the_standards_bodies(
        self, specs: PlatformSpecs
    ) -> None:
        hosts = {urlsplit(source.url).hostname for source in specs.sources()}

        assert hosts == VENDOR_HOSTS | SECONDARY_HOSTS

    def test_source_urls_carry_no_query_and_no_fragment(self, specs: PlatformSpecs) -> None:
        parts = [urlsplit(source.url) for source in specs.sources()]

        assert [(part.query, part.fragment) for part in parts] == [("", "")] * len(parts)

    def test_a_secondary_source_never_gives_high_confidence(self, specs: PlatformSpecs) -> None:
        secondary = [
            row.confidence
            for row in specs.rows()
            if urlsplit(row.source_url).hostname in SECONDARY_HOSTS
        ]

        assert set(secondary) == {"l"}

    def test_every_row_has_a_quote_that_is_not_a_placeholder(self, specs: PlatformSpecs) -> None:
        assert min(len(row.quote) for row in specs.rows()) >= 15

    def test_no_row_is_without_a_url_and_a_quote(self, specs: PlatformSpecs) -> None:
        bare = [
            row.id
            for row in specs.rows()
            if not row.source_url.startswith("https://") or not row.quote.strip()
        ]

        assert bare == []


class TestStaleness:
    def test_nothing_is_stale_on_the_day_of_verification(self, specs: PlatformSpecs) -> None:
        assert specs.stale_rows(VERIFIED_ON) == ()

    def test_on_the_90th_day_only_the_report_rows_are_stale(self, specs: PlatformSpecs) -> None:
        stale = specs.stale_rows(VERIFIED_ON + timedelta(days=90))

        assert stale == report_rows(specs)

    def test_on_the_91st_day_every_row_is_stale(self, specs: PlatformSpecs) -> None:
        stale = specs.stale_rows(VERIFIED_ON + timedelta(days=91))

        assert stale == specs.rows()


MERGED_FACTS = [
    ("instagram_reels", "container_formats", ("mov", "mp4")),
    ("instagram_reels", "video_codecs", ("h264",)),
    ("instagram_reels", "fps_range", Range(30, 60)),
    ("instagram_reels", "aspect_range", Range(9 / 16, 1.91)),
    ("instagram_reels", "keyframe_gap_s", 0.5),
    ("instagram_reels", "audio_sample_rates", (48000, 96000)),
    ("instagram_reels", "audio_channels", (2,)),
    ("instagram_reels", "audio_bitrate_floor", 128_000),
    ("facebook_reels", "video_codecs", ("h264", "hevc", "vp9", "av1")),
    ("facebook_reels", "fps_range", Range(24, 60)),
    ("facebook_reels", "closed_gop", True),
    ("facebook_reels", "aspect_range", Range(9 / 16, 16 / 9)),
    ("facebook_reels", "audio_sample_rates", (48000,)),
    ("tiktok", "container_formats", ("mp4", "mov")),
    ("tiktok", "video_codecs", ("h264", "hevc", "vp8", "vp9")),
    ("tiktok", "fps_range", Range(23, 60)),
    ("tiktok", "min_size", Size(540, 960)),
    ("tiktok", "max_size", Size(4096, 4096)),
    ("tiktok", "duration_range", Range(None, 180)),
    ("tiktok", "byte_cap", 500_000_000),
    ("youtube_shorts", "container_formats", ("mp4",)),
    ("youtube_shorts", "aspect_range", Range(None, 1.0)),
    ("youtube_shorts", "duration_range", Range(None, 180)),
    ("youtube_shorts", "audio_channels", (2, 6)),
    ("youtube_shorts", "keyframe_gap_s", 0.5),
    ("youtube_shorts", "colour_tags", ColourTagSpec("tv", "bt709", "bt709", "bt709")),
    ("x", "fps_range", Range(None, 40)),
    ("x", "max_size", Size(1280, 1024)),
    ("x", "aspect_range", Range(1 / 2.39, 2.39)),
    ("x", "audio_channels", (1, 2)),
    ("linkedin", "container_formats", ("mp4",)),
    ("linkedin", "video_codecs", ("h264", "vp8")),
    ("linkedin", "fps_range", Range(10, 30, high_open=True)),
    ("linkedin", "aspect_range", Range(5 / 12, 2.4)),
]


class TestMergedPlatforms:
    @pytest.mark.parametrize(("platform", "accessor", "expected"), MERGED_FACTS)
    def test_the_strictest_reading_of_the_rows(
        self, specs: PlatformSpecs, platform: str, accessor: str, expected: object
    ) -> None:
        assert getattr(specs.platform(platform), accessor)() == expected

    def test_the_rows_behind_a_merged_value_stay_readable(self, specs: PlatformSpecs) -> None:
        readings = specs.platform("x").readings("fps_range")

        assert [(row.source_id, row.stated) for row in readings] == [
            ("S21", "<=40 fps"),
            ("S22", "<=60 fps"),
        ]

    def test_a_field_nobody_states_is_absent_not_guessed(self, specs: PlatformSpecs) -> None:
        assert specs.platform("tiktok").loudness_target() is None
        assert specs.platform("linkedin").colour_tags() is None


class TestWarnOnlyRows:
    def test_two_rows_only_warn_a_low_confidence_box_and_a_high_confidence_wording(
        self, specs: PlatformSpecs
    ) -> None:
        found = {row.id: row.confidence for row in specs.rows() if row.warn_only}

        assert found == {"x.size_max[S22]": "l", "linkedin.fps_range[S23]": "h"}

    def test_each_says_in_its_note_that_a_checker_should_warn_only(
        self, specs: PlatformSpecs
    ) -> None:
        notes = [row.note or "" for row in specs.rows() if row.warn_only]

        assert all("a checker should warn only" in note for note in notes)


class TestMasterRecipe:
    @pytest.mark.parametrize(
        ("accessor", "expected"),
        [
            ("container_formats", ("mp4",)),
            ("moov_first", True),
            ("edit_lists_allowed", False),
            ("video_codecs", ("h264",)),
            ("level_cap", 4.2),
            ("fps_range", Range(30, 30)),
            ("exact_size", Size(1080, 1920)),
            ("aspect_range", Range(9 / 16, 9 / 16)),
            ("closed_gop", True),
            ("keyframe_gap_s", 2.0),
            ("colour_tags", ColourTagSpec("tv", "bt709", "bt709", "bt709")),
            ("audio_codecs", ("aac",)),
            ("audio_sample_rates", (48000,)),
            ("audio_channels", (2,)),
            ("audio_bitrate_floor", 128_000),
            ("loudness_target", -14.0),
            ("loudness_tolerance", 1.0),
            ("true_peak_cap", -1.0),
        ],
    )
    def test_the_recipe_the_deliver_tool_builds(
        self, specs: PlatformSpecs, accessor: str, expected: object
    ) -> None:
        assert getattr(specs.delivery, accessor)() == expected

    @pytest.mark.parametrize(
        ("field", "expected"),
        [
            ("video_profile", "high"),
            ("pix_fmt", "yuv420p"),
            ("chroma_subsampling", "4:2:0"),
            ("scan_type", "progressive"),
            ("pixel_aspect_ratio", "1:1"),
            ("frame_rate_mode", "constant"),
            ("audio_profile", "lc"),
        ],
    )
    def test_the_recipe_texts_as_ffprobe_prints_them_in_lower_case(
        self, specs: PlatformSpecs, field: str, expected: str
    ) -> None:
        assert specs.delivery.text(field) == expected

    def test_the_loudness_target_is_a_convention_and_says_so(self, specs: PlatformSpecs) -> None:
        (reading,) = specs.delivery.readings("loudness_target_lufs")

        assert reading.confidence == "l"
        assert "convention" in (reading.note or "")

    @pytest.mark.parametrize("platform", PLATFORMS)
    def test_the_recipe_fits_the_platform_except_where_it_says_otherwise(
        self, specs: PlatformSpecs, platform: str
    ) -> None:
        found = misfits(specs.delivery, specs.platform(platform))

        assert found == EXPECTED_MISFITS[platform]

    @pytest.mark.parametrize(
        "field", sorted({field for fields in EXPECTED_MISFITS.values() for field in fields})
    )
    def test_each_departure_from_a_platform_is_a_noted_recipe_choice(
        self, specs: PlatformSpecs, field: str
    ) -> None:
        notes = [row.note or "" for row in specs.delivery.readings(field)]

        assert all(note.startswith("Recipe choice:") for note in notes)


ZONE_FACTS = [
    ("meta_reels_ads", ("instagram_reels", "facebook_reels"), (269, 672, 65, 65, 768, None), "h"),
    ("tiktok_ads_third_party", ("tiktok",), (240, 660, 120, 120, None, 300), "l"),
    ("youtube_shorts_ads", ("youtube_shorts",), (288, 672, 48, 192, None, None), "h"),
]


class TestShippedZones:
    def test_the_zones_are_listed_by_name(self, specs: PlatformSpecs) -> None:
        assert list(specs.zones) == [name for name, *_ in ZONE_FACTS]

    @pytest.mark.parametrize(("name", "applies_to", "margins", "confidence"), ZONE_FACTS)
    def test_the_margins_of_each_zone(
        self,
        specs: PlatformSpecs,
        name: str,
        applies_to: tuple[str, ...],
        margins: tuple[int | None, ...],
        confidence: str,
    ) -> None:
        zone = specs.zones[name]

        assert zone.applies_to == applies_to
        assert (
            zone.top,
            zone.bottom,
            zone.left,
            zone.right,
            zone.bottom_with_disclaimer,
            zone.right_below_y840,
        ) == margins
        assert zone.confidence == confidence

    @pytest.mark.parametrize(
        ("platform", "zone"),
        [
            ("instagram_reels", "meta_reels_ads"),
            ("facebook_reels", "meta_reels_ads"),
            ("tiktok", "tiktok_ads_third_party"),
            ("youtube_shorts", "youtube_shorts_ads"),
        ],
    )
    def test_the_zone_that_covers_each_platform(
        self, specs: PlatformSpecs, platform: str, zone: str
    ) -> None:
        assert specs.safe_zone_for(platform) == specs.zones[zone]

    @pytest.mark.parametrize("platform", ["x", "linkedin"])
    def test_a_platform_without_a_published_zone_has_none(
        self, specs: PlatformSpecs, platform: str
    ) -> None:
        assert specs.safe_zone_for(platform) is None

    def test_the_universal_zone_clears_every_zone(self, specs: PlatformSpecs) -> None:
        universal = specs.universal_safe_zone()

        assert (universal.top, universal.bottom, universal.left, universal.right) == (
            288,
            672,
            120,
            300,
        )
        assert universal.confidence == "l"

    def test_the_universal_zone_leaves_room_for_the_picture(self, specs: PlatformSpecs) -> None:
        universal = specs.universal_safe_zone()

        assert 1080 - universal.left - universal.right > 0
        assert 1920 - universal.top - universal.bottom > 0

    def test_every_zone_row_cites_a_page_that_names_the_zone(self, specs: PlatformSpecs) -> None:
        zone_sources = {
            (zone.name, row.source_id) for zone in specs.zones.values() for row in zone.rows
        }

        assert zone_sources == {
            ("meta_reels_ads", "S4"),
            ("meta_reels_ads", "S5"),
            ("tiktok_ads_third_party", "S14"),
            ("youtube_shorts_ads", "S20"),
        }


GATE_FACTS = {
    "container": ("container_formats", "moov_first", "edit_lists_allowed", "extra_tracks_allowed"),
    "video": (
        "video_codecs",
        "video_profile",
        "pix_fmt",
        "scan_type",
        "pixel_aspect_ratio",
        "frame_rate_mode",
        "level_max",
        "fps_range",
        "size",
        "size_min",
        "size_max",
        "aspect_ratio_range",
    ),
    "gop": ("closed_gop", "keyframe_gap_s"),
    "color": ("color_range", "color_primaries", "color_matrix", "color_transfer"),
    "audio": (
        "audio_codecs",
        "audio_profile",
        "audio_sample_rates",
        "audio_channels",
        "audio_bitrate_min",
    ),
    "decode": (),
    "loudness": ("loudness_target_lufs", "loudness_tolerance_lu", "true_peak_max_dbtp"),
    "size": ("file_size_max", "file_size_min", "duration_s"),
}


class TestShippedGate:
    def test_all_eight_rules_are_there(self, specs: PlatformSpecs) -> None:
        assert [rule.id for rule in specs.qa_gate()] == [
            "container",
            "video",
            "gop",
            "color",
            "audio",
            "decode",
            "loudness",
            "size",
        ]

    @pytest.mark.parametrize(("gate_id", "fields"), list(GATE_FACTS.items()))
    def test_the_fields_a_rule_checks(
        self, specs: PlatformSpecs, gate_id: str, fields: tuple[str, ...]
    ) -> None:
        rule = next(rule for rule in specs.qa_gate() if rule.id == gate_id)

        assert rule.fields == fields

    def test_every_rule_is_one_short_line_of_ascii(self, specs: PlatformSpecs) -> None:
        rules = [rule.rule for rule in specs.qa_gate()]

        assert all(text.isascii() and 20 <= len(text) <= 240 for text in rules)

    def test_every_gated_field_is_stated_by_the_master_or_by_some_platform(
        self, specs: PlatformSpecs
    ) -> None:
        gated = {field for rule in specs.qa_gate() for field in rule.fields}

        assert gated - stated_fields(specs) == set()
