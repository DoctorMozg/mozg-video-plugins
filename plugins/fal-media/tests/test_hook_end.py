"""The end of a session frees the holds of the questions it put and never saw answered."""

from __future__ import annotations

import logging
import sys
import time
from pathlib import Path

import pytest
from fal_hook_docs import SESSION_ID, fal_payload, session_end_payload, video_call
from fal_ledger_docs import (
    ENDPOINT,
    NOON,
    BrokenLock,
    FakeClock,
    PutRaw,
    PutRows,
    budget_row,
    event,
    reserved,
    rows_of,
    utc_day,
)
from fal_main_docs import Hook
from falkit import hook_main
from falkit.config import LOCK_NAME, RESERVATION_TTL_SECONDS, SESSION_END_LOCK_SECONDS
from falkit.hook_end import SessionReleaser, release_reason
from falkit.hook_io import SessionEnd
from falkit.hook_pre import PreGuard
from falkit.ledger import Ledger
from falkit.ledger_events import Event
from falkit.ledger_file import FileLock, LockTimeoutError
from falkit.ledger_state import LedgerState

LOGGER = "falkit.hook_end"
ENDING = SessionEnd(SESSION_ID, "other")
OTHER_SESSION = "sess-2"
HELD_USD = 2.1
FREED = "released at session end (other): the question put to the person got no answer"
# Ids the ledger writes with escapes: ASCII JSON spells out quotes, controls and other letters.
ESCAPED_SESSIONS = [
    pytest.param("сессия-1", id="cyrillic"),
    pytest.param("clip 🎬 one", id="beyond the basic plane"),
    pytest.param('say "hi"', id="quotes"),
    pytest.param("C:\\work\\film", id="backslashes"),
    pytest.param("tab\tand\nbreak", id="control characters"),
    pytest.param("line\u2028separator", id="a line separator"),
]
# The session a question was put in, and an ended session whose id only resembles it.
LOOKALIKE_SESSIONS = [
    pytest.param(SESSION_ID, "sess", id="a shorter id"),
    pytest.param(SESSION_ID, "sess-10", id="a longer id"),
    pytest.param("сессия-1", "сессия-2", id="another cyrillic id"),
    pytest.param('say "hi"', "say ", id="the id up to a quote"),
    pytest.param("C:\\work", "C:", id="the id up to a backslash"),
]


def asked(
    tool_use_id: str = "toolu_1", session: str | None = SESSION_ID, t: float = NOON - 60
) -> Event:
    """The reservation that a question to the person leaves behind."""
    return reserved(tool_use_id, t, asked=True, session=session, usd_reserved=HELD_USD)


def later(kind: str, tool_use_id: str = "toolu_1", **fields: object) -> Event:
    """A row about a call, written after its question."""
    return event(kind, NOON - 30, tool_use_id=tool_use_id, **fields)


def released_rows(ledger: Ledger) -> list[Event]:
    return [row for row in rows_of(ledger.path) if row.kind == "released"]


def own_records(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [record.getMessage() for record in caplog.records if record.name == LOGGER]


@pytest.fixture
def releaser(ledger: Ledger) -> SessionReleaser:
    return SessionReleaser(ledger)


@pytest.fixture
def one_question(put_rows: PutRows) -> None:
    """A budget and one question of the session that nobody answered."""
    put_rows(budget_row(50.0), asked())


@pytest.fixture
def untouchable(
    fal_home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> SessionReleaser:
    """A releaser whose lock cannot be taken and whose ledger must not be replayed."""

    def refuse(cls: type[LedgerState], data: bytes) -> LedgerState:
        raise AssertionError("the ledger was replayed")

    monkeypatch.setattr(LedgerState, "replay", classmethod(refuse))
    return SessionReleaser(Ledger(fal_home, clock=clock, lock=BrokenLock(), day_of=utc_day))


class TestFreeingTheHold:
    @pytest.mark.usefixtures("one_question")
    def test_a_question_nobody_answered_is_freed(
        self, releaser: SessionReleaser, ledger: Ledger
    ) -> None:
        freed = releaser.release(ENDING)

        entry = ledger.snapshot().entries["toolu_1"]
        assert freed == ("toolu_1",)
        assert (entry.state, entry.settled_usd, entry.released_unchecked) == ("released", 0.0, True)

    @pytest.mark.usefixtures("one_question")
    def test_the_row_says_that_the_session_ended_and_how(
        self, releaser: SessionReleaser, ledger: Ledger
    ) -> None:
        releaser.release(SessionEnd(SESSION_ID, "logout"))

        [row] = released_rows(ledger)
        assert row.text("tool_use_id") == "toolu_1"
        assert row.flag("at_session_end") is True
        assert row.text("reason") == (
            "released at session end (logout): the question put to the person got no answer"
        )

    @pytest.mark.usefixtures("one_question")
    def test_the_call_stays_in_the_ledger_with_the_amount_it_held(
        self, releaser: SessionReleaser, ledger: Ledger
    ) -> None:
        releaser.release(ENDING)

        entry = ledger.snapshot().entries["toolu_1"]
        assert (entry.usd_reserved, entry.asked, entry.session) == (HELD_USD, True, SESSION_ID)
        assert entry.reason == FREED

    @pytest.mark.usefixtures("one_question")
    def test_the_budget_stops_counting_the_hold(
        self, releaser: SessionReleaser, ledger: Ledger
    ) -> None:
        with ledger.locked() as session:
            held_before = session.spend().window.usd

        releaser.release(ENDING)

        with ledger.locked() as session:
            held_after = session.spend().window.usd
        assert (held_before, held_after) == (HELD_USD, 0.0)

    def test_an_identical_call_is_asked_about_again_instead_of_refused(
        self, guard: PreGuard, releaser: SessionReleaser, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0, confirm_above_usd=2.0))
        guard.judge(video_call(tool_use_id="toolu_1"))
        refused = guard.judge(video_call(tool_use_id="toolu_2"))

        releaser.release(ENDING)
        again = guard.judge(video_call(tool_use_id="toolu_3"))

        assert (refused.decision, refused.rule) == ("deny", "duplicate_in_flight")
        assert (again.decision, again.rule) == ("ask", "confirm")

    def test_the_end_is_dated_by_the_ledger_clock(
        self,
        guard: PreGuard,
        releaser: SessionReleaser,
        ledger: Ledger,
        put_rows: PutRows,
        clock: FakeClock,
    ) -> None:
        put_rows(budget_row(50.0, confirm_above_usd=2.0))
        guard.judge(video_call(tool_use_id="toolu_1"))
        clock.now += 30

        releaser.release(ENDING)

        assert ledger.snapshot().entries["toolu_1"].ended_at == NOON + 30

    def test_a_question_that_became_an_orphan_is_freed_too(
        self, releaser: SessionReleaser, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(asked(), later("orphaned", reason="no reply within 180 s"))

        freed = releaser.release(ENDING)

        assert freed == ("toolu_1",)
        assert ledger.snapshot().entries["toolu_1"].state == "released"

    def test_a_question_older_than_the_wait_is_freed_before_it_is_marked_an_orphan(
        self, releaser: SessionReleaser, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(asked(t=NOON - 10 * RESERVATION_TTL_SECONDS))

        freed = releaser.release(ENDING)

        assert freed == ("toolu_1",)
        assert [row.kind for row in rows_of(ledger.path)] == ["reserved", "released"]

    def test_every_open_question_of_the_session_is_freed_in_the_order_of_the_ledger(
        self, releaser: SessionReleaser, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(asked("toolu_b"), asked("toolu_x", session=OTHER_SESSION), asked("toolu_a"))

        freed = releaser.release(ENDING)

        assert freed == ("toolu_b", "toolu_a")
        assert [row.text("tool_use_id") for row in released_rows(ledger)] == ["toolu_b", "toolu_a"]

    @pytest.mark.usefixtures("one_question")
    def test_a_second_end_of_the_same_session_frees_nothing_more(
        self, releaser: SessionReleaser, ledger: Ledger
    ) -> None:
        releaser.release(ENDING)

        again = releaser.release(ENDING)

        assert again == ()
        assert len(released_rows(ledger)) == 1


def history(*rows: Event, first: Event | None = None) -> list[Event]:
    """What the ledger holds of one call: its reservation, then the rows that followed."""
    return [asked() if first is None else first, *rows]


NOT_AN_OPEN_QUESTION = [
    pytest.param(history(first=asked(session=OTHER_SESSION)), id="a question of another session"),
    pytest.param(history(first=asked(session=None)), id="a question with no session on it"),
    pytest.param(
        history(first=reserved("toolu_1", NOON - 60, session=SESSION_ID)),
        id="a reservation that no question was put for",
    ),
    pytest.param(
        history(later("pending", request_id="req-1")), id="a call that was approved and submitted"
    ),
    pytest.param(history(later("completed")), id="a call that finished"),
    pytest.param(
        history(later("failed", phase="call", error={"kind": "server"})), id="a call that failed"
    ),
    pytest.param(history(later("cancelled")), id="a call that was cancelled"),
    pytest.param(
        history(later("released", reason="not on the dashboard")), id="a hold the person freed"
    ),
    pytest.param(
        history(later("released", reason="x", at_session_end=True)),
        id="a hold that an earlier end freed",
    ),
    pytest.param(
        history(later("orphaned", reason="x"), later("settled", usd=2.1)),
        id="an orphan that the person confirmed as billed",
    ),
    pytest.param(history(later("settled", usd=0)), id="a question that the person settled"),
]


class TestWhatStaysAsItIs:
    @pytest.mark.parametrize("rows", NOT_AN_OPEN_QUESTION)
    def test_a_call_that_is_not_an_open_question_of_the_session_is_left_alone(
        self, releaser: SessionReleaser, ledger: Ledger, put_rows: PutRows, rows: list[Event]
    ) -> None:
        put_rows(budget_row(50.0), *rows)
        before = ledger.path.read_bytes()

        freed = releaser.release(ENDING)

        assert freed == ()
        assert ledger.path.read_bytes() == before

    def test_the_questions_of_other_sessions_keep_their_holds_beside_a_freed_one(
        self, releaser: SessionReleaser, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(asked("toolu_x", session=OTHER_SESSION), asked("toolu_a"))

        releaser.release(ENDING)

        entries = ledger.snapshot().entries
        assert (entries["toolu_x"].state, entries["toolu_a"].state) == ("reserved", "released")


class TestNothingToFree:
    def test_a_session_that_never_used_fal_leaves_no_folder_and_takes_no_lock(
        self, untouchable: SessionReleaser, fal_home: Path
    ) -> None:
        freed = untouchable.release(ENDING)

        assert freed == ()
        assert not fal_home.exists()

    def test_an_empty_ledger_is_not_written_locked_or_replayed(
        self, untouchable: SessionReleaser, ledger: Ledger, put_raw: PutRaw
    ) -> None:
        put_raw(b"")

        assert untouchable.release(ENDING) == ()
        assert ledger.path.read_bytes() == b""

    def test_a_ledger_with_no_question_in_it_is_not_written(
        self, releaser: SessionReleaser, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0))
        before = ledger.path.read_bytes()

        assert releaser.release(ENDING) == ()
        assert ledger.path.read_bytes() == before


class TestALookAtTheBytesFirst:
    @pytest.mark.parametrize(("written", "ended"), LOOKALIKE_SESSIONS)
    def test_a_ledger_without_the_session_is_answered_without_the_lock_or_a_replay(
        self,
        untouchable: SessionReleaser,
        ledger: Ledger,
        put_rows: PutRows,
        written: str,
        ended: str,
    ) -> None:
        put_rows(budget_row(50.0), asked(session=written))
        before = ledger.path.read_bytes()

        assert untouchable.release(SessionEnd(ended, "other")) == ()
        assert ledger.path.read_bytes() == before

    def test_the_id_inside_another_text_of_a_row_is_no_sign_of_the_session(
        self, untouchable: SessionReleaser, put_rows: PutRows
    ) -> None:
        mention = event("note", NOON, text=f'"session":"{SESSION_ID}"')
        put_rows(asked(session=OTHER_SESSION), mention)

        assert untouchable.release(ENDING) == ()

    @pytest.mark.parametrize("session", ESCAPED_SESSIONS)
    def test_a_question_of_a_session_whose_id_is_written_with_escapes_is_freed(
        self, releaser: SessionReleaser, put_rows: PutRows, session: str
    ) -> None:
        put_rows(budget_row(50.0), asked(session=session), asked("toolu_2", session=OTHER_SESSION))

        assert releaser.release(SessionEnd(session, "other")) == ("toolu_1",)


class TestALedgerThatCannotBeTrusted:
    @pytest.mark.parametrize(
        "damage",
        [
            pytest.param(b"not a row\n", id="a bad line"),
            pytest.param(b'{"v":1,"ki', id="a cut-off last row"),
        ],
    )
    def test_nothing_is_written_beside_the_damage_and_the_hold_stays_counted(
        self,
        releaser: SessionReleaser,
        ledger: Ledger,
        put_rows: PutRows,
        put_raw: PutRaw,
        caplog: pytest.LogCaptureFixture,
        damage: bytes,
    ) -> None:
        put_rows(budget_row(50.0), asked())
        put_raw(damage)
        before = ledger.path.read_bytes()

        with caplog.at_level(logging.WARNING, logger=LOGGER):
            freed = releaser.release(ENDING)

        assert freed == ()
        assert ledger.path.read_bytes() == before
        assert own_records(caplog) == [
            "the ledger is damaged or cut off, so no hold of the ended session is freed"
        ]

    def test_a_lock_that_stays_taken_fails_loudly_and_writes_nothing(
        self, fal_home: Path, clock: FakeClock, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), asked())
        before = ledger.path.read_bytes()
        stuck = Ledger(fal_home, clock=clock, lock=BrokenLock(), day_of=utc_day)

        with pytest.raises(LockTimeoutError, match="held by another process"):
            SessionReleaser(stuck).release(ENDING)

        assert ledger.path.read_bytes() == before


class TestTheWords:
    @pytest.mark.parametrize(
        ("reason", "text"),
        [
            (None, "released at session end: the question put to the person got no answer"),
            (
                "clear",
                "released at session end (clear): the question put to the person got no answer",
            ),
            (
                "выход",
                "released at session end (выход): the question put to the person got no answer",
            ),
        ],
    )
    def test_the_reason_for_the_end_is_named_when_there_is_one(
        self, reason: str | None, text: str
    ) -> None:
        assert release_reason(SessionEnd(SESSION_ID, reason)) == text

    def test_a_reason_that_runs_on_is_cut(self) -> None:
        text = release_reason(SessionEnd(SESSION_ID, "x" * 500))

        assert len(text) < 140
        assert text.startswith("released at session end (xxx")

    def test_a_reason_with_line_breaks_stays_on_one_line(self) -> None:
        assert "\n" not in release_reason(SessionEnd(SESSION_ID, "a\nb\tc"))


class TestTheLog:
    @pytest.mark.usefixtures("one_question")
    def test_each_hold_that_is_freed_is_logged_with_its_endpoint(
        self, releaser: SessionReleaser, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, logger=LOGGER):
            releaser.release(ENDING)

        assert own_records(caplog) == [f"freed the hold of toolu_1 ({ENDPOINT})"]

    def test_nothing_is_logged_when_there_is_nothing_to_free(
        self, releaser: SessionReleaser, put_rows: PutRows, caplog: pytest.LogCaptureFixture
    ) -> None:
        put_rows(budget_row(50.0))

        with caplog.at_level(logging.DEBUG, logger=LOGGER):
            releaser.release(ENDING)

        assert own_records(caplog) == []


class TestTheInput:
    @pytest.mark.parametrize("ending", [None, SESSION_ID, {"session_id": SESSION_ID}, 5])
    def test_what_is_no_session_end_is_refused(
        self, releaser: SessionReleaser, ending: object
    ) -> None:
        with pytest.raises(ValueError, match=r"^ending must be a SessionEnd, got "):
            releaser.release(ending)  # type: ignore[arg-type]


class TestAsTheHookRuns:
    END = session_end_payload()

    @pytest.mark.usefixtures("one_question")
    def test_the_hold_is_freed_and_nothing_is_said(self, hook: Hook, ledger: Ledger) -> None:
        ran = hook(self.END, "end")

        assert (ran.code, ran.out, ran.err) == (0, "", "")
        assert ledger.snapshot().entries["toolu_1"].state == "released"

    @pytest.mark.usefixtures("one_question")
    def test_the_reason_of_the_end_reaches_the_row(self, hook: Hook, ledger: Ledger) -> None:
        hook(session_end_payload(reason="prompt_input_exit"), "end")

        [row] = released_rows(ledger)
        assert "(prompt_input_exit)" in row.text("reason")

    @pytest.mark.usefixtures("one_question")
    def test_another_session_ending_frees_nothing(self, hook: Hook, ledger: Ledger) -> None:
        before = ledger.path.read_bytes()

        ran = hook(session_end_payload(OTHER_SESSION), "end")

        assert (ran.code, ran.err) == (0, "")
        assert ledger.path.read_bytes() == before

    def test_a_machine_that_never_ran_fal_gets_no_folder_and_no_log(
        self, hook: Hook, fal_home: Path
    ) -> None:
        ran = hook(self.END, "end")

        assert (ran.code, ran.out, ran.err) == (0, "", "")
        assert not fal_home.exists()

    def test_a_folder_without_a_ledger_gets_no_ledger_and_no_lock(
        self, hook: Hook, fal_home: Path
    ) -> None:
        fal_home.mkdir(parents=True)

        hook(self.END, "end")

        assert sorted(path.name for path in fal_home.iterdir()) == ["hook.log"]

    @pytest.mark.usefixtures("one_question")
    def test_the_hold_that_is_freed_is_in_the_hook_log(self, hook: Hook, fal_home: Path) -> None:
        hook(self.END, "end")

        log = (fal_home / "hook.log").read_text(encoding="utf-8")
        assert f"freed the hold of toolu_1 ({ENDPOINT})" in log

    @pytest.mark.parametrize(
        ("raw", "why"),
        [
            pytest.param(b"", "the hook input is not valid JSON", id="nothing"),
            pytest.param(b"{", "the hook input is not valid JSON", id="not JSON"),
            pytest.param(b"[]", "must be a JSON object", id="not an object"),
            pytest.param(
                b'{"reason": "other"}', "the hook input has no session_id", id="no session"
            ),
            pytest.param(
                b'{"session_id": "s", "hook_event_name": "Stop"}',
                "expected a SessionEnd input, got the event 'Stop'",
                id="another event",
            ),
        ],
    )
    def test_an_input_that_cannot_be_read_is_told_and_the_holds_stay_counted(
        self, hook: Hook, raw: bytes, why: str
    ) -> None:
        ran = hook(raw, "end")

        assert (ran.code, ran.out) == (2, "")
        assert why in ran.err
        assert "could not free the unanswered questions of this session" in ran.err
        assert "Their holds stay counted" in ran.err

    @pytest.mark.usefixtures("one_question")
    def test_a_lock_held_by_another_process_ends_in_a_message_not_in_a_long_wait(
        self, hook: Hook, fal_home: Path, ledger: Ledger, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(hook_main, "SESSION_END_LOCK_SECONDS", 0.05)
        before = ledger.path.read_bytes()

        with FileLock(fal_home / LOCK_NAME).hold():
            started = time.monotonic()
            ran = hook(self.END, "end")
            waited = time.monotonic() - started

        assert waited < 2.0
        assert (ran.code, ran.out) == (2, "")
        assert "LockTimeoutError" in ran.err
        assert f"`falkit orphans` lists them once {RESERVATION_TTL_SECONDS:g} s old" in ran.err
        assert ledger.path.read_bytes() == before

    def test_the_wait_for_the_lock_fits_in_what_claude_code_gives_a_session_end(self) -> None:
        assert 0 < SESSION_END_LOCK_SECONDS < 1.5

    def test_a_relative_data_folder_is_told(self, hook: Hook) -> None:
        ran = hook(self.END, "end", env={"FAL_MEDIA_HOME": "relative/folder"})

        assert ran.code == 2
        assert "FAL_MEDIA_HOME must be an absolute path" in ran.err

    def test_the_question_of_a_session_whose_id_is_written_with_escapes_is_freed(
        self, hook: Hook, ledger: Ledger, put_rows: PutRows
    ) -> None:
        session = 'сессия "🎬"'
        put_rows(budget_row(50.0), asked(session=session))

        ran = hook(session_end_payload(session), "end")

        assert (ran.code, ran.err) == (0, "")
        assert ledger.snapshot().entries["toolu_1"].state == "released"


class TestACodeModuleThatWillNotLoad:
    @pytest.mark.parametrize(
        ("mode", "payload", "module", "told"),
        [
            pytest.param(
                "pre",
                fal_payload("pre", "check_job"),
                "falkit.hook_pre",
                "fal-media guard failed (ModuleNotFoundError: ",
                id="pre",
            ),
            pytest.param(
                "post",
                fal_payload("post", "check_job"),
                "falkit.hook_post",
                "fal-media could not record this fal call (ModuleNotFoundError: ",
                id="post",
            ),
            pytest.param(
                "fail",
                fal_payload("fail", "check_job"),
                "falkit.hook_post",
                "fal-media could not record this fal call (ModuleNotFoundError: ",
                id="fail",
            ),
            pytest.param(
                "end",
                session_end_payload(),
                "falkit.hook_end",
                "fal-media could not free the unanswered questions of this session "
                "(ModuleNotFoundError: ",
                id="end",
            ),
        ],
    )
    def test_each_mode_still_exits_2_and_says_why(
        self,
        hook: Hook,
        monkeypatch: pytest.MonkeyPatch,
        mode: str,
        payload: dict[str, object],
        module: str,
        told: str,
    ) -> None:
        # Each mode imports its code when it runs, so the failure comes from inside the hook.
        monkeypatch.setitem(sys.modules, module, None)

        ran = hook(payload, mode)

        assert (ran.code, ran.out) == (2, "")
        assert ran.err.startswith(told)
        assert module in ran.err
