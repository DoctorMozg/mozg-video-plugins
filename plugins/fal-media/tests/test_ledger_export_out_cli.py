"""`falkit ledger export --out`: a new file, never over one, and the edges of what can be read."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fal_contract_docs import schema_errors
from fal_ledger_cli_docs import (
    CUT_OFF,
    GARBAGE,
    ODD_NAMES,
    document_of,
    file_bytes,
    object_at,
    objects_at,
    run,
    run_export_of_all,
)
from fal_ledger_docs import ENDPOINT, PutRaw, PutRows, budget_row, event, reserved
from fal_ledger_export_docs import SIGNED_QUERY, entries_by_id, file_record, with_files
from fal_plan_cli_docs import PLATE_DONE, SHOT_DONE, Counting
from fal_plan_docs import (
    LINK,
    Call,
    MakeFile,
    clip_from,
    loose_schemas,
    plan,
    plate,
    rows_of,
    write_plan,
)
from falkit.cli import main
from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_REFUSED, EXIT_USAGE
from falkit.ledger import Ledger
from falkit.ledger_cli import LedgerCommand

# The plate and the clip made from it, each with a file the contract can hold.
ROWS = [
    budget_row(50.0),
    *with_files(rows_of(PLATE_DONE), [file_record(url=LINK)]),
    *with_files(rows_of(SHOT_DONE), [file_record(path="/srv/out/shot.mp4")]),
]
# Whatever is added to the file after these rows lands on the next line.
NEXT_LINE = len(ROWS) + 1
SIGNED_LINK = f"https://v3.fal.media/files/zebra/clip.mp4?{SIGNED_QUERY}"
QUEUE = "https://queue.fal.run/fal-ai/test/video/requests/req-1"
LEFT_OUT = (
    "falkit: warning: 1 file record(s) lack a usable path, size or hash, so the contract "
    "cannot hold them and they are left out\n"
)


@pytest.fixture
def command(ledger: Ledger) -> LedgerCommand:
    return LedgerCommand(lambda: ledger, loose_schemas)


@pytest.fixture
def plan_file(make_file: MakeFile) -> Path:
    return write_plan(make_file, plan(plate(), clip_from("plate")))


@pytest.fixture
def target(tmp_path: Path) -> Path:
    """A name that is free, in a folder that is there."""
    folder = tmp_path / "exports"
    folder.mkdir()
    return folder / "ledger.json"


@pytest.fixture
def two_calls(put_rows: PutRows) -> None:
    put_rows(*ROWS)


def export_to(command: LedgerCommand, plan_file: Path, *more: str) -> tuple[int, str, str]:
    result = run_export_of_all(command, "export", "--plan", str(plan_file), *more)
    return result.status, result.out, result.err


def export_unopened(command: LedgerCommand, plan_file: Path) -> tuple[int, str, str]:
    """The plain command, for the plans it refuses before it opens the ledger."""
    result = run(command, "export", "--plan", str(plan_file))
    return result.status, result.out, result.err


@pytest.mark.usefixtures("two_calls")
class TestWritingTheDocument:
    def test_the_new_file_holds_the_document_that_is_printed_without_a_file(
        self, command: LedgerCommand, plan_file: Path, target: Path
    ) -> None:
        printed = run_export_of_all(command, "export", "--plan", str(plan_file)).out

        run_export_of_all(command, "export", "--plan", str(plan_file), "--out", str(target))

        assert target.read_text(encoding="utf-8") == printed

    def test_the_file_fits_the_contract(
        self, command: LedgerCommand, plan_file: Path, target: Path
    ) -> None:
        run_export_of_all(command, "export", "--plan", str(plan_file), "--out", str(target))

        assert schema_errors("generation-ledger", json.loads(target.read_text())) == []

    def test_the_run_says_what_was_written_and_prints_no_document(
        self, command: LedgerCommand, plan_file: Path, target: Path
    ) -> None:
        status, out, err = export_to(command, plan_file, "--out", str(target))

        assert (status, err) == (EXIT_OK, "")
        assert out == f"exported 2 call(s) to {target}: 2 tied to a request of demo, 0 ad hoc\n"

    def test_the_summary_can_be_asked_for_as_json(
        self, command: LedgerCommand, plan_file: Path, target: Path
    ) -> None:
        result = run_export_of_all(
            command, "export", "--plan", str(plan_file), "--out", str(target), "--json"
        )

        summary = document_of(result)
        assert (summary["out"], summary["plan_id"]) == (str(target), "demo")
        assert summary["ledger_id"] == json.loads(target.read_text())["ledger_id"]
        assert (summary["entries"], summary["matched"], summary["ad_hoc"]) == (2, 2, 0)
        assert summary["files_left_out"] == 0

    def test_the_ledger_is_not_touched(
        self, command: LedgerCommand, ledger: Ledger, plan_file: Path, target: Path
    ) -> None:
        before = file_bytes(ledger)

        run_export_of_all(command, "export", "--plan", str(plan_file), "--out", str(target))

        assert file_bytes(ledger) == before

    def test_a_file_that_is_there_is_never_replaced(
        self, command: LedgerCommand, plan_file: Path, target: Path
    ) -> None:
        target.write_text("earlier")

        status, out, err = export_to(command, plan_file, "--out", str(target))

        assert (status, out) == (EXIT_REFUSED, "")
        assert err == f"falkit: {target} already exists and is never replaced\n"
        assert target.read_text() == "earlier"

    def test_a_second_export_to_the_same_name_leaves_the_first_one(
        self, command: LedgerCommand, plan_file: Path, target: Path
    ) -> None:
        run_export_of_all(command, "export", "--plan", str(plan_file), "--out", str(target))
        first = target.read_bytes()

        status, _, _ = export_to(command, plan_file, "--out", str(target))

        assert (status, target.read_bytes()) == (EXIT_REFUSED, first)

    def test_a_missing_folder_is_a_wrong_command_line_and_nothing_is_made(
        self, command: LedgerCommand, plan_file: Path, target: Path
    ) -> None:
        elsewhere = target.parent / "later" / "ledger.json"

        status, out, err = export_to(command, plan_file, "--out", str(elsewhere))

        assert (status, out) == (EXIT_USAGE, "")
        assert f"the folder {elsewhere.parent} does not exist" in err
        assert not elsewhere.parent.exists()


class TestADamagedLedger:
    @pytest.fixture
    def damaged(self, put_rows: PutRows, put_raw: PutRaw) -> None:
        put_rows(*ROWS)
        put_raw(GARBAGE)

    @pytest.mark.usefixtures("damaged")
    def test_the_calls_that_can_be_read_are_printed_and_the_damage_is_told(
        self, command: LedgerCommand, plan_file: Path
    ) -> None:
        status, out, err = export_to(command, plan_file)

        assert status == EXIT_FAILED
        assert list(entries_by_id(json.loads(out))) == ["p1", "s1"]
        assert err == (
            f"falkit: the ledger has 1 damaged line(s) (line {NEXT_LINE}), so what is shown may "
            "be incomplete. falkit never repairs the ledger: run `falkit doctor`\n"
        )

    @pytest.mark.usefixtures("damaged")
    def test_no_file_is_written_because_the_document_may_lack_calls(
        self, command: LedgerCommand, ledger: Ledger, plan_file: Path, target: Path
    ) -> None:
        before = file_bytes(ledger)

        status, out, err = export_to(command, plan_file, "--out", str(target))

        assert (status, out) == (EXIT_REFUSED, "")
        assert "so no file was written" in err
        assert "run `falkit doctor`" in err
        assert not target.exists()
        assert file_bytes(ledger) == before

    @pytest.mark.usefixtures("two_calls")
    def test_a_cut_off_last_row_is_told_but_stops_nothing(
        self, command: LedgerCommand, plan_file: Path, target: Path, put_raw: PutRaw
    ) -> None:
        put_raw(CUT_OFF)

        status, _, err = export_to(command, plan_file, "--out", str(target))

        assert status == EXIT_OK
        assert f"a cut-off last row (line {NEXT_LINE})" in err
        assert target.exists()


class TestTheSummaryOfAFileWrittenBesideACutOffRow:
    @pytest.mark.usefixtures("two_calls")
    def test_the_json_summary_names_the_cut_off_row_so_a_script_can_see_it(
        self, command: LedgerCommand, plan_file: Path, target: Path, put_raw: PutRaw
    ) -> None:
        put_raw(CUT_OFF)

        result = run_export_of_all(
            command, "export", "--plan", str(plan_file), "--out", str(target), "--json"
        )

        assert (
            object_at(object_at(document_of(result), "ledger"), "cut_off_row")["line"] == NEXT_LINE
        )


class TestNamesFromFalAndTheDisk:
    @pytest.mark.parametrize("name", ODD_NAMES)
    def test_the_printed_document_and_the_file_are_ascii_and_keep_the_name_whole(
        self, command: LedgerCommand, plan_file: Path, target: Path, put_rows: PutRows, name: str
    ) -> None:
        stranger = Call("c1", f"fal-ai/{name}", {"prompt": "c1"})
        put_rows(*with_files(rows_of(stranger), [file_record(path=f"/srv/out/{name}.mp4")]))

        printed = run_export_of_all(command, "export", "--plan", str(plan_file))
        run_export_of_all(command, "export", "--plan", str(plan_file), "--out", str(target))

        entry = objects_at(document_of(printed), "entries")[0]
        assert printed.out.isascii()
        assert target.read_text(encoding="utf-8") == printed.out
        assert entry["endpoint"] == f"fal-ai/{name}"
        assert objects_at(entry, "files")[0]["path"] == f"/srv/out/{name}.mp4"


class TestAPlanThatCannotBeRead:
    @pytest.fixture
    def counted(self, ledger: Ledger) -> Counting[Ledger]:
        return Counting(lambda: ledger)

    def test_a_plan_that_is_not_there_is_named_and_the_ledger_is_not_opened(
        self, counted: Counting[Ledger], tmp_path: Path
    ) -> None:
        missing = tmp_path / "nowhere.json"

        status, out, err = export_unopened(LedgerCommand(counted, loose_schemas), missing)

        assert (status, out, err) == (EXIT_USAGE, "", f"falkit: plan not found: {missing}\n")
        assert counted.calls == 0

    @pytest.mark.parametrize(
        ("content", "complaint"),
        [
            ("{not json", "not valid JSON"),
            ("[]", "the plan must be an object"),
            ('{"contract_version": "0.1.0"}', "plan_id"),
        ],
        ids=["not JSON", "not an object", "fields missing"],
    )
    def test_a_plan_that_breaks_its_contract_is_a_wrong_command_line(
        self, counted: Counting[Ledger], make_file: MakeFile, content: str, complaint: str
    ) -> None:
        broken = make_file("broken.json", content)

        status, out, err = export_unopened(LedgerCommand(counted, loose_schemas), broken)

        assert (status, out) == (EXIT_USAGE, "")
        assert complaint in err
        assert counted.calls == 0


class TestNothingSecretLeaves:
    @pytest.fixture
    def signed_call(self, put_rows: PutRows) -> None:
        """A call whose queue addresses and file address carry a signature in the query."""
        put_rows(
            budget_row(50.0),
            reserved("c1", 100.0, endpoint=ENDPOINT),
            event(
                "pending",
                101.0,
                tool_use_id="c1",
                request_id="req-1",
                status_url=f"{QUEUE}/status?{SIGNED_QUERY}",
                response_url=f"{QUEUE}?{SIGNED_QUERY}",
                cancel_url=f"{QUEUE}/cancel?{SIGNED_QUERY}",
            ),
            event("completed", 102.0, tool_use_id="c1"),
            event("fetched", 103.0, tool_use_id="c1", files=[file_record(url=SIGNED_LINK)]),
            event("verified", 104.0, tool_use_id="c1"),
        )

    @pytest.mark.usefixtures("signed_call")
    def test_a_signature_in_an_address_is_in_neither_the_printed_document_nor_the_file(
        self, command: LedgerCommand, plan_file: Path, target: Path
    ) -> None:
        printed = run_export_of_all(command, "export", "--plan", str(plan_file))
        written = run_export_of_all(
            command, "export", "--plan", str(plan_file), "--out", str(target)
        )

        everything = printed.out + printed.err + written.out + written.err + target.read_text()
        assert "SECRETSIG" not in everything
        assert "X-Amz" not in everything

    @pytest.mark.usefixtures("signed_call")
    def test_the_addresses_are_kept_without_their_query(
        self, command: LedgerCommand, plan_file: Path
    ) -> None:
        entry = entries_by_id(
            document_of(run_export_of_all(command, "export", "--plan", str(plan_file)))
        )["c1"]

        assert entry["status_url"] == f"{QUEUE}/status"
        assert entry["response_url"] == QUEUE
        assert entry["cancel_url"] == f"{QUEUE}/cancel"
        assert objects_at(entry, "files")[0]["url"] == "https://v3.fal.media/files/zebra/clip.mp4"


class TestFilesTheContractCannotHold:
    @pytest.fixture
    def unhashed(self, put_rows: PutRows) -> None:
        call = Call("c1", ENDPOINT, {"prompt": "c1"})
        put_rows(*with_files(call.rows(), [file_record(sha256="not a hash"), file_record()]))

    @pytest.mark.usefixtures("unhashed")
    def test_the_file_left_out_is_told_when_the_document_is_printed(
        self, command: LedgerCommand, plan_file: Path
    ) -> None:
        status, _, err = export_to(command, plan_file)

        assert (status, err) == (EXIT_OK, LEFT_OUT)

    @pytest.mark.usefixtures("unhashed")
    def test_the_file_left_out_is_told_when_the_document_is_written(
        self, command: LedgerCommand, plan_file: Path, target: Path
    ) -> None:
        status, _, err = export_to(command, plan_file, "--out", str(target))

        assert (status, err) == (EXIT_OK, LEFT_OUT)


class TestOnTheCommandLine:
    @pytest.mark.usefixtures("two_calls")
    def test_main_writes_the_file(
        self,
        command: LedgerCommand,
        plan_file: Path,
        target: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        argv = ["ledger", "export", "--plan", str(plan_file), "--out", str(target)]

        status = main(argv, commands=(command,))

        assert status == EXIT_OK
        assert capsys.readouterr().out.startswith("exported 2 call(s) to ")
        assert target.exists()

    @pytest.mark.parametrize(
        ("argv", "complaint"),
        [
            (["ledger", "export"], "the following arguments are required: --plan"),
            (["ledger", "export", "--plan"], "expected one argument"),
            (["ledger", "export", "--plan", "p.json", "--out"], "expected one argument"),
            (["ledger", "export", "--plan", "p.json", "--since", "2026-10-24"], "unrecognized"),
            (["ledger", "export", "--plan", "p.json", "--state", "verified"], "unrecognized"),
            (["ledger", "frobnicate"], "invalid choice: 'frobnicate'"),
        ],
    )
    def test_a_line_that_does_not_fit_is_refused_by_the_parser_and_nothing_is_read(
        self,
        command: LedgerCommand,
        ledger: Ledger,
        argv: list[str],
        complaint: str,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        with pytest.raises(SystemExit) as stopped:
            main(argv, commands=(command,))

        assert stopped.value.code == EXIT_USAGE
        assert complaint in capsys.readouterr().err
        assert not ledger.path.exists()
