"""The counts of the journal: by endpoint, tag, first frame, shot size and prompt length."""

from __future__ import annotations

import pytest
from fal_journal_docs import JournalRig
from fal_ledger_docs import OTHER_SHA, FakeClock
from falkit.journal_calls import join
from falkit.journal_render import delay_text
from falkit.journal_stats import (
    PROMPT_BAND_ENDS,
    Overturns,
    RedoAfterPass,
    Stats,
    Tally,
    prompt_band,
    prompt_bands,
    stats_of,
    words_in,
)
from falkit.journal_store import Journal


def counted(journal: Journal, by: str | None = None) -> Stats:
    return stats_of(join(journal.read().rows), by)


def group(stats: Stats, name: str) -> dict[str, Tally]:
    [found] = [each for each in stats.groups if each.name == name]
    return dict(found.rows)


def words(count: int) -> str:
    return " ".join(["word"] * count)


class TestThePromptBands:
    @pytest.mark.parametrize(
        ("count", "band"),
        [
            (1, "1-50 words"),
            (50, "1-50 words"),
            (51, "51-100 words"),
            (100, "51-100 words"),
            (101, "101-150 words"),
            (150, "101-150 words"),
            (151, "151-200 words"),
            (200, "151-200 words"),
            (201, "201+ words"),
            (4000, "201+ words"),
        ],
    )
    def test_a_count_falls_in_the_band_that_holds_it(self, count: int, band: str) -> None:
        assert prompt_band(count) == band

    def test_no_count_is_unknown(self) -> None:
        assert prompt_band(None) == "unknown"

    def test_the_bands_come_in_order_with_the_unknown_last(self) -> None:
        assert prompt_bands() == (
            "1-50 words",
            "51-100 words",
            "101-150 words",
            "151-200 words",
            "201+ words",
            "unknown",
        )
        assert PROMPT_BAND_ENDS == (50, 100, 150, 200)


class TestTheWordsOfACall:
    def test_the_words_are_counted_in_the_prompt_that_was_sent(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent(prompt=words(7))

        [call] = join(journal.read().rows)

        assert words_in(call) == 7

    def test_the_count_of_the_plan_stands_in_when_there_is_no_sent_row(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.outcome(context={"prompt_words": 33})

        [call] = join(journal.read().rows)

        assert words_in(call) == 33

    def test_a_blank_prompt_falls_back_to_the_count_of_the_plan(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent(prompt="   ")
        journal_rig.outcome(context={"prompt_words": 12})

        [call] = join(journal.read().rows)

        assert words_in(call) == 12

    @pytest.mark.parametrize("bad", [True, "12", 1.5, None])
    def test_a_count_of_the_plan_that_is_no_whole_number_is_no_count(
        self, journal: Journal, journal_rig: JournalRig, bad: object
    ) -> None:
        journal_rig.outcome(context={"prompt_words": bad})

        [call] = join(journal.read().rows)

        assert words_in(call) is None

    def test_a_call_with_neither_has_no_count(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.verdict()

        [call] = join(journal.read().rows)

        assert words_in(call) is None


class TestTheTallyOfACall:
    def test_an_empty_journal_counts_nothing(self, journal: Journal) -> None:
        stats = counted(journal)

        assert stats.total == Tally()
        assert all(not each.rows for each in stats.groups)

    def test_each_call_is_a_pass_a_redo_or_not_judged_yet(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent("a")
        journal_rig.verdict("a", "pass")
        journal_rig.sent("b")
        journal_rig.verdict("b", "redo")
        journal_rig.sent("c")
        journal_rig.sent("d")

        assert counted(journal).total == Tally(calls=4, passed=1, redone=1, unjudged=2, failed=0)

    def test_a_call_that_failed_is_counted_apart_from_its_verdict(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent("a")
        journal_rig.outcome("a", "failed", error={"kind": "timeout"})
        journal_rig.verdict("a", "redo")

        assert counted(journal).total == Tally(calls=1, redone=1, failed=1)

    def test_a_judge_counts_only_what_that_judge_said(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent("a")
        journal_rig.verdict("a", "pass", by="agent")
        journal_rig.verdict("a", "redo", by="user")

        assert counted(journal, "agent").total == Tally(calls=1, passed=1)
        assert counted(journal, "user").total == Tally(calls=1, redone=1)


class TestTheGroups:
    def test_the_groups_are_named_in_one_order(self, journal: Journal) -> None:
        names = [each.name for each in counted(journal).groups]

        assert names == ["endpoint", "tag", "on_frame", "size", "prompt_length"]

    def test_endpoints_come_biggest_first_then_by_name(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent("a", endpoint="fal-ai/zeta")
        journal_rig.sent("b", endpoint="fal-ai/beta")
        journal_rig.sent("c", endpoint="fal-ai/alpha")
        journal_rig.sent("d", endpoint="fal-ai/beta")

        rows = next(each for each in counted(journal).groups if each.name == "endpoint").rows

        assert [(name, tally.calls) for name, tally in rows] == [
            ("fal-ai/beta", 2),
            ("fal-ai/alpha", 1),
            ("fal-ai/zeta", 1),
        ]

    def test_a_call_with_two_tags_counts_in_both(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent("a")
        journal_rig.verdict("a", "redo", tags=["framing", "lips"])
        journal_rig.sent("b")
        journal_rig.verdict("b", "redo", tags=["lips"])

        tags = group(counted(journal), "tag")

        assert (tags["framing"].calls, tags["lips"].calls) == (1, 2)
        assert tags["lips"].redone == 2

    def test_tags_come_in_the_order_of_the_list_and_only_the_named_ones_show(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent("a")
        journal_rig.verdict("a", "redo", tags=["lips", "pull_out"])

        rows = next(each for each in counted(journal).groups if each.name == "tag").rows

        assert [name for name, _ in rows] == ["pull_out", "lips"]

    def test_an_old_other_whose_reason_names_the_action_counts_as_an_action(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent("a")
        journal_rig.verdict("a", "redo", by="judge", tags=["other"], reason="Q14 action: it keeps")

        tags = group(counted(journal), "tag")

        assert tags["action"].calls == 1
        assert "other" not in tags

    @pytest.mark.parametrize("key", ["action", "start_state", "end_state"])
    def test_each_split_out_question_counts_under_its_own_tag(
        self, journal: Journal, journal_rig: JournalRig, key: str
    ) -> None:
        journal_rig.sent("a")
        journal_rig.verdict("a", "redo", by="judge", tags=["other"], reason=f"Q3 {key}: wrong")

        assert group(counted(journal), "tag")[key].redone == 1

    def test_an_old_other_that_also_names_a_fault_that_stays_other_counts_in_both(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent("a")
        reason = "Q14 action: it keeps; at 1 s | Q9 contact: the strike misses"
        journal_rig.verdict("a", "redo", by="judge", tags=["other"], reason=reason)

        tags = group(counted(journal), "tag")

        assert (tags["action"].calls, tags["other"].calls) == (1, 1)

    def test_an_old_other_with_no_question_in_its_reason_stays_other(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent("a")
        journal_rig.verdict("a", "redo", by="user", tags=["other"], reason="user asks for a retake")

        tags = group(counted(journal), "tag")

        assert tags["other"].calls == 1
        assert "action" not in tags

    def test_a_row_without_the_other_tag_is_not_read_for_its_reason(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent("a")
        journal_rig.verdict("a", "redo", by="judge", tags=["cut"], reason="Q14 action: it keeps")

        assert set(group(counted(journal), "tag")) == {"cut"}

    def test_a_judge_is_counted_by_its_own_rows_only(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent("a")
        journal_rig.verdict("a", "redo", by="judge", tags=["other"], reason="Q14 action: it keeps")
        journal_rig.verdict("a", "redo", by="user", tags=["other"], reason="again", sha="1" * 64)

        assert set(group(counted(journal, "user"), "tag")) == {"other"}
        assert set(group(counted(journal, "judge"), "tag")) == {"action"}
        assert set(group(counted(journal), "tag")) == {"action", "other"}

    def test_the_new_tags_come_in_the_order_of_the_list(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent("a")
        journal_rig.verdict("a", "redo", by="user", tags=["style", "end_state", "action"])

        rows = next(each for each in counted(journal).groups if each.name == "tag").rows

        assert [name for name, _ in rows] == ["action", "end_state", "style"]

    def test_a_redo_of_a_passed_take_can_carry_the_style_tag(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent("a")
        journal_rig.verdict("a", "pass", by="agent")
        journal_rig.verdict("a", "redo", by="user", tags=["style"], reason="too clean")

        tags = group(counted(journal), "tag")

        assert tags["style"].redone == 1

    def test_a_refused_call_counts_under_the_filter_tag(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent("a")
        journal_rig.outcome("a", "filtered", error={"kind": "content_policy_violation"})

        assert group(counted(journal), "tag")["filter"].failed == 1

    def test_a_judge_counts_the_tags_that_judge_named(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent("a")
        journal_rig.verdict("a", "redo", by="agent", tags=["cut"])
        journal_rig.verdict("a", "redo", by="user", tags=["lips"], sha=OTHER_SHA)

        assert set(group(counted(journal, "user"), "tag")) == {"lips"}

    def test_the_first_frame_and_the_shot_size_come_from_the_context_of_the_plan(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent("a")
        journal_rig.outcome("a", context={"on_frame": True, "size": "close"})
        journal_rig.verdict("a", "pass")
        journal_rig.sent("b")
        journal_rig.outcome("b", context={"on_frame": False, "size": "wide"})
        journal_rig.verdict("b", "redo")
        journal_rig.sent("c")

        stats = counted(journal)

        first_frame = group(stats, "on_frame")
        assert {key: tally.calls for key, tally in first_frame.items()} == {
            "yes": 1,
            "no": 1,
            "unknown": 1,
        }
        assert (first_frame["yes"].passed, first_frame["no"].redone) == (1, 1)
        assert {key: tally.calls for key, tally in group(stats, "size").items()} == {
            "close": 1,
            "wide": 1,
            "unknown": 1,
        }

    def test_the_first_frame_rows_come_yes_no_unknown(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent("a")
        journal_rig.sent("b")
        journal_rig.outcome("b", context={"on_frame": False})
        journal_rig.sent("c")
        journal_rig.outcome("c", context={"on_frame": True})

        rows = next(each for each in counted(journal).groups if each.name == "on_frame").rows

        assert [name for name, _ in rows] == ["yes", "no", "unknown"]

    @pytest.mark.parametrize("odd", ["yes", 1, None])
    def test_a_first_frame_that_is_not_true_or_false_is_unknown(
        self, journal: Journal, journal_rig: JournalRig, odd: object
    ) -> None:
        journal_rig.sent("a")
        journal_rig.outcome("a", context={"on_frame": odd})

        assert set(group(counted(journal), "on_frame")) == {"unknown"}

    def test_prompts_fall_in_their_bands_in_order(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent("a", prompt=words(250))
        journal_rig.sent("b", prompt=words(10))
        journal_rig.sent("c", prompt=words(60))
        journal_rig.outcome("d")

        rows = next(each for each in counted(journal).groups if each.name == "prompt_length").rows

        assert [name for name, _ in rows] == [
            "1-50 words",
            "51-100 words",
            "201+ words",
            "unknown",
        ]


def remakes(journal: Journal, by: str | None = None) -> tuple[RedoAfterPass, ...]:
    return counted(journal, by).redos_after_pass


class Shots:
    """Sends a call for a step of a plan, judges it, and moves the clock between the two."""

    def __init__(self, rig: JournalRig, clock: FakeClock) -> None:
        self.rig = rig
        self.clock = clock

    def send(
        self, call: str, step: str | None, *, plan: str = "demo", film: str = "/films/harbour"
    ) -> float:
        """The moment the call starts, which is the time of its sent row."""
        started = self.rig.sent(call).t
        self.rig.outcome(call, film=film, plan_id=plan, step_id=step)
        return started

    def judge(self, call: str, verdict: str, *, by: str = "agent", wait: float = 0.0) -> float:
        self.clock.now += wait
        return self.rig.verdict(call, verdict, by=by).t


@pytest.fixture
def shots(journal_rig: JournalRig, clock: FakeClock) -> Shots:
    return Shots(journal_rig, clock)


class TestRedoAfterPass:
    def test_a_redraw_sent_after_a_pass_is_a_redo_with_its_delay(
        self, journal: Journal, shots: Shots
    ) -> None:
        shots.send("a", "s1")
        passed = shots.judge("a", "pass")
        shots.clock.now += 300
        started = shots.send("b", "s1-redraw1")

        assert remakes(journal) == (RedoAfterPass("a", "b", started - passed),)
        assert started - passed == pytest.approx(301.0)

    @pytest.mark.parametrize("step", ["s1", "s1-fix1", "s1-redraw12"])
    def test_a_retake_a_fix_or_any_redraw_of_the_step_is_the_same_shot(
        self, journal: Journal, shots: Shots, step: str
    ) -> None:
        shots.send("a", "s1")
        shots.judge("a", "pass")
        shots.send("b", step)

        assert [(redo.call, redo.redo) for redo in remakes(journal)] == [("a", "b")]

    @pytest.mark.parametrize("step", ["s2", "s1-redraw", "s1-relip1", "s1-redraw0", "s10"])
    def test_another_step_is_another_shot(self, journal: Journal, shots: Shots, step: str) -> None:
        shots.send("a", "s1")
        shots.judge("a", "pass")
        shots.send("b", step)

        assert remakes(journal) == ()

    def test_the_same_step_of_another_plan_or_film_is_another_shot(
        self, journal: Journal, shots: Shots
    ) -> None:
        shots.send("a", "s1")
        shots.judge("a", "pass")
        shots.send("b", "s1", plan="other")
        shots.send("c", "s1", film="/films/orchard")

        assert remakes(journal) == ()

    def test_a_call_made_outside_a_plan_names_no_shot(self, journal: Journal, shots: Shots) -> None:
        shots.send("a", None)
        shots.judge("a", "pass")
        shots.send("b", None)

        assert remakes(journal) == ()

    def test_a_take_sent_before_the_pass_is_no_redo_but_one_sent_after_is(
        self, journal: Journal, shots: Shots
    ) -> None:
        shots.send("a", "s1")
        shots.send("b", "s1")
        assert remakes(journal) == ()

        shots.judge("a", "pass")
        shots.send("c", "s1")

        assert [(redo.call, redo.redo) for redo in remakes(journal)] == [("a", "c")]

    def test_a_shot_made_again_after_a_redo_is_no_redo_after_pass(
        self, journal: Journal, shots: Shots
    ) -> None:
        shots.send("a", "s1")
        shots.judge("a", "redo")
        shots.send("b", "s1-redraw1")

        assert remakes(journal) == ()

    def test_a_pass_overturned_before_the_remake_is_no_redo_after_pass(
        self, journal: Journal, shots: Shots
    ) -> None:
        shots.send("a", "s1")
        shots.judge("a", "pass")
        shots.judge("a", "redo", by="user")
        shots.send("b", "s1-redraw1")

        assert remakes(journal) == ()

    def test_a_pass_overturned_after_the_remake_still_counts(
        self, journal: Journal, shots: Shots
    ) -> None:
        shots.send("a", "s1")
        shots.judge("a", "pass")
        shots.send("b", "s1-redraw1")
        shots.judge("a", "redo", by="user")

        assert [(redo.call, redo.redo) for redo in remakes(journal)] == [("a", "b")]

    def test_by_reads_the_pass_of_that_judge_alone(self, journal: Journal, shots: Shots) -> None:
        shots.send("a", "s1")
        shots.judge("a", "pass", by="agent")
        shots.judge("a", "redo", by="user")
        shots.send("b", "s1-redraw1")

        assert remakes(journal, "user") == ()
        assert [redo.call for redo in remakes(journal, "agent")] == ["a"]

    def test_the_delay_runs_from_the_latest_verdict_before_the_remake(
        self, journal: Journal, shots: Shots
    ) -> None:
        shots.send("a", "s1")
        shots.judge("a", "pass")
        last = shots.judge("a", "pass", wait=100)
        started = shots.send("b", "s1-redraw1")

        assert [redo.delay_s for redo in remakes(journal)] == [started - last]

    def test_each_passed_call_counts_once_against_the_first_remake(
        self, journal: Journal, shots: Shots
    ) -> None:
        shots.send("a", "s1")
        shots.judge("a", "pass")
        shots.send("b", "s1-redraw1")
        shots.judge("b", "pass")
        shots.send("c", "s1-redraw2")

        assert [(redo.call, redo.redo) for redo in remakes(journal)] == [("a", "b"), ("b", "c")]


class TestTheUserOverturningTheAgent:
    def test_a_pass_the_user_turns_to_redo(self, journal: Journal, shots: Shots) -> None:
        shots.send("a", "s1")
        shots.judge("a", "pass")
        shots.judge("a", "redo", by="user")

        assert counted(journal).overturns == Overturns(agent_judged=1, to_redo=1, to_pass=0)

    def test_a_redo_the_user_turns_to_pass(self, journal: Journal, shots: Shots) -> None:
        shots.send("a", "s1")
        shots.judge("a", "redo")
        shots.judge("a", "pass", by="user")

        assert counted(journal).overturns == Overturns(agent_judged=1, to_redo=0, to_pass=1)

    def test_the_user_agreeing_overturns_nothing(self, journal: Journal, shots: Shots) -> None:
        shots.send("a", "s1")
        shots.judge("a", "pass")
        shots.judge("a", "pass", by="user")
        shots.send("b", "s2")
        shots.judge("b", "redo")

        turns = counted(journal).overturns
        assert (turns.agent_judged, turns.overturned) == (2, 0)

    def test_an_agent_verdict_after_the_user_is_not_overturned(
        self, journal: Journal, shots: Shots
    ) -> None:
        shots.send("a", "s1")
        shots.judge("a", "redo", by="user")
        shots.judge("a", "pass")

        assert counted(journal).overturns.overturned == 0

    def test_the_agent_verdict_just_before_the_user_is_the_one_compared(
        self, journal: Journal, shots: Shots
    ) -> None:
        shots.send("a", "s1")
        shots.judge("a", "redo")
        shots.judge("a", "pass")
        shots.judge("a", "pass", by="user")

        assert counted(journal).overturns.overturned == 0

    def test_a_user_verdict_on_another_file_overturns_nothing(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent("a")
        journal_rig.verdict("a", "pass", by="agent")
        journal_rig.verdict("a", "redo", by="user", sha=OTHER_SHA)

        assert counted(journal).overturns == Overturns(agent_judged=1)

    def test_a_call_turned_both_ways_counts_once_as_a_redo(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent("a")
        journal_rig.verdict("a", "pass", by="agent")
        journal_rig.verdict("a", "redo", by="agent", sha=OTHER_SHA)
        journal_rig.verdict("a", "redo", by="user")
        journal_rig.verdict("a", "pass", by="user", sha=OTHER_SHA)

        assert counted(journal).overturns == Overturns(agent_judged=1, to_redo=1, to_pass=0)

    def test_calls_the_agent_never_judged_are_not_counted(
        self, journal: Journal, shots: Shots
    ) -> None:
        shots.send("a", "s1")
        shots.judge("a", "redo", by="user")
        shots.send("b", "s2")
        shots.judge("b", "pass", by="judge")

        assert counted(journal).overturns == Overturns()

    def test_by_does_not_change_what_the_user_overturned(
        self, journal: Journal, shots: Shots
    ) -> None:
        shots.send("a", "s1")
        shots.judge("a", "pass")
        shots.judge("a", "redo", by="user")

        assert counted(journal, "judge").overturns == counted(journal).overturns


class TestTheDelayText:
    @pytest.mark.parametrize(
        ("seconds", "text"),
        [
            (0.0, "0 s"),
            (59.4, "59 s"),
            (59.6, "1 min 00 s"),
            (61.0, "1 min 01 s"),
            (3599.0, "59 min 59 s"),
            (3600.0, "1 h 00 min"),
            (90061.0, "25 h 01 min"),
        ],
    )
    def test_a_delay_is_written_in_the_largest_fitting_unit(
        self, seconds: float, text: str
    ) -> None:
        assert delay_text(seconds) == text
