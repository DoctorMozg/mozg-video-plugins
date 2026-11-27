"""Readings: a value or a problem, never an escaped exception."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterator

import pytest
from conftest import BUILD
from dvrkit.errors import ResolveError
from dvrkit.guard_config import ConfigError
from dvrkit.readings import (
    Read,
    ResolveFacts,
    Silent,
    Unread,
    attempt,
    attempt_within,
    read_facts,
    value_of,
)
from dvrkit.traps import LedgerError
from resolve_fakes import FakeManager, FakeResolve, as_api

NO_NUMBERS = [True, False, "5", None]


def raising(error: BaseException) -> Callable[[], int]:
    def action() -> int:
        raise error

    return action


@pytest.fixture
def stuck() -> Iterator[Callable[[], int]]:
    """An action that blocks until the test ends, like a call into a frozen Resolve."""
    release = threading.Event()

    def action() -> int:
        # Bounded, so a test that forgets to end cannot hang the whole run.
        release.wait(10)
        return 1

    yield action
    release.set()


class TestValues:
    def test_a_value_comes_back_wrapped(self) -> None:
        assert attempt("answer", lambda: 42) == Read(42)

    @pytest.mark.parametrize("value", [0, "", [], False, ()], ids=repr)
    def test_a_falsy_value_is_still_a_value(self, value: object) -> None:
        assert attempt("falsy", lambda: value) == Read(value)

    def test_the_action_runs_once(self) -> None:
        calls: list[int] = []

        attempt("count", lambda: calls.append(1))

        assert calls == [1]


class TestExpectedFailures:
    @pytest.mark.parametrize(
        "error",
        [
            ResolveError("Resolve did not answer"),
            ConfigError("config.json is not valid JSON"),
            LedgerError("the ledger is not valid JSON"),
            FileNotFoundError("no such file"),
            PermissionError("denied"),
        ],
        ids=["resolve", "config", "ledger", "missing file", "permission"],
    )
    def test_the_message_becomes_the_problem(
        self, error: Exception, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING):
            reading = attempt("thing", raising(error))

        assert reading == Unread(str(error))
        assert "could not read thing" in caplog.text
        assert all(record.exc_info is None for record in caplog.records)

    def test_an_error_without_a_message_still_says_what_it_was(self) -> None:
        assert attempt("thing", raising(ResolveError())) == Unread("ResolveError")


class TestUnexpectedFailures:
    def test_a_bug_is_reported_with_its_type_and_logged_with_a_traceback(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.ERROR):
            reading = attempt("thing", raising(KeyError("page")))

        assert reading == Unread("unexpected KeyError: 'page'")
        assert caplog.records[0].exc_info is not None

    @pytest.mark.parametrize("signal", [KeyboardInterrupt, SystemExit])
    def test_a_request_to_stop_is_not_swallowed(self, signal: type[BaseException]) -> None:
        with pytest.raises(signal):
            attempt("thing", raising(signal()))


class TestValueOf:
    def test_a_read_gives_its_value(self) -> None:
        assert value_of(Read(42)) == 42

    @pytest.mark.parametrize("value", [0, "", [], False, ()], ids=repr)
    def test_a_falsy_value_is_still_a_value(self, value: object) -> None:
        assert value_of(Read(value)) == value

    @pytest.mark.parametrize("reading", [Unread("no"), Silent("frozen")], ids=["unread", "silent"])
    def test_a_failed_read_gives_none(self, reading: Unread) -> None:
        assert value_of(reading) is None


class TestAttemptWithin:
    def test_an_answer_that_comes_in_time_is_returned_as_attempt_would(self) -> None:
        assert attempt_within("answer", 5, lambda: 42) == Read(42)

    @pytest.mark.parametrize("value", [0, "", [], False, ()], ids=repr)
    def test_a_falsy_value_is_still_a_value(self, value: object) -> None:
        assert attempt_within("falsy", 5, lambda: value) == Read(value)

    def test_an_expected_failure_is_a_problem_and_not_silence(self) -> None:
        reading = attempt_within("thing", 5, raising(ResolveError("Resolve did not answer")))

        assert reading == Unread("Resolve did not answer")
        assert not isinstance(reading, Silent)

    def test_a_bug_is_reported_with_its_type(self) -> None:
        assert attempt_within("thing", 5, raising(KeyError("page"))) == Unread(
            "unexpected KeyError: 'page'"
        )

    def test_a_call_that_never_returns_gives_silence_once_the_time_is_up(
        self, stuck: Callable[[], int], caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.ERROR):
            reading = attempt_within("Resolve", 0.05, stuck)

        assert reading == Silent("no answer within 0.05 s")
        assert "no answer to Resolve within 0.05 s" in caplog.text

    def test_silence_is_one_kind_of_unread_but_a_plain_problem_is_not_silence(
        self, stuck: Callable[[], int]
    ) -> None:
        assert isinstance(attempt_within("Resolve", 0.05, stuck), Unread)
        assert not isinstance(Unread("no"), Silent)

    def test_the_stuck_call_cannot_keep_the_process_alive(self, stuck: Callable[[], int]) -> None:
        attempt_within("exit-check", 0.05, stuck)

        left_behind = [t for t in threading.enumerate() if t.name == "read-exit-check"]

        assert [t.daemon for t in left_behind] == [True]

    # The thread dies of SystemExit on purpose, and pytest warns about every such thread.
    @pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
    def test_a_thread_that_ends_without_an_answer_is_not_called_silence(self) -> None:
        reading = attempt_within("thing", 5, raising(SystemExit()))

        assert reading == Unread("the reading thread ended without an answer")

    @pytest.mark.parametrize("seconds", [0, -1, float("nan"), float("inf"), float("-inf")])
    def test_a_deadline_must_be_a_positive_number(self, seconds: float) -> None:
        with pytest.raises(ValueError, match="positive number"):
            attempt_within("thing", seconds, lambda: 1)

    @pytest.mark.parametrize("seconds", NO_NUMBERS, ids=repr)
    def test_a_deadline_that_is_no_number_is_refused_and_named(self, seconds: object) -> None:
        with pytest.raises(ValueError, match=r"^seconds\b"):
            attempt_within("thing", seconds, lambda: 1)  # type: ignore[arg-type]


class TestReadFacts:
    def test_what_studio_reported_is_carried_over(self, fake_manager: FakeManager) -> None:
        facts = read_facts(as_api(FakeResolve(fake_manager, volumes=["/a", "/b"])))

        assert facts == ResolveFacts(
            product="DaVinci Resolve Studio",
            build=BUILD,
            studio=True,
            project="real",
            page="edit",
            volumes=("/a", "/b"),
        )

    def test_no_open_project_is_none(self, fake_manager: FakeManager) -> None:
        fake_manager.current = None

        assert read_facts(as_api(FakeResolve(fake_manager))).project is None

    def test_a_page_resolve_does_not_name_is_unknown(self, fake_manager: FakeManager) -> None:
        resolve = FakeResolve(fake_manager)
        resolve.ui.page = ""

        assert read_facts(as_api(resolve)).page == "unknown"

    def test_a_volume_list_that_comes_back_as_none_means_no_volumes(
        self, fake_manager: FakeManager
    ) -> None:
        resolve = FakeResolve(fake_manager)
        # Resolve answers None, without a reason, when a call does not take.
        resolve.storage.GetMountedVolumeList = lambda: None  # type: ignore[method-assign,assignment,return-value]

        assert read_facts(as_api(resolve)).volumes == ()

    @pytest.mark.parametrize(
        ("product", "build"), [("", BUILD), ("DaVinci Resolve Studio", "")], ids=["name", "version"]
    )
    def test_an_application_that_does_not_name_itself_is_refused(
        self, fake_manager: FakeManager, product: str, build: str
    ) -> None:
        resolve = FakeResolve(fake_manager, product=product, build=build)

        with pytest.raises(ResolveError, match="no product name or version"):
            read_facts(as_api(resolve))

    def test_a_handle_that_answers_none_is_a_dead_handle(self, fake_manager: FakeManager) -> None:
        resolve = FakeResolve(fake_manager)
        resolve.manager = None  # type: ignore[assignment]

        with pytest.raises(ResolveError, match=r"stopped answering \(AttributeError"):
            read_facts(as_api(resolve))
