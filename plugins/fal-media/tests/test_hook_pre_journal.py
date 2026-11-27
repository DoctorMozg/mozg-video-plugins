"""The Pre hook hands the exact input of every call it lets through to the journal.

A journal that fails must never block or fail a call; a call that is refused was never sent.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import ClassVar

import pytest
from fal_hook_docs import (
    SPEECH,
    TODAY,
    VIDEO,
    fal_payload,
    input_of,
    speech_call,
    toy_models,
    video_call,
)
from fal_hook_docs import tool_call as call_of
from fal_journal_docs import CALL, DiaryLock
from fal_ledger_docs import (
    NOON,
    BrokenLock,
    FakeClock,
    PutRows,
    budget_row,
    event,
    reserved,
    utc_day,
)
from fal_main_docs import Hook
from falkit.estimate import Estimator
from falkit.hook_io import ToolCall
from falkit.hook_pre import PreGuard
from falkit.journal_sent import Held, JournalSent, SentSink
from falkit.journal_store import Journal
from falkit.ledger import Ledger
from falkit.ledger_events import Event
from falkit.ledger_file import LedgerStorageError
from falkit.request_hash import input_sha256
from falkit.tools import ToolTable

LOGGER = "falkit.hook_pre"
FAL_KEY = "11111111-2222-3333-4444-555555555555:abcdef0123456789abcdef0123456789"
FIRST_FRAME = "https://v3.fal.media/files/zebra/first-frame.png"
LAST_FRAME = "https://v3.fal.media/files/zebra/last-frame.png"
PLATE = "https://v3.fal.media/files/zebra/plate.png"
PROMPT = "Start: the woman stands at the door. Action: she steps out. Camera: locked off."
STARTED = NOON - 120


class RaisingSink:
    """A journal that breaks in the way it is told to."""

    def __init__(self, error: Exception) -> None:
        self.error = error
        self.asked: list[Held] = []

    def record(self, held: Held) -> None:
        self.asked.append(held)
        raise self.error


def guard_with(ledger: Ledger, sink: SentSink | None) -> PreGuard:
    estimator = Estimator(toy_models(), today=lambda: TODAY)
    return PreGuard(ToolTable.load(), estimator, ledger, sent=sink)


@pytest.fixture
def guard(ledger: Ledger, journal: Journal) -> PreGuard:
    return guard_with(ledger, JournalSent(journal))


@pytest.fixture(autouse=True)
def funded(put_rows: PutRows) -> None:
    put_rows(budget_row())


def finished_take(call: ToolCall) -> list[Event]:
    """An identical call that already gave its file: another take of it is a question."""
    sha = input_sha256(input_of(call))
    return [
        reserved("toolu_old", STARTED, endpoint=VIDEO, input_sha256=sha, usd_reserved=2.1),
        event("completed", STARTED + 10, tool_use_id="toolu_old"),
        event("fetched", STARTED + 20, tool_use_id="toolu_old"),
    ]


def sent_rows(journal: Journal) -> list[dict[str, object]]:
    return [
        {"call": row.head.call, "endpoint": row.head.endpoint, **row.fields}
        for row in journal.read().rows
        if row.kind == "sent"
    ]


class TestAnAllowedCall:
    def test_the_exact_input_is_kept_with_the_call_id_and_the_endpoint(
        self, guard: PreGuard, journal: Journal
    ) -> None:
        call = video_call(
            tool_use_id="toolu_9",
            prompt=PROMPT,
            image_url=FIRST_FRAME,
            end_image_url=LAST_FRAME,
            image_urls=[PLATE, FIRST_FRAME],
            seed=42,
            generate_audio=False,
        )

        verdict = guard.judge(call)

        assert (verdict.decision, verdict.rule) == ("allow", "reserved")
        [row] = sent_rows(journal)
        assert row["call"] == "toolu_9"
        assert row["endpoint"] == VIDEO
        assert row["tool"] == "submit_job"
        assert row["input"] == input_of(call)

    def test_every_url_field_comes_through_as_it_was_sent(
        self, guard: PreGuard, journal: Journal
    ) -> None:
        urls: dict[str, object] = {
            "image_url": FIRST_FRAME,
            "end_image_url": LAST_FRAME,
            "image_urls": [PLATE],
        }

        guard.judge(video_call(image_url=FIRST_FRAME, end_image_url=LAST_FRAME, image_urls=[PLATE]))

        [row] = sent_rows(journal)
        sent = row["input"]
        assert isinstance(sent, dict)
        assert {name: sent[name] for name in urls} == urls

    def test_the_hash_is_the_one_the_ledger_holds_so_the_two_files_can_be_joined(
        self, guard: PreGuard, journal: Journal, ledger: Ledger
    ) -> None:
        call = video_call(prompt=PROMPT)

        guard.judge(call)

        [row] = sent_rows(journal)
        assert row["input_sha256"] == input_sha256(input_of(call))
        assert row["input_sha256"] == ledger.snapshot().entries[CALL].input_sha256

    def test_a_run_model_call_is_kept_as_one(self, guard: PreGuard, journal: Journal) -> None:
        guard.judge(speech_call(tool="run_model"))

        [row] = sent_rows(journal)
        assert (row["tool"], row["endpoint"]) == ("run_model", SPEECH)

    def test_the_row_carries_the_time_of_the_clock(
        self, guard: PreGuard, journal: Journal, clock: FakeClock
    ) -> None:
        clock.now = NOON + 5

        guard.judge(video_call())

        [row] = journal.read().rows
        assert row.t == NOON + 5

    def test_the_row_does_not_say_it_was_asked_when_nobody_was(
        self, guard: PreGuard, journal: Journal
    ) -> None:
        guard.judge(video_call())

        assert "asked" not in sent_rows(journal)[0]

    def test_the_input_in_the_journal_is_a_copy_the_call_does_not_share(
        self, guard: PreGuard, journal: Journal
    ) -> None:
        call = video_call(prompt=PROMPT)

        guard.judge(call)
        input_of(call)["prompt"] = "changed after the hook ran"

        assert sent_rows(journal)[0]["input"] != input_of(call)


class TestACallThatWasPutToThePerson:
    @pytest.fixture
    def a_take_exists(self, put_rows: PutRows) -> None:
        put_rows(*finished_take(video_call()))

    @pytest.mark.usefixtures("a_take_exists")
    def test_it_is_kept_and_says_it_was_asked(self, guard: PreGuard, journal: Journal) -> None:
        verdict = guard.judge(video_call(tool_use_id="toolu_new"))

        assert (verdict.decision, verdict.rule) == ("ask", "duplicate_finished")
        [row] = sent_rows(journal)
        assert (row["call"], row["asked"]) == ("toolu_new", True)

    @pytest.mark.usefixtures("a_take_exists")
    def test_asking_again_for_the_same_call_adds_no_second_row(
        self, guard: PreGuard, journal: Journal
    ) -> None:
        call = video_call(tool_use_id="toolu_new")

        first = guard.judge(call)
        second = guard.judge(call)

        assert (first.rule, second.rule) == ("duplicate_finished", "already_asked")
        assert len(sent_rows(journal)) == 1


class TestACallThatIsNotSent:
    def test_a_second_judgement_of_the_same_call_adds_no_second_row(
        self, guard: PreGuard, journal: Journal
    ) -> None:
        call = video_call()

        first = guard.judge(call)
        again = guard.judge(call)

        assert (first.rule, again.rule) == ("reserved", "already_reserved")
        assert len(sent_rows(journal)) == 1

    def test_a_call_that_breaks_a_cap_is_refused_and_not_kept(
        self, ledger: Ledger, journal: Journal, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(total=1.0, t=NOON - 10))
        guard = guard_with(ledger, JournalSent(journal))

        verdict = guard.judge(video_call())

        assert (verdict.decision, verdict.rule) == ("deny", "cap_total")
        assert not journal.path.exists()

    @pytest.mark.parametrize(
        ("call", "rule"),
        [
            (call_of("submit_job", {"endpoint_id": VIDEO}), "bad_input"),
            (
                call_of("submit_job", {"endpoint_id": "no/such", "input": {"x": 1}}),
                "unknown_endpoint",
            ),
            (video_call(image_url="@ref:s01"), "unresolved_form"),
        ],
        ids=["no input", "unknown endpoint", "unresolved form"],
    )
    def test_a_call_the_guard_denies_is_not_kept(
        self, guard: PreGuard, journal: Journal, call: ToolCall, rule: str
    ) -> None:
        verdict = guard.judge(call)

        assert (verdict.decision, verdict.rule) == ("deny", rule)
        assert not journal.path.exists()

    def test_a_copy_of_a_call_in_flight_is_refused_and_not_kept(
        self, guard: PreGuard, journal: Journal
    ) -> None:
        guard.judge(video_call(tool_use_id="toolu_a"))

        verdict = guard.judge(video_call(tool_use_id="toolu_b"))

        assert verdict.rule == "duplicate_in_flight"
        assert [row["call"] for row in sent_rows(journal)] == ["toolu_a"]

    @pytest.mark.parametrize("tool", ["check_job", "get_job_result", "get_pricing", "cancel_job"])
    def test_a_tool_that_spends_nothing_is_not_kept(
        self, guard: PreGuard, journal: Journal, tool: str
    ) -> None:
        guard.judge(call_of(tool, {"endpoint_id": VIDEO, "request_id": "r1"}))

        assert not journal.path.exists()

    def test_an_upload_is_not_kept(self, guard: PreGuard, journal: Journal) -> None:
        guard.judge(call_of("upload_file", {"prepare_upload": True, "file_name": "a.png"}))

        assert not journal.path.exists()

    def test_a_ledger_that_cannot_be_used_denies_the_call_and_keeps_nothing(
        self, fal_home: Path, clock: FakeClock, journal: Journal
    ) -> None:
        locked_out = Ledger(fal_home, clock=clock, lock=BrokenLock(), day_of=utc_day)
        stuck = guard_with(locked_out, JournalSent(journal))

        verdict = stuck.judge(video_call())

        assert verdict.rule == "ledger_unavailable"
        assert not journal.path.exists()


class TestAJournalThatBreaks:
    @pytest.mark.parametrize(
        "error",
        [
            OSError("disk full"),
            LedgerStorageError("cannot write to the journal"),
            RuntimeError("anything at all"),
            ValueError("a row that breaks the format"),
        ],
        ids=lambda error: type(error).__name__,
    )
    def test_the_call_is_still_allowed_and_still_reserved(
        self, ledger: Ledger, error: Exception
    ) -> None:
        broken = RaisingSink(error)

        verdict = guard_with(ledger, broken).judge(video_call())

        assert (verdict.decision, verdict.rule) == ("allow", "reserved")
        assert ledger.snapshot().entries[CALL].state == "reserved"
        assert len(broken.asked) == 1

    def test_the_failure_is_a_warning_in_the_log_and_names_the_call(
        self, ledger: Ledger, caplog: pytest.LogCaptureFixture
    ) -> None:
        guard = guard_with(ledger, RaisingSink(OSError("disk full")))

        with caplog.at_level(logging.WARNING, logger=LOGGER):
            guard.judge(video_call(tool_use_id="toolu_5"))

        [record] = [each for each in caplog.records if each.levelno == logging.WARNING]
        assert "toolu_5" in record.getMessage()
        assert record.exc_info is not None

    def test_a_question_to_the_person_is_still_asked(
        self, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(*finished_take(video_call()))
        guard = guard_with(ledger, RaisingSink(OSError("disk full")))

        verdict = guard.judge(video_call(tool_use_id="toolu_new"))

        assert (verdict.decision, verdict.rule) == ("ask", "duplicate_finished")

    def test_a_journal_whose_lock_never_frees_does_not_stop_the_call(
        self, ledger: Ledger, fal_home: Path, clock: FakeClock
    ) -> None:
        stuck = Journal(fal_home, clock=clock, lock=BrokenLock())

        verdict = guard_with(ledger, JournalSent(stuck)).judge(video_call())

        assert verdict.rule == "reserved"
        assert not stuck.path.exists()

    def test_a_journal_file_that_is_a_folder_does_not_stop_the_call(
        self, ledger: Ledger, journal: Journal
    ) -> None:
        journal.path.mkdir(parents=True)

        verdict = guard_with(ledger, JournalSent(journal)).judge(video_call())

        assert verdict.rule == "reserved"

    def test_an_input_too_big_for_one_row_does_not_stop_the_call(
        self, guard: PreGuard, journal: Journal
    ) -> None:
        verdict = guard.judge(video_call(extra=[{"note": "x" * 100} for _ in range(5000)]))

        assert verdict.rule == "reserved"
        assert sent_rows(journal) == []

    def test_a_guard_with_no_journal_at_all_works_as_before_and_says_nothing(
        self, ledger: Ledger, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING, logger=LOGGER):
            verdict = guard_with(ledger, None).judge(video_call())

        assert verdict.rule == "reserved"
        assert caplog.records == []


class TestWhenTheRowIsWritten:
    def test_the_ledger_lock_is_let_go_before_the_journal_lock_is_taken(
        self, fal_home: Path, clock: FakeClock
    ) -> None:
        diary: list[str] = []
        ledger = Ledger(fal_home, clock=clock, lock=DiaryLock("ledger", diary), day_of=utc_day)
        journal = Journal(fal_home, clock=clock, lock=DiaryLock("journal", diary))

        guard_with(ledger, JournalSent(journal)).judge(video_call())

        assert diary == ["ledger taken", "ledger given back", "journal taken", "journal given back"]

    def test_the_row_is_written_after_the_reservation(
        self, guard: PreGuard, journal: Journal, ledger: Ledger
    ) -> None:
        guard.judge(video_call())

        [row] = journal.read().rows
        assert row.t >= ledger.snapshot().entries[CALL].started_at


class TestNoCredentialReachesTheJournal:
    def test_an_authorization_header_and_a_key_in_the_input_are_masked(
        self, guard: PreGuard, journal: Journal
    ) -> None:
        call = video_call(
            prompt=f"{PROMPT} Authorization: Bearer abcdef0123456789",
            headers={"Authorization": f"Key {FAL_KEY}", "X-Api-Key": FAL_KEY},
            api_key=FAL_KEY,
            image_url="https://bucket.example.com/up/a.png?X-Amz-Signature=deadbeef",
        )

        verdict = guard.judge(call)

        assert verdict.rule == "reserved"
        text = journal.path.read_text(encoding="utf-8")
        assert FAL_KEY not in text
        assert "abcdef0123456789" not in text
        assert "deadbeef" not in text
        assert PROMPT in text

    def test_the_masked_row_still_names_the_hash_of_the_real_input(
        self, guard: PreGuard, journal: Journal
    ) -> None:
        call = video_call(api_key=FAL_KEY)

        guard.judge(call)

        [row] = sent_rows(journal)
        assert row["input_sha256"] == input_sha256(input_of(call))
        sent = row["input"]
        assert isinstance(sent, dict)
        assert sent["api_key"] == "***"


@pytest.mark.usefixtures("frozen_calendar")
class TestThroughTheHookCommand:
    ARGUMENTS: ClassVar[dict[str, object]] = {
        "endpoint_id": "bytedance/seedance-2.5/text-to-video",
        "input": {"prompt": PROMPT, "duration": 5},
    }

    def test_a_billable_call_leaves_its_input_in_the_journal_of_the_home(
        self, hook: Hook, journal: Journal
    ) -> None:
        ran = hook(fal_payload("pre", "submit_job", self.ARGUMENTS, "toolu_77"))

        assert ran.code == 0
        [row] = sent_rows(journal)
        assert (row["call"], row["input"]) == ("toolu_77", self.ARGUMENTS["input"])

    def test_the_journal_file_is_private_to_the_user(self, hook: Hook, journal: Journal) -> None:
        hook(fal_payload("pre", "submit_job", self.ARGUMENTS, "toolu_77"))

        assert journal.path.stat().st_mode & 0o777 == 0o600

    def test_a_journal_that_cannot_be_written_does_not_block_the_hook(
        self, hook: Hook, journal: Journal, ledger: Ledger
    ) -> None:
        journal.path.mkdir(parents=True)

        ran = hook(fal_payload("pre", "submit_job", self.ARGUMENTS, "toolu_77"))

        assert ran.code == 0
        assert '"permissionDecision":"allow"' in ran.out
        assert ledger.snapshot().entries["toolu_77"].state == "reserved"

    def test_a_call_the_hook_refuses_leaves_no_journal(
        self, hook: Hook, journal: Journal, ledger: Ledger
    ) -> None:
        ledger.path.unlink()

        ran = hook(fal_payload("pre", "submit_job", self.ARGUMENTS, "toolu_77"))

        assert '"permissionDecision":"deny"' in ran.out
        assert not journal.path.exists()
