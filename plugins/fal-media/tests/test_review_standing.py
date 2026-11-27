"""A run with no person at the keyboard: what the user allowed once clears a blocker a cut cuts."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from fal_cmd_docs import Result, run
from fal_journal_docs import JournalRig
from fal_ledger_docs import PutRows, budget_row, event, reserved
from fal_plan_docs import MakeFile
from fal_qc_docs import Fault, lay, record_of
from fal_review_docs import digest, fetched_rows
from falkit.command import EXIT_OK, EXIT_REFUSED, EXIT_USAGE
from falkit.journal_rows import Row
from falkit.journal_store import Journal
from falkit.ledger import Ledger
from falkit.metrics_file import Method, record_metrics
from falkit.qc_record import file_qc
from falkit.review_cli import ReviewCommand
from falkit.run_cli import RunCommand
from falkit.run_state import Approval, read_approvals

TAKE = b"ten seconds of a lamp room, the camera cuts to a close-up at once"
WORDS = 'trim up to 2.5 s off the head of a take that opens with a "cut", I do not want to see them'
# The cut the motion scan found in a take of 10.125 s, and the head a reviewer trimmed for it.
CUT = Fault("cut", "critical", tag="cut", timed=True, from_s=0.666667, to_s=0.708333)
LATE = Fault("flash", "critical", tag="cut", timed=True, from_s=4.0, to_s=4.1)
ENDING = Fault("morph", "critical", tag="morph", timed=True, from_s=9.5, to_s=10.0)
UNTIMED = Fault("support", "critical")
MINOR = Fault("sign", "major", evidence="the sign reads backwards")
State = Callable[..., Path]


@pytest.fixture
def take(make_file: MakeFile, put_rows: PutRows) -> Path:
    """A fetched take of 10.125 s, with the length its probe measured in the ledger."""
    file = make_file("generated/s03-redraw1-t1.mp4", TAKE)
    record = {"path": str(file), "name": file.name, "bytes": len(TAKE), "sha256": digest(TAKE)}
    probe = {"duration_s": 10.125, "frames": 243, "fps": 24.0, "width": 768, "height": 1366}
    put_rows(
        budget_row(50.0),
        reserved("toolu_1", 100.0, usd_reserved=2.0),
        event("pending", 101.0, tool_use_id="toolu_1", request_id="req-toolu_1"),
        event("fetched", 102.0, tool_use_id="toolu_1", files=[record | {"probe": probe}]),
        event("verified", 103.0, tool_use_id="toolu_1", usd_charged=1.0),
    )
    return file


@pytest.fixture
def state(make_file: MakeFile) -> Path:
    return make_file(
        ".mz/task/2026_11_06_fal_run_pilot/state.md", "schema_version: 2\nStatus: running\n"
    )


@pytest.fixture
def allowed(state: Path) -> Path:
    """The user's words recorded for both classes, as `falkit run allow` writes them."""
    command = RunCommand(lambda named: state, lambda: 1793900000.0)
    for cls in ("head_trim", "tail_trim"):
        done = run(command, "allow", "--class", cls, "--max-s", "2.5", "--words", WORDS)
        assert done.status == EXIT_OK, done.err
    return state


@pytest.fixture
def review(ledger: Ledger, journal: Journal, allowed: Path) -> ReviewCommand:
    return ReviewCommand(lambda: ledger, journal=lambda: journal, state=lambda named: allowed)


def flag(take: Path, journal_rig: JournalRig, *faults: Fault) -> None:
    lay(take, record_of("flag", *faults, sha256=digest(TAKE)))
    journal_rig.verdict(verdict="redo", by="judge", sha=digest(TAKE))


def standing(review: ReviewCommand, take: Path, cls: str, span: str, *more: str) -> Result:
    return run(
        review,
        "--file",
        str(take),
        "--verdict",
        "pass",
        "--standing",
        cls,
        "--use",
        span,
        *more,
    )


def decided(take: Path, journal: Journal) -> dict[str, tuple[str, str]]:
    found = file_qc(take, digest(TAKE), journal.read().rows)
    return {record.code: (record.disposition, record.decided_by) for record in found.records}


def verdicts(journal: Journal) -> list[Row]:
    return [
        row for row in journal.read().rows if row.kind == "verdict" and row.text("by") != "judge"
    ]


class TestRecordingTheWordsOfTheUser:
    def test_the_line_goes_into_the_state_and_reads_back_with_every_quote(
        self, allowed: Path
    ) -> None:
        text = allowed.read_text(encoding="utf-8")

        assert text.startswith("schema_version: 2\nStatus: running\n")
        got = read_approvals(allowed)
        assert sorted(got) == ["head_trim", "tail_trim"]
        assert (got["head_trim"].max_s, got["head_trim"].words) == (2.5, WORDS)
        assert got["head_trim"].at == "2026-11-05T17:33:20Z"

    def test_a_later_word_for_the_class_replaces_the_earlier_one(self, allowed: Path) -> None:
        command = RunCommand(lambda named: allowed, lambda: 1793900100.0)

        done = run(
            command, "allow", "--class", "head_trim", "--max-s", "1", "--words", "only a second"
        )

        assert done.out == f"replaced head_trim up to 1 s in {allowed}\n"
        got = read_approvals(allowed)
        assert (got["head_trim"].max_s, got["head_trim"].words) == (1.0, "only a second")
        assert got["tail_trim"].max_s == 2.5
        assert allowed.read_text(encoding="utf-8").count("Allow: head_trim") == 1

    def test_no_state_file_is_a_refusal_that_says_where_it_looked(self) -> None:
        command = RunCommand(lambda named: None)

        done = run(command, "allow", "--class", "head_trim", "--max-s", "2", "--words", "ok")

        assert done.status == EXIT_REFUSED
        assert "no run state was found under .mz/task" in done.err

    @pytest.mark.parametrize("limit", ["0", "-1", "nan", "inf", "two"])
    def test_a_limit_that_is_not_a_positive_number_is_a_usage_error(
        self, state: Path, limit: str
    ) -> None:
        command = RunCommand(lambda named: state)

        with pytest.raises(SystemExit) as stopped:
            run(command, "allow", "--class", "head_trim", "--max-s", limit, "--words", "ok")

        assert stopped.value.code == EXIT_USAGE
        assert state.read_text(encoding="utf-8") == "schema_version: 2\nStatus: running\n"

    def test_the_file_keeps_its_permissions(self, allowed: Path) -> None:
        allowed.chmod(0o640)
        command = RunCommand(lambda named: allowed, lambda: 1793900100.0)

        run(command, "allow", "--class", "tail_trim", "--max-s", "1", "--words", "less")

        assert allowed.stat().st_mode & 0o777 == 0o640

    def test_the_later_of_two_lines_for_a_class_stands(self, state: Path) -> None:
        early = Approval("head_trim", 1.0, "first", "2026-11-05T10:00:00Z")
        late = Approval("head_trim", 2.0, "second", "2026-11-05T11:00:00Z")
        state.write_text(f"{early.line()}\n{late.line()}\n", encoding="utf-8")

        assert read_approvals(state)["head_trim"].words == "second"

    @pytest.mark.parametrize(
        ("cls", "max_s", "words"),
        [
            ("head_cut", 1.0, "ok"),
            ("head_trim", 0.0, "ok"),
            ("head_trim", float("nan"), "ok"),
            ("head_trim", float("inf"), "ok"),
            ("head_trim", 1.0, ""),
            ("head_trim", 1.0, " "),
            ("head_trim", 1.0, "two\nlines"),
        ],
    )
    def test_an_approval_needs_a_class_a_positive_limit_and_words_on_one_line(
        self, cls: str, max_s: float, words: str
    ) -> None:
        with pytest.raises(ValueError, match=r"class must|max_s must|words must"):
            Approval(cls, max_s, words, "2026-11-05T10:00:00Z")

    def test_a_line_that_does_not_read_gives_no_approval(self, state: Path) -> None:
        state.write_text('Allow: head_trim, up to a lot s, "words" now\n', encoding="utf-8")

        assert read_approvals(state) == {}


class TestAStandingPassOfAHeadTrim:
    def test_the_blocker_the_cut_removes_is_cleared_as_the_users_pass_citing_the_words(
        self, review: ReviewCommand, journal: Journal, journal_rig: JournalRig, take: Path
    ) -> None:
        flag(take, journal_rig, CUT)

        done = standing(review, take, "head_trim", "0.75-10.1")

        assert done.status == EXIT_OK, done.err
        assert decided(take, journal) == {"cut": ("best_possible", "user")}
        [row] = verdicts(journal)
        assert row.fields["by"] == "user"
        assert row.fields["usable"] == [{"from_s": 0.75, "to_s": 10.1}]
        assert row.fields["codes"] == ["cut"]
        reason = str(row.fields["reason"])
        assert "standing approval" in reason
        assert WORDS in reason
        assert "cut 0.75 s" in reason
        assert WORDS in done.out

    def test_findings_the_cut_does_not_settle_stay_as_they_were(
        self, review: ReviewCommand, journal: Journal, journal_rig: JournalRig, take: Path
    ) -> None:
        flag(take, journal_rig, CUT, MINOR)

        done = standing(review, take, "head_trim", "0.75-10.1")

        assert done.status == EXIT_OK, done.err
        assert decided(take, journal) == {
            "cut": ("best_possible", "user"),
            "sign": ("open", "none"),
        }

    def test_the_reason_the_agent_gives_is_kept_beside_the_words(
        self, review: ReviewCommand, journal: Journal, journal_rig: JournalRig, take: Path
    ) -> None:
        flag(take, journal_rig, CUT)

        standing(review, take, "head_trim", "0.75-10.1", "--reason", "the cut is in the opening")

        assert str(verdicts(journal)[0].fields["reason"]).endswith("; the cut is in the opening")


class TestTheEdgesOfTheCut:
    def test_a_cut_of_exactly_what_the_user_allowed_is_fine(
        self, review: ReviewCommand, journal_rig: JournalRig, take: Path
    ) -> None:
        flag(take, journal_rig, CUT)

        assert standing(review, take, "head_trim", "2.5-10.125").status == EXIT_OK

    def test_a_blocker_that_ends_where_the_cut_ends_is_removed_by_it(
        self, review: ReviewCommand, journal_rig: JournalRig, take: Path
    ) -> None:
        flag(take, journal_rig, Fault("cut", "critical", tag="cut", from_s=0.5, to_s=0.75))

        assert standing(review, take, "head_trim", "0.75-10.1").status == EXIT_OK

    def test_a_blocker_that_starts_where_a_tail_cut_starts_is_removed_by_it(
        self, review: ReviewCommand, journal_rig: JournalRig, take: Path
    ) -> None:
        flag(take, journal_rig, Fault("morph", "critical", tag="morph", from_s=9.2, to_s=10.0))

        assert standing(review, take, "tail_trim", "0-9.2").status == EXIT_OK

    def test_a_blocker_that_begins_in_the_cut_and_ends_after_it_is_not_removed(
        self, review: ReviewCommand, journal_rig: JournalRig, take: Path
    ) -> None:
        flag(take, journal_rig, Fault("cut", "critical", tag="cut", from_s=0.5, to_s=1.0))

        done = standing(review, take, "head_trim", "0.75-10.1")

        assert done.status == EXIT_REFUSED
        assert "cut lies at 0.50 s to 1.00 s" in done.err

    def test_a_blocker_at_one_second_is_one_moment_not_a_stretch(
        self, review: ReviewCommand, journal_rig: JournalRig, take: Path
    ) -> None:
        flag(take, journal_rig, Fault("cut", "critical", tag="cut", from_s=0.5))

        assert standing(review, take, "head_trim", "0.75-10.1").status == EXIT_OK

    def test_a_tail_cut_that_also_cuts_the_head_is_refused(
        self, review: ReviewCommand, journal_rig: JournalRig, take: Path
    ) -> None:
        flag(take, journal_rig, ENDING)

        done = standing(review, take, "tail_trim", "1-9.2")

        assert done.status == EXIT_REFUSED
        assert "keeps the take to its start" in done.err

    def test_a_tail_cut_longer_than_the_user_allowed_is_refused(
        self, review: ReviewCommand, journal_rig: JournalRig, take: Path
    ) -> None:
        flag(take, journal_rig, ENDING)

        done = standing(review, take, "tail_trim", "0-7")

        assert done.status == EXIT_REFUSED
        assert "tail_trim up to 2.5 s, and this cut is 3.125 s" in done.err

    def test_a_tail_blocker_that_begins_before_the_cut_and_ends_after_its_start_is_not_removed(
        self, review: ReviewCommand, journal_rig: JournalRig, take: Path
    ) -> None:
        flag(take, journal_rig, Fault("morph", "critical", tag="morph", from_s=8.0, to_s=9.5))

        done = standing(review, take, "tail_trim", "0-9.2")

        assert done.status == EXIT_REFUSED
        assert "morph lies at 8.00 s to 9.50 s" in done.err

    def test_a_blocker_the_user_already_cleared_is_not_asked_of_the_cut(
        self, review: ReviewCommand, journal: Journal, journal_rig: JournalRig, take: Path
    ) -> None:
        flag(take, journal_rig, CUT, LATE)
        cleared = run(
            review, "--file", str(take), "--verdict", "pass", "--by", "user", "--code", "flash"
        )
        assert cleared.status == EXIT_OK, cleared.err

        done = standing(review, take, "head_trim", "0.75-10.1")

        assert done.status == EXIT_OK, done.err
        assert verdicts(journal)[-1].fields["codes"] == ["cut"]

    def test_a_take_the_ledger_holds_no_length_for_is_refused(
        self, review: ReviewCommand, journal_rig: JournalRig, put_rows: PutRows, make_file: MakeFile
    ) -> None:
        plain = make_file("generated/plain.png", b"a picture without a probe")
        put_rows(budget_row(50.0), *fetched_rows(plain, tool_use_id="toolu_2"))
        lay(plain, record_of("flag", CUT, sha256=digest(b"a picture without a probe")))

        done = standing(review, plain, "head_trim", "0.75-1")

        assert done.status == EXIT_REFUSED
        assert "the ledger holds no length for plain.png" in done.err

    def test_the_code_named_limits_what_the_cut_clears(
        self, review: ReviewCommand, journal: Journal, journal_rig: JournalRig, take: Path
    ) -> None:
        flag(take, journal_rig, CUT, LATE)

        done = standing(review, take, "head_trim", "0.75-10.1", "--code", "cut")

        assert done.status == EXIT_OK, done.err
        assert decided(take, journal) == {
            "cut": ("best_possible", "user"),
            "flash": ("open", "none"),
        }


class TestAStandingPassOfATailTrim:
    def test_a_blocker_in_the_last_seconds_is_cleared_by_cutting_them(
        self, review: ReviewCommand, journal: Journal, journal_rig: JournalRig, take: Path
    ) -> None:
        flag(take, journal_rig, ENDING)

        done = standing(review, take, "tail_trim", "0-9.2")

        assert done.status == EXIT_OK, done.err
        assert decided(take, journal) == {"morph": ("best_possible", "user")}


@pytest.mark.usefixtures("take")
class TestWhatStillStops:
    """Each refusal writes nothing: the take stays held for the user."""

    @pytest.fixture(autouse=True)
    def lay_flag(self, journal_rig: JournalRig, take: Path) -> None:
        self.rig, self.take = journal_rig, take

    def stops(
        self, review: ReviewCommand, journal: Journal, ledger: Ledger, cls: str, span: str, why: str
    ) -> None:
        before = ledger.path.read_bytes()

        done = standing(review, self.take, cls, span)

        assert done.status == EXIT_REFUSED
        assert why in done.err
        assert (ledger.path.read_bytes(), verdicts(journal)) == (before, [])

    def test_a_cut_longer_than_the_user_allowed(
        self, review: ReviewCommand, journal: Journal, ledger: Ledger
    ) -> None:
        flag(self.take, self.rig, CUT)

        self.stops(review, journal, ledger, "head_trim", "2.6-10.1", "up to 2.5 s")

    def test_a_blocker_the_cut_does_not_reach(
        self, review: ReviewCommand, journal: Journal, ledger: Ledger
    ) -> None:
        flag(self.take, self.rig, CUT, LATE)

        self.stops(
            review, journal, ledger, "head_trim", "0.75-10.1", "flash lies at 4.00 s to 4.10 s"
        )

    def test_a_blocker_with_no_time_to_tell_where_it_lies(
        self, review: ReviewCommand, journal: Journal, ledger: Ledger
    ) -> None:
        flag(self.take, self.rig, UNTIMED)

        self.stops(
            review,
            journal,
            ledger,
            "head_trim",
            "0.75-10.1",
            "support of s03-redraw1-t1.mp4 has no time",
        )

    def test_a_tail_trim_does_not_clear_a_blocker_in_the_head(
        self, review: ReviewCommand, journal: Journal, ledger: Ledger
    ) -> None:
        flag(self.take, self.rig, CUT)

        self.stops(review, journal, ledger, "tail_trim", "0-9.2", "cut lies at 0.67 s to 0.71 s")

    def test_a_head_trim_that_also_shortens_the_tail(
        self, review: ReviewCommand, journal: Journal, ledger: Ledger
    ) -> None:
        flag(self.take, self.rig, CUT)

        self.stops(review, journal, ledger, "head_trim", "0.75-5", "keeps the take to its end")

    def test_a_finding_the_user_sent_back_themselves(
        self, review: ReviewCommand, journal: Journal, ledger: Ledger
    ) -> None:
        flag(self.take, self.rig, CUT)
        self.rig.verdict(verdict="redo", by="user", sha=digest(TAKE), tags=["cut"])
        journal_rows = verdicts(journal)
        assert journal_rows, "the user's redo is in the journal"

        done = standing(review, self.take, "head_trim", "0.75-10.1")

        assert done.status == EXIT_REFUSED
        assert "the user sent back" in done.err

    def test_a_take_with_no_blocker_to_clear(
        self, review: ReviewCommand, journal: Journal, ledger: Ledger
    ) -> None:
        flag(self.take, self.rig, MINOR)

        self.stops(review, journal, ledger, "head_trim", "0.75-10.1", "has no blocker")

    def test_the_other_class_than_the_one_recorded(
        self, ledger: Ledger, journal: Journal, state: Path
    ) -> None:
        flag(self.take, self.rig, ENDING)
        only_head = RunCommand(lambda named: state, lambda: 1793900000.0)
        run(only_head, "allow", "--class", "head_trim", "--max-s", "2.5", "--words", WORDS)
        review = ReviewCommand(lambda: ledger, journal=lambda: journal, state=lambda named: state)

        self.stops(
            review, journal, ledger, "tail_trim", "0-9.2", "no standing approval for tail_trim"
        )

    def test_a_class_the_user_never_allowed(
        self, ledger: Ledger, journal: Journal, state: Path
    ) -> None:
        flag(self.take, self.rig, CUT)
        review = ReviewCommand(lambda: ledger, journal=lambda: journal, state=lambda named: state)

        self.stops(review, journal, ledger, "head_trim", "0.75-10.1", "no standing approval")

    def test_no_run_state_at_all(self, ledger: Ledger, journal: Journal) -> None:
        flag(self.take, self.rig, CUT)
        review = ReviewCommand(lambda: ledger, journal=lambda: journal, state=lambda named: None)

        self.stops(review, journal, ledger, "head_trim", "0.75-10.1", "no run state")


@pytest.mark.usefixtures("take")
class TestTheFlagsOfAStandingPass:
    @pytest.mark.parametrize(
        ("more", "complaint"),
        [
            (("--by", "user"), "--standing is the user's standing word"),
            (("--by", "agent"), "--standing is the user's standing word"),
        ],
    )
    def test_it_takes_no_by_of_its_own(
        self, review: ReviewCommand, take: Path, more: tuple[str, ...], complaint: str
    ) -> None:
        done = standing(review, take, "head_trim", "0.75-10.1", *more)

        assert done.status == EXIT_USAGE
        assert complaint in done.err

    def test_two_stretches_are_refused(self, review: ReviewCommand, take: Path) -> None:
        done = run(
            review,
            "--file",
            str(take),
            "--verdict",
            "pass",
            "--standing",
            "head_trim",
            *("--use", "0.75-5", "--use", "6-10"),
        )

        assert done.status == EXIT_USAGE
        assert "give one --use" in done.err

    def test_with_no_stretch_and_no_measured_window_it_is_refused(
        self, review: ReviewCommand, take: Path, journal_rig: JournalRig
    ) -> None:
        flag(take, journal_rig, CUT)

        done = run(review, "--file", str(take), "--verdict", "pass", "--standing", "head_trim")

        assert done.status == EXIT_REFUSED
        assert "has none: run `falkit measure window`" in done.err

    def test_with_no_stretch_the_head_is_cut_at_the_measured_window(
        self, review: ReviewCommand, take: Path, journal_rig: JournalRig, journal: Journal
    ) -> None:
        flag(take, journal_rig, CUT)
        window = {"window": {"from_s": 0.75, "to_s": 9.0}}
        record_metrics(take, digest(TAKE), {"window": window}, [Method("falkit-window", "start-1")])

        done = run(review, "--file", str(take), "--verdict", "pass", "--standing", "head_trim")

        assert done.status == EXIT_OK, done.err
        [row] = verdicts(journal)
        assert row.fields["usable"] == [{"from_s": 0.75, "to_s": 10.125}]

    def test_it_is_for_a_pass_only(self, review: ReviewCommand, take: Path) -> None:
        done = run(
            review,
            "--file",
            str(take),
            "--verdict",
            "redo",
            "--reason",
            "x",
            "--standing",
            "head_trim",
            "--use",
            "1-10",
        )

        assert done.status == EXIT_USAGE
        assert "give it with --verdict pass" in done.err
