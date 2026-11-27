"""Platform specs: reading the file and its rows, dates, report rows and sources."""

from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from dvrkit.errors import ResolveError
from dvrkit.platform_specs import DEFAULT_PATH, PLATFORMS, PlatformSpecs
from dvrkit.spec_reading import PlatformSpecsError
from dvrkit.spec_rows import Source
from platform_docs import (
    KNOWN,
    VERIFIED_ON,
    load,
    make_doc,
    make_row,
    make_zone,
    refuses,
    row_id,
    row_of,
    specs_with,
    text_of,
    with_delivery,
    with_rows,
    with_zones,
    without,
)

VERIFIED = date.fromisoformat(VERIFIED_ON)
FPS = row_id("fps_range")
TRIM = "must be one trimmed line of printable characters"
DOC_ROWS = 17  # six platforms with two rows each, one delivery row, four zone rows


def on_day(offset: int) -> date:
    return VERIFIED + timedelta(days=offset)


class TestLoad:
    def test_reads_a_valid_document(self) -> None:
        specs = load(make_doc())

        assert (specs.verified_on, specs.max_age_days) == (VERIFIED, 90)
        assert specs.platform_names() == PLATFORMS
        assert (specs.delivery.name, tuple(specs.zones)) == ("delivery", ("zone_one",))
        assert len(specs.rows()) == DOC_ROWS

    def test_reads_a_file(self, tmp_path: Path) -> None:
        path = tmp_path / "specs.json"
        path.write_text(text_of(make_doc()), encoding="utf-8")

        assert PlatformSpecs.load(path).max_age_days == 90

    def test_a_missing_file_names_the_path(self, tmp_path: Path) -> None:
        with refuses(r"cannot read the platform specs .*nothing\.json"):
            PlatformSpecs.load(tmp_path / "nothing.json")

    def test_a_directory_is_no_file(self, tmp_path: Path) -> None:
        with refuses("cannot read the platform specs"):
            PlatformSpecs.load(tmp_path)

    def test_a_file_that_is_not_utf8(self, tmp_path: Path) -> None:
        path = tmp_path / "specs.json"
        path.write_bytes(b"\xff\xfe{}")

        with refuses("cannot read the platform specs"):
            PlatformSpecs.load(path)

    def test_a_path_must_be_a_path_object(self) -> None:
        with pytest.raises(ValueError, match=r"path must be a Path, got 'specs\.json'"):
            PlatformSpecs.load("specs.json")  # type: ignore[arg-type]

    @pytest.mark.parametrize("text", [b"{}", None, 5])
    def test_the_text_must_be_a_string(self, text: object) -> None:
        with pytest.raises(ValueError, match="text must be a str, got "):
            PlatformSpecs.from_text(text)  # type: ignore[arg-type]

    def test_the_error_is_a_resolve_error(self) -> None:
        assert issubclass(PlatformSpecsError, ResolveError)

    def test_logs_what_was_read(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.INFO, logger="dvrkit.platform_specs"):
            load(make_doc())

        assert "6 platforms, 1 zones, 17 rows, verified 2026-10-19" in caplog.text

    def test_the_default_path_is_the_shipped_file(self) -> None:
        assert (DEFAULT_PATH.parent.name, DEFAULT_PATH.name) == ("data", "platform-specs.json")


class TestJsonText:
    NOT_JSON = "the platform specs are not valid JSON: "

    @pytest.mark.parametrize("text", ["", "   ", "not json", "{", "[1, 2", "{'a': 1}"])
    def test_text_that_is_not_json(self, text: str) -> None:
        with refuses(self.NOT_JSON):
            PlatformSpecs.from_text(text)

    def test_a_repeated_key_is_refused(self) -> None:
        text = text_of(make_doc()).replace(
            '"max_age_days": 90', '"max_age_days": 90, "max_age_days": 3'
        )

        with refuses(self.NOT_JSON + "the key 'max_age_days' appears twice"):
            PlatformSpecs.from_text(text)

    def test_a_repeated_key_inside_a_row_is_refused(self) -> None:
        text = text_of(make_doc()).replace(
            '"confidence": "h"', '"confidence": "h", "confidence": "l"', 1
        )

        with refuses(self.NOT_JSON + "the key 'confidence' appears twice"):
            PlatformSpecs.from_text(text)

    @pytest.mark.parametrize("literal", ["NaN", "Infinity", "-Infinity", "1e999"])
    def test_a_number_that_is_not_finite_is_refused(self, literal: str) -> None:
        text = text_of(make_doc()).replace('"max_age_days": 90', f'"max_age_days": {literal}')

        with refuses(self.NOT_JSON + f"{literal} is not a finite JSON number"):
            PlatformSpecs.from_text(text)

    def test_nesting_too_deep_to_read(self) -> None:
        with refuses(self.NOT_JSON + "the text is nested too deeply"):
            PlatformSpecs.from_text("[" * 200_000)

    @pytest.mark.parametrize("text", ["[]", "null", '"text"', "5", "true"])
    def test_the_top_level_must_be_an_object(self, text: str) -> None:
        with refuses("specs: must be an object"):
            PlatformSpecs.from_text(text)


class TestTopLevel:
    @pytest.mark.parametrize(
        "key",
        [
            "schema_version",
            "verified_on",
            "max_age_days",
            "platforms",
            "delivery",
            "safe_zones",
            "qa_gate",
        ],
    )
    def test_a_missing_key(self, key: str) -> None:
        with refuses(rf"specs: keys differ from the schema: missing \['{key}'\], unexpected \[\]"):
            load(without(make_doc(), key))

    def test_an_unexpected_key(self) -> None:
        with refuses(r"specs: .*unexpected \['extra'\]"):
            load(make_doc(extra=1))

    @pytest.mark.parametrize("version", [0, 2, "1", 1.0, 1.5, True, None, [1]])
    def test_other_schema_versions_are_refused(self, version: object) -> None:
        with refuses("schema_version: .* is not supported, expected 1$"):
            load(make_doc(schema_version=version))

    @pytest.mark.parametrize(
        ("value", "message"),
        [
            ("", "must be a date written YYYY-MM-DD, got ''"),
            ("2026-10", "must be a date written YYYY-MM-DD, got '2026-10'"),
            ("19.10.2026", "must be a date written YYYY-MM-DD, got '19.10.2026'"),
            ("2026-1-9", "must be a date written YYYY-MM-DD, got '2026-1-9'"),
            (" 2026-10-19", "must be a date written YYYY-MM-DD, got ' 2026-10-19'"),
            ("2026-10-19T00:00", "must be a date written YYYY-MM-DD, got '2026-10-19T00:00'"),
            (20261019, "must be a date written YYYY-MM-DD, got 20261019"),
            (None, "must be a date written YYYY-MM-DD, got None"),
            ("2026-02-30", "'2026-02-30' is not a real calendar date"),
            ("2026-13-01", "'2026-13-01' is not a real calendar date"),
            ("0000-01-01", "'0000-01-01' is not a real calendar date"),
        ],
    )
    def test_verified_on_must_be_a_real_date(self, value: object, message: str) -> None:
        with refuses(f"verified_on: verified_on {message}"):
            load(make_doc(verified_on=value))

    @pytest.mark.parametrize("age", [1, 90, 3650])
    def test_max_age_days_inside_the_limits(self, age: int) -> None:
        assert load(make_doc(max_age_days=age)).max_age_days == age

    @pytest.mark.parametrize("age", [0, -1, 3651, 1.5, 90.0, True, "90", None])
    def test_max_age_days_outside_the_limits(self, age: object) -> None:
        with refuses("max_age_days: must be a whole number of 1 to 3650, got "):
            load(make_doc(max_age_days=age))


class TestPlatforms:
    def test_the_six_platforms_come_in_a_fixed_order(self) -> None:
        shuffled = dict(reversed(list(make_doc()["platforms"].items())))

        assert load(make_doc(platforms=shuffled)).platform_names() == PLATFORMS
        assert KNOWN == "instagram_reels, facebook_reels, tiktok, youtube_shorts, x, linkedin"

    @pytest.mark.parametrize("platforms", [[], "text", None, 5])
    def test_platforms_must_be_an_object(self, platforms: object) -> None:
        with refuses("platforms: must be an object"):
            load(make_doc(platforms=platforms))

    @pytest.mark.parametrize("name", ["myspace", "master", "X", "tik_tok"])
    def test_an_unknown_platform_lists_the_known_ones(self, name: str) -> None:
        platforms = {**make_doc()["platforms"], name: [make_row()]}

        with refuses(f"platforms: unknown platform '{name}'; known: {KNOWN}$"):
            load(make_doc(platforms=platforms))

    @pytest.mark.parametrize("name", PLATFORMS)
    def test_a_missing_platform(self, name: str) -> None:
        with refuses(f"platforms: missing platform {name}$"):
            load(make_doc(platforms=without(make_doc()["platforms"], name)))

    def test_a_platform_without_rows(self) -> None:
        with refuses("instagram_reels: needs at least one row"):
            load(with_rows())

    @pytest.mark.parametrize("rows", ["text", {"a": 1}, None, 5])
    def test_rows_must_be_a_list(self, rows: object) -> None:
        doc = make_doc()
        doc["platforms"]["x"] = rows

        with refuses("x: rows must be a list"):
            load(doc)

    def test_the_master_needs_rows_too(self) -> None:
        with refuses("delivery: needs at least one row"):
            load(with_delivery())

    def test_the_master_rows_must_be_a_list(self) -> None:
        with refuses("delivery: rows must be a list"):
            load(make_doc(delivery="mp4"))

    def test_a_platform_lookup_returns_its_preset(self) -> None:
        assert load(make_doc()).platform("tiktok").name == "tiktok"

    @pytest.mark.parametrize("name", ["myspace", "master", ""])
    def test_an_unknown_platform_lookup_lists_the_known_ones(self, name: str) -> None:
        with refuses(f"unknown platform '{name}'; known: {KNOWN}$"):
            load(make_doc()).platform(name)

    @pytest.mark.parametrize("name", [5, None, ["x"]])
    def test_a_platform_name_must_be_a_string(self, name: object) -> None:
        with pytest.raises(ValueError, match="a platform name must be a str, got "):
            load(make_doc()).platform(name)  # type: ignore[arg-type]


class TestRowShape:
    def test_a_row_must_be_an_object(self) -> None:
        with refuses(r"instagram_reels\[0\]: must be an object"):
            load(with_rows(5))

    @pytest.mark.parametrize(
        "key",
        [
            "field",
            "value",
            "unit",
            "evidence",
            "source_id",
            "source_url",
            "quote",
            "confidence",
            "fetched_on",
        ],
    )
    def test_a_missing_key(self, key: str) -> None:
        with refuses(rf"instagram_reels\[0\]: keys differ from the schema: missing \['{key}'\]"):
            load(with_rows(without(make_row(), key)))

    def test_an_unexpected_key(self) -> None:
        with refuses(r"instagram_reels\[0\]: .*unexpected \['extra'\]"):
            load(with_rows(make_row(extra=1)))

    def test_a_note_is_optional(self) -> None:
        assert (row_of().note, row_of(note="why").note) == (None, "why")

    def test_an_unknown_field(self) -> None:
        with refuses(
            r"instagram_reels\[0\]: field 'bogus' is not in the catalog of instagram_reels"
        ):
            load(with_rows(make_row(field="bogus")))

    @pytest.mark.parametrize("field", ["top", 5, None, ["fps_range"]])
    def test_a_field_that_is_no_platform_field(self, field: object) -> None:
        with refuses(r"instagram_reels\[0\]: field .* is not in the catalog"):
            load(with_rows(make_row(field=field)))

    @pytest.mark.parametrize("source_id", ["S1", "S16a", "S999", "S12z"])
    def test_a_source_id_in_the_scheme(self, source_id: str) -> None:
        assert row_of(source_id=source_id).source_id == source_id

    @pytest.mark.parametrize(
        "source_id", ["", "s3", "S", "S1234", "S3A", "S3ab", "3", "S 3", "X1", 3, None]
    )
    def test_a_source_id_outside_the_scheme(self, source_id: object) -> None:
        with refuses(r"instagram_reels\[0\]: source_id .* is not a source id such as S3 or S16a"):
            load(with_rows(make_row(source_id=source_id)))

    def test_the_row_id_names_scope_field_and_source(self) -> None:
        assert row_of(source_id="S16a").id == "instagram_reels.fps_range[S16a]"

    def test_the_same_field_from_the_same_source_twice(self) -> None:
        with refuses(f"{FPS}: the row appears twice"):
            load(with_rows(make_row(), make_row(quote="again")))

    def test_the_same_field_from_two_sources_keeps_both_rows(self) -> None:
        specs = specs_with(make_row(source_id="S3"), make_row(source_id="S4"))

        readings = specs.platform("instagram_reels").readings("fps_range")

        assert [row.source_id for row in readings] == ["S3", "S4"]


def _long_url() -> str:
    return "https://docs.example.test/" + "a" * 300


HTTPS = "must be an https URL with a host"
URL_WITH_BAD_CHAR = {
    name: f"https://a.test/x{char}y"
    for name, char in {
        "angle": "<",
        "closing-angle": ">",
        "pipe": "|",
        "backtick": "`",
        "backslash": "\\",
        "quote": '"',
        "brace": "{",
        "closing-brace": "}",
        "caret": "^",
        "unicode": chr(0xE9),
    }.items()
}
ROW_DAMAGE = [
    ("wrong-unit", {"unit": "kbps"}, "unit 'kbps' is not one of fps"),
    ("unit-case", {"unit": "FPS"}, "unit 'FPS' is not one of fps"),
    ("missing-unit", {"unit": None}, "unit None is not one of fps"),
    ("evidence", {"evidence": "guess"}, "evidence 'guess' is not one of page, report"),
    ("evidence-null", {"evidence": None}, "evidence None is not one of page, report"),
    ("confidence-case", {"confidence": "H"}, "confidence 'H' is not one of l, m, h"),
    ("confidence-word", {"confidence": "high"}, "confidence 'high' is not one of l, m, h"),
    ("confidence-null", {"confidence": None}, "confidence None is not one of l, m, h"),
    ("quote-empty", {"quote": ""}, "quote is empty"),
    ("quote-blank", {"quote": "   "}, "quote is empty"),
    ("quote-lead", {"quote": " padded"}, f"quote {TRIM}"),
    ("quote-trail", {"quote": "padded "}, f"quote {TRIM}"),
    ("quote-newline", {"quote": "two\nlines"}, f"quote {TRIM}"),
    ("quote-tab", {"quote": "tab\there"}, f"quote {TRIM}"),
    ("quote-nbsp", {"quote": "no" + chr(0xA0) + "break"}, f"quote {TRIM}"),
    ("quote-zwsp", {"quote": "zero" + chr(0x200B) + "width"}, f"quote {TRIM}"),
    ("quote-number", {"quote": 5}, "quote must be a string, got 5"),
    ("quote-null", {"quote": None}, "quote must be a string, got None"),
    ("quote-long", {"quote": "q" * 401}, "quote is 401 characters, the limit is 400"),
    ("note-empty", {"note": ""}, "note is empty"),
    ("note-null", {"note": None}, "note must be a string, got None"),
    ("note-number", {"note": 5}, "note must be a string, got 5"),
    ("note-newline", {"note": "two\nlines"}, f"note {TRIM}"),
    ("note-long", {"note": "n" * 241}, "note is 241 characters, the limit is 240"),
    ("note-unicode", {"note": "caf" + chr(0xE9)}, "note must be ASCII"),
    ("note-backtick", {"note": "use `x` here"}, "note must not contain a backtick"),
    ("url-empty", {"source_url": ""}, "source_url is empty"),
    ("url-number", {"source_url": 5}, "source_url must be a string, got 5"),
    ("url-padded", {"source_url": " https://a.test/x"}, f"source_url {TRIM}"),
    ("url-http", {"source_url": "http://a.test/x"}, f"source_url 'http://a.test/x' {HTTPS}"),
    ("url-ftp", {"source_url": "ftp://a.test/x"}, f"source_url 'ftp://a.test/x' {HTTPS}"),
    ("url-no-scheme", {"source_url": "a.test/x"}, f"source_url 'a.test/x' {HTTPS}"),
    ("url-no-host", {"source_url": "https://"}, f"source_url 'https://' {HTTPS}"),
    ("url-empty-host", {"source_url": "https:///x"}, f"source_url 'https:///x' {HTTPS}"),
    ("url-space", {"source_url": "https://a.test/x y"}, f"source_url 'https://a.test/x y' {HTTPS}"),
    ("url-ipv6", {"source_url": "https://[::1/a"}, "source_url 'https://[::1/a' is not a URL"),
    *[
        (
            f"url-{name}",
            {"source_url": url},
            f"source_url {url!r} holds a character a URL cannot carry",
        )
        for name, url in URL_WITH_BAD_CHAR.items()
    ],
    (
        "url-credentials",
        {"source_url": "https://user:secret@a.test/x"},
        "source_url must not carry a user name or password",
    ),
    (
        "url-long",
        {"source_url": _long_url()},
        f"source_url is {len(_long_url())} characters, the limit is 300",
    ),
    (
        "date-format",
        {"fetched_on": "19.10.2026"},
        "fetched_on must be a date written YYYY-MM-DD, got '19.10.2026'",
    ),
    (
        "date-short",
        {"fetched_on": "2026-2-3"},
        "fetched_on must be a date written YYYY-MM-DD, got '2026-2-3'",
    ),
    (
        "date-number",
        {"fetched_on": 20261019},
        "fetched_on must be a date written YYYY-MM-DD, got 20261019",
    ),
    ("date-null", {"fetched_on": None}, "fetched_on must be a date written YYYY-MM-DD, got None"),
    (
        "date-feb-30",
        {"fetched_on": "2026-02-30"},
        "fetched_on '2026-02-30' is not a real calendar date",
    ),
    (
        "date-month-13",
        {"fetched_on": "2026-13-01"},
        "fetched_on '2026-13-01' is not a real calendar date",
    ),
    (
        "date-next-day",
        {"fetched_on": "2026-10-20"},
        "fetched_on 2026-10-20 is after verified_on 2026-10-19",
    ),
    (
        "date-future",
        {"fetched_on": "2027-01-01"},
        "fetched_on 2027-01-01 is after verified_on 2026-10-19",
    ),
]


class TestRowDamage:
    @pytest.mark.parametrize(
        ("changes", "message"), [pytest.param(c, m, id=i) for i, c, m in ROW_DAMAGE]
    )
    def test_each_damage_is_refused_with_the_row_named(
        self, changes: dict[str, object], message: str
    ) -> None:
        with refuses(f"{FPS}: {re.escape(message)}"):
            load(with_rows(make_row(**changes)))

    @pytest.mark.parametrize(
        "changes",
        [
            {"quote": "q" * 400},
            {"quote": "é" * 400},
            {"note": "n" * 240},
            {"source_url": "https://docs.example.test/" + "a" * 274},
            {"fetched_on": "2026-10-19"},
            {"fetched_on": "2026-10-18"},
            {"fetched_on": "2000-01-01"},
        ],
    )
    def test_values_at_the_limit_are_accepted(self, changes: dict[str, object]) -> None:
        assert row_of(**changes).field == "fps_range"

    def test_the_quote_limit_counts_characters_not_bytes(self) -> None:
        row = row_of(quote="é" * 400)

        assert len(row.quote) == 400
        assert len(row.quote.encode("utf-8")) == 800

    def test_a_zone_row_is_named_by_its_zone(self) -> None:
        zone = make_zone()
        zone["rows"][0]["confidence"] = "x"

        with refuses(r"safe_zones\.zone_one\.top\[S4\]: confidence 'x'"):
            load(with_zones(zone_one=zone))

    def test_a_master_row_is_named_by_the_master(self) -> None:
        with refuses(r"delivery\.fps_range\[S3\]: quote is empty"):
            load(with_delivery(make_row(quote="")))

    def test_a_hostile_value_is_shown_quoted_and_clipped(self) -> None:
        with pytest.raises(PlatformSpecsError) as caught:
            load(with_rows(make_row(evidence="x\ny\x1b[31m" * 100)))

        message = str(caught.value)
        assert "\n" not in message
        assert "\x1b" not in message
        assert len(message) < 300
        assert message.count("…") == 1


class TestUnicode:
    QUOTE = "Länge: höchstens 90 s – “smart” ’quotes’ ±1.0 LU −23 LUFS 日本語 \U0001f3ac"  # noqa: RUF001

    def test_unicode_in_a_quote_is_kept(self) -> None:
        assert row_of(quote=self.QUOTE).quote == self.QUOTE

    def test_unicode_in_a_note_is_refused_because_the_digest_is_ascii(self) -> None:
        with refuses(f"{FPS}: note must be ASCII$"):
            row_of(note=self.QUOTE)

    def test_a_backtick_in_a_quote_is_kept(self) -> None:
        assert row_of(quote="use `ffmpeg -i` first").quote == "use `ffmpeg -i` first"

    def test_a_file_written_with_escapes_reads_back_the_same(self) -> None:
        text = json.dumps(with_rows(make_row(quote=self.QUOTE)), ensure_ascii=True)

        row = PlatformSpecs.from_text(text).platform("instagram_reels").rows[0]

        assert "\\u2013" in text
        assert row.quote == self.QUOTE

    def test_a_file_written_as_utf8_reads_back_the_same(self, tmp_path: Path) -> None:
        path = tmp_path / "ünïcode spécs.json"
        path.write_text(
            json.dumps(with_rows(make_row(quote=self.QUOTE)), ensure_ascii=False), encoding="utf-8"
        )

        assert PlatformSpecs.load(path).platform("instagram_reels").rows[0].quote == self.QUOTE


class TestStaleRows:
    @pytest.mark.parametrize(
        ("age", "stale"), [(0, 0), (89, 0), (90, 0), (91, DOC_ROWS), (400, DOC_ROWS)]
    )
    def test_ninety_days_old_is_fresh_and_ninety_one_is_stale(self, age: int, stale: int) -> None:
        assert len(load(make_doc()).stale_rows(on_day(age))) == stale

    @pytest.mark.parametrize(("limit", "fresh_day"), [(1, 1), (30, 30), (3650, 3650)])
    def test_the_boundary_is_the_limit_of_the_file(self, limit: int, fresh_day: int) -> None:
        specs = load(make_doc(max_age_days=limit))

        assert len(specs.stale_rows(on_day(fresh_day))) == 0
        assert len(specs.stale_rows(on_day(fresh_day + 1))) == DOC_ROWS

    def test_only_the_old_rows_are_stale(self) -> None:
        old = make_row("fps_range", fetched_on="2026-07-01")
        specs = load(with_rows(old, make_row("closed_gop")))

        assert [row.id for row in specs.stale_rows(VERIFIED)] == ["instagram_reels.fps_range[S3]"]

    def test_a_day_before_the_fetch_is_not_stale(self) -> None:
        assert load(make_doc()).stale_rows(on_day(-5)) == ()

    def test_master_and_zone_rows_are_checked_too(self) -> None:
        doc = make_doc(delivery=[make_row("container_formats", fetched_on="2026-01-01")])
        doc["safe_zones"]["zone_one"]["rows"][0]["fetched_on"] = "2026-01-02"

        found = load(doc).stale_rows(VERIFIED)

        assert [row.id for row in found] == [
            "delivery.container_formats[S3]",
            "safe_zones.zone_one.top[S4]",
        ]

    def test_a_datetime_is_no_date(self) -> None:
        with pytest.raises(ValueError, match="today must be a date, got "):
            load(make_doc()).stale_rows(datetime(2026, 10, 19, 12, 0))

    @pytest.mark.parametrize("today", ["2026-10-19", 20261019, None, 1_800_000_000.0])
    def test_a_value_that_is_no_date(self, today: object) -> None:
        with pytest.raises(ValueError, match="today must be a date, got "):
            load(make_doc()).stale_rows(today)  # type: ignore[arg-type]

    def test_stale_rows_are_logged_with_their_number(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING, logger="dvrkit.platform_specs"):
            load(make_doc()).stale_rows(on_day(91))

        assert "17 row(s) are older than 90 days on 2027-01-18" in caplog.text

    def test_fresh_rows_log_nothing(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.WARNING, logger="dvrkit.platform_specs"):
            load(make_doc()).stale_rows(on_day(90))

        assert caplog.text == ""


class TestReportRows:
    def test_a_report_row_keeps_its_own_date_and_confidence(self) -> None:
        row = make_row(evidence="report", fetched_on="2026-10-18", confidence="m")

        found = [r for r in specs_with(row).rows() if r.evidence == "report"]

        assert [(r.fetched_on, r.confidence) for r in found] == [(date(2026, 10, 18), "m")]


class TestSources:
    def doc(self) -> dict[str, Any]:
        return with_rows(
            make_row("fps_range", source_id="S10"),
            make_row("closed_gop", source_id="S2", evidence="report", fetched_on="2026-10-18"),
            make_row("moov_first", source_id="S16b"),
            make_row("scan_type", source_id="S16a"),
        )

    def test_lists_each_page_once_in_source_order(self) -> None:
        ids = [source.source_id for source in load(self.doc()).sources()]

        assert [i for i in ids if i in {"S2", "S10", "S16a", "S16b"}] == [
            "S2",
            "S10",
            "S16a",
            "S16b",
        ]
        assert len(ids) == len(set(ids))

    def test_a_source_knows_its_url_rows_date_and_evidence(self) -> None:
        by_id = {source.source_id: source for source in load(self.doc()).sources()}

        assert by_id["S2"] == Source(
            "S2", "https://docs.example.test/s2", date(2026, 10, 18), "report", 1
        )
        assert by_id["S10"] == Source("S10", "https://docs.example.test/s10", VERIFIED, "page", 1)

    def test_the_date_of_a_source_is_its_oldest_row(self) -> None:
        doc = with_rows(
            make_row("fps_range", source_id="S9", fetched_on="2026-10-01"),
            make_row("closed_gop", source_id="S9"),
        )

        source = next(s for s in load(doc).sources() if s.source_id == "S9")

        assert (source.fetched_on, source.rows) == (date(2026, 10, 1), 2)

    def test_a_source_with_one_report_row_counts_as_report(self) -> None:
        doc = with_rows(
            make_row("fps_range", source_id="S9"),
            make_row("closed_gop", source_id="S9", evidence="report"),
        )

        assert next(s for s in load(doc).sources() if s.source_id == "S9").evidence == "report"

    def test_zone_and_master_sources_are_listed(self) -> None:
        assert {"S4", "S30"} <= {s.source_id for s in load(make_doc()).sources()}

    def test_one_source_with_two_urls_is_refused(self) -> None:
        doc = with_rows(
            make_row("fps_range", source_id="S9"),
            make_row("closed_gop", source_id="S9", source_url="https://docs.example.test/other"),
        )

        with refuses(
            r"instagram_reels\.fps_range\[S9\]: source S9 has another URL than in "
            r"instagram_reels\.closed_gop\[S9\]$"
        ):
            load(doc)

    def test_a_url_clash_across_platforms_is_refused(self) -> None:
        clash = make_row("fps_range", source_id="S12", source_url="https://docs.example.test/else")

        with refuses(
            r"tiktok\.closed_gop\[S12\]: source S12 has another URL than in "
            r"instagram_reels\.fps_range\[S12\]$"
        ):
            load(with_rows(clash))

    def test_rows_come_in_a_fixed_order(self) -> None:
        ids = [row.id for row in load(make_doc()).rows()]

        assert ids[:2] == ["instagram_reels.closed_gop[S3]", "instagram_reels.fps_range[S3]"]
        assert list(dict.fromkeys(i.split(".")[0] for i in ids)) == [
            *PLATFORMS,
            "delivery",
            "safe_zones",
        ]
        assert ids[-4:] == [
            f"safe_zones.zone_one.{side}[S4]" for side in ("top", "bottom", "left", "right")
        ]
