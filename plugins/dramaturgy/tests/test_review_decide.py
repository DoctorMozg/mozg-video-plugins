"""Decisions that stay decided: waivers, dismissals and kept findings written into the tail."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

import pytest
from artifact_docs import MakeArtifact
from artifact_docs import make_artifact as make_artifact  # the fixture
from dramakit.package_artifact import Artifact
from dramakit.review_decide import DecideContext, Decided, Role, decide_all
from dramakit.rules import RuleRegistry
from fixtures_rules import TODAY
from review_docs import (
    BEAT,
    BEAT_AT,
    BEAT_QUOTE,
    FIX,
    REWRITTEN,
    as_written,
    entries_of,
    good,
)
from review_docs import review_registry as review_registry  # the fixture

Entry = dict[str, object]
Decide = Callable[..., Decided]

STAMP = TODAY.isoformat()
# Quotes the beat as REWRITTEN has it; the harbour example itself does not back it.
OTHER_QUOTE = f'{BEAT} is "an empty misty harbour wakes before the town"; nobody acts in it'
# Another quote that the harbour example does back, so an entry of it is never stale.
STANDING_QUOTE = f'{BEAT} is "an empty misty harbour"; nobody acts in it'
EARLIER: Entry = {"reason": "The quiet opening is the point.", "on": "2026-10-24"}
LIVE_QUOTE = "the script body holds 81 words, the file 81 (script.words)"
LIVE: Entry = {
    "rule": "TIM-009",
    "tier": "craft_default",
    "severity": "warning",
    "message": "The script has 81 words in 16 s.",
    "quote": LIVE_QUOTE,
    "status": "verified",
    "skill": "drama-script",
    "path": "script.words",
    "fix_kind": "creative",
}
SCRIPTED = {"rule": "SHT-011", "message": "All four shots are planned at the same length."}
SECOND_BEAT_QUOTE = (
    'script.beats[b2].state_change is "the fisherman leaves the harbour for open water"; no one'
)
# The finding of a run of `dramakit check`, which names the third shot by its position.
LIVE_SHOT_AT = "shots[2].planned_s"
LIVE_SHOT = "shots[s03].planned_s"
LIVE_AT_A_SHOT: Entry = {
    **LIVE,
    "path": LIVE_SHOT_AT,
    "quote": "shots[2].planned_s is 4, the least the window allows",
}


def _dropped(what: str) -> str:
    """The note that says an entry went because the text it quotes is gone from the artifact."""
    return (
        f"the {what} for SCR-029 at {BEAT} is dropped: the quoted text is no longer in the artifact"
    )


def judged(**changes: object) -> Entry:
    """A finding of SCR-029 as `review record` stores it; `changes` replace, None removes."""
    base: Entry = {
        "rule": "SCR-029",
        "tier": "craft_default",
        "severity": "warning",
        "message": "The first beat spends its opening on the place alone.",
        "quote": BEAT_QUOTE,
        "status": "unverified",
        "skill": "drama-story",
        "path": BEAT,
    }
    return {key: value for key, value in {**base, **changes}.items() if value is not None}


def waive(rule: object = "SCR-029", path: object = BEAT, **changes: object) -> Entry:
    return {"rule": rule, "path": path, "decision": "waive", "reason": " The point. ", **changes}


def dismiss(rule: object = "SCR-029", path: object = BEAT, **changes: object) -> Entry:
    return {"rule": rule, "path": path, "decision": "dismiss", **changes}


def resolve(rule: object = "SCR-029", path: object = BEAT, **changes: object) -> Entry:
    note = "Inserts i3 and i8 moved from 1.0 s to 1.5 s."
    return {"rule": rule, "path": path, "decision": "resolve", "note": note, **changes}


def keep(**changes: object) -> Entry:
    """A decision to keep the finding `good()` describes, with the reason of the user."""
    body = {
        key: value
        for key, value in good().items()
        if key
        in {"rule", "severity", "message", "quote", "path", "fix_kind", "suggested_fix", "refs"}
    }
    return {**body, "decision": "keep", "reason": "Kept as it is.", **changes}


@pytest.fixture
def decide(review_registry: RuleRegistry, make_artifact: MakeArtifact) -> Decide:
    """Applies decisions to a tail against the harbour example, or against `artifact`; `live` are
    check findings and `role` is who is deciding.
    """

    def run(
        decisions: list[object],
        tail: list[object] | None = None,
        live: list[Entry] | None = None,
        today: date = TODAY,
        *,
        artifact: Artifact | None = None,
        role: Role | None = None,
    ) -> Decided:
        context = DecideContext(
            review_registry, artifact or make_artifact(), live or [], today, role
        )
        return decide_all(decisions, [judged()] if tail is None else tail, context)

    return run


class TestWaiveAJudgedFinding:
    def test_the_waiver_gets_the_reason_of_the_user_and_the_day(self, decide: Decide) -> None:
        result = decide([waive()])

        assert result.findings == (judged(waiver={"reason": "The point.", "on": STAMP}),)
        assert result.lines == (f"waived SCR-029 {BEAT} on {STAMP}",)
        assert (result.refused, result.written) == (0, 1)

    def test_the_day_is_the_one_the_command_was_given(self, decide: Decide) -> None:
        result = decide([waive()], today=date(2027, 1, 2))

        assert entries_of(result.findings)[0]["waiver"] == {
            "reason": "The point.",
            "on": "2027-01-02",
        }

    def test_the_given_tail_is_not_changed_in_place(self, decide: Decide) -> None:
        tail: list[object] = [judged()]

        decide([waive()], tail)

        assert tail == [judged()]

    def test_a_second_waiver_does_not_overwrite_the_first(self, decide: Decide) -> None:
        tail: list[object] = [judged(waiver=EARLIER)]

        result = decide([waive(reason="Second.")], tail)

        assert result.refused == 1
        assert result.lines == (f"refused SCR-029 {BEAT}: already waived on 2026-10-24",)
        assert result.findings == tuple(tail)

    def test_a_waiver_goes_to_the_finding_that_has_none_yet(self, decide: Decide) -> None:
        stale = judged(quote=OTHER_QUOTE, waiver=EARLIER)
        tail: list[object] = [stale, judged()]

        result = decide([waive()], tail)

        assert result.findings[0] == stale
        assert result.findings[1] == judged(waiver={"reason": "The point.", "on": STAMP})

    def test_two_decisions_of_a_file_apply_one_after_the_other(self, decide: Decide) -> None:
        result = decide([waive(reason="First."), waive(reason="Second.")])

        assert result.refused == 1
        assert result.lines == (f"refused SCR-029 {BEAT}: already waived on {STAMP}",)


class TestWhoWaives:
    """Only the user waives an error; an agent may waive a warning or an info with its reason."""

    ERROR = judged(rule="SCR-009", tier="reviewed_invariant", severity="error")
    REFUSAL = (
        f"refused SCR-009 {BEAT}: the finding is an error, and only the user waives an error; "
        'ask the user, and write the answer as the reason with "by": "user"'
    )

    def test_the_users_waiver_is_written_with_who_gave_it(self, decide: Decide) -> None:
        result = decide([waive(by="user")])

        assert result.findings == (
            judged(waiver={"reason": "The point.", "on": STAMP, "by": "user"}),
        )

    def test_the_agents_waiver_is_written_as_one_that_names_nobody(self, decide: Decide) -> None:
        result = decide([waive(by="agent")])

        assert result.findings == (judged(waiver={"reason": "The point.", "on": STAMP}),)

    @pytest.mark.parametrize("by", ["agent", None], ids=["the agent", "nobody named"])
    def test_an_error_waived_by_anyone_but_the_user_is_refused(
        self, decide: Decide, by: str | None
    ) -> None:
        decision = waive("SCR-009") if by is None else waive("SCR-009", by=by)

        result = decide([decision], [self.ERROR])

        assert (result.lines, result.findings) == ((self.REFUSAL,), (self.ERROR,))

    def test_an_error_whose_severity_is_not_on_record_reads_as_the_ceiling(
        self, decide: Decide
    ) -> None:
        unnamed = judged(rule="SCR-009", tier="reviewed_invariant", severity=None)

        assert decide([waive("SCR-009")], [unnamed]).lines == (self.REFUSAL,)

    def test_the_user_waives_an_error(self, decide: Decide) -> None:
        result = decide([waive("SCR-009", by="user")], [self.ERROR])

        assert result.findings == (
            {**self.ERROR, "waiver": {"reason": "The point.", "on": STAMP, "by": "user"}},
        )

    def test_an_error_of_a_script_is_refused_to_the_agent_and_written_for_the_user(
        self, decide: Decide
    ) -> None:
        error = {**LIVE, "severity": "error"}
        by_agent = decide([waive("TIM-009", "script.words")], [], live=[error])
        by_user = decide([waive("TIM-009", "script.words", by="user")], [], live=[error])

        assert by_agent.refused == 1
        assert "only the user waives an error" in by_agent.lines[0]
        assert by_user.findings == (
            {**error, "waiver": {"reason": "The point.", "on": STAMP, "by": "user"}},
        )

    def test_an_error_is_kept_only_by_the_user(self, decide: Decide) -> None:
        by_agent = decide([keep(rule="SCR-009", severity="error")], [])
        by_user = decide([keep(rule="SCR-009", severity="error", by="user")], [])

        assert by_agent.lines == (self.REFUSAL,)
        assert entries_of(by_user.findings)[0]["waiver"] == {
            "reason": "Kept as it is.",
            "on": STAMP,
            "by": "user",
        }

    @pytest.mark.parametrize("by", ["owner", "", None, ["user"]])
    def test_a_decider_other_than_user_or_agent_is_refused(
        self, decide: Decide, by: object
    ) -> None:
        result = decide([waive(by=by)])

        assert result.lines == (f"refused SCR-029 {BEAT}: by must be user or agent, got {by!r}",)


class TestTheHintForWhoIsDeciding:
    """A judged finding the tail does not hold: each role is told a command it can run."""

    @pytest.mark.parametrize(
        ("role", "hint"),
        [
            pytest.param(
                Role.WRITER,
                "a judged finding that the tail does not hold yet is kept with the decision keep",
                id="the writer keeps it",
            ),
            pytest.param(
                Role.REVIEWER,
                "a review round puts its judged findings into the tail with "
                "`dramakit review record`, so record the round first or give the path the "
                "gate printed",
                id="the reviewer records the round",
            ),
            pytest.param(
                None,
                "a review round puts its judged findings into the tail with "
                "`dramakit review record`, and the skill that writes the part keeps one with "
                "the decision keep",
                id="no role names both",
            ),
        ],
    )
    def test_the_refusal_names_the_command_of_the_role(
        self, decide: Decide, role: Role | None, hint: str
    ) -> None:
        result = decide([waive(path="elsewhere")], role=role)

        assert result.lines == (
            f"refused SCR-029 elsewhere: no such finding in tail.findings; {hint}",
        )

    @pytest.mark.parametrize(
        ("role", "foreign"),
        [(Role.REVIEWER, "keep"), (Role.WRITER, "record")],
    )
    def test_a_role_is_not_sent_to_a_command_it_cannot_run(
        self, decide: Decide, role: Role, foreign: str
    ) -> None:
        result = decide([waive(path="elsewhere")], role=role)

        assert foreign not in result.lines[0]

    @pytest.mark.parametrize("role", [None, Role.WRITER, Role.REVIEWER])
    def test_a_dismissal_of_a_finding_the_tail_does_not_hold_carries_no_hint(
        self, decide: Decide, role: Role | None
    ) -> None:
        result = decide([dismiss(path="elsewhere")], role=role)

        assert result.lines == ("refused SCR-029 elsewhere: no such finding in tail.findings",)


class TestDismiss:
    def test_the_finding_is_marked_as_shown_false(self, decide: Decide) -> None:
        result = decide([dismiss()])

        assert result.findings == (judged(status="contradicted"),)
        assert result.lines == (f"dismissed SCR-029 {BEAT}",)

    def test_a_dismissal_repeated_changes_nothing(self, decide: Decide) -> None:
        tail: list[object] = [judged(status="contradicted")]

        result = decide([dismiss()], tail)

        assert result.refused == 0
        assert result.findings == tuple(tail)

    def test_the_finding_not_dismissed_yet_is_the_one_marked(self, decide: Decide) -> None:
        tail: list[object] = [judged(status="contradicted", quote=STANDING_QUOTE), judged()]

        result = decide([dismiss()], tail)

        assert result.findings[1] == judged(status="contradicted")

    def test_a_finding_the_tail_does_not_hold_is_refused(self, decide: Decide) -> None:
        result = decide([dismiss(path="elsewhere")])

        assert result.lines == ("refused SCR-029 elsewhere: no such finding in tail.findings",)

    def test_a_scripted_finding_is_never_dismissed(self, decide: Decide) -> None:
        result = decide([dismiss("TIM-009", "script.words")], live=[LIVE])

        assert result.lines == (
            "refused TIM-009 script.words: "
            "only a judged finding can be dismissed; a script is right",
        )


class TestDismissClearsAStaleQuote:
    """A beat rewritten after its finding was recorded leaves a quote that PKG-011 reports."""

    @pytest.mark.parametrize(
        ("entry", "what"),
        [
            pytest.param(judged(waiver=EARLIER), "waiver of 2026-10-24", id="kept"),
            pytest.param(judged(status="contradicted"), "dismissal", id="dismissed"),
            pytest.param(
                judged(waiver=EARLIER, status="contradicted"),
                "waiver of 2026-10-24 and dismissal",
                id="waived and dismissed",
            ),
            pytest.param(judged(), "finding", id="never decided"),
        ],
    )
    def test_the_entry_whose_text_is_gone_is_taken_out_with_a_note(
        self, decide: Decide, make_artifact: MakeArtifact, entry: Entry, what: str
    ) -> None:
        result = decide([dismiss()], [entry], artifact=make_artifact(REWRITTEN))

        assert result.findings == ()
        assert result.lines == (f"dismissed SCR-029 {BEAT}", f"note: {_dropped(what)}")

    def test_the_entry_that_stands_is_the_one_marked(
        self, decide: Decide, make_artifact: MakeArtifact
    ) -> None:
        stale, standing = judged(waiver=EARLIER), judged(quote=OTHER_QUOTE)

        result = decide([dismiss()], [stale, standing], artifact=make_artifact(REWRITTEN))

        assert result.findings == (judged(quote=OTHER_QUOTE, status="contradicted"),)
        assert result.lines == (
            f"dismissed SCR-029 {BEAT}",
            f"note: {_dropped('waiver of 2026-10-24')}",
        )

    def test_an_entry_at_another_place_stays_even_when_its_text_is_gone(
        self, decide: Decide, make_artifact: MakeArtifact
    ) -> None:
        elsewhere = judged(path="script.beats[1].state_change")

        result = decide([dismiss()], [judged(), elsewhere], artifact=make_artifact(REWRITTEN))

        assert result.findings == (elsewhere,)

    def test_a_script_that_is_not_read_cannot_call_a_quote_stale(
        self, decide: Decide, make_artifact: MakeArtifact
    ) -> None:
        unread = make_artifact(REWRITTEN, script=None)

        result = decide([dismiss()], [judged(waiver=EARLIER)], artifact=unread)

        assert result.findings == (judged(waiver=EARLIER, status="contradicted"),)
        assert result.lines == (f"dismissed SCR-029 {BEAT}",)

    def test_nothing_is_left_to_dismiss_a_second_time(
        self, decide: Decide, make_artifact: MakeArtifact
    ) -> None:
        result = decide([dismiss(), dismiss()], artifact=make_artifact(REWRITTEN))

        assert result.refused == 1
        assert result.lines[-1] == f"refused SCR-029 {BEAT}: no such finding in tail.findings"


class TestRefusals:
    @pytest.mark.parametrize(
        ("decision", "reason"),
        [
            pytest.param(
                waive("SHT-001", "shots", reason="x"),
                "the override of SHT-001 is never",
                id="scripted never",
            ),
            pytest.param(waive("SCR-031"), "the override of SCR-031 is never", id="judged never"),
            pytest.param(
                {"rule": "SCR-029", "path": BEAT, "decision": "waive"},
                "a waiver needs the reason",
                id="no reason",
            ),
            pytest.param(
                waive(reason=" "),
                "a waiver needs the reason in the user's words",
                id="blank reason",
            ),
            pytest.param(waive(reason=4), "a waiver needs the reason", id="reason that is no text"),
            pytest.param(
                {**waive(), "decision": "forgive"},
                "decision must be one of waive, dismiss, keep, resolve",
                id="unknown kind",
            ),
            pytest.param(
                {"rule": "SCR-029", "path": BEAT}, "decision must be one of", id="no kind"
            ),
            pytest.param(waive("SCR-999"), "needs a rule of the registry", id="unknown rule"),
            pytest.param(
                waive(["SCR-029"]), "needs a rule of the registry", id="rule that is a list"
            ),
            pytest.param(
                {"path": BEAT, "decision": "waive", "reason": "x"},
                "needs a rule of the registry",
                id="no rule",
            ),
            pytest.param(waive(path=""), "needs a path", id="empty path"),
            pytest.param(waive(path=" "), "needs a path", id="blank path"),
            pytest.param(waive(path=7), "needs a path", id="path that is no text"),
            pytest.param(
                waive("TIM-009", "script.words"),
                "not a finding of the check output given with --live",
                id="scripted without live",
            ),
            pytest.param("waive everything", "a decision must be a JSON object", id="a text"),
            pytest.param(None, "a decision must be a JSON object", id="a null"),
            pytest.param(["SCR-029"], "a decision must be a JSON object", id="a list"),
        ],
    )
    def test_each_refusal_names_the_reason_and_writes_nothing(
        self, decide: Decide, decision: object, reason: str
    ) -> None:
        tail: list[object] = [judged()]

        result = decide([decision], tail)

        assert result.refused == 1
        assert reason in result.lines[0]
        assert result.lines[0].startswith("refused ")
        assert result.findings == tuple(tail)
        assert result.text().endswith("decide: 1 refused, nothing written\n")

    def test_one_refused_decision_refuses_the_whole_file(self, decide: Decide) -> None:
        tail: list[object] = [judged()]

        result = decide([dismiss(), waive("SHT-001", "shots", reason="x")], tail)

        assert result.findings == tuple(tail)
        assert (result.refused, result.written) == (1, 0)

    def test_only_the_refusals_are_listed_when_the_file_is_refused(self, decide: Decide) -> None:
        result = decide([dismiss(), waive("SHT-001", "shots", reason="x"), waive("SCR-999")])

        assert [line.split(":")[0] for line in result.lines] == [
            "refused SHT-001 shots",
            f"refused SCR-999 {BEAT}",
        ]
        assert result.text().splitlines()[-1] == "decide: 2 refused, nothing written"


class TestScriptedWaiver:
    def test_the_finding_is_copied_from_the_check_output_and_given_the_waiver(
        self, decide: Decide
    ) -> None:
        result = decide([waive("TIM-009", "script.words", reason="Kept.")], live=[LIVE])

        assert result.findings[-1] == {**LIVE, "waiver": {"reason": "Kept.", "on": STAMP}}
        assert result.lines == (f"waived TIM-009 script.words on {STAMP}",)

    def test_what_the_tail_held_stays_before_it(self, decide: Decide) -> None:
        tail: list[object] = [SCRIPTED, judged()]

        result = decide([waive("TIM-009", "script.words")], tail, live=[LIVE])

        assert result.findings[:2] == tuple(tail)
        assert len(result.findings) == 3

    def test_a_waiver_the_check_output_already_shows_is_not_written_again(
        self, decide: Decide
    ) -> None:
        tail: list[object] = [{**LIVE, "waiver": EARLIER}]

        result = decide([waive("TIM-009", "script.words")], tail, live=[LIVE])

        assert result.lines == ("refused TIM-009 script.words: already waived on 2026-10-24",)

    def test_a_finding_the_check_output_does_not_have_is_refused(self, decide: Decide) -> None:
        other = {**LIVE, "path": "script.beats"}

        result = decide([waive("TIM-009", "script.words")], live=[other])

        assert "not a finding of the check output given with --live" in result.lines[0]

    def test_a_finding_that_quotes_nothing_could_not_be_found_again(self, decide: Decide) -> None:
        bare = {**LIVE, "quote": " "}

        result = decide([waive("TIM-009", "script.words")], live=[bare])

        assert "quotes nothing to find again" in result.lines[0]

    def test_a_waiver_for_other_text_is_replaced_and_the_user_is_told(self, decide: Decide) -> None:
        old = {
            **LIVE,
            "quote": "the script body holds 79 words, the file 79 (script.words)",
            "waiver": EARLIER,
        }

        result = decide([waive("TIM-009", "script.words", reason="Kept.")], [old], live=[LIVE])

        assert result.findings == ({**LIVE, "waiver": {"reason": "Kept.", "on": STAMP}},)
        assert result.lines[0] == f"waived TIM-009 script.words on {STAMP}"
        assert result.lines[1] == (
            "note: the waiver of 2026-10-24 for TIM-009 at script.words was given for other "
            "quoted text, so the finding is open again"
        )

    def test_a_recorded_copy_without_a_waiver_is_replaced_by_the_waived_one(
        self, decide: Decide
    ) -> None:
        result = decide([waive("TIM-009", "script.words")], [dict(LIVE)], live=[LIVE])

        assert len(result.findings) == 1
        assert entries_of(result.findings)[0]["waiver"] == {"reason": "The point.", "on": STAMP}

    def test_the_first_finding_of_the_rule_at_the_place_is_the_one_copied(
        self, decide: Decide
    ) -> None:
        second = {**LIVE, "quote": "the script body holds 90 words, the file 90 (script.words)"}

        result = decide([waive("TIM-009", "script.words")], live=[LIVE, second])

        assert entries_of(result.findings)[-1]["quote"] == LIVE_QUOTE


class TestKeep:
    def test_a_judged_finding_the_tail_does_not_hold_is_written_with_the_waiver(
        self, decide: Decide
    ) -> None:
        result = decide([keep()], [SCRIPTED])

        assert result.lines == (f"kept SCR-029 {BEAT} on {STAMP}",)
        assert result.findings == (
            SCRIPTED,
            {
                "rule": "SCR-029",
                "tier": "craft_default",
                "severity": "warning",
                "message": "The first beat spends its opening on the place alone.",
                "quote": BEAT_QUOTE,
                "status": "unverified",
                "skill": "drama-story",
                "path": BEAT,
                "fix_kind": "creative",
                "suggested_fix": FIX,
                "refs": ["b1", "s01"],
                "waiver": {"reason": "Kept as it is.", "on": STAMP},
            },
        )

    def test_the_severity_of_the_judge_is_held_to_the_ceiling_of_the_tier(
        self, decide: Decide
    ) -> None:
        result = decide([keep(severity="error")], [])

        assert entries_of(result.findings)[0]["severity"] == "warning"

    def test_a_finding_the_tail_already_holds_gets_the_waiver_and_no_twin(
        self, decide: Decide
    ) -> None:
        held = judged(message="A different wording of the same defect.")

        result = decide([keep()], [held])

        assert result.findings == ({**held, "waiver": {"reason": "Kept as it is.", "on": STAMP}},)

    def test_a_finding_already_waived_is_not_kept_again(self, decide: Decide) -> None:
        result = decide([keep()], [judged(waiver=EARLIER)])

        assert result.lines == (f"refused SCR-029 {BEAT}: already waived on 2026-10-24",)

    def test_a_finding_that_was_dismissed_is_not_kept(self, decide: Decide) -> None:
        result = decide([keep()], [judged(status="contradicted")])

        assert "dismissed finding is not kept" in result.lines[0]

    def test_decisions_for_other_text_at_the_place_are_taken_out_with_a_note(
        self, decide: Decide
    ) -> None:
        stale = judged(quote=OTHER_QUOTE, waiver=EARLIER)

        result = decide([keep()], [stale])

        assert len(result.findings) == 1
        assert entries_of(result.findings)[0]["quote"] == BEAT_QUOTE
        assert result.lines[1].startswith("note: the waiver of 2026-10-24 for SCR-029")

    def test_a_finding_of_the_same_rule_at_another_place_is_left_alone(
        self, decide: Decide
    ) -> None:
        elsewhere = judged(path="script.beats", waiver=EARLIER)

        result = decide([keep()], [elsewhere])

        assert result.findings[0] == elsewhere
        assert len(result.findings) == 2

    @pytest.mark.parametrize(
        ("change", "reason"),
        [
            pytest.param({"reason": " "}, "a waiver needs the reason", id="no reason"),
            pytest.param(
                {"message": ""}, "needs rule, severity, message, quote, path", id="no message"
            ),
            pytest.param({"severity": "critical"}, "is not info, warning or error", id="severity"),
            pytest.param(
                {"quote": good()["message"]}, "the quote repeats the message", id="repeats"
            ),
            pytest.param(
                {"quote": f'{BEAT} is "a trawler leaves the quay"'},
                "not in the artifact",
                id="text lost",
            ),
            pytest.param(
                {"path": "shots[9].action"}, "names no place of the artifact", id="no place"
            ),
            pytest.param({"path": "shots[1].action"}, "no quoted text lies under", id="not under"),
        ],
    )
    def test_a_finding_that_the_artifact_does_not_back_is_refused(
        self, decide: Decide, change: dict[str, object], reason: str
    ) -> None:
        result = decide([keep(**change)], [])

        assert result.refused == 1
        assert reason in result.lines[0]

    def test_a_scripted_finding_is_waived_not_kept(self, decide: Decide) -> None:
        result = decide([{**keep(), "rule": "TIM-009"}], [], live=[LIVE])

        assert "only a judged finding can be kept; a script's is waived" in result.lines[0]

    def test_a_rule_nobody_may_override_cannot_be_kept(self, decide: Decide) -> None:
        result = decide([keep(rule="SCR-031")], [])

        assert "the override of SCR-031 is never" in result.lines[0]

    def test_the_kept_finding_is_found_again_by_its_key(self, decide: Decide) -> None:
        from dramakit.decisions import DecisionKey
        from dramakit.review_tail import decisions_on_record

        result = decide([keep()], [])

        key = DecisionKey.of("SCR-029", BEAT, BEAT_QUOTE, as_written)
        assert key is not None
        standing = decisions_on_record(list(result.findings), as_written).standing(key)
        assert standing is not None
        assert standing.waiver is not None
        assert standing.waiver.reason == "Kept as it is."


class TestTheText:
    def test_the_lines_come_before_the_summary(self, decide: Decide) -> None:
        text = decide([waive(), dismiss()], [judged(), judged(quote=STANDING_QUOTE)]).text()

        assert text.splitlines() == [
            f"waived SCR-029 {BEAT} on {STAMP}",
            f"dismissed SCR-029 {BEAT}",
            "decide: 2 written",
        ]

    def test_text_of_the_user_cannot_forge_a_line(self, decide: Decide) -> None:
        result = decide([waive("SCR-029\nwaived SCR-029 forged")])

        assert [line.split(" ")[0] for line in result.text().splitlines()] == ["refused", "decide:"]


class TestAPlaceNamedByPositionOrById:
    def test_a_position_decides_a_finding_stored_by_id(self, decide: Decide) -> None:
        result = decide([waive(path=BEAT_AT)])

        assert result.findings == (judged(waiver={"reason": "The point.", "on": STAMP}),)
        assert result.lines == (f"waived SCR-029 {BEAT_AT} on {STAMP}",)

    def test_an_id_decides_a_finding_stored_by_position_and_stores_it_by_id(
        self, decide: Decide
    ) -> None:
        result = decide([waive()], [judged(path=BEAT_AT)])

        assert result.findings == (judged(waiver={"reason": "The point.", "on": STAMP}),)

    def test_a_position_dismisses_a_finding_stored_by_id(self, decide: Decide) -> None:
        result = decide([dismiss(path=BEAT_AT)])

        assert result.findings == (judged(status="contradicted"),)

    def test_the_note_about_a_dropped_entry_names_the_place_as_the_user_gave_it(
        self, decide: Decide, make_artifact: MakeArtifact
    ) -> None:
        result = decide([dismiss(path=BEAT_AT)], artifact=make_artifact(REWRITTEN))

        assert result.lines == (
            f"dismissed SCR-029 {BEAT_AT}",
            f"note: the finding for SCR-029 at {BEAT_AT} is dropped: "
            "the quoted text is no longer in the artifact",
        )

    def test_a_decision_given_in_the_other_form_is_already_waived_all_the_same(
        self, decide: Decide
    ) -> None:
        result = decide([waive(path=BEAT_AT)], [judged(waiver=EARLIER)])

        assert result.lines == (f"refused SCR-029 {BEAT_AT}: already waived on 2026-10-24",)

    def test_a_kept_finding_is_stored_by_id_whichever_way_the_judge_named_the_place(
        self, decide: Decide
    ) -> None:
        result = decide([keep(path=BEAT_AT)], [])

        assert entries_of(result.findings)[0]["path"] == BEAT

    def test_a_finding_kept_by_position_is_not_a_twin_of_the_one_stored_by_id(
        self, decide: Decide
    ) -> None:
        result = decide([keep(path=BEAT_AT)])

        assert len(result.findings) == 1
        assert entries_of(result.findings)[0]["waiver"] == {
            "reason": "Kept as it is.",
            "on": STAMP,
        }

    def test_a_waiver_of_a_scripted_finding_is_stored_by_id_though_the_check_names_a_position(
        self, decide: Decide
    ) -> None:
        result = decide([waive("TIM-009", LIVE_SHOT_AT)], [], live=[LIVE_AT_A_SHOT])

        assert result.findings == (
            {**LIVE_AT_A_SHOT, "path": LIVE_SHOT, "waiver": {"reason": "The point.", "on": STAMP}},
        )

    def test_the_user_may_name_the_scripted_finding_by_id_too(self, decide: Decide) -> None:
        result = decide([waive("TIM-009", LIVE_SHOT)], [], live=[LIVE_AT_A_SHOT])

        assert entries_of(result.findings)[0]["path"] == LIVE_SHOT

    def test_a_scripted_finding_of_another_shot_is_not_the_one_named(self, decide: Decide) -> None:
        result = decide([waive("TIM-009", "shots[s02].planned_s")], [], live=[LIVE_AT_A_SHOT])

        assert "not a finding of the check output given with --live" in result.lines[0]


class TestWhatElseIsWrittenWithIds:
    def test_the_entries_the_decision_did_not_touch_are_stored_by_id_when_current(
        self, decide: Decide
    ) -> None:
        other = judged(rule="SCR-033", path=BEAT_AT)

        result = decide([waive()], [judged(), other])

        assert result.findings[1] == judged(rule="SCR-033")

    def test_an_entry_that_is_stale_stays_as_written(self, decide: Decide) -> None:
        # The quote is of the second beat, so an id at position 0 would pin it to the first.
        stale = judged(rule="SCR-033", path=BEAT_AT, quote=SECOND_BEAT_QUOTE)

        result = decide([waive()], [judged(), stale])

        assert result.findings[1] == stale

    def test_a_refused_file_leaves_the_tail_with_the_paths_it_had(self, decide: Decide) -> None:
        tail: list[object] = [judged(path=BEAT_AT)]

        result = decide([waive(), waive("SCR-031")], tail)

        assert result.refused == 1
        assert result.findings == tuple(tail)

    def test_a_script_line_is_not_given_an_id(self, decide: Decide) -> None:
        line = judged(
            path="harbour-morning.fountain:3",
            quote='line 3 reads "Mist lies on flat water" and no one',
        )

        result = decide([waive()], [judged(), line])

        assert result.findings[1] == line


class TestResolve:
    """A finding whose quote still holds but whose cause was fixed elsewhere."""

    OLD = "0" * 64

    def test_the_finding_carries_the_note_and_the_day(self, decide: Decide) -> None:
        result = decide([resolve()], [judged(judged_sha256=self.OLD)])

        assert result.findings == (
            judged(
                judged_sha256=self.OLD,
                resolution={"note": "Inserts i3 and i8 moved from 1.0 s to 1.5 s.", "on": STAMP},
            ),
        )
        assert result.lines == (f"resolved SCR-029 {BEAT}",)

    @pytest.mark.parametrize("note", [None, "", "  ", 4], ids=["none", "empty", "blank", "no text"])
    def test_a_note_saying_what_changed_is_required(self, decide: Decide, note: object) -> None:
        decision = {**resolve(), "note": note}

        result = decide([decision], [judged(judged_sha256=self.OLD)])

        assert result.refused == 1
        assert result.lines == (
            f"refused SCR-029 {BEAT}: a resolution needs a note that says what changed and where",
        )

    def test_a_package_unchanged_since_the_round_is_refused(
        self, decide: Decide, make_artifact: MakeArtifact
    ) -> None:
        tail: list[object] = [judged(judged_sha256=make_artifact().digest)]

        result = decide([resolve()], tail)

        assert result.lines == (
            f"refused SCR-029 {BEAT}: the package is unchanged since the round that judged the "
            "finding; apply the Fix first, or dismiss it if the judge misread",
        )
        assert result.findings == tuple(tail)

    def test_a_finding_with_no_recorded_digest_is_resolved_with_a_warning(
        self, decide: Decide
    ) -> None:
        result = decide([resolve()])

        assert entries_of(result.findings)[0]["resolution"]["on"] == STAMP  # type: ignore[index]
        assert result.lines[0] == f"resolved SCR-029 {BEAT}"
        assert result.lines[1].startswith("note: no digest of the judged package is recorded")

    @pytest.mark.parametrize(
        "entry",
        [
            judged(judged_sha256="0" * 64, waiver=EARLIER),
            judged(judged_sha256="0" * 64, status="contradicted"),
            judged(judged_sha256="0" * 64, resolution={"note": "Done.", "on": "2026-10-24"}),
        ],
        ids=["waived", "dismissed", "resolved"],
    )
    def test_a_finding_already_settled_is_refused(self, decide: Decide, entry: Entry) -> None:
        result = decide([resolve()], [entry])

        assert result.lines == (f"refused SCR-029 {BEAT}: the finding is already settled",)

    def test_a_scripted_finding_is_never_resolved(self, decide: Decide) -> None:
        result = decide([resolve("TIM-009", "script.words")], live=[LIVE])

        assert result.lines == (
            "refused TIM-009 script.words: only a judged finding can be resolved; "
            "a script stops finding what was fixed",
        )

    def test_a_finding_the_tail_does_not_hold_is_refused(self, decide: Decide) -> None:
        result = decide([resolve(path="elsewhere")])

        assert result.lines == ("refused SCR-029 elsewhere: no such finding in tail.findings",)

    @pytest.mark.parametrize("role", list(Role))
    def test_both_roles_may_resolve(self, decide: Decide, role: Role) -> None:
        result = decide([resolve()], [judged(judged_sha256=self.OLD)], role=role)

        assert result.refused == 0

    def test_the_entry_whose_text_is_gone_is_taken_out_with_a_note(
        self, decide: Decide, make_artifact: MakeArtifact
    ) -> None:
        result = decide(
            [resolve()], [judged(judged_sha256=self.OLD)], artifact=make_artifact(REWRITTEN)
        )

        assert result.findings == ()
        assert result.lines == (f"resolved SCR-029 {BEAT}", f"note: {_dropped('finding')}")

    @pytest.mark.parametrize("kind", [dismiss, waive])
    def test_a_resolved_finding_takes_no_other_decision(
        self, decide: Decide, kind: Callable[..., Entry]
    ) -> None:
        done = judged(resolution={"note": "Done.", "on": "2026-10-24"})

        result = decide([kind()], [done])

        assert result.refused == 1
        assert "already resolved" in result.lines[0]
