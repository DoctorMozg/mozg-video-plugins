"""The plan status command: the state of every request and the warnings."""

from __future__ import annotations

from pathlib import Path

import pytest
from fal_journal_docs import JournalRig
from fal_plan_cli_docs import (
    PLATE_DONE,
    Counting,
    PutRaw,
    PutRows,
    document_of,
    run,
)
from fal_plan_cli_docs import chain_plan as chain_plan  # the fixtures
from fal_plan_cli_docs import command as command
from fal_plan_cli_docs import full_plan as full_plan
from fal_plan_cli_docs import ledgers as ledgers
from fal_plan_cli_docs import models as models
from fal_plan_cli_docs import pinned as pinned
from fal_plan_docs import (
    CLIP,
    LINK,
    NO_PROMPT_STANDING,
    PIER,
    PLATE,
    Call,
    MakeFile,
    clip_from,
    plan,
    plate,
    rows_of,
    write_plan,
)
from fal_qc_docs import Fault, lay, record_of
from fal_review_docs import PICTURE, digest
from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_PENDING
from falkit.failure_registry import shipped_registry
from falkit.journal_prevention import HEADING
from falkit.journal_store import Journal
from falkit.ledger import Ledger
from falkit.plan_cli import PlanCommand


class TestStatus:
    def test_every_request_is_shown_with_its_state(
        self, command: PlanCommand, full_plan: Path
    ) -> None:
        result = run(command, "status", str(full_plan))

        assert result.status == EXIT_OK
        assert result.err == ""
        assert result.out.splitlines()[:2] == [
            "plan demo (demo): 3 request(s)",
            "1 waiting for others, 2 ready",
        ]
        assert "  shot   video   planned    waits for plate\n" in result.out

    def test_a_job_that_is_out_ends_the_run_with_the_wait_status(
        self, command: PlanCommand, chain_plan: Path, put_rows: PutRows
    ) -> None:
        put_rows(*rows_of(Call("p1", PLATE, PIER, "pending")))

        result = run(command, "status", str(chain_plan))

        assert result.status == EXIT_PENDING
        assert f"      out: {PLATE}, job req-p1; cancel_job stops it\n" in result.out

    def test_a_result_that_waits_for_its_fetch_is_not_a_job_that_is_out(
        self, command: PlanCommand, chain_plan: Path, put_rows: PutRows
    ) -> None:
        put_rows(*rows_of(Call("p1", PLATE, PIER, "completed")))

        assert run(command, "status", str(chain_plan)).status == EXIT_OK

    def test_a_job_of_other_work_does_not_hold_the_plan(
        self, command: PlanCommand, chain_plan: Path, put_rows: PutRows
    ) -> None:
        put_rows(*rows_of(Call("x1", "vendor/x", {"p": 1}, "pending")))

        result = run(command, "status", str(chain_plan))

        assert result.status == EXIT_OK
        assert "other calls, not in this plan: 1, newest first\n" in result.out

    def test_the_document_has_every_request_and_the_money(
        self, command: PlanCommand, chain_plan: Path, put_rows: PutRows
    ) -> None:
        put_rows(*rows_of(PLATE_DONE))

        result = run(command, "status", str(chain_plan), "--json")

        document = document_of(result)
        requests = document["requests"]
        assert isinstance(requests, list)
        assert result.status == EXIT_OK
        assert [(row["id"], row["state"]) for row in requests] == [
            ("plate", "verified"),
            ("shot", "planned"),
        ]
        assert document["money"] == {
            "plan": {"held_usd": 0.0, "charged_usd": 1.0},
            "ad_hoc": {"held_usd": 0.0, "charged_usd": 0.0},
        }

    def test_a_plan_with_problems_is_still_shown_with_a_warning(
        self, command: PlanCommand, make_file: MakeFile
    ) -> None:
        path = write_plan(make_file, plan(plate(endpoint="vendor/unknown")))

        result = run(command, "status", str(path))

        assert result.status == EXIT_OK
        assert result.out.startswith("plan demo (demo): 1 request(s)\n")
        assert result.err == (
            f"falkit: warning: the plan has 1 problem(s); falkit plan check {path} lists them\n"
        )

    def test_a_file_that_holds_no_json_cannot_be_shown(
        self, command: PlanCommand, make_file: MakeFile
    ) -> None:
        path = make_file("plan.json", "{not json")

        result = run(command, "status", str(path))

        assert (result.status, result.out) == (EXIT_FAILED, "")
        assert result.err.startswith(f"{path}: 1 problem(s)\n  plan {path} is not valid JSON")

    def test_the_document_of_a_file_that_holds_no_json(
        self, command: PlanCommand, make_file: MakeFile
    ) -> None:
        path = make_file("plan.json", "{not json")

        result = run(command, "status", str(path), "--json")

        document = document_of(result)
        assert result.status == EXIT_FAILED
        assert (document["ok"], document["plan_id"], document["requests"], result.err) == (
            False,
            None,
            0,
            "",
        )

    @pytest.mark.parametrize(
        ("raw", "found"),
        [
            (b"this is not a row\n", "1 damaged line(s)"),
            (b'{"event": "reserved", "tool', "a cut-off last row"),
        ],
        ids=["damaged line", "cut-off row"],
    )
    def test_a_ledger_that_cannot_be_read_whole_is_warned_about(
        self, command: PlanCommand, full_plan: Path, put_raw: PutRaw, raw: bytes, found: str
    ) -> None:
        put_raw(raw)

        result = run(command, "status", str(full_plan))

        assert result.status == EXIT_OK
        assert result.err == (
            f"falkit: warning: the ledger has {found}; falkit may not know every call\n"
        )

    def test_the_ledger_is_read_once(
        self, command: PlanCommand, full_plan: Path, ledgers: Counting[Ledger]
    ) -> None:
        run(command, "status", str(full_plan))

        assert ledgers.calls == 1


class TestAHeldRequest:
    @pytest.fixture(autouse=True)
    def held_plate(self, make_file: MakeFile, put_rows: PutRows, journal_rig: JournalRig) -> None:
        """The plate is verified, and the judge found a blocker on its fetched file."""
        picture = make_file("generated/plate.png", PICTURE)
        sha256 = digest(PICTURE)
        put_rows(
            *rows_of(Call("p1", PLATE, PIER, url=LINK, file_path=str(picture), file_sha256=sha256))
        )
        lay(picture, record_of("flag", Fault("support"), sha256=sha256))
        journal_rig.verdict(verdict="redo", by="judge", sha=sha256)

    def test_its_row_names_the_file_and_the_finding(
        self, command: PlanCommand, chain_plan: Path
    ) -> None:
        result = run(command, "status", str(chain_plan))

        lines = result.out.splitlines()
        assert lines[1] == "1 verified, 1 held by a finding"
        assert "  shot   video   planned    held by plate.png: support" in lines

    def test_the_document_gives_its_standing(self, command: PlanCommand, chain_plan: Path) -> None:
        requests = document_of(run(command, "status", str(chain_plan), "--json"))["requests"]

        assert isinstance(requests, list)
        assert requests[1]["standing"] == {
            "id": "shot",
            "kind": "held",
            "reason": "held by plate.png: support",
        }


class TestABrokenRequest:
    @pytest.fixture
    def bad_chain(self, make_file: MakeFile) -> Path:
        """A request without its prompt, and a clip that waits for it."""
        return write_plan(make_file, plan(plate(id="bad", input={}), clip_from("bad")))

    def test_it_is_shown_as_stuck_with_the_first_problem_and_a_warning(
        self, pinned: PlanCommand, bad_chain: Path
    ) -> None:
        result = run(pinned, "status", str(bad_chain))

        assert result.status == EXIT_OK
        assert result.out.splitlines()[1] == "1 stuck, 1 waiting for others"
        assert f"  bad   image   planned    {NO_PROMPT_STANDING}\n" in result.out
        assert result.err == (
            "falkit: warning: the plan has 1 problem(s); "
            f"falkit plan check {bad_chain} lists them\n"
        )

    def test_the_document_gives_the_standing_of_every_request(
        self, pinned: PlanCommand, bad_chain: Path
    ) -> None:
        document = document_of(run(pinned, "status", str(bad_chain), "--json"))

        requests = document["requests"]
        assert isinstance(requests, list)
        assert [row["standing"] for row in requests] == [
            {"id": "bad", "kind": "stuck", "reason": NO_PROMPT_STANDING},
            {"id": "shot", "kind": "blocked", "reason": "waits for bad"},
        ]


PREMISE_WARNING = (
    "falkit: warning: premise class body_part_closeup has no verified take yet (plate); "
    "generators fail it in known ways, so probe one of them before the rest\n"
)


class TestAPremiseClassNotTried:
    @pytest.fixture
    def close_up(self, make_file: MakeFile) -> Path:
        """A plate of a hand, which no take has tried yet, and a clip from it."""
        return write_plan(make_file, plan(plate(premise=["body_part_closeup"]), clip_from("plate")))

    def test_status_warns_of_it_and_shows_the_plan_as_ever(
        self, command: PlanCommand, close_up: Path
    ) -> None:
        result = run(command, "status", str(close_up))

        assert (result.status, result.err) == (EXIT_OK, PREMISE_WARNING)
        assert result.out.splitlines()[0] == "plan demo (demo): 2 request(s)"

    def test_the_document_stays_clean_and_the_warning_goes_to_stderr(
        self, command: PlanCommand, close_up: Path
    ) -> None:
        result = run(command, "status", str(close_up), "--json")

        requests = document_of(result)["requests"]
        assert result.err == PREMISE_WARNING
        assert isinstance(requests, list)
        assert len(requests) == 2

    def test_next_warns_of_it_beside_its_offer(self, command: PlanCommand, close_up: Path) -> None:
        result = run(command, "next", str(close_up))

        assert result.err.endswith(PREMISE_WARNING)
        assert result.out.startswith("next: plate")

    @pytest.mark.parametrize("command_name", ["status", "next"])
    def test_a_verified_take_of_the_class_ends_the_warning(
        self, command: PlanCommand, close_up: Path, put_rows: PutRows, command_name: str
    ) -> None:
        put_rows(*rows_of(Call("p1", PLATE, PIER, url=LINK)))

        assert PREMISE_WARNING not in run(command, command_name, str(close_up)).err


class TestPreventionDue:
    """The shot of the chain plan is a Seedance take, and its plate a nano banana picture."""

    @staticmethod
    def tag_calls(rig: JournalRig, endpoint: str, tag: str, count: int) -> None:
        for number in range(count):
            call = f"{endpoint}-{tag}-{number}"
            rig.sent(call, endpoint=endpoint)
            rig.verdict(call, "redo", tags=[tag], endpoint=endpoint)

    def test_a_tag_due_on_a_model_of_the_plan_prints_its_sentence_last(
        self, command: PlanCommand, chain_plan: Path, journal: Journal, journal_rig: JournalRig
    ) -> None:
        self.tag_calls(journal_rig, CLIP, "cut", 3)
        plan_before, journal_before = chain_plan.read_bytes(), journal.path.read_bytes()

        result = run(command, "status", str(chain_plan))

        assert result.status == EXIT_OK
        assert result.out.splitlines()[-3:] == [
            "",
            HEADING,
            "  seedance-2.5: cut came back 3 time(s), due from 3: "
            + shipped_registry().records["cut"].prevention,
        ]
        assert (chain_plan.read_bytes(), journal.path.read_bytes()) == (
            plan_before,
            journal_before,
        )

    def test_the_document_lists_what_is_due(
        self, command: PlanCommand, chain_plan: Path, journal_rig: JournalRig
    ) -> None:
        self.tag_calls(journal_rig, PLATE, "anatomy", 3)

        document = document_of(run(command, "status", str(chain_plan), "--json"))

        assert document["prevention"] == [
            {
                "tag": "anatomy",
                "profile": "nano-banana-2.1",
                "hits": 3,
                "due_from": 3,
                "sentence": shipped_registry().records["anatomy"].prevention,
            }
        ]

    def test_a_plan_with_a_shot_about_writing_gets_the_variant_that_allows_text(
        self, command: PlanCommand, make_file: MakeFile, journal_rig: JournalRig
    ) -> None:
        sign = clip_from(
            "plate",
            input={
                "duration": "4",
                "image_urls": ["@ref:plate"],
                "prompt": "the sign over the door reads OPEN",
            },
        )
        writing = write_plan(make_file, plan(plate(), sign))
        self.tag_calls(journal_rig, CLIP, "artefact", 3)

        result = run(command, "status", str(writing))

        record = shipped_registry().records["artefact"]
        assert record.writing_prevention is not None
        assert result.out.splitlines()[-1].endswith(record.writing_prevention)
        assert record.prevention not in result.out

    def test_a_plan_with_no_writing_keeps_the_plain_sentence(
        self, command: PlanCommand, chain_plan: Path, journal_rig: JournalRig
    ) -> None:
        self.tag_calls(journal_rig, CLIP, "artefact", 3)

        result = run(command, "status", str(chain_plan))

        assert result.out.splitlines()[-1].endswith(
            shipped_registry().records["artefact"].prevention
        )

    def test_a_model_the_plan_does_not_use_is_left_out(
        self, command: PlanCommand, chain_plan: Path, journal_rig: JournalRig
    ) -> None:
        self.tag_calls(journal_rig, "minimax/h3-max/text-to-video", "cut", 3)

        result = run(command, "status", str(chain_plan))

        assert HEADING not in result.out
        assert document_of(run(command, "status", str(chain_plan), "--json"))["prevention"] == []

    def test_a_tag_short_of_its_count_prints_nothing(
        self, command: PlanCommand, chain_plan: Path, journal_rig: JournalRig
    ) -> None:
        self.tag_calls(journal_rig, CLIP, "cut", 2)

        result = run(command, "status", str(chain_plan))

        assert result.out.splitlines()[-1].startswith("money: ")
