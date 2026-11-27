"""The pair sheet: its questions by the kind of joint, its code, and how it reads as text, JSON."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
from fal_motion_docs import scan_of
from fal_plan_docs import ABSENT, Json, parsed, plan, request
from falkit.judge_files import JudgedFile, ReferenceFile
from falkit.judge_pair_sheet import (
    PAIR_ANSWER_RULES,
    PairSheet,
    PairSheetView,
    ShownTake,
    build_pair_sheet,
    pair_sheet_document,
    pair_sheet_text,
)
from falkit.judge_pairs import pair_of
from falkit.judge_questions import PairQuestion, shipped_questions
from falkit.plan_model import Plan

CALM = scan_of(72)
OUT: Json = {
    "id": "j1",
    "with": "b",
    "shot": "s1",
    "with_shot": "s2",
    "side": "before",
    "kind": "cut",
    "at_s": 1.5,
}
IN: Json = OUT | {"with": "a", "shot": "s2", "with_shot": "s1", "side": "after", "at_s": 0.0}
CUT_ORDER = [
    "counts",
    "wardrobe_hair",
    "prop_hand_state",
    "screen_direction",
    "light_hour",
    "place",
    "matching_action",
]
CONTINUOUS_ORDER = [
    "wardrobe_hair",
    "prop_hand_state",
    "counts",
    "screen_direction",
    "light_hour",
    "place",
    "matching_action",
]


def take(name: str, *joins: Json, prompt: str = "waves") -> Json:
    return request(id=name, joins=list(joins) or ABSENT, input={"duration": "4", "prompt": prompt})


def joined(*requests: Json) -> Plan:
    return parsed(plan(*requests, contract_version="0.7.0"))


def shown(found: Plan, step_id: str, *references: ReferenceFile) -> ShownTake:
    step = found.step(step_id)
    assert step is not None
    judged = JudgedFile(Path(f"/takes/{step_id}.mp4"), "0" * 64, "video", None, None)
    return ShownTake(judged, CALM, step, references)


def sheet_of(found: Plan, joint: str = "j1") -> PairSheet:
    pair = pair_of(found, joint)
    return build_pair_sheet(
        pair, shown(found, pair.earlier.current.id), shown(found, pair.later.current.id)
    )


def view_of(sheet: PairSheet) -> PairSheetView:
    drawn = tuple(Path(f"/frames/{each.ref}.png") for each in sheet.frames.all)
    return PairSheetView("demo", sheet, drawn)


def cut(**both: object) -> Plan:
    """A cut from take a into take b; `both` goes on the two sides, which must agree on it."""
    return joined(take("a", OUT | both), take("b", IN | both))


class TestTheQuestions:
    def test_a_cut_asks_the_critical_ones_first_then_the_major_then_the_minor(self) -> None:
        sheet = sheet_of(cut())

        assert [q.key for q in sheet.questions] == CUT_ORDER
        assert [q.id for q in sheet.questions] == [f"P{n}" for n in range(1, 8)]
        assert [q.severity for q in sheet.questions] == ["critical"] + ["major"] * 5 + ["minor"]

    def test_a_continuous_joint_weighs_them_as_its_own_column_says(self) -> None:
        sheet = sheet_of(cut(kind="continuous"))

        assert [q.key for q in sheet.questions] == CONTINUOUS_ORDER
        assert [q.severity for q in sheet.questions] == ["critical"] * 4 + ["major"] * 3

    def test_every_question_asks_for_what_each_side_shows_even_on_a_pass(self) -> None:
        assert all(q.evidence_required for q in sheet_of(cut()).questions)

    def test_the_questions_given_replace_the_shipped_ones(self) -> None:
        found = cut()
        pair = pair_of(found, "j1")
        only = PairQuestion("hat", "wardrobe", "Same hat?", "Name the hat.", "major", "minor")

        sheet = build_pair_sheet(pair, shown(found, "a"), shown(found, "b"), [only])

        assert [(q.id, q.key, q.severity) for q in sheet.questions] == [("P1", "hat", "minor")]

    def test_a_sheet_without_questions_is_refused(self) -> None:
        found = cut()

        with pytest.raises(ValueError, match="at least one pair question"):
            build_pair_sheet(pair_of(found, "j1"), shown(found, "a"), shown(found, "b"), [])

    def test_what_is_no_shown_take_is_refused(self) -> None:
        found = cut()

        with pytest.raises(ValueError, match="later must be a ShownTake, got 'b'"):
            build_pair_sheet(pair_of(found, "j1"), shown(found, "a"), "b")  # type: ignore[arg-type]


class TestTheSheetCode:
    def test_the_same_joint_and_takes_give_the_same_code(self) -> None:
        assert sheet_of(cut()).fingerprint == sheet_of(cut()).fingerprint

    @pytest.mark.parametrize(
        "other",
        [
            joined(take("a", OUT), take("b", IN, prompt="the tide turns")),
            joined(take("a", OUT | {"at_s": 2.5}), take("b", IN)),
            cut(kind="continuous"),
            cut(carried=["the hat"]),
        ],
        ids=["later prompt", "out point", "kind", "carried"],
    )
    def test_it_moves_with_a_prompt_the_frames_the_kind_and_what_carries(self, other: Plan) -> None:
        assert sheet_of(other).fingerprint != sheet_of(cut()).fingerprint


class TestTheText:
    def test_each_side_lists_its_frames_with_the_moment_each_stands_for(self) -> None:
        out = pair_sheet_text(view_of(sheet_of(cut())))

        assert "pair sheet: joint j1 (cut), plan demo" in out
        assert "before the joint, take A: request a, shot s1, out point 1.50 s" in out
        assert "  A1  frame 25, 1.00 s: 0.5 s before the out point  /frames/A1.png" in out
        assert "  A2  frame 37, 1.50 s: the out point  /frames/A2.png" in out
        assert "after the joint, take B: request b, shot s2, in point 0.00 s" in out
        assert "  B1  frame 1, 0.00 s: the in point  /frames/B1.png" in out
        assert "  B2  frame 13, 0.50 s: 0.5 s after the in point  /frames/B2.png" in out
        assert "  prompt: waves" in out

    def test_a_side_drawn_again_names_the_request_that_carries_the_joint(self) -> None:
        found = joined(take("a", OUT), take("b", IN), request(id="b-redraw1", redraws="b"))

        out = pair_sheet_text(view_of(sheet_of(found)))

        assert "take B: request b-redraw1 (drawn again for b, which carries the joint)" in out

    def test_what_the_plan_says_at_the_joint_is_told_in_its_words(self) -> None:
        light = [{"source": "the low sun", "side": "left"}, {"source": "a lamp", "side": "above"}]
        found = joined(
            take("a", OUT | {"scene": "pier", "axis": "a", "light": light, "carried": ["a hat"]}),
            take("b", IN | {"scene": "pier", "axis": "b", "carried": ["a hat"]}),
        )

        out = pair_sheet_text(view_of(sheet_of(found)))

        assert "  scene: pier\n" in out
        assert "  camera side of the line of action: A a, B b" in out
        assert (
            "  light, as each take's camera sees it: A the low sun from the left; a lamp from "
            "above; B not named"
        ) in out
        assert "  carried across the joint:\n    - a hat\n" in out

    def test_a_joint_into_another_scene_names_both(self) -> None:
        found = joined(take("a", OUT | {"scene": "pier"}), take("b", IN | {"scene": "deck"}))

        assert "  scene: A pier, B deck" in pair_sheet_text(view_of(sheet_of(found)))

    def test_a_joint_the_plan_says_nothing_more_about_says_so(self) -> None:
        out = pair_sheet_text(view_of(sheet_of(cut())))

        assert "the plan at the joint (its own words):\n  nothing besides the two shots" in out

    def test_references_are_listed_per_take_and_a_lost_one_is_a_note(self) -> None:
        found = cut()
        pair = pair_of(found, "j1")
        plate = ReferenceFile("R1", "@ref:plate", "plate", Path("/media/plate.png"))
        lost = ReferenceFile("R1", "@file:/gone.png", None, None, "no such file")
        sheet = build_pair_sheet(pair, shown(found, "a", plate), shown(found, "b", lost))

        out = pair_sheet_text(view_of(sheet))

        assert "references of take A (pictures it was made from; open each with Read):" in out
        assert "  R1  @ref:plate  (request plate)  /media/plate.png" in out
        assert "  R1  @file:/gone.png  (local file)  NOT FOUND: no such file" in out
        assert "  - take B R1 @file:/gone.png: no such file" in out

    def test_two_windows_of_one_take_are_told_to_come_from_one_file(self) -> None:
        found = joined(take("a", OUT | {"with": "a"}, IN | {"with": "a", "at_s": 2.0}))

        out = pair_sheet_text(view_of(sheet_of(found)))

        assert "A and B are two windows of one take" in out

    def test_the_questions_come_after_the_takes_with_the_answer_rules(self) -> None:
        out = pair_sheet_text(view_of(sheet_of(cut())))

        assert out.index("questions (name what each side shows first") > out.index("take B")
        assert "P1  [critical]  counts" in out
        assert '"frames": ["A2", "B1"]' in out
        assert all(f"  - {rule}" in out for rule in PAIR_ANSWER_RULES)

    def test_the_skeleton_lists_each_question_with_the_fields_a_pair_answer_needs(self) -> None:
        sheet = sheet_of(cut())
        out = pair_sheet_text(view_of(sheet))

        skeleton = json.loads(out[out.index("{", out.index("to fill in:")) :].split("\nrules:")[0])

        assert skeleton["sheet"] == sheet.fingerprint
        assert list(skeleton["answers"]) == [each.id for each in sheet.questions]
        assert set(skeleton["answers"]["P1"]) == {"evidence", "result", "fix", "frames"}
        assert pair_sheet_document(view_of(sheet))["answer_skeleton"] == skeleton

    def test_plan_words_cannot_steer_the_terminal(self) -> None:
        found = cut(carried=["a hat\x1b[2J"])

        assert "    - a hat?[2J" in pair_sheet_text(view_of(sheet_of(found)))


class TestTheDocument:
    def test_each_side_carries_its_take_its_frames_and_the_joint_entry(self) -> None:
        found = joined(
            take("a", OUT | {"axis": "a"}), take("b", IN), request(id="b-redraw1", redraws="b")
        )

        document = pair_sheet_document(view_of(sheet_of(found)))

        later = document["later"]
        assert isinstance(later, dict)
        assert (later["request"], later["joint_on"], later["shot"]) == ("b-redraw1", "b", "s2")
        assert later["frames"][0] == {
            "ref": "B1",
            "frame": 1,
            "seconds": 0.0,
            "role": "the in point",
            "path": "/frames/B1.png",
        }
        earlier = document["earlier"]
        assert isinstance(earlier, dict)
        assert (earlier["axis"], earlier["light"], earlier["file"]) == ("a", None, "/takes/a.mp4")

    def test_it_carries_the_code_the_questions_and_the_rules(self) -> None:
        sheet = sheet_of(cut())

        document = pair_sheet_document(view_of(sheet))

        assert (document["joint"], document["kind"], document["sheet"]) == (
            "j1",
            "cut",
            sheet.fingerprint,
        )
        questions = document["questions"]
        assert isinstance(questions, list)
        assert [q["key"] for q in questions] == CUT_ORDER
        assert all(q["evidence_required"] is True for q in questions)
        assert document["answer_rules"] == list(PAIR_ANSWER_RULES)


def test_the_shipped_pair_block_is_what_the_sheet_asks() -> None:
    keys = {question.id for question in shipped_questions().pair}

    assert keys == set(CUT_ORDER)


def test_a_view_whose_paths_do_not_match_the_frames_is_refused() -> None:
    with pytest.raises(ValueError, match=r"shows 4 frame\(s\), but 1 path\(s\) are given"):
        replace(view_of(sheet_of(cut())), drawn=(Path("/frames/A1.png"),))
