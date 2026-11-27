"""The grammar of `@tail:`, `@file:`, `@slice:`, `@part:` and `@frame:`: which strings are forms."""

from __future__ import annotations

import json

import pytest
from falkit.media_forms import (
    FILE_PREFIX,
    FRAME_PREFIX,
    MAX_PATH_CHARS,
    PART_PREFIX,
    SLICE_PREFIX,
    TAIL_PREFIX,
    FileForm,
    FormError,
    FrameForm,
    PartForm,
    SliceForm,
    TailForm,
    read_form,
    read_frame,
    seconds_text,
    starts_a_form,
)

NO_SECONDS = "which has no seconds: write @tail:<request id>:<seconds>"
NOT_A_NUMBER = "whose seconds are no number such as 3 or 2.5 (up to 5 digits and 3 decimals)"
NO_NUMBER = "no number such as 3 or 2.5 (up to 5 digits and 3 decimals)"
NO_SLICE_SECONDS = "which has no seconds: write @slice:<path>:<from>:<to>"
SLICE_ORDER = "which ends at or before its start: <to> must be after <from>"
NO_SLICE_FILE = "which names no file: write @slice:<path>:<from>:<to>"
NO_PART_SECONDS = "which has no seconds: write @part:<request id>:<from>:<to>"
NO_FRAME_SECONDS = "which has no seconds: write @frame:<request id>:<seconds>"


class TestWhatStartsAForm:
    @pytest.mark.parametrize(
        "value",
        [
            "@tail:s02:3",
            "@file:a.jpg",
            "@tail:",
            "@file:",
            "@file: x",
            "@slice:a.wav:1:2",
            "@slice:",
            "@part:s01:1:2",
            "@part:",
            "@frame:s01:2.5",
            "@frame:",
        ],
    )
    def test_a_text_with_the_mark_of_a_local_form_starts_one(self, value: str) -> None:
        assert starts_a_form(value) is True

    @pytest.mark.parametrize(
        "value",
        [
            "",
            "@ref:s01",
            " @tail:s02:3",
            "x@file:a",
            "@TAIL:s02:3",
            "@File:a",
            "tail:s02:3",
            "@tail",
            "@slice",
            "@SLICE:a.wav:1:2",
            " @slice:a.wav:1:2",
            "slice:a.wav:1:2",
            "@part",
            "@PART:s01:1:2",
            " @part:s01:1:2",
            "part:s01:1:2",
            "@frame",
            "@FRAME:s01:2",
            " @frame:s01:2",
            "frame:s01:2",
        ],
    )
    def test_any_other_text_does_not(self, value: str) -> None:
        assert starts_a_form(value) is False

    @pytest.mark.parametrize(
        "value", [None, 5, True, ["@tail:s02:3"], {"a": "@file:x"}, b"@file:x"]
    )
    def test_a_value_that_is_no_text_does_not(self, value: object) -> None:
        assert starts_a_form(value) is False


class TestATail:
    @pytest.mark.parametrize(
        ("text", "source", "seconds"),
        [
            ("@tail:s02:3", "s02", 3.0),
            ("@tail:s02:2.5", "s02", 2.5),
            ("@tail:shot.4-a_1:12", "shot.4-a_1", 12.0),
            ("@tail:s02:0.04", "s02", 0.04),
            ("@tail:s02:99999.999", "s02", 99999.999),
            ("@tail:s02:03", "s02", 3.0),
            ("@tail:s02:3.0", "s02", 3.0),
            ("@tail:s02:3.000", "s02", 3.0),
        ],
    )
    def test_the_request_and_the_seconds_are_read_and_the_text_is_kept(
        self, text: str, source: str, seconds: float
    ) -> None:
        assert read_form(text) == TailForm(source, seconds, text)

    def test_the_id_ends_at_the_last_colon_because_an_id_has_none(self) -> None:
        assert read_form("@tail:a:b:3") == TailForm("a:b", 3.0, "@tail:a:b:3")

    def test_an_empty_id_is_left_to_the_check_of_the_order_like_one_of_a_reference(self) -> None:
        assert read_form("@tail::3") == TailForm("", 3.0, "@tail::3")

    @pytest.mark.parametrize("text", ["@tail:", "@tail:s02", "@tail:s02 3"])
    def test_a_tail_with_no_colon_after_the_id_has_no_seconds(self, text: str) -> None:
        with pytest.raises(FormError) as caught:
            read_form(text)

        assert str(caught.value) == f"holds {json.dumps(text)}, {NO_SECONDS}"

    @pytest.mark.parametrize(
        "seconds",
        [
            "",
            "abc",
            "-1",
            "+3",
            "1e2",
            "1.2345",
            "123456",
            " 3",
            "3 ",
            "3 s",
            ".5",
            "5.",
            "3,5",
            "٣",
        ],
    )
    def test_seconds_that_are_no_plain_number_are_refused(self, seconds: str) -> None:
        text = f"@tail:s02:{seconds}"

        with pytest.raises(FormError) as caught:
            read_form(text)

        assert str(caught.value).endswith(NOT_A_NUMBER)

    @pytest.mark.parametrize("seconds", ["0", "0.0", "00", "0.000"])
    def test_zero_seconds_is_no_tail(self, seconds: str) -> None:
        with pytest.raises(FormError, match="which asks for 0 seconds: a tail needs more"):
            read_form(f"@tail:s02:{seconds}")

    def test_the_text_in_a_message_is_cut_and_cannot_steer_a_terminal(self) -> None:
        with pytest.raises(FormError) as caught:
            read_form("@tail:s02:\x1b[31m" + "x" * 200)

        assert "\x1b" not in str(caught.value)
        assert len(str(caught.value)) < 200


class TestASlice:
    @pytest.mark.parametrize(
        ("text", "path", "start", "end"),
        [
            ("@slice:song.wav:12.5:20.5", "song.wav", 12.5, 20.5),
            ("@slice:plan/songs/the song.mp3:0:2", "plan/songs/the song.mp3", 0.0, 2.0),
            ("@slice:/home/me/song.flac:90:105", "/home/me/song.flac", 90.0, 105.0),
            ("@slice:s.wav:1.500:2.250", "s.wav", 1.5, 2.25),
            ("@slice:s.wav:0.001:0.002", "s.wav", 0.001, 0.002),
            ("@slice:s.wav:0000:00012", "s.wav", 0.0, 12.0),
            ("@slice:s.wav:0.000:99999.999", "s.wav", 0.0, 99999.999),
            ("@slice:café/фото.wav:1:2", "café/фото.wav", 1.0, 2.0),
        ],
    )
    def test_the_path_and_the_two_seconds_are_read_and_the_text_is_kept(
        self, text: str, path: str, start: float, end: float
    ) -> None:
        assert read_form(text) == SliceForm(path, start, end, text)

    @pytest.mark.parametrize(
        ("text", "path"),
        [
            ("@slice:C:/music/song.wav:1:2", "C:/music/song.wav"),
            ("@slice:a:12:b.wav:1:2", "a:12:b.wav"),
            ("@slice:@tail:s02:3:1:2", "@tail:s02:3"),
            ("@slice::x.wav:1:2", ":x.wav"),
            ("@slice:x.wav::1:2", "x.wav:"),
        ],
    )
    def test_the_last_two_colons_divide_the_path_from_the_seconds(
        self, text: str, path: str
    ) -> None:
        assert read_form(text) == SliceForm(path, 1.0, 2.0, text)

    @pytest.mark.parametrize(
        ("start", "end"), [(0.1, 0.3), (12.5, 20.5), (1.1, 1.2), (0, 99999.999)]
    )
    def test_the_length_is_the_difference_without_the_noise_of_floats(
        self, start: float, end: float
    ) -> None:
        text = f"@slice:s.wav:{start}:{end}"

        form = read_form(text)

        assert isinstance(form, SliceForm)
        assert form.length == round(end - start, 3)
        assert str(form.length) == str(round(end - start, 3))

    @pytest.mark.parametrize(
        "text", ["@slice:", "@slice:song.wav", "@slice:song.wav:5", "@slice:5"]
    )
    def test_a_slice_with_fewer_than_two_colons_after_the_path_has_no_seconds(
        self, text: str
    ) -> None:
        with pytest.raises(FormError) as caught:
            read_form(text)

        assert str(caught.value) == f"holds {json.dumps(text)}, {NO_SLICE_SECONDS}"

    @pytest.mark.parametrize(
        "seconds",
        [
            "",
            "abc",
            "-1",
            "+3",
            "1e2",
            "1.2345",
            "123456",
            " 3",
            "3 ",
            "3 s",
            ".5",
            "5.",
            "3,5",
            "٣",
        ],
    )
    def test_a_second_that_is_no_plain_number_is_refused_and_named(self, seconds: str) -> None:
        for text, which in (
            (f"@slice:s.wav:{seconds}:99", "from"),
            (f"@slice:s.wav:0:{seconds}", "to"),
        ):
            with pytest.raises(FormError) as caught:
                read_form(text)

            assert str(caught.value).endswith(f"whose {which} second is {NO_NUMBER}")

    @pytest.mark.parametrize("seconds", ["1.0001", "0.1234", "12.3456"])
    def test_four_decimals_are_more_than_a_frame_needs_and_are_refused(self, seconds: str) -> None:
        with pytest.raises(FormError, match="second is no number"):
            read_form(f"@slice:s.wav:1:{seconds}")

    @pytest.mark.parametrize("window", ["5:5", "5:3", "0:0", "0.000:0", "2.5:2.499", "99999:0"])
    def test_a_window_that_does_not_end_after_it_starts_is_refused(self, window: str) -> None:
        text = f"@slice:s.wav:{window}"

        with pytest.raises(FormError) as caught:
            read_form(text)

        assert str(caught.value) == f"holds {json.dumps(text)}, {SLICE_ORDER}"

    @pytest.mark.parametrize("text", ["@slice::1:2", "@slice: :1:2", "@slice:\t:1:2"])
    def test_a_path_that_is_empty_or_only_blanks_names_no_file(self, text: str) -> None:
        with pytest.raises(FormError) as caught:
            read_form(text)

        assert str(caught.value) == f"holds {json.dumps(text)}, {NO_SLICE_FILE}"

    def test_a_path_with_a_nul_character_is_refused(self) -> None:
        with pytest.raises(FormError, match="whose path has a NUL character"):
            read_form("@slice:a\0b.wav:1:2")

    def test_a_path_of_the_longest_length_is_read_and_one_more_character_is_not(self) -> None:
        longest = SLICE_PREFIX + "a" * MAX_PATH_CHARS + ":1:2"

        assert read_form(longest) == SliceForm("a" * MAX_PATH_CHARS, 1.0, 2.0, longest)
        with pytest.raises(FormError, match=f"a path of {MAX_PATH_CHARS + 1} characters"):
            read_form(SLICE_PREFIX + "a" * (MAX_PATH_CHARS + 1) + ":1:2")

    def test_the_text_in_a_message_is_cut_and_cannot_steer_a_terminal(self) -> None:
        with pytest.raises(FormError) as caught:
            read_form("@slice:\x1b[31m" + "x" * 200 + ":1:nope")

        assert "\x1b" not in str(caught.value)
        assert len(str(caught.value)) < 200


class TestAPart:
    @pytest.mark.parametrize(
        ("text", "source", "start", "end"),
        [
            ("@part:s01:0:3", "s01", 0.0, 3.0),
            ("@part:voice-a1:2.5:6.25", "voice-a1", 2.5, 6.25),
            ("@part:shot.4_x:1.500:2.250", "shot.4_x", 1.5, 2.25),
            ("@part:s01:0.001:0.002", "s01", 0.001, 0.002),
            ("@part:s01:0000:00012", "s01", 0.0, 12.0),
            ("@part:s01:0.000:99999.999", "s01", 0.0, 99999.999),
        ],
    )
    def test_the_request_and_the_two_seconds_are_read_and_the_text_is_kept(
        self, text: str, source: str, start: float, end: float
    ) -> None:
        assert read_form(text) == PartForm(source, start, end, text)

    def test_the_id_ends_at_the_second_colon_from_the_right_because_an_id_has_none(self) -> None:
        assert read_form("@part:a:b:1:2") == PartForm("a:b", 1.0, 2.0, "@part:a:b:1:2")

    def test_an_empty_id_is_left_to_the_check_of_the_order_like_one_of_a_tail(self) -> None:
        assert read_form("@part::1:2") == PartForm("", 1.0, 2.0, "@part::1:2")

    @pytest.mark.parametrize(
        ("start", "end"), [(0.1, 0.3), (12.5, 20.5), (1.1, 1.2), (0, 99999.999)]
    )
    def test_the_length_is_the_difference_without_the_noise_of_floats(
        self, start: float, end: float
    ) -> None:
        form = read_form(f"@part:s01:{start}:{end}")

        assert isinstance(form, PartForm)
        assert form.length == round(end - start, 3)
        assert str(form.length) == str(round(end - start, 3))

    @pytest.mark.parametrize("text", ["@part:", "@part:s01", "@part:s01:5", "@part:5"])
    def test_a_part_with_fewer_than_two_colons_after_the_id_has_no_seconds(self, text: str) -> None:
        with pytest.raises(FormError) as caught:
            read_form(text)

        assert str(caught.value) == f"holds {json.dumps(text)}, {NO_PART_SECONDS}"

    @pytest.mark.parametrize(
        "seconds",
        ["", "abc", "-1", "+3", "1e2", "1.2345", "123456", " 3", "3 ", "3 s", ".5", "5.", "3,5"],
    )
    def test_a_second_that_is_no_plain_number_is_refused_and_named(self, seconds: str) -> None:
        for text, which in (
            (f"@part:s01:{seconds}:99", "from"),
            (f"@part:s01:0:{seconds}", "to"),
        ):
            with pytest.raises(FormError) as caught:
                read_form(text)

            assert str(caught.value).endswith(f"whose {which} second is {NO_NUMBER}")

    @pytest.mark.parametrize("window", ["5:5", "5:3", "0:0", "0.000:0", "2.5:2.499", "99999:0"])
    def test_a_window_that_does_not_end_after_it_starts_is_refused(self, window: str) -> None:
        text = f"@part:s01:{window}"

        with pytest.raises(FormError) as caught:
            read_form(text)

        assert str(caught.value) == f"holds {json.dumps(text)}, {SLICE_ORDER}"

    def test_the_text_in_a_message_is_cut_and_cannot_steer_a_terminal(self) -> None:
        with pytest.raises(FormError) as caught:
            read_form("@part:\x1b[31m" + "x" * 200 + ":1:nope")

        assert "\x1b" not in str(caught.value)
        assert len(str(caught.value)) < 200


class TestAFrame:
    @pytest.mark.parametrize(
        ("text", "source", "seconds"),
        [
            ("@frame:s01:2.5", "s01", 2.5),
            ("@frame:shot.4-a_1:12", "shot.4-a_1", 12.0),
            ("@frame:s01:0", "s01", 0.0),
            ("@frame:s01:0.000", "s01", 0.0),
            ("@frame:s01:0.04", "s01", 0.04),
            ("@frame:s01:99999.999", "s01", 99999.999),
            ("@frame:s01:007", "s01", 7.0),
        ],
        ids=[
            "decimals",
            "an id with dots and dashes",
            "second 0 is the first frame",
            "second 0 with decimals",
            "one frame in",
            "the longest number",
            "leading zeros",
        ],
    )
    def test_the_request_and_the_second_are_read_and_the_text_is_kept(
        self, text: str, source: str, seconds: float
    ) -> None:
        assert read_frame(text) == FrameForm(source, seconds, text)

    def test_the_id_ends_at_the_last_colon_because_an_id_has_none(self) -> None:
        assert read_frame("@frame:a:b:3") == FrameForm("a:b", 3.0, "@frame:a:b:3")

    def test_an_empty_id_is_left_to_the_check_of_the_order_like_one_of_a_tail(self) -> None:
        assert read_frame("@frame::3") == FrameForm("", 3.0, "@frame::3")

    @pytest.mark.parametrize("text", ["@frame:", "@frame:s01", "@frame:s01 3"])
    def test_a_frame_with_no_colon_after_the_id_has_no_seconds(self, text: str) -> None:
        with pytest.raises(FormError) as caught:
            read_frame(text)

        assert str(caught.value) == f"holds {json.dumps(text)}, {NO_FRAME_SECONDS}"

    @pytest.mark.parametrize(
        "seconds",
        ["", "abc", "-1", "+3", "1e2", "1.2345", "123456", " 3", "3 ", ".5", "5.", "3,5", "٣"],
    )
    def test_a_second_that_is_no_plain_number_is_refused(self, seconds: str) -> None:
        with pytest.raises(FormError) as caught:
            read_frame(f"@frame:s01:{seconds}")

        assert str(caught.value).endswith(NOT_A_NUMBER)

    @pytest.mark.parametrize(
        "text",
        ["", "@ref:s01", "@tail:s01:2", "@part:s01:1:2", "@file:a.png", "@frame", "@FRAME:s01:2"],
    )
    def test_any_other_string_is_no_frame_and_no_error(self, text: str) -> None:
        assert read_frame(text) is None

    def test_the_text_in_a_message_is_cut_and_cannot_steer_a_terminal(self) -> None:
        with pytest.raises(FormError) as caught:
            read_frame("@frame:s01:\x1b[31m" + "x" * 200)

        assert "\x1b" not in str(caught.value)
        assert len(str(caught.value)) < 200


class TestAFile:
    @pytest.mark.parametrize(
        "path",
        [
            "plates/harbour.jpg",
            "../pack/plates/harbour.jpg",
            "/home/me/photo.png",
            "my plates/a b.jpg",
            "./x",
            " padded.jpg ",
            "café/фото.png",
            "a:b.png",
            "@tail:s02:3",
        ],
    )
    def test_the_path_is_everything_after_the_mark_as_it_was_written(self, path: str) -> None:
        text = FILE_PREFIX + path

        assert read_form(text) == FileForm(path, text)

    @pytest.mark.parametrize("text", ["@file:", "@file: ", "@file:\t", "@file:  \n "])
    def test_a_path_that_is_empty_or_only_blanks_names_no_file(self, text: str) -> None:
        with pytest.raises(FormError, match=r"which names no file: write @file:<path>"):
            read_form(text)

    def test_a_path_with_a_nul_character_is_refused(self) -> None:
        with pytest.raises(FormError, match="whose path has a NUL character"):
            read_form("@file:a\0b.png")

    def test_a_path_of_the_longest_length_is_read_and_one_more_character_is_not(self) -> None:
        longest = FILE_PREFIX + "a" * MAX_PATH_CHARS

        assert read_form(longest) == FileForm("a" * MAX_PATH_CHARS, longest)
        with pytest.raises(FormError, match=f"a path of {MAX_PATH_CHARS + 1} characters"):
            read_form(longest + "a")


class TestOtherStrings:
    @pytest.mark.parametrize(
        "text",
        [
            *["", "plain text", "@ref:s01", " @tail:s02:3", "@TAIL:s02:3"],
            *["@tail", "@file", "@slice", "@part", "@PART:s01:1:2"],
        ],
    )
    def test_a_string_that_is_no_local_form_is_not_one_and_is_no_error(self, text: str) -> None:
        assert read_form(text) is None

    def test_the_marks_are_the_ones_of_the_contract(self) -> None:
        marks = (TAIL_PREFIX, FILE_PREFIX, SLICE_PREFIX, PART_PREFIX, FRAME_PREFIX)

        assert marks == ("@tail:", "@file:", "@slice:", "@part:", "@frame:")


class TestSecondsAsAPlanWritesThem:
    @pytest.mark.parametrize(
        ("seconds", "text"),
        [
            (3.0, "3"),
            (2.5, "2.5"),
            (0, "0"),
            (10, "10"),
            (100.0, "100"),
            (12.3456, "12.346"),
            (0.1 + 0.2, "0.3"),
            (0.0004, "0"),
            (99999.999, "99999.999"),
        ],
    )
    def test_no_trailing_zeros_and_three_decimals_at_most(self, seconds: float, text: str) -> None:
        assert seconds_text(seconds) == text
