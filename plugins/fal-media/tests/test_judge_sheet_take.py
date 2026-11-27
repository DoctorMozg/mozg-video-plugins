"""The sheet of a take: its scan, its layout, and the questions about movement among the rest."""

from __future__ import annotations

import pytest
from fal_judge_docs import a_clip_request, person, shows, still, toy_plan
from fal_motion_docs import (
    clip_showing,
    event,
    facts_of,
    framed_clip,
    motion,
    scan_of,
    sheet_for,
    start_and_end,
)
from fal_plan_docs import Json, parsed
from falkit.judge_sheet import Sheet, build_sheet

PLANNED = motion(
    start_state="her back to us",
    action="she turns to the door",
    end_state="facing the door",
    static=True,
    camera={"size": "medium shot"},
)


def keys_of(sheet: Sheet) -> list[str]:
    return [question.key for question in sheet.questions]


@pytest.fixture
def calm() -> Sheet:
    return sheet_for(clip_showing(motion=PLANNED), scan=scan_of(48))


@pytest.fixture
def busy() -> Sheet:
    scan = scan_of(90, event("bad_start", 1, 5), event("cut", 30, 31), event("freeze", 50, 70))
    return sheet_for(clip_showing(motion=PLANNED), scan=scan)


class TestWhatATakeCarries:
    def test_the_layout_is_the_one_of_the_scan(self, calm: Sheet) -> None:
        assert calm.take is not None
        assert calm.layout is calm.take.layout

    def test_a_take_built_without_its_scan_has_no_layout_and_no_scan_questions(self) -> None:
        sheet = sheet_for(clip_showing(motion=PLANNED))

        assert sheet.layout is None
        assert sheet.presets == ()
        assert not [key for key in keys_of(sheet) if "_seen:" in key]

    def test_a_picture_has_no_layout(self) -> None:
        assert sheet_for(still("scene")).layout is None


class TestTheQuestionsAboutMovement:
    def test_what_the_plan_says_the_take_does_is_asked(self, calm: Sheet) -> None:
        for key in ("action", "end_state", "start_state", "static_holds", "static_push_in"):
            assert key in keys_of(calm)

    def test_the_general_motion_questions_are_asked_of_every_take(self) -> None:
        sheet = sheet_for(a_clip_request("shot"), scan=scan_of(48))

        for key in ("morphing", "scene_flash", "person_pops", "people_count", "limbs_merge"):
            assert key in keys_of(sheet)

    def test_a_picture_is_not_asked_about_movement_even_when_it_is_told_some(self) -> None:
        sheet = sheet_for(still("scene", shows=shows(motion=PLANNED)))

        assert "action" not in keys_of(sheet)
        assert "morphing" not in keys_of(sheet)

    def test_the_severities_are_those_decided(self, calm: Sheet) -> None:
        severity = {question.key: question.severity for question in calm.questions}

        assert severity["action"] == "critical"
        assert severity["static_holds"] == "critical"
        assert severity["end_state"] == "major"
        assert severity["static_push_in"] == "minor"
        assert severity["start_state"] == "minor"

    def test_every_question_about_movement_is_timed_and_the_others_are_not(
        self, calm: Sheet
    ) -> None:
        timed = {question.key for question in calm.questions if question.timed}

        assert {"action", "end_state", "morphing", "person_pops", "static_holds"} <= timed
        assert not timed & {"anatomy", "support", "text", "debris", "shadows"}

    def test_the_critical_ones_come_first_and_the_numbers_follow_that_order(
        self, calm: Sheet
    ) -> None:
        ranks = {"critical": 0, "major": 2, "minor": 3}
        order = [ranks[str(question.severity)] for question in calm.questions]

        assert order == sorted(order)
        assert [question.id for question in calm.questions] == [
            f"Q{number}" for number in range(1, len(calm.questions) + 1)
        ]


def exported_clip(prompt: str, parts: list[str]) -> Json:
    """A take whose prompt the exporter built from the planned movement, as its context says."""
    return a_clip_request(
        "shot",
        input={"duration": "4", "prompt": prompt},
        shows=shows(motion=PLANNED),
        context={"prompt_parts": parts},
    )


PARTS = ["start_state", "action", "end_state"]
EXPORTED = "Starting state: her back to us. she turns to the door. Ending state: facing the door."


class TestTheTextTheSheetReads:
    def test_a_prompt_that_still_holds_the_planned_words_gives_the_questions_as_exported(
        self,
    ) -> None:
        sheet = sheet_for(exported_clip(EXPORTED, PARTS))

        assert {"action", "start_state", "end_state"} <= set(keys_of(sheet))
        assert not [note for note in sheet.notes if "prompt" in note]

    def test_an_end_state_the_edited_prompt_dropped_is_not_asked_in_its_old_words(self) -> None:
        edited = EXPORTED.replace("facing the door", "she leaves")

        sheet = sheet_for(exported_clip(edited, PARTS))

        assert "end_state" not in keys_of(sheet)
        assert not any("facing the door" in question.ask for question in sheet.questions)
        assert any("end_state" in note and "no longer" in note for note in sheet.notes)

    def test_an_edited_action_leaves_the_touch_question_to_the_prompt_words(self) -> None:
        edited = EXPORTED.replace("she turns to the door", "she shoves the cart")

        sheet = sheet_for(exported_clip(edited, PARTS))

        assert "action" not in keys_of(sheet)
        assert any(key.startswith("contact") for key in keys_of(sheet))

    def test_a_prompt_without_a_context_naming_the_part_is_trusted_as_the_plan_wrote_it(
        self,
    ) -> None:
        sheet = sheet_for(exported_clip("she leaves", ["camera"]))

        assert {"action", "start_state", "end_state"} <= set(keys_of(sheet))


class TestTheColourAndTheHitOfATake:
    def test_the_overlay_pass_must_say_what_was_seen(self, calm: Sheet) -> None:
        [overlay] = [q for q in calm.questions if q.key == "overlay"]

        assert overlay.evidence_required

    def test_a_take_is_asked_whether_its_colour_holds_and_a_picture_is_not(
        self, calm: Sheet
    ) -> None:
        [colour] = [q for q in calm.questions if q.key == "colour_holds"]

        assert (colour.severity, colour.tag, colour.timed) == ("major", "colour", True)
        assert colour.evidence_required
        assert "colour_holds" not in keys_of(sheet_for(still("scene", shows=shows(people=[]))))


class TestThePlannedWindowAndThePrompt:
    def test_a_cut_before_the_planned_window_is_a_minor_question(self) -> None:
        request = clip_showing(motion=PLANNED) | {"expect": {"window": {"in_s": 2, "out_s": 3.5}}}

        sheet = sheet_for(request, scan=scan_of(90, event("cut", 30, 31)))

        [asked] = [q for q in sheet.questions if q.key == "cut_seen:30"]
        assert asked.severity == "minor"
        [held] = [q for q in sheet.questions if q.key == "static_holds"]
        assert "from 2 s to 3.5 s" in held.ask

    def test_a_prompt_that_moves_the_camera_drops_the_hold_with_a_note(self) -> None:
        request = clip_showing(motion=PLANNED)
        request["input"] = {"duration": "4", "prompt": "A slow push in as she turns to the door"}

        sheet = sheet_for(request, scan=scan_of(48))

        assert "static_holds" not in keys_of(sheet)
        assert "static_push_in" not in keys_of(sheet)
        assert any("asks the camera to move" in note for note in sheet.notes)


class TestWhatTheScanAdds:
    def test_a_cut_becomes_a_critical_question_among_the_critical_ones(self, busy: Sheet) -> None:
        [asked] = [q for q in busy.questions if q.key == "cut_seen:30"]

        assert asked.severity == "critical"
        assert asked.tag == "cut"
        assert asked.timed
        first_lesser = next(
            number for number, q in enumerate(busy.questions) if q.severity != "critical"
        )
        assert busy.questions.index(asked) < first_lesser

    def test_a_freeze_and_a_bad_start_are_told_as_findings_numbered_apart(
        self, busy: Sheet
    ) -> None:
        assert [(found.id, found.key) for found in busy.presets] == [
            ("S1", "bad_start"),
            ("S2", "freeze"),
        ]
        assert all(found.severity == "major" for found in busy.presets)
        assert all(found.tag == "artefact" for found in busy.presets)
        assert all(found.id not in {q.id for q in busy.questions} for found in busy.presets)

    def test_a_finding_remembers_its_event(self, busy: Sheet) -> None:
        assert [found.preset for found in busy.presets] == [
            event("bad_start", 1, 5),
            event("freeze", 50, 70),
        ]

    def test_a_calm_take_has_no_finding(self, calm: Sheet) -> None:
        assert calm.presets == ()


class TestTheFramesThatWereSent:
    def test_the_labels_of_the_first_and_last_frame_are_kept(self) -> None:
        sheet = sheet_for(*start_and_end(), framed_clip("from", "to"), scan=scan_of(48))

        assert (sheet.sent.first, sheet.sent.last) == ("R1", "R2")

    def test_landing_on_the_last_frame_is_asked_only_when_one_was_sent(self) -> None:
        sent = sheet_for(*start_and_end(), framed_clip("from", "to"), scan=scan_of(48))
        text_only = sheet_for(a_clip_request("shot"), scan=scan_of(48))

        assert "lands_on_last_frame" in keys_of(sent)
        assert "lands_on_last_frame" not in keys_of(text_only)

    def test_the_question_compares_with_the_picture_that_was_sent(self) -> None:
        sheet = sheet_for(*start_and_end(), framed_clip("from", "to"), scan=scan_of(48))

        [asked] = [q for q in sheet.questions if q.key == "lands_on_last_frame"]

        assert asked.labels == ("R2",)
        assert asked.severity == "major"


class TestTheFingerprint:
    def test_the_same_take_has_the_same_code(self) -> None:
        one = sheet_for(clip_showing(motion=PLANNED), scan=scan_of(48))
        two = sheet_for(clip_showing(motion=PLANNED), scan=scan_of(48))

        assert one.fingerprint == two.fingerprint

    def test_a_scan_that_found_an_event_gives_another_code(self, calm: Sheet) -> None:
        cut = sheet_for(clip_showing(motion=PLANNED), scan=scan_of(48, event("cut", 20, 21)))

        assert cut.fingerprint != calm.fingerprint

    def test_a_longer_take_gives_another_code_because_its_cells_differ(self, calm: Sheet) -> None:
        longer = sheet_for(clip_showing(motion=PLANNED), scan=scan_of(72))

        assert keys_of(longer) == keys_of(calm)
        assert longer.fingerprint != calm.fingerprint

    def test_a_finding_of_the_scan_is_part_of_the_code(self, calm: Sheet) -> None:
        frozen = sheet_for(clip_showing(motion=PLANNED), scan=scan_of(48, event("freeze", 10, 30)))

        assert frozen.fingerprint != calm.fingerprint

    def test_a_take_planned_to_do_something_else_has_another_code(self, calm: Sheet) -> None:
        other = sheet_for(clip_showing(motion=motion(action="she sits")), scan=scan_of(48))

        assert other.fingerprint != calm.fingerprint

    def test_a_sheet_without_a_scan_has_a_code_of_its_own(self, calm: Sheet) -> None:
        assert sheet_for(clip_showing(motion=PLANNED)).fingerprint != calm.fingerprint


class TestWhatIsRefused:
    def test_the_scan_of_a_take_is_not_given_to_a_picture(self) -> None:
        plan = parsed(toy_plan(still("scene", shows=shows(people=[person()]))))
        step = plan.step("scene")
        assert step is not None

        with pytest.raises(ValueError, match="take facts belong to a video request"):
            build_sheet(plan, step, take=facts_of(scan_of(48)))

    def test_something_that_is_no_scan_is_not_taken_for_one(self) -> None:
        plan = parsed(toy_plan(a_clip_request("shot")))
        step = plan.step("shot")
        assert step is not None

        with pytest.raises(ValueError, match="take facts belong to a video request"):
            build_sheet(plan, step, take="scan")  # type: ignore[arg-type]
