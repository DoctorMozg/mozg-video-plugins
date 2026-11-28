"""The command behind the plugin's hooks: one payload on stdin, one answer on stdout."""

from __future__ import annotations

import logging
import os
import sys
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from logging.handlers import RotatingFileHandler
from typing import TYPE_CHECKING, BinaryIO, TextIO

from falkit.config import (
    HOOK_LOG_NAME,
    JOURNAL_HOOK_LOCK_SECONDS,
    LOCK_NAME,
    RESERVATION_TTL_SECONDS,
    SESSION_END_LOCK_SECONDS,
    data_home,
    seen_home,
)
from falkit.errors import FalError
from falkit.hook_io import (
    EXIT_BLOCK,
    MAX_INPUT_CHARS,
    HookEvent,
    HookInputError,
    HookPayload,
    HookResult,
    context_json,
    decision_json,
    parse_payload,
    parse_session_end,
    parse_session_start,
)
from falkit.text import clipped

if TYPE_CHECKING:
    from falkit.hook_end import SessionReleaser
    from falkit.hook_post import PostRecorder
    from falkit.hook_pre import PreGuard
    from falkit.hook_start import SessionBriefer
    from falkit.tools import ToolTable

LOG = logging.getLogger(__name__)

# The words hooks.json passes: PreToolUse, PostToolUse, PostToolUseFailure, SessionEnd and
# SessionStart.
MODES = ("pre", "post", "fail", "end", "start")
# Neither the end nor the start of a session may leave a data folder behind.
NO_FOLDER_MODES = frozenset({"end", "start"})
USAGE = f"usage: guard.py {'|'.join(MODES)}"
# UTF-8 spends at most four bytes on a character, so no valid input is longer than this.
MAX_INPUT_BYTES = MAX_INPUT_CHARS * 4
# Ledger, lock and log hold the plan of the user's spending, so only the user may read them.
PRIVATE_UMASK = 0o077
LOG_MAX_BYTES = 256 * 1024
LOG_BACKUPS = 2
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def main(
    argv: Sequence[str],
    stdin: BinaryIO | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
    env: Mapping[str, str] | None = None,
) -> int:
    """Runs one hook and returns its exit code; any failure is exit 2, which blocks a Pre call."""
    source = sys.stdin.buffer if stdin is None else stdin
    environment = os.environ if env is None else env
    result = _execute(argv, source, environment)
    (sys.stdout if stdout is None else stdout).write(result.stdout)
    (sys.stderr if stderr is None else stderr).write(result.stderr)
    return result.exit_code


def run_pre(raw: str, guard: Callable[[ToolTable], PreGuard]) -> HookResult:
    """Judges one PreToolUse input; a call that is not a fal tool's, or that the guard leaves to
    the permission flow, gets no opinion. The guard is built only where the table cannot answer."""
    from falkit.hook_pre import answer_by_table
    from falkit.tools import ToolTable

    payload = _fal_payload(raw, "PreToolUse")
    if payload is None:
        return HookResult()
    tools = ToolTable.load()
    verdict = answer_by_table(tools, payload.call)
    if verdict is None:
        verdict = guard(tools).judge(payload.call)
    if verdict.decision is None:
        return HookResult()
    return HookResult(stdout=decision_json(verdict.decision, verdict.reason))


def run_post(raw: str, recorder: PostRecorder) -> HookResult:
    """Files the answer of one fal tool in the ledger; the hook has nothing to tell Claude."""
    payload = _fal_payload(raw, "PostToolUse")
    if payload is not None:
        recorder.record_result(payload)
    return HookResult()


def run_fail(raw: str, recorder: PostRecorder) -> HookResult:
    """Files the error of one fal tool in the ledger; the hook has nothing to tell Claude."""
    payload = _fal_payload(raw, "PostToolUseFailure")
    if payload is not None:
        recorder.record_failure(payload)
    return HookResult()


def run_end(raw: str, releaser: SessionReleaser) -> HookResult:
    """Frees the unanswered questions of the session that ended; Claude Code reads no answer."""
    releaser.release(parse_session_end(raw))
    return HookResult()


def run_start(raw: str, briefer: SessionBriefer) -> HookResult:
    """Tells a compacted or resumed session where its fal run stands; it only prints."""
    return HookResult(stdout=context_json(briefer.brief(parse_session_start(raw))))


# Each mode imports only what it runs: every hook is a new process, and a fault here still exits 2.
def build_guard(env: Mapping[str, str], tools: ToolTable) -> PreGuard:
    from falkit.estimate import Estimator
    from falkit.hook_pre import PreGuard
    from falkit.journal_sent import JournalSent
    from falkit.journal_store import Journal
    from falkit.ledger import Ledger
    from falkit.models import Models
    from falkit.plan_offers import PlanOffers
    from falkit.price_compare import LivePrices
    from falkit.seen_prices import SavedPrices
    from falkit.seen_store import SeenStore
    from falkit.upload_lengths import UploadedLengths
    from falkit.upload_records import UploadRecords

    models = Models.load()
    live = LivePrices(SavedPrices(SeenStore(seen_home(env))), models)
    # The guard only reads the records: a video that went up through falkit is priced by its length.
    lengths = UploadedLengths(lambda: UploadRecords(data_home(env)))
    journal = Journal.with_wait(data_home(env), JOURNAL_HOOK_LOCK_SECONDS)
    return PreGuard(
        tools,
        Estimator(models, lengths=lengths),
        Ledger(data_home(env)),
        live,
        sent=JournalSent(journal),
        offers=PlanOffers(data_home(env)),
    )


def build_recorder(env: Mapping[str, str]) -> PostRecorder:
    from falkit.estimate import Estimator
    from falkit.hook_post import PostRecorder
    from falkit.ledger import Ledger
    from falkit.models import Models
    from falkit.seen_capture import AnswerCapture
    from falkit.seen_store import SeenStore
    from falkit.tools import ToolTable

    return PostRecorder(
        ToolTable.load(),
        Estimator(Models.load()),
        Ledger(data_home(env)),
        AnswerCapture(SeenStore(seen_home(env))),
    )


def build_releaser(env: Mapping[str, str]) -> SessionReleaser:
    from falkit.hook_end import SessionReleaser
    from falkit.ledger import Ledger
    from falkit.ledger_file import FileLock

    home = data_home(env)
    lock = FileLock(home / LOCK_NAME, timeout=SESSION_END_LOCK_SECONDS)
    return SessionReleaser(Ledger(home, lock=lock))


def build_briefer(env: Mapping[str, str]) -> SessionBriefer:
    from falkit.hook_start import FalHome, SessionBriefer

    return SessionBriefer(FalHome.of(data_home(env), env))


def _fal_payload(raw: str, event: HookEvent) -> HookPayload | None:
    payload = parse_payload(raw, event)
    if payload.call.is_fal:
        return payload
    LOG.info("ignoring %s: not a tool of a fal server", clipped(payload.call.tool_name))
    return None


def _execute(argv: Sequence[str], stdin: BinaryIO, env: Mapping[str, str]) -> HookResult:
    if len(argv) != 1 or argv[0] not in MODES:
        shown = clipped(" ".join(argv), 80)
        return HookResult(EXIT_BLOCK, stderr=f"fal-media guard: {USAGE}, got {shown!r}\n")
    mode = argv[0]
    from falkit.cli_home import hook_env, session_of

    # The input is read first: the session it names decides which pinned folder the hook reads.
    raw: str | None = None
    fault: Exception | None = None
    homed = env
    try:
        raw = _read_input(stdin)
        homed = hook_env(env, session_of(raw))
    except (FalError, HookInputError) as error:
        fault = error
    env = homed
    # Session ends and starts come with every session, fal or not, and must leave no folder.
    with _private_files(), _hook_log(env, make_folder=mode not in NO_FOLDER_MODES):
        try:
            if fault is not None or raw is None:
                raise fault or HookInputError("the hook input was not read")
            return _run(mode, raw, env)
        except Exception as error:
            if mode == "start":
                # Advisory: a brief that cannot be made is no error the user should see.
                LOG.exception("the start hook made no brief")
                return HookResult()
            # A call that was not checked must not run; a Post hook can only report the loss.
            LOG.exception("the %s hook failed", mode)
            return HookResult(EXIT_BLOCK, stderr=_failure_text(mode, error))


def _remember_home(env: Mapping[str, str]) -> None:
    from falkit.ledger_notice import HookHomeRecord

    try:
        HookHomeRecord(env).remember()
    except (OSError, FalError) as error:
        # Only the warning of a command run under another HOME depends on it, so the call goes on.
        LOG.warning("the data folder of the hooks was not recorded: %s", error)


def _run(mode: str, raw: str, env: Mapping[str, str]) -> HookResult:
    if mode in ("pre", "post", "fail"):
        _remember_home(env)
    if mode == "pre":
        return run_pre(raw, lambda tools: build_guard(env, tools))
    if mode == "post":
        return run_post(raw, build_recorder(env))
    if mode == "end":
        return run_end(raw, build_releaser(env))
    if mode == "start":
        return run_start(raw, build_briefer(env))
    return run_fail(raw, build_recorder(env))


def _read_input(stdin: BinaryIO) -> str:
    # One byte more than the limit is enough to tell that the input is too long.
    data = stdin.read(MAX_INPUT_BYTES + 1)
    if len(data) > MAX_INPUT_BYTES:
        raise HookInputError(f"the hook input is longer than {MAX_INPUT_BYTES} bytes")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise HookInputError(f"the hook input is not UTF-8 text: {error.reason}") from error


def _failure_text(mode: str, error: Exception) -> str:
    what = f"{type(error).__name__}: {clipped(str(error))}"
    if mode == "pre":
        return (
            f"fal-media guard failed ({what}); the call is blocked. "
            "Run `falkit doctor`; hook.log in the data folder has the details.\n"
        )
    if mode == "end":
        return (
            f"fal-media could not free the unanswered questions of this session ({what}). Their "
            f"holds stay counted; `falkit orphans` lists them once {RESERVATION_TTL_SECONDS:g} s "
            "old and can free them. Run `falkit doctor`; hook.log in the data folder has the "
            "details.\n"
        )
    # The call has run: its reservation, if any, stays and counts as billed.
    return (
        f"fal-media could not record this fal call ({what}). A reservation of the call stays and "
        "counts as billed, so do not submit it again; poll its job instead. "
        "Run `falkit doctor`; hook.log in the data folder has the details.\n"
    )


@contextmanager
def _private_files() -> Iterator[None]:
    previous = os.umask(PRIVATE_UMASK)
    try:
        yield
    finally:
        os.umask(previous)


@contextmanager
def _hook_log(env: Mapping[str, str], *, make_folder: bool = True) -> Iterator[None]:
    """Sends the log of the package to hook.log for the length of one hook run."""
    package_logger = logging.getLogger("falkit")
    previous_level = package_logger.level
    handler = _file_handler(env, make_folder)
    package_logger.addHandler(handler)
    package_logger.setLevel(logging.INFO)
    try:
        yield
    finally:
        package_logger.setLevel(previous_level)
        package_logger.removeHandler(handler)
        handler.close()


def _file_handler(env: Mapping[str, str], make_folder: bool) -> logging.Handler:
    """The log file of the hooks; a folder that cannot be written is no reason to stop."""
    try:
        folder = data_home(env)
        if make_folder:
            folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        # A folder that is not there (a session end makes none) fails the open below, so no log.
        handler: logging.Handler = RotatingFileHandler(
            folder / HOOK_LOG_NAME,
            maxBytes=LOG_MAX_BYTES,
            backupCount=LOG_BACKUPS,
            encoding="utf-8",
        )
    except (OSError, FalError):
        return logging.NullHandler()
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    return handler
