"""SRT text from cues on frames: the file Resolve imports onto an empty timeline."""

from __future__ import annotations

import logging
import math
import random
import re
from collections.abc import Iterator, Sequence
from dataclasses import FrozenInstanceError
from fractions import Fraction
from itertools import pairwise

import pytest
from dvrkit.srt import SrtCue, cues_to_srt, format_timestamp

LOGGER = "dvrkit.srt"
FPS = 24
# The first two lines of the block of a one second cue at 24 fps; its text follows.
HEAD = "1\n00:00:00,000 --> 00:00:01,000\n"
STAMP = re.compile(r"[0-9]{2}:[0-5][0-9]:[0-5][0-9],[0-9]{3}")
TIME_LINE = re.compile(
    r"([0-9]{2}):([0-9]{2}):([0-9]{2}),([0-9]{3}) --> ([0-9]{2}):([0-9]{2}):([0-9]{2}),([0-9]{3})"
)
NOT_FRAMES = [-1, -(10**9), 1.0, 1.5, "1", None, True, False, math.nan, math.inf]
NOT_RATES = [0, -1, 24.0, 23.976, "24", None, True, False, math.nan]

# Named, not typed in: most of these look like a plain space or nothing at all.
NBSP = "\N{NO-BREAK SPACE}"
IDEOGRAPHIC_SPACE = "\N{IDEOGRAPHIC SPACE}"
LINE_SEPARATOR = "\N{LINE SEPARATOR}"
ACUTE = "\N{COMBINING ACUTE ACCENT}"
DIAERESIS = "\N{COMBINING DIAERESIS}"
JOINER = "\N{ZERO WIDTH JOINER}"
BOM = "\N{ZERO WIDTH NO-BREAK SPACE}"
# A Python str can hold half of a UTF-16 pair on its own, which UTF-8 cannot write.
LONE_HIGH = chr(0xD800)
LONE_LOW = chr(0xDC00)
TWO_HALVES = chr(0xD83D) + chr(0xDE00)

PRIVET = "Привет, мир"
# Texts that need no cleaning, so a reader must get them back as they were.
TEXTS = [
    "Hello",
    PRIVET,
    "Two lines\nof text",
    "\U0001f600 and \U0001f44d\U0001f3fd",
    f"e{ACUTE} and a{DIAERESIS}{ACUTE}",
    "  padded  ",
    "你好世界",
    "שלום עולם",
    "tab\there",
    f"line{LINE_SEPARATOR}separator",
]


class WalkedOnce(tuple[SrtCue, ...]):
    """Cues that read out in full on the first walk and as nothing on every later one."""

    walks = 0

    def __iter__(self) -> Iterator[SrtCue]:
        self.walks += 1
        return super().__iter__() if self.walks == 1 else iter(())


def written(text: str) -> str:
    """The SRT of one cue, one second long at 24 fps, with this text."""
    return cues_to_srt([SrtCue(0, FPS, text)], FPS)


def loose(start: object, end: object, text: object) -> SrtCue:
    """A cue whose fields have the wrong type, which the annotations keep a caller from building."""
    return SrtCue(start, end, text)  # type: ignore[arg-type]


def nearest_frame(clock: Sequence[int], fps: int) -> int:
    """The frame a clock time (h, m, s, ms) falls on, half up, by the reader's own arithmetic."""
    hours, minutes, seconds, millis = clock
    total = ((hours * 60 + minutes) * 60 + seconds) * 1000 + millis
    return math.floor(Fraction(total * fps, 1000) + Fraction(1, 2))


def read_srt(srt: str, fps: int) -> list[SrtCue]:
    """A plain reader: blank lines split the blocks and a regex reads the time line."""
    assert srt.endswith("\n")
    cues = []
    for position, block in enumerate(srt[:-1].split("\n\n"), start=1):
        number, times, *lines = block.split("\n")
        found = TIME_LINE.fullmatch(times)
        assert found is not None, times
        assert int(number) == position
        fields = [int(group) for group in found.groups()]
        start, end = nearest_frame(fields[:4], fps), nearest_frame(fields[4:], fps)
        cues.append(SrtCue(start, end, "\n".join(lines)))
    return cues


def fixed_cues(fps: int, count: int = 200) -> list[SrtCue]:
    """Cues that look random but are fixed by the seed: shared starts, overlaps and gaps."""
    rng = random.Random(fps)
    start = 3600 * fps
    cues = []
    for _ in range(count):
        start += rng.randrange(0, 4 * fps)
        cues.append(SrtCue(start, start + rng.randrange(1, 6 * fps), rng.choice(TEXTS)))
    return cues


class TestSrtCue:
    def test_a_cue_keeps_what_it_was_made_from(self) -> None:
        cue = SrtCue(10, 34, "Hello")
        assert (cue.start_frame, cue.end_frame, cue.text) == (10, 34, "Hello")

    def test_a_cue_cannot_be_changed(self) -> None:
        cue = SrtCue(10, 34, "Hello")
        with pytest.raises(FrozenInstanceError):
            cue.text = "Bye"  # type: ignore[misc]

    def test_cues_with_the_same_fields_are_one_value(self) -> None:
        assert SrtCue(1, 2, "a") == SrtCue(1, 2, "a")
        assert len({SrtCue(1, 2, "a"), SrtCue(1, 2, "a"), SrtCue(1, 2, "b")}) == 2


class TestFormatTimestamp:
    @pytest.mark.parametrize("fps", [1, 24, 25, 30, 60, 2000])
    def test_frame_zero_is_the_start_of_the_timeline(self, fps: int) -> None:
        assert format_timestamp(0, fps) == "00:00:00,000"

    @pytest.mark.parametrize(
        ("fps", "stamp"),
        [
            (1, "00:00:01,000"),
            (24, "00:00:00,042"),
            (25, "00:00:00,040"),
            (30, "00:00:00,033"),
            (48, "00:00:00,021"),
            (60, "00:00:00,017"),
            (120, "00:00:00,008"),
            (1000, "00:00:00,001"),
        ],
    )
    def test_one_frame_lasts_the_nearest_whole_millisecond(self, fps: int, stamp: str) -> None:
        # 41.667, 33.333, 20.833, 16.667 and 8.333 ms are the inexact ones.
        assert format_timestamp(1, fps) == stamp

    @pytest.mark.parametrize(
        ("frame", "fps", "stamp"),
        [
            (23, 24, "00:00:00,958"),
            (24, 24, "00:00:01,000"),
            (47, 24, "00:00:01,958"),
            (1439, 24, "00:00:59,958"),
            (1440, 24, "00:01:00,000"),
            (86399, 24, "00:59:59,958"),
            (86400, 24, "01:00:00,000"),
            (90000, 25, "01:00:00,000"),
            (108000, 30, "01:00:00,000"),
            (216000, 60, "01:00:00,000"),
            (5, 1, "00:00:05,000"),
            (65, 1, "00:01:05,000"),
            (3665, 1, "01:01:05,000"),
            (36000, 1, "10:00:00,000"),
        ],
    )
    def test_seconds_minutes_and_hours_roll_over_where_a_clock_does(
        self, frame: int, fps: int, stamp: str
    ) -> None:
        assert format_timestamp(frame, fps) == stamp

    @pytest.mark.parametrize(
        ("frame", "stamp"),
        [
            (1, "00:00:00,000"),
            (2, "00:00:00,001"),
            (3, "00:00:00,001"),
            (5, "00:00:00,001"),
            (6, "00:00:00,002"),
            (10, "00:00:00,003"),
            (14, "00:00:00,004"),
        ],
    )
    def test_a_tie_at_exactly_half_a_millisecond_rounds_up(self, frame: int, stamp: str) -> None:
        # At 4000 fps a frame is 0.25 ms: frames 2, 6, 10 and 14 sit on 0.5, 1.5, 2.5 and 3.5 ms.
        assert format_timestamp(frame, 4000) == stamp

    @pytest.mark.parametrize(
        ("frame", "stamp"),
        [
            (1, "00:00:00,001"),
            (3, "00:00:00,002"),
            (5, "00:00:00,003"),
            (1997, "00:00:00,999"),
            (1998, "00:00:00,999"),
            (1999, "00:00:01,000"),
        ],
    )
    def test_half_a_millisecond_is_a_tie_at_2000_fps_too(self, frame: int, stamp: str) -> None:
        assert format_timestamp(frame, 2000) == stamp

    @pytest.mark.parametrize(
        ("frame", "stamp"),
        [
            (1998, "00:00:00,999"),
            (1999, "00:00:01,000"),
            (119_998, "00:00:59,999"),
            (119_999, "00:01:00,000"),
            (7_199_998, "00:59:59,999"),
            (7_199_999, "01:00:00,000"),
        ],
    )
    def test_a_carry_from_999_and_a_half_milliseconds_runs_on_through_every_field(
        self, frame: int, stamp: str
    ) -> None:
        assert format_timestamp(frame, 2000) == stamp

    @pytest.mark.parametrize(
        ("frame", "fps", "stamp"),
        [
            (359_999, 1, "99:59:59,000"),
            (8_639_999, 24, "99:59:59,958"),
            (719_999_998, 2000, "99:59:59,999"),
        ],
    )
    def test_the_last_two_digit_hour_fits(self, frame: int, fps: int, stamp: str) -> None:
        assert format_timestamp(frame, fps) == stamp

    @pytest.mark.parametrize(
        ("frame", "fps"),
        [(360_000, 1), (8_640_000, 24), (719_999_999, 2000), (10**9, 1), (10**30, 24)],
    )
    def test_100_hours_or_more_are_refused_even_when_a_carry_reaches_them(
        self, frame: int, fps: int
    ) -> None:
        message = f"frame {frame} at {fps} fps does not fit a two-digit hour"
        with pytest.raises(ValueError, match=message):
            format_timestamp(frame, fps)

    @pytest.mark.parametrize("frame", NOT_FRAMES)
    def test_a_frame_that_is_negative_or_not_whole_is_refused(self, frame: object) -> None:
        with pytest.raises(ValueError, match="frame must be a whole number, 0 or more"):
            format_timestamp(frame, FPS)  # type: ignore[arg-type]

    @pytest.mark.parametrize("fps", NOT_RATES)
    def test_only_a_whole_number_of_frames_per_second_is_accepted(self, fps: object) -> None:
        with pytest.raises(ValueError, match="fps must be a whole number, 1 or more"):
            format_timestamp(1, fps)  # type: ignore[arg-type]

    @pytest.mark.parametrize("fps", [24, 25, 30, 60, 120, 1000])
    def test_time_only_moves_forward_and_no_two_frames_share_a_stamp(self, fps: int) -> None:
        stamps = [format_timestamp(frame, fps) for frame in range(5000)]
        assert stamps == sorted(stamps)
        assert len(set(stamps)) == len(stamps)
        assert all(STAMP.fullmatch(stamp) for stamp in stamps)


class TestLayout:
    def test_one_cue_is_a_numbered_block_that_ends_with_a_newline(self) -> None:
        assert cues_to_srt([SrtCue(0, 24, "Hello")], FPS) == HEAD + "Hello\n"

    def test_cues_are_numbered_from_one_and_a_blank_line_sits_between_blocks(self) -> None:
        cues = [SrtCue(0, 24, "One"), SrtCue(24, 60, "Two\nlines"), SrtCue(90, 100, PRIVET)]
        assert cues_to_srt(cues, FPS) == (
            "1\n00:00:00,000 --> 00:00:01,000\nOne\n"
            "\n"
            "2\n00:00:01,000 --> 00:00:02,500\nTwo\nlines\n"
            "\n"
            f"3\n00:00:03,750 --> 00:00:04,167\n{PRIVET}\n"
        )

    @pytest.mark.parametrize("count", [1, 2, 3, 9, 10, 11, 100])
    def test_the_text_ends_with_exactly_one_newline_and_blocks_have_one_blank_line(
        self, count: int
    ) -> None:
        srt = cues_to_srt([SrtCue(i, i + 1, "x") for i in range(count)], FPS)
        assert len(srt) - len(srt.rstrip("\n")) == 1
        assert srt.count("\n\n") == count - 1
        assert "\n\n\n" not in srt

    def test_a_list_and_a_tuple_give_the_same_text(self) -> None:
        cues = [SrtCue(0, 24, "a"), SrtCue(30, 40, "b")]
        assert cues_to_srt(tuple(cues), FPS) == cues_to_srt(cues, FPS)

    def test_cues_keep_the_order_given_even_when_a_later_one_ends_first(self) -> None:
        cues = [SrtCue(10, 200, "long"), SrtCue(10, 20, "short"), SrtCue(30, 31, "last")]
        read = read_srt(cues_to_srt(cues, FPS), FPS)
        assert [cue.text for cue in read] == ["long", "short", "last"]

    @pytest.mark.parametrize(
        ("fps", "end"),
        [
            (24, "00:00:01,042"),
            (25, "00:00:01,000"),
            (30, "00:00:00,833"),
            (50, "00:00:00,500"),
            (60, "00:00:00,417"),
        ],
    )
    def test_the_frame_rate_sets_when_a_frame_falls(self, fps: int, end: str) -> None:
        assert cues_to_srt([SrtCue(0, 25, "x")], fps) == f"1\n00:00:00,000 --> {end}\nx\n"

    def test_a_cue_may_be_one_frame_long(self) -> None:
        assert cues_to_srt([SrtCue(5, 6, "x")], FPS) == "1\n00:00:00,208 --> 00:00:00,250\nx\n"

    def test_a_timeline_that_starts_at_one_hour_keeps_its_offset(self) -> None:
        cues = [SrtCue(86_400, 86_448, "x")]
        assert cues_to_srt(cues, FPS) == "1\n01:00:00,000 --> 01:00:02,000\nx\n"

    def test_a_cue_in_the_last_two_digit_hour_is_written(self) -> None:
        cues = [SrtCue(8_639_975, 8_639_999, "x")]
        assert cues_to_srt(cues, FPS) == "1\n99:59:58,958 --> 99:59:59,958\nx\n"

    def test_a_very_long_text_is_written_whole(self) -> None:
        assert written("x" * 100_000) == HEAD + "x" * 100_000 + "\n"


class TestTextCleaning:
    @pytest.mark.parametrize(
        ("given", "shown"),
        [
            ("a\r\nb", "a\nb"),
            ("a\rb", "a\nb"),
            ("a\nb", "a\nb"),
            ("a\r\nb\r\nc", "a\nb\nc"),
            ("a\rb\rc", "a\nb\nc"),
            ("a\r\n", "a"),
            ("a\r", "a"),
            ("\r\na", "a"),
            ("\ra", "a"),
        ],
    )
    def test_every_kind_of_line_ending_becomes_a_newline(self, given: str, shown: str) -> None:
        assert written(given) == HEAD + shown + "\n"

    @pytest.mark.parametrize(
        ("given", "shown"),
        [
            ("a\n\nb", "a\nb"),
            ("a\n\n\n\nb", "a\nb"),
            ("a\r\n\r\nb", "a\nb"),
            ("a\r\rb", "a\nb"),
            ("a\n\rb", "a\nb"),
            ("a\n   \nb", "a\nb"),
            ("a\n\t\nb", "a\nb"),
            (f"a\n{NBSP}\nb", "a\nb"),
            (f"a\n{IDEOGRAPHIC_SPACE}\nb", "a\nb"),
            ("a\n\nb\n\nc", "a\nb\nc"),
        ],
    )
    def test_a_blank_line_inside_a_text_collapses_into_one_newline(
        self, given: str, shown: str
    ) -> None:
        assert written(given) == HEAD + shown + "\n"

    @pytest.mark.parametrize(
        ("given", "shown"),
        [
            ("\n\nhello", "hello"),
            ("hello\n\n", "hello"),
            ("\n\nhello\n\n", "hello"),
            ("\r\n\r\nhello\r\n\r\n", "hello"),
            ("  \nhello\n  \n", "hello"),
            ("\nhello\nworld\n", "hello\nworld"),
        ],
    )
    def test_blank_lines_at_either_end_of_a_text_are_dropped(self, given: str, shown: str) -> None:
        assert written(given) == HEAD + shown + "\n"

    @pytest.mark.parametrize(
        "text",
        ["  padded  ", " leading", "trailing ", "a  b", "\ttabbed", "first \n second "],
    )
    def test_spaces_on_a_line_that_has_words_are_kept(self, text: str) -> None:
        assert written(text) == HEAD + text + "\n"

    @pytest.mark.parametrize(
        "text",
        [
            PRIVET,
            "Hello \U0001f600",
            "\U0001f44d\U0001f3fd thumbs up with a skin tone",
            f"family \U0001f468{JOINER}\U0001f469{JOINER}\U0001f467",
            f"e{ACUTE} is e plus a combining acute",
            f"caf\xe9 and cafe{ACUTE} stay as typed",
            f"a{DIAERESIS}{ACUTE} stacked marks",
            "你好世界",
            "שלום עולם",
            "مرحبا",
            f"{BOM}starts with a byte order mark",
            f"line{LINE_SEPARATOR}separator and next\x85line stay inside one line",
            "form\x0cfeed and vertical\x0btab stay too",
            "\n".join(["Привет", "мир"]),
        ],
    )
    def test_unicode_passes_through_unchanged(self, text: str) -> None:
        assert written(text) == HEAD + text + "\n"

    @pytest.mark.parametrize("text", ["->", "--", "-- >", "- ->", "\N{RIGHTWARDS ARROW}", "<--"])
    def test_things_that_only_look_like_an_arrow_pass(self, text: str) -> None:
        assert written(text) == HEAD + text + "\n"

    @pytest.mark.parametrize("text", ["--\n>", "a-\n->b", "a - - > b", "=>", "\N{EM DASH}>"])
    def test_an_arrow_cut_by_a_line_break_or_spaces_is_no_arrow(self, text: str) -> None:
        assert written(text) == HEAD + text + "\n"


class TestTextRefusals:
    @pytest.mark.parametrize(
        "text",
        [
            "",
            " ",
            "\n",
            "\r\n",
            "\t",
            "  \n  ",
            "\n\n\n",
            NBSP,
            IDEOGRAPHIC_SPACE,
            " \r\n \r",
        ],
    )
    def test_a_text_with_nothing_to_show_is_refused(self, text: str) -> None:
        with pytest.raises(ValueError, match="cue 1 has no text to show"):
            written(text)

    def test_the_refusal_names_the_cue(self) -> None:
        cues = [SrtCue(0, 24, "fine"), SrtCue(24, 48, " "), SrtCue(48, 72, "fine")]
        with pytest.raises(ValueError, match="cue 2 has no text to show"):
            cues_to_srt(cues, FPS)

    @pytest.mark.parametrize(
        ("text", "kind"),
        [
            (None, "NoneType"),
            (5, "int"),
            (b"x", "bytes"),
            (["a"], "list"),
            (1.5, "float"),
            (True, "bool"),
        ],
    )
    def test_a_text_that_is_not_a_text_is_refused_with_its_type(
        self, text: object, kind: str
    ) -> None:
        with pytest.raises(ValueError, match=f"^cue 2 text must be a text, got {kind}$"):
            cues_to_srt([SrtCue(0, 24, "fine"), loose(24, 48, text)], FPS)

    @pytest.mark.parametrize(
        "text",
        [
            "-->",
            "a --> b",
            "a-->b",
            "a--->b",
            "x-->",
            "-->x",
            "one\nline -->\nnext",
            "\N{RIGHTWARDS ARROW}-->\N{RIGHTWARDS ARROW}",
            "-->-->",
        ],
    )
    def test_a_text_with_an_arrow_is_refused_wherever_the_arrow_sits(self, text: str) -> None:
        message = "^cue 1 text holds '-->', which a player reads as a time line$"
        with pytest.raises(ValueError, match=message):
            written(text)

    def test_the_arrow_refusal_names_the_cue(self) -> None:
        cues = [SrtCue(0, 24, "fine"), SrtCue(24, 48, "fine"), SrtCue(48, 72, "a-->b")]
        with pytest.raises(ValueError, match=r"^cue 3 text holds"):
            cues_to_srt(cues, FPS)

    @pytest.mark.parametrize(
        "text", [LONE_HIGH, f"ok {LONE_LOW}", TWO_HALVES, f"line\n{LONE_HIGH}"]
    )
    def test_a_text_that_utf8_cannot_hold_is_refused_before_any_file_is_started(
        self, text: str
    ) -> None:
        message = "^cue 1 text cannot be written as UTF-8: surrogates not allowed$"
        with pytest.raises(ValueError, match=message) as refused:
            written(text)
        assert isinstance(refused.value.__cause__, UnicodeEncodeError)


class TestCueRefusals:
    @pytest.mark.parametrize("cues", [[], ()])
    def test_nothing_to_write_is_refused(self, cues: list[SrtCue]) -> None:
        with pytest.raises(ValueError, match="there are no cues to write"):
            cues_to_srt(cues, FPS)

    @pytest.mark.parametrize(
        ("cues", "kind"),
        [
            (None, "NoneType"),
            (5, "int"),
            (1.5, "float"),
            ("abc", "str"),
            (b"abc", "bytes"),
            (bytearray(b"abc"), "bytearray"),
            ({"a"}, "set"),
            ({1: 2}, "dict"),
            (object(), "object"),
        ],
    )
    def test_anything_but_a_list_or_tuple_of_cues_is_refused_with_its_type(
        self, cues: object, kind: str
    ) -> None:
        message = f"^cues must be a list or tuple of SrtCue, got {kind}$"
        with pytest.raises(ValueError, match=message):
            cues_to_srt(cues, FPS)  # type: ignore[arg-type]

    def test_a_generator_is_refused_because_it_is_no_sequence(self) -> None:
        stream = (cue for cue in [SrtCue(0, 24, "x")])
        with pytest.raises(ValueError, match=r"of SrtCue, got generator$"):
            cues_to_srt(stream, FPS)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("item", "kind"),
        [
            (1, "int"),
            (None, "NoneType"),
            ("text", "str"),
            ((0, 24, "x"), "tuple"),
            ({"start_frame": 0}, "dict"),
            ([0, 24, "x"], "list"),
            (object(), "object"),
        ],
    )
    def test_an_item_that_is_no_cue_is_refused_with_its_number_and_type(
        self, item: object, kind: str
    ) -> None:
        with pytest.raises(ValueError, match=f"^cue 2 must be an SrtCue, got {kind}$"):
            cues_to_srt([SrtCue(0, 24, "fine"), item], FPS)  # type: ignore[list-item]

    @pytest.mark.parametrize("bad", NOT_FRAMES)
    def test_a_start_that_is_not_a_whole_frame_is_refused(self, bad: object) -> None:
        with pytest.raises(ValueError, match="cue 2 start_frame must be a whole number"):
            cues_to_srt([SrtCue(0, 24, "fine"), loose(bad, 100, "x")], FPS)

    @pytest.mark.parametrize("bad", NOT_FRAMES)
    def test_an_end_that_is_not_a_whole_frame_is_refused(self, bad: object) -> None:
        with pytest.raises(ValueError, match="cue 2 end_frame must be a whole number"):
            cues_to_srt([SrtCue(0, 24, "fine"), loose(30, bad, "x")], FPS)

    @pytest.mark.parametrize(("start", "end"), [(5, 5), (5, 4), (10, 0), (0, 0), (1000, 999)])
    def test_a_cue_must_end_after_it_starts(self, start: int, end: int) -> None:
        message = f"cue 2 ends at frame {end}, not after its start at frame {start}"
        with pytest.raises(ValueError, match=message):
            cues_to_srt([SrtCue(0, 24, "fine"), SrtCue(start, end, "x")], FPS)

    @pytest.mark.parametrize("frame", [8_640_000, 10**30])
    def test_a_cue_that_ends_at_100_hours_is_refused(self, frame: int) -> None:
        message = f"frame {frame} at 24 fps does not fit a two-digit hour"
        with pytest.raises(ValueError, match=message):
            cues_to_srt([SrtCue(0, frame, "x")], FPS)

    @pytest.mark.parametrize("frame", [8_640_000, 10**30])
    def test_a_cue_that_starts_at_100_hours_is_refused(self, frame: int) -> None:
        message = f"frame {frame} at 24 fps does not fit a two-digit hour"
        with pytest.raises(ValueError, match=message):
            cues_to_srt([SrtCue(frame, frame + 1, "x")], FPS)

    @pytest.mark.parametrize("fps", NOT_RATES)
    def test_only_a_whole_number_of_frames_per_second_is_accepted(self, fps: object) -> None:
        with pytest.raises(ValueError, match="fps must be a whole number, 1 or more"):
            cues_to_srt([SrtCue(0, 24, "x")], fps)  # type: ignore[arg-type]

    def test_one_bad_cue_among_many_is_found_whatever_its_place(self) -> None:
        cues = [SrtCue(i * 10, i * 10 + 5, "fine") for i in range(50)] + [SrtCue(600, 600, "x")]
        with pytest.raises(ValueError, match="cue 51 ends at frame 600"):
            cues_to_srt(cues, FPS)


class TestOrderAndOverlap:
    @pytest.mark.parametrize(
        ("first", "second"),
        [((10, 20), (9, 20)), ((10, 20), (0, 5)), ((100, 200), (99, 101))],
    )
    def test_a_cue_that_starts_before_the_one_ahead_of_it_is_refused(
        self, first: tuple[int, int], second: tuple[int, int]
    ) -> None:
        cues = [SrtCue(*first, "a"), SrtCue(*second, "b")]
        message = (
            f"cue 2 starts at frame {second[0]}, before cue 1 at frame {first[0]}; "
            "the cues must come in the order of their start"
        )
        with pytest.raises(ValueError, match=message):
            cues_to_srt(cues, FPS)

    def test_the_refusal_names_both_cues_by_their_numbers(self) -> None:
        cues = [SrtCue(0, 10, "a"), SrtCue(10, 20, "b"), SrtCue(20, 30, "c")]
        cues += [SrtCue(40, 50, "d"), SrtCue(3, 9, "e")]
        with pytest.raises(ValueError, match="cue 5 starts at frame 3, before cue 4 at frame 40"):
            cues_to_srt(cues, FPS)

    @pytest.mark.parametrize("second", [(10, 20), (10, 15), (10, 11), (11, 12), (20, 30)])
    def test_the_same_start_a_nested_cue_and_a_later_start_are_all_in_order(
        self, second: tuple[int, int]
    ) -> None:
        cues = [SrtCue(10, 20, "a"), SrtCue(*second, "b")]
        assert [cue.text for cue in read_srt(cues_to_srt(cues, FPS), FPS)] == ["a", "b"]

    def test_an_overlap_is_written_as_given(self) -> None:
        cues = [SrtCue(0, 48, "first"), SrtCue(24, 72, "second")]
        assert cues_to_srt(cues, FPS) == (
            "1\n00:00:00,000 --> 00:00:02,000\nfirst\n\n2\n00:00:01,000 --> 00:00:03,000\nsecond\n"
        )

    def test_a_sequence_that_reads_out_differently_each_time_is_written_from_one_walk(
        self,
    ) -> None:
        cues = (SrtCue(0, 24, "a"), SrtCue(24, 48, "b"))
        assert cues_to_srt(WalkedOnce(cues), FPS) == cues_to_srt(cues, FPS)


class TestRoundTrip:
    @pytest.mark.parametrize("fps", [24, 25, 30, 48, 60, 120])
    def test_a_plain_reader_gets_the_frames_and_texts_back(self, fps: int) -> None:
        cues = fixed_cues(fps)
        assert len(cues) == 200
        assert read_srt(cues_to_srt(cues, fps), fps) == cues

    def test_the_fixed_cues_do_share_starts_overlap_and_leave_gaps(self) -> None:
        cues = fixed_cues(FPS)
        starts = [cue.start_frame for cue in cues]
        assert len(set(starts)) < len(starts)
        assert any(later.start_frame < earlier.end_frame for earlier, later in pairwise(cues))
        assert any(later.start_frame > earlier.end_frame for earlier, later in pairwise(cues))


class TestScale:
    def test_five_thousand_cues_are_written_in_order(self) -> None:
        cues = [SrtCue(index * 30, index * 30 + 50, f"line {index}") for index in range(5000)]
        srt = cues_to_srt(cues, FPS)
        assert srt.startswith(
            "1\n00:00:00,000 --> 00:00:02,083\nline 0\n\n2\n00:00:01,250 --> 00:00:03,333\nline 1\n"
        )
        assert srt.endswith("\n\n5000\n01:44:08,750 --> 01:44:10,833\nline 4999\n")
        assert read_srt(srt, FPS) == cues


class TestLogging:
    def test_one_line_counts_the_cues_the_overlaps_and_the_rewritten_texts(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        cues = [
            SrtCue(0, 48, "clean"),
            SrtCue(24, 72, "overlaps the first"),
            SrtCue(72, 96, "touches the second\r\nand is messy\n\n"),
            SrtCue(80, 120, "overlaps the third\rand is messy too"),
            SrtCue(120, 144, "\n\ntouches the fourth"),
        ]
        with caplog.at_level(logging.INFO, logger=LOGGER):
            cues_to_srt(cues, FPS)
        assert [(record.levelno, record.getMessage()) for record in caplog.records] == [
            (
                logging.INFO,
                "5 cue(s) written as SRT at 24 fps: 2 overlapping, 3 with the text normalised",
            )
        ]

    def test_a_clean_run_reports_no_overlaps_and_no_rewrites(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, logger=LOGGER):
            cues_to_srt([SrtCue(0, 25, "fine")], 25)
        assert [record.getMessage() for record in caplog.records] == [
            "1 cue(s) written as SRT at 25 fps: 0 overlapping, 0 with the text normalised"
        ]
