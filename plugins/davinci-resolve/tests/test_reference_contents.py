"""The table of contents the generated reference files open with once they pass 100 lines."""

from __future__ import annotations

import pytest
from dvrkit.reference_contents import MAX_LINES_WITHOUT_TOC, TOC_END, TOC_START, with_contents


def page(total: int, lead: str = "") -> list[str]:
    """A file of `total` lines: a title or a lead line, then two sections padded with filler."""
    head = [lead] if lead else ["# Title", ""]
    lines = [*head, "## One", "", "### Inside one", "", "## Two"]
    return [*lines, *(f"line {n}" for n in range(total - len(lines)))]


class TestWithContents:
    @pytest.mark.parametrize(
        ("total", "listed"), [(MAX_LINES_WITHOUT_TOC, False), (MAX_LINES_WITHOUT_TOC + 1, True)]
    )
    def test_the_block_comes_once_the_lines_without_it_pass_the_limit(
        self, total: int, listed: bool
    ) -> None:
        assert (TOC_START in with_contents(page(total))) is listed

    def test_the_limit_is_the_one_of_the_platform_guide(self) -> None:
        assert MAX_LINES_WITHOUT_TOC == 100

    def test_a_short_file_comes_back_unchanged(self) -> None:
        lines = page(MAX_LINES_WITHOUT_TOC)

        assert with_contents(lines) == lines

    def test_the_block_lists_the_sections_and_stands_before_the_first(self) -> None:
        assert with_contents(page(101))[:12] == [
            "# Title",
            "",
            TOC_START,
            "",
            "## Contents",
            "",
            "- One",
            "- Two",
            "",
            TOC_END,
            "",
            "## One",
        ]

    def test_the_rest_of_the_file_follows_unchanged(self) -> None:
        lines = page(101)

        assert with_contents(lines)[11:] == lines[2:]

    def test_a_heading_right_after_text_gets_a_blank_line_before_the_block(self) -> None:
        assert with_contents(page(101, lead="Intro."))[:3] == ["Intro.", "", TOC_START]

    def test_lines_without_a_heading_stay_as_they_are(self) -> None:
        lines = [f"line {n}" for n in range(MAX_LINES_WITHOUT_TOC + 1)]

        assert with_contents(lines) == lines

    @pytest.mark.parametrize("line", ["# Title", "### Inside one", "text ## not a heading"])
    def test_only_second_level_headings_are_listed(self, line: str) -> None:
        listed = [item for item in with_contents([line, *page(101)]) if item.startswith("- ")]

        assert listed == ["- One", "- Two"]
