"""The doctor's report: tags, the fix line, the summary, the exit code and the JSON form."""

from __future__ import annotations

import json

import pytest
from dvrkit.report import (
    MAX_MESSAGE,
    Check,
    Level,
    Report,
    and_list,
    and_more,
    capped,
    clipped,
    joined_or_none,
    one_line,
    quoted,
    worst,
)


def report(*levels: Level) -> Report:
    return Report("preflight", tuple(Check(f"c{i}", level, "d") for i, level in enumerate(levels)))


class TestWorst:
    @pytest.mark.parametrize(
        ("levels", "expected"),
        [
            ((Level.OK, Level.WARN), Level.WARN),
            ((Level.WARN, Level.FAIL, Level.OK), Level.FAIL),
            ((Level.OK, Level.SKIP), Level.SKIP),
            ((Level.SKIP, Level.WARN), Level.WARN),
            ((Level.FAIL, Level.WARN), Level.FAIL),
            ((Level.OK,), Level.OK),
            ((), Level.OK),
        ],
        ids=["warn", "fail", "skip", "skip below warn", "fail above warn", "single", "none"],
    )
    def test_the_most_serious_level_wins(self, levels: tuple[Level, ...], expected: Level) -> None:
        assert worst(levels) is expected

    def test_a_generator_is_accepted(self) -> None:
        assert worst(level for level in (Level.OK, Level.FAIL)) is Level.FAIL


class TestRender:
    @pytest.mark.parametrize(
        ("level", "tag"),
        [
            (Level.OK, "[ok  ]"),
            (Level.WARN, "[warn]"),
            (Level.FAIL, "[FAIL]"),
            (Level.SKIP, "[skip]"),
        ],
    )
    def test_each_level_has_its_own_tag(self, level: Level, tag: str) -> None:
        lines = Report("t", (Check("scripting", level, "answers"),)).render().splitlines()

        assert lines[0] == f"{tag} scripting: answers"

    def test_a_fix_goes_on_its_own_indented_line_under_the_check(self) -> None:
        checks = (
            Check("dialog", Level.FAIL, "a dialog is open", fix="ask the user to dismiss it"),
            Check("config", Level.OK, "read"),
        )

        lines = Report("t", checks).render().splitlines()

        assert lines == [
            "[FAIL] dialog: a dialog is open",
            "       fix: ask the user to dismiss it",
            "[ok  ] config: read",
            "t: 1 ok, 0 warn, 1 fail, 0 skip",
        ]

    def test_the_last_line_counts_every_level_even_when_none(self) -> None:
        text = report(Level.OK, Level.OK, Level.WARN).render()

        assert text.splitlines()[-1] == "preflight: 2 ok, 1 warn, 0 fail, 0 skip"

    def test_an_empty_report_is_just_its_summary(self) -> None:
        assert Report("status", ()).render() == "status: 0 ok, 0 warn, 0 fail, 0 skip"


class TestExitCode:
    @pytest.mark.parametrize(
        ("levels", "code"),
        [
            ((Level.OK, Level.OK), 0),
            ((Level.OK, Level.WARN), 0),
            ((Level.SKIP, Level.WARN), 0),
            ((Level.OK, Level.FAIL), 1),
            ((Level.FAIL, Level.SKIP, Level.WARN), 1),
            ((), 0),
        ],
        ids=["clean", "warning", "skip and warn", "one failure", "failure among others", "empty"],
    )
    def test_only_a_failure_fails_the_run(self, levels: tuple[Level, ...], code: int) -> None:
        assert report(*levels).exit_code == code


class TestText:
    def test_whitespace_folds_to_single_spaces(self) -> None:
        assert one_line("a\n  b\t\tc\r\n") == "a b c"

    def test_control_characters_cannot_reach_the_terminal(self) -> None:
        # A project name is data; an escape sequence in it must not repaint the screen.
        assert one_line("name\x1b[2Jend\x00") == "name?[2Jend?"

    def test_ordinary_unicode_is_kept(self) -> None:
        cyrillic = "".join(chr(code) for code in (0x41F, 0x440, 0x43E, 0x435, 0x43A, 0x442))

        assert one_line(f"project {cyrillic}") == f"project {cyrillic}"

    def test_a_short_text_is_only_cleaned(self) -> None:
        assert clipped("a\n\x1bb") == "a ?b"

    def test_a_text_of_exactly_the_limit_is_not_cut(self) -> None:
        assert clipped("y" * 10, limit=10) == "y" * 10

    def test_a_longer_text_ends_in_an_ellipsis_within_the_limit(self) -> None:
        assert clipped("y" * 11, limit=10) == "y" * 9 + "…"

    def test_the_smallest_limit_keeps_one_character_and_the_ellipsis(self) -> None:
        assert clipped("text", limit=2) == "t…"

    def test_the_limit_counts_the_cleaned_text_not_the_raw_one(self) -> None:
        assert clipped("a  \n  b", limit=3) == "a b"

    def test_the_default_limit_is_the_message_limit(self) -> None:
        assert len(clipped("z" * 1000)) == MAX_MESSAGE == 240

    @pytest.mark.parametrize("limit", [1, 0, -4])
    def test_a_limit_that_leaves_no_room_for_text_and_ellipsis_is_refused(self, limit: int) -> None:
        with pytest.raises(ValueError, match="at least 2"):
            clipped("text", limit=limit)

    def test_a_check_cleans_its_detail_and_its_fix(self) -> None:
        check = Check("project", Level.WARN, "name\x1b[0m\nwith a break", fix="load\tanother\n")

        assert check.detail == "name?[0m with a break"
        assert check.fix == "load another"

    def test_a_check_without_a_fix_keeps_none(self) -> None:
        assert Check("x", Level.OK, "d").fix is None

    @pytest.mark.parametrize("name", ["", "   "])
    def test_a_check_must_be_named(self, name: str) -> None:
        with pytest.raises(ValueError, match="needs a name"):
            Check(name, Level.OK, "d")


class TestJson:
    def test_the_json_lists_every_check_with_its_level_as_text(self) -> None:
        checks = (
            Check("dialog", Level.FAIL, "open", fix="dismiss it"),
            Check("config", Level.OK, "read"),
        )

        data = json.loads(Report("preflight", checks).as_json())

        assert data == {
            "title": "preflight",
            "ok": False,
            "checks": [
                {"name": "dialog", "level": "fail", "detail": "open", "fix": "dismiss it"},
                {"name": "config", "level": "ok", "detail": "read", "fix": None},
            ],
        }

    def test_the_dict_is_what_the_json_holds(self) -> None:
        checks = (
            Check("dialog", Level.FAIL, "open", fix="dismiss it"),
            Check("config", Level.OK, "read"),
        )
        shown = Report("preflight", checks)

        assert shown.as_dict() == json.loads(shown.as_json())

    def test_warnings_alone_still_count_as_ok(self) -> None:
        assert json.loads(report(Level.OK, Level.WARN).as_json())["ok"] is True


class TestQuoted:
    @pytest.mark.parametrize(
        ("value", "shown"),
        [
            ("s1", "'s1'"),
            ("", "''"),
            ("it's", '"it\'s"'),
            (5, "5"),
            (1.5, "1.5"),
            (True, "True"),
            (None, "None"),
            ("é", "'é'"),
            ("a\nb", "'a\\nb'"),
            ([1], "a list"),
            ({"a": 1}, "a dict"),
            ((1,), "a tuple"),
            (b"x", "a bytes"),
        ],
    )
    def test_a_value_is_shown_the_way_python_writes_it(self, value: object, shown: str) -> None:
        assert quoted(value) == shown

    def test_a_long_text_is_cut_to_sixty_characters(self) -> None:
        assert quoted("x" * 500) == "'" + "x" * 58 + "…"
        assert len(quoted("x" * 500)) == 60

    def test_a_text_of_sixty_characters_is_shown_whole(self) -> None:
        assert quoted("x" * 58) == "'" + "x" * 58 + "'"

    def test_an_integer_of_thousands_of_digits_is_shown_by_its_size(self) -> None:
        assert quoted(10**5000) == "an integer of 16610 bits"

    def test_an_integer_of_sixty_four_bits_is_still_shown_in_digits(self) -> None:
        assert quoted(2**64 - 1) == str(2**64 - 1)
        assert quoted(2**64) == "an integer of 65 bits"


class TestAndMore:
    @pytest.mark.parametrize(
        ("total", "shown", "text"),
        [(5, 3, " and 2 more"), (4, 3, " and 1 more"), (3, 3, ""), (2, 3, ""), (0, 0, "")],
        ids=["two left out", "one left out", "all shown", "fewer than shown", "nothing"],
    )
    def test_it_counts_the_entries_that_were_left_out(
        self, total: int, shown: int, text: str
    ) -> None:
        assert and_more(total, shown) == text

    def test_a_lead_goes_in_front_of_the_and(self) -> None:
        assert and_more(5, 3, lead=";") == "; and 2 more"

    def test_a_lead_is_dropped_when_nothing_was_left_out(self) -> None:
        assert and_more(3, 3, lead=";") == ""

    @pytest.mark.parametrize(
        ("total", "shown", "name"),
        [
            (-1, 0, "total"),
            (1.5, 0, "total"),
            (True, 0, "total"),
            (5, -1, "shown"),
            (5, None, "shown"),
            (5, "3", "shown"),
        ],
        ids=["negative total", "fraction", "bool", "negative shown", "none", "text"],
    )
    def test_a_count_that_is_no_whole_number_is_refused_by_name(
        self, total: object, shown: object, name: str
    ) -> None:
        with pytest.raises(ValueError, match=f"{name} must be a whole number"):
            and_more(total, shown)  # type: ignore[arg-type]


class TestCapped:
    @pytest.mark.parametrize(
        ("items", "limit", "text"),
        [
            ([], 3, ""),
            (["a"], 3, "a"),
            (["a", "b", "c"], 3, "a, b, c"),
            (["a", "b", "c", "d"], 3, "a, b, c and 1 more"),
            (["a", "b", "c", "d", "e"], 3, "a, b, c and 2 more"),
            (["a", "b", "c"], 1, "a and 2 more"),
        ],
        ids=["empty", "one", "at the limit", "one over", "two over", "limit of one"],
    )
    def test_the_entries_are_cut_at_the_limit_and_the_rest_is_counted(
        self, items: list[str], limit: int, text: str
    ) -> None:
        assert capped(items, limit) == text

    @pytest.mark.parametrize(
        ("items", "text"),
        [
            (["a", "b", "c"], "a; b; c"),
            (["a", "b", "c", "d"], "a; b; c; and 1 more"),
            (["a", "b", "c", "d", "e"], "a; b; c; and 2 more"),
        ],
        ids=["at the limit", "one over", "two over"],
    )
    def test_a_list_joined_by_semicolons_gives_its_and_a_semicolon_too(
        self, items: list[str], text: str
    ) -> None:
        assert capped(items, 3, "; ") == text

    def test_a_tuple_is_cut_like_a_list(self) -> None:
        assert capped(("a", "b", "c"), 2) == "a, b and 1 more"

    def test_entries_are_shown_as_given(self) -> None:
        assert capped(["a, b", "c"], 2) == "a, b, c"

    def test_the_list_it_is_given_is_left_alone(self) -> None:
        items = ["a", "b", "c", "d"]

        capped(items, 2)

        assert items == ["a", "b", "c", "d"]

    @pytest.mark.parametrize("limit", [0, -1, 1.5, True, None, "3"], ids=repr)
    def test_a_limit_that_is_not_a_count_of_one_or_more_is_refused(self, limit: object) -> None:
        with pytest.raises(ValueError, match="limit must be a whole number, 1 or more"):
            capped(["a"], limit)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("items", "kind"), [("abc", "str"), (None, "NoneType"), (5, "int"), ({"a"}, "set")], ids=str
    )
    def test_something_that_is_not_a_list_of_texts_is_refused(
        self, items: object, kind: str
    ) -> None:
        with pytest.raises(
            ValueError, match=f"items must be a list or tuple of texts, got {kind}$"
        ):
            capped(items, 2)  # type: ignore[arg-type]


class TestAndList:
    @pytest.mark.parametrize(
        ("items", "text"),
        [
            (["a"], "a"),
            (["a", "b"], "a and b"),
            (["a", "b", "c"], "a, b and c"),
            (["a", "b", "c", "d"], "a, b, c and d"),
        ],
        ids=["one", "two", "three", "four"],
    )
    def test_the_entries_read_as_a_phrase(self, items: list[str], text: str) -> None:
        assert and_list(items) == text

    def test_a_tuple_reads_like_a_list(self) -> None:
        assert and_list(("width", "height")) == "width and height"

    def test_a_list_with_nothing_in_it_has_no_wording(self) -> None:
        with pytest.raises(ValueError, match="at least one entry"):
            and_list([])

    @pytest.mark.parametrize(("items", "kind"), [("abc", "str"), (None, "NoneType")], ids=str)
    def test_something_that_is_not_a_list_of_texts_is_refused(
        self, items: object, kind: str
    ) -> None:
        with pytest.raises(
            ValueError, match=f"items must be a list or tuple of texts, got {kind}$"
        ):
            and_list(items)  # type: ignore[arg-type]


class TestJoinedOrNone:
    @pytest.mark.parametrize(
        ("parts", "separator", "text"),
        [
            (("prores", "422", "yuv422p10le"), " ", "prores 422 yuv422p10le"),
            (("prores", "", "yuv422p10le"), " ", "prores none yuv422p10le"),
            (("", "", ""), "/", "none/none/none"),
            (("bt709",), "/", "bt709"),
            ((), "/", ""),
        ],
        ids=["all stated", "one missing", "none stated", "single", "no parts"],
    )
    def test_a_part_that_was_not_stated_reads_as_none(
        self, parts: tuple[str, ...], separator: str, text: str
    ) -> None:
        assert joined_or_none(parts, separator) == text

    def test_any_iterable_of_parts_will_do(self) -> None:
        assert joined_or_none(iter(["a", ""]), "-") == "a-none"
