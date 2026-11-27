"""A redraw that fails on the same tag as the draw before it is not repeated with other words."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from fal_judge_docs import answered, fixable, person, sheet_in, shows, still
from fal_judge_rig import JudgeRig, Laid
from fal_motion_docs import framed_clip
from falkit.command import EXIT_OK, EXIT_REFUSED
from falkit.judge_decision import Faults, Standing, decide

MakeJudge = Callable[..., JudgeRig]
FRAMING = {"result": "fail", "evidence": "frame 1: a wide shot", "fix": "Frame it tight."}


@pytest.fixture
def rig(make_judge: MakeJudge) -> JudgeRig:
    laid = make_judge(still("from", shows=shows(people=[person()])), framed_clip("from"))
    laid.lay(Laid("from"))
    return laid


def answer_for(rig: JudgeRig, step: str, **by_key: object) -> Path:
    return rig.write_answer(answered(sheet_in(rig.plan_now(), step), **by_key))


def first_redraw(rig: JudgeRig) -> None:
    """The picture judged and recorded for its framing, then drawn again."""
    answer = answer_for(rig, "from", framing=FRAMING)
    assert rig.record("from", answer).status == EXIT_OK
    assert rig.redraw("from", answer).status == EXIT_OK
    rig.lay(Laid("from-redraw1"))


class TestARedrawThatFailsAgain:
    def test_the_same_tag_twice_flags_it_and_names_what_to_change(self, rig: JudgeRig) -> None:
        first_redraw(rig)
        again = answer_for(rig, "from-redraw1", framing=FRAMING)

        recorded = rig.record("from-redraw1", again)

        assert recorded.status == EXIT_OK, recorded.err
        assert "flag" in recorded.out
        assert "failed again on framing" in recorded.out
        assert "the reference pictures, Image 1, the size or the endpoint" in recorded.out

    def test_the_redraw_is_refused_and_the_plan_is_left_as_it_was(self, rig: JudgeRig) -> None:
        first_redraw(rig)
        again = answer_for(rig, "from-redraw1", framing=FRAMING)
        before = rig.plan_text()

        done = rig.redraw("from-redraw1", again)

        assert done.status == EXIT_REFUSED
        assert "nothing is drawn again: the decision is flag" in done.err
        assert "would only change words" in done.err
        assert rig.plan_text() == before

    def test_another_tag_allows_the_second_redraw(self, rig: JudgeRig) -> None:
        first_redraw(rig)
        other = answer_for(rig, "from-redraw1", anatomy=fixable())

        done = rig.redraw("from-redraw1", other)

        assert done.status == EXIT_OK, done.err
        assert "from-redraw2" in done.out

    def test_a_new_tag_among_the_old_one_allows_it(self, rig: JudgeRig) -> None:
        first_redraw(rig)
        both = answer_for(rig, "from-redraw1", framing=FRAMING, anatomy=fixable())

        assert rig.redraw("from-redraw1", both).status == EXIT_OK

    def test_a_chain_with_no_record_has_no_history_to_refuse_by(self, rig: JudgeRig) -> None:
        answer = answer_for(rig, "from", framing=FRAMING)
        assert rig.redraw("from", answer).status == EXIT_OK
        rig.lay(Laid("from-redraw1"))

        again = answer_for(rig, "from-redraw1", framing=FRAMING)

        assert rig.redraw("from-redraw1", again).status == EXIT_OK

    def test_a_record_that_cannot_be_read_stops_the_judgement(self, rig: JudgeRig) -> None:
        first_redraw(rig)
        rig.files["from#1"].with_name(rig.files["from#1"].name + ".judge.json").write_text("{")

        done = rig.record("from-redraw1", answer_for(rig, "from-redraw1", framing=FRAMING))

        assert done.status == EXIT_REFUSED
        assert "the chain's history is unknown" in done.err


FAULTS = Faults(1, critical=1, tags=frozenset({"scale"}))


def a_redraw(earlier: frozenset[str], held: int = 1) -> Standing:
    return Standing("image", 2, True, (), held, True, (), earlier_tags=earlier)


class TestTheRule:
    def test_the_first_redraw_of_a_request_is_never_held_back_by_the_tag(self) -> None:
        root = Standing("image", 2, True, (), 0, False, (), earlier_tags=frozenset({"scale"}))

        assert decide(FAULTS, root).decision == "redraw"

    def test_the_same_tag_after_a_redraw_is_a_flag(self) -> None:
        assert decide(FAULTS, a_redraw(frozenset({"scale"}))).decision == "flag"

    def test_a_tag_the_chain_never_failed_on_is_a_redraw(self) -> None:
        assert decide(FAULTS, a_redraw(frozenset({"framing"}))).decision == "redraw"

    def test_a_redraw_with_no_earlier_tags_is_a_redraw(self) -> None:
        assert decide(FAULTS, a_redraw(frozenset())).decision == "redraw"

    def test_a_fault_without_a_tag_never_repeats(self) -> None:
        untagged = Faults(1, critical=1)

        assert decide(untagged, a_redraw(frozenset({"scale"}))).decision == "redraw"

    def test_a_subset_of_the_earlier_tags_repeats_them(self) -> None:
        faults = Faults(1, critical=1, tags=frozenset({"scale"}))

        assert decide(faults, a_redraw(frozenset({"scale", "light"}))).decision == "flag"

    def test_one_new_tag_among_old_ones_is_new(self) -> None:
        faults = Faults(2, critical=2, tags=frozenset({"scale", "light"}))

        assert decide(faults, a_redraw(frozenset({"scale"}))).decision == "redraw"
