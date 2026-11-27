"""The layout of the platform specs files: the file set, the heads, the index and the sections."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from dvrkit.platform_specs import PLATFORMS
from dvrkit.reference_contents import TOC_END, TOC_START
from dvrkit.spec_fields import FIELDS
from platform_docs import (
    PLATFORM_SOURCE,
    VERIFIED_ON,
    make_doc,
    make_row,
    with_rows,
)
from platform_render import (
    FILE_NAMES,
    MAIN,
    MARKER,
    Digest,
    Files,
    PlatformDigest,
    Script,
    digest_of,
    file_of,
    files_of,
    loaded_script,
    platform_digest_of,
    section,
)

LEGEND = [
    "- Where sources disagree every row stays, and the strictest reading is the safe one.",
    f"- A source marked {MARKER} could not be read again; its value is kept from the desk "
    "research and needs a re-check by hand.",
    "- Conf.: h = platform or standard document, m = one reputable source, "
    "l = third party or convention.",
    "- A gate field with no row is UNVERIFIED for that platform; it is never guessed.",
]
ZONE_INTRO = "Keep-out margins in pixels at 1080x1920. A zone covers the platforms listed under it."
SECTION_INTROS = [
    (
        "Platform files",
        "One file per platform, with its rows and the safe-zone rows that cover it. "
        "This file holds the rest.",
    ),
    ("Safe zones", ZONE_INTRO),
    (
        "QA gate",
        "Each check names the fields it compares. "
        "A field with no row for a platform is UNVERIFIED for that platform.",
    ),
    ("Sources", "Fetched is the oldest date among the rows that cite the source."),
]
# The Reels file runs to 99 lines with these noted rows; a noted row adds two lines, a plain one.
NOTED_ROWS_TO_99_LINES = 32
POINTER = (
    "The master recipe, the QA gate and the Sources table, which gives the URL of every "
    "source id, are in `platform-specs.md`."
)


@pytest.fixture(scope="module")
def script() -> Iterator[Script]:
    with loaded_script() as loaded:
        yield loaded


@pytest.fixture(scope="module")
def files(script: Script) -> Files:
    return files_of(script)


@pytest.fixture(scope="module")
def digest(script: Script) -> Digest:
    return digest_of(script)


@pytest.fixture(scope="module")
def platform(script: Script) -> PlatformDigest:
    return platform_digest_of(script)


class TestFileSet:
    def test_it_is_the_main_file_and_one_file_per_platform_in_the_order_of_the_catalog(
        self, files: Files
    ) -> None:
        assert list(files(make_doc())) == FILE_NAMES

    def test_the_order_of_the_data_file_does_not_change_the_names(self, files: Files) -> None:
        doc = make_doc()
        shuffled = make_doc(platforms=dict(reversed(list(doc["platforms"].items()))))

        assert list(files(shuffled)) == FILE_NAMES

    def test_a_row_is_only_in_the_file_of_its_own_platform(self, files: Files) -> None:
        doc = make_doc()
        for name in PLATFORMS:
            row = make_row("fps_range", source_id=PLATFORM_SOURCE[name], note=f"only {name}")
            doc["platforms"][name] = [row]

        found = files(doc)

        for name in PLATFORMS:
            holders = [file for file, text in found.items() if f"only {name}" in text]
            assert holders == [file_of(name)]

    def test_the_master_recipe_is_only_in_the_main_file(self, files: Files) -> None:
        row = make_row("container_formats", value=["mp4"], source_id="S30", note="only master")

        found = files(make_doc(delivery=[row]))

        assert [file for file, text in found.items() if "only master" in text] == [MAIN]
        assert [file for file, text in found.items() if "## Master recipe" in text] == [MAIN]

    @pytest.mark.parametrize("name", FILE_NAMES)
    def test_a_file_has_one_title_and_ends_with_one_newline(self, files: Files, name: str) -> None:
        text = files(make_doc())[name]

        assert len([line for line in text.splitlines() if line.startswith("# ")]) == 1
        assert text.endswith("\n")
        assert not text.endswith("\n\n")

    @pytest.mark.parametrize("name", FILE_NAMES)
    def test_a_blank_line_stands_before_and_after_each_heading(
        self, files: Files, name: str
    ) -> None:
        lines = files(make_doc())[name].splitlines()
        at = [n for n, line in enumerate(lines) if line.startswith("## ")]

        assert at
        assert [(lines[n - 1], lines[n + 1]) for n in at] == [("", "")] * len(at)


class TestHead:
    def test_the_title_comes_first(self, digest: Digest) -> None:
        assert digest(make_doc()).splitlines()[0] == "# Platform delivery specs"

    def test_it_says_where_it_comes_from_and_not_to_edit_it(self, digest: Digest) -> None:
        line = digest(make_doc()).splitlines()[2]

        assert "`data/platform-specs.json`" in line
        assert "`scripts/render_platform_specs.py`" in line
        assert line.endswith("Edit the data, not this file.")

    def test_it_names_the_verification_date(self, digest: Digest) -> None:
        assert f"- Verified on {VERIFIED_ON}." in digest(make_doc()).splitlines()

    @pytest.mark.parametrize("days", [90, 30, 365])
    def test_the_age_limit_is_the_one_of_the_data(self, digest: Digest, days: int) -> None:
        lines = digest(make_doc(max_age_days=days)).splitlines()

        assert f"- Re-verify rows older than {days} days." in lines

    def test_the_legend_explains_how_to_read_the_tables(self, digest: Digest) -> None:
        lines = digest(make_doc()).splitlines()

        assert lines[6:10] == LEGEND


class TestPlatformHead:
    @pytest.mark.parametrize("name", PLATFORMS)
    def test_the_title_names_the_platform(self, platform: PlatformDigest, name: str) -> None:
        first = platform(make_doc(), name).splitlines()[0]

        assert first == f"# Platform delivery specs: {name}"

    @pytest.mark.parametrize("name", PLATFORMS)
    def test_the_rest_of_the_head_is_the_one_of_the_main_file(
        self, digest: Digest, platform: PlatformDigest, name: str
    ) -> None:
        main = digest(make_doc()).splitlines()

        assert platform(make_doc(), name).splitlines()[1:10] == main[1:10]

    @pytest.mark.parametrize("name", PLATFORMS)
    def test_it_points_to_the_main_file_for_the_rest(
        self, platform: PlatformDigest, name: str
    ) -> None:
        lines = platform(make_doc(), name).splitlines()

        assert lines[10:13] == ["", POINTER, ""]

    def test_the_age_limit_and_the_date_are_the_ones_of_the_data(
        self, platform: PlatformDigest
    ) -> None:
        lines = platform(make_doc(max_age_days=30), "tiktok").splitlines()

        assert f"- Verified on {VERIFIED_ON}." in lines
        assert "- Re-verify rows older than 30 days." in lines

    def test_the_sections_come_in_a_fixed_order(self, platform: PlatformDigest) -> None:
        for name in PLATFORMS:
            lines = platform(make_doc(), name).splitlines()

            assert [line for line in lines if line.startswith("## ")] == [
                "## Rows",
                "## Safe zones",
            ]


class TestSections:
    def test_they_come_in_a_fixed_order(self, digest: Digest) -> None:
        headings = [line for line in digest(make_doc()).splitlines() if line.startswith("## ")]

        assert headings == [
            "## Platform files",
            "## Master recipe",
            "## Safe zones",
            "## QA gate",
            "## Sources",
        ]

    def test_the_main_file_has_no_section_of_a_platform(self, digest: Digest) -> None:
        text = digest(make_doc())

        assert not [name for name in PLATFORMS if f"## {name}" in text]

    def test_the_text_ends_with_one_newline(self, digest: Digest) -> None:
        text = digest(make_doc())

        assert text.endswith("\n")
        assert not text.endswith("\n\n")


class TestSectionIntros:
    @pytest.mark.parametrize(("title", "sentence"), SECTION_INTROS)
    def test_a_section_says_how_to_read_it(self, digest: Digest, title: str, sentence: str) -> None:
        assert section(digest(make_doc()), title)[1] == sentence

    def test_the_zones_of_a_platform_are_introduced_the_same_way(
        self, platform: PlatformDigest
    ) -> None:
        assert section(platform(make_doc(), "instagram_reels"), "Safe zones")[1] == ZONE_INTRO


class TestIndex:
    def test_it_lists_the_file_of_every_platform_in_the_order_of_the_catalog(
        self, digest: Digest
    ) -> None:
        lines = section(digest(make_doc()), "Platform files")

        assert [line for line in lines if line.startswith("- ")] == [
            f"- `{file_of(name)}`" for name in PLATFORMS
        ]

    def test_it_holds_the_sentence_and_the_list_and_nothing_else(self, digest: Digest) -> None:
        lines = section(digest(make_doc()), "Platform files")

        assert len([line for line in lines if line]) == 1 + len(PLATFORMS)


def long_doc(noted: int, plain: int) -> dict[str, Any]:
    """A document whose Reels rows are `noted` rows with a note each, then `plain` rows without."""
    fields = list(FIELDS)[: noted + plain]
    rows = [make_row(name, source_id="S1", note=f"note {name}") for name in fields[:noted]]
    rows += [make_row(name, source_id="S1") for name in fields[noted:]]
    return with_rows(*rows)


class TestContents:
    # 101 lines get a block of 9: the markers, the title, two items and four blank lines.
    @pytest.mark.parametrize(
        ("noted", "plain", "lines", "listed"),
        [
            (NOTED_ROWS_TO_99_LINES, 1, 100, False),
            (NOTED_ROWS_TO_99_LINES + 1, 0, 101 + 9, True),
        ],
    )
    def test_a_file_over_100_lines_without_the_block_opens_with_one(
        self, platform: PlatformDigest, noted: int, plain: int, lines: int, listed: bool
    ) -> None:
        text = platform(long_doc(noted, plain), "instagram_reels")

        assert len(text.splitlines()) == lines
        assert (TOC_START in text) is listed

    def test_the_block_lists_the_sections_before_the_first(self, platform: PlatformDigest) -> None:
        lines = platform(long_doc(NOTED_ROWS_TO_99_LINES + 1, 0), "instagram_reels").splitlines()
        start = lines.index(TOC_START)

        assert lines[start - 2 : start + 11] == [
            POINTER,
            "",
            TOC_START,
            "",
            "## Contents",
            "",
            "- Rows",
            "- Safe zones",
            "",
            TOC_END,
            "",
            "## Rows",
            "",
        ]

    def test_a_short_file_has_no_block(self, digest: Digest) -> None:
        assert TOC_START not in digest(make_doc())
