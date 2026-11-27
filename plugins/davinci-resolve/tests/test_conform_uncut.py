"""The plan names a stretch of picture that plays longer than the limit with no cut in it."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from conform_docs import NOW, Rig, film, finding_codes, finding_of, findings_with
from dvrkit.conform_plan import ConformPlanner
from dvrkit.pacing import UncutLimit
from dvrkit.probe_rules import ProbeRules
from manifest_docs import Doc


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def long_master(rig: Rig, *more: Doc, seconds: int = 6) -> list[Doc]:
    """One shot of `seconds` s, then the documents of `more`."""
    return [rig.ok_shot("a", 1, frames=seconds * 24 + 1, planned_s=seconds), *more]


class TestAMasterThatPlaysPastTheLimit:
    def test_a_master_of_six_seconds_with_no_insert_is_warned_about(self, rig: Rig) -> None:
        found = finding_of(film(rig, shots=long_master(rig)), "uncut_stretch")

        assert found.level == "warn"
        assert found.path == "/shots/0"
        assert "from 0.00 s to 6.00 s" in found.message
        assert "shot a" in found.message
        assert "plays 6.00 s with no cut" in found.message

    def test_the_message_names_the_limit_with_its_source(self, rig: Rig) -> None:
        found = finding_of(film(rig, shots=long_master(rig)), "uncut_stretch")

        assert "over the 4 s limit (a rule of the suite, 2026-11-07, UNTESTED)" in (found.message)

    def test_the_same_master_with_an_insert_at_two_to_three_and_a_half_seconds_passes(
        self, rig: Rig
    ) -> None:
        insert = rig.ok_insert("i", 2, "a", 2, frames=37, planned_s=1.5)

        plan = film(rig, shots=long_master(rig, insert))

        assert "uncut_stretch" not in finding_codes(plan)

    def test_a_stretch_of_exactly_the_limit_passes(self, rig: Rig) -> None:
        assert "uncut_stretch" not in finding_codes(film(rig, shots=long_master(rig, seconds=4)))

    def test_one_frame_past_the_limit_is_a_stretch(self, rig: Rig) -> None:
        shot = rig.ok_shot(
            "f1",
            1,
            frames=240,
            origin="footage",
            planned_s=2,
            source_in_frame=0,
            source_out_frame=97,
        )

        assert "uncut_stretch" in finding_codes(film(rig, shots=[shot]))

    def test_an_insert_near_the_start_leaves_the_long_side_warned(self, rig: Rig) -> None:
        insert = rig.ok_insert("i", 2, "a", 0.5, frames=25, planned_s=1)

        plan = film(rig, shots=long_master(rig, insert))

        assert "from 1.50 s to 6.00 s" in finding_of(plan, "uncut_stretch").message

    def test_the_end_of_an_insert_is_a_cut_too(self, rig: Rig) -> None:
        insert = rig.ok_insert("i", 2, "a", 4, frames=25, planned_s=1)

        assert "uncut_stretch" not in finding_codes(
            film(rig, shots=long_master(rig, insert, seconds=8))
        )

    def test_the_warning_does_not_block_the_plan(self, rig: Rig) -> None:
        assert not film(rig, shots=long_master(rig)).blocked


class TestAReactionOverASpeakingMaster:
    """A listener cut in over the middle of a spoken master: two seconds of a 6 s master, the
    master's own sound playing on under it."""

    def test_it_breaks_the_stretch_and_lies_over_the_master_on_v2_without_sound_of_its_own(
        self, rig: Rig
    ) -> None:
        listener = rig.ok_insert("i", 2, "a", 1.3, frames=49, planned_s=2)

        plan = film(rig, shots=long_master(rig, listener))

        assert "uncut_stretch" not in finding_codes(plan)
        (laid,) = plan.inserts
        assert (laid.shot_id, laid.track, laid.sound, laid.sound_track) == ("i", 2, "under", None)

    def test_a_reaction_that_leaves_a_side_past_the_limit_is_told_so(self, rig: Rig) -> None:
        listener = rig.ok_insert("i", 2, "a", 1.0, frames=49, planned_s=2)

        plan = film(rig, shots=long_master(rig, listener, seconds=8))

        assert "from 3.00 s to 8.00 s" in finding_of(plan, "uncut_stretch").message


class TestShotsJoinedContinuously:
    def pair(self, rig: Rig, joint: str, seconds: float = 2.5) -> list[Doc]:
        frames = round(seconds * 24)
        first = rig.ok_shot("a", 1, frames=frames + 1, planned_s=seconds)
        second = rig.ok_shot("b", 2, frames=frames + 1, planned_s=seconds, transition_in=joint)
        return [first, second]

    def test_two_shots_joined_continuously_that_total_five_seconds_are_warned_about(
        self, rig: Rig
    ) -> None:
        found = finding_of(film(rig, shots=self.pair(rig, "continuous")), "uncut_stretch")

        assert (found.path, "from 0.00 s to 5.00 s" in found.message) == ("/shots/0", True)
        assert "shot a" in found.message

    @pytest.mark.parametrize("joint", ["cut", "dissolve"])
    def test_the_same_two_shots_on_a_cut_or_a_dissolve_are_two_stretches(
        self, rig: Rig, joint: str
    ) -> None:
        assert "uncut_stretch" not in finding_codes(film(rig, shots=self.pair(rig, joint)))

    def test_a_cut_after_a_continuation_starts_a_new_stretch(self, rig: Rig) -> None:
        shots = [
            rig.ok_shot("a", 1, frames=49, planned_s=2),
            rig.ok_shot("b", 2, frames=49, planned_s=2, transition_in="continuous"),
            rig.ok_shot("c", 3, frames=73, planned_s=3),
        ]

        assert "uncut_stretch" not in finding_codes(film(rig, shots=shots))

    def test_an_insert_over_the_join_breaks_both(self, rig: Rig) -> None:
        insert = rig.ok_insert("i", 3, "a", 2, frames=25, planned_s=1)

        plan = film(rig, shots=[*self.pair(rig, "continuous"), insert])

        assert "uncut_stretch" not in finding_codes(plan)


class TestInsertsAsStretches:
    def test_an_insert_that_plays_past_the_limit_is_a_stretch_of_its_own(self, rig: Rig) -> None:
        insert = rig.ok_insert("i", 2, "a", 1, frames=121, planned_s=5)

        found = finding_of(film(rig, shots=long_master(rig, insert, seconds=8)), "uncut_stretch")

        assert ("from 1.00 s to 6.00 s" in found.message, "opens on shot i" in found.message) == (
            True,
            True,
        )
        assert found.path == "/shots/1"

    def test_a_change_of_shot_under_an_insert_is_no_cut(self, rig: Rig) -> None:
        first = rig.ok_shot("a", 1, frames=73, planned_s=3)
        second = rig.ok_shot("b", 2, frames=73, planned_s=3)
        insert = rig.ok_insert("i", 3, "a", 0.5, frames=121, planned_s=5)

        found = finding_of(film(rig, shots=[first, second, insert]), "uncut_stretch")

        assert "from 0.50 s to 5.50 s" in found.message

    def test_the_topmost_of_two_inserts_over_the_same_stretch_opens_it(self, rig: Rig) -> None:
        low = rig.ok_insert("low", 2, "a", 1, frames=121, planned_s=5)
        high = rig.ok_insert("high", 3, "a", 1, frames=121, planned_s=5)

        found = finding_of(film(rig, shots=long_master(rig, low, high, seconds=8)), "uncut_stretch")

        assert "opens on shot high" in found.message


class TestFootage:
    def test_a_footage_range_longer_than_the_limit_is_warned_about(self, rig: Rig) -> None:
        shot = rig.ok_shot(
            "f1",
            1,
            frames=240,
            origin="footage",
            planned_s=2,
            source_in_frame=0,
            source_out_frame=144,
        )

        found = finding_of(film(rig, shots=[shot]), "uncut_stretch")

        assert "from 0.00 s to 6.00 s" in found.message

    def test_a_footage_range_inside_the_limit_passes(self, rig: Rig) -> None:
        shot = rig.ok_shot(
            "f1",
            1,
            frames=240,
            origin="footage",
            planned_s=2,
            source_in_frame=0,
            source_out_frame=96,
        )

        assert "uncut_stretch" not in finding_codes(film(rig, shots=[shot]))


class TestWhereTheStretchLies:
    def test_the_second_stretch_is_told_by_its_timeline_seconds(self, rig: Rig) -> None:
        shots = [rig.ok_shot("a", 1), rig.ok_shot("b", 2, frames=145, planned_s=6)]

        found = finding_of(film(rig, shots=shots), "uncut_stretch")

        assert (found.path, "from 4.00 s to 10.00 s" in found.message) == ("/shots/1", True)

    def test_each_long_stretch_gets_its_own_warning(self, rig: Rig) -> None:
        shots = [
            rig.ok_shot("a", 1, frames=145, planned_s=6),
            rig.ok_shot("b", 2),
            rig.ok_shot("c", 3, frames=145, planned_s=6),
        ]

        warned = findings_with(film(rig, shots=shots), "uncut_stretch")

        assert [item.path for item in warned] == ["/shots/0", "/shots/2"]

    def test_a_gap_shows_no_picture_however_long_it_lasts(self, rig: Rig) -> None:
        missing = rig.ok_shot("g", 2, status="missing", fallback="black", planned_s=6)
        shots = [rig.ok_shot("a", 1, frames=97, planned_s=4), missing, rig.ok_shot("c", 3)]

        assert "uncut_stretch" not in finding_codes(film(rig, shots=shots))

    def test_a_gap_joined_continuously_does_not_add_to_the_shot_before_it(self, rig: Rig) -> None:
        missing = rig.ok_shot(
            "g", 2, status="missing", fallback="black", planned_s=2, transition_in="continuous"
        )
        shots = [rig.ok_shot("a", 1, frames=73, planned_s=3), missing]

        assert "uncut_stretch" not in finding_codes(film(rig, shots=shots))

    def test_a_shot_after_a_gap_starts_a_stretch_even_when_it_says_continuous(
        self, rig: Rig
    ) -> None:
        missing = rig.ok_shot("g", 1, status="missing", fallback="black", planned_s=1)
        after = rig.ok_shot("c", 2, frames=121, planned_s=5, transition_in="continuous")

        found = finding_of(film(rig, shots=[missing, after]), "uncut_stretch")

        assert "from 1.00 s to 6.00 s" in found.message


class TestTheLimitComesFromData:
    def planner(self, rig: Rig, limit: UncutLimit) -> ConformPlanner:
        return ConformPlanner(rig.prober, rig.hasher, lambda: NOW, ProbeRules(), uncut=limit)

    def test_a_planner_given_another_limit_judges_by_it(self, rig: Rig) -> None:
        looser = replace(UncutLimit.load(), max_s=7.0, source="a looser house rule")
        rig.planner = self.planner(rig, looser)

        assert "uncut_stretch" not in finding_codes(film(rig, shots=long_master(rig)))

    def test_a_tighter_limit_warns_about_a_stretch_the_shipped_one_allows(self, rig: Rig) -> None:
        tighter = replace(UncutLimit.load(), max_s=2.0, source="a tighter house rule")
        rig.planner = self.planner(rig, tighter)

        found = finding_of(film(rig, shots=long_master(rig, seconds=4)), "uncut_stretch")

        assert "over the 2 s limit" in found.message
        assert "a tighter house rule" in found.message

    def test_a_planner_given_a_text_for_the_limit_is_refused(self, rig: Rig) -> None:
        with pytest.raises(ValueError, match="uncut must be an UncutLimit"):
            ConformPlanner(rig.prober, rig.hasher, lambda: NOW, ProbeRules(), uncut="4")  # type: ignore[arg-type]
