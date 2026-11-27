# A script through ResolveSession

<!-- toc:start -->

## Contents

- The skeleton
- Running it, in order
- Reading without writing
- Exit statuses
- What the session guards
- What the guard sees in the script
- Loops and waiting

<!-- toc:end -->

## The skeleton

Checked offline on 2026-10-19: the three `dvrkit` imports resolve, `ruff` and `mypy --strict` pass, and the real `GuardEngine` denies this file with G7 while the backup folder is empty and lets it pass once a fresh `.drp` exists. It was not run against Resolve.

```python
"""Skeleton: attach, check the project, read, write once, read it back."""

import sys
import time

from dvrkit.dialogs import dialog_watchdog
from dvrkit.errors import ResolveError
from dvrkit.session import ResolveSession

PROJECT = ""  # the project the user named; a blank name stops the run
BIN = f"probe-{time.strftime('%Y%m%d-%H%M%S')}"  # a new name per run: one bin holds one run


def main() -> int:
    session = ResolveSession.connect(PROJECT)  # attaches; switching needs open_if_needed=True
    resolve = session.resolve  # the raw object: no checks on anything called through it
    print(resolve.GetProductName(), resolve.GetVersionString(), "studio:", resolve.IsStudio())
    if not resolve.IsStudio():
        raise ResolveError("this plugin needs Resolve Studio")
    with dialog_watchdog(session.dialogs):  # ends the script with status 86 on a stuck dialog
        pool = session.pool  # the open project's name is compared here, on every access
        pool.AddSubFolder(pool.GetRootFolder(), BIN)  # the one write; its return value is ignored
        bins = [folder.GetName() for folder in session.pool.GetRootFolder().GetSubFolderList()]
        if BIN not in bins:  # the read-back is the proof
            raise ResolveError(f"bin {BIN!r} is not in the media pool after AddSubFolder")
        session.save()
    print("ok:", BIN)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ResolveError as error:
        cause = f" (cause: {error.__cause__!r})" if error.__cause__ else ""
        print(f"failed: {error}{cause}", file=sys.stderr)
        sys.exit(1)
```

`PROJECT` is the exact name the user gave; left blank, `ResolveSession` raises ValueError before any project is touched. A test in a scratch project the user named may open it itself (`open_if_needed=True`) only when nothing is lost: Resolve shows an empty `Untitled Project` or already has that project open. With any other project open, the user switches it. Save the script as a file (the guard reads the file named on the command line); a `python3 -c` or heredoc body is scanned too, but a file can be re-read and re-run.

## Running it, in order

Each step is its own Bash call. The reply states the project and the backup path before step 4.

```bash
dvr-doctor status            # 1: read the project line, the dialog line and the backup line
dvr-backup --label probe     # 2: backs up WHATEVER project is open; compare its name first
PYTHONPATH="<plugin>/src:/opt/resolve/Developer/Scripting/Modules" timeout 300 python3 -B probe.py   # 3
dvr-doctor status            # 4: the same lines again; the backup line shows the new backup
```

`<plugin>` is the plugin root as SKILL.md expands it in Core Process step 3. This file is read as plain text, so the plugin-root variable is not expanded here, and it is no environment variable in a Bash call.

The `project` line reads `[ok  ] project: 'reel_v3' is open on the edit page`. If the name differs from the one the user gave, stop and ask: `dvr-backup` does not compare names, and the guard's backup gate cannot tell which project a backup belongs to (README, Known limits).

`dvr-backup` prints `backup: PATH` and `project: NAME` and exits 0. It was tested against fakes only; the README of 2026-10-19 lists it as not run live. Confirm the file with `ls -l PATH` and quote the size. The hook judges the script text before it runs, so `session.backup()` inside the script comes too late for G7; the separate `dvr-backup` call is what satisfies it. `session.backup()` stays useful for a second snapshot in the middle of a long script (it writes into the backup folder of the config, under a new file name each time).

## Reading without writing

A look at the project is a script too; there is no lighter door. A script that calls getters only (`Get*`, `Is*`) needs no `dvr-backup`, since the guard counts write-class names only. Bind `PROJECT` to the name on the `project` line of `dvr-doctor status`.

Checked offline on 2026-10-28: the three `dvrkit` imports resolve, `ruff` and `mypy --strict` pass, and the real `GuardEngine` lets this file pass with an empty backup folder (with an `AddSubFolder` call added it denies G7, with `DeleteTimelines` G1). It was not run against Resolve.

```python
"""Probe: list the timelines of the open project and change nothing."""

import sys

from dvrkit.dialogs import dialog_watchdog
from dvrkit.errors import ResolveError
from dvrkit.session import ResolveSession

PROJECT = ""  # the name on the `project` line of dvr-doctor status; a blank name stops the run


def main() -> int:
    session = ResolveSession.connect(PROJECT)  # attaches; the name is compared on each access
    with dialog_watchdog(session.dialogs):  # ends the script with status 86 on a stuck dialog
        count = session.project.GetTimelineCount()
        found = [session.project.GetTimelineByIndex(index) for index in range(1, count + 1)]
        names = [timeline.GetName() for timeline in found if timeline is not None]
    if len(names) != count:  # a missing timeline is a finding, not a shorter list
        raise ResolveError(f"{count} timelines counted, {len(names)} read from {PROJECT!r}")
    print(f"{PROJECT}: {count} timeline(s)")
    for name in names:
        print(name)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ResolveError as error:
        cause = f" (cause: {error.__cause__!r})" if error.__cause__ else ""
        print(f"failed: {error}{cause}", file=sys.stderr)
        sys.exit(1)
```

```bash
dvr-doctor status            # the project line names the project to bind
PYTHONPATH="<plugin>/src:/opt/resolve/Developer/Scripting/Modules" timeout 60 python3 -B timelines.py
```

Exit statuses are the ones below. Quote the printed names; they are the read-back.

## Exit statuses

| Status | Meaning                                                                                                                              | Next                                                                           |
| ------ | ------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------ |
| 0      | done                                                                                                                                 | read the effect back from the printed lines                                    |
| 1      | a `ResolveError`, or any other exception (a proxy that answers `NoneType is not callable` after a crash lands here with a traceback) | read the message and the cause; `dvr-doctor status`                            |
| 86     | `dialog_watchdog` saw a dialog on 3 consecutive polls (about 3 s) and ended the script with `os._exit`                               | the write may be half done: read the state; ask the user to dismiss the dialog |
| 124    | `timeout` ended the script: no result in 300 s                                                                                       | `dvr-doctor status`; a dialog is the usual cause; never rerun in a loop        |

After 86 or 124 the outcome of a write is unknown. Read the project before repeating anything.

## What the session guards

| Member                                               | What it does                               | What it checks                                                                                                                                                                                         |
| ---------------------------------------------------- | ------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `ResolveSession.connect(name, open_if_needed=False)` | attaches to Resolve                        | a blank name or `Untitled Project` is a ValueError. The open project is not compared here. `open_if_needed=True` saves the open project (unless Untitled), loads the named one and reads the name back |
| `.project`, `.pool`                                  | the open project, its Media Pool           | the open project's name on every access; a mismatch or no project is `ResolveError: the open project is 'X', not 'Y'; nothing was changed`                                                             |
| `.resolve`                                           | the raw Resolve object                     | nothing. Objects taken earlier (`pool`, a timeline) are checked when read, not when used later: re-read `session.pool` after any call that can switch project or page                                  |
| `.dialogs`                                           | the dialog probe                           | pass it to `dialog_watchdog`; there is no `session.dialog_watchdog` method                                                                                                                             |
| `find_timeline(name)`, `require_timeline(name)`      | lookup by name                             | `require_timeline` raises when it is missing                                                                                                                                                           |
| `assert_timelines_free(names)`                       | before creating timelines                  | lists the clashing names; a duplicate name opens a blocking dialog                                                                                                                                     |
| `activate(timeline)`                                 | `SetCurrentTimeline`                       | reads the current timeline back                                                                                                                                                                        |
| `open_page(page)`                                    | `OpenPage`                                 | the page must be one of media, cut, edit, fusion, color, fairlight, deliver (ValueError before any call); `GetCurrentPage` is read back                                                                |
| `save()`                                             | `ProjectManager.SaveProject()`             | the name is compared first, since SaveProject saves whichever project is open                                                                                                                          |
| `backup(label)`                                      | save, then `ExportProject` to a new `.drp` | never overwrites; the zip must hold `project.xml`; a failed file is renamed `*.failed-<ns>`; counts as fresh for later guard checks only                                                               |
| `wait_until(done, timeout_s, what, poll_s=0.5)`      | polls `done()`                             | a positive finite timeout; raises on timeout, on 3 consecutive dialog sightings, and when the dialog check cannot look                                                                                 |

`dialog_watchdog(probe, poll_s=1.0)` refuses to start when the dialog check cannot look (no `DISPLAY`, no `xwininfo`): a watch that cannot see would only look quiet. It never dismisses a dialog.

## What the guard sees in the script

- The file named on the command line and its local imports to two levels. `dvrkit` is followed but not scanned. A helper module that never names Resolve is not scanned (README, Known limits).
- Every attribute name is classified as write, read, navigate or banned. A write-class name anywhere in the file triggers G7 at hook time, even in a branch that never runs. `Get*` and `Is*` need no backup. `SaveProject`, `OpenPage`, `SetCurrentTimeline`, `SetCurrentFolder`, `RefreshLUTList` and `StopRendering` are navigation. `LoadProject`, `ExportProject`, `AddSubFolder`, `CreateEmptyTimeline`, `SetSettings`, `ImportMedia`, `SetRenderSettings`, `AddRenderJob`, `StartRendering`, `SetLUT` and `ImportProject` are writes.
- A `Delete*` name is G1 (deny), a banned name written as a string is G4, computed `getattr`, `exec`, `eval`, `compile` and `importlib` are G3.
- The backup gate looks for any non-empty `.drp` in the backup folder younger than the limit (default 30 minutes). It does not read the project name inside it.

## Loops and waiting

- Keep a loop inside one script, with `session.wait_until(done, timeout_s, what)` for anything that waits. Never `time.sleep` a fixed time for a job that has a status call.
- Re-read `session.project` inside the loop body, not once before it: the user may switch projects between iterations.
- A loop that writes needs a bound (`for ... in range(n)`), and the whole script needs the `timeout`.
