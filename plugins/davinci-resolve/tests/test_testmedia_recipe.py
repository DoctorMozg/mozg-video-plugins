"""Escaping, wrapping, layout, fonts and truncation: the parts of the recipe that need no ffmpeg."""

from __future__ import annotations

import logging
import random
from pathlib import Path

import pytest
from dvrkit.testmedia_kinds import KINDS, ClipError, Scale, kind_named
from dvrkit.testmedia_recipe import (
    ADVANCE_BOLD,
    CAPTION_LEADING,
    DEFAULT_FONTS,
    FOOTER,
    HANDHELD_FILL,
    SAFE_FRACTION,
    TITLE_LEADING,
    TOP_MARGIN,
    Bar,
    CardLayout,
    CardText,
    FontPaths,
    MissingFontError,
    escape_option,
    layout_card,
    plan_layout,
    truncate_clip,
    wrap_text,
)
from testmedia_docs import plan_of

LOGGER = "dvrkit.testmedia_recipe"
PLAIN = kind_named("plain-24n1")
LONG_TITLE = "alpha bravo charl delta echoo foxtr golfs hotel india julie kilos limas"
SIX_WORDS = "word " * 6


def fitting_tiny_sizes() -> list[tuple[int, int]]:
    """Frames so small that the 2 px type floor decides, where the card still finds room."""
    sizes = []
    for width in (12, 23, 30, 37, 60, 90):
        for height in range(10, 40):
            try:
                layout_card((width, height), CardText("Title", SIX_WORDS))
            except ClipError:
                continue
            sizes.append((width, height))
    return sizes


def gap_and_room(layout: CardLayout) -> tuple[int, int]:
    """The space between title and caption, and the space between caption and footer."""
    *body, footer = layout.lines
    titles = [line for line in body if line.bold]
    captions = [line for line in body if not line.bold]
    gap = captions[0].y - (titles[-1].y + round(titles[0].size * TITLE_LEADING))
    return gap, footer.y - (captions[-1].y + round(captions[0].size * CAPTION_LEADING))


class TestEscapeOption:
    @pytest.mark.parametrize(
        ("text", "escaped"),
        [
            ("plain", "plain"),
            ("two words", "two words"),
            ("a:b", r"a\\:b"),
            ("it's", r"it\\\'s"),
            ("back\\slash", r"back\\\\slash"),
            ("a,b;c", r"a\,b\;c"),
            ("[x]", r"\[x\]"),
            ("x=y", "x=y"),
            ("100%", "100%"),
            ("%{n}", "%{n}"),
            ("ünï Привет", "ünï Привет"),
            ("'", r"\\\'"),
            ("\\", r"\\\\"),
            (":", r"\\:"),
        ],
    )
    def test_each_special_character_is_escaped_for_the_two_layers_that_read_it(
        self, text: str, escaped: str
    ) -> None:
        assert escape_option(text) == escaped

    def test_a_percent_sign_and_braces_are_left_to_the_expansion_switch(self) -> None:
        assert escape_option("%{pts:hms}") == r"%{pts\\:hms}"

    @pytest.mark.parametrize("text", ["", "   ", None, 3, b"abc"])
    def test_a_text_that_is_not_text_is_refused(self, text: object) -> None:
        with pytest.raises(ValueError, match="text must be a non-empty text"):
            escape_option(text)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "text", ["a\nb", "a\tb", "a\x00b", "a\x1fb", "a\r", "zero\u200bwidth", "line\u2028break"]
    )
    def test_a_control_or_invisible_character_is_refused_with_the_text_quoted(
        self, text: str
    ) -> None:
        with pytest.raises(ValueError, match="text must be one printable line, got ") as caught:
            escape_option(text)

        assert repr(text) in str(caught.value)

    def test_the_refusal_names_the_character_and_quotes_the_whole_text(self) -> None:
        with pytest.raises(ValueError, match="text must be one printable line") as caught:
            escape_option("ab\ncd")

        assert str(caught.value) == "text must be one printable line, got '\\n' in 'ab\\ncd'"

    def test_a_refused_text_is_cut_in_the_message(self) -> None:
        with pytest.raises(ValueError, match="one printable line") as caught:
            escape_option("x" * 5000 + "\n")

        assert len(str(caught.value)) < 600

    def test_the_escape_is_applied_once_for_each_layer_and_no_more(self) -> None:
        assert escape_option("a:b'c\\d") == r"a\\:b\\\'c\\\\d"

    def test_a_long_text_is_escaped_character_by_character(self) -> None:
        text = "a:b'" * 20_000

        assert escape_option(text) == escape_option("a:b'") * 20_000
        assert len(escape_option("a:b'")) == 1 + 3 + 1 + 4


class TestWrapText:
    def test_a_limit_far_wider_than_the_text_changes_nothing_and_costs_nothing(self) -> None:
        assert wrap_text("some words here", 10**9) == ("some words here",)

    @pytest.mark.parametrize(
        ("text", "width", "lines"),
        [
            ("short", 10, ("short",)),
            ("Deliberately damaged", 16, ("Deliberately", "damaged")),
            ("AAC 44.1 kHz stereo", 16, ("AAC 44.1", "kHz stereo")),
            ("Plain generator clip", 16, ("Plain", "generator clip")),
            ("aaaa bbbb cccc dd", 14, ("aaaa bbbb", "cccc dd")),
            ("aaa bbb ccc ddd eee", 12, ("aaa bbb ccc", "ddd eee")),
            ("a b c d", 3, ("a b", "c d")),
            ("abcd efgh", 9, ("abcd efgh",)),
            ("abcd efgh", 8, ("abcd", "efgh")),
            ("abcdefghij", 4, ("abcd", "efgh", "ij")),
            ("ab cdefghij", 4, ("ab", "cdef", "ghij")),
            ("ab cd", 1, ("a", "b", "c", "d")),
            ("abcd", 4, ("abcd",)),
            (
                "wwwwwwww wwww ww w ww www www www wwww",
                9,
                ("wwwwwwww", "wwww ww", "w ww www", "www www", "wwww"),
            ),
            ("Привет мир", 6, ("Привет", "мир")),
        ],
    )
    def test_lines_are_as_narrow_as_the_line_count_allows(
        self, text: str, width: int, lines: tuple[str, ...]
    ) -> None:
        assert wrap_text(text, width) == lines

    @pytest.mark.parametrize("text", ["a   b\n\tc", "  a b  c  ", "a\u00a0b"])
    def test_runs_of_white_space_become_one_space(self, text: str) -> None:
        assert wrap_text(text, 80) == (" ".join(text.split()),)

    def test_a_word_is_never_cut_while_a_wider_line_would_hold_it(self) -> None:
        assert wrap_text("Deliberately damaged", 12) == ("Deliberately", "damaged")

    def test_a_word_longer_than_the_line_is_cut_into_lines_of_the_limit(self) -> None:
        assert wrap_text("x" * 10, 4) == ("xxxx", "xxxx", "xx")

    def test_a_huge_limit_costs_nothing(self) -> None:
        assert wrap_text("short text", 10**9) == ("short text",)

    def test_the_result_is_a_tuple_of_text(self) -> None:
        lines = wrap_text("one two", 3)

        assert isinstance(lines, tuple)
        assert all(isinstance(line, str) for line in lines)

    @pytest.mark.parametrize("seed", range(40))
    def test_random_text_keeps_its_words_in_order_within_the_limit(self, seed: int) -> None:
        rng = random.Random(seed)
        words = ["w" * rng.randint(1, 9) for _ in range(rng.randint(1, 30))]
        width = rng.randint(9, 40)

        lines = wrap_text(" ".join(words), width)

        assert " ".join(lines).split() == words
        assert max(len(line) for line in lines) <= width

    @pytest.mark.parametrize("text", ["", "   ", None, 3])
    def test_a_text_that_is_not_text_is_refused(self, text: object) -> None:
        with pytest.raises(ValueError, match="text must be a non-empty text"):
            wrap_text(text, 10)  # type: ignore[arg-type]

    @pytest.mark.parametrize("limit", [0, -1, 1.5, True, "3", None])
    def test_a_limit_that_is_no_positive_whole_number_is_refused(self, limit: object) -> None:
        with pytest.raises(ValueError, match="max_chars must be a whole number, 1 or more"):
            wrap_text("text", limit)  # type: ignore[arg-type]


class TestLayoutCard:
    def test_the_layout_at_the_reference_size(self) -> None:
        layout = layout_card((720, 1280), CardText("Title", "Caption"))

        assert [(line.text, line.bold, line.size, line.y) for line in layout.lines] == [
            ("Title", True, 54, 499),
            ("Caption", False, 29, 586),
            (FOOTER, False, 19, 1124),
        ]
        assert [(line.colour, line.alpha) for line in layout.lines] == [
            ("0xF6F2E9", 1.0),
            ("0xDCE4EA", 0.95),
            ("0xDCE4EA", 0.6),
        ]
        assert (layout.bar.x, layout.bar.y, layout.bar.width, layout.bar.height) == (
            72,
            1158,
            576,
            8,
        )

    def test_a_card_laid_out_in_a_smaller_box_shrinks_and_moves_to_the_middle(self) -> None:
        layout = layout_card((720, 1280), CardText("Title", "Caption"), 0.88)

        assert [(line.size, line.y) for line in layout.lines] == [(48, 516), (25, 593), (16, 1066)]
        assert (layout.bar.x, layout.bar.y, layout.bar.width, layout.bar.height) == (
            106,
            1096,
            507,
            7,
        )

    def test_the_title_is_bold_and_big_the_caption_regular_and_the_footer_last_and_small(
        self,
    ) -> None:
        layout = layout_card((720, 1280), CardText("A title", "A caption that goes on for a while"))
        title, *captions, footer = layout.lines

        assert title.bold
        assert not any(line.bold for line in [*captions, footer])
        assert title.size > captions[0].size > footer.size
        assert footer.text == FOOTER

    def test_the_lines_run_downwards_in_order(self) -> None:
        layout = layout_card((720, 1280), CardText("A long title for a card", "word " * 30))
        rows = [line.y for line in layout.lines]

        assert rows == sorted(rows)
        assert len(set(rows)) == len(rows)

    def test_the_bar_lies_under_the_footer_and_is_centred(self) -> None:
        layout = layout_card((720, 1280), CardText("Title", "Caption"))
        footer = layout.lines[-1]

        assert layout.bar.y > footer.y + footer.size
        assert layout.bar.x * 2 + layout.bar.width == 720
        assert layout.bar.width == round(SAFE_FRACTION * 720)

    def test_the_footer_can_be_replaced(self) -> None:
        layout = layout_card((720, 1280), CardText("Title", "Caption", "my footer"))

        assert layout.lines[-1].text == "my footer"

    def test_a_long_caption_takes_more_lines_and_a_smaller_type_when_it_must(self) -> None:
        short = layout_card((720, 1280), CardText("Title", "Caption"))
        long = layout_card((720, 1280), CardText("Title", "word " * 60))

        assert len(long.lines) > len(short.lines)
        assert long.lines[1].size <= short.lines[1].size

    def test_a_caption_that_cannot_fit_at_any_size_is_refused_with_its_start(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger=LOGGER)

        with pytest.raises(
            ClipError, match="the card text does not fit a 40x40 picture: word word"
        ):
            layout_card((40, 40), CardText("Title", "word " * 400))

        assert [record.getMessage() for record in caplog.records] == [
            "the text of a 40x40 card does not fit after 12 shrinks"
        ]

    @pytest.mark.parametrize("size", [(0, 10), (10, 0), (-2, 10), (10,), (1, 2, 3), "ab", None])
    def test_a_size_that_is_no_pair_of_positive_numbers_is_refused(self, size: object) -> None:
        with pytest.raises(ValueError, match="size must be"):
            layout_card(size, CardText("Title", "Caption"))  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "fill", [0, -0.5, 1.0001, 2, float("nan"), float("inf"), True, "0.5", None]
    )
    def test_a_fill_outside_zero_to_one_is_refused(self, fill: object) -> None:
        with pytest.raises(ValueError, match="fill must be above 0 and at most 1"):
            layout_card((144, 256), CardText("Title", "Caption"), fill)  # type: ignore[arg-type]

    def test_a_fill_of_exactly_one_is_the_whole_frame(self) -> None:
        assert layout_card((144, 256), CardText("T", "C"), 1.0) == layout_card(
            (144, 256), CardText("T", "C")
        )

    @pytest.mark.parametrize(
        ("text", "field"),
        [
            (CardText("", "Caption"), "title"),
            (CardText("Title", " "), "caption"),
            (CardText("Title", "Caption", ""), "footer"),
            (CardText("Title", "Caption", None), "footer"),  # type: ignore[arg-type]
        ],
    )
    def test_a_blank_field_of_the_text_is_refused_by_name(self, text: CardText, field: str) -> None:
        with pytest.raises(ValueError, match=f"{field} must be a non-empty text"):
            layout_card((144, 256), text)

    @pytest.mark.parametrize("text", [None, "Title", ("Title", "Caption")])
    def test_a_text_that_is_no_text_record_is_refused(self, text: object) -> None:
        with pytest.raises(ValueError, match="text must be a CardText"):
            layout_card((144, 256), text)  # type: ignore[arg-type]

    @pytest.mark.parametrize("size", [(10, 10), (16, 28), (36, 64), (4, 400), (2, 1000)])
    def test_a_tiny_frame_still_gets_a_card_with_the_smallest_type_and_a_two_pixel_bar(
        self, size: tuple[int, int]
    ) -> None:
        layout = layout_card(size, CardText("A", "b"))

        assert min(line.size for line in layout.lines) == 2
        assert layout.bar.height >= 2

    @pytest.mark.parametrize("size", [(1, 1), (2, 2), (8, 8), (400, 4), (1000, 2)])
    def test_a_frame_too_small_for_any_text_is_refused(self, size: tuple[int, int]) -> None:
        with pytest.raises(ClipError, match=rf"does not fit a {size[0]}x{size[1]} picture: b"):
            layout_card(size, CardText("A", "b"))

    @pytest.mark.parametrize(
        ("size", "title_px", "caption_px", "footer_px"),
        [((1920, 1080), 105, 56, 37), ((1080, 1920), 81, 43, 28), ((720, 1280), 54, 29, 19)],
    )
    def test_type_is_sized_by_the_narrower_of_the_width_and_1_3_times_the_height(
        self, size: tuple[int, int], title_px: int, caption_px: int, footer_px: int
    ) -> None:
        layout = layout_card(size, CardText("Title", "Caption"))

        assert [line.size for line in layout.lines] == [title_px, caption_px, footer_px]


class TestTinyAndExtremeCards:
    def test_a_card_two_pixels_wide_is_cut_into_single_characters(self) -> None:
        layout = layout_card((2, 400), CardText("abc", "de"))

        assert [line.text for line in layout.lines] == ["a", "b", "c", "d", "e", FOOTER]

    @pytest.mark.parametrize("width", range(100, 1500, 97))
    def test_a_long_title_is_wrapped_by_the_width_of_bold_letters(self, width: int) -> None:
        layout = layout_card((width, 3 * width), CardText(LONG_TITLE, "caption"))

        assert all(
            not line.bold or len(line.text) * line.size * ADVANCE_BOLD <= SAFE_FRACTION * width
            for line in layout.lines
        )

    def test_the_text_may_start_exactly_on_the_top_margin(self) -> None:
        layout = layout_card((165, 130), CardText("Title", "word " * 37))

        assert layout.lines[0].y == TOP_MARGIN * 130 == 13

    @pytest.mark.parametrize(("width", "height"), fitting_tiny_sizes())
    def test_the_caption_keeps_the_space_above_the_footer_that_it_keeps_below_the_title(
        self, width: int, height: int
    ) -> None:
        gap, room = gap_and_room(layout_card((width, height), CardText("Title", SIX_WORDS)))

        assert room >= gap

    def test_text_that_cannot_fit_is_refused_with_only_the_start_of_the_caption(self) -> None:
        with pytest.raises(ClipError) as caught:
            layout_card((60, 60), CardText("t", "w " * 5000))

        assert str(caught.value).startswith("the card text does not fit a 60x60 picture: w w w")
        assert len(str(caught.value)) < 300


class TestLongCaptions:
    @pytest.mark.parametrize(
        ("words", "title_px", "caption_px", "lines"),
        [
            (20, 54, 29, 6),
            (110, 49, 26, 18),
            (150, 44, 23, 21),
            (240, 35, 19, 26),
            (540, 23, 12, 36),
        ],
    )
    def test_a_long_caption_shrinks_the_type_by_a_tenth_until_it_fits(
        self, words: int, title_px: int, caption_px: int, lines: int
    ) -> None:
        layout = layout_card((720, 1280), CardText("Title", "word " * words))

        assert (layout.lines[0].size, layout.lines[1].size, len(layout.lines)) == (
            title_px,
            caption_px,
            lines,
        )

    def test_the_footer_says_what_the_clips_are(self) -> None:
        assert FOOTER == "davinci-resolve plugin test media"

    def test_a_card_text_carries_that_footer_unless_told_otherwise(self) -> None:
        assert CardText("Title", "Caption").footer == FOOTER


class TestCardsOfTheKinds:
    @pytest.mark.parametrize(
        ("name", "scale", "rows"),
        [
            (
                "plain-24n1",
                Scale.FULL,
                [
                    ("Plain", True, 54, 424),
                    ("generator clip", True, 54, 489),
                    ("24N+1 frames at 24 fps,", False, 29, 576),
                    ("H.264 8-bit, no colour", False, 29, 618),
                    ("tags, AAC 48 kHz stereo", False, 29, 660),
                    (FOOTER, False, 19, 1124),
                ],
            ),
            (
                "plain-24n1",
                Scale.SMALL,
                [
                    ("Plain", True, 11, 84),
                    ("generator clip", True, 11, 97),
                    ("24N+1 frames at 24 fps,", False, 6, 114),
                    ("H.264 8-bit, no colour", False, 6, 123),
                    ("tags, AAC 48 kHz stereo", False, 6, 132),
                    (FOOTER, False, 4, 225),
                ],
            ),
            (
                "footage-like",
                Scale.FULL,
                [
                    ("Camera", True, 71, 704),
                    ("footage look", True, 71, 789),
                    ("30 fps, 1080x1920, AAC, a still", False, 38, 903),
                    ("card with slow handheld drift", False, 38, 958),
                    (FOOTER, False, 25, 1599),
                ],
            ),
            (
                "odd-size",
                Scale.FULL,
                [
                    ("Odd frame size", True, 47, 157),
                    ("846x484: even sides, but no standard format", False, 25, 232),
                    (FOOTER, False, 16, 416),
                ],
            ),
        ],
    )
    def test_the_card_reads_as_designed(
        self, name: str, scale: Scale, rows: list[tuple[str, bool, int, int]]
    ) -> None:
        layout = plan_layout(plan_of(name, scale))

        assert [(line.text, line.bold, line.size, line.y) for line in layout.lines] == rows


class TestPlanLayout:
    @pytest.mark.parametrize("name", [kind.name for kind in KINDS])
    def test_a_plan_is_laid_out_from_the_words_of_its_kind(self, name: str) -> None:
        plan = plan_of(name)
        fill = HANDHELD_FILL if plan.kind.handheld else 1.0

        assert plan_layout(plan) == layout_card(
            plan.size, CardText(plan.kind.title, plan.caption), fill
        )

    def test_only_the_camera_kind_is_laid_out_in_a_smaller_box(self) -> None:
        shrunk = [kind.name for kind in KINDS if kind.handheld]

        assert shrunk == ["footage-like"]

    @pytest.mark.parametrize(
        ("scale", "bar"),
        [(Scale.FULL, Bar(72, 1158, 576, 8)), (Scale.SMALL, Bar(14, 232, 115, 2))],
    )
    def test_the_bar_lies_in_the_central_80_percent_of_the_width_at_either_scale(
        self, scale: Scale, bar: Bar
    ) -> None:
        assert plan_layout(plan_of("plain-24n1", scale)).bar == bar

    @pytest.mark.parametrize("plan", [None, "plain-24n1", PLAIN])
    def test_something_that_is_no_plan_is_refused(self, plan: object) -> None:
        with pytest.raises(ValueError, match="plan must be a ClipPlan"):
            plan_layout(plan)  # type: ignore[arg-type]


class TestFontPaths:
    def test_the_defaults_are_the_dejavu_fonts_of_debian_and_ubuntu(self) -> None:
        assert DEFAULT_FONTS.bold == Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
        assert DEFAULT_FONTS.regular == Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")

    def test_fonts_that_exist_pass(self, tmp_path: Path) -> None:
        bold, regular = tmp_path / "b.ttf", tmp_path / "r.ttf"
        bold.write_bytes(b"x")
        regular.write_bytes(b"x")

        FontPaths(bold, regular).require()

    @pytest.mark.parametrize("missing", ["bold", "regular"])
    def test_a_missing_font_is_named_with_the_package_that_has_it(
        self, tmp_path: Path, missing: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger=LOGGER)
        present = tmp_path / "there.ttf"
        present.write_bytes(b"x")
        gone = tmp_path / "gone.ttf"
        fonts = FontPaths(**{"bold": present, "regular": present, missing: gone})

        with pytest.raises(MissingFontError) as caught:
            fonts.require()

        assert str(caught.value) == (
            f"font file not found: {gone}; the cards need DejaVu Sans "
            "(Debian and Ubuntu: apt install fonts-dejavu-core)"
        )
        assert caught.value.path == gone
        assert [(record.levelno, record.getMessage()) for record in caplog.records] == [
            (logging.WARNING, f"font file {gone} is missing")
        ]

    def test_a_folder_where_a_font_should_be_counts_as_missing(self, tmp_path: Path) -> None:
        folder = tmp_path / "font.ttf"
        folder.mkdir()
        present = tmp_path / "r.ttf"
        present.write_bytes(b"x")

        with pytest.raises(MissingFontError):
            FontPaths(folder, present).require()

    @pytest.mark.parametrize("field", ["bold", "regular"])
    @pytest.mark.parametrize("value", ["/usr/share/fonts/a.ttf", None, 3])
    def test_a_font_that_is_no_path_is_refused(self, field: str, value: object) -> None:
        with pytest.raises(ValueError, match=f"{field} must be a Path"):
            FontPaths(**{field: value})  # type: ignore[arg-type]

    def test_a_missing_font_is_a_clip_error(self) -> None:
        assert issubclass(MissingFontError, ClipError)


class TestTruncateClip:
    def test_the_file_is_cut_to_half_its_size(self, tmp_path: Path) -> None:
        clip = tmp_path / "clip.mp4"
        clip.write_bytes(b"x" * 101)

        assert truncate_clip(clip) == 50
        assert clip.stat().st_size == 50

    def test_the_kept_part_is_the_beginning_of_the_file(self, tmp_path: Path) -> None:
        clip = tmp_path / "clip.mp4"
        clip.write_bytes(bytes(range(100)))

        truncate_clip(clip)

        assert clip.read_bytes() == bytes(range(50))

    @pytest.mark.parametrize(("size", "kept"), [(2, 1), (3, 1), (7, 3), (11, 5), (1001, 500)])
    def test_an_odd_size_is_cut_down_and_never_up(
        self, tmp_path: Path, size: int, kept: int
    ) -> None:
        clip = tmp_path / "clip.mp4"
        clip.write_bytes(b"x" * size)

        assert truncate_clip(clip) == kept

    @pytest.mark.parametrize("content", [b"", b"x"])
    def test_a_file_too_small_to_damage_is_refused_and_left_alone(
        self, tmp_path: Path, content: bytes
    ) -> None:
        clip = tmp_path / "clip.mp4"
        clip.write_bytes(content)

        with pytest.raises(ClipError, match=f"is too small to damage: {len(content)} bytes"):
            truncate_clip(clip)

        assert clip.read_bytes() == content

    @pytest.mark.parametrize("path", ["clip.mp4", None, 3])
    def test_a_path_that_is_no_path_is_refused(self, path: object) -> None:
        with pytest.raises(ValueError, match="path must be a Path"):
            truncate_clip(path)  # type: ignore[arg-type]

    def test_a_file_that_is_not_there_is_reported_by_the_system(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            truncate_clip(tmp_path / "missing.mp4")

    def test_the_cut_is_logged(self, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.INFO, logger=LOGGER)
        clip = tmp_path / "clip.mp4"
        clip.write_bytes(b"x" * 10)

        truncate_clip(clip)

        assert [record.getMessage() for record in caplog.records] == [
            "damaged clip.mp4: kept 5 of 10 bytes"
        ]
