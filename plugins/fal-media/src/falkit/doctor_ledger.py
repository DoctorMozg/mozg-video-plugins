"""The doctor's look at the ledger: its folder and pin, its rows, budget, breaker and orphans."""

from __future__ import annotations

import logging
import os
import shlex
import stat
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from pathlib import Path

from falkit.config import BREAKER_STRIKES, HOME_VARIABLE, LEDGER_NAME, TOOLS_PATH
from falkit.doctor_finding import MAX_NAMED, Finding, and_more, fail, ok, warn
from falkit.estimate_core import usd
from falkit.ledger_events import InvalidEventError, decode_event
from falkit.ledger_file import LedgerFile, LedgerStorageError
from falkit.ledger_report_guard import damage_summary, newest_writer
from falkit.ledger_state import LedgerState
from falkit.seen_store import scrubbed
from falkit.strict_json import StrictJsonError, read_json_file
from falkit.text import clipped, one_line

LOG = logging.getLogger(__name__)

_TOOL_CHARS = 40
_ID_CHARS = 24
_REASON_CHARS = 100
_OTHERS = 0o077
# Claude Code ranks the local project settings above the shared ones, and merges `env` by key.
_SETTINGS_FILES = (Path(".claude/settings.local.json"), Path(".claude/settings.json"))
_SETTINGS_BYTES = 1024 * 1024
_UNREADABLE_FIX = (
    "make the ledger a file that you can read; every billable call is denied meanwhile"
)


@dataclass(frozen=True)
class LedgerLook:
    """What one look at the ledger found; None for the state means the file cannot be read."""

    path: Path
    state: LedgerState | None
    unaudited: Mapping[str, int]
    problem: str = ""
    repair: str = _UNREADABLE_FIX


def unaudited_tools(data: bytes) -> dict[str, int]:
    """How often the guard denied each tool as unaudited, counted from the denied rows."""
    counts: dict[str, int] = {}
    for line in data.split(b"\n"):
        # Most lines say nothing of this rule, so the cheap test comes before the full decode.
        if b'"unaudited"' not in line:
            continue
        try:
            row = decode_event(line)
        except InvalidEventError:
            continue
        if row.kind == "denied" and row.text("rule") == "unaudited":
            name = row.text("tool")
            counts[name] = counts.get(name, 0) + 1
    return counts


def look_at(home: Path) -> LedgerLook:
    """Reads the ledger of the folder once, taking no lock and creating nothing."""
    # A check of the setup must not wait for a running hook, nor leave a folder behind.
    file = LedgerFile(home / LEDGER_NAME)
    try:
        data = file.read()
    except LedgerStorageError as error:
        LOG.warning("the ledger cannot be read: %s", error)
        return LedgerLook(file.path, None, {}, str(error))
    return LedgerLook(file.path, LedgerState.replay(data), unaudited_tools(data))


def home_finding(home: Path, uid: int) -> Finding:
    shown = one_line(str(home))
    try:
        info = home.stat()
    except FileNotFoundError:
        return warn(
            "home",
            f"{shown} does not exist yet",
            "nothing to repair: the first `falkit budget set --total USD` makes it",
        )
    except OSError as error:
        return fail(
            "home",
            f"cannot look at {shown}: {error.strerror or error}",
            "check that you may enter the folder and every folder above it",
        )
    if not stat.S_ISDIR(info.st_mode):
        return fail(
            "home",
            f"{shown} is not a folder",
            "move the file away, or point FAL_MEDIA_HOME at a folder of your own",
        )
    if info.st_uid != uid:
        return fail(
            "home",
            f"{shown} belongs to user id {info.st_uid}, not to you",
            "point FAL_MEDIA_HOME at a folder of your own",
        )
    if info.st_mode & _OTHERS:
        mode = f"{stat.S_IMODE(info.st_mode):04o}"
        return fail(
            "home",
            f"{shown} is open to other users (mode {mode})",
            f"close it with `chmod 700 {shlex.quote(str(home))}`: the ledger holds your spending",
        )
    return ok("home", f"{shown} is yours alone")


@dataclass(frozen=True)
class HomePin:
    """The FAL_MEDIA_HOME a project's Claude Code settings set; no source when none sets one."""

    project: Path
    source: Path | None = None
    value: object = None
    problem: str = ""


def project_pin(project: Path) -> HomePin:
    """Reads only `env.FAL_MEDIA_HOME` of the project's settings; the local file ranks first."""
    for name in _SETTINGS_FILES:
        path = project / name
        try:
            document = read_json_file(path, "the Claude Code settings", _SETTINGS_BYTES)
        except FileNotFoundError:
            continue
        except (OSError, StrictJsonError) as error:
            LOG.warning("the project's settings cannot be read: %s", error)
            return HomePin(project, path, problem=str(error))
        env = document.get("env") if isinstance(document, dict) else None
        if isinstance(env, dict) and HOME_VARIABLE in env:
            return HomePin(project, path, env[HOME_VARIABLE])
    return HomePin(project)


def _same_folder(first: Path, second: Path) -> bool:
    if os.path.normpath(first) == os.path.normpath(second):
        return True
    try:
        return os.path.samefile(first, second)
    except OSError:
        # A folder that does not exist yet is the same as another only by its spelling.
        return False


def pin_finding(home: Path, pin: HomePin) -> Finding:
    if pin.source is None:
        return ok(
            "pin",
            f"no settings in {one_line(str(pin.project / '.claude'))} set {HOME_VARIABLE}; pin "
            "it there when more than one Claude home is in use",
        )
    source = one_line(str(pin.source))
    if pin.problem:
        return warn(
            "pin",
            f"not checked: {clipped(one_line(pin.problem), _REASON_CHARS)}",
            "put the settings file right; Claude Code reads it too",
        )
    if not isinstance(pin.value, str) or not os.path.isabs(pin.value.strip()):
        return fail(
            "pin",
            f"{source} sets env.{HOME_VARIABLE} to {clipped(one_line(repr(pin.value)), 60)}, "
            "not an absolute path",
            "write the absolute path of one folder there, the same for every Claude home",
        )
    pinned = Path(pin.value.strip())
    if _same_folder(home, pinned):
        return ok("pin", f"{one_line(str(home))} is the home {source} pins")
    return fail(
        "pin",
        f"{source} pins {one_line(str(pinned))}, but this shell uses {one_line(str(home))}: "
        "its spending goes to another ledger and budget",
        f"start Claude Code in {shlex.quote(str(pin.project))} so the settings reach the hooks "
        f"and Bash, or `export {HOME_VARIABLE}={shlex.quote(str(pinned))}` in this shell",
    )


def _unchecked(check: str) -> Finding:
    return warn(check, "not checked: the ledger cannot be read", "put the ledger line right first")


def ledger_finding(look: LedgerLook) -> Finding:
    state = look.state
    if state is None:
        return fail("ledger", look.problem, look.repair)
    summary = damage_summary(state) or "the ledger is damaged"
    if state.damaged:
        first = state.damaged[0]
        why = clipped(first.reason, _REASON_CHARS)
        newest = newest_writer(state.damaged)
        everyone_newer = all(line.newer_writer is not None for line in state.damaged)
        repair = (
            f"upgrade fal-media to {newest} or later, which reads them; leave the lines as they "
            "are. Every billable call is denied until then"
            if newest is not None and everyone_newer
            else "falkit does not edit the ledger: copy the file, then repair or remove each bad "
            "line by hand. Every billable call is denied until none is left"
        )
        return fail("ledger", f"{summary}; the first is line {first.line_number}: {why}", repair)
    if state.torn_tail is not None:
        return warn(
            "ledger",
            summary,
            "nothing to repair: the next row that is written closes the cut-off one",
        )
    rows = "no rows yet" if state.event_count == 0 else f"{state.event_count} rows, none damaged"
    return ok("ledger", f"{one_line(str(look.path))} has {rows}")


def budget_finding(look: LedgerLook) -> Finding:
    if look.state is None:
        return _unchecked("budget")
    budget = look.state.budget
    if budget is None:
        return fail(
            "budget",
            "no budget is set, so the guard denies every billable call",
            "set one with `falkit budget set --total USD [--daily USD]`",
        )
    daily = "no daily cap" if budget.daily_usd is None else f"daily {usd(budget.daily_usd)}"
    return ok(
        "budget",
        f"total {usd(budget.total_usd)}, {daily}, asks from {usd(budget.confirm_above_usd)}",
    )


def breaker_finding(look: LedgerLook) -> Finding:
    if look.state is None:
        return _unchecked("breaker")
    streak = look.state.breaker_streak
    if look.state.breaker_tripped:
        return fail(
            "breaker",
            f"open after {streak} failures in a row that point at the sign-in or the account",
            "check the sign-in (`/mcp`) and the account at fal, then "
            "`falkit breaker reset --reason TEXT`",
        )
    return ok("breaker", f"closed ({streak} of {BREAKER_STRIKES} failures in a row)")


def orphans_finding(look: LedgerLook, now: float) -> Finding:
    if look.state is None:
        return _unchecked("orphans")
    orphans = look.state.orphans(now)
    if not orphans:
        return ok("orphans", "no call is waiting for a decision")
    ids = ", ".join(clipped(entry.tool_use_id, _ID_CHARS) for entry in orphans[:MAX_NAMED])
    held = usd(sum(entry.usd_reserved for entry in orphans))
    return warn(
        "orphans",
        f"{len(orphans)} call(s) no hook answered ({ids}{and_more(MAX_NAMED, len(orphans))}); "
        f"fal may have billed them, and {held} stays held",
        "look each one up on the fal dashboard, then `falkit orphans --release ID --reason TEXT` "
        "if it did not run, or `falkit orphans --billed ID` if it did; `falkit orphans` lists them",
    )


def _times(count: int) -> str:
    return "1 time" if count == 1 else f"{count} times"


def unaudited_finding(look: LedgerLook, audited: Collection[str]) -> Finding:
    if look.state is None:
        return _unchecked("unaudited")
    # The ledger keeps every old denial, so a tool that has a row since then is left out.
    counts = {name: seen for name, seen in look.unaudited.items() if name not in audited}
    if not counts:
        return ok("unaudited", "no tool the guard denied is still waiting for an audit")
    ranked = sorted(counts, key=lambda name: (-counts[name], name))
    # A tool name comes from the model's call, so it is masked and cut before it is shown.
    named = ", ".join(
        f"{clipped(scrubbed(name), _TOOL_CHARS)} ({_times(counts[name])})"
        for name in ranked[:MAX_NAMED]
    )
    more = and_more(MAX_NAMED, len(counts))
    return warn(
        "unaudited",
        f"the guard denied {len(counts)} tool(s) as unaudited: {named}{more}",
        f"read what the tool does, then add a row for it to {TOOLS_PATH} (class, source, "
        "verified_on, note). A tool that can spend money gets the class blocked and a reason, "
        "because only run_model and submit_job are priced",
    )
