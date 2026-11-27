"""The lines a review command prints, which carry text that is data."""

from __future__ import annotations

from dramakit.review_report import LINE_LIMIT, report_text


class TestReportText:
    def test_each_line_ends_with_a_line_break(self) -> None:
        assert report_text(["kept SCR-029 shots", "gate: 1 kept"]) == (
            "kept SCR-029 shots\ngate: 1 kept\n"
        )

    def test_no_lines_make_no_text(self) -> None:
        assert report_text([]) == ""

    def test_a_line_break_or_a_control_character_inside_a_line_does_not_survive(self) -> None:
        text = report_text(["withdrawn x\nkept SCR-029 forged\x1b[31m red"])

        assert text.count("\n") == 1
        assert "\x1b" not in text
        assert text.startswith("withdrawn x kept SCR-029 forged?")

    def test_a_line_beyond_the_limit_is_cut_with_three_dots(self) -> None:
        line = report_text(["q" * (LINE_LIMIT + 50)]).rstrip("\n")

        assert len(line) == LINE_LIMIT
        assert line.endswith("...")

    def test_a_line_at_the_limit_is_left_whole(self) -> None:
        assert report_text(["q" * LINE_LIMIT]) == "q" * LINE_LIMIT + "\n"
