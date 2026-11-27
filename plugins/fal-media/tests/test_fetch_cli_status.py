"""How a run of the fetch command ends: the exit status, what is said, and what is left behind."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from fal_fetch_cli_docs import entry_of, finished, kinds
from fal_fetch_docs import (
    CLIP_BODY,
    CLIP_URL,
    GOOD_PROBE,
    NEXT_URL,
    TOOL_VERSION,
    FakeReply,
    FakeTransport,
    downloader_for,
    media_reply,
    names,
)
from fal_fetch_run_docs import Rig, fetch_command, make_rig, run
from fal_hook_docs import TODAY, VIDEO, toy_models
from fal_ledger_docs import FakeClock, event, failed_call, refused_call, reserved, utc_day
from falkit.command import (
    EXIT_FAILED,
    EXIT_OK,
    EXIT_PENDING,
    EXIT_REFUSED,
    EXIT_SETUP,
    EXIT_USAGE,
)
from falkit.fetch import Fetcher
from falkit.fetch_http import Request, TransportError
from falkit.fetch_process import ProcessResult, ToolMissingError
from falkit.ledger import Ledger
from falkit.ledger_events import Event
from falkit.ledger_file import FileLock, LockTimeoutError

PutRows = Callable[..., None]
EXPIRED = FakeReply(404)


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "out"


def untouched(rig: Rig, ledger: Ledger, before: bytes) -> None:
    """Nothing was downloaded, written to the ledger or made on disk."""
    assert rig.transport.requests == []
    assert ledger.path.read_bytes() == before
    assert not rig.folder.exists()


class TestACallThatIsNotFinished:
    @pytest.mark.parametrize(
        ("rows", "state"),
        [
            ([reserved()], "reserved"),
            ([reserved(), event("pending")], "pending"),
            ([reserved(), event("orphaned")], "orphaned"),
        ],
    )
    def test_it_is_asked_for_again_later_with_the_pending_status(
        self,
        ledger: Ledger,
        put_rows: PutRows,
        folder: Path,
        rows: list[Event],
        state: str,
    ) -> None:
        put_rows(*rows)
        before = ledger.path.read_bytes()
        rig = make_rig(ledger, folder, [])

        result = rig.fetch("toolu_1")

        assert result.status == EXIT_PENDING
        assert result.out == ""
        assert result.err == f"falkit: the call toolu_1 is {state}: it has no result yet\n"
        untouched(rig, ledger, before)

    @pytest.mark.parametrize(
        ("rows", "state"),
        [
            (refused_call("toolu_1", 100.0), "refused"),
            (failed_call("toolu_1", 100.0), "failed"),
            ([reserved(), event("cancelled")], "cancelled"),
            ([reserved(), event("released")], "released"),
        ],
    )
    def test_a_call_that_ended_without_a_result_is_refused(
        self,
        ledger: Ledger,
        put_rows: PutRows,
        folder: Path,
        rows: list[Event],
        state: str,
    ) -> None:
        put_rows(*rows)
        before = ledger.path.read_bytes()
        rig = make_rig(ledger, folder, [])

        result = rig.fetch("toolu_1")

        assert result.status == EXIT_REFUSED
        assert result.err == f"falkit: the call toolu_1 ended as {state} and made no file\n"
        untouched(rig, ledger, before)

    def test_a_call_whose_reply_held_no_link_is_refused(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(reserved(), event("completed"))
        rig = make_rig(ledger, folder, [])

        result = rig.fetch("toolu_1")

        assert result.status == EXIT_REFUSED
        assert "its reply holds no file links" in result.err

    def test_an_id_the_ledger_does_not_know_is_refused(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))
        rig = make_rig(ledger, folder, [])

        result = rig.fetch("toolu_9")

        assert result.status == EXIT_REFUSED
        assert result.err == "falkit: the ledger has no call with the id 'toolu_9'\n"

    def test_a_blank_id_is_a_usage_error(self, ledger: Ledger, folder: Path) -> None:
        result = make_rig(ledger, folder, []).fetch(" ")

        assert result.status == EXIT_USAGE
        assert "call must be a non-empty text" in result.err


class TestMissingTools:
    def test_a_machine_without_ffprobe_is_a_setup_problem_found_before_any_link_is_used(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))
        before = ledger.path.read_bytes()
        missing = ToolMissingError("ffprobe is not installed or is not on PATH")
        rig = make_rig(ledger, folder, [media_reply(CLIP_BODY)], tools=missing)

        result = rig.fetch("toolu_1")

        assert result.status == EXIT_SETUP
        assert result.err == "falkit: ffprobe is not installed or is not on PATH\n"
        untouched(rig, ledger, before)

    def test_an_ffprobe_that_does_not_run_is_a_setup_problem_too(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))
        before = ledger.path.read_bytes()
        broken = ProcessResult(127, "", "libavcodec.so.60: cannot open shared object file")
        rig = make_rig(ledger, folder, [media_reply(CLIP_BODY)], tools=broken)

        result = rig.fetch("toolu_1")

        assert result.status == EXIT_SETUP
        assert (
            "ffprobe does not run: libavcodec.so.60: cannot open shared object file" in result.err
        )
        untouched(rig, ledger, before)

    def test_ffmpeg_is_needed_only_when_a_last_frame_is_asked_for(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))
        before = ledger.path.read_bytes()
        gone = ToolMissingError("ffmpeg is not installed or is not on PATH")
        rig = make_rig(ledger, folder, [media_reply(CLIP_BODY)], gone)

        result = rig.fetch("toolu_1", "--last-frame")

        assert result.status == EXIT_SETUP
        assert result.err == "falkit: ffmpeg is not installed or is not on PATH\n"
        untouched(rig, ledger, before)


class TestWhatTheStatusSays:
    def test_a_link_off_the_allowlist_is_refused_without_a_request(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished("https://evil.example/x.mp4", endpoint=VIDEO))
        rig = make_rig(ledger, folder, [])

        result = rig.fetch("toolu_1")

        assert result.status == EXIT_REFUSED
        assert "https://evil.example/x.mp4 is refused" in result.out
        assert rig.transport.requests == []
        assert entry_of(ledger).state == "completed"
        assert kinds(ledger)[-1] == "note"

    def test_a_broken_connection_is_an_error_not_a_refusal(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))
        rig = make_rig(ledger, folder, [TransportError("the request failed: timed out")])

        result = rig.fetch("toolu_1")

        assert result.status == EXIT_FAILED
        assert "the request failed: timed out" in result.out
        assert entry_of(ledger).state == "completed"

    def test_a_refusal_outranks_an_error(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, NEXT_URL, endpoint=VIDEO))
        rig = make_rig(ledger, folder, [EXPIRED, media_reply(CLIP_BODY)], GOOD_PROBE)

        failed_only = rig.fetch("toolu_1", "--expect-duration", "1")
        refused_too = make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE).fetch(
            "toolu_1", "--expect-duration", "5"
        )

        assert failed_only.status == EXIT_FAILED
        assert refused_too.status == EXIT_REFUSED

    def test_a_last_frame_that_could_not_be_made_is_an_error_but_the_file_is_kept(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))
        picture_never_comes = ProcessResult(0, "", "")
        rig = make_rig(
            ledger,
            folder,
            [media_reply(CLIP_BODY)],
            TOOL_VERSION,
            GOOD_PROBE,
            picture_never_comes,
        )

        result = rig.fetch("toolu_1", "--last-frame")

        assert result.status == EXIT_FAILED
        assert "no last frame:" in result.out
        assert (folder / "toolu_1.mp4").read_bytes() == CLIP_BODY
        assert names(folder) == ["toolu_1.mp4"]
        assert entry_of(ledger).state == "verified"


class TestTheLedgerIsNotAvailable:
    def test_a_file_the_ledger_would_not_take_is_named_and_the_rest_is_not_fetched(
        self, put_rows: PutRows, folder: Path, fal_home: Path
    ) -> None:
        clock = FakeClock(1_000_000.0)
        plain = Ledger(fal_home, clock=clock, day_of=utc_day)
        put_rows(*finished(CLIP_URL, NEXT_URL, endpoint=VIDEO))
        failing = Ledger(fal_home, clock=clock, lock=LockedAfter(1, fal_home), day_of=utc_day)
        rig = make_rig(
            failing, folder, [media_reply(CLIP_BODY), media_reply(CLIP_BODY)], GOOD_PROBE
        )

        result = rig.fetch("toolu_1")

        assert result.status == EXIT_FAILED
        assert result.err.startswith(
            f"falkit: {folder / 'toolu_1-1.mp4'} was kept, but the ledger did not take it: "
        )
        assert (folder / "toolu_1-1.mp4").read_bytes() == CLIP_BODY
        assert len(rig.transport.requests) == 1
        assert entry_of(plain).files == ()

    def test_a_note_the_ledger_would_not_take_is_reported_as_the_ledger_error_alone(
        self, put_rows: PutRows, folder: Path, fal_home: Path
    ) -> None:
        clock = FakeClock(1_000_000.0)
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))
        failing = Ledger(fal_home, clock=clock, lock=LockedAfter(1, fal_home), day_of=utc_day)
        rig = make_rig(failing, folder, [EXPIRED])

        result = rig.fetch("toolu_1")

        assert result.status == EXIT_FAILED
        assert result.err == "falkit: the ledger lock was held by another process for 5 s\n"

    def test_nobody_holds_the_ledger_while_a_file_is_downloaded(
        self, ledger: Ledger, put_rows: PutRows, folder: Path, fal_home: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, NEXT_URL, endpoint=VIDEO))
        impatient = Ledger(
            fal_home,
            clock=FakeClock(1_000_000.0),
            lock=FileLock(fal_home / "ledger.lock", timeout=0.2),
            day_of=utc_day,
        )
        transport = TakingTheLedger(impatient, [media_reply(CLIP_BODY), media_reply(CLIP_BODY)])
        runner = make_rig(ledger, folder, [], GOOD_PROBE, GOOD_PROBE).runner
        command = fetch_command(
            ledger, toy_models, lambda: Fetcher(downloader_for(transport), runner), TODAY
        )

        result = run(command, "toolu_1", "--out", str(folder))

        assert result.status == EXIT_OK
        assert transport.visits == 2


class TestTheLog:
    def test_the_run_says_how_many_links_it_fetches(
        self, ledger: Ledger, put_rows: PutRows, folder: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="falkit.fetch_cli")
        put_rows(*finished(CLIP_URL, NEXT_URL, endpoint=VIDEO))
        make_rig(ledger, folder, [EXPIRED, media_reply(CLIP_BODY)], GOOD_PROBE).fetch("toolu_1")
        make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE).fetch("toolu_1")

        ours = [r.getMessage() for r in caplog.records if r.name == "falkit.fetch_cli"]
        assert ours == [
            "fetching 2 of 2 link(s) of toolu_1",
            "fetching 1 of 2 link(s) of toolu_1",
        ]

    def test_a_call_with_every_file_recorded_says_so(
        self, ledger: Ledger, put_rows: PutRows, folder: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="falkit.fetch_cli")
        recorded = {"path": "/x/a.mp4", "bytes": 1, "sha256": "d" * 64, "url": CLIP_URL}
        put_rows(*finished(CLIP_URL, endpoint=VIDEO), event("fetched", files=[recorded]))

        make_rig(ledger, folder, []).fetch("toolu_1")

        assert "every link already has its file" in caplog.text


class LockedAfter:
    """A lock that works for the first `good` holds and then runs out of patience."""

    def __init__(self, good: int, home: Path) -> None:
        self._left = good
        self._real = FileLock(home / "ledger.lock")

    @contextmanager
    def hold(self) -> Iterator[None]:
        if self._left == 0:
            raise LockTimeoutError("the ledger lock was held by another process for 5 s")
        self._left -= 1
        with self._real.hold():
            yield


class TakingTheLedger(FakeTransport):
    """Asks for the ledger on every request, as another hook would; a held lock times out."""

    def __init__(self, ledger: Ledger, script: list[FakeReply | Exception]) -> None:
        super().__init__(script)
        self._ledger = ledger
        self.visits = 0

    def send(self, request: Request) -> FakeReply:
        self._ledger.snapshot()
        self.visits += 1
        return super().send(request)
