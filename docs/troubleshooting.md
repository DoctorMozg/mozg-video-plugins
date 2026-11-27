# Troubleshooting

Messages that the guards and command line tools print, with the cause and what to do. Grouped by where the message appears. Back to the [documentation index](README.md).

Quoted text is what the code prints. Words in capitals such as `NAME` or `PATH` stand for the value in your case.

## fal budget and spend guard

The messages below reach Claude as the reason for a denied call. Most end with the command to run. Run `falkit doctor` first when unsure: it prints one line per check (ok, warn or fail) and exits 4 when one fails.

### "No budget is set, so no billable fal call can run."

No budget exists, and the guard denies every billable call until one does. Setting it is the user's decision:

```bash
falkit budget set --total 50 --daily 20
```

`--total` is required. `budget set` replaces the earlier budget as a whole, so give every cap again. See [Budget as consent](safety.md#budget-as-consent).

### "The ... cap of $X would be broken"

The message reads `The total cap of $X would be broken: $A is already counted ($B held at worst case, $C charged) and this call adds up to $D.` Held money counts as spent. Either raise the cap with `falkit budget set`, or settle old reservations: list the stale ones with `falkit orphans`, then free one that never ran with `falkit orphans --release ID --reason TEXT`, or write a known charge with `falkit settle CALL --usd USD`.

### "This call costs up to $X ..." (a question, not a denial)

The guard asks the person when a call costs at or above the confirmation threshold (default $5.00, set with `--confirm-above`), or more than half of what remains. Answer it in the prompt. It's a consent step, not an error.

### "In auto mode the question of a hook reaches nobody, so the call is refused."

The mode is `auto` or `bypassPermissions`, where a hook's question would run the call unseen. The guard refuses and tells Claude to ask you with Approve and Reject. After Approve, Claude runs `falkit allow-once CALL` and repeats the identical call within 30 minutes. On Reject or no answer, nothing runs.

### "The input holds a plan form that was never resolved"

An input still contains a string starting `@ref:`, `@tail:`, `@file:` or `@slice:`, which fal would take as plain text. Nothing was reserved. Run `falkit plan next PLAN` and send the input it prints, unchanged. For a local file it names the upload to make first.

### "The circuit breaker is open"

Three billable calls in a row ended in authentication, lock or unclassified failures. Check the sign-in with `/mcp` and the account balance on fal's dashboard, then close the breaker:

```bash
falkit breaker reset
```

### "An identical call (ID) was put to the person and no reply was recorded"

A call was asked about and the answer was never recorded. It was declined, or it is running. Don't resubmit. If it was declined, `falkit orphans --release ID --reason TEXT` frees the money, and so does the end of the session that asked. If it was approved, check the fal dashboard first. `falkit orphans` lists the call after 180 s.

### "An identical call is already in flight as ..."

The same request is still running. Poll it with `wait_for_jobs` and don't resubmit. After its result is recorded, an identical retake asks for confirmation.

### "run_model waits only N s and ENDPOINT is not marked sync_ok"

`run_model` would time out and leave a running job with no recorded id. Use `submit_job`, then `wait_for_jobs`.

### "No price rule exists for ENDPOINT" and "This input cannot be priced"

The guard reserves a cost before the call, so it refuses what it cannot price. Use a priced endpoint. To add one, the endpoint needs a dated row in `plugins/fal-media/data/models.json`. `falkit estimate` shows the same refusal offline and calls nothing.

### "The ledger has N damaged line(s) ... so spending is stopped until it is checked."

A line of `ledger.jsonl` cannot be read. Run `falkit doctor`, which names the line and what to do.

### "The ledger cannot be used (...)"

The guard could not lock or read the ledger, so it could not reserve. Try again in a moment. If it persists, run `falkit doctor`.

### "The fal tool NAME is not audited by the fal-media plugin, so it is blocked."

The guard knows a fixed list of fal tools (`data/tools.json`) and denies any other. Use the documented tools, or run `falkit doctor`.

### "Inline base64 of N characters is too large for a tool call."

Send the file in two steps. Call `upload_file` with `prepare_upload` true, `file_name` and `file_size`, then run `falkit upload PATH --url UPLOAD_URL --file-url FILE_URL`, and pass the `file_url` of that answer on. `falkit media prepare` prints these steps for the files of a plan.

### "fal-media guard: needs Python 3.11 or newer, found X; call blocked"

The hook runs `python3 -I` and the one on `PATH` is older than 3.11. Every fal call is blocked while this holds. Install Python 3.11 or newer, or disable the plugin with `claude plugin disable fal-media` from a terminal.

### "fal-media guard: cannot run falkit from PATH (...); call blocked"

The plugin files are damaged or incomplete, so the guard fails closed. Reinstall the plugin. See [Updating](getting-started.md#updating). To get out in the meantime, `claude plugin disable fal-media`.

### An upload is refused because its tags name a place

`falkit upload` refuses a file whose metadata holds a position. Prepare a copy without it with `falkit media prepare`, or upload the file as it is with `--keep-metadata` if the position may be public. See [Uploads and privacy](safety.md#uploads-and-privacy).

### A tool call needs the sign-in

`falkit doctor` cannot see the sign-in. In a session run `/mcp`, select `plugin:fal-media:fal` and choose Authenticate, or from a shell run `claude mcp login plugin:fal-media:fal`. A `claude -p` run cannot open a browser.

## Resolve guard

Denials show the rule and the place, for example `G1 (cleanup.py line 9): DeleteClips is banned: ...`. The rule table is in [safety.md](safety.md#resolve-guard).

### "G7 ... write to the project, but ... holds no backup (limit 30 min); run `dvr-backup` first"

A write-class call needs a project backup newer than the age limit. The message names the calls and the folder, and says either that the folder holds no backup or how old the newest one is. Run `dvr-backup` with the project open. A `.drp` exported by hand into the backup folder counts as well. The folder and the limit are `backup_dir` and `backup_max_age_minutes` in `~/.config/davinci-resolve/config.json`.

### "G6 ... render TargetDir 'PATH' is outside the render roots (none configured)"

The render folder must be one of `render_roots`. With the default empty list every path is denied. Run the skill `/davinci-resolve:resolve-init`, or `dvr-init plan` and `dvr-init apply`, to set the folders. A folder is accepted only under one of Resolve's Media Storage volumes, because Resolve opens a blocking dialog for any other.

### "G1 ...: NAME is banned: ...; ask the user to do it in Resolve"

Deleting is the user's job. G1 bans every `Delete*` call, and G2 bans `Quit`, `CloseProject`, `ArchiveProject` and `RenderWithQuickExport`. Do it in Resolve by hand. Writing the name as a string doesn't help, since G4 catches it.

### "G9" and "G11" asks

`run_script_unsafe`, `generate_lut` and `update_dctl` run code or write files that the guard cannot read, and starting Resolve is a decision for a person. The guard asks and the user decides. After a crash `dvr-doctor recover` starts Resolve with its checks.

### "G14 ... the guard failed on this call" or a config error

The guard blocks when it cannot decide. For a broken config the message names the file and says one of `... is not valid JSON`, `... must hold a JSON object`, `cannot read ...`, or names the key and what it must be (`render_roots must be a list of folder paths`, `backup_max_age_minutes must be a number of minutes`). Repair the file named. Without the file the defaults apply.

### "DaVinci Resolve guard: python3 is not on PATH, so this call cannot be checked"

Also `needs Python 3.11 or newer, found X` and `cannot load the plugin code in PATH`. The hook exits 2, which blocks the call. Put Python 3.11 or newer on `PATH`, or run `claude plugin disable davinci-resolve` in a normal terminal.

### A script that is fine is denied as too large

A script file over 1 MB is denied since it cannot be scanned. `kill -0 PID` is denied like any kill aimed at Resolve. `pgrep`, `ps` and `ss` are not blocked.

## Resolve itself

`dvr-doctor status` runs eleven checks (process, ports, dialog, scripting, project, build, config, render-roots, backup, disk, tools). A warning does not fail the run, and a failed check exits 1. Each failed line carries a fix.

| Line you see                                                                           | Cause and fix                                                                                |
| -------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------- |
| "Resolve is not running"                                                               | Start it. After a crash run `dvr-doctor recover`, otherwise ask the user to start it         |
| "nothing listens on port 1144, so scripting cannot connect"                            | Set External scripting using to Local or Network in Preferences > System > General           |
| "a blocking dialog is open in Resolve: every scripting call hangs until a person ..."  | Dismiss the dialog in Resolve. Don't retry in a loop                                         |
| scripting fails with no answer                                                         | Resolve may be frozen by a dialog the check could not see. Look at its window and dismiss it |
| "no project is open"                                                                   | Open a saved project. Sessions bind to one by name                                           |
| "'Untitled Project' is open: sessions refuse it, and SaveProject opens a dialog on it" | Save it under a name or open another project                                                 |
| "no .drp backup in DIR: the guard denies a change until one ..."                       | Run `dvr-backup`                                                                             |
| render folders "outside every Media Storage volume"                                    | Choose folders under a volume, or add the volume in Resolve's Media Storage                  |
| "xwininfo is missing (package x11-utils): no dialog detection"                         | Install `x11-utils`, and run from the desktop session with `DISPLAY` set                     |
| "jq is missing: the guard starts Python for every Bash call"                           | Install `jq`. It is optional and only saves time                                             |

`dvr-backup` refuses with `a dialog is open in Resolve and would freeze every call: dismiss it, then run again` and with `no project is open in Resolve; open the project to back up first`. `dvr-backup` refuses `Untitled Project`, and `dvr-project` refuses one that was never saved but holds work, because saving it opens a dialog.

`dvr-doctor recover` refuses, with exit 2 and nothing started, when a Resolve process runs in any state, when port 1144 is held, when Resolve's crash archive has no fresh fault entry (newest within 30 minutes, signal 4, 6, 7, 8 or 11, Resolve alive for 15 minutes or more), when `/opt/resolve/bin/resolve` is not executable, when `DISPLAY` is not set, or when `--project` is blank or `Untitled Project`. A running Resolve is never restarted. A second crash on one step ends the work with a report instead of another start.

## Missing programs

| Message                                                                                                     | Where it appears                       | Fix                                                                         |
| ----------------------------------------------------------------------------------------------------------- | -------------------------------------- | --------------------------------------------------------------------------- |
| `ffmpeg is not on the PATH of this run` (or `ffprobe ...`)                                                  | any tool that starts them              | Install ffmpeg from the system's package manager. It provides both programs |
| `ffmpeg and ffprobe not found on PATH; install FFmpeg to measure files` (only the missing names are listed) | the file readers of `dvr-verify`       | The same                                                                    |
| `no Chrome found: install google-chrome or chromium, or set FFKIT_CHROME to its path`                       | `ffkit` and `animkit` renders of pages | Install Chrome or Chromium, or point `FFKIT_CHROME` at the binary           |
| `FFKIT_CHROME=NAME is not an executable file`                                                               | the same                               | Fix the path or unset the variable                                          |
| `FFKIT_GL=NAME is not a GL mode; use ...`                                                                   | the same                               | Use one of the modes the message lists (`auto`, `gpu` or `software`)        |
| `rhubarb is not on the PATH of this run; `animkit doctor` gives the install line`                           | `animkit` lip-sync                     | Install Rhubarb and put it on `PATH`. Run `animkit doctor`                  |
| `NAME is not installed`, `xwininfo is missing`, `claude is not on PATH`                                     | `dvr-doctor status`, `tools` check     | Install the program the line names                                          |

Each plugin has a checker for its own setup. `falkit doctor`, `dvr-doctor status` and `animkit doctor` list what is present. For model weights, `ffkit doctor weights`, `dvr-doctor weights` and `animkit doctor --fetch NAME` list or fetch the pinned files into the per-user cache. A fetch needs the network and disk space.

A Python package that a tool needs may be missing too. The tool that needs it stops and names the interpreter and the pip name to install. The wrappers run `python3 -I`, which ignores `pip install --user`. Install into that interpreter itself, or into a virtual environment that is active when Claude Code starts.

## Updating and installing

### The bundle updated but the plugins did not

Updating `mozg-video-suite` alone leaves its plugins at their old version (seen 2026-10-31, when the bundle at 0.2.0 kept dramaturgy and fal-media at 0.1.0). An installed copy changes only when the plugin's `version` string does. Update each one, then restart Claude Code. The commands are in [getting-started.md](getting-started.md#updating).

### A document is refused after an update

The plugins move in lockstep, and an older plugin can refuse a document that a newer one wrote. Update every plugin to the same version. See [contracts.md](contracts.md).

### The guards act in folders that have nothing to do with video

The default install is for every folder of the machine. Reinstall with `--scope project` or `--scope local`. See [Scope](getting-started.md#scope).

### The guard of a plugin must be switched off

From a terminal, outside Claude Code, run `claude plugin disable davinci-resolve` or `claude plugin disable fal-media`. The guards don't run with hooks off (`disableAllHooks`, `--bare`, safe mode), so the skills repeat the hard rules for that case.

### macOS or Windows

The hooks load but fail closed. Without `bash` or Python 3.11 or newer on `PATH` they block every call they guard. Disable the plugin there, or install `dramaturgy` alone. See [Platforms](safety.md#platforms).
