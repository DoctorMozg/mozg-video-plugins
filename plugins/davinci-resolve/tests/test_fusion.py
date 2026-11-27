"""Fusion calls: every write is read back, and one that did not take names the tool."""

from __future__ import annotations

import math
from typing import cast

import pytest
from dvrkit import fusion
from dvrkit.errors import ResolveError
from dvrkit.fusion import (
    FLOAT32,
    add_tool,
    animate,
    connect,
    find_tool,
    paint_background,
    prepare_tool,
    put,
    put_all,
    tool_name,
)
from resolve_fakes import FakeComp, FakeTool

Keys = list[tuple[int, float]]


def no_pause(_: float) -> None:
    return None


def bad_keys(*keys: object) -> Keys:
    """Keys the type checker would refuse, to reach the run-time checks."""
    return cast("Keys", list(keys))


class SpikyTool(FakeTool):
    """A tool whose curve overshoots at one frame only, as smoothing can between keys."""

    def __init__(self, spike_frame: int, spike: float) -> None:
        super().__init__("TextPlus", "Spiky")
        self.spike_frame = spike_frame
        self.spike = spike

    def GetInput(self, name: str, time: float | None = None) -> object:
        found = super().GetInput(name, time)
        if time is not None and int(time) == self.spike_frame and isinstance(found, float):
            return found + self.spike
        return found


class OddTool(FakeTool):
    """A tool that answers something that is not a number for one frame of its curve."""

    def __init__(self, odd_frame: int, answer: object) -> None:
        super().__init__("TextPlus", "Odd")
        self.odd_frame = odd_frame
        self.answer = answer

    def GetInput(self, name: str, time: float | None = None) -> object:
        if time is not None and int(time) == self.odd_frame:
            return self.answer
        return super().GetInput(name, time)


@pytest.fixture
def tool() -> FakeTool:
    return FakeTool("TextPlus", "Caption")


@pytest.fixture
def comp() -> FakeComp:
    return FakeComp()


@pytest.fixture
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    """The helpers that retry a write on their own use the real pause; this makes it instant."""
    monkeypatch.setattr(fusion, "PUT_PAUSE_S", 0.0)


class TestPut:
    def test_a_number_text_and_point_are_read_back_as_written(self, tool: FakeTool) -> None:
        put(tool, "Size", 0.18)
        put(tool, "StyledText", "HOLD THIS")
        put(tool, "Center", [0.5, 0.42])

        assert tool.GetInput("Size") == 0.18
        assert tool.GetInput("StyledText") == "HOLD THIS"
        assert tool.GetInput("Center") == {1: 0.5, 2: 0.42}

    def test_a_tuple_is_a_point_too(self, tool: FakeTool) -> None:
        put(tool, "Center", (0.25, 0.75))

        assert tool.GetInput("Center") == {1: 0.25, 2: 0.75}

    def test_a_point_of_one_part_is_taken(self, tool: FakeTool) -> None:
        put(tool, "Angle", [0.5])

        assert tool.GetInput("Angle") == {1: 0.5}

    def test_a_whole_number_and_a_flag_are_taken(self, tool: FakeTool) -> None:
        put(tool, "Depth", 4)
        put(tool, "Enabled1", True)

        assert tool.GetInput("Depth") == 4
        assert tool.GetInput("Enabled1") is True

    def test_a_write_that_is_swallowed_a_few_times_is_repeated_until_it_takes(
        self, tool: FakeTool
    ) -> None:
        tool.swallow["Thickness2"] = 3

        put(tool, "Thickness2", 0.06, pause=no_pause)

        assert tool.GetInput("Thickness2") == 0.06
        assert tool.swallow["Thickness2"] == 0

    def test_a_write_that_never_takes_names_the_tool_input_and_value(self, tool: FakeTool) -> None:
        tool.swallow["Thickness2"] = 99

        with pytest.raises(
            ResolveError,
            match=r"Caption: Thickness2 did not take 0\.06 in 10 tries, it reads None",
        ):
            put(tool, "Thickness2", 0.06, pause=no_pause)

    def test_a_refused_write_is_repeated_and_then_reported(self, tool: FakeTool) -> None:
        tool.refuse.add("Size")

        with pytest.raises(ResolveError, match=r"Caption: Size did not take 1\.0"):
            put(tool, "Size", 1.0, pause=no_pause)

    def test_a_write_that_takes_on_the_tenth_try_is_accepted(self, tool: FakeTool) -> None:
        tool.swallow["Size"] = 9

        put(tool, "Size", 1.0, pause=no_pause)

        assert tool.GetInput("Size") == 1.0

    def test_exactly_ten_writes_are_made_before_giving_up(self, tool: FakeTool) -> None:
        tool.swallow["Size"] = 99

        with pytest.raises(ResolveError, match="did not take"):
            put(tool, "Size", 1.0, pause=no_pause)

        assert tool.swallow["Size"] == 89

    def test_the_pause_between_tries_is_a_fiftieth_of_a_second(self, tool: FakeTool) -> None:
        pauses: list[float] = []
        tool.swallow["Size"] = 2

        put(tool, "Size", 1.0, pause=pauses.append)

        assert pauses == [0.02, 0.02]

    def test_a_write_that_took_at_once_does_not_pause(self, tool: FakeTool) -> None:
        pauses: list[float] = []

        put(tool, "Size", 1.0, pause=pauses.append)

        assert pauses == []

    def test_there_is_no_pause_after_the_last_try(self, tool: FakeTool) -> None:
        pauses: list[float] = []
        tool.swallow["Size"] = 99

        with pytest.raises(ResolveError, match="did not take"):
            put(tool, "Size", 1.0, pause=pauses.append)

        assert len(pauses) == 9

    @pytest.mark.parametrize(
        ("stored", "taken"),
        [(0.18 + 5e-5, True), (0.18 - 5e-5, True), (0.18 + 2e-4, False), (0.18 - 2e-4, False)],
    )
    def test_a_value_counts_as_taken_within_a_ten_thousandth(
        self, tool: FakeTool, stored: float, taken: bool
    ) -> None:
        tool.inputs["Size"] = stored
        tool.swallow["Size"] = 99

        if taken:
            put(tool, "Size", 0.18, pause=no_pause)
        else:
            with pytest.raises(ResolveError, match="did not take"):
                put(tool, "Size", 0.18, pause=no_pause)

    def test_a_difference_of_exactly_the_tolerance_is_still_taken(
        self, tool: FakeTool, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(fusion, "VALUE_TOLERANCE", 0.25)
        tool.inputs["Size"] = 0.75
        tool.swallow["Size"] = 99

        put(tool, "Size", 0.5, pause=no_pause)

    def test_a_number_that_reads_back_as_text_is_not_taken(self, tool: FakeTool) -> None:
        tool.inputs["Size"] = "0.5"
        tool.swallow["Size"] = 99

        with pytest.raises(ResolveError, match=r"it reads '0\.5'"):
            put(tool, "Size", 0.5, pause=no_pause)

    def test_text_that_reads_back_as_a_number_is_not_taken(self, tool: FakeTool) -> None:
        tool.inputs["StyledText"] = 5
        tool.swallow["StyledText"] = 99

        with pytest.raises(ResolveError, match="did not take 'HOLD'"):
            put(tool, "StyledText", "HOLD", pause=no_pause)

    def test_a_number_never_stands_in_for_the_text_that_spells_it(self, tool: FakeTool) -> None:
        tool.inputs["StyledText"] = 5
        tool.swallow["StyledText"] = 99

        with pytest.raises(ResolveError, match="did not take '5'"):
            put(tool, "StyledText", "5", pause=no_pause)

    def test_a_flag_is_compared_exactly_not_within_the_tolerance(self, tool: FakeTool) -> None:
        tool.inputs["Enabled"] = 1.00005
        tool.swallow["Enabled"] = 99

        with pytest.raises(ResolveError, match="did not take True"):
            put(tool, "Enabled", True, pause=no_pause)

    def test_a_flag_that_reads_back_does_not_stand_in_for_a_number(self, tool: FakeTool) -> None:
        tool.inputs["Size"] = True
        tool.swallow["Size"] = 99

        with pytest.raises(ResolveError, match="did not take 1 in"):
            put(tool, "Size", 1, pause=no_pause)

    def test_a_value_of_another_kind_must_read_back_equal(self, tool: FakeTool) -> None:
        tool.inputs["Mask"] = 5
        tool.swallow["Mask"] = 99

        with pytest.raises(ResolveError, match="did not take None"):
            put(tool, "Mask", None, pause=no_pause)

    @pytest.mark.parametrize("stored", ["hold", "HOLD ", " HOLD", "HOLD\n"])
    def test_text_is_compared_exactly(self, tool: FakeTool, stored: str) -> None:
        tool.inputs["StyledText"] = stored
        tool.swallow["StyledText"] = 99

        with pytest.raises(ResolveError, match="did not take 'HOLD'"):
            put(tool, "StyledText", "HOLD", pause=no_pause)

    def test_a_point_that_reads_back_as_a_number_is_not_taken(self, tool: FakeTool) -> None:
        tool.inputs["Center"] = 0.5
        tool.swallow["Center"] = 99

        with pytest.raises(ResolveError, match="did not take"):
            put(tool, "Center", [0.5, 0.4], pause=no_pause)

    def test_a_point_with_the_wrong_second_part_is_not_taken(self, tool: FakeTool) -> None:
        tool.inputs["Center"] = [0.5, 0.9]
        tool.swallow["Center"] = 99

        with pytest.raises(ResolveError, match="did not take"):
            put(tool, "Center", [0.5, 0.4], pause=no_pause)

    def test_a_point_with_a_part_missing_is_not_taken(self, tool: FakeTool) -> None:
        tool.inputs["Center"] = [0.5, 0.4]
        tool.swallow["Center"] = 99

        with pytest.raises(ResolveError, match="did not take"):
            put(tool, "Center", [0.5, 0.4, 0.3], pause=no_pause)

    @pytest.mark.parametrize("name", ["", "   ", "\t\n"])
    def test_a_blank_input_name_is_refused_before_anything_is_written(
        self, tool: FakeTool, name: str
    ) -> None:
        with pytest.raises(ValueError, match="an input name must be a non-empty text"):
            put(tool, name, 1.0, pause=no_pause)

        assert tool.inputs == {}

    def test_an_input_name_that_is_not_text_is_refused(self, tool: FakeTool) -> None:
        with pytest.raises(ValueError, match="got 5"):
            put(tool, cast("str", 5), 1.0, pause=no_pause)

    @pytest.mark.parametrize(
        "value", [math.nan, math.inf, -math.inf, [0.5, math.nan], (math.inf, 0.0)]
    )
    def test_a_number_that_could_never_read_back_is_refused_before_any_write(
        self, tool: FakeTool, value: object
    ) -> None:
        with pytest.raises(ValueError, match="would never read back as written"):
            put(tool, "Size", value, pause=no_pause)

        assert tool.inputs == {}

    @pytest.mark.parametrize("value", [[], (), ["a", "b"], [0.5, True], [[1, 2]]])
    def test_a_point_that_is_not_made_of_numbers_is_refused_before_any_write(
        self, tool: FakeTool, value: object
    ) -> None:
        with pytest.raises(ValueError, match="a point holds at least one number"):
            put(tool, "Center", value, pause=no_pause)

        assert tool.inputs == {}

    @pytest.mark.parametrize("swallowed", [1, 2, 9])
    def test_a_retry_is_logged_with_its_try_count_and_a_clean_write_is_not(
        self, tool: FakeTool, caplog: pytest.LogCaptureFixture, swallowed: int
    ) -> None:
        tool.swallow["Size"] = swallowed
        with caplog.at_level("DEBUG", logger="dvrkit.fusion"):
            put(tool, "Size", 1.0, pause=no_pause)
            put(tool, "Other", 1.0, pause=no_pause)

        assert [record.getMessage() for record in caplog.records] == [
            f"Caption: Size took {swallowed + 1} tries"
        ]


class TestPutAll:
    def test_every_input_is_written_in_order(self, tool: FakeTool) -> None:
        put_all(tool, {"A": 1.0, "B": "x", "C": [0.1, 0.2]})

        assert list(tool.inputs) == ["A", "B", "C"]
        assert tool.GetInput("C") == {1: 0.1, 2: 0.2}

    def test_an_empty_mapping_writes_nothing(self, tool: FakeTool) -> None:
        put_all(tool, {})

        assert tool.inputs == {}

    def test_a_value_that_could_never_read_back_stops_the_call_before_any_write(
        self, tool: FakeTool
    ) -> None:
        with pytest.raises(ValueError, match="B: nan would never read back"):
            put_all(tool, {"A": 1.0, "B": math.nan})

        assert tool.inputs == {}

    def test_a_blank_name_stops_the_call_before_any_write(self, tool: FakeTool) -> None:
        with pytest.raises(ValueError, match="an input name must be a non-empty text"):
            put_all(tool, {"A": 1.0, " ": 2.0})

        assert tool.inputs == {}

    def test_an_input_that_never_takes_is_named_and_the_ones_before_it_stay_written(
        self, tool: FakeTool, quick: None
    ) -> None:
        tool.swallow["B"] = 99

        with pytest.raises(ResolveError, match=r"Caption: B did not take 2\.0"):
            put_all(tool, {"A": 1.0, "B": 2.0, "C": 3.0})

        assert tool.inputs == {"A": 1.0}


class TestAnimate:
    def test_every_key_reads_back_and_frame_zero_holds_the_first_value(
        self, tool: FakeTool
    ) -> None:
        animate(tool, "Blend", [(105, 0.0), (106, 1.0), (154, 1.0), (157, 0.0)])

        assert [tool.GetInput("Blend", f) for f in (0, 105, 106, 154, 157)] == [
            0.0,
            0.0,
            1.0,
            1.0,
            0.0,
        ]

    def test_the_curve_is_flat_before_the_first_key(self, tool: FakeTool) -> None:
        animate(tool, "Size", [(10, 1.15), (16, 1.0)])

        assert tool.GetInput("Size", 3) == 1.15

    def test_one_key_is_a_constant(self, tool: FakeTool) -> None:
        animate(tool, "Blend", [(5, 0.5)])

        assert [tool.GetInput("Blend", f) for f in (0, 5, 9)] == [0.5, 0.5, 0.5]

    def test_a_first_key_at_frame_zero_is_fine(self, tool: FakeTool) -> None:
        animate(tool, "Blend", [(0, 0.25), (10, 0.75)])

        assert (tool.GetInput("Blend", 0), tool.GetInput("Blend", 10)) == (0.25, 0.75)

    def test_whole_numbers_are_taken_as_values(self, tool: FakeTool) -> None:
        animate(tool, "Blend", [(1, 0), (2, 1)])

        assert tool.GetInput("Blend", 2) == 1

    def test_the_first_value_is_written_before_the_modifier_so_frame_zero_holds_it(
        self, tool: FakeTool
    ) -> None:
        animate(tool, "Blend", [(10, 0.3), (20, 0.9)])

        assert tool.keys["Blend"][0] == 0.3

    def test_a_first_value_that_never_takes_stops_before_any_key_is_planted(
        self, tool: FakeTool, quick: None
    ) -> None:
        tool.swallow["Blend"] = 99

        with pytest.raises(ResolveError, match=r"Caption: Blend did not take 0\.0"):
            animate(tool, "Blend", [(10, 0.0), (20, 1.0)])

        assert tool.keys == {}

    def test_a_planted_key_with_the_wrong_value_is_caught_at_frame_zero(
        self, tool: FakeTool
    ) -> None:
        tool.defaults["Blend"] = 1.0
        tool.keys_default_at_zero = True

        with pytest.raises(
            ResolveError, match=r"Caption: Blend reads 1\.0 at frame 0, expected 0\.0"
        ):
            animate(tool, "Blend", [(105, 0.0), (106, 1.0)])

    def test_a_planted_key_that_equals_the_first_value_is_harmless(self, tool: FakeTool) -> None:
        tool.defaults["Blend"] = 0.0
        tool.keys_default_at_zero = True

        animate(tool, "Blend", [(105, 0.0), (106, 1.0)])

        assert tool.GetInput("Blend", 105) == 0.0

    @pytest.mark.parametrize("frame", [10, 20, 30])
    def test_a_wrong_value_at_any_key_is_caught_wherever_the_key_sits(self, frame: int) -> None:
        spiky = SpikyTool(spike_frame=frame, spike=0.4)

        with pytest.raises(
            ResolveError, match=rf"Spiky: Blend reads 0\.9.* at frame {frame}, expected 0\.5"
        ):
            animate(spiky, "Blend", [(10, 0.5), (20, 0.5), (30, 0.5)])

    def test_a_curve_that_did_not_take_its_keys_is_caught(
        self, tool: FakeTool, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        original = tool.SetInput

        def drop_keys(name: str, value: object, time: float | None = None) -> bool:
            return True if time is not None else original(name, value, time)

        monkeypatch.setattr(tool, "SetInput", drop_keys)

        with pytest.raises(ResolveError, match=r"Blend reads 0\.0 at frame 11, expected 1\.0"):
            animate(tool, "Blend", [(10, 0.0), (11, 1.0)])

    def test_a_modifier_that_was_not_added_shows_in_the_read_back(
        self, tool: FakeTool, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(tool, "AddModifier", lambda name, modifier: False)

        with pytest.raises(ResolveError, match=r"Blend reads 1\.0 at frame 0, expected 0\.0"):
            animate(tool, "Blend", [(10, 0.0), (11, 1.0)])

    def test_smoothing_that_bulges_past_the_range_is_caught_between_the_keys(
        self, tool: FakeTool
    ) -> None:
        tool.bulge = 0.2

        with pytest.raises(
            ResolveError, match=r"Blend reads 1\.2.* at frame 11, outside 0\.0\.\.1\.0"
        ):
            animate(tool, "Blend", [(10, 1.0), (14, 1.0)], within=(0.0, 1.0))

    @pytest.mark.parametrize("frame", [11, 15, 19])
    def test_an_overshoot_at_any_frame_between_the_keys_is_caught(self, frame: int) -> None:
        spiky = SpikyTool(spike_frame=frame, spike=0.9)

        with pytest.raises(
            ResolveError, match=rf"Spiky: Blend reads 1\.4.* at frame {frame}, outside 0\.0\.\.1\.0"
        ):
            animate(spiky, "Blend", [(10, 0.5), (20, 0.5)], within=(0.0, 1.0))

    def test_an_undershoot_below_the_range_is_caught_too(self) -> None:
        spiky = SpikyTool(spike_frame=15, spike=-0.9)

        with pytest.raises(ResolveError, match=r"reads -0\.4.* at frame 15, outside 0\.0\.\.1\.0"):
            animate(spiky, "Blend", [(10, 0.5), (20, 0.5)], within=(0.0, 1.0))

    @pytest.mark.parametrize("frame", [9, 21])
    def test_frames_outside_the_keyed_span_are_not_examined(self, frame: int) -> None:
        spiky = SpikyTool(spike_frame=frame, spike=0.9)

        animate(spiky, "Blend", [(10, 0.5), (20, 0.5)], within=(0.0, 1.0))

    @pytest.mark.parametrize(
        ("answer", "shown"), [(None, "None"), (True, "True"), ("0.5", "'0.5'")]
    )
    def test_a_frame_that_answers_no_number_between_the_keys_is_outside_the_range(
        self, answer: object, shown: str
    ) -> None:
        odd = OddTool(odd_frame=15, answer=answer)

        with pytest.raises(ResolveError, match=rf"Odd: Blend reads {shown} at frame 15, outside"):
            animate(odd, "Blend", [(10, 0.5), (20, 0.5)], within=(0.0, 1.0))

    @pytest.mark.parametrize(
        ("keys", "frame"),
        [([(10, 1.00009), (20, 0.5)], 10), ([(10, 0.5), (20, 1.00009)], 20)],
        ids=["first_key", "last_key"],
    )
    def test_a_key_inside_the_tolerance_cannot_read_back_further_out(
        self, keys: Keys, frame: int
    ) -> None:
        spiky = SpikyTool(spike_frame=frame, spike=0.00009)

        with pytest.raises(ResolveError, match=rf"at frame {frame}, outside 0\.0\.\.1\.0"):
            animate(spiky, "Blend", keys, within=(0.0, 1.0))

    def test_the_same_bulge_passes_unnoticed_when_only_the_keys_are_read(
        self, tool: FakeTool
    ) -> None:
        tool.bulge = 0.2

        animate(tool, "Blend", [(10, 1.0), (14, 1.0)])

    def test_a_curve_inside_its_range_passes(self, tool: FakeTool) -> None:
        animate(tool, "Blend", [(10, 0.0), (11, 1.0), (40, 1.0), (43, 0.0)], within=(0.0, 1.0))

    def test_the_range_is_inclusive_at_both_ends(self, tool: FakeTool) -> None:
        animate(tool, "Blend", [(10, 0.0), (20, 0.5)], within=(0.0, 0.5))

    def test_a_range_of_one_value_takes_a_constant_curve(self, tool: FakeTool) -> None:
        animate(tool, "Blend", [(10, 0.5), (20, 0.5)], within=(0.5, 0.5))

    @pytest.mark.parametrize(
        ("value", "accepted"),
        [(1.00005, True), (1.0002, False), (-0.00005, True), (-0.0002, False)],
    )
    def test_a_key_is_judged_against_the_range_with_the_write_tolerance(
        self, tool: FakeTool, value: float, accepted: bool
    ) -> None:
        keys = [(1, 0.5), (2, value)]

        if accepted:
            animate(tool, "Blend", keys, within=(0.0, 1.0))
        else:
            with pytest.raises(ValueError, match="lie outside the range"):
                animate(tool, "Blend", keys, within=(0.0, 1.0))

    @pytest.mark.parametrize("value", [-0.25, 1.25])
    def test_a_key_exactly_one_tolerance_past_the_edge_is_still_inside(
        self, tool: FakeTool, monkeypatch: pytest.MonkeyPatch, value: float
    ) -> None:
        monkeypatch.setattr(fusion, "VALUE_TOLERANCE", 0.25)

        animate(tool, "Blend", [(1, 0.5), (2, value)], within=(0.0, 1.0))

    @pytest.mark.parametrize(
        "keys",
        [
            [(1, 1.5), (2, 0.5), (3, 0.5)],
            [(1, 0.5), (2, 1.5), (3, 0.5)],
            [(1, 0.5), (2, 0.5), (3, 1.5)],
        ],
        ids=["first", "middle", "last"],
    )
    def test_a_key_outside_the_range_is_found_wherever_it_sits(
        self, tool: FakeTool, keys: Keys
    ) -> None:
        with pytest.raises(ValueError, match="lie outside the range"):
            animate(tool, "Blend", keys, within=(0.0, 1.0))

        assert tool.inputs == {}

    def test_keys_outside_the_range_are_refused_before_anything_is_written(
        self, tool: FakeTool
    ) -> None:
        with pytest.raises(ValueError, match=r"Blend: keys \[\(2, 1.5\)\] lie outside the range"):
            animate(tool, "Blend", [(1, 0.0), (2, 1.5)], within=(0.0, 1.0))

        assert tool.inputs == {}
        assert tool.keys == {}

    def test_a_range_with_its_low_end_above_the_high_end_is_refused(self, tool: FakeTool) -> None:
        with pytest.raises(ValueError, match=r"Blend: the range 1.0\.\.0.0 is empty"):
            animate(tool, "Blend", [(1, 0.5)], within=(1.0, 0.0))

        assert tool.inputs == {}

    @pytest.mark.parametrize(
        "keys",
        [
            [(5, 1.0), (5, 0.0)],
            [(9, 1.0), (4, 0.0)],
            [(1, 0.0), (3, 1.0), (2, 0.5)],
            [(1, 0.0), (2, 1.0), (2, 0.5)],
        ],
        ids=["repeated", "backwards", "third_one_back", "last_repeated"],
    )
    def test_key_frames_that_do_not_strictly_increase_are_refused_before_any_write(
        self, tool: FakeTool, keys: Keys
    ) -> None:
        with pytest.raises(ValueError, match="Blend: key frames must be strictly increasing"):
            animate(tool, "Blend", keys)

        assert tool.keys == {}
        assert tool.inputs == {}

    def test_no_keys_at_all_are_refused(self, tool: FakeTool) -> None:
        with pytest.raises(ValueError, match="Blend: an animation needs at least one key"):
            animate(tool, "Blend", [])

    @pytest.mark.parametrize("frame", [1.0, True, "1", None])
    def test_a_frame_that_is_not_a_whole_number_is_refused_before_any_write(
        self, tool: FakeTool, frame: object
    ) -> None:
        with pytest.raises(ValueError, match="key frames must be whole numbers"):
            animate(tool, "Blend", bad_keys((frame, 0.5)))

        assert tool.inputs == {}

    @pytest.mark.parametrize("value", [math.nan, math.inf, "0.5", None, True])
    def test_a_value_that_is_not_a_finite_number_is_refused_before_any_write(
        self, tool: FakeTool, value: object
    ) -> None:
        with pytest.raises(ValueError, match="key values must be finite numbers"):
            animate(tool, "Blend", bad_keys((1, 0.0), (2, value)))

        assert tool.inputs == {}

    @pytest.mark.parametrize("key", [5, None, (1,), (1, 2, 3), "ab"])
    def test_a_key_that_is_not_a_frame_and_value_pair_is_refused(
        self, tool: FakeTool, key: object
    ) -> None:
        with pytest.raises(ValueError, match=r"must be a \(frame, value\) pair"):
            animate(tool, "Blend", bad_keys(key))

    def test_a_key_may_be_a_list_as_json_gives_it(self, tool: FakeTool) -> None:
        animate(tool, "Blend", bad_keys([1, 0.0], [2, 1.0]))

        assert tool.GetInput("Blend", 2) == 1.0

    @pytest.mark.parametrize("name", ["", " ", "\t"])
    def test_a_blank_input_name_is_refused_before_anything_is_written(
        self, tool: FakeTool, name: str
    ) -> None:
        with pytest.raises(ValueError, match="an input name must be a non-empty text"):
            animate(tool, name, [(1, 0.5)])

        assert tool.inputs == {}
        assert tool.keys == {}


class TestToolName:
    def test_a_tool_is_known_by_its_name_attribute(self, tool: FakeTool) -> None:
        assert tool_name(tool) == "Caption"

    def test_a_tool_without_a_name_gets_a_placeholder(self, tool: FakeTool) -> None:
        tool.attrs.clear()

        assert tool_name(tool) == "an unnamed tool"

    def test_a_name_that_is_not_text_is_shown_as_text(self, tool: FakeTool) -> None:
        tool.attrs["TOOLS_Name"] = 5

        assert tool_name(tool) == "5"


class TestAddTool:
    def test_a_tool_is_named_and_added_to_the_composition(self, comp: FakeComp) -> None:
        merge = add_tool(comp, "Merge", "CaptionMerge")

        assert comp.FindTool("CaptionMerge") is merge

    @pytest.mark.parametrize("tool_id", ["Background", "TextPlus"])
    def test_tools_that_make_pictures_work_in_float(self, comp: FakeComp, tool_id: str) -> None:
        made = add_tool(comp, tool_id, "Picture")

        assert made.GetInput("Depth") == 4

    @pytest.mark.parametrize("tool_id", ["Merge", "Transform", "MediaOut", "Blur", "Text3D"])
    def test_other_tools_are_left_in_their_default_depth(
        self, comp: FakeComp, tool_id: str
    ) -> None:
        assert add_tool(comp, tool_id, "Other").GetInput("Depth") is None

    def test_float_depth_is_the_fusion_value_for_32_bit_float(self) -> None:
        assert FLOAT32 == 4

    def test_a_refused_tool_is_an_error(self, comp: FakeComp) -> None:
        comp.refuse_ids.add("Merge")

        with pytest.raises(ResolveError, match="refused to add a Merge"):
            add_tool(comp, "Merge", "M")

    def test_a_refused_rename_is_only_a_warning(
        self, comp: FakeComp, caplog: pytest.LogCaptureFixture
    ) -> None:
        comp.refuse_rename = True

        with caplog.at_level("WARNING"):
            made = add_tool(comp, "Merge", "Pretty name")

        assert made is not None
        assert "could not name the Merge 'Pretty name'" in caplog.text

    def test_a_rename_that_worked_is_not_reported_though_fusion_answers_nothing(
        self, comp: FakeComp, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level("WARNING"):
            add_tool(comp, "Merge", "Pretty name")

        assert "could not name" not in caplog.text

    def test_a_depth_that_never_takes_is_an_error_naming_the_tool(
        self, comp: FakeComp, quick: None
    ) -> None:
        comp.on_new_tool = lambda made: made.swallow.update({"Depth": 99})

        with pytest.raises(ResolveError, match="Picture: Depth did not take 4"):
            add_tool(comp, "Background", "Picture")

    @pytest.mark.parametrize(
        ("tool_id", "name"), [("", "x"), ("  ", "x"), ("Merge", ""), ("Merge", "  ")]
    )
    def test_a_blank_tool_id_or_name_is_refused_and_nothing_is_added(
        self, comp: FakeComp, tool_id: str, name: str
    ) -> None:
        with pytest.raises(ValueError, match="must be a non-empty text"):
            add_tool(comp, tool_id, name)

        assert [made.name for made in comp.tools] == ["Template", "MediaOut1"]


class TestPrepareTool:
    def test_an_existing_tool_is_renamed_and_put_into_float_if_it_makes_pictures(self) -> None:
        template = FakeTool("TextPlus", "Template")

        prepared = prepare_tool(template, "TextPlus", "Title")

        assert prepared is template
        assert (template.name, template.GetInput("Depth")) == ("Title", FLOAT32)

    def test_a_tool_that_does_not_make_pictures_keeps_its_depth(self) -> None:
        merge = FakeTool("Merge", "Merge1")

        prepare_tool(merge, "Merge", "Stack")

        assert merge.GetInput("Depth") is None

    @pytest.mark.parametrize(("tool_id", "name"), [("", "Title"), ("TextPlus", " ")])
    def test_a_blank_tool_id_or_name_is_refused_and_the_tool_keeps_its_name(
        self, tool_id: str, name: str
    ) -> None:
        template = FakeTool("TextPlus", "Template")

        with pytest.raises(ValueError, match="must be a non-empty text"):
            prepare_tool(template, tool_id, name)

        assert template.name == "Template"


class TestFakeCompHook:
    def test_the_hook_runs_on_each_added_tool_before_the_code_under_test_sees_it(
        self, comp: FakeComp
    ) -> None:
        comp.on_new_tool = lambda made: made.swallow.update({"Size": 99})
        made = add_tool(comp, "TextPlus", "Late")

        with pytest.raises(ResolveError, match="Late: Size did not take"):
            put(made, "Size", 1.0, pause=no_pause)


class TestFindAndConnect:
    def test_a_tool_is_found_by_its_name(self, comp: FakeComp) -> None:
        merge = add_tool(comp, "Merge", "M")

        assert find_tool(comp, "M") is merge

    def test_a_missing_tool_is_named_in_the_error(self, comp: FakeComp) -> None:
        with pytest.raises(ResolveError, match="no tool named 'Nope'"):
            find_tool(comp, "Nope")

    def test_a_blank_tool_name_is_refused(self, comp: FakeComp) -> None:
        with pytest.raises(ValueError, match="a tool name must be a non-empty text"):
            find_tool(comp, "")

    def test_connecting_stores_the_link(self, comp: FakeComp) -> None:
        add_tool(comp, "Merge", "M")
        add_tool(comp, "TextPlus", "T")

        connect(comp.named("M"), "Foreground", comp.named("T"))

        assert comp.named("M").links["Foreground"] is comp.named("T")

    def test_a_refused_connection_names_both_tools_and_the_input(self, comp: FakeComp) -> None:
        add_tool(comp, "Merge", "M")
        add_tool(comp, "TextPlus", "T")
        comp.named("M").refuse.add("Foreground")

        with pytest.raises(ResolveError, match="Resolve refused to connect T to Foreground of M"):
            connect(comp.named("M"), "Foreground", comp.named("T"))

    def test_a_blank_input_name_is_refused_and_nothing_is_linked(self, comp: FakeComp) -> None:
        add_tool(comp, "Merge", "M")
        add_tool(comp, "TextPlus", "T")

        with pytest.raises(ValueError, match="an input name must be a non-empty text"):
            connect(comp.named("M"), "  ", comp.named("T"))

        assert comp.named("M").links == {}


class TestPaintBackground:
    def test_all_four_channels_are_set(self, comp: FakeComp) -> None:
        plate = add_tool(comp, "Background", "Plate")

        paint_background(plate, (12, 1.4, 0.3), 1)

        channels = ("Red", "Green", "Blue", "Alpha")
        assert [plate.GetInput(f"TopLeft{c}") for c in channels] == [12, 1.4, 0.3, 1]

    def test_each_channel_lands_in_its_own_input(self, comp: FakeComp) -> None:
        paint_background(add_tool(comp, "Background", "Plate"), (0.1, 0.2, 0.3), 0.4)

        assert comp.named("Plate").inputs == {
            "Depth": 4,
            "TopLeftRed": 0.1,
            "TopLeftGreen": 0.2,
            "TopLeftBlue": 0.3,
            "TopLeftAlpha": 0.4,
        }

    @pytest.mark.parametrize("rgb", [(), (0.1, 0.2), (0.1, 0.2, 0.3, 0.4)])
    def test_a_colour_that_is_not_three_channels_is_refused_before_any_write(
        self, tool: FakeTool, rgb: tuple[float, ...]
    ) -> None:
        with pytest.raises(ValueError, match="rgb must hold red, green and blue"):
            paint_background(tool, cast("tuple[float, float, float]", rgb), 1.0)

        assert tool.inputs == {}

    @pytest.mark.parametrize("rgb", [None, "abc", 5, {"r": 1, "g": 2, "b": 3}])
    def test_a_colour_that_is_not_a_list_of_channels_is_refused(
        self, tool: FakeTool, rgb: object
    ) -> None:
        with pytest.raises(ValueError, match="rgb must hold red, green and blue"):
            paint_background(tool, cast("tuple[float, float, float]", rgb), 1.0)

        assert tool.inputs == {}

    def test_a_list_of_three_channels_is_as_good_as_a_tuple(self, tool: FakeTool) -> None:
        paint_background(tool, cast("tuple[float, float, float]", [0.1, 0.2, 0.3]), 1.0)

        assert tool.inputs["TopLeftBlue"] == 0.3

    @pytest.mark.parametrize(
        ("rgb", "alpha"),
        [
            ((0.1, "0.2", 0.3), 1.0),
            ((0.1, 0.2, None), 1.0),
            ((True, 0.2, 0.3), 1.0),
            ((0.1, 0.2, 0.3), "1"),
            ((0.1, 0.2, 0.3), None),
        ],
    )
    def test_a_channel_that_is_not_a_number_is_refused_before_any_write(
        self, tool: FakeTool, rgb: tuple[float, float, float], alpha: float
    ) -> None:
        with pytest.raises(ValueError, match="colour channels must be numbers"):
            paint_background(tool, rgb, alpha)

        assert tool.inputs == {}

    @pytest.mark.parametrize(
        ("rgb", "alpha"), [((math.nan, 0, 0), 1.0), ((0, 0, math.inf), 1.0), ((0, 0, 0), math.nan)]
    )
    def test_a_channel_that_could_never_read_back_is_refused_before_any_write(
        self, tool: FakeTool, rgb: tuple[float, float, float], alpha: float
    ) -> None:
        with pytest.raises(ValueError, match="would never read back as written"):
            paint_background(tool, rgb, alpha)

        assert tool.inputs == {}

    def test_a_channel_that_never_takes_is_named(self, tool: FakeTool, quick: None) -> None:
        tool.swallow["TopLeftBlue"] = 99

        with pytest.raises(ResolveError, match=r"Caption: TopLeftBlue did not take 0\.3"):
            paint_background(tool, (0.1, 0.2, 0.3), 1.0)
