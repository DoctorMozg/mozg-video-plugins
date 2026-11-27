"""The cut checks on the harbour example, which plays s01 wide and s02 medium in sc1 (beat b1, the
hook), then s03 and s04 wide in sc2 (beat b2), all 4 s; s01 pushes in, the others are static."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace

import pytest
from cut_docs import cut, shot
from dramakit.check_cut import EVALUATORS
from dramakit.cut_checks import CutFacts, bound_package, moving_near_static, no_worse_than_plan
from dramakit.cut_manifest import BoundCut, Window
from dramakit.cut_motion import Motion, MotionData
from dramakit.findings import Issue
from dramakit.subject import Subject
from issue_docs import one, skipped
from plan_docs import Json

MakeSubject = Callable[..., Subject]

SCENES = {"s01": "sc1", "s02": "sc1", "s03": "sc2", "s04": "sc2"}
DATA = MotionData(0.4, "grey levels", ())
# s02 is the turn: a medium between two wide shots, a second longer than s01.
HELD_TURN: Json = {"shots[1].key": "turn", "shots[1].planned_s": 5}


def harbour_cut(order: tuple[str, ...] = ("s01", "s02", "s03", "s04"), **changes: Json) -> BoundCut:
    """The harbour shots bound at 4 s each in `order`; `changes` replace fields of one shot."""
    shots = [
        shot(name, place, scene_id=SCENES[name], planned_s=4.0, window=Window(0.0, 4.0))
        for place, name in enumerate(order, start=1)
    ]
    shots = [replace(each, **changes.get(each.shot_id, {})) for each in shots]
    return replace(cut(*shots), package_id="harbour-morning")


def on_cut(subject: Subject, bound: BoundCut, *motion: Motion) -> Subject:
    return replace(subject, cut=CutFacts(bound, motion, DATA))


def rules_of(issues: list[Issue]) -> list[str]:
    return [found[1] for issue in issues if (found := re.search(r"\((\w+-\d+)\)", issue.message))]


class TestWorseThanThePlan:
    def test_a_key_shot_bound_a_second_short_is_flagged(self, make_subject: MakeSubject) -> None:
        bound = harbour_cut(s02={"window": Window(1.0, 5.0)})
        issues = no_worse_than_plan(on_cut(make_subject(HELD_TURN), bound))
        (key,) = [issue for issue in issues if "(SHT-073)" in issue.message]
        assert key.path == "shots[1].planned_s"
        assert key.message.startswith("On the bound cut, not in the plan (SHT-073): Key shot")
        assert "test-bound" in key.quote

    def test_the_same_shot_short_in_the_plan_is_left_to_the_plan(
        self, make_subject: MakeSubject
    ) -> None:
        planned = make_subject({"shots[1].key": "turn"})
        assert no_worse_than_plan(on_cut(planned, harbour_cut())) == []

    def test_the_bound_lengths_drive_every_length_check(self, make_subject: MakeSubject) -> None:
        # Bound at 4 s each, the cut is uniform and one run of four, which the plan was not.
        bound = harbour_cut(s02={"window": Window(1.0, 5.0)})
        found = rules_of(no_worse_than_plan(on_cut(make_subject(HELD_TURN), bound)))
        assert found == ["SHT-011", "SHT-072", "SHT-073"]

    def test_a_hook_beat_played_late_misses_its_deadline(self, make_subject: MakeSubject) -> None:
        # The plan's run of four equal lengths moves its first shot past the run, and is no new run.
        swapped = harbour_cut(("s03", "s04", "s01", "s02"))
        issue = one(no_worse_than_plan(on_cut(make_subject(), swapped)))
        assert issue.path == "script.beats[0].start_s"
        assert issue.message.startswith("On the bound cut, not in the plan (SCR-011): The hook")
        assert "starts at 8 s" in issue.message


class TestTheCutPackage:
    def test_lengths_order_and_beats_follow_the_cut(self, make_subject: MakeSubject) -> None:
        bound = harbour_cut(("s03", "s04", "s01", "s02"), s01={"window": Window(0.0, 3.0)})
        played = bound_package(make_subject().package, bound).package
        assert [(s.id, s.order, s.planned_s) for s in played.shots] == [
            ("s01", 3, 3.0),
            ("s02", 4, 4.0),
            ("s03", 1, 4.0),
            ("s04", 2, 4.0),
        ]
        assert [(b.id, b.start_s, b.end_s) for b in played.script.beats] == [
            ("b1", 8.0, 15.0),
            ("b2", 0.0, 8.0),
        ]

    def test_a_skipped_shot_leaves_the_cut_and_paths_still_name_the_plan(
        self, make_subject: MakeSubject
    ) -> None:
        skip = {"status": "refused", "file": None, "skipped": True}
        played = bound_package(make_subject().package, harbour_cut(s03=skip))
        assert [s.id for s in played.package.shots] == ["s01", "s02", "s04"]
        assert played.path_in_plan("shots[2].planned_s") == "shots[3].planned_s"
        assert played.path_in_plan("script.beats[1].start_s") == "script.beats[1].start_s"
        assert [(b.start_s, b.end_s) for b in played.package.script.beats] == [(0, 8), (8, 12)]

    @pytest.mark.parametrize(
        ("bound", "message"),
        [
            (replace(cut(shot("s01", 1)), package_id="other"), "bound from the package other"),
            (replace(cut(shot("s01", 1)), package_id=None), "holds no shot s02, s03, s04"),
        ],
    )
    def test_a_cut_of_another_plan_is_not_compared(
        self, make_subject: MakeSubject, bound: BoundCut, message: str
    ) -> None:
        reason = skipped(lambda: no_worse_than_plan(on_cut(make_subject(), bound)))
        assert message in reason

    def test_a_shot_the_plan_lacks_is_named(self, make_subject: MakeSubject) -> None:
        bound = harbour_cut()
        extra = replace(bound, shots=(*bound.shots, shot("s09", 9)))
        reason = skipped(lambda: no_worse_than_plan(on_cut(make_subject(), extra)))
        assert reason == "the plan holds no shot s09 of test-bound"


class TestAMovingShotPlayedStill:
    def test_a_push_in_that_plays_near_static_is_flagged(self, make_subject: MakeSubject) -> None:
        motion = (Motion("s01", 0.21, True), Motion("s02", 0.1, True))
        issue = one(moving_near_static(on_cut(make_subject(), harbour_cut(), *motion)))
        assert issue.path == "shots[0].camera.movement"
        assert "'push in'" in issue.message
        assert "differ by 0.21 grey levels on average, under the near-static value of 0.4" in (
            issue.quote
        )

    def test_a_push_in_that_moves_holds(self, make_subject: MakeSubject) -> None:
        moving = on_cut(make_subject(), harbour_cut(), Motion("s01", 3.2, False))
        assert moving_near_static(moving) == []

    def test_with_no_moving_shot_measured_there_is_nothing_to_check(
        self, make_subject: MakeSubject
    ) -> None:
        still = on_cut(make_subject(), harbour_cut(), Motion("s02", 0.1, True))
        assert "no shot with a bound take moves its camera" in skipped(
            lambda: moving_near_static(still)
        )


class TestWithoutACut:
    @pytest.mark.parametrize("name", sorted(EVALUATORS))
    def test_every_cut_check_is_unavailable(self, make_subject: MakeSubject, name: str) -> None:
        assert "no bound cut is read" in skipped(lambda: EVALUATORS[name](make_subject()))

    def test_the_group_names_its_checks(self) -> None:
        assert sorted(EVALUATORS) == ["cut.moving_near_static", "cut.no_worse_than_plan"]
