"""The values of the resolve section: what they refuse, and how they read in the document."""

from __future__ import annotations

import pytest
from dvrkit.review_page_values import (
    Clip,
    Need,
    QcRow,
    Render,
    Track,
    rounded_seconds,
    seconds_of,
    tidy,
)


class TestNumbers:
    @pytest.mark.parametrize(
        ("value", "tidied"), [(24.0, 24), (23.976, 23.976), (0.0, 0), (1.5, 1.5)]
    )
    def test_a_whole_number_reads_as_an_int_and_a_fraction_stays(
        self, value: float, tidied: float
    ) -> None:
        result = tidy(value)

        assert result == tidied
        assert isinstance(result, int) == float(tidied).is_integer()

    def test_frames_become_seconds_to_the_millisecond(self) -> None:
        assert seconds_of(97, 24) == 4.042
        assert seconds_of(48, 24) == 2
        assert isinstance(seconds_of(48, 24), int)

    def test_a_sum_that_drifts_in_the_last_digits_is_rounded_away(self) -> None:
        assert rounded_seconds(0.1 + 0.2) == 0.3

    def test_a_rate_of_zero_is_refused(self) -> None:
        with pytest.raises(ValueError, match="fps"):
            seconds_of(10, 0)


class TestClip:
    def test_a_placed_clip_lists_its_members_in_the_order_of_the_contract(self) -> None:
        clip = Clip("a", 0, 2, shot="s1", file="../a.mov", in_s=1)

        assert list(clip.as_dict()) == [
            "label",
            "shot",
            "start_s",
            "end_s",
            "file",
            "in_s",
            "state",
        ]

    def test_a_member_with_no_value_is_left_out_and_not_written_as_null(self) -> None:
        assert Clip("a", 0, 2).as_dict() == {
            "label": "a",
            "start_s": 0,
            "end_s": 2,
            "state": "placed",
        }

    def test_a_clip_that_ends_before_it_starts_is_refused(self) -> None:
        with pytest.raises(ValueError, match="before it starts"):
            Clip("a", 3, 2)

    def test_a_negative_time_is_refused(self) -> None:
        with pytest.raises(ValueError, match="start_s"):
            Clip("a", -1, 2)

    def test_a_gap_that_names_a_file_is_refused(self) -> None:
        with pytest.raises(ValueError, match="names no file"):
            Clip("a gap", 0, 2, state="gap", file="../a.mov")

    def test_an_unknown_state_is_refused(self) -> None:
        with pytest.raises(ValueError, match="state"):
            Clip("a", 0, 2, state="lost")  # type: ignore[arg-type]


class TestTrack:
    @pytest.mark.parametrize("name", ["V1", "V2", "A1", "A12"])
    def test_a_track_is_named_v_or_a_and_a_number_from_one(self, name: str) -> None:
        assert Track(name, ()).as_dict() == {"name": name, "clips": []}

    @pytest.mark.parametrize("name", ["V0", "A", "v1", "V01", "X1", "V1 ", ""])
    def test_any_other_name_is_refused(self, name: str) -> None:
        with pytest.raises(ValueError, match="track is named"):
            Track(name, ())


class TestNeedAndRender:
    def test_a_need_keeps_only_the_members_it_has(self) -> None:
        assert Need("error", "no picture", shot="s1").as_dict() == {
            "level": "error",
            "text": "no picture",
            "shot": "s1",
        }

    def test_a_level_the_page_does_not_know_is_refused(self) -> None:
        with pytest.raises(ValueError, match="level"):
            Need("fatal", "no picture")  # type: ignore[arg-type]

    def test_an_empty_text_is_refused(self) -> None:
        with pytest.raises(ValueError, match="text"):
            Need("note", "")

    def test_a_row_with_no_verdict_is_written_as_null(self) -> None:
        assert QcRow("gop", "not checked", None).as_dict() == {
            "name": "gop",
            "value": "not checked",
            "ok": None,
        }

    def test_a_verdict_that_is_no_boolean_is_refused(self) -> None:
        with pytest.raises(ValueError, match="ok"):
            QcRow("gop", "fine", 1)  # type: ignore[arg-type]

    def test_a_render_lists_its_rows(self) -> None:
        render = Render("../delivery/cut.mp4", (QcRow("size", "2 MB", True),))

        assert render.as_dict() == {
            "file": "../delivery/cut.mp4",
            "qc": [{"name": "size", "value": "2 MB", "ok": True}],
        }
