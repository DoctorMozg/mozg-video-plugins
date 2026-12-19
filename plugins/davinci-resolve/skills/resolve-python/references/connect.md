# Connecting to Resolve

<!-- toc:start -->

## Contents

- The handshake
- Interpreters
- What the connection code raises
- Preconditions
- Starting Resolve and opening the project
- External scripting and the open ports
- Symptoms
- A server registered by hand

<!-- toc:end -->

Measured on Resolve Studio 21.1.1.10, Linux. Sources: `src/dvrkit/session.py`, the vendor README and loader in `/opt/resolve/Developer/Scripting/`, the ledger domain `python`.

## The handshake

```python
import DaVinciResolveScript as dvr_script

resolve = dvr_script.scriptapp("Resolve")
project = (
    resolve.GetProjectManager().GetCurrentProject()
)  # after a launch: an empty "Untitled Project"
print(resolve.GetProductName(), resolve.GetVersionString(), resolve.IsStudio(), project.GetName())
```

`ResolveSession.connect("<project>")` wraps this and adds the name check on every later access (`references/session-script.md`). A getter costs about 0.04 ms (measured 2026-10-17), where a `run_script` call of the vendor's MCP server costs about 44 ms: the measured reason for one route, a script file.

## Interpreters

| Interpreter                              | How                                                                                       | Catch                                                                                                                                                                   |
| ---------------------------------------- | ----------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| System `python3` (pyenv 3.11.9 measured) | `PYTHONPATH="<plugin>/src:/opt/resolve/Developer/Scripting/Modules" python3 -B script.py` | none; `dvrkit` and the loader both import                                                                                                                               |
| `/opt/resolve/bin/ResolvePython` (3.14)  | no environment needed                                                                     | ignores `PYTHONPATH` and the script's own folder, so `import dvrkit` fails (`python-bundled-python-isolated`). Fits only a stand-alone probe that imports nothing local |

`<plugin>` is the plugin root as SKILL.md expands it in Core Process step 3 (this file is plain text, so the plugin-root variable is not expanded here).

The vendor loader `Modules/DaVinciResolveScript.py` tries `import fusionscript`, then `$RESOLVE_SCRIPT_LIB`, then `/opt/resolve/libs/Fusion/fusionscript.so`. A missing or unloadable library raises from that last load; `ImportError("Could not locate module dependencies")` covers an empty result. The README also names `RESOLVE_SCRIPT_API` for external interpreters; on this install `PYTHONPATH` alone was enough (`python-module-path`, SOLVED).

## What the connection code raises

`dvrkit.session.connect_resolve` never returns a dead handle. Each failure is a `ResolveError`; print its `__cause__` too, because the first message can hide the real one.

| Situation                        | Message                                                                                                                                                                                                                                |
| -------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| the loader cannot be imported    | `DaVinciResolveScript is not importable from <folder>: run with PYTHONPATH=/opt/resolve/Developer/Scripting/Modules, or use ResolvePython`. The text blames `PYTHONPATH`; a library that fails to load lands here too (read the cause) |
| `scriptapp` raises               | `Resolve did not answer (<cause>): is it running, and is External scripting not None in Preferences > System > General?`                                                                                                               |
| `scriptapp` returns None         | the same text without the cause                                                                                                                                                                                                        |
| a later `session.project` access | `the open project is 'X', not 'Y'; nothing was changed` (also when no project is open)                                                                                                                                                 |

`load_scripting` adds the Modules folder to `sys.path` itself when the first import fails (the folder argument, else `$RESOLVE_SCRIPT_API/Modules`, else the Linux default). The `PYTHONPATH` in the run command stays: it is what lets `dvrkit` import.

## Preconditions

`dvr-doctor status` checks them in this order: process, ports, dialog, scripting, project, build, config, render-roots, backup, disk, tools.

- Resolve Studio runs and `resolve.IsStudio()` is True. The free edition has no external scripting (Lua only inside the app).
- Preferences > System > General > External scripting using is Local or Network, not None. Resolve then starts `fuscript -s` ("Started script server" in the log).
- Resolve is fully loaded. The vendor README: "Scripts may fail if the app is not fully loaded, or is starting up or quitting". The script server answered about 8 s after a start (measured by hand, 2026-10-18); `dvr-doctor launch` and `recover` wait up to 90 s. A readiness probe with `fuscript -p` is a pending experiment (UNTESTED).
- No modal dialog is open: every call hangs until a person dismisses it.
- A saved project is open. After a launch Resolve shows an empty `Untitled Project`, which sessions refuse (`SaveProject` on it is reported to open a dialog, `python-saveproject-untitled-dialog`, UNTESTED); `dvr-project` replaces it (next section).

## Starting Resolve and opening the project

Two commands, both UNTESTED on a live Resolve; the fakes behind their tests model only measured behaviour.

- `dvr-doctor launch` starts Resolve when no Resolve process runs and nothing listens on port 1144, detached, with `HOME` set to the account's home folder from the password database. Started under a session `HOME`, Resolve opened an empty project database with no projects (measured 2026-10-21). It waits up to 90 s for scripting (limit 150 s) and opens no project. A Resolve process gives exit 0 and `launch: already running, pid N`. A port 1144 held without one also gives exit 0 and names the holder, since an orphaned script server can hold the port: run `dvr-doctor status` to see whether scripting answers. Exit 1: started but not usable (a dialog, no answer in time); 2: nothing started (the process or port list unreadable, no `DISPLAY`, no program, no account home folder). After a crash the start is `dvr-doctor recover` (`references/crash-recovery.md`), which keeps the crash checks that `launch` does not make.
- `dvr-project open|create --project NAME` (limit 180 s) replaces the open project. `open` loads a listed NAME and backs the open project up first when it holds work (0 timelines, 0 media-pool items and 0 bins means none); a failed save or backup stops before the load. `create` creates NAME and saves it only in place of an empty project, saved or not (a new project is listed only once saved, `python-new-project-unlisted`), or loads it when it is listed. Refused with exit 2 and nothing changed: `create` over a project with work, an unlisted NAME for `open`, and a never-saved `Untitled Project` with work (saving it opens a dialog). A project already open under NAME stays. An empty never-saved Untitled project is never saved: `LoadProject` keeps nothing of it and needs no save first (`python-load-project-replaces`). The open project's name is read back before any save; a mismatch, or None from `LoadProject` or `CreateProject`, is exit 1 with nothing saved. Then the backup of `dvr-backup` runs at once and the output ends in `switch:`, `backup:` and `project:` lines. It never calls `CloseProject`, `Quit` or `Delete*`. UNTESTED live: `LoadProject` over a named project that holds work.
- Queued for a live check: the switch on the current build, and a single-author report of a crash from a script's `LoadProject` (`colour-getnodegraph-none-after-openpage`).
- Neither command is a Python script, so the guard's script rules do not read it: each enforces its own conditions. A direct start of the Resolve binary is still G11 (ask).

## External scripting and the open ports

Measured 2026-10-17 and re-read 2026-10-19 with `ss -ltnup`: `fuscript -s` is a child of `resolve` and listens on 0.0.0.0, TCP and UDP 1144; TCP 15000 and 49152 are bound by the GUI process on all interfaces too. No credentials, and `ufw` is off. The vendor README: the return connection is allocated in 49152..65535. Any peer that reaches port 1144 can run code in Resolve as the user.

Whether External scripting = Local changes the bind address is UNTESTED (`python-script-server-open-port`). The setting lives in Preferences and is the user's to change; the user compares `ss -ltnup` before and after. `dvr-doctor status` reports the exposure on its `ports` line (WARN while a script port listens beyond loopback). `-nogui` was never tried here (`python-cloud-and-headless`, UNTESTED). Starting the Resolve binary at all is G11 (ask); `-activate`, `-deactivate` and `-fastmode` are G12 (deny).

## Symptoms

| What is seen                                                                                                | Likely cause                                                                                         | Next step                                                                                                                        |
| ----------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| `scriptapp` fails or returns None; no `resolve` process; nothing on port 1144                               | Resolve is not running. After a crash this is the signature (measured 2026-10-18)                    | `dvr-doctor status`; with a crash on record `dvr-doctor recover` (`references/crash-recovery.md`); otherwise `dvr-doctor launch` |
| a `resolve` process, nothing on 1144                                                                        | the server is not up yet, or External scripting is None (the None case was never provoked, UNTESTED) | wait about 10 s, run `dvr-doctor status` again, then ask the user to check the setting                                           |
| every call answers None or `'NoneType' object is not callable`                                              | Resolve died while the script ran                                                                    | the script is over; `dvr-doctor status`, never the same call again                                                               |
| a call never returns; `timeout` ends the script (status 124, `no result within N s` from a `dvr-*` command) | a modal dialog; known triggers: a duplicate timeline name, a render folder outside Media Storage     | `dvr-doctor status` shows `dialog` as FAIL; ask the user to dismiss it; never loop                                               |
| `[warn] dialog` in `dvr-doctor status`                                                                      | no `DISPLAY` or no `xwininfo`: the check is blind                                                    | run from the desktop session, install `x11-utils`; a frozen Resolve looks quiet until then                                       |
| `ModuleNotFoundError: DaVinciResolveScript`                                                                 | `PYTHONPATH` lacks the Modules folder                                                                | the full run command (`python-module-path`)                                                                                      |
| `ModuleNotFoundError: dvrkit`                                                                               | `<plugin>/src` missing from `PYTHONPATH`, or ResolvePython was used                                  | the full run command; no ResolvePython for scripts that import `dvrkit`                                                          |
| `the open project is 'X', not 'Y'`                                                                          | the user switched projects, or the script bound the wrong name                                       | stop and tell the user; only an empty, never-saved Untitled Project is replaced, by `dvr-project`                                |

## A server registered by hand

The plugin ships no MCP server, and no skill sends Claude to one. This section is for the case where the user registered Blackmagic's server (`/opt/resolve/bin/ResolveMCP`, stdio, 14 tools) by hand and names its tools. The tool list and schemas were read on 2026-10-19 without a call; the behaviour was measured on 2026-10-17 by driving the server over stdio.

- Python-side equivalents: `dvr-doctor status` for `get_resolve_status`, `dvr-doctor launch` (after a crash `recover`) for `launch_resolve`, `dvr-make-look` for `generate_lut`, `ls` of `/opt/resolve/LUT/<folder>` for `list_luts`, a script file for `run_script`. The README, the CHANGELOG and `DaVinciResolveScript.pyi` in `/opt/resolve/Developer/Scripting/` stand in for the documentation tools; `get_whats_new` omits 21.1 (desk research, 2026-10-18), so read the CHANGELOG there.
- Names follow the registration: `mcp__davinci_resolve__<tool>` for a project `.mcp.json` or `claude mcp add` under the key `davinci_resolve` (seen in a tool list, 2026-10-19). Look the exact name up in the session's tool list; never type it from memory. With tool search on, a tool is only a name until `ToolSearch` with `select:<exact name>` has fetched its schema (fetching never touches Resolve).
- `run_script(script, timeout)` starts every call in a fresh namespace with `resolve` and `project` injected. The payload sets `result`; `print` output comes back too, as `{"output": ..., "result": ...}`. Open the payload with a check of `project.GetName()`. `timeout` is 10 s by default and 60 s at most. A result above 10,000 tokens raises a warning and the default cap is 25,000 tokens (desk research, 2026-10-18), so filter inside the payload.
- A failure arrives as `{"error": "<traceback>"}` with `isError` false (`python-run-script-error-in-body`). The allowed imports, the missing `open` and the rest of the sandbox are `python-run-script-sandbox-limits`: no `dvrkit`, no files.
- A `run_script` call costs about 44 ms (70 ms cold) whatever it does.
- `get_resolve_status` costs about 0.1 ms and was never called during a freeze (UNTESTED). Its answer is no proof that scripting works: `dvr-doctor status` checks the dialog and the scripting separately.
- Only the `timeout` argument bounds a call: the Claude Code default `MCP_TOOL_TIMEOUT` is about 28 hours, and a call still running after 2 minutes moves to a background task on Claude Code 2.1.212 and later (desk research, 2026-10-18). A call that never returns is a dialog; the procedure is the one for a script (SKILL.md, Core Process step 6).
- `list_luts` and `list_dctls` read `~/.local/share/DaVinciResolve/LUT`, not `/opt/resolve/LUT`, and `generate_lut` and `update_dctl` write there, where `SetLUT` finds nothing (`colour-mcp-lut-tools-wrong-folder`).
- The guard watches the tools of a server whose name contains `davinci` or `resolve`: `run_script` text is scanned like a script (G1 to G7), G9 asks for `run_script_unsafe`, `generate_lut` and `update_dctl`, G11 for `launch_resolve`, G13 denies `delete_lut` and `delete_dctl` (`resolve-entry`, `references/guard-rules.md`).
