"""A finding as a judge writes it: what withdraws it, and the entry that is kept."""

from __future__ import annotations

import logging

import pytest
from artifact_docs import MakeArtifact
from artifact_docs import make_artifact as make_artifact  # the fixture
from dramakit.findings import FixKind, Severity, Status
from dramakit.review_findings import (
    Draft,
    Withdrawn,
    canonical_entry,
    canonical_item,
    out_of_date,
    read_draft,
    read_note,
    unconfirmed,
)
from dramakit.rules import RuleRegistry
from review_docs import BEAT, BEAT_AT, BEAT_QUOTE, FIX, REWRITTEN, RULES, SCRIPT_QUOTE, good, note
from review_docs import review_registry as review_registry  # the fixture

NEEDS_TEXT = "needs rule, severity, message, quote, path as non-empty text"
LEFT, RIGHT = "\N{LEFT DOUBLE QUOTATION MARK}", "\N{RIGHT DOUBLE QUOTATION MARK}"
FOLDED = f"{BEAT} is {LEFT}An Empty   Misty harbour becomes a working morning{RIGHT}"
ELIDED = f'{BEAT} is "an empty misty harbour ... a working morning"'
# The first beat and a line of the script: two places a finding of a rule may set apart.
TWO_LINES = (
    f'{BEAT} is "an empty misty harbour becomes a working morning", '
    'and line 8 reads "coils a wet rope on the pier"'
)
TWO = {"SCR-029": 2}

# One planted defect each, and the reason the gate gives for it.
DEFECTS = [
    pytest.param({"rule": "weak_pacing"}, "weak_pacing is not a rule of this pass", id="no rule"),
    pytest.param({"rule": "TIM-009"}, "TIM-009 is not a rule of this pass", id="rule of no pass"),
    pytest.param(
        {"severity": "critical"}, "severity 'critical' is not info, warning or error", id="severity"
    ),
    pytest.param({"message": ""}, NEEDS_TEXT, id="empty message"),
    pytest.param({"quote": ["a list"]}, NEEDS_TEXT, id="quote that is no text"),
    pytest.param({"path": None}, NEEDS_TEXT, id="no path"),
    pytest.param({"quote": good()["message"]}, "the quote repeats the message", id="repeats"),
    pytest.param(
        {"quote": f"{BEAT} shows only the place"},
        "the quote holds no double-quoted excerpt of the artifact",
        id="no excerpt",
    ),
    pytest.param(
        {"quote": f'{BEAT} is "ab"'},
        "the quote holds no double-quoted excerpt of the artifact",
        id="excerpt too short",
    ),
    pytest.param(
        {"quote": f'{BEAT} is "a trawler leaves the quay at noon"'},
        "quoted text is not in the artifact: 'a trawler leaves the quay at noon'",
        id="text not in the artifact",
    ),
    pytest.param(
        {"quote": 'tail.findings[0].message is "All four shots are planned at the same length"'},
        "quoted text is not in the artifact",
        id="text of the tail",
    ),
    pytest.param(
        {"path": "shots[9].action"},
        "path 'shots[9].action' names no place of the artifact",
        id="index out of range",
    ),
    pytest.param({"path": "shots[].action"}, "names no place of the artifact", id="empty index"),
    pytest.param({"path": "shots[s99].action"}, "names no place of the artifact", id="id index"),
    pytest.param(
        {"path": "shots[1].action"},
        "no quoted text lies under shots[1].action",
        id="text not under the path",
    ),
    pytest.param(
        {"path": "harbour-morning.fountain:99", "quote": SCRIPT_QUOTE},
        "path 'harbour-morning.fountain:99' names no place of the artifact",
        id="script line out of range",
    ),
    pytest.param(
        {"path": "other.fountain:3", "quote": SCRIPT_QUOTE},
        "path 'other.fountain:3' names no place of the artifact",
        id="other script file",
    ),
    pytest.param(
        {"path": "harbour-morning.fountain:12", "quote": SCRIPT_QUOTE},
        "no quoted text lies under harbour-morning.fountain:12",
        id="script line without the text",
    ),
]


class TestReadDraft:
    def test_a_confirmed_finding_is_read_with_every_field_it_gave(
        self, make_artifact: MakeArtifact
    ) -> None:
        draft = read_draft(good(), RULES, make_artifact())

        assert draft == Draft(
            rule="SCR-029",
            severity=Severity.WARNING,
            message="The first beat spends its opening on the place alone.",
            quote=BEAT_QUOTE,
            path=BEAT,
            fix_kind=FixKind.CREATIVE,
            suggested_fix=FIX,
            refs=("b1", "s01"),
        )

    @pytest.mark.parametrize(("change", "reason"), DEFECTS)
    def test_each_planted_defect_is_withdrawn_with_its_reason(
        self, make_artifact: MakeArtifact, change: dict[str, object], reason: str
    ) -> None:
        with pytest.raises(Withdrawn) as withdrawn:
            read_draft(good(**change), RULES, make_artifact())

        assert reason in str(withdrawn.value)

    @pytest.mark.parametrize("item", ["a string", 3, None, ["SCR-029"]])
    def test_an_item_that_is_no_object_is_withdrawn(
        self, make_artifact: MakeArtifact, item: object
    ) -> None:
        with pytest.raises(Withdrawn, match=NEEDS_TEXT):
            read_draft(item, RULES, make_artifact())

    @pytest.mark.parametrize("field", ["rule", "severity", "message", "quote", "path"])
    def test_a_missing_or_blank_field_is_named_among_those_the_finding_needs(
        self, make_artifact: MakeArtifact, field: str
    ) -> None:
        item = good()
        del item[field]
        blank = good(**{field: " \n"})

        for each in (item, blank):
            with pytest.raises(Withdrawn, match=NEEDS_TEXT):
                read_draft(each, RULES, make_artifact())

    def test_the_rules_asked_for_are_the_only_ones_read(self, make_artifact: MakeArtifact) -> None:
        with pytest.raises(Withdrawn, match="SCR-029 is not a rule of this pass"):
            read_draft(good(), ["SCR-009", "SCR-033"], make_artifact())

    def test_the_rule_is_checked_before_the_quote(self, make_artifact: MakeArtifact) -> None:
        with pytest.raises(Withdrawn, match="TIM-009 is not a rule of this pass"):
            read_draft(good(rule="TIM-009", quote="nothing quoted"), RULES, make_artifact())

    @pytest.mark.parametrize("quote", [FOLDED, ELIDED])
    def test_a_quote_matches_across_case_spacing_curly_quotes_and_ellipses(
        self, make_artifact: MakeArtifact, quote: str
    ) -> None:
        assert read_draft(good(quote=quote), RULES, make_artifact()).quote == quote

    @pytest.mark.parametrize(
        ("path", "quote"),
        [
            ("script.beats", BEAT_QUOTE),
            ("script", BEAT_QUOTE),
            ("harbour-morning.fountain:3", SCRIPT_QUOTE),
            (
                "shots[0].action",
                'shots[0].action is "Mist lies on flat water and the sun clears it"',
            ),
        ],
    )
    def test_a_place_that_holds_the_quote_is_accepted(
        self, make_artifact: MakeArtifact, path: str, quote: str
    ) -> None:
        assert read_draft(good(path=path, quote=quote), RULES, make_artifact()).path == path

    def test_a_script_line_is_found_only_when_the_script_was_read(
        self, make_artifact: MakeArtifact
    ) -> None:
        unread = make_artifact(script=None)

        with pytest.raises(Withdrawn, match="names no place of the artifact"):
            read_draft(good(path="harbour-morning.fountain:3", quote=SCRIPT_QUOTE), RULES, unread)


class TestTheExcerptsARuleNeeds:
    def test_a_finding_that_quotes_two_lines_is_kept(self, make_artifact: MakeArtifact) -> None:
        assert read_draft(good(quote=TWO_LINES), RULES, make_artifact(), TWO).quote == TWO_LINES

    @pytest.mark.parametrize(
        ("quote", "held"),
        [
            pytest.param(BEAT_QUOTE, 1, id="one excerpt"),
            pytest.param(
                f'{BEAT} is "a working morning", and again "A Working  Morning"',
                1,
                id="the same excerpt twice",
            ),
            pytest.param(
                f'{BEAT} is "an empty misty harbour becomes a working morning" and "misty harbour"',
                1,
                id="an excerpt inside the other",
            ),
        ],
    )
    def test_a_finding_that_shows_fewer_lines_is_withdrawn_with_the_count(
        self, make_artifact: MakeArtifact, quote: str, held: int
    ) -> None:
        with pytest.raises(Withdrawn) as withdrawn:
            read_draft(good(quote=quote), RULES, make_artifact(), TWO)

        assert str(withdrawn.value) == (
            "SCR-029 needs 2 quoted excerpts, none part of another, one for each line it sets "
            f"against the other; the quote holds {held}"
        )

    def test_the_number_is_the_one_the_rule_is_given(self, make_artifact: MakeArtifact) -> None:
        with pytest.raises(Withdrawn, match=r"SCR-029 needs 3 quoted excerpts.*the quote holds 2"):
            read_draft(good(quote=TWO_LINES), RULES, make_artifact(), {"SCR-029": 3})

    def test_a_rule_given_no_number_needs_one(self, make_artifact: MakeArtifact) -> None:
        assert read_draft(good(), RULES, make_artifact(), {"SCR-009": 2}).quote == BEAT_QUOTE

    def test_the_quote_is_found_before_its_excerpts_are_counted(
        self, make_artifact: MakeArtifact
    ) -> None:
        lost = f'{BEAT} is "a trawler leaves the quay at noon"'

        with pytest.raises(Withdrawn, match="quoted text is not in the artifact"):
            read_draft(good(quote=lost), RULES, make_artifact(), TWO)


class TestTheOptionalFields:
    @pytest.mark.parametrize(
        ("claimed", "kind"),
        [
            ("mechanical", FixKind.MECHANICAL),
            ("creative", FixKind.CREATIVE),
            ("fast", FixKind.CREATIVE),
            (None, FixKind.CREATIVE),
            (3, FixKind.CREATIVE),
        ],
    )
    def test_a_fix_is_creative_unless_the_judge_claims_it_mechanical(
        self, make_artifact: MakeArtifact, claimed: object, kind: FixKind
    ) -> None:
        assert read_draft(good(fix_kind=claimed), RULES, make_artifact()).fix_kind is kind

    @pytest.mark.parametrize("fix", [None, "", "  ", 3, ["a fix"]])
    def test_a_suggested_fix_that_is_no_text_is_left_out(
        self, make_artifact: MakeArtifact, fix: object
    ) -> None:
        assert read_draft(good(suggested_fix=fix), RULES, make_artifact()).suggested_fix is None

    @pytest.mark.parametrize(
        "refs", [None, [], ["b1", ""], ["b1", " "], ["b1", 2], "b1", {"b1": 1}]
    )
    def test_references_that_are_not_a_list_of_texts_are_left_out(
        self, make_artifact: MakeArtifact, refs: object
    ) -> None:
        assert read_draft(good(refs=refs), RULES, make_artifact()).refs == ()

    def test_a_finding_may_leave_all_of_them_out(self, make_artifact: MakeArtifact) -> None:
        item = {
            key: value
            for key, value in good().items()
            if key in {"rule", "severity", "message", "quote", "path"}
        }

        draft = read_draft(item, RULES, make_artifact())

        assert (draft.fix_kind, draft.suggested_fix, draft.refs) == (FixKind.CREATIVE, None, ())


class TestReadNote:
    def test_a_defect_no_rule_names_is_read_when_its_quote_is_confirmed(
        self, make_artifact: MakeArtifact
    ) -> None:
        found = read_note(note(), make_artifact())

        assert (found.message, found.quote, found.path) == (
            "The place is named twice.",
            BEAT_QUOTE,
            BEAT,
        )

    @pytest.mark.parametrize(
        ("change", "reason"),
        [
            ({"message": ""}, "needs message, quote, path as non-empty text"),
            ({"path": 4}, "needs message, quote, path as non-empty text"),
            ({"quote": "The place is named twice."}, "the quote repeats the message"),
            (
                {"quote": f'{BEAT} is "a trawler leaves the quay at noon"'},
                "quoted text is not in the artifact",
            ),
            ({"path": "shots[9].action"}, "names no place of the artifact"),
            ({"path": "shots[1].action"}, "no quoted text lies under shots[1].action"),
        ],
    )
    def test_each_planted_defect_is_withdrawn_with_its_reason(
        self, make_artifact: MakeArtifact, change: dict[str, object], reason: str
    ) -> None:
        with pytest.raises(Withdrawn, match=reason.replace("[", r"\[").replace("]", r"\]")):
            read_note(note(**change), make_artifact())

    def test_an_item_that_is_no_object_is_withdrawn(self, make_artifact: MakeArtifact) -> None:
        with pytest.raises(Withdrawn, match="needs message, quote, path"):
            read_note("a string", make_artifact())


class TestTheFindingThatIsKept:
    def test_tier_skill_and_status_come_from_the_registry_not_the_judge(
        self, make_artifact: MakeArtifact, review_registry: RuleRegistry
    ) -> None:
        draft = read_draft(good(), RULES, make_artifact())

        finding = draft.finding(review_registry.get("SCR-029"))

        assert (finding.tier, finding.skill, finding.status) == (
            "craft_default",
            "drama-story",
            Status.UNVERIFIED,
        )

    def test_the_fields_of_the_judge_are_kept_beside_them(
        self, make_artifact: MakeArtifact, review_registry: RuleRegistry
    ) -> None:
        draft = read_draft(good(), RULES, make_artifact())

        found = draft.finding(review_registry.get("SCR-029")).as_dict()

        assert found == {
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
        }

    @pytest.mark.parametrize(
        ("rule", "asked", "kept"),
        [
            ("SCR-029", "error", "warning"),
            ("SCR-033", "warning", "info"),
            ("SCR-033", "error", "info"),
            ("SCR-009", "error", "error"),
            ("SCR-029", "info", "info"),
        ],
    )
    def test_severity_never_passes_the_ceiling_of_the_tier(
        self,
        make_artifact: MakeArtifact,
        review_registry: RuleRegistry,
        rule: str,
        asked: str,
        kept: str,
    ) -> None:
        draft = read_draft(good(rule=rule, severity=asked), RULES, make_artifact())

        assert draft.finding(review_registry.get(rule)).severity.value == kept

    def test_a_finding_cannot_be_made_from_the_rule_of_another(
        self, make_artifact: MakeArtifact, review_registry: RuleRegistry
    ) -> None:
        draft = read_draft(good(), RULES, make_artifact())

        with pytest.raises(
            ValueError, match="a finding of SCR-029 cannot be made from the rule SCR-009"
        ):
            draft.finding(review_registry.get("SCR-009"))


class TestUnconfirmed:
    def test_a_quote_that_lies_under_its_path_is_confirmed(
        self, make_artifact: MakeArtifact
    ) -> None:
        assert unconfirmed(BEAT_QUOTE, BEAT, make_artifact()) is None

    @pytest.mark.parametrize(
        ("quote", "path", "reason"),
        [
            (f"{BEAT} shows only the place", BEAT, "holds no double-quoted excerpt"),
            (f'{BEAT} is "a trawler leaves the quay"', BEAT, "is not in the artifact"),
            (BEAT_QUOTE, "shots[1].action", "no quoted text lies under shots[1].action"),
            (BEAT_QUOTE, "shots[9].action", "path 'shots[9].action' names no place"),
        ],
    )
    def test_a_quote_that_is_not_where_it_says_gives_the_reason(
        self, make_artifact: MakeArtifact, quote: str, path: str, reason: str
    ) -> None:
        assert reason in str(unconfirmed(quote, path, make_artifact()))

    @pytest.mark.parametrize("path", [BEAT_AT, BEAT])
    def test_a_position_and_an_id_are_one_place_to_confirm_a_quote_under(
        self, make_artifact: MakeArtifact, path: str
    ) -> None:
        assert unconfirmed(BEAT_QUOTE, path, make_artifact()) is None

    def test_the_text_of_another_beat_is_not_under_this_one_by_id_either(
        self, make_artifact: MakeArtifact
    ) -> None:
        reason = unconfirmed(BEAT_QUOTE, "script.beats[b2].state_change", make_artifact())

        assert "no quoted text lies under script.beats[b2].state_change" in str(reason)

    def test_an_id_that_names_no_item_names_no_place(self, make_artifact: MakeArtifact) -> None:
        reason = unconfirmed(BEAT_QUOTE, "script.beats[b9].state_change", make_artifact())

        assert "path 'script.beats[b9].state_change' names no place" in str(reason)

    def test_a_quote_is_not_compared_with_any_message(self, make_artifact: MakeArtifact) -> None:
        # Repeating the message is a fault of a new finding; a recorded one is only looked up.
        assert unconfirmed(BEAT_QUOTE, BEAT, make_artifact()) is None


def recorded(**changes: object) -> dict[str, object]:
    """An entry of tail.findings that quotes the first beat."""
    return {"rule": "SCR-029", "path": BEAT, "quote": BEAT_QUOTE, **changes}


class TestCanonicalEntry:
    def test_a_current_entry_is_written_with_the_id_of_its_item(
        self, make_artifact: MakeArtifact
    ) -> None:
        entry = recorded(path=BEAT_AT)

        assert canonical_entry(entry, make_artifact()) == recorded()
        assert entry == recorded(path=BEAT_AT)

    def test_an_entry_already_canonical_is_given_back_as_it_is(
        self, make_artifact: MakeArtifact
    ) -> None:
        entry = recorded()

        assert canonical_entry(entry, make_artifact()) is entry

    def test_an_entry_whose_text_is_gone_stays_as_written(
        self, make_artifact: MakeArtifact
    ) -> None:
        entry = recorded(path=BEAT_AT)

        assert canonical_entry(entry, make_artifact(REWRITTEN)) is entry

    @pytest.mark.parametrize(
        "changes",
        [{"quote": None}, {"path": None}, {"quote": 7}, {"path": ["shots"]}],
        ids=["no quote", "no path", "quote not text", "path not text"],
    )
    def test_an_entry_that_names_no_text_or_place_stays_as_written(
        self, make_artifact: MakeArtifact, changes: dict[str, object]
    ) -> None:
        entry = recorded(**{"path": BEAT_AT, **changes})

        assert canonical_entry(entry, make_artifact()) is entry

    def test_an_item_that_is_no_entry_is_given_back(self, make_artifact: MakeArtifact) -> None:
        assert canonical_item("a note", make_artifact()) == "a note"
        assert canonical_item(None, make_artifact()) is None

    def test_an_item_that_is_an_entry_is_made_canonical(self, make_artifact: MakeArtifact) -> None:
        assert canonical_item(recorded(path=BEAT_AT), make_artifact()) == recorded()


class TestOutOfDate:
    def test_an_entry_whose_text_still_stands_is_current(self, make_artifact: MakeArtifact) -> None:
        assert not out_of_date(recorded(), make_artifact())

    def test_an_entry_whose_text_was_rewritten_is_out_of_date(
        self, make_artifact: MakeArtifact
    ) -> None:
        assert out_of_date(recorded(), make_artifact(REWRITTEN))

    def test_an_entry_whose_place_is_gone_is_out_of_date(self, make_artifact: MakeArtifact) -> None:
        assert out_of_date(recorded(path="shots[9].action"), make_artifact())

    def test_an_entry_whose_item_is_named_by_id_is_current_while_the_item_is_there(
        self, make_artifact: MakeArtifact
    ) -> None:
        moved = make_artifact({"script.beats": lambda old: [{"id": "b0"}, *old]})

        assert not out_of_date(recorded(), moved)
        assert out_of_date(recorded(path=BEAT_AT), moved)

    def test_an_entry_whose_item_id_is_gone_is_out_of_date(
        self, make_artifact: MakeArtifact
    ) -> None:
        assert out_of_date(recorded(path="script.beats[b9].state_change"), make_artifact())

    def test_nothing_is_out_of_date_while_the_script_is_not_read(
        self, make_artifact: MakeArtifact, caplog: pytest.LogCaptureFixture
    ) -> None:
        unread = make_artifact(REWRITTEN, script=None)

        with caplog.at_level(logging.WARNING, logger="dramakit.review_findings"):
            called = out_of_date(recorded(), unread)

        assert not called
        assert [record.getMessage() for record in caplog.records] == [
            f"the script is not read, so the quote of SCR-029 at {BEAT} is not tested"
        ]

    @pytest.mark.parametrize(
        "changes",
        [{"quote": None}, {"path": None}, {"quote": 7}, {"path": ["shots"]}],
        ids=["no quote", "no path", "quote not text", "path not text"],
    )
    def test_an_entry_that_names_no_text_or_place_cannot_be_called_out_of_date(
        self, make_artifact: MakeArtifact, changes: dict[str, object]
    ) -> None:
        assert not out_of_date(recorded(**changes), make_artifact(REWRITTEN))
