"""The questions a take is asked about its movement, from its plan and from its scan."""

from __future__ import annotations

import pytest
from fal_motion_docs import event, facts_of, scan_of
from falkit.expect import Window
from falkit.judge_labels import SentFrames
from falkit.judge_layout import MAX_WINDOWS
from falkit.judge_motion import (
    BAD_START_KEY,
    CONTACT_KEY,
    FREEZE_KEY,
    TURN_SHAPE_KEY,
    event_questions,
    held_against_prompt,
    motion_questions,
    presets,
)
from falkit.judge_scan_render import describe_event
from falkit.judge_shows import Asked
from falkit.plan_motion import ShownCamera, ShownMotion

NOTHING_SENT = SentFrames()


def keys_of(motion: ShownMotion | None, sent: SentFrames = NOTHING_SENT) -> list[str]:
    return [asked.key for asked in motion_questions(motion, sent)]


def keys_of_prompted(motion: ShownMotion | None, prompt: str) -> list[str]:
    return [asked.key for asked in motion_questions(motion, NOTHING_SENT, prompt)]


def one(motion: ShownMotion | None, key: str, sent: SentFrames = NOTHING_SENT) -> Asked:
    [found] = [asked for asked in motion_questions(motion, sent) if asked.key == key]
    return found


class TestWhatThePlanSays:
    def test_a_take_that_says_nothing_of_its_movement_is_asked_nothing(self) -> None:
        assert keys_of(None) == []
        assert keys_of(ShownMotion()) == []

    def test_the_action_is_asked_as_a_critical_question_with_its_words(self) -> None:
        asked = one(ShownMotion(action="she turns to the door"), "action")

        assert asked.severity == "critical"
        assert asked.timed
        assert "she turns to the door" in asked.ask

    def test_the_end_state_is_a_major_question(self) -> None:
        asked = one(ShownMotion(end_state="facing us, bat down"), "end_state")

        assert asked.severity == "major"
        assert "facing us, bat down" in asked.ask

    def test_the_start_state_is_a_minor_question(self) -> None:
        asked = one(ShownMotion(start_state="her back to us"), "start_state")

        assert asked.severity == "minor"
        assert "first frame the take was sent" in asked.look_for

    def test_what_is_left_out_is_not_asked(self) -> None:
        assert keys_of(ShownMotion(action="runs")) == ["action"]

    def test_all_of_it_is_asked_in_the_order_start_action_end(self) -> None:
        motion = ShownMotion(start_state="a", action="b", end_state="c")

        assert keys_of(motion) == ["action", "end_state", "start_state"]


class TestTheTouchBeforeItsEffect:
    def test_a_hit_in_the_action_is_a_major_question_with_the_words_that_name_it(self) -> None:
        asked = one(ShownMotion(action="she kicks the door shut"), CONTACT_KEY)

        assert (asked.severity, asked.timed) == ("major", True)
        assert asked.ask == "Is the touch seen before what it causes (kicks)?"
        assert "large frames around each impact onset first (I1.1 to I1.3" in asked.look_for

    def test_a_break_makes_it_critical(self) -> None:
        motion = ShownMotion(action="she swings the bat into the pane, which bursts")

        assert one(motion, CONTACT_KEY).severity == "critical"

    def test_it_is_asked_after_the_action(self) -> None:
        motion = ShownMotion(action="he shoves the cart", end_state="the cart at the wall")

        assert keys_of(motion) == ["action", CONTACT_KEY, "end_state"]

    def test_without_an_action_the_prompt_says_what_happens(self) -> None:
        [asked] = motion_questions(None, NOTHING_SENT, "The glass shatters under the hammer.")

        assert (asked.key, asked.severity) == (CONTACT_KEY, "critical")

    def test_the_plans_action_is_read_before_the_prompt(self) -> None:
        motion = ShownMotion(action="she turns to the door")

        assert keys_of_prompted(motion, "she kicks the door open") == ["action"]

    def test_an_action_without_a_touch_of_force_asks_nothing_of_it(self) -> None:
        assert keys_of_prompted(None, "she smiles at the lens") == []


class TestAStaticShot:
    def test_a_pull_out_or_a_drift_is_a_critical_fault(self) -> None:
        asked = one(ShownMotion(static=True), "static_holds")

        assert asked.severity == "critical"
        assert asked.tag == "pull_out"
        assert asked.timed

    def test_a_push_in_or_a_pull_out_of_a_fixed_subject_is_a_fault_of_the_hold(self) -> None:
        look = one(ShownMotion(static=True), "static_holds").look_for

        assert "a fixed subject" in look
        assert "first cell and the large last frame" in look
        assert "a push in" in look
        assert "a pull out" in look
        assert "is not a fault here" not in look

    def test_a_hold_the_cut_depends_on_is_critical(self) -> None:
        asked = one(ShownMotion(static=True, hold_required=True), "static_holds")

        assert asked.severity == "critical"

    def test_a_drift_of_a_hold_nothing_depends_on_is_minor_and_advises_a_trim(self) -> None:
        motion = ShownMotion(static=True, hold_required=False, camera=ShownCamera(size="close-up"))

        asked = one(motion, "static_holds")

        assert asked.severity == "minor"
        assert "trim" in asked.look_for
        assert "static_push_in" not in keys_of(motion)

    def test_a_shot_that_may_move_is_not_asked_whether_it_holds(self) -> None:
        assert keys_of(ShownMotion(static=False, action="runs")) == ["action"]
        assert keys_of(ShownMotion(action="runs")) == ["action"]

    def test_a_push_in_toward_the_planned_size_is_recorded_and_judged_by_the_hold(self) -> None:
        motion = ShownMotion(static=True, camera=ShownCamera(size="close-up"))

        asked = one(motion, "static_push_in")

        assert asked.severity == "minor"
        assert "close-up" in asked.ask
        assert "never a fault" not in asked.look_for
        assert "whether the shot holds" in asked.look_for

    def test_without_a_planned_size_there_is_nothing_to_push_in_toward(self) -> None:
        motion = ShownMotion(static=True, camera=ShownCamera(angle="low"))

        assert keys_of(motion) == ["static_holds"]

    def test_a_planned_size_of_a_shot_that_may_move_asks_nothing(self) -> None:
        motion = ShownMotion(camera=ShownCamera(size="close-up"))

        assert keys_of(motion) == []

    def test_with_a_planned_window_the_hold_is_asked_inside_it(self) -> None:
        [asked] = motion_questions(ShownMotion(static=True), NOTHING_SENT, None, Window(1.5, 4))

        assert "from 1.5 s to 4 s, the part of the take the shot uses" in asked.ask
        assert "the cell nearest 1.5 s and the cell nearest 4 s" in asked.look_for
        assert "outside them is cut away and is no fault" in asked.look_for


class TestAStillPlanBesideAMovingPrompt:
    @pytest.mark.parametrize(
        "prompt",
        ["Slow push-in on the two chairs.", "The camera pans to the door.", "dolly forward"],
    )
    def test_the_hold_is_not_asked_and_a_note_says_why(self, prompt: str) -> None:
        motion, notes = held_against_prompt(ShownMotion(static=True, action="sits"), prompt)

        assert motion == ShownMotion(action="sits")
        [note] = notes
        assert "shows.motion.static is true, but the prompt asks the camera to move" in note

    @pytest.mark.parametrize(
        "prompt", ["Two chairs fill the frame, locked off.", "She pans the eggs in the kitchen."]
    )
    def test_a_prompt_without_a_camera_move_keeps_the_hold(self, prompt: str) -> None:
        planned = ShownMotion(static=True)

        assert held_against_prompt(planned, prompt) == (planned, ())


class TestTheLastFrameThatWasSent:
    def test_the_take_is_asked_whether_it_lands_on_it(self) -> None:
        asked = one(None, "lands_on_last_frame", SentFrames(last="R3"))

        assert asked.severity == "major"
        assert asked.labels == ("R3",)
        assert "R3" in asked.ask
        assert "unverified" in asked.look_for

    def test_a_first_frame_alone_asks_no_question(self) -> None:
        assert keys_of(ShownMotion(action="runs"), SentFrames(first="R1")) == ["action"]

    def test_it_is_asked_even_when_the_plan_says_nothing_of_the_movement(self) -> None:
        assert keys_of(None, SentFrames(first="R1", last="R2")) == ["lands_on_last_frame"]


class TestWhatTheScanFound:
    def test_each_cut_is_asked_about_once_and_is_critical(self) -> None:
        facts = facts_of(scan_of(60, event("cut", 30, 31)))

        [asked] = event_questions(facts)

        assert asked.key == "cut_seen:30"
        assert asked.severity == "critical"
        assert asked.tag == "cut"
        assert asked.timed
        assert "frames 30 and 31" in asked.ask

    @pytest.mark.parametrize(
        ("window", "severity"),
        [(Window(2, 2.5), "minor"), (Window(0, 1), "minor"), (Window(1, 2), "critical")],
        ids=["before the window", "after the window", "inside the window"],
    )
    def test_a_cut_outside_the_planned_window_is_minor(self, window: Window, severity: str) -> None:
        facts = facts_of(scan_of(60, event("cut", 30, 31)))

        [asked] = event_questions(facts, window)

        assert asked.severity == severity
        assert ("the trim leaves it out" in asked.look_for) is (severity == "minor")

    def test_the_question_sends_the_judge_to_the_window_of_the_event(self) -> None:
        facts = facts_of(scan_of(60, event("cut", 30, 31)))

        [asked] = event_questions(facts)

        assert "Open Picture 2, the frames 25 to 36 at the take's own rate" in asked.look_for
        assert "a whip pan" in asked.look_for

    @pytest.mark.parametrize(
        ("kind", "words"),
        [("flash", "frame 30"), ("black", "frames 30 to 33")],
    )
    def test_a_flash_and_black_frames_are_asked_about_by_their_frames(
        self, kind: str, words: str
    ) -> None:
        last = 33 if kind == "black" else None
        facts = facts_of(scan_of(60, event(kind, 30, last)))  # type: ignore[arg-type]

        [asked] = event_questions(facts)

        assert asked.key == f"{kind}_seen:30"
        assert words in asked.ask
        assert asked.severity == "critical"

    def test_a_freeze_and_a_bad_start_are_told_and_not_asked(self) -> None:
        facts = facts_of(scan_of(60, event("freeze", 20, 40), event("bad_start", 1, 6)))

        assert event_questions(facts) == []

    def test_a_calm_take_is_asked_nothing_of_its_scan(self) -> None:
        assert event_questions(facts_of(scan_of(60))) == []

    def test_an_event_without_a_window_names_the_nearest_cell_instead(self) -> None:
        events = tuple(event("cut", 20 + 20 * place, 21 + 20 * place) for place in range(10))
        facts = facts_of(scan_of(260, *events))

        asked = event_questions(facts)

        assert len(asked) == len(events)
        assert f"No window was drawn for it (the sheet holds {MAX_WINDOWS} at most)" in (
            asked[-1].look_for
        )
        assert f"nearest cell {facts.layout.nearest(200).ref}" in asked[-1].look_for


class TestWhatTheScanTellsWithoutAsking:
    def test_a_freeze_is_told_with_the_words_of_the_scan(self) -> None:
        freeze = event("freeze", 25, 40)

        [found] = presets(facts_of(scan_of(60, freeze)))

        assert found.key == FREEZE_KEY == "freeze"
        assert found.event == freeze
        assert found.text == describe_event(freeze)

    def test_a_bad_start_has_a_key_of_its_own(self) -> None:
        [found] = presets(facts_of(scan_of(60, event("bad_start", 1, 8))))

        assert found.key == BAD_START_KEY == "bad_start"

    def test_a_cut_is_asked_about_and_not_told(self) -> None:
        assert presets(facts_of(scan_of(60, event("cut", 30, 31)))) == []

    def test_every_event_of_the_two_kinds_is_told_in_the_order_of_the_scan(self) -> None:
        facts = facts_of(scan_of(90, event("bad_start", 1, 5), event("freeze", 40, 60)))

        assert [found.key for found in presets(facts)] == ["bad_start", "freeze"]


class TestAShapeMidTurn:
    @pytest.mark.parametrize(
        "action",
        [
            "the Examiner spins on his heel",
            "she twirls with the umbrella",
            "he whips round to face the door",
            "the clerk turns his back on the counter",
            "the dancer turns all the way around",
        ],
    )
    def test_a_spin_or_a_body_turn_asks_the_shape_of_the_subject_mid_turn(
        self, action: str
    ) -> None:
        found = one(ShownMotion(action=action), TURN_SHAPE_KEY)

        assert found.timed
        assert found.severity == "major"
        assert "middle" in found.look_for

    def test_a_turn_of_the_head_toward_something_asks_nothing(self) -> None:
        assert TURN_SHAPE_KEY not in keys_of(ShownMotion(action="she turns to the door"))

    def test_without_an_action_the_prompt_is_read(self) -> None:
        assert TURN_SHAPE_KEY in keys_of_prompted(None, "he spins in place, then stops")
