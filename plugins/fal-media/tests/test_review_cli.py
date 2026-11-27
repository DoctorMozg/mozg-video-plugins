"""`falkit review`: the verdict on a fetched picture is filed against the bytes that were seen."""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import cast

import pytest
from fal_fetch_docs import media, requires_ffmpeg
from fal_journal_docs import JournalRig
from fal_ledger_cli_docs import (
    CUT_OFF,
    GARBAGE,
    Result,
    everything_shown,
    file_bytes,
    rows_of_kind,
    run,
)
from fal_ledger_docs import OTHER_SHA, FakeClock, PutRaw, PutRows, budget_row, event, reserved
from fal_plan_docs import (
    CLIP,
    CLIP_A1,
    CLIP_A2,
    Call,
    MakeFile,
    plan,
    request,
    rows_of,
    shipped_models,
    write_plan,
)
from fal_qc_docs import Fault, lay, record_of
from fal_review_docs import FLOATING, OTHER_PICTURE, PICTURE, SECRET, digest, fetched_rows
from falkit import review_cli
from falkit.cli import main
from falkit.command import EXIT_OK, EXIT_REFUSED, EXIT_USAGE
from falkit.file_review import Review
from falkit.journal_rows import Row
from falkit.journal_store import Journal
from falkit.ledger import Ledger
from falkit.ledger_money import known_charge
from falkit.metrics_file import Method, record_metrics
from falkit.plan_sources import PlanSources
from falkit.qc_record import file_qc
from falkit.review_cli import FileVerdict, ReviewCommand, digest_of
from falkit.usable_spans import UsableSpan, chosen_spans, user_spans

# A failed critical question is a blocker; a failed major one is an issue.
SUPPORT = Fault("support")
SIGN = Fault("sign", "major", evidence="the sign of the stall reads backwards")
Flag = Callable[..., None]


class CountedLedger:
    """A ledger factory that counts how often the ledger was opened."""

    def __init__(self, ledger: Ledger) -> None:
        self.ledger = ledger
        self.opened = 0

    def __call__(self) -> Ledger:
        self.opened += 1
        return self.ledger


@pytest.fixture
def plate(make_file: MakeFile) -> Path:
    return make_file("generated/plate.png", PICTURE)


@pytest.fixture
def filed(put_rows: PutRows, plate: Path) -> None:
    """The ledger holds a budget and a call that fetched the plate."""
    put_rows(budget_row(50.0), *fetched_rows(plate))


@pytest.fixture
def command(ledger: Ledger) -> ReviewCommand:
    return ReviewCommand(lambda: ledger)


@pytest.fixture
def counted(ledger: Ledger) -> CountedLedger:
    return CountedLedger(ledger)


def judge(
    command: ReviewCommand, plate: Path, verdict: str, *more: str, call: str = "toolu_1"
) -> Result:
    return run(command, call, "--file", str(plate), "--verdict", verdict, *more)


def unnamed(command: ReviewCommand, file: Path, verdict: str, *more: str) -> Result:
    """`falkit review` with no call named, so the call is found by the bytes of the file."""
    return run(command, "--file", str(file), "--verdict", verdict, *more)


@pytest.fixture
def journaled(ledger: Ledger, journal: Journal) -> ReviewCommand:
    return ReviewCommand(lambda: ledger, journal=lambda: journal)


@pytest.fixture
def flag(plate: Path, journal_rig: JournalRig) -> Flag:
    """Lays the judge record of these faults beside the plate, with the judge row that dates it."""

    def flagged(*faults: Fault, sha256: str = digest(PICTURE)) -> None:
        lay(plate, record_of("flag", *faults, sha256=sha256))
        journal_rig.verdict(verdict="redo", by="judge", sha=digest(PICTURE))

    return flagged


def decided(plate: Path, journal: Journal) -> dict[str, tuple[str, str]]:
    """Each finding of the plate as the QC holds it now: its disposition and who decided."""
    found = file_qc(plate, digest(PICTURE), journal.read().rows)
    return {record.code: (record.disposition, record.decided_by) for record in found.records}


def verdicts(journal: Journal) -> list[Row]:
    return [
        row for row in journal.read().rows if row.kind == "verdict" and row.text("by") != "judge"
    ]


@pytest.mark.usefixtures("filed")
class TestRecordingAVerdict:
    def test_a_pass_writes_one_row_that_names_the_call_and_the_bytes(
        self, command: ReviewCommand, ledger: Ledger, plate: Path
    ) -> None:
        result = judge(command, plate, "pass")

        [row] = rows_of_kind(ledger, "reviewed")
        assert dict(row.fields) == {
            "tool_use_id": "toolu_1",
            "file_sha256": digest(PICTURE),
            "verdict": "pass",
        }
        assert (result.status, result.err) == (EXIT_OK, "")

    def test_a_redo_keeps_the_reason_beside_the_verdict(
        self, command: ReviewCommand, ledger: Ledger, plate: Path
    ) -> None:
        judge(command, plate, "redo", "--reason", FLOATING)

        [row] = rows_of_kind(ledger, "reviewed")
        assert (row.text("verdict"), row.text("reason")) == ("redo", FLOATING)

    def test_a_pass_may_carry_a_remark(
        self, command: ReviewCommand, ledger: Ledger, plate: Path
    ) -> None:
        judge(command, plate, "pass", "--reason", "hands out of frame")

        entry = ledger.snapshot().entries["toolu_1"]
        assert entry.review_of(digest(PICTURE)) == Review(
            digest(PICTURE), "pass", "hands out of frame"
        )

    def test_the_call_holds_the_verdict_after_the_replay(
        self, command: ReviewCommand, ledger: Ledger, plate: Path
    ) -> None:
        judge(command, plate, "redo", "--reason", FLOATING)

        entry = ledger.snapshot().entries["toolu_1"]
        assert entry.reviews == (Review(digest(PICTURE), "redo", FLOATING),)

    def test_the_state_the_files_and_the_charge_of_the_call_stay_as_they_were(
        self, command: ReviewCommand, ledger: Ledger, plate: Path
    ) -> None:
        before = ledger.snapshot().entries["toolu_1"]

        judge(command, plate, "redo", "--reason", FLOATING)

        after = ledger.snapshot().entries["toolu_1"]
        assert (after.state, after.files, known_charge(after)) == (
            before.state,
            before.files,
            known_charge(before),
        )

    def test_a_pass_says_what_was_recorded_and_nothing_more_about_the_call(
        self, command: ReviewCommand, plate: Path
    ) -> None:
        result = judge(command, plate, "pass")

        lines = result.out.splitlines()
        assert lines[0] == f"reviewed toolu_1 {plate}: pass"
        assert not any(line.startswith("next:") for line in lines)

    def test_a_redo_says_it_is_a_new_billable_call_that_goes_through_estimate_and_the_guard(
        self, command: ReviewCommand, plate: Path
    ) -> None:
        result = judge(command, plate, "redo", "--reason", FLOATING)

        lines = result.out.splitlines()
        assert lines[0] == f"reviewed toolu_1 {plate}: redo ({FLOATING})"
        assert lines[1] == (
            "next: a redo is a new billable call; price it with `falkit estimate`, tell the user "
            "what it costs, and send it only through the guard"
        )

    def test_it_ends_with_what_the_guard_allows_now(
        self, command: ReviewCommand, plate: Path
    ) -> None:
        result = judge(command, plate, "pass")

        assert result.out.splitlines()[-1].startswith(
            "guard: billable calls go on; up to $49.00 can still be reserved"
        )

    def test_a_second_verdict_replaces_the_first_and_says_so(
        self, command: ReviewCommand, ledger: Ledger, plate: Path
    ) -> None:
        judge(command, plate, "pass")

        result = judge(command, plate, "redo", "--reason", FLOATING)

        assert result.out.splitlines()[1] == "it replaces the earlier verdict: pass"
        assert len(rows_of_kind(ledger, "reviewed")) == 2
        entry = ledger.snapshot().entries["toolu_1"]
        assert entry.reviews == (Review(digest(PICTURE), "redo", FLOATING),)

    def test_the_decision_is_logged(
        self, command: ReviewCommand, plate: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, logger="falkit.review_cli"):
            judge(command, plate, "redo", "--reason", FLOATING)

        assert f"toolu_1: {plate} judged redo, it was not judged" in caplog.text

    def test_a_replaced_verdict_is_logged_with_the_one_it_replaced(
        self, command: ReviewCommand, plate: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        judge(command, plate, "pass")

        with caplog.at_level(logging.INFO, logger="falkit.review_cli"):
            judge(command, plate, "redo", "--reason", FLOATING)

        assert f"toolu_1: {plate} judged redo, it was pass" in caplog.text


class TestHowTheFileIsFound:
    @pytest.mark.usefixtures("filed")
    def test_the_bytes_decide_so_a_copy_in_another_folder_gets_the_verdict(
        self, command: ReviewCommand, ledger: Ledger, plate: Path, make_file: MakeFile
    ) -> None:
        copy = make_file("elsewhere/copy.png", PICTURE)

        result = judge(command, copy, "pass")

        assert result.status == EXIT_OK
        assert result.out.splitlines()[0] == f"reviewed toolu_1 {plate}: pass"
        assert ledger.snapshot().entries["toolu_1"].review_of(digest(PICTURE)) is not None

    def test_only_the_file_with_the_given_bytes_gets_the_verdict(
        self, command: ReviewCommand, ledger: Ledger, make_file: MakeFile, put_rows: PutRows
    ) -> None:
        first, second = make_file("g/a.png", PICTURE), make_file("g/b.png", OTHER_PICTURE)
        put_rows(budget_row(50.0), *fetched_rows(first, second))

        judge(command, second, "redo", "--reason", "a wheel floats")

        entry = ledger.snapshot().entries["toolu_1"]
        assert entry.review_of(digest(PICTURE)) is None
        assert entry.review_of(digest(OTHER_PICTURE)) == Review(
            digest(OTHER_PICTURE), "redo", "a wheel floats"
        )

    def test_a_file_that_changed_after_the_fetch_is_not_the_file_that_was_fetched(
        self, command: ReviewCommand, ledger: Ledger, plate: Path, filed: None
    ) -> None:
        plate.write_bytes(OTHER_PICTURE)
        before = file_bytes(ledger)

        result = judge(command, plate, "pass")

        assert result.status == EXIT_REFUSED
        assert result.out == ""
        assert result.err == (
            f"falkit: {plate} is not a file that toolu_1 fetched: its sha256 begins "
            f"{digest(OTHER_PICTURE)[:12]}, and the call holds {plate} "
            f"(sha256 {digest(PICTURE)[:12]}). A file that was cropped or converted is a new "
            "file, so the verdict goes to the one that was fetched\n"
        )
        assert file_bytes(ledger) == before

    def test_an_empty_file_is_no_fetched_file(
        self, command: ReviewCommand, ledger: Ledger, make_file: MakeFile, filed: None
    ) -> None:
        empty = make_file("generated/empty.png", b"")
        before = file_bytes(ledger)

        result = judge(command, empty, "pass")

        assert result.status == EXIT_REFUSED
        assert "is not a file that toolu_1 fetched" in result.err
        assert file_bytes(ledger) == before

    def test_a_call_that_fetched_nothing_yet_is_sent_to_fetch(
        self, command: ReviewCommand, ledger: Ledger, plate: Path, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), reserved("toolu_1", 100.0))
        before = file_bytes(ledger)

        result = judge(command, plate, "pass")

        assert result.status == EXIT_REFUSED
        assert result.err == (
            "falkit: toolu_1 has no recorded file yet (it is reserved): "
            "run `falkit fetch toolu_1 --out DIR` first\n"
        )
        assert file_bytes(ledger) == before

    def test_the_hash_of_a_file_without_one_is_left_out_of_the_listing(
        self, command: ReviewCommand, plate: Path, put_rows: PutRows
    ) -> None:
        bare = event("fetched", 102.0, tool_use_id="toolu_1", files=[{"path": "/srv/out/a.png"}])
        put_rows(budget_row(50.0), reserved("toolu_1", 100.0), bare)

        result = judge(command, plate, "pass")

        assert result.err.endswith(
            "and the call holds /srv/out/a.png. A file that was cropped or converted is a new "
            "file, so the verdict goes to the one that was fetched\n"
        )


@pytest.mark.usefixtures("filed")
class TestHowTheCallIsNamed:
    def test_a_request_id_names_the_call_and_the_row_carries_its_tool_use_id(
        self, command: ReviewCommand, ledger: Ledger, plate: Path
    ) -> None:
        result = judge(command, plate, "pass", call="req-toolu_1")

        assert result.status == EXIT_OK
        assert rows_of_kind(ledger, "reviewed")[0].text("tool_use_id") == "toolu_1"

    def test_the_blanks_around_an_id_do_not_matter(
        self, command: ReviewCommand, plate: Path
    ) -> None:
        assert judge(command, plate, "pass", call="  toolu_1 ").status == EXIT_OK

    @pytest.mark.parametrize("call", ["toolu_9", "req-nothing", "TOOLU_1"])
    def test_an_unknown_call_is_refused_and_nothing_is_written(
        self, command: ReviewCommand, ledger: Ledger, plate: Path, call: str
    ) -> None:
        before = file_bytes(ledger)

        result = judge(command, plate, "pass", call=call)

        assert result.status == EXIT_REFUSED
        assert result.err == f"falkit: the ledger has no call with the id '{call}'\n"
        assert file_bytes(ledger) == before

    def test_only_the_named_call_gets_the_verdict(
        self, command: ReviewCommand, ledger: Ledger, plate: Path, put_rows: PutRows
    ) -> None:
        put_rows(*fetched_rows(plate, tool_use_id="toolu_2"))

        judge(command, plate, "redo", "--reason", FLOATING, call="toolu_2")

        entries = ledger.snapshot().entries
        assert entries["toolu_1"].reviews == ()
        assert entries["toolu_2"].reviews != ()


class TestACallFoundByTheBytesOfItsFile:
    @pytest.mark.usefixtures("filed")
    def test_with_no_call_named_the_call_that_fetched_the_bytes_gets_the_verdict(
        self, command: ReviewCommand, ledger: Ledger, plate: Path
    ) -> None:
        result = unnamed(command, plate, "pass")

        assert result.status == EXIT_OK
        assert result.out.splitlines()[0] == f"reviewed toolu_1 {plate}: pass"
        assert ledger.snapshot().entries["toolu_1"].review_of(digest(PICTURE)) is not None

    @pytest.mark.usefixtures("filed")
    def test_a_copy_in_another_folder_finds_the_call_by_its_bytes(
        self, command: ReviewCommand, plate: Path, make_file: MakeFile
    ) -> None:
        copy = make_file("elsewhere/copy.png", PICTURE)

        result = unnamed(command, copy, "redo", "--reason", FLOATING)

        assert result.out.splitlines()[0] == f"reviewed toolu_1 {plate}: redo ({FLOATING})"

    @pytest.mark.usefixtures("filed")
    def test_a_call_the_journal_never_saw_gets_its_verdict_there_too(
        self, journaled: ReviewCommand, journal: Journal, plate: Path
    ) -> None:
        assert unnamed(journaled, plate, "pass", "--by", "user").status == EXIT_OK

        [row] = verdicts(journal)
        assert (row.head.call, row.text("by"), row.text("file_sha256")) == (
            "toolu_1",
            "user",
            digest(PICTURE),
        )

    def test_the_call_that_holds_the_bytes_is_the_one_among_several(
        self,
        journaled: ReviewCommand,
        ledger: Ledger,
        journal: Journal,
        make_file: MakeFile,
        put_rows: PutRows,
    ) -> None:
        first, second = make_file("g/a.png", PICTURE), make_file("g/b.png", OTHER_PICTURE)
        put_rows(
            budget_row(50.0), *fetched_rows(first), *fetched_rows(second, tool_use_id="toolu_2")
        )

        unnamed(journaled, second, "pass")

        entries = ledger.snapshot().entries
        assert (entries["toolu_1"].reviews, len(entries["toolu_2"].reviews)) == ((), 1)
        assert [row.head.call for row in verdicts(journal)] == ["toolu_2"]

    @pytest.mark.usefixtures("filed")
    def test_bytes_no_call_fetched_are_refused_and_nothing_is_written(
        self, command: ReviewCommand, ledger: Ledger, make_file: MakeFile
    ) -> None:
        other = make_file("elsewhere/other.png", OTHER_PICTURE)
        before = file_bytes(ledger)

        result = unnamed(command, other, "pass")

        assert result.status == EXIT_REFUSED
        assert result.err == (
            f"falkit: no call in the ledger fetched {other}: its sha256 begins "
            f"{digest(OTHER_PICTURE)[:12]}. A file that was cropped or converted is a new file, "
            "so the verdict goes to the one that was fetched\n"
        )
        assert file_bytes(ledger) == before

    @pytest.mark.usefixtures("filed")
    def test_bytes_two_calls_fetched_ask_which_call_is_meant(
        self, command: ReviewCommand, ledger: Ledger, plate: Path, put_rows: PutRows
    ) -> None:
        put_rows(*fetched_rows(plate, tool_use_id="toolu_2"))
        before = file_bytes(ledger)

        result = unnamed(command, plate, "pass")

        assert result.status == EXIT_REFUSED
        assert result.err == (
            f"falkit: 2 calls fetched {plate} (toolu_1, toolu_2): name the one the verdict is for\n"
        )
        assert file_bytes(ledger) == before

    @pytest.mark.usefixtures("filed")
    def test_the_finding_rules_hold_for_a_call_found_by_its_bytes(
        self, journaled: ReviewCommand, plate: Path, flag: Flag
    ) -> None:
        flag(SUPPORT)

        result = unnamed(journaled, plate, "pass", "--reason", "fine")

        assert result.status == EXIT_REFUSED
        assert "only the user clears a blocker" in result.err

    def test_the_lookup_is_logged(
        self,
        command: ReviewCommand,
        plate: Path,
        filed: None,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        with caplog.at_level(logging.INFO, logger="falkit.review_cli"):
            unnamed(command, plate, "pass")

        assert f"toolu_1: found by the sha256 of {plate}" in caplog.text


class TestWhatIsRefusedBeforeTheLedgerIsOpened:
    def test_a_redo_without_a_reason_is_refused_with_what_to_do(
        self, counted: CountedLedger, plate: Path, filed: None
    ) -> None:
        result = judge(ReviewCommand(counted), plate, "redo")

        assert result.status == EXIT_USAGE
        assert result.err == "falkit: a redo needs a reason: say what is wrong with the picture\n"
        assert counted.opened == 0

    def test_a_file_that_is_not_there_is_refused_by_name(
        self, counted: CountedLedger, tmp_path: Path, filed: None
    ) -> None:
        missing = tmp_path / "generated" / "gone.png"

        result = judge(ReviewCommand(counted), missing, "pass")

        assert result.status == EXIT_USAGE
        assert result.err == f"falkit: there is no file at {missing}\n"
        assert counted.opened == 0

    def test_a_folder_is_not_a_file(self, counted: CountedLedger, plate: Path, filed: None) -> None:
        result = judge(ReviewCommand(counted), plate.parent, "pass")

        assert result.status == EXIT_USAGE
        assert result.err == f"falkit: {plate.parent} is not a file\n"
        assert counted.opened == 0

    def test_a_file_that_cannot_be_read_says_why(
        self,
        counted: CountedLedger,
        plate: Path,
        filed: None,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        def deny(path: Path) -> tuple[str, int]:
            raise PermissionError(13, "Permission denied")

        monkeypatch.setattr(review_cli, "sha256_of", deny)

        result = judge(ReviewCommand(counted), plate, "pass")

        assert result.status == EXIT_USAGE
        assert result.err == f"falkit: cannot read {plate}: Permission denied\n"
        assert counted.opened == 0

    def test_the_file_is_read_once_and_before_the_ledger_is_opened(
        self, ledger: Ledger, plate: Path, filed: None
    ) -> None:
        diary: list[str] = []

        def read(path: Path) -> str:
            diary.append("file")
            return digest(PICTURE)

        def open_ledger() -> Ledger:
            diary.append("ledger")
            return ledger

        judge(ReviewCommand(open_ledger, read), plate, "pass")

        assert diary == ["file", "ledger"]


class TestADamagedLedger:
    def test_a_damaged_line_stops_the_verdict_and_the_file_is_left_alone(
        self, command: ReviewCommand, ledger: Ledger, plate: Path, put_raw: PutRaw, filed: None
    ) -> None:
        put_raw(GARBAGE)
        before = file_bytes(ledger)

        result = judge(command, plate, "pass")

        assert result.status == EXIT_REFUSED
        assert "damaged line(s)" in result.err
        assert "nothing was written" in result.err
        assert file_bytes(ledger) == before

    def test_a_cut_off_last_row_does_not_stop_it(
        self, command: ReviewCommand, ledger: Ledger, plate: Path, put_raw: PutRaw, filed: None
    ) -> None:
        put_raw(CUT_OFF)

        result = judge(command, plate, "pass")

        assert result.status == EXIT_OK
        assert ledger.snapshot().entries["toolu_1"].reviews != ()


@pytest.mark.usefixtures("filed")
class TestWhatIsKeptAndShown:
    def test_a_key_in_the_reason_reaches_neither_the_ledger_nor_the_screen(
        self, command: ReviewCommand, ledger: Ledger, plate: Path
    ) -> None:
        result = judge(command, plate, "redo", "--reason", f"key {SECRET} on the sign")

        shown = everything_shown(ledger, result)
        assert "abcdef0123456789" not in shown
        assert "key ***" in shown

    def test_the_query_of_an_address_in_the_reason_is_not_stored(
        self, command: ReviewCommand, ledger: Ledger, plate: Path
    ) -> None:
        judge(command, plate, "redo", "--reason", "see https://fal.media/f/a.png?sig=TOPSECRET99")

        assert "TOPSECRET99" not in file_bytes(ledger).decode()

    def test_a_reason_in_two_lines_is_kept_as_one(
        self, command: ReviewCommand, ledger: Ledger, plate: Path
    ) -> None:
        judge(command, plate, "redo", "--reason", "the left hand\nhas six fingers")

        entry = ledger.snapshot().entries["toolu_1"]
        review = entry.review_of(digest(PICTURE))
        assert review is not None
        assert review.reason == "the left hand has six fingers"

    def test_a_reason_that_is_not_ascii_comes_back_as_it_was_written(
        self, command: ReviewCommand, ledger: Ledger, plate: Path
    ) -> None:
        judge(command, plate, "redo", "--reason", "дым и ключ")

        entry = ledger.snapshot().entries["toolu_1"]
        review = entry.review_of(digest(PICTURE))
        assert review is not None
        assert review.reason == "дым и ключ"


class TestOnTheCommandLine:
    def test_main_runs_it_and_returns_its_status(
        self,
        command: ReviewCommand,
        plate: Path,
        filed: None,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        argv = ["review", "toolu_1", "--file", str(plate), "--verdict", "pass"]

        status = main(argv, commands=(command,))

        assert status == EXIT_OK
        assert capsys.readouterr().out.startswith("reviewed toolu_1 ")

    def test_the_call_may_be_left_out_of_the_line(
        self,
        command: ReviewCommand,
        plate: Path,
        filed: None,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        status = main(["review", "--file", str(plate), "--verdict", "pass"], commands=(command,))

        assert status == EXIT_OK
        assert capsys.readouterr().out.startswith("reviewed toolu_1 ")

    @pytest.mark.parametrize(
        ("argv", "complaint"),
        [
            (["review"], "the following arguments are required"),
            (["review", "toolu_1", "--verdict", "pass"], "--file"),
            (["review", "toolu_1", "--file", "a.png"], "--verdict"),
            (["review", "toolu_1", "--file", "a.png", "--verdict", "maybe"], "invalid choice"),
            (["review", "toolu_1", "--file", "a.png", "--verdict", "PASS"], "invalid choice"),
            (["review", " ", "--file", "a.png", "--verdict", "pass"], "the call id needs a name"),
            (
                ["review", "toolu_1", "--file", "a.png", "--verdict", "redo", "--reason", " "],
                "the text needs words",
            ),
            (
                ["review", "toolu_1", "--file", "a.png", "--verdict", "pass", "extra"],
                "unrecognized",
            ),
            (
                ["review", "toolu_1", "--file", "a.png", "--verdict", "pass", "--by", "judge"],
                "invalid choice",
            ),
        ],
        ids=[
            "nothing",
            "no file",
            "no verdict",
            "a word that is no verdict",
            "the wrong case",
            "blank id",
            "blank reason",
            "stray word",
            "the judge, who signs through `falkit judge` only",
        ],
    )
    def test_a_line_that_does_not_fit_is_refused_by_the_parser(
        self,
        command: ReviewCommand,
        argv: list[str],
        complaint: str,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        with pytest.raises(SystemExit) as stopped:
            main(argv, commands=(command,))

        assert stopped.value.code == EXIT_USAGE
        assert complaint in capsys.readouterr().err

    def test_a_refused_line_writes_nothing(
        self, command: ReviewCommand, ledger: Ledger, plate: Path, filed: None
    ) -> None:
        before = file_bytes(ledger)

        with pytest.raises(SystemExit):
            main(
                ["review", "toolu_1", "--file", str(plate), "--verdict", "fail"],
                commands=(command,),
            )

        assert file_bytes(ledger) == before


@pytest.mark.usefixtures("filed")
class TestWhoSettlesAFinding:
    def test_the_agent_cannot_pass_a_blocker_and_nothing_is_written(
        self, journaled: ReviewCommand, ledger: Ledger, journal: Journal, plate: Path, flag: Flag
    ) -> None:
        flag(SUPPORT)

        result = judge(journaled, plate, "pass", "--reason", "it looks fine")

        assert result.status == EXIT_REFUSED
        assert "only the user clears a blocker, and plate.png has support" in result.err
        assert (rows_of_kind(ledger, "reviewed"), verdicts(journal)) == ([], [])

    def test_the_user_clears_a_blocker(
        self, journaled: ReviewCommand, journal: Journal, plate: Path, flag: Flag
    ) -> None:
        flag(SUPPORT)

        result = judge(journaled, plate, "pass", "--by", "user")

        assert result.status == EXIT_OK
        assert decided(plate, journal) == {"support": ("best_possible", "user")}

    def test_the_agent_passes_the_other_findings_by_code(
        self, journaled: ReviewCommand, journal: Journal, plate: Path, flag: Flag
    ) -> None:
        flag(SUPPORT, SIGN)

        result = judge(journaled, plate, "pass", "--code", "sign", "--reason", "read as a mirror")

        assert result.status == EXIT_OK
        assert decided(plate, journal) == {
            "support": ("open", "none"),
            "sign": ("best_possible", "agent"),
        }
        assert verdicts(journal)[0].fields["codes"] == ["sign"]

    def test_a_pass_by_the_agent_that_closes_a_finding_needs_a_reason(
        self, journaled: ReviewCommand, journal: Journal, plate: Path, flag: Flag
    ) -> None:
        flag(SIGN)

        result = judge(journaled, plate, "pass")

        assert result.status == EXIT_REFUSED
        assert "closes sign of plate.png, so it needs `--reason`" in result.err
        assert decided(plate, journal) == {"sign": ("open", "none")}

    def test_a_pass_by_the_agent_with_its_reason_closes_the_finding_and_says_so(
        self, journaled: ReviewCommand, journal: Journal, plate: Path, flag: Flag
    ) -> None:
        flag(SIGN)

        result = judge(journaled, plate, "pass", "--reason", "read as a mirror")

        assert "findings now best_possible: sign" in result.out.splitlines()
        assert decided(plate, journal) == {"sign": ("best_possible", "agent")}

    def test_a_pass_of_a_file_the_judge_found_nothing_on_needs_no_reason(
        self, journaled: ReviewCommand, plate: Path, flag: Flag
    ) -> None:
        flag()

        result = judge(journaled, plate, "pass")

        assert (result.status, result.err) == (EXIT_OK, "")
        assert not any(line.startswith("findings now") for line in result.out.splitlines())

    def test_a_pass_needs_no_reason_for_findings_the_user_closed_already(
        self, journaled: ReviewCommand, journal: Journal, plate: Path, flag: Flag
    ) -> None:
        flag(SUPPORT)
        judge(journaled, plate, "pass", "--by", "user")

        result = judge(journaled, plate, "pass")

        assert result.status == EXIT_OK
        assert decided(plate, journal) == {"support": ("best_possible", "user")}

    def test_the_agent_cannot_pass_what_the_user_sent_back(
        self, journaled: ReviewCommand, plate: Path, flag: Flag
    ) -> None:
        flag(SIGN)
        judge(journaled, plate, "redo", "--by", "user", "--reason", FLOATING)

        result = judge(journaled, plate, "pass", "--reason", "it reads well")

        assert result.status == EXIT_REFUSED
        assert "the user sent back sign of plate.png, so only the user passes it" in result.err

    def test_a_fault_the_user_raised_without_the_judge_holds_against_the_agent_too(
        self, journaled: ReviewCommand, plate: Path
    ) -> None:
        judge(journaled, plate, "redo", "--by", "user", "--reason", FLOATING, "--tag", "lips")

        result = judge(journaled, plate, "pass", "--reason", "the lips are fine")

        assert result.status == EXIT_REFUSED
        assert "the user sent back lips of plate.png" in result.err

    def test_the_agent_may_send_back_a_blocker(
        self, journaled: ReviewCommand, journal: Journal, plate: Path, flag: Flag
    ) -> None:
        flag(SUPPORT)

        result = judge(journaled, plate, "redo", "--reason", FLOATING)

        assert "findings now will_fix: support" in result.out.splitlines()
        assert decided(plate, journal) == {"support": ("will_fix", "agent")}

    def test_a_code_a_pass_names_must_be_a_finding_of_the_file(
        self, journaled: ReviewCommand, ledger: Ledger, plate: Path, flag: Flag
    ) -> None:
        flag(SIGN)

        result = judge(journaled, plate, "pass", "--by", "user", "--code", "hands")

        assert result.status == EXIT_REFUSED
        assert "--code hands names no finding of plate.png; its findings are sign" in result.err
        assert rows_of_kind(ledger, "reviewed") == []

    def test_a_redo_may_name_a_fault_the_judge_did_not_find(
        self, journaled: ReviewCommand, journal: Journal, plate: Path, flag: Flag
    ) -> None:
        flag(SIGN)

        result = judge(journaled, plate, "redo", "--reason", "six fingers", "--code", "hands")

        assert "findings now will_fix: hands" in result.out.splitlines()
        assert decided(plate, journal) == {
            "hands": ("will_fix", "agent"),
            "sign": ("open", "none"),
        }

    def test_a_scale_tag_is_taken_as_the_judge_prints_it_spaces_included(
        self, journaled: ReviewCommand, journal: Journal, plate: Path, flag: Flag
    ) -> None:
        tag = "scale:Tall glass/The singer"
        flag(Fault(tag))

        result = judge(journaled, plate, "pass", "--by", "user", "--code", tag)

        assert result.status == 0
        assert decided(plate, journal)[tag] == ("best_possible", "user")

    def test_the_disposition_and_the_codes_go_to_the_journal_row(
        self, journaled: ReviewCommand, journal: Journal, plate: Path, flag: Flag
    ) -> None:
        flag(SUPPORT, SIGN)

        args = ("--by", "user", "--disposition", "creative_intent", "--code", "sign")
        judge(journaled, plate, "pass", *args, "--code", "sign")

        [row] = verdicts(journal)
        assert (row.fields["disposition"], row.fields["codes"]) == ("creative_intent", ["sign"])
        assert decided(plate, journal)["sign"] == ("creative_intent", "user")

    def test_a_verdict_without_the_new_options_writes_the_row_as_before(
        self, journaled: ReviewCommand, journal: Journal, plate: Path
    ) -> None:
        judge(journaled, plate, "pass")

        [row] = verdicts(journal)
        assert {"disposition", "codes"}.isdisjoint(row.fields)

    def test_a_copy_elsewhere_reads_the_records_beside_the_fetched_file(
        self, journaled: ReviewCommand, plate: Path, flag: Flag, make_file: MakeFile
    ) -> None:
        flag(SUPPORT)
        copy = make_file("elsewhere/copy.png", PICTURE)

        result = judge(journaled, copy, "pass", "--reason", "it looks fine")

        assert result.status == EXIT_REFUSED
        assert "has support" in result.err

    def test_the_agent_may_pass_what_it_sent_back_itself(
        self, journaled: ReviewCommand, journal: Journal, plate: Path, flag: Flag
    ) -> None:
        flag(SIGN)
        judge(journaled, plate, "redo", "--reason", FLOATING)

        result = judge(journaled, plate, "pass", "--reason", "read as a mirror after all")

        assert result.status == EXIT_OK
        assert decided(plate, journal) == {"sign": ("best_possible", "agent")}

    @pytest.mark.parametrize("superseded", [None, 1], ids=["current", "superseded"])
    def test_a_moved_file_reads_the_records_beside_it(
        self,
        journaled: ReviewCommand,
        plate: Path,
        make_file: MakeFile,
        superseded: int | None,
    ) -> None:
        moved = make_file("moved/plate.png", PICTURE)
        lay(moved, record_of("flag", SUPPORT, sha256=digest(PICTURE)), superseded=superseded)

        result = judge(journaled, moved, "pass", "--reason", "it looks fine")

        assert result.status == EXIT_REFUSED
        assert "has support" in result.err

    def test_the_blanks_around_a_code_do_not_matter(
        self, journaled: ReviewCommand, journal: Journal, plate: Path, flag: Flag
    ) -> None:
        flag(SIGN)

        judge(journaled, plate, "pass", "--by", "user", "--code", " sign ")

        assert verdicts(journal)[0].fields["codes"] == ["sign"]

    def test_a_journal_that_cannot_be_read_leaves_every_finding_undecided(
        self, ledger: Ledger, plate: Path, flag: Flag
    ) -> None:
        flag(SIGN)

        def closed() -> Journal:
            raise OSError("the data folder is read-only")

        result = judge(ReviewCommand(lambda: ledger, journal=closed), plate, "pass")

        assert result.status == EXIT_REFUSED
        assert result.err.splitlines()[1] == (
            "falkit: note: the journal cannot be read, so no decision on a finding counts: "
            "the data folder is read-only"
        )

    def test_a_record_for_other_bytes_is_named_and_counts_for_nothing(
        self, journaled: ReviewCommand, plate: Path, flag: Flag
    ) -> None:
        flag(SUPPORT, sha256=OTHER_SHA)

        result = judge(journaled, plate, "pass")

        assert result.status == EXIT_OK
        assert result.err == (
            "falkit: note: plate.png.judge.json is left out: it was made for other bytes than "
            "the file holds\n"
        )

    @pytest.mark.parametrize("code", ["", " ", "two words"])
    def test_a_code_is_one_word(self, journaled: ReviewCommand, plate: Path, code: str) -> None:
        with pytest.raises(SystemExit):
            main(
                ["review", "toolu_1", "--file", str(plate), "--verdict", "pass", "--code", code],
                commands=(journaled,),
            )

    def test_a_disposition_that_does_not_fit_the_verdict_is_refused_before_the_ledger_is_opened(
        self, counted: CountedLedger, plate: Path
    ) -> None:
        result = judge(ReviewCommand(counted), plate, "pass", "--disposition", "will_fix")

        assert result.status == EXIT_USAGE
        assert "a pass verdict takes the disposition best_possible or creative_intent" in result.err
        assert counted.opened == 0


class TestFileVerdict:
    def test_it_holds_what_was_asked(self, plate: Path) -> None:
        asked = FileVerdict("toolu_1", plate, "redo", FLOATING)

        assert (asked.call, asked.file, asked.verdict, asked.reason) == (
            "toolu_1",
            plate,
            "redo",
            FLOATING,
        )

    def test_a_redo_without_a_reason_cannot_be_made(self, plate: Path) -> None:
        with pytest.raises(ValueError, match="a redo needs a reason"):
            FileVerdict("toolu_1", plate, "redo")

    def test_no_call_means_the_call_is_found_by_the_file(self, plate: Path) -> None:
        assert FileVerdict(None, plate, "pass").call is None

    @pytest.mark.parametrize("call", ["", "  ", 7])
    def test_a_call_named_is_an_id(self, plate: Path, call: object) -> None:
        with pytest.raises(ValueError, match="call must be an id, or None to find it by the file"):
            FileVerdict(call, plate, "pass")  # type: ignore[arg-type]

    @pytest.mark.parametrize("verdict", ["", "fail", "Pass"])
    def test_a_verdict_other_than_pass_or_redo_cannot_be_made(
        self, plate: Path, verdict: str
    ) -> None:
        with pytest.raises(ValueError, match="verdict must be one of pass, redo"):
            FileVerdict("toolu_1", plate, verdict)

    def test_only_the_agent_or_the_user_gives_a_verdict(self, plate: Path) -> None:
        with pytest.raises(ValueError, match="by must be one of agent, user, got 'judge'"):
            FileVerdict("toolu_1", plate, "pass", by="judge")

    @pytest.mark.parametrize(
        ("verdict", "disposition"), [("pass", "will_fix"), ("redo", "best_possible")]
    )
    def test_a_disposition_must_fit_the_verdict(
        self, plate: Path, verdict: str, disposition: str
    ) -> None:
        with pytest.raises(ValueError, match=f"a {verdict} verdict takes the disposition"):
            FileVerdict("toolu_1", plate, verdict, "x", disposition=disposition)

    def test_a_code_is_not_blank(self, plate: Path) -> None:
        with pytest.raises(ValueError, match="a code must be a non-empty text"):
            FileVerdict("toolu_1", plate, "pass", codes=("sign", " "))

    @pytest.mark.parametrize(
        ("verdict", "disposition", "settles"),
        [
            ("pass", None, "best_possible"),
            ("pass", "creative_intent", "creative_intent"),
            ("redo", None, "will_fix"),
        ],
    )
    def test_what_it_makes_of_its_findings(
        self, plate: Path, verdict: str, disposition: str | None, settles: str
    ) -> None:
        asked = FileVerdict("toolu_1", plate, verdict, "x", disposition=disposition)

        assert asked.settles == settles


TAKE = b"three seconds of a harbour at dawn"


@pytest.fixture
def shot(make_file: MakeFile, put_rows: PutRows) -> Path:
    """A fetched take of 3 s, with the length its probe measured in the ledger."""
    file = make_file("generated/shot.mp4", TAKE)
    record = {"path": str(file), "name": file.name, "bytes": len(TAKE), "sha256": digest(TAKE)}
    probe = {"duration_s": 3.0, "frames": 72, "fps": 24.0, "width": 1280, "height": 720}
    put_rows(
        budget_row(50.0),
        reserved("toolu_1", 100.0, usd_reserved=2.0),
        event("pending", 101.0, tool_use_id="toolu_1", request_id="req-toolu_1"),
        event("fetched", 102.0, tool_use_id="toolu_1", files=[record | {"probe": probe}]),
        event("verified", 103.0, tool_use_id="toolu_1", usd_charged=1.0),
    )
    return file


def keep(command: ReviewCommand, file: Path, *spans: str, by: str = "user") -> Result:
    uses = [word for span in spans for word in ("--use", span)]
    return judge(command, file, "pass", "--by", by, *uses)


class TestTheStretchTheUserKeeps:
    def test_it_goes_into_the_verdict_row_and_is_said(
        self, journaled: ReviewCommand, journal: Journal, shot: Path
    ) -> None:
        result = keep(journaled, shot, "2-3")

        assert result.status == EXIT_OK, result.err
        assert "usable as the user chose: 2 s to 3 s" in result.out
        [row] = verdicts(journal)
        assert row.fields["usable"] == [{"from_s": 2.0, "to_s": 3.0}]
        assert user_spans(journal.read().rows, digest(TAKE)) == (UsableSpan(2.0, 3.0, "user"),)

    def test_several_stretches_are_kept_as_given(
        self, journaled: ReviewCommand, journal: Journal, shot: Path
    ) -> None:
        assert keep(journaled, shot, "2-3", "0-0.5").status == EXIT_OK

        [row] = verdicts(journal)
        assert row.fields["usable"] == [
            {"from_s": 2.0, "to_s": 3.0},
            {"from_s": 0.0, "to_s": 0.5},
        ]

    def test_a_verdict_without_it_writes_no_stretch(
        self, journaled: ReviewCommand, journal: Journal, shot: Path
    ) -> None:
        judge(journaled, shot, "pass", "--by", "user")

        assert "usable" not in verdicts(journal)[0].fields

    def test_it_is_only_given_with_a_pass(self, counted: CountedLedger, shot: Path) -> None:
        more = ("redo", "--reason", "the boat sinks", "--by", "user")

        result = judge(ReviewCommand(counted), shot, *more, "--use", "2-3")

        assert result.status == EXIT_USAGE
        assert "give it with --verdict pass" in result.err
        assert counted.opened == 0

    def test_the_agents_stretch_is_exported_as_its_own(
        self, journaled: ReviewCommand, journal: Journal, shot: Path
    ) -> None:
        result = keep(journaled, shot, "1-2.5", by="agent")

        assert result.status == EXIT_OK, result.err
        assert "usable as the agent chose" in result.out
        assert verdicts(journal)[0].fields["usable_source"] == "agent"
        assert user_spans(journal.read().rows, digest(TAKE)) is None
        assert chosen_spans(journal.read().rows, digest(TAKE)) == (UsableSpan(1.0, 2.5, "agent"),)

    def test_the_users_stretch_wins_over_the_agents(
        self, journaled: ReviewCommand, journal: Journal, shot: Path
    ) -> None:
        keep(journaled, shot, "2-3")
        keep(journaled, shot, "1-2.5", by="agent")

        assert chosen_spans(journal.read().rows, digest(TAKE)) == (UsableSpan(2.0, 3.0, "user"),)

    @pytest.mark.parametrize(
        ("spans", "complaint"),
        [
            (("2-3.5",), "2-3.5 runs past the end of shot.mp4, at 3 s"),
            (("0-1", "0.5-2"), "the stretches 0-1 and 0.5-2 overlap: give them as one"),
        ],
        ids=["past the end", "overlapping"],
    )
    def test_a_stretch_outside_the_take_is_refused_and_nothing_is_written(
        self,
        journaled: ReviewCommand,
        journal: Journal,
        ledger: Ledger,
        shot: Path,
        spans: tuple[str, ...],
        complaint: str,
    ) -> None:
        before = file_bytes(ledger)

        result = keep(journaled, shot, *spans)

        assert result.status == EXIT_REFUSED
        assert complaint in result.err
        assert (file_bytes(ledger), verdicts(journal)) == (before, [])

    def test_a_file_the_ledger_holds_no_length_for_has_no_stretch(
        self, command: ReviewCommand, plate: Path, filed: None
    ) -> None:
        result = keep(command, plate, "0-1")

        assert result.status == EXIT_REFUSED
        assert "the ledger holds no length for plate.png" in result.err

    @pytest.mark.parametrize("span", ["3-2", "two-three", "2"])
    def test_a_stretch_that_is_no_from_to_is_refused_by_the_parser(
        self, command: ReviewCommand, span: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        argv = ["review", "--file", "a.mp4", "--verdict", "pass", "--by", "user", "--use", span]

        with pytest.raises(SystemExit) as stopped:
            main(argv, commands=(command,))

        assert stopped.value.code == EXIT_USAGE
        assert "--use" in capsys.readouterr().err


def measured(shot: Path, start: float, end: float) -> None:
    """The window `falkit measure window` found, kept beside the take."""
    window = {"window": {"from_s": start, "to_s": end}}
    record_metrics(shot, digest(TAKE), {"window": window}, [Method("falkit-window", "start-1")])


class TestTheTrimIsTheDefault:
    def test_a_users_pass_keeps_the_measured_window_and_says_so(
        self, journaled: ReviewCommand, journal: Journal, shot: Path
    ) -> None:
        measured(shot, 0.0, 0.9)

        result = judge(journaled, shot, "pass", "--by", "user")

        assert result.status == EXIT_OK, result.err
        assert "usable the window the measure found" in result.out
        assert "0 s to 0.9 s" in result.out
        [row] = verdicts(journal)
        assert row.fields["usable"] == [{"from_s": 0.0, "to_s": 0.9}]
        assert user_spans(journal.read().rows, digest(TAKE)) == (UsableSpan(0.0, 0.9, "measure"),)

    def test_a_stretch_the_user_gives_wins(
        self, journaled: ReviewCommand, journal: Journal, shot: Path
    ) -> None:
        measured(shot, 0.0, 0.9)

        assert keep(journaled, shot, "1-2").status == EXIT_OK

        assert verdicts(journal)[0].fields["usable"] == [{"from_s": 1.0, "to_s": 2.0}]
        assert "usable_source" not in verdicts(journal)[0].fields

    def test_no_trim_keeps_the_whole_take(
        self, journaled: ReviewCommand, journal: Journal, shot: Path
    ) -> None:
        measured(shot, 0.0, 0.9)

        assert judge(journaled, shot, "pass", "--by", "user", "--no-trim").status == EXIT_OK

        [span] = cast("list[dict[str, float]]", verdicts(journal)[0].fields["usable"])
        assert (span["from_s"], span["to_s"]) == (0.0, 3.0)

    def test_no_trim_leaves_the_export_the_whole_take_kept_not_typed(
        self, journaled: ReviewCommand, journal: Journal, shot: Path
    ) -> None:
        measured(shot, 0.0, 0.9)
        judge(journaled, shot, "pass", "--by", "user", "--no-trim")

        [span] = user_spans(journal.read().rows, digest(TAKE)) or ()

        assert (span.from_s, span.to_s, span.source) == (0.0, 3.0, "kept")

    def test_no_trim_records_the_whole_take_where_no_window_was_measured(
        self, journaled: ReviewCommand, journal: Journal, shot: Path
    ) -> None:
        judge(journaled, shot, "pass", "--by", "user", "--no-trim")

        [span] = user_spans(journal.read().rows, digest(TAKE)) or ()

        assert (span.from_s, span.to_s, span.source) == (0.0, 3.0, "kept")

    def test_a_window_that_is_the_whole_take_trims_nothing(
        self, journaled: ReviewCommand, journal: Journal, shot: Path
    ) -> None:
        measured(shot, 0.0, 2.95)

        judge(journaled, shot, "pass", "--by", "user")

        assert "usable" not in verdicts(journal)[0].fields

    def test_the_agents_pass_never_trims(
        self, journaled: ReviewCommand, journal: Journal, shot: Path
    ) -> None:
        measured(shot, 0.0, 0.9)

        judge(journaled, shot, "pass", "--by", "agent")

        assert "usable" not in verdicts(journal)[0].fields

    def test_a_take_with_no_measured_window_is_passed_whole(
        self, journaled: ReviewCommand, journal: Journal, shot: Path
    ) -> None:
        judge(journaled, shot, "pass", "--by", "user")

        assert "usable" not in verdicts(journal)[0].fields


class TestAStretchTheUserTypedStays:
    def test_a_later_pass_with_no_stretch_keeps_it_over_the_measured_window(
        self, journaled: ReviewCommand, journal: Journal, shot: Path, clock: FakeClock
    ) -> None:
        measured(shot, 0.0, 0.9)
        keep(journaled, shot, "1-2.5")
        clock.now += 10

        result = judge(journaled, shot, "pass", "--by", "user")

        assert result.status == EXIT_OK, result.err
        assert "the stretch you chose, 1 s to 2.5 s, stands" in result.err + result.out
        assert user_spans(journal.read().rows, digest(TAKE)) == (UsableSpan(1.0, 2.5, "user"),)

    def test_a_pass_that_gives_another_stretch_replaces_it(
        self, journaled: ReviewCommand, journal: Journal, shot: Path, clock: FakeClock
    ) -> None:
        keep(journaled, shot, "1-2.5")
        clock.now += 10
        keep(journaled, shot, "0.5-2")

        assert user_spans(journal.read().rows, digest(TAKE)) == (UsableSpan(0.5, 2.0, "user"),)

    def test_no_trim_still_keeps_the_whole_take(
        self, journaled: ReviewCommand, journal: Journal, shot: Path, clock: FakeClock
    ) -> None:
        keep(journaled, shot, "1-2.5")
        clock.now += 10

        judge(journaled, shot, "pass", "--by", "user", "--no-trim")

        [span] = user_spans(journal.read().rows, digest(TAKE)) or ()
        assert (span.from_s, span.to_s, span.source) == (0.0, 3.0, "kept")

    def test_a_window_the_measure_found_is_not_the_users_and_is_not_carried(
        self, journaled: ReviewCommand, journal: Journal, shot: Path, clock: FakeClock
    ) -> None:
        measured(shot, 0.0, 0.9)
        judge(journaled, shot, "pass", "--by", "user")
        clock.now += 10

        judge(journaled, shot, "pass", "--by", "user")

        assert user_spans(journal.read().rows, digest(TAKE)) == (UsableSpan(0.0, 0.9, "measure"),)


class TestDigestOf:
    def test_it_is_the_sha256_of_the_bytes(self, plate: Path) -> None:
        assert digest_of(plate) == digest(PICTURE)

    def test_the_hash_of_an_empty_file_is_the_hash_of_nothing(self, make_file: MakeFile) -> None:
        assert digest_of(make_file("empty.bin", b"")) == hashlib.sha256(b"").hexdigest()

    def test_a_file_with_a_name_that_is_not_ascii_is_read(self, make_file: MakeFile) -> None:
        assert digest_of(make_file("рынок/ночь.png", PICTURE)) == digest(PICTURE)


class TestKeepingAnEarlierPassedTake:
    @pytest.fixture
    def tied(self, journal_rig: JournalRig, shot: Path) -> Path:
        """The journal ties the fetched call and a second to one request, a third to another."""
        for call in ("toolu_1", "toolu_2"):
            journal_rig.outcome(call, plan_id="demo", step_id="s1")
        journal_rig.outcome("toolu_3", plan_id="demo", step_id="s2")
        return shot

    def test_the_user_keeps_a_take_and_the_request_stands_on_it(
        self, journaled: ReviewCommand, ledger: Ledger, tied: Path
    ) -> None:
        result = judge(journaled, tied, "pass", "--by", "user", "--keep")

        assert result.status == EXIT_OK, result.err
        assert "kept: toolu_1 is the take the cut uses for s1" in result.out
        [pick] = ledger.snapshot().picks_of("demo").values()
        assert (pick.take, pick.over, pick.applied, pick.by) == (
            "toolu_1",
            ("toolu_2",),
            True,
            "user",
        )

    @pytest.mark.parametrize("more", [("--by", "agent"), ()], ids=["agent", "no_by"])
    def test_only_the_users_pass_can_keep(
        self, journaled: ReviewCommand, tied: Path, more: tuple[str, ...]
    ) -> None:
        result = judge(journaled, tied, "pass", *more, "--keep")

        assert result.status == EXIT_USAGE

    def test_a_redo_cannot_be_kept(self, journaled: ReviewCommand, tied: Path) -> None:
        result = judge(journaled, tied, "redo", "--by", "user", "--reason", "x", "--keep")

        assert result.status == EXIT_USAGE

    def test_a_call_the_journal_does_not_tie_to_a_request_is_refused(
        self, journaled: ReviewCommand, ledger: Ledger, shot: Path
    ) -> None:
        result = judge(journaled, shot, "pass", "--by", "user", "--keep")

        assert result.status == EXIT_REFUSED
        assert "ties toolu_1 to no request" in result.err
        assert ledger.snapshot().picks_of("demo") == {}
        assert not ledger.snapshot().entries["toolu_1"].reviews

    def test_the_only_take_of_a_request_can_be_kept(
        self, journal_rig: JournalRig, journaled: ReviewCommand, ledger: Ledger, shot: Path
    ) -> None:
        journal_rig.outcome("toolu_1", plan_id="demo", step_id="s1")

        result = judge(journaled, shot, "pass", "--by", "user", "--keep")

        assert result.status == EXIT_OK, result.err
        assert "kept: toolu_1 is the take the cut uses for s1\n" in result.out
        [pick] = ledger.snapshot().picks_of("demo").values()
        assert (pick.take, pick.over, pick.applied, pick.by) == ("toolu_1", (), True, "user")
        assert ledger.snapshot().entries["toolu_1"].reviews


class TestTheGapAPassLeaves:
    @pytest.fixture
    def planned(
        self, ledger: Ledger, journal: Journal, make_file: MakeFile, put_rows: PutRows
    ) -> tuple[ReviewCommand, Path, Path]:
        """A 4 s request whose one take is on disk, and the command that can read the plan."""
        file = make_file("generated/clip-t1.mp4", TAKE)
        call = Call("toolu_1", CLIP, CLIP_A1, file_path=str(file), file_sha256=digest(TAKE))
        put_rows(budget_row(50.0), *rows_of(call))
        plan_file = write_plan(make_file, plan(request()))
        sources = PlanSources(
            models=shipped_models, ledger=lambda: ledger, today=lambda: date(2026, 10, 24)
        )
        command = ReviewCommand(lambda: ledger, journal=lambda: journal, sources=sources)
        return command, file, plan_file

    def test_a_pass_that_keeps_2_2_s_of_a_4_s_shot_lists_what_could_fill_it(
        self, planned: tuple[ReviewCommand, Path, Path]
    ) -> None:
        command, file, plan_file = planned
        measured(file, 0.0, 2.2)

        result = judge(command, file, "pass", "--by", "user", "--plan", str(plan_file))

        assert result.status == EXIT_OK, result.err
        assert "gap in clip: clip-t1.mp4 is kept from 0.00 to 2.20 s" in result.out
        assert (
            "  continue: a new shot of 4 s that opens on the last kept frame (2.20 s" in result.out
        )
        assert result.out.index("  continue:") < result.out.index("  cutback:")
        assert result.out.index("  cutback:") < result.out.index("  take:")
        assert "expected $" in result.out

    def test_an_agents_pass_lists_it_too(self, planned: tuple[ReviewCommand, Path, Path]) -> None:
        command, file, plan_file = planned
        measured(file, 0.0, 2.2)

        result = judge(command, file, "pass", "--plan", str(plan_file))

        assert "gap in clip" in result.out

    def test_a_stretch_the_user_gives_is_the_one_measured_against_the_plan(
        self, planned: tuple[ReviewCommand, Path, Path]
    ) -> None:
        command, file, plan_file = planned
        measured(file, 0.0, 2.2)

        result = judge(
            command, file, "pass", "--by", "user", "--use", "0-4", "--plan", str(plan_file)
        )

        assert "gap in" not in result.out

    def test_a_pass_that_keeps_enough_lists_nothing(
        self, planned: tuple[ReviewCommand, Path, Path]
    ) -> None:
        command, file, plan_file = planned
        measured(file, 0.0, 3.9)

        result = judge(command, file, "pass", "--by", "user", "--plan", str(plan_file))

        assert "gap in" not in result.out

    def test_a_voice_line_longer_than_the_part_kept_makes_the_gap(
        self, planned: tuple[ReviewCommand, Path, Path]
    ) -> None:
        command, file, plan_file = planned
        measured(file, 0.0, 3.9)

        result = judge(
            command,
            file,
            "pass",
            "--by",
            "user",
            "--plan",
            str(plan_file),
            "--voice-over",
            "clip=5",
        )

        assert "the voice line over it runs 5.00 s" in result.out
        assert "1.10 s are missing" in result.out

    def test_a_redo_lists_nothing(self, planned: tuple[ReviewCommand, Path, Path]) -> None:
        command, file, plan_file = planned
        measured(file, 0.0, 2.2)

        result = judge(command, file, "redo", "--reason", "x", "--plan", str(plan_file))

        assert "gap in" not in result.out

    def test_without_the_plan_nothing_is_looked_for(
        self, planned: tuple[ReviewCommand, Path, Path]
    ) -> None:
        command, file, _ = planned
        measured(file, 0.0, 2.2)

        assert "gap in" not in judge(command, file, "pass", "--by", "user").out

    def test_a_call_the_plan_does_not_hold_is_said_so(
        self, planned: tuple[ReviewCommand, Path, Path], make_file: MakeFile
    ) -> None:
        command, file, _ = planned
        other = write_plan(make_file, plan(request(input={"duration": "8"})), "other.json")

        result = judge(command, file, "pass", "--by", "user", "--plan", str(other))

        assert "toolu_1 is no call of" in result.out


class TestKeepingOverARedrawChain:
    """The film shape: s1, s1-redraw1 and s1-redraw2 are three requests of one shot."""

    @pytest.fixture
    def chain(self, journal_rig: JournalRig, make_file: MakeFile, shot: Path) -> tuple[Path, Path]:
        for call, step in (("toolu_1", "s1-redraw2"), ("toolu_2", "s1"), ("toolu_3", "s1-redraw1")):
            journal_rig.outcome(call, plan_id="demo", step_id=step)
        document = plan(
            request(id="s1"),
            request(id="s1-redraw1", redraws="s1"),
            request(id="s1-redraw2", redraws="s1"),
        )
        return shot, write_plan(make_file, document)

    def test_with_the_plan_the_newest_take_is_kept_over_the_whole_chain(
        self, journaled: ReviewCommand, ledger: Ledger, chain: tuple[Path, Path]
    ) -> None:
        file, plan_file = chain

        result = judge(journaled, file, "pass", "--by", "user", "--keep", "--plan", str(plan_file))

        assert result.status == EXIT_OK, result.err
        assert "kept: toolu_1 is the take the cut uses for s1-redraw2 over toolu_2, toolu_3" in (
            result.out
        )
        [pick] = ledger.snapshot().picks_of("demo").values()
        assert (pick.step_id, pick.take, set(pick.over)) == (
            "s1-redraw2",
            "toolu_1",
            {"toolu_2", "toolu_3"},
        )

    def test_without_the_plan_a_chain_with_other_takes_is_refused(
        self, journaled: ReviewCommand, ledger: Ledger, chain: tuple[Path, Path]
    ) -> None:
        result = judge(journaled, chain[0], "pass", "--by", "user", "--keep")

        assert result.status == EXIT_REFUSED
        assert "give --plan to count them" in result.err
        assert ledger.snapshot().picks_of("demo") == {}

    def test_a_take_of_another_chain_does_not_stop_a_keep_without_the_plan(
        self, journal_rig: JournalRig, journaled: ReviewCommand, ledger: Ledger, shot: Path
    ) -> None:
        journal_rig.outcome("toolu_1", plan_id="demo", step_id="s1-redraw1")
        journal_rig.outcome("toolu_2", plan_id="demo", step_id="s2")

        result = judge(journaled, shot, "pass", "--by", "user", "--keep")

        assert result.status == EXIT_OK, result.err
        [pick] = ledger.snapshot().picks_of("demo").values()
        assert pick.over == ()


@requires_ffmpeg
class TestNamingTheRequest:
    @pytest.fixture
    def rig(
        self, ledger: Ledger, journal: Journal, make_file: MakeFile, put_rows: PutRows
    ) -> tuple[ReviewCommand, Path, Path]:
        """The command, the plan, and a folder of two real clips for the calls to have fetched."""
        folder = make_file("generated/.keep", b"").parent
        sources = PlanSources(
            models=shipped_models,
            ledger=lambda: ledger,
            today=lambda: date(2026, 10, 24),
        )
        command = ReviewCommand(lambda: ledger, journal=lambda: journal, sources=sources)
        return command, write_plan(make_file, plan(request())), folder

    def fetched(self, put_rows: PutRows, folder: Path, *numbers: int) -> Path:
        """One call for each number, each with a real clip of its own, put in the ledger."""
        clips = {1: media().clip, 2: media().moving_clip}
        inputs = {1: CLIP_A1, 2: CLIP_A2}
        rows = []
        for number in numbers:
            file = folder / f"clip-t{number}.mp4"
            file.write_bytes(clips[number].read_bytes())
            call = Call(
                f"toolu_{number}",
                CLIP,
                inputs[number],
                file_path=str(file),
                file_sha256=digest(file.read_bytes()),
            )
            rows += rows_of(call)
        put_rows(budget_row(50.0), *rows)
        return folder

    def step(self, command: ReviewCommand, plan_file: Path, *more: str) -> Result:
        return run(command, "--step", "clip", "--plan", str(plan_file), "--verdict", "pass", *more)

    def test_the_step_finds_the_file_of_its_take(
        self, rig: tuple[ReviewCommand, Path, Path], put_rows: PutRows, ledger: Ledger
    ) -> None:
        command, plan_file, folder = rig
        self.fetched(put_rows, folder, 1)

        result = self.step(command, plan_file, "--by", "user")

        assert result.status == EXIT_OK, result.err
        [review] = ledger.snapshot().entries["toolu_1"].reviews
        assert review.verdict == "pass"

    def test_a_request_with_several_takes_is_refused_and_lists_them(
        self, rig: tuple[ReviewCommand, Path, Path], put_rows: PutRows, ledger: Ledger
    ) -> None:
        command, plan_file, folder = rig
        self.fetched(put_rows, folder, 1, 2)

        result = self.step(command, plan_file)

        assert result.status == EXIT_REFUSED
        assert "toolu_1" in result.err
        assert "toolu_2" in result.err
        assert not ledger.snapshot().entries["toolu_1"].reviews

    def test_a_step_without_a_plan_is_a_usage_error(
        self, rig: tuple[ReviewCommand, Path, Path]
    ) -> None:
        result = run(rig[0], "--step", "clip", "--verdict", "pass")

        assert result.status == EXIT_USAGE

    @pytest.mark.parametrize("both", [True, False], ids=["both", "neither"])
    def test_exactly_one_of_file_and_step_is_needed(
        self, rig: tuple[ReviewCommand, Path, Path], both: bool
    ) -> None:
        named = ["--step", "clip", "--file", "x.mp4"] if both else []

        with pytest.raises(SystemExit) as stopped:
            run(rig[0], *named, "--plan", str(rig[1]), "--verdict", "pass")

        assert stopped.value.code == EXIT_USAGE
