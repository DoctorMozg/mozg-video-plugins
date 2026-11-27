"""The QC state of a file: the findings of the judge and the check by code, and who may settle
what, in which order."""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

import pytest
from fal_contract_docs import contract_schema, qc_values
from fal_judge_docs import answer_of, fixable, person, sheet_of, shows, still
from fal_ledger_docs import OTHER_SHA, SHA
from fal_qc_docs import Fault, Json, lay, record_of, verdict
from falkit.journal_rows import Row
from falkit.judge_decision import Faults, Standing, decide
from falkit.judge_files import JudgedFile
from falkit.judge_pair_record import pair_record_path
from falkit.judge_prefilter import (
    BLACK,
    DUPLICATE,
    FLAT,
    PrefilterFail,
    PrefilterVerdict,
    check_path,
    shipped_prefilter,
    write_check,
)
from falkit.judge_record import document_of, record_path
from falkit.media_kinds import PICTURE
from falkit.prefilter_measure import PrefilterValues
from falkit.qc_record import (
    CATEGORIES,
    DECIDERS,
    DISPOSITIONS,
    QC_SOURCES,
    SEVERITIES,
    FileQc,
    QcRecord,
    file_qc,
)
from falkit.report_json import to_json
from jsonschema import Draft202012Validator

FLOATS = Fault("support", "critical", "support", "frame 3: the cup floats")
SMEARS = Fault("text", "major", "artefact", "frame 2: the sign is garbled")
SHADOW = Fault("shadows", "minor", "light", "no shadow under the cup")
JUDGED = verdict(10.0, "judge", "redo")
SECOND_PERSON = "frame 1, right edge: a second person"


@pytest.fixture
def take(tmp_path: Path) -> Path:
    path = tmp_path / "s03-t1.mp4"
    path.write_bytes(b"take")
    return path


def qc(take: Path, *rows: Row) -> FileQc:
    return file_qc(take, SHA, rows)


def by_code(found: FileQc) -> dict[str, QcRecord]:
    return {record.code: record for record in found.records}


def settled(found: FileQc, code: str) -> tuple[str, str]:
    record = by_code(found)[code]
    return record.disposition, record.decided_by


class TestWhatTheJudgeFound:
    def test_a_flag_with_a_failed_critical_question_is_an_open_blocker_that_holds(
        self, take: Path
    ) -> None:
        lay(take, record_of("flag", FLOATS))

        found = qc(take, JUDGED)

        assert found.records == (
            QcRecord("support", "picture", "blocker", "open", "judge", "none", FLOATS.evidence),
        )
        assert found.held_by == found.records[0]
        assert found.open_blockers == found.records

    @pytest.mark.parametrize(
        "fault",
        [SMEARS, Fault("bad_start", "major", "artefact", "frames 0-6 are dark", scan=True)],
        ids=["major", "bad-start"],
    )
    def test_a_flag_on_a_major_fault_alone_is_an_issue_that_holds_nothing(
        self, take: Path, fault: Fault
    ) -> None:
        lay(take, record_of("flag", fault))

        found = qc(take, JUDGED)

        assert [(r.severity, r.disposition) for r in found.records] == [("issue", "open")]
        assert found.held_by is None

    def test_a_minor_remark_of_a_pass_is_an_open_note(self, take: Path) -> None:
        lay(take, record_of("pass", SHADOW))

        found = qc(take, JUDGED)

        assert [(r.code, r.severity, r.disposition) for r in found.records] == [
            ("shadows", "fyi", "open")
        ]
        assert found.held_by is None

    @pytest.mark.parametrize("decision", ["fix", "redraw"])
    def test_a_fix_or_a_redraw_will_fix_every_finding_of_its_record_and_holds_meanwhile(
        self, take: Path, decision: str
    ) -> None:
        lay(take, record_of(decision, FLOATS, SHADOW))

        found = qc(take, JUDGED)

        assert {(r.code, r.disposition, r.decided_by, r.decided_at) for r in found.records} == {
            ("support", "will_fix", "agent", 10.0),
            ("shadows", "will_fix", "agent", 10.0),
        }
        assert found.held_by is not None

    def test_a_question_that_passed_is_no_finding(self, take: Path) -> None:
        lay(take, record_of("pass", passed=("anatomy",)))

        assert qc(take, JUDGED).records == ()

    def test_a_critical_question_nobody_checked_is_an_open_blocker_that_holds(
        self, take: Path
    ) -> None:
        unseen = Fault("face", "critical", "face_unlike", "her back is turned", result="unverified")
        lay(take, record_of("flag", unseen))

        found = qc(take, JUDGED)

        assert [(r.code, r.severity, r.disposition, r.source) for r in found.records] == [
            ("face", "blocker", "open", "judge")
        ]
        assert found.records[0].evidence == "unverified: her back is turned"
        assert found.held_by is not None

    def test_a_wardrobe_with_its_part_out_of_frame_is_a_note_that_holds_nothing(
        self, take: Path
    ) -> None:
        unseen = Fault(
            "wardrobe:Mira",
            "critical",
            "wardrobe",
            "the shoes are out of frame",
            result="unverified",
        )
        lay(take, record_of("flag", unseen))

        found = qc(take, JUDGED)

        assert [(r.code, r.severity, r.disposition) for r in found.records] == [
            ("wardrobe:Mira", "issue", "open")
        ]
        assert found.records[0].evidence == "unverified: the shoes are out of frame"
        assert found.held_by is None

    def test_a_wardrobe_that_failed_is_still_an_open_blocker(self, take: Path) -> None:
        lay(take, record_of("redraw", Fault("wardrobe:Mira", "critical", "wardrobe", "no jacket")))

        assert [r.severity for r in qc(take, JUDGED).records] == ["blocker"]

    def test_a_major_question_nobody_checked_is_an_open_issue_that_holds_nothing(
        self, take: Path
    ) -> None:
        unseen = Fault("text", "major", "artefact", "the sign is out of frame", result="unverified")
        lay(take, record_of("flag", unseen))

        found = qc(take, JUDGED)

        assert [(r.code, r.severity, r.disposition) for r in found.records] == [
            ("text", "issue", "open")
        ]
        assert found.held_by is None

    def test_a_size_nobody_measured_weighs_what_its_answer_says(self, take: Path) -> None:
        unseen = Fault(
            "scale:cup/Mara",
            None,
            "scale",
            "the cup is cut by the frame",
            answer_severity="major",
            result="unverified",
        )
        lay(take, record_of("flag", unseen))

        found = qc(take, JUDGED)

        assert [(r.code, r.severity) for r in found.records] == [("scale:cup/Mara", "issue")]

    def test_a_minor_question_nobody_checked_is_no_finding(self, take: Path) -> None:
        unseen = Fault("shadows", "minor", "light", "no floor in view", result="unverified")
        lay(take, record_of("pass", unseen))

        assert qc(take, JUDGED).records == ()

    def test_the_person_can_keep_the_take_with_a_pass_for_the_unchecked_question(
        self, take: Path
    ) -> None:
        unseen = Fault("face", "critical", "face_unlike", "her back is turned", result="unverified")
        lay(take, record_of("flag", unseen))

        found = qc(take, JUDGED, verdict(20.0, "user", "pass", codes=["face"]))

        assert settled(found, "face") == ("best_possible", "user")
        assert found.held_by is None

    @pytest.mark.parametrize(
        ("answered", "severity"), [("critical", "blocker"), ("major", "issue"), ("minor", "fyi")]
    )
    def test_a_size_pair_weighs_what_its_answer_says(
        self, take: Path, answered: str, severity: str
    ) -> None:
        lay(take, record_of("flag", Fault("scale:cup", None, "scale", answer_severity=answered)))

        assert [r.severity for r in qc(take, JUDGED).records] == [severity]

    @pytest.mark.parametrize(
        ("fault", "category"),
        [
            (Fault("morphing", tag="artefact", timed=True), "motion"),
            (Fault("freeze", "major", scan=True), "motion"),
            (Fault("face_unlike:Mara", tag="face_unlike"), "continuity"),
            (Fault("location", "major", "location"), "continuity"),
            (Fault("carried", "major", "continuity"), "continuity"),
            (Fault("lips", tag="lips"), "speech"),
            (Fault("anatomy", tag="anatomy"), "picture"),
        ],
        ids=["timed", "scan", "face", "place", "continuity", "lips", "anatomy"],
    )
    def test_the_category_follows_the_movement_or_the_tag_of_the_question(
        self, take: Path, fault: Fault, category: str
    ) -> None:
        lay(take, record_of("flag", fault))

        assert [r.category for r in qc(take, JUDGED).records] == [category]

    @pytest.mark.parametrize(
        ("from_s", "to_s", "kept"),
        [(1.5, 2.25, (1.5, 2.25)), (0, None, (0.0, None)), (-1, "2", (None, None))],
        ids=["span", "zero", "nonsense"],
    )
    def test_the_seconds_of_a_fault_are_kept_when_they_make_sense(
        self, take: Path, from_s: object, to_s: object, kept: tuple[object, object]
    ) -> None:
        lay(take, record_of("flag", Fault("morphing", timed=True, from_s=from_s, to_s=to_s)))

        [record] = qc(take, JUDGED).records

        assert (record.from_s, record.to_s) == kept

    def test_long_evidence_is_clipped_to_one_line(self, take: Path) -> None:
        lay(take, record_of("flag", Fault("support", evidence="the cup\nfloats " * 200)))

        [record] = qc(take, JUDGED).records

        assert record.evidence is not None
        assert len(record.evidence) == 500
        assert "\n" not in record.evidence

    def test_the_heaviest_come_first(self, take: Path) -> None:
        lay(take, record_of("flag", SHADOW, SMEARS, FLOATS))

        assert [r.code for r in qc(take, JUDGED).records] == ["support", "text", "shadows"]

    def test_a_file_nobody_judged_has_no_findings_and_nothing_left_out(self, take: Path) -> None:
        assert qc(take) == FileQc(SHA)


class TestARecordAsTheJudgeWritesIt:
    def test_the_findings_of_a_written_record_are_read_back(self, take: Path) -> None:
        sheet = sheet_of(still("harbour-plate", shows=shows(people=[person()])))
        answer = answer_of(sheet, extra_person=fixable(SECOND_PERSON))
        judged = JudgedFile(take, SHA, PICTURE, None, None)
        verdict_of = decide(Faults.of(answer), Standing("image", 0, False, ()))
        record_path(take).write_text(to_json(document_of(answer, judged, verdict_of)), "utf-8")

        found = qc(take, JUDGED)

        assert verdict_of.decision == "fix"
        assert [(r.code, r.severity, r.disposition, r.evidence) for r in found.records] == [
            ("extra_person", "blocker", "will_fix", SECOND_PERSON)
        ]


class TestRecordsLeftOut:
    @pytest.mark.parametrize(
        ("text", "said"),
        [
            ("{not json", "is not valid JSON"),
            ('{"a": 1, "a": 2}', "the key 'a' appears twice"),
            ('{"schema_version": 2}', "not a judge record of schema_version 1"),
            ('{"schema_version": 1, "sha256": "' + SHA + '"}', "lacks its questions or answers"),
        ],
        ids=["not-json", "repeated-key", "version", "no-answers"],
    )
    def test_a_record_that_cannot_be_read_is_left_out_and_named(
        self, take: Path, text: str, said: str
    ) -> None:
        Path(f"{take}.judge.json").write_text(text, encoding="utf-8")

        found = qc(take, JUDGED)

        assert found.records == ()
        [note] = found.left_out
        assert note.startswith("s03-t1.mp4.judge.json is left out: ")
        assert said in note

    def test_a_record_made_for_other_bytes_is_left_out_and_named(self, take: Path) -> None:
        lay(take, record_of("flag", FLOATS, sha256=OTHER_SHA))

        found = qc(take, JUDGED)

        assert (found.records, found.left_out) == (
            (),
            ("s03-t1.mp4.judge.json is left out: it was made for other bytes than the file holds",),
        )

    def test_a_failed_question_of_no_known_weight_leaves_its_record_out(self, take: Path) -> None:
        lay(take, record_of("flag", Fault("support", "severe")))

        assert "no known severity" in qc(take, JUDGED).left_out[0]


class TestWhoSettlesWhat:
    def test_the_user_clears_a_blocker_as_the_best_possible_or_as_meant(self, take: Path) -> None:
        lay(take, record_of("flag", FLOATS))

        found = qc(take, JUDGED, verdict(20.0, "user", disposition="creative_intent"))

        assert settled(found, "support") == ("creative_intent", "user")
        assert by_code(found)["support"].decided_at == 20.0
        assert found.held_by is None

    def test_a_pass_that_states_no_disposition_settles_as_the_best_possible(
        self, take: Path
    ) -> None:
        lay(take, record_of("flag", FLOATS))

        assert settled(qc(take, JUDGED, verdict(20.0, "user")), "support") == (
            "best_possible",
            "user",
        )

    def test_the_agent_cannot_pass_a_blocker(self, take: Path) -> None:
        lay(take, record_of("flag", FLOATS))

        found = qc(take, JUDGED, verdict(20.0, "agent", reason="it looks fine to me"))

        assert settled(found, "support") == ("open", "none")
        assert found.held_by is not None

    def test_the_agent_passes_an_issue_with_its_reason_and_the_note_with_it(
        self, take: Path
    ) -> None:
        lay(take, record_of("flag", SMEARS, SHADOW))

        found = qc(take, JUDGED, verdict(20.0, "agent", reason="the sign is out of focus"))

        assert {settled(found, code) for code in ("text", "shadows")} == {
            ("best_possible", "agent")
        }

    def test_the_agent_may_set_will_fix_on_a_blocker(self, take: Path) -> None:
        lay(take, record_of("flag", FLOATS))

        found = qc(take, JUDGED, verdict(20.0, "agent", "redo", reason="redo it"))

        assert settled(found, "support") == ("will_fix", "agent")

    @pytest.mark.parametrize(
        ("first", "then", "stands"),
        [
            (verdict(20.0, "user"), verdict(30.0, "agent", "redo", reason="x"), "best_possible"),
            (
                verdict(20.0, "user", "redo", reason="x"),
                verdict(30.0, "agent", reason="x"),
                "will_fix",
            ),
            (verdict(20.0, "agent", "redo", reason="x"), verdict(30.0, "user"), "best_possible"),
            (verdict(20.0, "user", "redo", reason="x"), verdict(30.0, "user"), "best_possible"),
            (verdict(20.0, "user"), verdict(30.0, "user", "redo", reason="x"), "will_fix"),
        ],
        ids=[
            "agent-after-user",
            "agent-pass-after-user-redo",
            "user-after-agent",
            "user-again",
            "user-redo-again",
        ],
    )
    def test_on_one_record_the_user_outranks_the_agent_and_the_later_word_of_a_rank_wins(
        self, take: Path, first: Row, then: Row, stands: str
    ) -> None:
        lay(take, record_of("flag", SMEARS))

        assert by_code(qc(take, JUDGED, first, then))["text"].disposition == stands

    def test_the_agent_outranks_the_judge_on_an_issue_it_was_to_fix(self, take: Path) -> None:
        lay(take, record_of("fix", SMEARS))

        found = qc(take, JUDGED, verdict(20.0, "agent", reason="the sign is fine"))

        assert settled(found, "text") == ("best_possible", "agent")

    def test_codes_limit_what_a_verdict_settles(self, take: Path) -> None:
        lay(take, record_of("flag", SMEARS, SHADOW))

        found = qc(take, JUDGED, verdict(20.0, "agent", reason="x", codes=["shadows", "debris"]))

        assert (settled(found, "text"), settled(found, "shadows")) == (
            ("open", "none"),
            ("best_possible", "agent"),
        )
        assert "debris" not in by_code(found)

    def test_a_verdict_settles_only_what_was_found_before_it(self, take: Path) -> None:
        lay(take, record_of("flag", SMEARS))

        found = qc(take, verdict(5.0, "agent", reason="looked fine"), JUDGED)

        assert settled(found, "text") == ("open", "none")

    def test_a_blocker_the_user_cleared_is_no_longer_an_open_one(self, take: Path) -> None:
        lay(take, record_of("flag", FLOATS))

        assert qc(take, JUDGED, verdict(20.0, "user")).open_blockers == ()

    def test_a_verdict_on_other_bytes_settles_nothing_here(self, take: Path) -> None:
        lay(take, record_of("flag", SMEARS))

        found = qc(take, JUDGED, verdict(20.0, "user", sha256=OTHER_SHA))

        assert settled(found, "text") == ("open", "none")

    def test_a_verdict_of_the_same_moment_as_the_record_answers_it(self, take: Path) -> None:
        lay(take, record_of("flag", SMEARS))

        assert settled(qc(take, verdict(10.0, "user"), JUDGED), "text") == (
            "best_possible",
            "user",
        )

    def test_a_weight_the_answer_states_outweighs_the_questions(self, take: Path) -> None:
        lay(take, record_of("flag", Fault("framing", "minor", "framing", answer_severity="major")))

        assert [r.severity for r in qc(take, JUDGED).records] == ["issue"]

    def test_a_redo_that_a_finding_explains_raises_nothing_of_its_own(self, take: Path) -> None:
        lay(take, record_of("flag", SMEARS))

        found = qc(take, JUDGED, verdict(20.0, "user", "redo", reason="x", tags=["lips"]))

        assert [r.code for r in found.records] == ["text"]

    def test_the_agent_cannot_take_over_a_redo_the_user_raised(self, take: Path) -> None:
        raised = verdict(20.0, "user", "redo", reason="x", tags=["lips"])

        found = qc(take, raised, verdict(30.0, "agent", "redo", reason="y"))

        assert (settled(found, "lips"), by_code(found)["lips"].decided_at) == (
            ("will_fix", "user"),
            20.0,
        )


class TestNewerRecords:
    def test_a_newer_blocker_under_another_code_reopens_what_the_agent_passed(
        self, take: Path
    ) -> None:
        lay(take, record_of("flag", SMEARS), superseded=1)
        lay(take, record_of("flag", SMEARS, FLOATS))
        passed = verdict(20.0, "agent", reason="the sign is fine")

        found = qc(take, JUDGED, passed, verdict(30.0, "judge", "redo"))

        assert settled(found, "text") == ("best_possible", "agent")
        assert found.held_by == by_code(found)["support"]

    def test_a_newer_blocker_under_the_same_code_reopens_an_issue_that_was_passed(
        self, take: Path
    ) -> None:
        lay(take, record_of("flag", Fault("support", "major")), superseded=1)
        lay(take, record_of("flag", FLOATS))

        found = qc(take, JUDGED, verdict(20.0, "agent", reason="x"), verdict(30.0, "judge", "redo"))

        assert (by_code(found)["support"].severity, settled(found, "support")) == (
            "blocker",
            ("open", "none"),
        )

    def test_the_same_issue_flagged_again_by_a_newer_record_stays_closed(self, take: Path) -> None:
        lay(take, record_of("flag", SMEARS), superseded=1)
        lay(take, record_of("flag", SMEARS))

        found = qc(take, JUDGED, verdict(20.0, "agent", reason="x"), verdict(30.0, "judge", "redo"))

        assert settled(found, "text") == ("best_possible", "agent")

    def test_a_newer_judge_pass_leaves_a_user_redo_in_force(self, take: Path) -> None:
        lay(take, record_of("flag", SMEARS), superseded=1)
        lay(take, record_of("pass"))
        redo = verdict(20.0, "user", "redo", reason="the sign reads wrong")

        found = qc(take, JUDGED, redo, verdict(30.0, "judge", "pass"))

        assert settled(found, "text") == ("will_fix", "user")
        assert found.held_by is not None

    def test_a_newer_judge_pass_never_clears_an_open_blocker(self, take: Path) -> None:
        lay(take, record_of("flag", FLOATS), superseded=1)
        lay(take, record_of("pass"))

        found = qc(take, JUDGED, verdict(30.0, "judge", "pass"))

        assert found.open_blockers == (by_code(found)["support"],)

    def test_a_newer_blocker_holds_a_take_the_user_passed_until_the_user_answers_again(
        self, take: Path
    ) -> None:
        lay(take, record_of("pass"), superseded=1)
        lay(take, record_of("flag", FLOATS))
        rows = (JUDGED, verdict(20.0, "user"), verdict(30.0, "judge", "redo"))

        assert qc(take, *rows).held_by is not None
        assert qc(take, *rows, verdict(40.0, "user")).held_by is None

    def test_a_judge_never_eases_a_finding_it_raised_before(self, take: Path) -> None:
        lay(take, record_of("redraw", FLOATS), superseded=1)
        lay(take, record_of("flag", Fault("support", "minor")))

        found = qc(take, JUDGED, verdict(30.0, "judge", "redo"))

        assert (by_code(found)["support"].severity, settled(found, "support")) == (
            "blocker",
            ("will_fix", "agent"),
        )

    def test_a_record_older_than_the_journal_takes_its_file_time_so_a_later_review_settles_it(
        self, take: Path
    ) -> None:
        lay(take, record_of("flag", FLOATS), at=100.0)

        found = qc(take, verdict(200.0, "user"))

        assert settled(found, "support") == ("best_possible", "user")

    def test_the_newest_record_takes_the_newest_judge_row_and_an_older_one_its_file_time(
        self, take: Path
    ) -> None:
        lay(take, record_of("flag", SMEARS), superseded=1, at=1.0)
        lay(take, record_of("flag", FLOATS))

        found = qc(take, verdict(30.0, "judge", "redo"), verdict(40.0, "user"))

        assert {settled(found, code) for code in ("text", "support")} == {("best_possible", "user")}

    def test_a_newer_record_of_the_same_fault_keeps_the_fix_under_way(self, take: Path) -> None:
        lay(take, record_of("redraw", FLOATS), superseded=1)
        lay(take, record_of("flag", FLOATS))

        found = qc(take, JUDGED, verdict(30.0, "judge", "redo"))

        assert settled(found, "support") == ("will_fix", "agent")

    def test_a_newer_record_of_a_fault_the_user_sent_back_keeps_the_user_in_charge(
        self, take: Path
    ) -> None:
        lay(take, record_of("flag", SMEARS), superseded=1)
        lay(take, record_of("flag", SMEARS))
        rows = (JUDGED, verdict(20.0, "user", "redo", reason="x"), verdict(30.0, "judge", "redo"))

        found = qc(take, *rows, verdict(40.0, "agent", reason="it is fine"))

        assert settled(found, "text") == ("will_fix", "user")

    def test_judge_rows_left_over_from_a_record_that_is_gone_date_nothing(self, take: Path) -> None:
        lay(take, record_of("pass"), superseded=1)
        lay(take, record_of("flag", SMEARS))
        rows = (JUDGED, verdict(30.0, "judge", "pass"), verdict(50.0, "judge", "redo"))

        found = qc(take, *rows, verdict(40.0, "agent", reason="x"))

        assert settled(found, "text") == ("open", "none")


class TestARedoOfItsOwn:
    def test_a_user_redo_that_no_finding_explains_is_a_blocker_under_its_tags(
        self, take: Path
    ) -> None:
        found = qc(take, verdict(20.0, "user", "redo", reason="the lips lag", tags=["lips"]))

        assert found.records == (
            QcRecord(
                "lips",
                "speech",
                "blocker",
                "will_fix",
                "user",
                "user",
                "the lips lag",
                None,
                None,
                20.0,
            ),
        )

    def test_an_agent_redo_with_no_tag_is_an_issue_named_redo(self, take: Path) -> None:
        found = qc(take, verdict(20.0, "agent", "redo", reason="wrong angle"))

        assert [(r.code, r.severity, r.source) for r in found.records] == [
            ("redo", "issue", "agent")
        ]

    def test_codes_the_judge_did_not_find_are_raised_by_the_redo(self, take: Path) -> None:
        lay(take, record_of("flag", SMEARS))

        found = qc(
            take, JUDGED, verdict(20.0, "user", "redo", reason="x", codes=["text", "wardrobe"])
        )

        assert {r.code: (r.source, r.disposition) for r in found.records} == {
            "text": ("judge", "will_fix"),
            "wardrobe": ("user", "will_fix"),
        }

    def test_the_user_settles_a_redo_of_their_own(self, take: Path) -> None:
        redo = verdict(20.0, "user", "redo", reason="x", tags=["lips"])

        assert qc(take, redo, verdict(30.0, "user")).held_by is None
        assert qc(take, redo, verdict(30.0, "agent", reason="x")).held_by is not None


def lay_pair(file: Path, document: Json, joint: str = "j1", at: float | None = None) -> Path:
    """A pair record of the joint beside the file, as `falkit judge pair` keeps it."""
    path = pair_record_path(file, joint)
    path.write_text(to_json(document | {"joint": joint}), encoding="utf-8")
    if at is not None:
        os.utime(path, (at, at))
    return path


def pair_row(t: float, joint: str = "j1", said: str = "redo") -> Row:
    return verdict(t, "judge", said, join=joint)


SLIPPED = Fault("prop_hand_state", "major", "continuity", "A2: rope in his right hand; B1: left")
WARDROBE = Fault("wardrobe_hair", "critical", "wardrobe", "A1: hood down; B1: hood up")


class TestPairRecords:
    def test_a_word_that_names_a_joint_settles_only_the_findings_at_it(self, take: Path) -> None:
        lay(take, record_of("flag", SHADOW))
        lay_pair(take, record_of("flag", SLIPPED), "j1")
        lay_pair(take, record_of("flag", WARDROBE), "j2")
        accepted = verdict(40.0, "user", reason="watched", tags=["unjudged"], join="j1")

        found = qc(take, JUDGED, pair_row(30.0, "j1"), pair_row(30.0, "j2"), accepted)

        assert settled(found, "prop_hand_state@j1") == ("best_possible", "user")
        assert settled(found, "wardrobe_hair@j2") == ("open", "none")
        assert settled(found, "shadows") == ("open", "none")

    def test_a_pair_fault_is_a_continuity_finding_coded_at_its_joint(self, take: Path) -> None:
        lay_pair(take, record_of("redraw", SLIPPED, Fault("light_hour", "major", "light")))

        found = qc(take, pair_row(30.0))

        assert {(r.code, r.category, r.severity) for r in found.records} == {
            ("prop_hand_state@j1", "continuity", "issue"),
            ("light_hour@j1", "continuity", "issue"),
        }
        assert {(r.disposition, r.decided_at) for r in found.records} == {("will_fix", 30.0)}

    def test_a_flagged_critical_pair_fault_is_an_open_blocker(self, take: Path) -> None:
        lay_pair(take, record_of("flag", WARDROBE))

        found = qc(take, pair_row(30.0))

        assert found.open_blockers == (
            QcRecord(
                "wardrobe_hair@j1",
                "continuity",
                "blocker",
                "open",
                "judge",
                "none",
                WARDROBE.evidence,
            ),
        )

    def test_the_same_question_at_two_joints_stays_two_findings(self, take: Path) -> None:
        lay_pair(take, record_of("flag", WARDROBE), "j1")
        lay_pair(take, record_of("flag", Fault("wardrobe_hair", "major", "wardrobe")), "j2")

        found = qc(take, pair_row(30.0, "j1"), pair_row(31.0, "j2"))

        assert [(r.code, r.severity) for r in found.records] == [
            ("wardrobe_hair@j1", "blocker"),
            ("wardrobe_hair@j2", "issue"),
        ]

    def test_a_pair_row_never_dates_the_takes_own_record(self, take: Path) -> None:
        lay(take, record_of("flag", SMEARS))
        lay_pair(take, record_of("flag", SLIPPED))
        passed = verdict(20.0, "agent", reason="the sign is fine", codes=["text"])

        found = qc(take, JUDGED, passed, pair_row(30.0))

        assert settled(found, "text") == ("best_possible", "agent")
        assert settled(found, "prop_hand_state@j1") == ("open", "none")

    def test_a_pair_record_is_dated_by_the_newest_row_of_its_own_joint(self, take: Path) -> None:
        lay_pair(take, record_of("flag", SLIPPED), "j1", at=1.0)
        lay_pair(take, record_of("flag", WARDROBE), "j2", at=1.0)
        rows = (pair_row(10.0, "j1"), pair_row(50.0, "j2"), verdict(40.0, "user"))

        found = qc(take, *rows)

        assert settled(found, "prop_hand_state@j1") == ("best_possible", "user")
        assert settled(found, "wardrobe_hair@j2") == ("open", "none")

    def test_of_two_rows_of_one_joint_the_newer_dates_its_record(self, take: Path) -> None:
        lay_pair(take, record_of("flag", SLIPPED), at=1.0)

        found = qc(take, pair_row(10.0), verdict(40.0, "user"), pair_row(50.0))

        assert settled(found, "prop_hand_state@j1") == ("open", "none")

    def test_a_pair_record_with_no_row_keeps_its_file_time(self, take: Path) -> None:
        lay_pair(take, record_of("pass", Fault("matching_action", "minor", "continuity")), at=5.0)

        found = qc(take, verdict(20.0, "agent", reason="the jump is fine"))

        assert settled(found, "matching_action@j1") == ("best_possible", "agent")

    @pytest.mark.parametrize(
        ("document", "why"),
        [
            (record_of("flag", SLIPPED, sha256=OTHER_SHA), "made for other bytes"),
            (record_of("flag", SLIPPED) | {"schema_version": 2}, "schema_version 1"),
        ],
        ids=["other-bytes", "schema"],
    )
    def test_a_pair_record_that_cannot_be_used_is_left_out_and_named(
        self, take: Path, document: Json, why: str
    ) -> None:
        lay_pair(take, document)
        lay_pair(take, record_of("flag", WARDROBE), "j2")

        found = qc(take, pair_row(30.0))

        assert [r.code for r in found.records] == ["wardrobe_hair@j2"]
        [named] = found.left_out
        assert named.startswith("s03-t1.mp4.pair-j1.judge.json is left out: ")
        assert why in named

    @pytest.mark.parametrize("joint", [None, " ", 3], ids=["absent", "blank", "number"])
    def test_a_pair_record_that_names_no_joint_is_left_out(self, take: Path, joint: object) -> None:
        document = record_of("flag", SLIPPED) | ({} if joint is None else {"joint": joint})
        pair_record_path(take, "j1").write_text(to_json(document), encoding="utf-8")

        found = qc(take, pair_row(30.0))

        assert (found.records, found.left_out) == (
            (),
            ("s03-t1.mp4.pair-j1.judge.json is left out: it names no joint",),
        )

    def test_a_pair_record_that_does_not_read_is_left_out(self, take: Path) -> None:
        pair_record_path(take, "j1").write_text("{", encoding="utf-8")

        [named] = qc(take).left_out

        assert named.startswith("s03-t1.mp4.pair-j1.judge.json is left out: ")


BLACK_SEEN = "the brightest of its 4 sampled frames has a mean grey of 0.000 of white"


def check(take: Path, *codes: str, at: float | None = 5.0, sha256: str = SHA) -> None:
    """The prefilter's record of these fails beside the take, as written at second `at`."""
    fails = tuple(PrefilterFail(code, BLACK_SEEN) for code in codes)
    verdict = PrefilterVerdict(PrefilterValues(4, 0, 0, 0, 0, 0, "0" * 16), None, fails)
    path = write_check(take, sha256, verdict, shipped_prefilter())
    if at is not None:
        os.utime(path, (at, at))


class TestTheCheck:
    def test_a_prefilter_fail_is_an_open_blocker_of_the_check_that_holds(self, take: Path) -> None:
        check(take, BLACK)

        found = qc(take)

        assert found.records == (
            QcRecord(BLACK, "technical", "blocker", "open", "check", "none", BLACK_SEEN),
        )
        assert found.held_by == found.records[0]

    def test_each_fail_is_a_finding_of_its_own(self, take: Path) -> None:
        check(take, BLACK, DUPLICATE)

        assert [record.code for record in qc(take).records] == [BLACK, DUPLICATE]

    def test_a_pass_of_the_prefilter_is_no_finding(self, take: Path) -> None:
        check(take)

        assert (qc(take).records, qc(take).left_out) == ((), ())

    def test_only_the_user_clears_it_and_after_it_was_found(self, take: Path) -> None:
        check(take, BLACK, at=5.0)

        assert settled(qc(take, verdict(20.0, "agent", reason="dark on purpose")), BLACK) == (
            "open",
            "none",
        )
        assert settled(qc(take, verdict(4.0, "user")), BLACK) == ("open", "none")
        assert settled(qc(take, verdict(20.0, "user")), BLACK) == ("best_possible", "user")

    def test_a_second_sheet_with_the_same_fail_keeps_the_user_s_word(self, take: Path) -> None:
        check(take, BLACK, at=5.0)
        check(take, BLACK, at=None)

        assert settled(qc(take, verdict(20.0, "user")), BLACK) == ("best_possible", "user")

    def test_the_agent_redraws_it_as_any_finding(self, take: Path) -> None:
        check(take, DUPLICATE)

        found = qc(take, verdict(20.0, "agent", "redo", codes=[DUPLICATE]))

        assert settled(found, DUPLICATE) == ("will_fix", "agent")

    def test_its_document_fits_the_ledger_contract(self, take: Path) -> None:
        check(take, FLAT)
        schema = contract_schema("generation-ledger")
        fits = Draft202012Validator({"$defs": schema["$defs"], "$ref": "#/$defs/qc_record"})

        assert list(fits.iter_errors(qc(take).records[0].as_document())) == []

    @pytest.mark.parametrize(
        ("spoil", "why"),
        [
            (lambda take: check(take, BLACK, sha256=OTHER_SHA), "made for other bytes"),
            (lambda take: check_path(take).write_text("{", encoding="utf-8"), "prefilter record"),
        ],
        ids=["other-bytes", "unreadable"],
    )
    def test_a_record_that_cannot_be_used_is_left_out_and_named(
        self, take: Path, spoil: Callable[[Path], object], why: str
    ) -> None:
        spoil(take)

        found = qc(take)

        [named] = found.left_out
        assert found.records == ()
        assert named.startswith("s03-t1.mp4.prefilter.json is left out: ")
        assert why in named

    def test_it_stands_beside_the_judge_s_findings(self, take: Path) -> None:
        lay(take, record_of("flag", FLOATS))
        check(take, DUPLICATE)

        assert {record.source for record in qc(take, JUDGED).records} == {"judge", "check"}


class TestTheRecord:
    @pytest.mark.parametrize(
        ("field", "words"),
        [
            ("category", CATEGORIES),
            ("severity", SEVERITIES),
            ("disposition", DISPOSITIONS),
            ("source", QC_SOURCES),
            ("decided_by", DECIDERS),
        ],
    )
    def test_the_words_are_the_contracts(self, field: str, words: tuple[str, ...]) -> None:
        assert qc_values(field) == set(words)

    @pytest.mark.parametrize(
        "record",
        [
            QcRecord("support", "picture", "blocker", "open", "judge"),
            QcRecord("lips", "speech", "issue", "will_fix", "user", "user", "late", 0.5, 1.0, 2e9),
        ],
        ids=["least", "most"],
    )
    def test_its_document_fits_the_ledger_contract(self, record: QcRecord) -> None:
        schema = contract_schema("generation-ledger")
        check = Draft202012Validator({"$defs": schema["$defs"], "$ref": "#/$defs/qc_record"})

        assert list(check.iter_errors(record.as_document())) == []

    def test_its_decision_time_is_written_as_the_ledger_writes_times(self) -> None:
        record = QcRecord("lips", "speech", "issue", "will_fix", "user", "user", decided_at=0.0)

        assert record.as_document()["decided_at"] == "1970-01-01T00:00:00Z"

    @pytest.mark.parametrize(
        ("changes", "said"),
        [
            ({"code": " "}, "code must be a non-empty text"),
            ({"category": "colour"}, "category must be one of"),
            ({"severity": "critical"}, "severity must be one of fyi, issue, blocker"),
            ({"disposition": "closed"}, "disposition must be one of"),
            ({"source": "robot"}, "source must be one of"),
            ({"decided_by": "judge"}, "decided_by must be one of user, agent, none"),
            ({"decided_by": "user"}, "a finding that is open cannot be decided by user"),
            ({"disposition": "will_fix"}, "a finding that is will_fix cannot be decided by none"),
            ({"from_s": -0.5}, "from_s must be a number of seconds"),
            ({"to_s": float("inf")}, "to_s must be a number of seconds"),
        ],
    )
    def test_a_record_off_the_contract_is_refused(
        self, changes: dict[str, object], said: str
    ) -> None:
        fields: dict[str, object] = {
            "code": "support",
            "category": "picture",
            "severity": "blocker",
            "disposition": "open",
            "source": "judge",
            "decided_by": "none",
            **changes,
        }

        with pytest.raises(ValueError, match=said):
            QcRecord(**fields)  # type: ignore[arg-type]

    def test_what_to_read_is_checked_first(self, take: Path) -> None:
        with pytest.raises(ValueError, match="file must be a Path"):
            file_qc(str(take), SHA, ())  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="sha256 must be 64 lowercase hex digits"):
            file_qc(take, "abc", ())
