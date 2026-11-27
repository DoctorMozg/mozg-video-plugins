"""A transcript read from SRT, WebVTT or the JSON of `dvr-transcribe`, in one shape."""

from __future__ import annotations

import json
from typing import cast

import pytest
from dramakit.errors import DramaError
from dramakit.footage_transcript import Segment, Word, read_transcript, transcript_dict
from footage_docs import Json, segment_json, word_json

MARK = "\N{ZERO WIDTH NO-BREAK SPACE}"
FIRST = "00:00:01,000 --> 00:00:02,000"

SRT = """\
1
00:00:01,000 --> 00:00:02,500
Hello there

2
00:00:03,000 --> 00:00:04,250
How are you
"""

VTT = """\
WEBVTT

00:01.000 --> 00:02.500
Hello there

01:00:03.000 --> 01:00:04.250
How are you
"""

BOTH_CUES = ["Hello there", "How are you"]


def cue(timing: str, text: str = "Hello") -> str:
    return f"1\n{timing}\n{text}\n"


def texts(source: str) -> list[str]:
    return [each.text for each in read_transcript(source).segments]


def spans(source: str) -> list[tuple[float, float]]:
    return [(each.start, each.end) for each in read_transcript(source).segments]


def one_span(timing: str) -> tuple[float, float]:
    [only] = spans(cue(timing))
    return only


def spoken(text: str) -> list[str]:
    return texts(cue(FIRST, text))


def json_text(*segments: Json) -> str:
    return json.dumps(list(segments))


def words_of(*words: Json) -> tuple[Word, ...]:
    return read_transcript(json_text(segment_json(0, 9, "x", *words))).segments[0].words


def refusal(source: str) -> str:
    with pytest.raises(DramaError) as refused:
        read_transcript(source)
    return str(refused.value)


class TestSrt:
    def test_each_cue_becomes_a_segment_with_its_times_in_seconds(self) -> None:
        transcript = read_transcript(SRT)

        assert (transcript.format, transcript.segments) == (
            "srt",
            (Segment(1.0, 2.5, "Hello there", ()), Segment(3.0, 4.25, "How are you", ())),
        )

    def test_the_number_of_a_cue_is_not_needed(self) -> None:
        assert texts("00:00:01,000 --> 00:00:02,000\nAlone\n") == ["Alone"]

    def test_neither_numbers_nor_times_put_the_cues_in_another_order(self) -> None:
        source = (
            "7\n00:00:05,000 --> 00:00:06,000\nlate\n\n3\n00:00:01,000 --> 00:00:02,000\nearly\n"
        )

        assert (texts(source), spans(source)) == (["late", "early"], [(5.0, 6.0), (1.0, 2.0)])

    def test_the_lines_of_a_cue_are_joined_by_a_space(self) -> None:
        assert spoken("first line\nsecond line") == ["first line second line"]

    def test_a_cue_with_no_text_is_a_segment_with_none(self) -> None:
        assert texts("1\n" + FIRST + "\n") == [""]

    def test_a_cue_that_starts_where_it_ends_is_allowed(self) -> None:
        assert one_span("00:00:01,000 --> 00:00:01,000") == (1.0, 1.0)

    def test_cues_that_overlap_are_both_kept(self) -> None:
        source = cue("00:00:01,000 --> 00:00:03,000") + "\n" + cue("00:00:02,000 --> 00:00:04,000")

        assert spans(source) == [(1.0, 3.0), (2.0, 4.0)]

    def test_several_blank_lines_between_cues_do_no_harm(self) -> None:
        assert texts(SRT.replace("\n\n", "\n\n\n  \n\t\n")) == BOTH_CUES

    def test_the_file_may_start_and_end_with_blank_lines(self) -> None:
        assert texts("\n\n" + SRT + "\n\n") == BOTH_CUES

    @pytest.mark.parametrize("ends", ["\r\n", "\r"])
    def test_windows_and_old_mac_line_ends_are_read(self, ends: str) -> None:
        assert texts(SRT.replace("\n", ends)) == BOTH_CUES

    def test_a_byte_order_mark_is_ignored(self) -> None:
        assert texts(MARK + SRT) == BOTH_CUES

    def test_text_that_is_not_ascii_is_kept(self) -> None:
        assert spoken("Девятый, ответь") == ["Девятый, ответь"]


class TestTimes:
    @pytest.mark.parametrize(
        ("timing", "start", "end"),
        [
            ("00:00:01,000 --> 00:00:02,500", 1.0, 2.5),
            ("00:00:01.000 --> 00:00:02.500", 1.0, 2.5),
            ("00:00:01,5 --> 00:00:02,25", 1.5, 2.25),
            ("00:00:01,05 --> 00:00:02,005", 1.05, 2.005),
            ("0:00:01,000 --> 0:00:02,000", 1.0, 2.0),
            ("01:02:03,004 --> 01:02:04,005", 3723.004, 3724.005),
            ("100:00:00,000 --> 100:00:01,000", 360000.0, 360001.0),
            ("00:59:59,999 --> 01:00:00,000", 3599.999, 3600.0),
            ("00:00:01,000-->00:00:02,000", 1.0, 2.0),
            ("  00:00:01,000   -->   00:00:02,000  ", 1.0, 2.0),
            ("00:00:00,000 --> 00:00:00,001", 0.0, 0.001),
        ],
    )
    def test_the_forms_of_a_time_that_occur_are_read(
        self, timing: str, start: float, end: float
    ) -> None:
        assert one_span(timing) == (start, end)

    def test_the_numbers_after_the_end_time_are_ignored(self) -> None:
        assert one_span(FIRST + " X1:100 X2:200 Y1:10 Y2:20") == (1.0, 2.0)

    @pytest.mark.parametrize(
        "timing",
        [
            "00:60:00,000 --> 00:61:00,000",
            "00:00:60,000 --> 00:00:61,000",
            "00:00:01,000 --> 00:00:75,000",
        ],
    )
    def test_minutes_and_seconds_stay_below_sixty(self, timing: str) -> None:
        assert refusal(cue(timing)) == "line 2: minutes and seconds of a time stay below 60"

    def test_a_cue_that_ends_before_it_starts_is_refused(self) -> None:
        assert refusal(cue("00:00:05,000 --> 00:00:02,000")) == (
            "line 2: the cue ends at 2 s, before it starts at 5 s"
        )

    @pytest.mark.parametrize(
        "timing",
        [
            "00:00:01,000 --> nonsense",
            "nonsense --> 00:00:02,000",
            "00:00:01 --> 00:00:02",
            "00:00:01,0000 --> 00:00:02,000",
            "00:00:01,000 --> 00:00:02,",
            "1000:00:01,000 --> 1000:00:02,000",
            "-00:00:01,000 --> 00:00:02,000",
        ],
    )
    def test_a_timing_that_cannot_be_read_is_refused_with_its_line(self, timing: str) -> None:
        assert refusal(cue(timing)) == (
            f"line 2: cannot read the timing {timing!r}; "
            "expected a line such as 00:00:01,000 --> 00:00:02,500"
        )

    def test_a_timing_without_an_arrow_is_not_found_at_all(self) -> None:
        assert refusal(cue("00:00:01,000 -> 00:00:02,000")) == (
            "line 1: expected a timing line such as 00:00:01,000 --> 00:00:02,500, got '1'"
        )

    def test_a_block_with_no_timing_is_refused_with_the_line_it_starts_on(self) -> None:
        assert refusal(SRT + "\n3\nHello again\n") == (
            "line 9: expected a timing line such as 00:00:01,000 --> 00:00:02,500, got '3'"
        )

    def test_the_line_of_a_fault_counts_from_the_top_of_the_file(self) -> None:
        source = "\n\n" + SRT.replace("00:00:03,000 --> 00:00:04,250", "00:00:03,000 --> soon")

        assert refusal(source).startswith("line 8: cannot read the timing")

    def test_a_timing_in_the_wrong_place_is_refused(self) -> None:
        assert refusal("one\ntwo\n" + FIRST + "\ntext\n").startswith("line 1: expected a timing")

    def test_a_long_line_is_cut_short_in_the_message(self) -> None:
        message = refusal(cue("x" * 1000 + " --> y"))

        assert "x" * 237 + "..." in message
        assert "x" * 238 not in message


class TestCueText:
    @pytest.mark.parametrize(
        ("marked", "plain"),
        [
            ("<i>word</i>", "word"),
            ("<b>word</b>", "word"),
            ('<font color="#ff0000">word</font>', "word"),
            ("<c.yellow.bg_blue>word</c>", "word"),
            ("<v Roger Bingham>word</v>", "word"),
            ("<00:00:01.500>word", "word"),
            ("<i><b>word</b></i>", "word"),
            ("{\\an8}word", "word"),
            ("{\\i1}word{\\i0}", "word"),
            ("a<i>b</i>c", "abc"),
        ],
    )
    def test_markup_is_taken_out(self, marked: str, plain: str) -> None:
        assert spoken(marked) == [plain]

    @pytest.mark.parametrize(
        ("said", "plain"),
        [
            ("3 < 5 and 7 > 4", "3 < 5 and 7 > 4"),
            ("a <3 b", "a <3 b"),
            ("fish &amp; chips", "fish & chips"),
            ("&lt;i&gt;not a tag&lt;/i&gt;", "<i>not a tag</i>"),
            ("it&#39;s &quot;fine&quot;", 'it\'s "fine"'),
            ("a&nbsp;b", "a b"),
            ("tab\tand   spaces", "tab and spaces"),
            ("  padded  ", "padded"),
        ],
    )
    def test_speech_is_read_as_text(self, said: str, plain: str) -> None:
        assert spoken(said) == [plain]

    def test_a_line_that_was_only_markup_leaves_no_gap(self) -> None:
        assert spoken("<i>one</i>\n<b></b>\ntwo") == ["one two"]


class TestWebVtt:
    def test_the_cues_become_segments_in_seconds(self) -> None:
        transcript = read_transcript(VTT)

        assert (transcript.format, transcript.segments) == (
            "vtt",
            (Segment(1.0, 2.5, "Hello there", ()), Segment(3603.0, 3604.25, "How are you", ())),
        )

    @pytest.mark.parametrize("header", ["WEBVTT", "WEBVTT - the title", "WEBVTT\tkind", "WEBVTT "])
    def test_the_header_may_carry_a_title(self, header: str) -> None:
        assert texts(VTT.replace("WEBVTT", header, 1)) == BOTH_CUES

    def test_the_header_may_follow_blank_lines_and_a_byte_order_mark(self) -> None:
        assert texts(MARK + "\n\n" + VTT) == BOTH_CUES

    @pytest.mark.parametrize("ends", ["\r\n", "\r"])
    def test_windows_and_old_mac_line_ends_are_read(self, ends: str) -> None:
        assert texts(VTT.replace("\n", ends)) == BOTH_CUES

    def test_cue_settings_after_the_end_time_are_ignored(self) -> None:
        source = VTT.replace("00:02.500", "00:02.500 align:start position:10% line:90%")

        assert spans(source)[0] == (1.0, 2.5)

    @pytest.mark.parametrize("identifier", ["intro", "42", "a cue with spaces"])
    def test_the_identifier_of_a_cue_is_not_its_text(self, identifier: str) -> None:
        assert texts(VTT.replace("00:01.000", identifier + "\n00:01.000")) == BOTH_CUES

    def test_lines_of_metadata_in_the_header_are_skipped(self) -> None:
        source = "WEBVTT\nKind: captions\nLanguage: en\n\n" + VTT.split("\n\n", 1)[1]

        assert texts(source) == BOTH_CUES

    def test_a_cue_that_follows_the_header_directly_is_read(self) -> None:
        assert texts("WEBVTT\n00:01.000 --> 00:02.000\nHi\n") == ["Hi"]

    @pytest.mark.parametrize(
        "block",
        [
            "NOTE a comment",
            "NOTE\nspans\nseveral lines",
            "NOTE\tafter a tab",
            "STYLE\n::cue {\n  color: red;\n}",
            "REGION\nid:fred\nwidth:40%",
        ],
    )
    def test_comments_styles_and_regions_are_not_cues(self, block: str) -> None:
        assert texts(VTT.replace("00:01.000", block + "\n\n00:01.000", 1)) == BOTH_CUES

    def test_a_note_between_two_cues_is_skipped(self) -> None:
        assert texts(VTT.replace("\n01:00:03", "\nNOTE between\n\n01:00:03")) == BOTH_CUES

    def test_a_cue_may_say_a_word_that_starts_like_a_note(self) -> None:
        assert texts("WEBVTT\n\n00:01.000 --> 00:02.000\nNOTE this down\n") == ["NOTE this down"]

    def test_voice_and_class_tags_are_taken_out(self) -> None:
        source = "WEBVTT\n\n00:01.000 --> 00:02.000\n<v Bob>Hi <c.loud>there</c></v>\n"

        assert texts(source) == ["Hi there"]

    @pytest.mark.parametrize("source", ["WEBVTT", "WEBVTT\n\n", "WEBVTT - empty\r\n"])
    def test_a_file_with_a_header_and_no_cue_has_no_segments(self, source: str) -> None:
        transcript = read_transcript(source)

        assert (transcript.format, transcript.segments) == ("vtt", ())

    def test_a_header_with_no_space_after_it_is_not_a_header(self) -> None:
        assert refusal("WEBVTTX\n\n00:01.000 --> 00:02.000\nHi\n").startswith("line 1: expected")

    def test_a_fault_is_placed_by_the_line_of_the_file(self) -> None:
        source = VTT.replace("01:00:03.000 --> 01:00:04.250", "01:00:03.000 --> never")

        assert refusal(source).startswith("line 6: cannot read the timing")


class TestJson:
    def test_the_words_of_a_segment_keep_their_times_and_probabilities(self) -> None:
        text = json_text(
            segment_json(
                0.5,
                2.0,
                " Hello world ",
                word_json("Hello", 0.5, 1.0, 0.98),
                word_json("world", 1.2, 2.0, 0.5),
            )
        )

        transcript = read_transcript(text)

        assert (transcript.format, transcript.segments) == (
            "json",
            (
                Segment(
                    0.5,
                    2.0,
                    "Hello world",
                    (Word("Hello", 0.5, 1.0, 0.98), Word("world", 1.2, 2.0, 0.5)),
                ),
            ),
        )

    def test_whole_numbers_of_seconds_are_read_as_seconds(self) -> None:
        text = json_text(segment_json(1, 3, "x", word_json("x", 1, 2, 1)))

        [only] = read_transcript(text).segments

        assert (only.start, only.end, only.words[0].end) == (1.0, 3.0, 2.0)

    def test_a_segment_without_words_has_none(self) -> None:
        assert read_transcript('[{"start": 0, "end": 1, "text": "x"}]').segments[0].words == ()

    def test_a_word_without_a_probability_has_none(self) -> None:
        assert words_of(word_json("x", 0, 1, None)) == (Word("x", 0.0, 1.0, None),)

    @pytest.mark.parametrize("probability", [0, 1, 0.0, 1.0])
    def test_the_ends_of_the_range_of_probability_are_allowed(self, probability: float) -> None:
        assert words_of(word_json("x", 0, 1, probability))[0].probability == probability

    def test_a_word_may_start_where_it_ends(self) -> None:
        assert words_of(word_json("x", 0.5, 0.5))[0].end == 0.5

    def test_a_segment_with_no_text_is_allowed(self) -> None:
        assert texts(json_text(segment_json(0, 1, ""))) == [""]

    def test_the_segments_keep_the_order_of_the_file(self) -> None:
        assert texts(json_text(segment_json(5, 6, "b"), segment_json(1, 2, "a"))) == ["b", "a"]

    def test_text_that_is_not_ascii_is_kept(self) -> None:
        assert texts(json.dumps([segment_json(0, 1, "Привет")], ensure_ascii=False)) == ["Привет"]

    def test_a_byte_order_mark_is_ignored(self) -> None:
        assert texts(MARK + json_text(segment_json(0, 1, "x"))) == ["x"]

    def test_a_list_with_nothing_in_it_has_no_segments(self) -> None:
        assert read_transcript("[]").segments == ()

    def test_members_the_reader_does_not_know_are_left_alone(self) -> None:
        assert texts(json_text(segment_json(0, 1, "x") | {"avg_logprob": -0.2})) == ["x"]

    @pytest.mark.parametrize(
        ("raw", "why"),
        [
            (3, "segments[0] must be an object, got a number"),
            ({"end": 1, "text": "x"}, "segments[0].start is missing"),
            ({"start": 0, "text": "x"}, "segments[0].end is missing"),
            ({"start": 0, "end": 1}, "segments[0].text is missing"),
            ({"start": "0", "end": 1, "text": "x"}, "segments[0].start must be a number, got text"),
            ({"start": 0, "end": 1, "text": 5}, "segments[0].text must be text, got a number"),
            (
                {"start": True, "end": 1, "text": "x"},
                "segments[0].start must be a number, got true or false",
            ),
            (
                segment_json(-1, 1, "x"),
                "segments[0]: the segment starts at -1 s, before the start of the media",
            ),
            (
                segment_json(3, 2, "x"),
                "segments[0]: the segment ends at 2 s, before it starts at 3 s",
            ),
            (
                segment_json(0, 1, "x") | {"words": 3},
                "segments[0].words must be a list, got a number",
            ),
            (
                segment_json(0, 1, "x", {"start": 0, "end": 1}),
                "segments[0].words[0].text is missing",
            ),
            (
                segment_json(0, 1, "x", word_json("x", 2, 1)),
                "segments[0].words[0]: the word ends at 1 s, before it starts at 2 s",
            ),
            (
                segment_json(0, 1, "x", word_json("x", -0.5, 1)),
                "segments[0].words[0]: the word starts at -0.5 s, before the start of the media",
            ),
            (
                segment_json(0, 1, "x", word_json("x", 0, 1), word_json("y", 0, 1, 1.5)),
                "segments[0].words[1]: the probability must be from 0 to 1, got 1.5",
            ),
            (
                segment_json(0, 1, "x", word_json("x", 0, 1, -0.1)),
                "segments[0].words[0]: the probability must be from 0 to 1, got -0.1",
            ),
            (
                segment_json(0, 1, "x", word_json("x", 0, 1, "high")),
                "segments[0].words[0].probability must be a number, got text",
            ),
        ],
    )
    def test_a_segment_that_cannot_be_read_is_refused_with_its_place(
        self, raw: object, why: str
    ) -> None:
        assert refusal(json.dumps([raw])) == (
            f"the JSON transcript is not what `dvr-transcribe` writes: {why}"
        )

    def test_the_place_counts_from_the_first_segment(self) -> None:
        text = json_text(segment_json(0, 1, "fine"), segment_json(2, 1, "bad"))

        assert "segments[1]: the segment ends at 1 s" in refusal(text)

    @pytest.mark.parametrize(
        ("text", "why"),
        [
            ('{"segments": []}', "it must be a list of segments, got an object"),
            ("[1, ", "Expecting value"),
            ('[{"start": 0, "start": 1, "end": 2, "text": "x"}]', "the key 'start' appears twice"),
            ('[{"start": NaN, "end": 2, "text": "x"}]', "NaN is not a finite JSON number"),
        ],
    )
    def test_text_that_is_not_the_list_the_tool_writes_is_refused(
        self, text: str, why: str
    ) -> None:
        message = refusal(text)

        assert message.startswith("the JSON transcript is not what `dvr-transcribe` writes: ")
        assert why in message


class TestDetection:
    @pytest.mark.parametrize(
        ("source", "name"),
        [
            (SRT, "srt"),
            (VTT, "vtt"),
            (json_text(segment_json(0, 1, "x")), "json"),
            ("\n  " + json_text(segment_json(0, 1, "x")), "json"),
            ("  \nWEBVTT\n\n00:01.000 --> 00:02.000\nx\n", "vtt"),
        ],
    )
    def test_the_format_is_found_by_what_the_text_opens_with(self, source: str, name: str) -> None:
        assert read_transcript(source).format == name

    @pytest.mark.parametrize("source", ["", " ", "\n\n\t\n", MARK, MARK + "\r\n"])
    def test_a_transcript_with_nothing_in_it_is_refused(self, source: str) -> None:
        assert refusal(source) == "the transcript is empty"

    @pytest.mark.parametrize("value", [b"WEBVTT", None, ["a"]])
    def test_what_is_not_text_is_refused(self, value: object) -> None:
        with pytest.raises(ValueError, match="text must be a str"):
            read_transcript(cast(str, value))


class TestAsDict:
    def test_the_report_numbers_the_segments_and_summarises_them(self) -> None:
        assert transcript_dict(read_transcript(SRT), "talk.srt") == {
            "source": "talk.srt",
            "format": "srt",
            "segments": [
                {"index": 1, "start": 1.0, "end": 2.5, "text": "Hello there", "words": []},
                {"index": 2, "start": 3.0, "end": 4.25, "text": "How are you", "words": []},
            ],
            "summary": {"segments": 2, "words": 0, "end_s": 4.25},
        }

    def test_the_words_come_with_their_times_and_probabilities(self) -> None:
        text = json_text(
            segment_json(0, 1, "a b", word_json("a", 0, 0.4, 0.9), word_json("b", 0.5, 1, 0.8))
        )

        report = transcript_dict(read_transcript(text), "talk.json")

        assert report["segments"] == [
            {
                "index": 1,
                "start": 0.0,
                "end": 1.0,
                "text": "a b",
                "words": [
                    {"text": "a", "start": 0.0, "end": 0.4, "probability": 0.9},
                    {"text": "b", "start": 0.5, "end": 1.0, "probability": 0.8},
                ],
            }
        ]
        assert report["summary"] == {"segments": 1, "words": 2, "end_s": 1.0}

    def test_the_end_is_the_latest_end_not_the_last_one(self) -> None:
        text = json_text(segment_json(0, 9, "long"), segment_json(1, 2, "short"))

        summary = cast(Json, transcript_dict(read_transcript(text), "t")["summary"])

        assert summary["end_s"] == 9.0

    @pytest.mark.parametrize("source", ["", "  "])
    def test_a_report_without_a_source_is_refused(self, source: str) -> None:
        with pytest.raises(ValueError, match="source must be a non-empty text"):
            transcript_dict(read_transcript(SRT), source)

    def test_a_transcript_with_no_segments_ends_at_zero(self) -> None:
        assert transcript_dict(read_transcript("[]"), "silent.json") == {
            "source": "silent.json",
            "format": "json",
            "segments": [],
            "summary": {"segments": 0, "words": 0, "end_s": 0.0},
        }

    @pytest.mark.parametrize(
        "source", [SRT, VTT, json_text(segment_json(0, 1, "x", word_json("x", 0, 1, 0.5)))]
    )
    def test_the_report_is_plain_json(self, source: str) -> None:
        report = transcript_dict(read_transcript(source), "t")

        assert json.loads(json.dumps(report)) == report

    def test_the_segments_of_a_report_read_back_as_the_same_transcript(self) -> None:
        original = json_text(
            segment_json(
                0.25, 1.5, "a b", word_json("a", 0.25, 0.75, 0.9), word_json("b", 1, 1.5, 0.8)
            )
        )
        report = transcript_dict(read_transcript(original), "t")
        written = [
            {key: value for key, value in each.items() if key != "index"}
            for each in cast(list[Json], report["segments"])
        ]

        assert read_transcript(json.dumps(written)) == read_transcript(original)
