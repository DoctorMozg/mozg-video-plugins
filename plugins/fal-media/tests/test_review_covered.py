"""A take passed because an insert plays over its fault: `falkit review --covered-by`."""

from __future__ import annotations

from pathlib import Path

import pytest
from fal_cmd_docs import Result, run
from fal_journal_docs import JournalRig
from fal_plan_cli_docs import TODAY, every_file_is_a_picture
from fal_plan_docs import (
    CLIP,
    Call,
    MakeFile,
    plan,
    plan_of,
    request,
    rows_of,
    shipped_models,
    write_plan,
)
from fal_qc_docs import Fault, lay, record_of
from fal_review_docs import digest
from falkit.command import EXIT_OK, EXIT_REFUSED, EXIT_USAGE
from falkit.cover_check import cover_in_rows
from falkit.cover_span import Cover
from falkit.journal_store import Journal
from falkit.ledger import Ledger
from falkit.ledger_export_observed import TakeFactsBuilder
from falkit.plan_sources import PlanSources
from falkit.review_cli import Covering, FileVerdict, ReviewCommand

TAKE = b"a hand reaches for the scissors, the camera pulls out at once"
SENT = {"duration": "6", "end_user_id": "m1-a1"}
PULL_OUT = Fault("pull_out", "critical", tag="cut", timed=True, from_s=1.5, to_s=1.7)
LATE = Fault("flash", "critical", tag="cut", timed=True, from_s=4.8, to_s=4.9)
UNTIMED = Fault("support", "critical")


def master(**changes: object) -> dict[str, object]:
    return request(id="m1", links={"shot_id": "s02"}, input={"duration": "6"}, **changes)


def cutin(over: str = "s02", at_s: float = 1.0, seconds: float = 2) -> dict[str, object]:
    return request(
        id="s02-cut1",
        links={"shot_id": "s02-cut1"},
        insert={"over": over, "at_s": at_s, "seconds": seconds},
    )


@pytest.fixture
def take(make_file: MakeFile, put_rows: object) -> Path:
    file = make_file("generated/m1-t1.mp4", TAKE)
    probe = {"duration_s": 6.0, "frames": 144, "fps": 24.0, "width": 768, "height": 1366}
    rows = rows_of(Call("t1", CLIP, SENT, file_path=str(file), file_sha256=digest(TAKE)))
    put_rows(*rows)  # type: ignore[operator]
    del probe
    return file


@pytest.fixture
def review(ledger: Ledger, journal: Journal) -> ReviewCommand:
    sources = PlanSources(
        models=shipped_models,
        ledger=lambda: ledger,
        today=lambda: TODAY,
        runner=every_file_is_a_picture,
    )
    return ReviewCommand(lambda: ledger, journal=lambda: journal, sources=sources)


def flag(take: Path, journal_rig: JournalRig, *faults: Fault) -> None:
    lay(take, record_of("flag", *faults, sha256=digest(TAKE)))
    journal_rig.verdict(verdict="redo", by="judge", sha=digest(TAKE))


def cover(
    review: ReviewCommand, take: Path, plan_file: Path, *more: str, insert: str = "s02-cut1"
) -> Result:
    return run(
        review,
        "--file",
        str(take),
        "--verdict",
        "pass",
        "--by",
        "user",
        "--plan",
        str(plan_file),
        "--covered-by",
        insert,
        *more,
    )


@pytest.fixture
def plan_file(make_file: MakeFile) -> Path:
    return write_plan(make_file, plan(master(), cutin()))


class TestAFaultUnderTheInsert:
    def test_the_pass_is_written_with_the_span_the_insert_covers(
        self,
        review: ReviewCommand,
        take: Path,
        plan_file: Path,
        journal: Journal,
        journal_rig: JournalRig,
    ) -> None:
        flag(take, journal_rig, PULL_OUT)

        result = cover(review, take, plan_file)

        assert result.status == EXIT_OK, result.err
        assert cover_in_rows(journal.read().rows, digest(TAKE)) == Cover("s02-cut1", 1.0, 3.0)

    def test_the_span_counts_from_where_the_kept_part_starts(self, take: Path) -> None:
        insert = plan_of(master(), cutin(), film_folder=".").steps[1]
        kept = FileVerdict(None, take, "pass", by="user", usable=((0.5, 5.5),))

        assert Covering(insert, "s02").span(kept) == Cover("s02-cut1", 1.5, 3.5)

    def test_a_take_with_no_fault_is_covered_all_the_same(
        self, review: ReviewCommand, take: Path, plan_file: Path, journal: Journal
    ) -> None:
        assert cover(review, take, plan_file).status == EXIT_OK
        assert cover_in_rows(journal.read().rows, digest(TAKE)) is not None

    def test_the_export_carries_the_span_and_a_later_plain_pass_takes_it_away(
        self,
        review: ReviewCommand,
        take: Path,
        plan_file: Path,
        journal: Journal,
        journal_rig: JournalRig,
    ) -> None:
        flag(take, journal_rig, PULL_OUT)
        cover(review, take, plan_file)
        facts = TakeFactsBuilder(journal.read().rows).facts(str(take), digest(TAKE), None, [])
        assert facts["under_insert"] == {"insert": "s02-cut1", "from_s": 1.0, "to_s": 3.0}

        journal_rig.verdict(verdict="pass", by="user", sha=digest(TAKE))

        later = TakeFactsBuilder(journal.read().rows).facts(str(take), digest(TAKE), None, [])
        assert "under_insert" not in later


class TestAFaultTheInsertDoesNotCover:
    def test_a_fault_past_the_span_stays_a_redo(
        self,
        review: ReviewCommand,
        take: Path,
        plan_file: Path,
        journal: Journal,
        journal_rig: JournalRig,
    ) -> None:
        flag(take, journal_rig, PULL_OUT, LATE)

        result = cover(review, take, plan_file)

        assert result.status == EXIT_REFUSED
        assert "flash lies at 4.8 s" in result.err
        assert "stays a redo" in result.err
        assert cover_in_rows(journal.read().rows, digest(TAKE)) is None

    def test_a_fault_before_the_span_by_more_than_a_frame_stays_a_redo(
        self, review: ReviewCommand, take: Path, make_file: MakeFile, journal_rig: JournalRig
    ) -> None:
        early = Fault("flash", "critical", tag="cut", timed=True, from_s=0.9, to_s=1.1)
        flag(take, journal_rig, early)

        result = cover(review, take, write_plan(make_file, plan(master(), cutin())))

        assert result.status == EXIT_REFUSED

    def test_a_fault_on_the_edge_of_the_span_counts_as_under_it(
        self, review: ReviewCommand, take: Path, plan_file: Path, journal_rig: JournalRig
    ) -> None:
        edge = Fault("flash", "critical", tag="cut", timed=True, from_s=0.97, to_s=3.03)
        flag(take, journal_rig, edge)

        assert cover(review, take, plan_file).status == EXIT_OK

    def test_a_fault_with_no_time_cannot_be_under_an_insert(
        self, review: ReviewCommand, take: Path, plan_file: Path, journal_rig: JournalRig
    ) -> None:
        flag(take, journal_rig, UNTIMED)

        result = cover(review, take, plan_file)

        assert result.status == EXIT_REFUSED
        assert "support has no time" in result.err

    def test_a_finding_already_settled_needs_no_cover(
        self, review: ReviewCommand, take: Path, plan_file: Path, journal_rig: JournalRig
    ) -> None:
        flag(take, journal_rig, LATE)
        run(review, "--file", str(take), "--verdict", "pass", "--by", "user", "--code", "flash")

        assert cover(review, take, plan_file).status == EXIT_OK


class TestTheInsertNamed:
    def test_a_request_with_no_insert_covers_nothing(
        self, review: ReviewCommand, take: Path, plan_file: Path
    ) -> None:
        result = cover(review, take, plan_file, insert="m1")

        assert result.status == EXIT_REFUSED
        assert "is no insert of the plan" in result.err

    def test_an_insert_over_another_shot_covers_nothing(
        self, review: ReviewCommand, take: Path, make_file: MakeFile
    ) -> None:
        elsewhere = write_plan(make_file, plan(master(), cutin(over="s09")))

        result = cover(review, take, elsewhere)

        assert result.status == EXIT_REFUSED
        assert "is laid over s09, not over s02" in result.err

    def test_it_may_be_named_by_its_shot(
        self, review: ReviewCommand, take: Path, make_file: MakeFile
    ) -> None:
        named = request(
            id="x1",
            links={"shot_id": "s02-cut1"},
            insert={"over": "s02", "at_s": 1.0, "seconds": 2},
        )
        file = write_plan(make_file, plan(master(), named))

        assert cover(review, take, file, insert="s02-cut1").status == EXIT_OK

    def test_a_pass_is_the_only_verdict_that_can_rest_on_one(
        self, review: ReviewCommand, take: Path, plan_file: Path
    ) -> None:
        result = run(
            review,
            "--file",
            str(take),
            "--verdict",
            "redo",
            "--reason",
            "the hand is wrong",
            "--plan",
            str(plan_file),
            "--covered-by",
            "s02-cut1",
        )

        assert result.status == EXIT_USAGE
        assert "--covered-by keeps a take under an insert" in result.err

    def test_the_insert_needs_the_plan(self, review: ReviewCommand, take: Path) -> None:
        result = run(review, "--file", str(take), "--verdict", "pass", "--covered-by", "s02-cut1")

        assert result.status == EXIT_USAGE
        assert "give --plan too" in result.err
