"""`falkit review --by --tag`: every verdict is also a row of the journal, apart from the ledger."""

from __future__ import annotations

import logging
import re
from pathlib import Path

import pytest
from fal_ledger_cli_docs import Result, rows_of_kind, run
from fal_ledger_docs import PutRaw, PutRows, budget_row, make_entry
from fal_plan_docs import MakeFile
from fal_review_docs import FLOATING, PICTURE, SECRET, digest, fetched_rows
from falkit.command import EXIT_OK, EXIT_REFUSED, EXIT_USAGE
from falkit.journal_rows import Row
from falkit.journal_store import Journal
from falkit.ledger import Ledger
from falkit.review_cli import ReviewCommand
from falkit.review_journal import Judgement, journal_verdict

LOGGER = "falkit.review_journal"


@pytest.fixture
def plate(make_file: MakeFile) -> Path:
    return make_file("generated/plate.png", PICTURE)


@pytest.fixture(autouse=True)
def filed(put_rows: PutRows, plate: Path) -> None:
    put_rows(budget_row(50.0), *fetched_rows(plate))


@pytest.fixture
def command(ledger: Ledger, journal: Journal) -> ReviewCommand:
    return ReviewCommand(lambda: ledger, journal=lambda: journal)


def judge(command: ReviewCommand, plate: Path, verdict: str, *more: str) -> Result:
    return run(command, "toolu_1", "--file", str(plate), "--verdict", verdict, *more)


def verdicts(journal: Journal) -> list[Row]:
    return [row for row in journal.read().rows if row.kind == "verdict"]


def only_verdict(journal: Journal) -> Row:
    [row] = verdicts(journal)
    return row


class TestTheRowOfAVerdict:
    def test_a_pass_by_the_agent_names_the_call_the_file_and_its_bytes(
        self, command: ReviewCommand, journal: Journal, plate: Path
    ) -> None:
        result = judge(command, plate, "pass")

        row = only_verdict(journal)
        assert (result.status, result.err) == (EXIT_OK, "")
        assert (row.head.call, row.head.request_id) == ("toolu_1", "req-toolu_1")
        assert row.fields == {
            "by": "agent",
            "verdict": "pass",
            "file_sha256": digest(PICTURE),
            "file": "plate.png",
        }

    def test_the_endpoint_is_the_one_the_call_was_made_on(
        self, command: ReviewCommand, journal: Journal, ledger: Ledger, plate: Path
    ) -> None:
        judge(command, plate, "pass")

        assert only_verdict(journal).head.endpoint == ledger.snapshot().entries["toolu_1"].endpoint

    def test_a_redo_by_the_user_keeps_the_reason_and_the_tags_in_the_order_given(
        self, command: ReviewCommand, journal: Journal, plate: Path
    ) -> None:
        judge(
            command,
            plate,
            "redo",
            "--by",
            "user",
            "--reason",
            FLOATING,
            "--tag",
            "framing",
            "--tag",
            "artefact",
        )

        row = only_verdict(journal)
        assert (row.text("by"), row.text("verdict"), row.text("reason")) == (
            "user",
            "redo",
            FLOATING,
        )
        assert row.fields["tags"] == ["framing", "artefact"]

    def test_a_tag_given_twice_is_kept_once(
        self, command: ReviewCommand, journal: Journal, plate: Path
    ) -> None:
        judge(command, plate, "redo", "--reason", FLOATING, "--tag", "lips", "--tag", "lips")

        assert only_verdict(journal).fields["tags"] == ["lips"]

    def test_a_verdict_with_no_tag_has_no_tags_field(
        self, command: ReviewCommand, journal: Journal, plate: Path
    ) -> None:
        judge(command, plate, "redo", "--reason", FLOATING)

        assert "tags" not in only_verdict(journal).fields

    def test_a_pass_may_carry_tags_and_a_remark_too(
        self, command: ReviewCommand, journal: Journal, plate: Path
    ) -> None:
        judge(command, plate, "pass", "--by", "user", "--reason", "fine", "--tag", "other")

        row = only_verdict(journal)
        assert (row.text("verdict"), row.fields["tags"], row.text("reason")) == (
            "pass",
            ["other"],
            "fine",
        )

    def test_a_call_named_by_its_request_id_is_filed_under_its_tool_use_id(
        self, command: ReviewCommand, journal: Journal, plate: Path
    ) -> None:
        run(command, "req-toolu_1", "--file", str(plate), "--verdict", "pass")

        assert only_verdict(journal).head.call == "toolu_1"

    def test_each_judgement_of_a_file_is_a_row_of_its_own(
        self, command: ReviewCommand, journal: Journal, plate: Path
    ) -> None:
        judge(command, plate, "redo", "--reason", FLOATING)
        judge(command, plate, "pass", "--by", "user")

        assert [(row.text("by"), row.text("verdict")) for row in verdicts(journal)] == [
            ("agent", "redo"),
            ("user", "pass"),
        ]

    def test_a_credential_in_the_reason_does_not_reach_the_journal(
        self, command: ReviewCommand, journal: Journal, plate: Path
    ) -> None:
        judge(command, plate, "redo", "--reason", f"the key {SECRET} shows in the sign")

        assert SECRET not in journal.path.read_text(encoding="utf-8")


class TestTheLedgerIsAsItWas:
    def test_the_reviewed_row_is_the_same_whoever_judged_and_whatever_the_tags(
        self, command: ReviewCommand, ledger: Ledger, plate: Path
    ) -> None:
        judge(command, plate, "redo", "--by", "user", "--reason", FLOATING, "--tag", "framing")

        [row] = rows_of_kind(ledger, "reviewed")
        assert dict(row.fields) == {
            "tool_use_id": "toolu_1",
            "file_sha256": digest(PICTURE),
            "verdict": "redo",
            "reason": FLOATING,
        }

    def test_the_output_names_no_journal_when_all_went_well(
        self, command: ReviewCommand, plate: Path
    ) -> None:
        result = judge(command, plate, "pass", "--by", "user")

        assert "journal" not in result.out
        assert result.err == ""


class TestWhatIsRefused:
    def test_a_tag_off_the_list_is_a_usage_error_that_names_the_list(
        self,
        command: ReviewCommand,
        plate: Path,
        journal: Journal,
        ledger: Ledger,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            judge(command, plate, "redo", "--reason", FLOATING, "--tag", "blurry")

        assert stop.value.code == EXIT_USAGE
        assert "not a journal tag" in capsys.readouterr().err
        assert not journal.path.exists()
        assert rows_of_kind(ledger, "reviewed") == []

    @pytest.mark.parametrize("who", ["nobody", "both", "AGENT"])
    def test_a_judge_that_is_neither_the_agent_nor_the_user_is_a_usage_error(
        self, command: ReviewCommand, plate: Path, journal: Journal, who: str
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            judge(command, plate, "pass", "--by", who)

        assert stop.value.code == EXIT_USAGE
        assert not journal.path.exists()

    def test_the_help_lists_every_tag_and_both_judges(self) -> None:
        import argparse

        parser = argparse.ArgumentParser()
        ReviewCommand().add_arguments(parser)

        text = parser.format_help()

        assert "pull_out" in text
        assert "agent,user" in text.replace(" ", "").replace("{", "").replace("}", "")

    def test_a_redo_without_a_reason_leaves_the_journal_alone(
        self, command: ReviewCommand, plate: Path, journal: Journal
    ) -> None:
        result = judge(command, plate, "redo", "--by", "user", "--tag", "cut")

        assert result.status == EXIT_USAGE
        assert not journal.path.exists()

    def test_a_file_the_call_did_not_fetch_leaves_the_journal_alone(
        self, command: ReviewCommand, make_file: MakeFile, journal: Journal
    ) -> None:
        other = make_file("generated/other.png", b"some other bytes")

        result = judge(command, other, "pass", "--by", "user")

        assert result.status == EXIT_REFUSED
        assert not journal.path.exists()

    def test_a_damaged_ledger_is_refused_and_the_journal_is_left_alone(
        self, command: ReviewCommand, plate: Path, journal: Journal, put_raw: PutRaw
    ) -> None:
        put_raw(b"garbage\n")

        result = judge(command, plate, "pass")

        assert result.status == EXIT_REFUSED
        assert not journal.path.exists()


class TestAJournalThatBreaks:
    def test_the_verdict_stands_in_the_ledger_and_a_note_tells_why_the_journal_missed_it(
        self,
        ledger: Ledger,
        plate: Path,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        def closed() -> Journal:
            raise OSError("the data folder is read-only")

        broken = ReviewCommand(lambda: ledger, journal=closed)

        with caplog.at_level(logging.WARNING, logger=LOGGER):
            result = judge(broken, plate, "pass", "--by", "user")

        assert result.status == EXIT_OK
        assert len(rows_of_kind(ledger, "reviewed")) == 1
        assert result.err == (
            "falkit: note: the journal cannot be read, so no decision on a finding counts: "
            "the data folder is read-only\n"
            "falkit: note: the verdict is in the ledger, but the journal did not take it: "
            "the data folder is read-only\n"
        )
        assert "the journal did not take the verdict on toolu_1" in caplog.text

    def test_a_journal_that_is_a_folder_is_a_note_and_no_failure(
        self, command: ReviewCommand, ledger: Ledger, journal: Journal, plate: Path
    ) -> None:
        journal.path.mkdir(parents=True)

        result = judge(command, plate, "pass")

        assert result.status == EXIT_OK
        assert result.err.splitlines()[-1].startswith("falkit: note: the verdict is in the ledger")
        assert len(rows_of_kind(ledger, "reviewed")) == 1

    def test_a_damaged_journal_is_read_past_when_the_row_is_added(
        self, command: ReviewCommand, journal: Journal, plate: Path
    ) -> None:
        journal.path.parent.mkdir(parents=True, exist_ok=True)
        journal.path.write_bytes(b"this is not a row\n")

        result = judge(command, plate, "pass")

        assert result.status == EXIT_OK
        assert len(verdicts(journal)) == 1


class TestTheJudgementOnItsOwn:
    def judgement(self, **changes: object) -> Judgement:
        fields: dict[str, object] = {
            "entry": make_entry(),
            "verdict": "redo",
            "file_sha256": digest(PICTURE),
            "file_name": "plate.png",
            "by": "user",
        }
        return Judgement(**{**fields, **changes})  # type: ignore[arg-type]

    def test_a_judge_that_is_not_known_is_refused(self) -> None:
        with pytest.raises(ValueError, match="by must be one of agent, user, judge"):
            self.judgement(by="nobody")

    def test_a_credential_pasted_into_the_reason_is_masked_in_the_row(
        self, journal: Journal
    ) -> None:
        judged = self.judgement(reason="it shows Authorization: Bearer abcdef0123456789xyz")

        assert journal_verdict(lambda: journal, judged) is None

        assert "abcdef0123456789xyz" not in journal.path.read_text(encoding="utf-8")

    @pytest.mark.parametrize(
        ("verdict", "disposition"),
        [("redo", "will_fix"), ("pass", "best_possible"), ("pass", "creative_intent")],
    )
    def test_the_disposition_and_the_codes_it_covers_reach_the_row_each_code_once(
        self, journal: Journal, verdict: str, disposition: str
    ) -> None:
        judged = self.judgement(
            verdict=verdict,
            reason="the cup floats",
            disposition=disposition,
            codes=("support", "anatomy", "support"),
        )

        assert journal_verdict(lambda: journal, judged) is None

        row = only_verdict(journal)
        assert (row.text("disposition"), row.fields["codes"]) == (
            disposition,
            ["support", "anatomy"],
        )

    def test_a_judgement_that_settles_nothing_writes_no_disposition_and_no_codes(
        self, journal: Journal
    ) -> None:
        journal_verdict(lambda: journal, self.judgement(reason="the cup floats"))

        assert {"disposition", "codes"}.isdisjoint(only_verdict(journal).fields)

    @pytest.mark.parametrize(
        ("verdict", "disposition", "said"),
        [
            (
                "pass",
                "will_fix",
                "a pass verdict takes the disposition best_possible or creative_intent",
            ),
            (
                "redo",
                "best_possible",
                "a redo verdict takes the disposition will_fix, got 'best_possible'",
            ),
            ("redo", "creative_intent", "a redo verdict takes the disposition will_fix"),
            ("pass", "open", "got 'open'"),
            ("pass", "", "got ''"),
        ],
    )
    def test_a_disposition_that_contradicts_the_verdict_is_refused(
        self, verdict: str, disposition: str, said: str
    ) -> None:
        with pytest.raises(ValueError, match=re.escape(said)):
            self.judgement(verdict=verdict, disposition=disposition)

    @pytest.mark.parametrize("verdict", ["maybe", "", None])
    def test_a_verdict_that_is_neither_pass_nor_redo_is_refused(self, verdict: object) -> None:
        with pytest.raises(ValueError, match="verdict must be one of pass, redo"):
            self.judgement(verdict=verdict)

    @pytest.mark.parametrize(
        "codes", [("",), ("anatomy", "  "), (3,)], ids=["empty", "blank", "number"]
    )
    def test_a_code_that_is_no_text_is_refused(self, codes: tuple[object, ...]) -> None:
        with pytest.raises(ValueError, match="a code must be a non-empty text"):
            self.judgement(codes=codes)

    def test_a_fault_with_no_message_is_named_by_its_type(self) -> None:
        def closed() -> Journal:
            raise OSError

        assert journal_verdict(closed, self.judgement()) == "OSError"
