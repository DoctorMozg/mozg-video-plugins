"""Platform specs: written forms of dates and URLs, shown values, platform keys, failure causes."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from dvrkit.platform_specs import PlatformSpecs
from dvrkit.spec_reading import PlatformSpecsError
from platform_docs import KNOWN, load, make_doc, make_row, refuses, row_id, row_of, with_rows

FPS = row_id("fps_range")
MALFORMED_DATES = ["20261019", "202-10-19", "2026-1-19", "2026-10-190", "02026-10-19"]
# What RFC 3986 allows in a URL besides letters and digits; ':' and '/' are in every https URL.
URL_MARKS = "~?#[]@!$&'()*+,;=%-"
REVERSED = tuple(f"unknown_{letter}" for letter in "hgfedcba")


def with_platforms(names: tuple[str, ...]) -> dict[str, Any]:
    """The six valid platforms plus these extra ones."""
    return {**make_doc()["platforms"], **{name: [make_row()] for name in names}}


def without_platforms(names: tuple[str, ...]) -> dict[str, Any]:
    return {name: rows for name, rows in make_doc()["platforms"].items() if name not in names}


class TestDateForms:
    @pytest.mark.parametrize("text", MALFORMED_DATES)
    def test_verified_on_must_be_written_yyyy_mm_dd(self, text: str) -> None:
        shown = re.escape(repr(text))

        with refuses(f"verified_on: verified_on must be a date written YYYY-MM-DD, got {shown}$"):
            load(make_doc(verified_on=text))

    @pytest.mark.parametrize("text", MALFORMED_DATES)
    def test_fetched_on_must_be_written_yyyy_mm_dd(self, text: str) -> None:
        shown = re.escape(repr(text))

        with refuses(f"{FPS}: fetched_on must be a date written YYYY-MM-DD, got {shown}$"):
            load(with_rows(make_row(fetched_on=text)))


class TestUrlForms:
    @pytest.mark.parametrize("mark", list(URL_MARKS))
    def test_a_mark_that_rfc_3986_allows_is_kept(self, mark: str) -> None:
        url = f"https://docs.example.test/a{mark}b"

        assert row_of(source_url=url).source_url == url

    @pytest.mark.parametrize("userinfo", ["user:secret", "user", ":secret", ""])
    def test_user_info_is_refused_even_when_it_is_empty(self, userinfo: str) -> None:
        url = f"https://{userinfo}@docs.example.test/x"

        with refuses(f"{FPS}: source_url must not carry a user name or password$"):
            load(with_rows(make_row(source_url=url)))


class TestShownValues:
    def test_a_value_of_eighty_characters_is_shown_whole(self) -> None:
        # The two quotes of repr bring 78 characters to 80.
        text = "x" * 78

        with refuses(f"{row_id('moov_first')}: value must be true or false, got '{text}'$"):
            load(with_rows(make_row("moov_first", value=text)))

    def test_one_character_more_is_cut_to_an_ellipsis(self) -> None:
        text = "x" * 79

        with refuses(f"{row_id('moov_first')}: value must be true or false, got '{text[1:]}…$"):
            load(with_rows(make_row("moov_first", value=text)))


class TestPlatformKeys:
    # Reverse insertion order, so neither dict order nor set order (hash-seeded) can pass by chance.
    @pytest.mark.parametrize("names", [REVERSED[:size] for size in range(2, len(REVERSED) + 1)])
    def test_the_first_unknown_platform_by_name_is_the_one_named(
        self, names: tuple[str, ...]
    ) -> None:
        with refuses(f"platforms: unknown platform '{min(names)}'; known: {KNOWN}$"):
            load(make_doc(platforms=with_platforms(names)))

    @pytest.mark.parametrize(
        ("gone", "named"),
        [
            (("x", "linkedin"), "x"),
            (("tiktok", "youtube_shorts", "linkedin"), "tiktok"),
            (("linkedin", "instagram_reels"), "instagram_reels"),
        ],
    )
    def test_the_first_missing_platform_in_platform_order_is_the_one_named(
        self, gone: tuple[str, ...], named: str
    ) -> None:
        with refuses(f"platforms: missing platform {named}$"):
            load(make_doc(platforms=without_platforms(gone)))


class TestFailureCause:
    def test_text_that_is_not_json_keeps_the_parser_error(self) -> None:
        with pytest.raises(PlatformSpecsError) as caught:
            PlatformSpecs.from_text("{")

        assert isinstance(caught.value.__cause__, ValueError)

    def test_a_missing_file_keeps_the_os_error(self, tmp_path: Path) -> None:
        with pytest.raises(PlatformSpecsError) as caught:
            PlatformSpecs.load(tmp_path / "nothing.json")

        assert isinstance(caught.value.__cause__, FileNotFoundError)
        assert str(caught.value.__cause__) in str(caught.value)

    def test_a_file_that_is_not_utf8_keeps_the_decode_error(self, tmp_path: Path) -> None:
        path = tmp_path / "specs.json"
        path.write_bytes(b"\xff\xfe{}")

        with pytest.raises(PlatformSpecsError) as caught:
            PlatformSpecs.load(path)

        assert isinstance(caught.value.__cause__, UnicodeDecodeError)
        assert str(caught.value.__cause__) in str(caught.value)
