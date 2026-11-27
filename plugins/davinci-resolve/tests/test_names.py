"""Every name a run creates carries the run, so one run is found and left alone as a whole."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest
from dvrkit.names import MAX_ROLE_LENGTH, RunNames

ROLES = ("cut", "final", "overlay", "grain", "reel", "reel music")


def timelines_of(names: RunNames) -> list[str]:
    return [names.timeline(role) for role in ROLES]


class TestRunNames:
    def test_every_timeline_name_starts_with_the_bin_name(self) -> None:
        names = RunNames("r7")
        for timeline in timelines_of(names):
            assert timeline.startswith(names.bin + " ")

    def test_the_timelines_of_one_run_have_different_names(self) -> None:
        found = timelines_of(RunNames("r7"))
        assert len(set(found)) == len(found)

    def test_two_runs_share_no_name(self) -> None:
        first, second = RunNames("r7"), RunNames("r8")
        one = {first.bin, *timelines_of(first)}
        two = {second.bin, *timelines_of(second)}
        assert not one & two

    def test_the_prefix_tells_the_tools_apart(self) -> None:
        mine, other = RunNames("r7", prefix="reel"), RunNames("r7")
        assert mine.bin == "reel r7"
        assert not {mine.bin, mine.timeline("cut")} & {other.bin, other.timeline("cut")}

    def test_the_bin_is_the_prefix_and_the_run(self) -> None:
        assert RunNames("r7").bin == "dvr r7"

    def test_a_checked_name_cannot_be_changed_afterwards(self) -> None:
        names = RunNames("r7")
        with pytest.raises(FrozenInstanceError):
            names.run = "R 7"  # type: ignore[misc]
        assert names.bin == "dvr r7"

    @pytest.mark.parametrize("run", ["", "R7", "run 7", "r7!", "x" * 13, "é", "r8\n", "\nr8"])
    def test_a_run_name_that_is_not_short_lower_case_letters_and_digits_is_refused(
        self, run: str
    ) -> None:
        with pytest.raises(ValueError, match="run name"):
            RunNames(run)

    @pytest.mark.parametrize("run", ["a", "r7", "0", "abc123def456"])
    def test_the_edges_of_the_allowed_range_are_accepted(self, run: str) -> None:
        assert RunNames(run).bin == f"dvr {run}"

    @pytest.mark.parametrize("prefix", ["", "Reel", "my reel", "x" * 9, "r!", "p\n"])
    def test_a_prefix_that_is_not_short_lower_case_letters_and_digits_is_refused(
        self, prefix: str
    ) -> None:
        with pytest.raises(ValueError, match="name prefix"):
            RunNames("r7", prefix=prefix)


class TestTimelineRole:
    @pytest.mark.parametrize("role", ["", "Cut", "cut  final", " cut", "cut ", "cut!", "x" * 25])
    def test_a_role_that_is_not_plain_lower_case_words_is_refused(self, role: str) -> None:
        with pytest.raises(ValueError, match="timeline role"):
            RunNames("r7").timeline(role)

    def test_a_role_of_the_longest_length_is_accepted(self) -> None:
        role = "x" * MAX_ROLE_LENGTH
        assert RunNames("r7").timeline(role) == f"dvr r7 {role}"

    def test_a_role_of_several_words_stays_one_name(self) -> None:
        assert RunNames("r7").timeline("reel music") == "dvr r7 reel music"
