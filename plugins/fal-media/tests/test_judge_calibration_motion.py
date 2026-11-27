"""The motion judge's calibration round, replayed offline: every judged take's decision is pinned.

The tuning half chose the wording and only pins decisions; the held-out half was judged once and is
the one a tally may count. A replay refuses wording other than the one its answers were given to.
"""

from __future__ import annotations

import os
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
from fal_judge_calibration import (
    SHEET_TEXT,
    MotionRound,
    PendingRound,
    PendingWording,
    StaleRound,
    asked_of,
    decisions_agree,
    held_out_tally,
    leaked,
    pending_wordings,
    questions_agree,
    rules_of,
    second_judges,
    unless_pending,
    wording_of,
)

MOTION = MotionRound()
JUDGED = MOTION.judged
TAKES = [item for item in JUDGED if "repeat_of" not in item]
# The release step sets it; between a wording change and its fresh round the gate stays green.
RELEASE = os.environ.get("MOZG_VIDEO_RELEASE") == "1"
ANATOMY_REWORDED = PendingWording("outline anatomy", "anatomy", frozenset({"anatomy"}), False)
TEXT_CHANGED = PendingWording("end-state block", "end_state", frozenset(), True)


def current(label: str) -> dict[str, Any]:
    """A record whose hashes are today's, so a test of the guard ignores real wording changes."""
    item = MOTION.item(label)
    sheet = MOTION.sheet_for(item)
    rules = rules_of(sheet, item["request"]["input"].get("prompt"))
    return item | {"asked": asked_of(sheet), "rules": rules, "wording": wording_of(sheet)}


def moved(label: str, *, question: str | None = None, text: bool = False) -> dict[str, Any]:
    """A record whose question or sheet text reads as changed since its answers were given."""
    item = current(label)
    asked = item["asked"] | ({question: "0" * 16} if question else {})
    return item | {"asked": asked, "rules": "0" * 16 if text else item["rules"]}


def strings_in(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [text for each in value.values() for text in strings_in(each)]
    if isinstance(value, list):
        return [text for each in value for text in strings_in(each)]
    return []


@pytest.mark.parametrize("item", JUDGED, ids=[item["file"] for item in JUDGED])
class TestEachJudgedTake:
    def test_the_replayed_decision_is_the_recorded_one(self, item: dict[str, Any]) -> None:
        _, answer = unless_pending(lambda: MOTION.answer_of(item))

        assert MOTION.decision_of(item, answer) == item["decision"]

    def test_every_picture_and_slice_it_was_sent_is_a_neutral_stand_in(
        self, item: dict[str, Any]
    ) -> None:
        links = [text for text in strings_in(item["request"]) if text.startswith("@")]

        assert all(link.startswith(("@file:refs/", "@slice:refs/")) for link in links)


class TestTheWordingGuard:
    def test_a_take_answered_under_other_wording_is_refused(self) -> None:
        item = current("s35-r30") | {"wording": "0" * 16}

        with pytest.raises(StaleRound, match="other wording"):
            MOTION.answer_of(item)

    def test_an_answer_that_skips_a_question_is_refused(self) -> None:
        item = current("s35-r30")
        answers = dict(item["answers"])
        answers.pop("anatomy")

        with pytest.raises(StaleRound, match="other questions"):
            MOTION.answer_of(item | {"answers": answers})


class TestThePendingWording:
    def test_a_reworded_question_no_pending_change_names_is_refused_as_stale(self) -> None:
        with pytest.raises(StaleRound, match=r"other wording \(anatomy\), and no pending"):
            MotionRound(pending=()).answer_of(moved("s35-r30", question="anatomy"))

    def test_a_reworded_question_a_pending_change_names_waits_by_that_name(self) -> None:
        round_ = MotionRound(pending=(ANATOMY_REWORDED,))

        with pytest.raises(
            PendingRound, match="s35-r30 waits for the fresh round of outline anatomy"
        ):
            round_.answer_of(moved("s35-r30", question="anatomy"))

    def test_a_pending_change_of_another_question_does_not_cover_it(self) -> None:
        with pytest.raises(StaleRound, match=r"\(support\)"):
            MotionRound(pending=(ANATOMY_REWORDED,)).answer_of(moved("s35-r30", question="support"))

    def test_a_moved_sheet_text_is_named_and_refused_without_a_pending_change(self) -> None:
        with pytest.raises(StaleRound, match=f"\\({SHEET_TEXT}\\)"):
            MotionRound(pending=(ANATOMY_REWORDED,)).answer_of(moved("s35-r30", text=True))

    def test_a_moved_sheet_text_waits_when_a_pending_change_names_the_text(self) -> None:
        with pytest.raises(PendingRound, match="end-state block"):
            MotionRound(pending=(TEXT_CHANGED,)).answer_of(moved("s35-r30", text=True))

    def test_both_moves_wait_only_when_each_is_named(self) -> None:
        item = moved("s35-r30", question="anatomy", text=True)

        with pytest.raises(PendingRound, match="outline anatomy, end-state block"):
            MotionRound(pending=(ANATOMY_REWORDED, TEXT_CHANGED)).answer_of(item)

    def test_a_question_the_sheet_no_longer_asks_counts_as_moved(self) -> None:
        item = current("s35-r30")
        asked = item["asked"] | {"retired": "0" * 16}

        with pytest.raises(StaleRound, match=r"\(retired\)"):
            MotionRound(pending=()).answer_of(item | {"asked": asked})

    def test_a_record_whose_wording_did_not_move_names_no_change(self) -> None:
        item = current("s35-r30")

        assert MOTION.changes(item, MOTION.sheet_for(item)) == []

    def test_each_moved_question_is_named_once_in_key_order(self) -> None:
        item = moved("s35-r30", question="support", text=True)
        item["asked"] = item["asked"] | {"anatomy": "1" * 16}

        assert MOTION.changes(item, MOTION.sheet_for(item)) == ["anatomy", "support", SHEET_TEXT]

    def test_a_pending_record_is_skipped_with_the_reason(self) -> None:
        round_ = MotionRound(pending=(ANATOMY_REWORDED,))
        item = moved("s35-r30", question="anatomy")

        with pytest.raises(pytest.skip.Exception, match="outline anatomy"):
            unless_pending(lambda: round_.answer_of(item))


class TestThePendingFile:
    def test_each_change_has_its_own_name(self) -> None:
        names = [each.name for each in pending_wordings()]

        assert len(names) == len(set(names))

    def test_each_change_names_what_it_moves(self) -> None:
        assert all(each.questions or each.sheet_text for each in pending_wordings())

    def test_an_empty_list_holds_nothing_back(self, tmp_path: Path) -> None:
        path = tmp_path / "pending.json"
        path.write_text('{"about": "", "pending": []}', encoding="utf-8")

        assert pending_wordings(path) == ()

    def test_a_listed_change_is_read_with_its_keys(self, tmp_path: Path) -> None:
        path = tmp_path / "pending.json"
        entry = '{"name": "n", "item": "R1", "questions": ["contact"], "sheet_text": true}'
        path.write_text(f'{{"about": "", "pending": [{entry}]}}', encoding="utf-8")

        assert pending_wordings(path) == (PendingWording("n", "R1", frozenset({"contact"}), True),)


class TestTheReleaseCheck:
    @pytest.mark.skipif(not RELEASE, reason="only the release step sets MOZG_VIDEO_RELEASE=1")
    def test_no_wording_waits_for_a_fresh_round_at_a_release(self) -> None:
        assert [each.name for each in pending_wordings() if not each.waived] == []


class TestAWaiver:
    def test_a_waived_change_is_read_with_its_waiver(self, tmp_path: Path) -> None:
        path = tmp_path / "pending.json"
        entry = '{"name": "n", "item": "hold", "questions": [], "sheet_text": true, "waived": "x"}'
        path.write_text(f'{{"about": "", "pending": [{entry}]}}', encoding="utf-8")

        assert pending_wordings(path) == (PendingWording("n", "hold", frozenset(), True, "x"),)

    def test_a_waived_change_still_skips_its_replays(self) -> None:
        waived = PendingWording("w", "hold", frozenset({"anatomy"}), False, "waived")

        assert waived.covers("anatomy")


class TestTheSplit:
    def test_each_half_holds_the_takes_of_its_classes(self) -> None:
        counts = Counter((item["half"], item["class"]) for item in TAKES)

        assert counts == {
            ("tuning", "rejected"): 7,
            ("tuning", "accepted"): 6,
            ("tuning", "clean"): 4,
            ("held_out", "rejected"): 8,
            ("held_out", "accepted"): 5,
            ("held_out", "clean"): 2,
        }

    def test_only_the_held_out_take_whose_shot_was_tuned_on_is_marked_a_leak(self) -> None:
        assert [item["file"] for item in JUDGED if "leak" in item] == ["s39-r31"]
        assert MOTION.item("s39-r31")["half"] == "held_out"
        assert MOTION.item("s39-r30")["half"] == "tuning"

    def test_every_label_says_who_gave_it(self) -> None:
        agent = sorted(item["file"] for item in TAKES if item["labeller"] == "agent")

        assert {item["labeller"] for item in JUDGED} == {"owner", "agent"}
        assert agent == ["s23-x3", "s23-x4", "s37-x1", "s42-x1"]


class TestTheRelabel:
    def test_a_review_of_the_cut_corrected_four_labels_and_moved_no_take(self) -> None:
        relabelled = {
            item["file"]: (item["half"], item["class"]) for item in TAKES if "relabelled" in item
        }

        assert relabelled == {
            "s35-r30": ("held_out", "rejected"),
            "s37-r30": ("held_out", "rejected"),
            "i18-r30": ("tuning", "accepted"),
            "s39-r33": ("tuning", "accepted"),
        }

    @pytest.mark.parametrize(
        ("label", "fault"),
        [("i18-r30", "anatomy"), ("s39-r33", "no contact"), ("s35-r30", "mirror")],
    )
    def test_the_corrected_truth_names_the_fault_the_review_found(
        self, label: str, fault: str
    ) -> None:
        assert fault in MOTION.item(label)["truth"]


class TestTheHeldOutTally:
    def test_decisions_are_counted_by_labeller_and_class_without_the_leak(self) -> None:
        assert held_out_tally(JUDGED) == {
            ("agent", "rejected"): {"redraw": 2},
            ("owner", "accepted"): {"redraw": 1, "flag": 4},
            ("owner", "clean"): {"pass": 2},
            ("owner", "rejected"): {"redraw": 4, "flag": 1},
        }

    def test_the_tally_counts_fourteen_takes(self) -> None:
        assert sum(sum(each.values()) for each in held_out_tally(JUDGED).values()) == 14

    def test_the_leaked_take_is_reported_on_its_own_line(self) -> None:
        assert leaked(JUDGED) == {"s39-r31": "redraw"}

    def test_a_second_judge_of_a_take_is_not_counted_twice(self) -> None:
        repeat = MOTION.item("s39-r30") | {"half": "held_out", "repeat_of": "s39-r30"}

        assert held_out_tally([repeat]) == {}


class TestTheReflectionRule:
    def test_the_figures_in_the_mirrored_wall_are_counted_as_people(self) -> None:
        # The take whose extra figures were once passed as reflections; it chose the wording.
        item = MOTION.item("s39-r30")
        _, answer = unless_pending(lambda: MOTION.answer_of(item))

        acting = {entry.question.key for entry in answer.acting}
        assert {"extra_person", "people_count"} <= acting
        assert MOTION.decision_of(item, answer) == "redraw"


class TestTheMirrorMissesAskTheNamedPerson:
    """The two takes where a person stood inside the mirror passed once the premise spared the
    planned figure; naming the person who is meant to be seen in the glass asks about them alone."""

    @pytest.mark.parametrize("label", ["s35-r30", "s37-r30"])
    def test_the_replay_asks_the_question_of_the_person_in_front_of_the_glass(
        self, label: str
    ) -> None:
        item = MOTION.item(label)
        request = {**item["request"], "shows": {**item["request"]["shows"]}}
        people = [dict(each) for each in request["shows"]["people"]]
        people[0]["seen_in"] = "the mirrored wall"
        request["shows"]["people"] = people

        sheet = MOTION.sheet_for({**item, "request": request})

        [own] = [question for question in sheet.questions if question.key == "reflection_of:Mara"]
        assert "stands inside the glass" in own.look_for
        assert "the silhouette" not in own.look_for.casefold()

    @pytest.mark.parametrize("label", ["s35-r30", "s37-r30"])
    def test_the_recorded_sheet_asks_it_of_the_figure_planned_inside_the_glass(
        self, label: str
    ) -> None:
        assert "reflection_of:The silhouette" in MOTION.item(label)["answers"]

    @pytest.mark.parametrize("label", ["s35-r30", "s37-r30", "s35-r30-j2", "s37-r30-j2"])
    def test_every_judge_answered_it_and_passed_the_figure_so_the_reviewed_fault_stays_missed(
        self, label: str
    ) -> None:
        # Worded for a figure planned inside the glass, it is no longer left unverified; the
        # judges still pass the planned figure and the fault a reviewer saw is caught elsewhere.
        entry = MOTION.item(label)["answers"]["reflection_of:The silhouette"]

        assert entry["result"] == "pass"

    def test_the_rejected_take_where_the_figure_walks_out_of_the_glass_fails_it(self) -> None:
        entry = MOTION.item("s37-x1")["answers"]["reflection_of:The silhouette"]

        assert entry["result"] == "fail"


class TestTheTwoJudgesOfAHeldOutTake:
    def test_every_held_out_take_has_a_second_judge_and_no_tuning_take_does(self) -> None:
        seconds = {first["file"] for first, _ in second_judges(JUDGED)}

        assert seconds == {
            item["file"]
            for item in JUDGED
            if item["half"] == "held_out" and "repeat_of" not in item
        }

    def test_the_two_judges_gave_the_same_decision_to_twelve_of_fifteen(self) -> None:
        assert decisions_agree(JUDGED) == (12, 15)

    def test_the_two_judges_shared_488_of_514_question_results(self) -> None:
        assert questions_agree(JUDGED) == (488, 514)

    def test_the_takes_they_decided_otherwise_are_s23_x4_i14_and_i13_r32(self) -> None:
        apart = [
            first["file"]
            for first, second in second_judges(JUDGED)
            if first["decision"] != second["decision"]
        ]

        assert apart == ["s23-x4", "i14-r30", "i13-r32"]
