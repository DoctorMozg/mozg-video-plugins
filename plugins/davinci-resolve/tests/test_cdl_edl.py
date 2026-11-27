"""Colour decisions come back from an EDL as written, and a bad export is named, not guessed at."""

from __future__ import annotations

import dataclasses
import math
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest
from conftest import Studio
from dvrkit import cdl_edl
from dvrkit.cdl_edl import MATCH_TOLERANCE, Cdl, CdlReader, parse_edl
from dvrkit.errors import ResolveError
from resolve_fakes import FakeItem, FakeTimeline, as_api

# Cut from a real export: the first event, then a dissolve whose two lines belong to one event.
REAL_EDL = """\
TITLE: /tmp/colour.edl
FCM: NON-DROP FRAME

001  AX       V     C        00:00:03:06 00:00:04:25 01:00:00:00 01:00:01:19
M2   AX             000.0                00:00:03:06
*ASC_SOP (1.000000 1.000000 1.000000)(-0.007330 -0.007330 -0.007330)(1.000000 1.000000 1.000000)
*ASC_SAT 1.000000

004  AX       V     C        00:00:10:19 00:00:10:19 01:00:08:29 01:00:08:29
004  AX       V     D    006 00:00:12:18 00:00:15:17 01:00:08:29 01:00:11:28
M2   AX             060.0                00:00:12:18
*ASC_SOP (1.000000 1.000000 1.000000)(-0.021990 -0.021990 -0.021990)(1.000000 1.000000 1.000000)
*ASC_SAT 0.900000
"""
SAT = "*ASC_SAT 1"
FULL = Cdl(
    slope=(1.1, 1.2, 1.3), offset=(0.01, -0.02, 0.03), power=(0.9, 0.8, 0.7), saturation=0.85
)


def sop(offset: str = "0 0 0") -> str:
    return f"*ASC_SOP (1 1 1)({offset})(1 1 1)"


def lines(*parts: str) -> str:
    return "\n".join(parts) + "\n"


def clip(timeline: FakeTimeline, start: int, end: int, track: int = 1) -> FakeItem:
    first = timeline.GetStartFrame()
    item = FakeItem(timeline, "video", track, first + start, first + end, (0, end - start), "clip")
    timeline.add(item)
    return item


def stored(item: FakeItem, cdl: Cdl) -> None:
    assert item.SetCDL(cdl.as_resolve(1))


def read(studio: Studio, timeline: FakeTimeline) -> list[Cdl]:
    return CdlReader(studio.session).read(as_api(timeline))


@pytest.fixture
def timeline(studio: Studio) -> FakeTimeline:
    return studio.project.pool.CreateEmptyTimeline("graded")


@pytest.fixture
def scratch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The only place temporary folders can appear, so a leftover is easy to see."""
    folder = tmp_path / "scratch"
    folder.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    return folder


class TestParseEdl:
    def test_a_real_export_gives_one_decision_per_event_in_order(self) -> None:
        first, second = parse_edl(REAL_EDL)

        assert first == Cdl.shifted_by(-0.00733)
        assert second.offset == (-0.02199, -0.02199, -0.02199)
        assert second.saturation == pytest.approx(0.9)

    def test_a_dissolve_with_two_event_lines_is_still_one_decision(self) -> None:
        assert len(parse_edl(REAL_EDL)) == 2

    @pytest.mark.parametrize("text", ["", "\n", "TITLE: x\nFCM: NON-DROP FRAME\n", "   \n\t\n"])
    def test_an_edl_with_no_colour_lines_has_no_decisions(self, text: str) -> None:
        assert parse_edl(text) == []

    def test_channels_are_kept_apart(self) -> None:
        text = lines("*ASC_SOP (1.1 1.2 1.3)(0.01 0.02 0.03)(0.9 0.8 0.7)", "*ASC_SAT 1.0")

        (decision,) = parse_edl(text)

        assert decision.slope == (1.1, 1.2, 1.3)
        assert decision.offset == (0.01, 0.02, 0.03)
        assert decision.power == (0.9, 0.8, 0.7)

    @pytest.mark.parametrize("ending", ["\r\n", "\r"])
    def test_other_line_endings_are_read_the_same(self, ending: str) -> None:
        assert parse_edl(REAL_EDL.replace("\n", ending)) == parse_edl(REAL_EDL)

    def test_a_missing_final_newline_changes_nothing(self) -> None:
        assert parse_edl(REAL_EDL.rstrip("\n")) == parse_edl(REAL_EDL)

    def test_blank_lines_comments_and_other_lines_between_the_pair_are_skipped(self) -> None:
        text = lines(
            "TITLE: x",
            "",
            "* FROM CLIP NAME: a.mov",
            sop("0.5 0.5 0.5"),
            "",
            "* a note",
            "M2 AX",
            SAT,
        )

        assert parse_edl(text) == [Cdl.shifted_by(0.5)]

    @pytest.mark.parametrize(
        ("sop_line", "sat_line"),
        [
            ("* ASC_SOP (1 1 1)(0 0 0)(1 1 1)", "* ASC_SAT 1"),
            ("* NOTE *ASC_SOP (1 1 1)(0 0 0)(1 1 1)", "* NOTE *ASC_SAT 1"),
            ("M2 AX *ASC_SOP (1 1 1)(0 0 0)(1 1 1)", "M2 AX *ASC_SAT 1"),
        ],
    )
    def test_a_comment_that_only_mentions_the_keyword_is_not_a_decision(
        self, sop_line: str, sat_line: str
    ) -> None:
        assert parse_edl(lines(sop_line, sat_line)) == []

    def test_no_space_after_the_keyword_is_read(self) -> None:
        assert parse_edl(lines("*ASC_SOP(1 1 1)(0 0 0)(1 1 1)", SAT)) == [Cdl()]

    def test_tabs_between_the_parts_are_read(self) -> None:
        text = lines("*ASC_SOP\t(1\t1\t1)\t(0\t0\t0.25)\t(1 1 1)", "*ASC_SAT\t0.5\t")

        (decision,) = parse_edl(text)

        assert decision.offset == (0.0, 0.0, 0.25)
        assert decision.saturation == 0.5

    def test_spaces_between_the_groups_and_around_the_line_are_read(self) -> None:
        text = lines("  *ASC_SOP (1 1 1) (0 0 0) (1 1 1)   ", "\t*ASC_SAT 1  ")

        assert parse_edl(text) == [Cdl()]

    def test_negative_signed_and_scientific_numbers_are_read(self) -> None:
        text = lines("*ASC_SOP (1e0 +1.5 2E+0)(-1e-3 -0.5 .25)(1 1 1)", "*ASC_SAT 1e-1")

        (decision,) = parse_edl(text)

        assert decision.slope == (1.0, 1.5, 2.0)
        assert decision.offset == (-0.001, -0.5, 0.25)
        assert decision.saturation == pytest.approx(0.1)

    @pytest.mark.parametrize("bad", ["nan", "NaN", "inf", "-inf", "Infinity"])
    @pytest.mark.parametrize("group", [0, 1, 2])
    def test_a_value_that_is_not_finite_in_a_group_is_refused_with_its_line(
        self, bad: str, group: int
    ) -> None:
        groups = ["1 1 1", "0 0 0", "1 1 1"]
        groups[group] = f"1 {bad} 1"
        text = lines("TITLE: x", "*ASC_SOP " + "".join(f"({g})" for g in groups), SAT)

        with pytest.raises(
            ValueError, match=r"EDL line 2: .* is not three finite numbers"
        ) as raised:
            parse_edl(text)

        assert isinstance(raised.value.__cause__, ValueError)

    @pytest.mark.parametrize("bad", ["nan", "inf", "-inf"])
    def test_a_saturation_that_is_not_finite_is_refused_with_its_line(self, bad: str) -> None:
        with pytest.raises(
            ValueError, match=rf"EDL line 2: '{bad}' is not a finite number"
        ) as raised:
            parse_edl(lines(sop(), f"*ASC_SAT {bad}"))

        assert isinstance(raised.value.__cause__, ValueError)

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            (
                lines("*ASC_SOP (1 1)(0 0 0)(1 1 1)", SAT),
                "line 1: expected three numbers, got '1 1'",
            ),
            (
                lines("*ASC_SOP (1 1 1)(0 0 0 0)(1 1 1)", SAT),
                "line 1: expected three numbers, got '0 0 0 0'",
            ),
            (lines("*ASC_SOP ()(0 0 0)(1 1 1)", SAT), "line 1: expected three numbers, got ''"),
            (lines("*ASC_SOP (1 1 1)(0 x 0)(1 1 1)", SAT), "line 1: .* is not three finite"),
            (lines("*ASC_SOP (1,5 1 1)(0 0 0)(1 1 1)", SAT), "line 1: .* is not three finite"),
            (lines("*ASC_SOP (1 1 1)(0 0 0)(1 1 1abc)", SAT), "line 1: .* is not three finite"),
            (lines(SAT), "line 1: an ASC_SAT with no ASC_SOP"),
            (lines(sop(), SAT, SAT), "line 3: an ASC_SAT with no ASC_SOP"),
            (lines(sop(), sop(), SAT), "line 2: an ASC_SOP follows another"),
            (lines(sop()), "ends on an ASC_SOP"),
            (lines(sop(), SAT, sop()), "ends on an ASC_SOP"),
            (lines(sop(), "*ASC_SAT high"), "line 2: 'high' is not a finite number"),
        ],
    )
    def test_a_malformed_pair_is_named_with_its_line(self, text: str, message: str) -> None:
        with pytest.raises(ValueError, match=message):
            parse_edl(text)

    @pytest.mark.parametrize(
        "broken",
        [
            "*ASC_SOP (1 1 1)(0 0 0)",
            "*ASC_SOP ((1 1 1)(0 0 0)(1 1 1)",
            "*ASC_SOP (1 1 1)(0 0 0)(1 1 1) x",
            "*asc_sop (1 1 1)(0 0 0)(1 1 1)",
        ],
    )
    def test_a_sop_line_that_does_not_match_the_shape_is_not_a_decision(self, broken: str) -> None:
        with pytest.raises(ValueError, match="an ASC_SAT with no ASC_SOP"):
            parse_edl(lines(broken, SAT))

    @pytest.mark.parametrize(
        "sat",
        [
            "*ASC_SAT",
            "*ASC_SAT 1.0 2.0",
            "*ASC_SATURATION 1",
            "*ASC_SATURATION",
            "*ASC_SAT1",
            "*asc_sat 1",
            "* NOTE *ASC_SAT 1",
        ],
    )
    def test_a_sat_line_that_does_not_match_the_shape_leaves_the_pair_open(self, sat: str) -> None:
        with pytest.raises(ValueError, match="ends on an ASC_SOP"):
            parse_edl(lines(sop(), sat))

    def test_the_line_number_counts_every_line_including_blank_ones(self) -> None:
        text = lines("TITLE: x", "", "", "FCM: NON-DROP FRAME", "*ASC_SOP (1 1)(0 0 0)(1 1 1)", SAT)

        with pytest.raises(ValueError, match="EDL line 5:"):
            parse_edl(text)

    def test_the_line_number_is_the_same_for_windows_line_endings(self) -> None:
        text = lines("TITLE: x", "", "*ASC_SOP (1 1)(0 0 0)(1 1 1)", SAT).replace("\n", "\r\n")

        with pytest.raises(ValueError, match="EDL line 3:"):
            parse_edl(text)

    def test_many_events_come_back_in_order(self) -> None:
        text = "".join(lines(sop(f"{i / 100} 0 0"), SAT) for i in range(100))

        decisions = parse_edl(text)

        assert [d.offset[0] for d in decisions] == [i / 100 for i in range(100)]

    @pytest.mark.parametrize("bad", [None, 5, b"*ASC_SAT 1"])
    def test_an_edl_that_is_not_text_is_refused(self, bad: object) -> None:
        with pytest.raises(ValueError, match="the EDL must be text"):
            parse_edl(cast("str", bad))


class TestCdl:
    def test_a_decision_made_of_nothing_is_the_identity(self) -> None:
        assert Cdl() == Cdl(
            slope=(1.0, 1.0, 1.0), offset=(0.0, 0.0, 0.0), power=(1.0, 1.0, 1.0), saturation=1.0
        )

    def test_an_exposure_shifts_all_three_channels_and_nothing_else(self) -> None:
        shifted = Cdl.shifted_by(-0.0147)

        assert shifted.offset == (-0.0147, -0.0147, -0.0147)
        assert (shifted.slope, shifted.power, shifted.saturation) == (
            Cdl().slope,
            Cdl().power,
            Cdl().saturation,
        )

    def test_it_is_handed_to_resolve_as_strings_of_six_decimals_on_the_asked_node(self) -> None:
        sent = Cdl.shifted_by(-0.0146585).as_resolve(1)

        assert sent == {
            "NodeIndex": 1,
            "Slope": "1.000000 1.000000 1.000000",
            "Offset": "-0.014658 -0.014658 -0.014658",
            "Power": "1.000000 1.000000 1.000000",
            "Saturation": 1.0,
        }

    def test_the_node_is_the_one_asked_for(self) -> None:
        assert Cdl().as_resolve(3)["NodeIndex"] == 3

    def test_a_channel_set_apart_keeps_its_own_group(self) -> None:
        sent = FULL.as_resolve(1)

        assert (sent["Slope"], sent["Offset"], sent["Power"], sent["Saturation"]) == (
            "1.100000 1.200000 1.300000",
            "0.010000 -0.020000 0.030000",
            "0.900000 0.800000 0.700000",
            0.85,
        )

    def test_what_is_sent_is_what_a_parsed_export_of_it_compares_equal_to(self) -> None:
        sent = Cdl.shifted_by(-0.0146585).as_resolve(1)
        text = lines(
            f"*ASC_SOP ({sent['Slope']})({sent['Offset']})({sent['Power']})",
            f"*ASC_SAT {sent['Saturation']}",
        )

        (read_back,) = parse_edl(text)

        assert Cdl.shifted_by(-0.0146585).differences(read_back) == []

    def test_whole_numbers_are_taken_as_values(self) -> None:
        assert (
            Cdl(slope=(1, 1, 1), saturation=1).as_resolve(1)["Slope"]
            == "1.000000 1.000000 1.000000"
        )

    @pytest.mark.parametrize("node", [0, -1, 1.0, True, "1", None])
    def test_a_node_index_that_is_not_a_positive_whole_number_is_refused(
        self, node: object
    ) -> None:
        with pytest.raises(ValueError, match="node_index counts from 1"):
            Cdl().as_resolve(cast("int", node))

    @pytest.mark.parametrize("field", ["slope", "offset", "power"])
    @pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
    def test_a_group_with_a_value_that_is_not_finite_is_refused(
        self, field: str, bad: float
    ) -> None:
        changes: dict[str, Any] = {field: (1.0, bad, 1.0)}

        with pytest.raises(ValueError, match=rf"{field} must be a tuple of three finite numbers"):
            dataclasses.replace(Cdl(), **changes)

    @pytest.mark.parametrize(
        "bad", [(1.0, 1.0), (1.0, 1.0, 1.0, 1.0), [1.0, 1.0, 1.0], "abc", None]
    )
    def test_a_group_that_is_not_a_tuple_of_three_is_refused(self, bad: object) -> None:
        with pytest.raises(ValueError, match="slope must be a tuple of three finite numbers"):
            Cdl(slope=cast("Any", bad))

    @pytest.mark.parametrize("bad", [("a", "b", "c"), (1.0, None, 1.0), (1.0, True, 1.0)])
    def test_a_group_with_a_value_that_is_not_a_number_is_refused(self, bad: object) -> None:
        with pytest.raises(ValueError, match="offset must be a tuple of three finite numbers"):
            Cdl(offset=cast("Any", bad))

    @pytest.mark.parametrize("bad", [math.nan, math.inf, "1", None, True])
    def test_a_saturation_that_is_not_a_finite_number_is_refused(self, bad: object) -> None:
        with pytest.raises(ValueError, match="saturation must be a finite number"):
            Cdl(saturation=cast("float", bad))

    def test_an_exposure_that_is_not_a_finite_number_is_refused(self) -> None:
        with pytest.raises(ValueError, match="offset must be a tuple of three finite numbers"):
            Cdl.shifted_by(math.nan)

    def test_a_decision_cannot_be_changed_and_can_be_a_set_member(self) -> None:
        decision = Cdl.shifted_by(0.1)

        with pytest.raises(dataclasses.FrozenInstanceError):
            decision.saturation = 0.5  # type: ignore[misc]
        assert len({decision, Cdl.shifted_by(0.1), Cdl()}) == 2


class TestDifferences:
    def test_the_same_decision_differs_in_nothing(self) -> None:
        assert Cdl.shifted_by(-0.01).differences(Cdl.shifted_by(-0.01)) == []

    def test_a_gap_inside_the_precision_of_an_edl_is_not_a_difference(self) -> None:
        close = Cdl.shifted_by(-0.01 + MATCH_TOLERANCE / 2)

        assert Cdl.shifted_by(-0.01).differences(close) == []

    def test_a_gap_beyond_it_is_named_by_its_group(self) -> None:
        far = Cdl.shifted_by(-0.01 + 2 * MATCH_TOLERANCE)

        (found,) = Cdl.shifted_by(-0.01).differences(far)

        assert found.startswith("offset ")

    def test_a_gap_of_exactly_the_tolerance_is_not_a_difference(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(cdl_edl, "MATCH_TOLERANCE", 0.25)

        assert Cdl().differences(Cdl(offset=(0.25, 0.0, 0.0))) == []
        assert len(Cdl().differences(Cdl(offset=(0.5, 0.0, 0.0)))) == 1

    def test_the_tolerance_is_a_millionth(self) -> None:
        assert MATCH_TOLERANCE == 1e-6

    def test_every_group_that_differs_is_listed(self) -> None:
        other = Cdl(
            slope=(1.1, 1.0, 1.0), offset=(0.1, 0.0, 0.0), power=(1.0, 0.9, 1.0), saturation=0.8
        )

        names = [line.split()[0] for line in Cdl().differences(other)]

        assert names == ["slope", "offset", "power", "saturation"]

    def test_one_channel_off_is_enough(self) -> None:
        other = Cdl(offset=(0.0, 0.0, 0.01))

        assert [line.split()[0] for line in Cdl().differences(other)] == ["offset"]

    def test_a_difference_shows_both_sides_at_six_decimals_mine_first(self) -> None:
        other = Cdl(offset=(0.1, 0.0, 0.0), saturation=0.8)

        assert Cdl().differences(other) == [
            "offset 0.000000 0.000000 0.000000 against 0.100000 0.000000 0.000000",
            "saturation 1.000000 against 0.800000",
        ]

    def test_it_does_not_matter_which_decision_asks(self) -> None:
        other = Cdl(power=(0.9, 1.0, 1.0))

        assert [d.split()[0] for d in Cdl().differences(other)] == [
            d.split()[0] for d in other.differences(Cdl())
        ]

    @pytest.mark.parametrize("bad", [None, 1.0, (1, 1, 1), {"offset": 0}])
    def test_something_that_is_not_a_decision_is_refused(self, bad: object) -> None:
        with pytest.raises(ValueError, match="differences compares with another Cdl"):
            Cdl().differences(cast("Cdl", bad))


class TestCdlReader:
    def test_an_untouched_clip_reads_as_the_identity(
        self, studio: Studio, timeline: FakeTimeline
    ) -> None:
        clip(timeline, 0, 30)

        assert read(studio, timeline) == [Cdl()]

    def test_what_set_cdl_stored_comes_back_per_clip_in_timeline_order(
        self, studio: Studio, timeline: FakeTimeline
    ) -> None:
        late = clip(timeline, 30, 60)
        early = clip(timeline, 0, 30)
        stored(early, Cdl.shifted_by(-0.02))
        stored(late, Cdl.shifted_by(-0.05))

        decisions = read(studio, timeline)

        assert [decision.offset[0] for decision in decisions] == [-0.02, -0.05]

    def test_every_group_and_the_saturation_survive_the_round_trip(
        self, studio: Studio, timeline: FakeTimeline
    ) -> None:
        stored(clip(timeline, 0, 30), FULL)

        assert read(studio, timeline) == [FULL]

    def test_a_value_comes_back_at_the_six_decimals_an_edl_carries(
        self, studio: Studio, timeline: FakeTimeline
    ) -> None:
        stored(clip(timeline, 0, 30), Cdl.shifted_by(-0.0146585))

        (decision,) = read(studio, timeline)

        assert decision == Cdl.shifted_by(-0.014658)
        assert Cdl.shifted_by(-0.0146585).differences(decision) == []

    @pytest.mark.parametrize("rate", [23.976, 24.0, 25.0, 30.0])
    def test_decisions_read_the_same_at_any_frame_rate(
        self, make_studio: Callable[..., Studio], rate: float
    ) -> None:
        studio = make_studio(rate)
        graded = studio.project.pool.CreateEmptyTimeline("graded")
        stored(clip(graded, 0, 30), Cdl.shifted_by(-0.02))
        clip(graded, 30, 60)

        assert read(studio, graded) == [Cdl.shifted_by(-0.02), Cdl()]

    def test_a_timeline_with_no_clips_has_no_decisions(
        self, studio: Studio, timeline: FakeTimeline
    ) -> None:
        assert read(studio, timeline) == []

    def test_many_clips_come_back_in_order(self, studio: Studio, timeline: FakeTimeline) -> None:
        for number in range(40):
            stored(clip(timeline, number * 10, number * 10 + 10), Cdl.shifted_by(number / 100))

        decisions = read(studio, timeline)

        assert [d.offset[0] for d in decisions] == [n / 100 for n in range(40)]

    def test_a_call_answered_true_that_stored_nothing_reads_as_the_identity(
        self, studio: Studio, timeline: FakeTimeline
    ) -> None:
        item = clip(timeline, 0, 30)
        item.ignore.add("CDL")
        stored(item, Cdl.shifted_by(-0.02))

        assert read(studio, timeline) == [Cdl()]

    def test_transitions_are_not_events(self, studio: Studio, timeline: FakeTimeline) -> None:
        first = clip(timeline, 0, 30)
        clip(timeline, 30, 60)
        first.AddTransition(
            {"type": "Cross Dissolve", "position": "end", "alignment": "center", "duration": 6}
        )

        assert len(read(studio, timeline)) == 2

    def test_only_the_first_video_track_is_in_an_edl(
        self, studio: Studio, timeline: FakeTimeline
    ) -> None:
        timeline.AddTrack("video")
        stored(clip(timeline, 0, 30), Cdl.shifted_by(-0.02))
        stored(clip(timeline, 0, 30, track=2), Cdl.shifted_by(-0.5))

        assert read(studio, timeline) == [Cdl.shifted_by(-0.02)]

    def test_audio_items_are_not_events(self, studio: Studio, timeline: FakeTimeline) -> None:
        first = timeline.GetStartFrame()
        timeline.add(FakeItem(timeline, "audio", 1, first, first + 30, (0, 30), "music"))
        clip(timeline, 0, 30)

        assert read(studio, timeline) == [Cdl()]

    def test_a_timeline_is_read_while_another_one_stays_open(
        self, studio: Studio, timeline: FakeTimeline
    ) -> None:
        stored(clip(timeline, 0, 30), Cdl.shifted_by(-0.02))
        other = studio.project.pool.CreateEmptyTimeline("other")
        clip(other, 0, 30)

        assert read(studio, timeline) == [Cdl.shifted_by(-0.02)]
        assert studio.project.current is other

    def test_the_export_asks_for_an_edl_with_colour_decisions_into_a_scratch_folder(
        self, studio: Studio, timeline: FakeTimeline, scratch: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(studio.resolve, "EXPORT_EDL", 7.0)
        monkeypatch.setattr(studio.resolve, "EXPORT_CDL", 8.0)
        asked: list[tuple[str, float, float]] = []

        def export(path: str, kind: float, subtype: float) -> bool:
            asked.append((path, kind, subtype))
            Path(path).write_text("TITLE: x\n")
            return True

        monkeypatch.setattr(timeline, "Export", export)

        read(studio, timeline)

        ((path, kind, subtype),) = asked
        assert (kind, subtype) == (7.0, 8.0)
        assert Path(path).parent.parent == scratch
        assert Path(path).parent.name.startswith("cdl-edl-")
        assert Path(path).name == "colour.edl"

    def test_no_scratch_files_are_left_behind(
        self, studio: Studio, timeline: FakeTimeline, scratch: Path
    ) -> None:
        clip(timeline, 0, 30)

        read(studio, timeline)

        assert list(scratch.iterdir()) == []

    def test_no_scratch_files_are_left_behind_when_the_edl_cannot_be_read(
        self, studio: Studio, timeline: FakeTimeline, scratch: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(timeline, "Export", self.write(SAT))

        with pytest.raises(ResolveError, match="could not be read"):
            read(studio, timeline)

        assert list(scratch.iterdir()) == []

    def test_no_scratch_files_are_left_behind_when_the_export_is_refused(
        self, studio: Studio, timeline: FakeTimeline, scratch: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(timeline, "Export", lambda *_: False)

        with pytest.raises(ResolveError, match="refused to export"):
            read(studio, timeline)

        assert list(scratch.iterdir()) == []

    @staticmethod
    def write(text: str | bytes) -> Callable[..., bool]:
        """An Export that writes the given content instead of the fake's EDL."""

        def export(path: str, *_: object) -> bool:
            if isinstance(text, bytes):
                Path(path).write_bytes(text)
            else:
                Path(path).write_text(text)
            return True

        return export

    def test_a_refused_export_is_named(
        self, studio: Studio, timeline: FakeTimeline, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(timeline, "Export", lambda *_: False)

        with pytest.raises(ResolveError, match="Resolve refused to export the EDL of 'graded'"):
            read(studio, timeline)

    def test_an_export_that_wrote_no_file_is_named(
        self, studio: Studio, timeline: FakeTimeline, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(timeline, "Export", lambda *_: True)

        with pytest.raises(ResolveError, match="export of 'graded' but wrote no file"):
            read(studio, timeline)

    def test_an_export_that_made_a_folder_instead_of_a_file_is_named(
        self, studio: Studio, timeline: FakeTimeline, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def make_folder(path: str, *_: object) -> bool:
            Path(path).mkdir()
            return True

        monkeypatch.setattr(timeline, "Export", make_folder)

        with pytest.raises(ResolveError, match="but wrote no file"):
            read(studio, timeline)

    @pytest.mark.parametrize("content", ["", "\n\n", "  \t\n"])
    def test_an_export_that_wrote_an_empty_file_is_named(
        self, studio: Studio, timeline: FakeTimeline, monkeypatch: pytest.MonkeyPatch, content: str
    ) -> None:
        monkeypatch.setattr(timeline, "Export", self.write(content))

        with pytest.raises(ResolveError, match="but wrote an empty file"):
            read(studio, timeline)

    def test_a_file_that_cannot_be_read_is_named_with_the_reason(
        self, studio: Studio, timeline: FakeTimeline, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        real = Path.read_text

        def deny(path: Path, encoding: str | None = None, errors: str | None = None) -> str:
            if path.suffix == ".edl":
                raise PermissionError("denied")
            return real(path, encoding=encoding, errors=errors)

        monkeypatch.setattr(Path, "read_text", deny)
        clip(timeline, 0, 30)

        with pytest.raises(
            ResolveError, match="the EDL of 'graded' could not be read: denied"
        ) as raised:
            read(studio, timeline)

        assert isinstance(raised.value.__cause__, PermissionError)

    def test_a_file_that_does_not_parse_is_named_with_its_line(
        self, studio: Studio, timeline: FakeTimeline, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(timeline, "Export", self.write(f"{SAT}\n"))

        with pytest.raises(ResolveError, match="could not be read: EDL line 1") as raised:
            read(studio, timeline)

        assert isinstance(raised.value.__cause__, ValueError)

    def test_a_clip_name_that_is_not_valid_utf8_does_not_stop_the_read(
        self, studio: Studio, timeline: FakeTimeline, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        content = b"TITLE: \xff\xfe\n* FROM CLIP NAME: \xc3\x28.mov\n" + lines(sop(), SAT).encode()
        monkeypatch.setattr(timeline, "Export", self.write(content))

        assert read(studio, timeline) == [Cdl()]

    def test_a_parse_failure_is_logged_with_the_timeline_name(
        self,
        studio: Studio,
        timeline: FakeTimeline,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        monkeypatch.setattr(timeline, "Export", self.write(f"{SAT}\n"))

        with caplog.at_level("ERROR", logger="dvrkit.cdl_edl"), pytest.raises(ResolveError):
            read(studio, timeline)

        assert "the EDL of 'graded' could not be read" in caplog.text

    def test_the_number_of_decisions_is_logged(
        self, studio: Studio, timeline: FakeTimeline, caplog: pytest.LogCaptureFixture
    ) -> None:
        clip(timeline, 0, 30)
        clip(timeline, 30, 60)

        with caplog.at_level("INFO", logger="dvrkit.cdl_edl"):
            read(studio, timeline)

        assert "2 colour decisions read from 'graded'" in caplog.text

    def test_no_timeline_is_refused(self, studio: Studio) -> None:
        with pytest.raises(ValueError, match="read needs a timeline, got None"):
            CdlReader(studio.session).read(cast("Any", None))
