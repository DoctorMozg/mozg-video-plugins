"""Findings: the fields that must be there, who may block, and the shape stored in the package."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import FrozenInstanceError

import pytest
from dramakit.findings import Finding, FixKind, Issue, Severity, Status, Waiver, WaiverBy

WAIVER = Waiver("the user wants the long shot", "2026-10-19")
USER_WAIVER = Waiver("the user wants the long shot", "2026-10-19", WaiverBy.USER)
MakeFinding = Callable[..., Finding]
MakeIssue = Callable[..., Issue]


@pytest.fixture
def bare(make_finding: MakeFinding) -> Finding:
    """The default finding with its required fields and nothing else."""
    full = make_finding()
    return Finding(full.rule, full.tier, full.severity, full.message, full.quote)


class TestSeverity:
    def test_the_words_are_the_ones_stored(self) -> None:
        assert [severity.value for severity in Severity] == ["info", "warning", "error"]

    def test_rank_orders_from_mild_to_harsh(self) -> None:
        assert [severity.rank for severity in Severity] == [0, 1, 2]
        assert Severity.INFO.rank < Severity.WARNING.rank < Severity.ERROR.rank

    def test_status_and_fix_kind_words(self) -> None:
        assert [status.value for status in Status] == ["verified", "unverified", "contradicted"]
        assert [kind.value for kind in FixKind] == ["mechanical", "creative"]


class TestWaiver:
    def test_it_keeps_the_reason_and_the_day(self) -> None:
        assert WAIVER.as_dict() == {"reason": "the user wants the long shot", "on": "2026-10-19"}

    @pytest.mark.parametrize("reason", ["", "  ", "\n"])
    def test_a_waiver_needs_a_reason(self, reason: str) -> None:
        with pytest.raises(ValueError, match="the reason of a waiver must be a non-empty text"):
            Waiver(reason, "2026-10-19")

    @pytest.mark.parametrize("day", ["", "19.10.2026", "2026-13-01", "20261019"])
    def test_a_waiver_needs_a_real_day(self, day: str) -> None:
        with pytest.raises(ValueError, match="the day of a waiver"):
            Waiver("a reason", day)


class TestWhoMayWaive:
    def test_a_waiver_that_names_nobody_is_the_agents(self) -> None:
        assert WAIVER.by is WaiverBy.AGENT

    @pytest.mark.parametrize(
        ("waiver", "severity", "covers"),
        [
            (USER_WAIVER, Severity.ERROR, True),
            (USER_WAIVER, Severity.WARNING, True),
            (USER_WAIVER, Severity.INFO, True),
            (WAIVER, Severity.ERROR, False),
            (WAIVER, Severity.WARNING, True),
            (WAIVER, Severity.INFO, True),
        ],
        ids=[
            "the user, an error",
            "the user, a warning",
            "the user, an info",
            "an agent, an error",
            "an agent, a warning",
            "an agent, an info",
        ],
    )
    def test_only_the_user_waives_an_error(
        self, waiver: Waiver, severity: Severity, covers: bool
    ) -> None:
        assert waiver.covers(severity) is covers

    @pytest.mark.parametrize("severity", ["error", None, 2])
    def test_a_severity_that_is_none_is_refused(self, severity: object) -> None:
        with pytest.raises(ValueError, match="the severity a waiver covers must be a Severity"):
            WAIVER.covers(severity)  # type: ignore[arg-type]

    def test_a_waiver_of_the_user_carries_its_decider_into_the_package(self) -> None:
        assert USER_WAIVER.as_dict() == {
            "reason": "the user wants the long shot",
            "on": "2026-10-19",
            "by": "user",
        }


class TestIssue:
    def test_an_issue_says_where_what_and_what_was_checked(self, make_issue: MakeIssue) -> None:
        issue = make_issue(
            path="script.fountain:12", message="a note is left", quote="scene text holds no note"
        )

        assert (issue.path, issue.message, issue.quote) == (
            "script.fountain:12",
            "a note is left",
            "scene text holds no note",
        )

    def test_a_fix_is_optional(self, make_issue: MakeIssue) -> None:
        issue = make_issue(fix_kind=None, suggested_fix=None)

        assert (issue.fix_kind, issue.suggested_fix) == (None, None)

    def test_a_fix_comes_with_its_kind(self, make_issue: MakeIssue) -> None:
        issue = make_issue(fix_kind=FixKind.MECHANICAL, suggested_fix="delete the note")

        assert (issue.fix_kind, issue.suggested_fix) == (FixKind.MECHANICAL, "delete the note")

    @pytest.mark.parametrize(
        "fix",
        [
            {"fix_kind": FixKind.CREATIVE, "suggested_fix": None},
            {"fix_kind": None, "suggested_fix": "delete the note"},
        ],
    )
    def test_a_fix_kind_and_a_suggested_fix_come_together_or_not_at_all(
        self, make_issue: MakeIssue, fix: dict[str, object]
    ) -> None:
        with pytest.raises(ValueError, match="a fix kind and a suggested fix together, or neither"):
            make_issue(**fix)

    @pytest.mark.parametrize("field", ["path", "message", "quote"])
    @pytest.mark.parametrize("blank", ["", "   ", "\n"], ids=["empty", "spaces", "newline"])
    def test_the_required_texts_cannot_be_blank(
        self, make_issue: MakeIssue, field: str, blank: str
    ) -> None:
        with pytest.raises(ValueError, match=f"the {field} of an issue must be a non-empty text"):
            make_issue(**{field: blank})

    def test_an_issue_is_capped_by_its_rule_alone_unless_the_check_caps_it(
        self, make_issue: MakeIssue
    ) -> None:
        assert make_issue().at_most is None
        assert make_issue(at_most=Severity.WARNING).at_most is Severity.WARNING

    def test_a_cap_written_as_text_is_refused(self, make_issue: MakeIssue) -> None:
        with pytest.raises(
            ValueError, match="the cap of an issue must be a Severity, got 'warning'"
        ):
            make_issue(at_most="warning")

    def test_a_suggested_fix_cannot_be_blank(self, make_issue: MakeIssue) -> None:
        with pytest.raises(ValueError, match="the suggested fix of an issue must be a non-empty"):
            make_issue(fix_kind=FixKind.CREATIVE, suggested_fix=" ")

    def test_an_issue_cannot_be_changed(self, make_issue: MakeIssue) -> None:
        with pytest.raises(FrozenInstanceError):
            make_issue().message = "other"  # type: ignore[misc]


class TestFindingFields:
    def test_a_finding_needs_a_rule_a_tier_a_message_and_a_quote(self, bare: Finding) -> None:
        assert (bare.rule, bare.tier, bare.severity) == (
            "SCR-004",
            "craft_default",
            Severity.WARNING,
        )
        assert bare.message.startswith("An action line")
        assert bare.quote.startswith("pier.fountain")

    def test_everything_else_is_left_unset(self, bare: Finding) -> None:
        assert bare.skill is None
        assert bare.path is None
        assert bare.fix_kind is None
        assert bare.suggested_fix is None
        assert bare.refs == ()
        assert bare.waiver is None

    def test_an_unchecked_claim_is_unverified_by_default(self, bare: Finding) -> None:
        assert bare.status is Status.UNVERIFIED

    @pytest.mark.parametrize("field", ["rule", "tier", "message", "quote"])
    @pytest.mark.parametrize("blank", ["", "   ", "\n"], ids=["empty", "spaces", "newline"])
    def test_the_required_texts_cannot_be_blank(
        self, make_finding: MakeFinding, field: str, blank: str
    ) -> None:
        with pytest.raises(ValueError, match=f"the {field} of a finding must be a non-empty text"):
            make_finding(**{field: blank})

    @pytest.mark.parametrize(
        ("field", "label"),
        [("skill", "skill"), ("path", "path"), ("suggested_fix", "suggested fix")],
    )
    def test_an_optional_text_that_is_given_cannot_be_blank(
        self, make_finding: MakeFinding, field: str, label: str
    ) -> None:
        with pytest.raises(ValueError, match=f"the {label} of a finding must be a non-empty text"):
            make_finding(**{field: " "})

    def test_references_given_as_a_list_are_kept_as_a_tuple(
        self, make_finding: MakeFinding
    ) -> None:
        refs = ["s02", "s03"]
        finding = make_finding(refs=refs)
        refs.append("s04")

        assert finding.refs == ("s02", "s03")

    @pytest.mark.parametrize("refs", [("",), ("s01", " "), ("s01", "")])
    def test_a_blank_reference_is_refused(
        self, make_finding: MakeFinding, refs: tuple[str, ...]
    ) -> None:
        with pytest.raises(ValueError, match="a reference of a finding must be a non-empty text"):
            make_finding(refs=refs)

    def test_a_finding_cannot_be_changed(self, make_finding: MakeFinding) -> None:
        with pytest.raises(FrozenInstanceError):
            make_finding().message = "other"  # type: ignore[misc]


class TestBlocking:
    @pytest.mark.parametrize("status", list(Status))
    @pytest.mark.parametrize("severity", [Severity.INFO, Severity.WARNING])
    def test_only_an_error_can_block(
        self, make_finding: MakeFinding, severity: Severity, status: Status
    ) -> None:
        assert make_finding(severity=severity, status=status).blocking is False

    @pytest.mark.parametrize("status", [Status.VERIFIED, Status.UNVERIFIED])
    def test_an_error_blocks_whether_or_not_it_was_confirmed(
        self, make_finding: MakeFinding, status: Status
    ) -> None:
        assert make_finding(severity=Severity.ERROR, status=status).blocking is True

    def test_an_error_shown_to_be_false_does_not_block(self, make_finding: MakeFinding) -> None:
        assert make_finding(severity=Severity.ERROR, status=Status.CONTRADICTED).blocking is False

    @pytest.mark.parametrize("status", list(Status))
    def test_an_error_waived_on_record_does_not_block(
        self, make_finding: MakeFinding, status: Status
    ) -> None:
        assert make_finding(severity=Severity.ERROR, status=status, waiver=WAIVER).blocking is False


class TestStanding:
    @pytest.mark.parametrize("severity", list(Severity))
    def test_a_finding_stands_by_default(
        self, make_finding: MakeFinding, severity: Severity
    ) -> None:
        assert make_finding(severity=severity).standing is True

    @pytest.mark.parametrize("severity", list(Severity))
    def test_a_waiver_on_record_ends_it(
        self, make_finding: MakeFinding, severity: Severity
    ) -> None:
        assert make_finding(severity=severity, waiver=WAIVER).standing is False

    @pytest.mark.parametrize("severity", list(Severity))
    def test_a_finding_shown_to_be_false_ends_it(
        self, make_finding: MakeFinding, severity: Severity
    ) -> None:
        assert make_finding(severity=severity, status=Status.CONTRADICTED).standing is False

    @pytest.mark.parametrize("status", [Status.VERIFIED, Status.UNVERIFIED])
    def test_a_confirmed_or_unchecked_finding_stands(
        self, make_finding: MakeFinding, status: Status
    ) -> None:
        assert make_finding(status=status).standing is True


class TestAsDict:
    def test_a_bare_finding_has_only_what_it_has(self, bare: Finding) -> None:
        assert bare.as_dict() == {
            "rule": bare.rule,
            "tier": bare.tier,
            "severity": "warning",
            "message": bare.message,
            "quote": bare.quote,
            "status": "unverified",
        }

    def test_a_full_finding_has_every_field(self, make_finding: MakeFinding) -> None:
        finding = make_finding(
            severity=Severity.ERROR,
            status=Status.VERIFIED,
            skill="drama-shots",
            path="shots[2]",
            fix_kind=FixKind.CREATIVE,
            suggested_fix="move the third beat to a new shot",
            refs=("s03", "b07"),
            waiver=WAIVER,
        )

        assert finding.as_dict() == {
            "rule": finding.rule,
            "tier": "craft_default",
            "severity": "error",
            "message": finding.message,
            "quote": finding.quote,
            "status": "verified",
            "skill": "drama-shots",
            "path": "shots[2]",
            "fix_kind": "creative",
            "suggested_fix": "move the third beat to a new shot",
            "refs": ["s03", "b07"],
            "waiver": {"reason": "the user wants the long shot", "on": "2026-10-19"},
        }

    @pytest.mark.parametrize("kind", list(FixKind))
    def test_the_fix_kind_is_stored_as_its_word(
        self, make_finding: MakeFinding, kind: FixKind
    ) -> None:
        assert make_finding(fix_kind=kind).as_dict()["fix_kind"] == kind.value

    def test_empty_references_are_left_out(self, make_finding: MakeFinding) -> None:
        assert "refs" not in make_finding(refs=()).as_dict()

    def test_the_dict_holds_plain_json_types_only(self, make_finding: MakeFinding) -> None:
        stored = make_finding(refs=("a",), waiver=WAIVER, fix_kind=FixKind.MECHANICAL).as_dict()

        assert all(re.fullmatch(r"[a-z_]+", key) for key in stored)
        assert type(stored["severity"]) is str
        assert type(stored["status"]) is str
        assert type(stored["refs"]) is list
