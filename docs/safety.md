# Safety

What stops the suite from deleting a Resolve project, overspending on fal.ai or sending a file where it should not go, and where those protections end. Back to the [documentation index](README.md).

None of this is a security boundary. The guards prevent accidents and runaway loops. They do not stop a person, or a process that bypasses Claude Code's hooks, from doing the same things by hand.

## Where each protection lives

| Area                | Protection                                                                                            | Plugin          |
| ------------------- | ----------------------------------------------------------------------------------------------------- | --------------- |
| DaVinci Resolve     | A fail-closed `PreToolUse` hook that blocks deletes, quits, unsafe renders and edits without a backup | davinci-resolve |
| fal.ai spending     | Hooks that reserve a worst-case cost before each paid call and record the outcome after it            | fal-media       |
| Approvals           | Gates on the film's review page, answered through `AskUserQuestion`                                   | dramaturgy      |
| Uploads and privacy | `falkit upload` refuses files that name a place, and the plugins ship no key                          | fal-media       |

The hooks are loaded by Claude Code, so they do not run with hooks turned off (`disableAllHooks`, `--bare`, safe mode) or in claude.ai chat. Every skill repeats its plugin's hard rules for that case.

## Install the guards where the work happens

The default install applies to every folder on the machine. The Resolve hook inspects every `Bash` call, passes most at once and blocks one it cannot check. Add `--scope project` or `--scope local` to `claude plugin install` to confine the plugins, and both guards, to the folder of the video work. See [Scope](getting-started.md#scope).

## Resolve guard

A `PreToolUse` hook checks every `Bash` and `Monitor` command and every call of the `run_script`, `run_script_unsafe`, `launch_resolve`, `delete_dctl`, `delete_lut`, `generate_lut` and `update_dctl` tools of an MCP server whose name contains `davinci` or `resolve`. A server under any other name is not watched.

A denial reaches Claude with the rule and the place, for example:

```text
G1 (cleanup.py line 9): DeleteClips is banned: ...; ask the user to do it in Resolve
```

| Rule | What it stops                                                                                            | Answer |
| ---- | -------------------------------------------------------------------------------------------------------- | ------ |
| G1   | any `Delete*` call                                                                                       | deny   |
| G2   | `Quit`, `CloseProject`, `ArchiveProject`, `RenderWithQuickExport`, `DisableBackgroundTasks...`, `Fusion` | deny   |
| G3   | dynamic dispatch in a script: computed `getattr` or `setattr`, `exec`, `eval`, `compile`, `importlib`    | deny   |
| G4   | a banned call name written as a string                                                                   | deny   |
| G5   | `EnableUpload` set true, or an upload render preset                                                      | deny   |
| G6   | a literal render `TargetDir` outside `render_roots`                                                      | deny   |
| G7   | a write-class call while the backup folder holds no recent backup                                        | deny   |
| G8   | import of a `.drp`, `.drt`, `.drfx` or `.setting` file from outside the project folder                   | ask    |
| G9   | `run_script_unsafe`, `generate_lut` (runs Python) and `update_dctl` (writes a file Resolve compiles)     | ask    |
| G10  | `kill`, `pkill`, `killall` aimed at `resolve` or `fuscript`                                              | deny   |
| G11  | starting the Resolve binary, or `launch_resolve`                                                         | ask    |
| G12  | `-activate`, `-deactivate`, `-fastmode` on `resolve` or `fuscript`                                       | deny   |
| G13  | `delete_lut`, `delete_dctl`                                                                              | deny   |
| G14  | the guard itself failing: unreadable input, unparseable script, timeout, broken config                   | deny   |

The shell command is parsed. A script file named on the command line and the local files it imports (two levels) are read and scanned, Python with `ast` and Lua lexically. Text sent to `run_script` is always scanned. `data/api_classes.json` classifies every Resolve method as read, write, navigate or banned. There are no inline suppressions: a script that could write "allow" for itself would defeat the hook.

### Backup gate

Rule G7 denies a write-class call until the backup folder holds a non-empty `.drp` newer than the age limit. `dvr-backup` writes that file. A project exported by hand into the folder counts too. The gate cannot tell which project a backup belongs to.

### Configuration

The guard reads `~/.config/davinci-resolve/config.json`, or the file under `$XDG_CONFIG_HOME`. A missing file gives the defaults. A broken one blocks guarded calls, and the message names the file. `dvr-init` writes `render_roots`. The other keys are edited by hand.

| Key                      | Default            | Meaning                                                                                 |
| ------------------------ | ------------------ | --------------------------------------------------------------------------------------- |
| `backup_dir`             | `~/ResolveBackups` | where the gate looks for backups                                                        |
| `backup_max_age_minutes` | `30`               | age limit, above 0 and at most 1440                                                     |
| `render_roots`           | `[]`               | absolute folders a literal `TargetDir` may point into, empty denies every path under G6 |

Render folders must lie under one of Resolve's Media Storage volumes, because Resolve opens a blocking dialog for any other.

### Audit log

Every deny and ask is appended as one JSON line to `~/.local/state/davinci-resolve/guard.log` (or under `$XDG_STATE_HOME`). A line holds the time, tool, rules, up to eight places, a 12-character digest, the length and the permission mode. The command text is never stored and allowed calls are not logged. The log rotates at 1 MB, and its files are private (mode 0600). Internal diagnostics go to `guard-debug.log` in the same folder, never to stderr, because Claude Code hands stderr to the agent.

### Fail closed

When the guard cannot decide, it blocks. A broken install therefore blocks guarded calls until the plugin is disabled. In a normal terminal, outside Claude:

```bash
claude plugin disable davinci-resolve
```

### Known limits

- Shell scripts, Makefiles and other languages are not followed beyond the file named on the command line. `eval`, `-c "$CODE"` and computed pipelines into `sh` are not resolved.
- A helper module deeper than the import depth, or one that neither names Resolve nor imports a file that does, is not scanned.
- A script file changed between the check and the run is checked as it was. A script file over 1 MB is denied, since it cannot be scanned.
- A method name that a newer Resolve build adds is not blocked unless a rule covers its prefix. The stub-coverage test reports it.
- Other MCP servers, and a Resolve server registered under a name without `davinci` or `resolve`, bypass the guard. `dvr-init detect` lists every registration of the vendor's server and says which ones the guard does not see.
- The guard matches `Bash`, `Monitor` and the Resolve MCP tools only. It does not match the PowerShell tool.

The full list is in the [davinci-resolve README](../plugins/davinci-resolve/README.md).

### What was measured

On Claude Code 2.1.303, with a decoy server and a fake Resolve class, in default and `bypassPermissions` modes: denials hold in both and the rule text reaches the model, the decoy server saw no denied call, allowed calls run, `Monitor` is matched, and an `ask` that nobody can answer is denied. A hook costs about 0.12 s when Python runs (0.30 s on a cold bytecode cache) and nothing when the prefilter skips it.

Not tested: an `ask` answered by a person, and a Resolve tool called through a registered server. See [evidence.md](evidence.md).

### Rules for sessions

Beyond the hook, the project rules for work on Resolve are:

- Render only under a Media Storage volume of Resolve, to a new name.
- Compare the project name with the one the user named before every write, and write nothing when no name was given.
- Verify output with `ffprobe`.

## fal spend guard

Hooks watch every tool of an MCP server whose name carries the word `fal`. `PreToolUse` judges a billable call (`submit_job`, `run_model`) before it runs. `PostToolUse` and `PostToolUseFailure` record what happened. `SessionEnd` frees holds of questions that never got an answer, and `SessionStart` only reads, telling the session after a compaction or a resume where its fal run stands. None of them calls fal.

```mermaid
sequenceDiagram
    participant C as Claude
    participant Pre as Pre hook
    participant L as ledger
    participant F as fal server
    participant Post as Post hooks

    C->>Pre: submit_job or run_model
    Pre->>Pre: price it from data/models.json
    alt no budget, damaged ledger, open breaker, no price, plan form left
        Pre-->>C: deny, with the reason
    else within the budget
        Pre->>L: reserve the worst case
        Pre-->>C: allow, or ask the person
        C->>F: the call
        F-->>Post: the answer or the error
        Post->>L: request id, status, outputs or error kind
    end
```

### Budget as consent

With no budget set, every billable call is denied. The budget cap, together with the guard's confirm ask, is the user's consent to spend, so the price needs no separate yes before the first billable call. The estimate and the budget are shown. Setting or raising the cap is the user's decision.

```bash
falkit budget set --total 50 --daily 20
falkit budget show
```

`budget set` replaces the earlier budget as a whole, so a cap not given again is dropped. `--confirm-above` sets the cost from which a call asks first (default $5.00). The guard also asks when a call would use more than half of what remains, unless `falkit plan next` already offered that input at its shown worst case.

### What the Pre hook decides

The hook prices the request from `data/models.json` and reserves the worst case in the ledger. That is the expected price plus 5 percent, or the worst case at the price fal quoted last, whichever is larger. Then it approves the call itself, asks the person with the reservation already written, or denies.

It denies when:

- no budget is set
- the ledger is damaged
- three billable calls in a row failed with the authentication, lock or unclassified kinds (the circuit breaker is open)
- the endpoint or the input cannot be priced
- the input still holds a plan form (a string starting `@ref:`, `@tail:`, `@file:` or `@slice:`), which fal would take as plain text
- a cap (total or daily) would be broken
- an identical call is already in flight

`select_account` and the writers of the user's fal library are always asked. Any fal tool missing from `data/tools.json` is denied. `submit_jobs` is priced like `submit_job`: each request is held as its own call, and the batch is refused whole when one request is unpriced or the sum breaks a cap. Free tools such as `check_job`, `wait_for_jobs` and `estimate_cost` get no answer from the guard, so Claude Code's own permission flow decides.

To be asked every time, add `mcp__plugin_fal-media_fal__submit_job` and `mcp__plugin_fal-media_fal__run_model` to `permissions.ask` in the settings.

### Auto and bypass modes

A hook's question reaches nobody in the `auto` and `bypassPermissions` modes, and the call would run unseen. The guard therefore refuses a call it would ask about. Claude puts the question to the user with `AskUserQuestion` (Approve or Reject). Only on Approve does it run `falkit allow-once CALL` and send the identical call again within 30 minutes.

### The ledger

The ledger, its checkpoint, `hook.log`, the upload records and the journal live in `$FAL_MEDIA_HOME`, else `$XDG_DATA_HOME/mozg-video/fal-media`, else `~/.local/share/mozg-video/fal-media`, readable by the user only. Every `plan`, `run`, `fetch`, `recast`, `settle` and `budget` command prints the ledger it reads on stderr and warns when the hooks last wrote another folder. A project used from more than one Claude home pins one with `FAL_MEDIA_HOME` in the `env` of its `.claude/settings.json`. Whether that setting reaches the hooks of a live session is UNTESTED.

The ledger can count less than fal bills:

- A submit that ended in a clear error counts as free. fal's pricing page (2026-10-25) states that only for server errors (HTTP 500 and above).
- A call that ran without a reservation and cannot be priced counts as 0 and is noted.
- The worst case is an estimate and is not reconciled with the invoice.
- A call approved by the user and still running at fal when the session ended counts at $0.00 until `falkit settle` sets its charge.
- Spend by other clients or other servers, or with the hooks disabled, is not seen.

### Fail closed

When the Pre hook cannot run or decide (no Python 3.11, broken plugin data, unreadable input), every fal call is blocked with the reason. Run `falkit doctor`, and to get out, run in a terminal:

```bash
claude plugin disable fal-media
```

Messages and fixes are in [troubleshooting.md](troubleshooting.md).

### What was measured

The guard ran in live `claude -p` sessions against a stub fal server in eight scenarios (2026-10-28). A billed call through a user-scope server with a key header, under the guard, is UNTESTED. See [evidence.md](evidence.md).

## Gates and the review page

Each gate opens the film's review page, `<film>/review/index.html`, and the chat carries 5 to 10 lines with the path of the page, not the full message. The ask is `AskUserQuestion` with exactly Approve and Reject. Silence or no answer (a subagent, `claude -p`, `dontAsk`) is never an approval and stops the run as blocked.

`dramakit gates PACKAGE` prints the gates that a package's runtime takes and the skill that asks each. A run contract written with `dramakit autonomy` can merge the gates (`every`, `brief-and-final`, `final-only`), limit which takes are put to the user (`every`, `flagged`) and set whether findings are asked or fixed (`ask`, `auto-fix`). The contract records the user's own words and lives beside the package, outside the `production-package` schema.

The page is plain HTML opened from disk. It asks the network for nothing, and text from scripts and generators is set as text, never as markup.

## Uploads and privacy

- A file sent to fal's storage is public to anyone with its address by default (fal's CDN page), and fal states no default lifetime for it.
- Consent to upload is given by default. The skills name each file that goes up and do not ask.
- `falkit upload` refuses a file whose tags name a place unless `--keep-metadata` is given. `falkit media prepare` writes copies without the position data it can read. Both read the EXIF position of JPEG and PNG pictures and the location tags `ffprobe` shows. Position data in HEIC, WebP or TIFF files and in XMP or IPTC blocks is not looked for (UNTESTED).
- While an upload runs, its signed address is visible in the process list.
- Prompts and media references that Claude sends to fal travel to `https://mcp.fal.ai` under [fal's privacy policy](https://fal.ai/privacy).
- `falkit` makes no call to the fal account. Its network traffic is the CDN download of `falkit fetch`, the signed-address upload of `falkit upload` and the one download of each pinned model weight from Hugging Face, GitHub's file host or MediaPipe's bucket. The measures read frames and sound on the machine and send nothing.
- The journal (`journal.jsonl`) keeps the input of each billable call as sent, so the prompt is in it in plain text. It is local (mode 600), nothing uploads it and no command writes it into a film folder or a repository. Do not copy it where others can read it. Credential-like values, header lines, bearer tokens, strings shaped like a fal key, data URIs and texts over 20,000 characters are masked or cut before a row is written. A secret typed into a prompt in another shape is not found (UNTESTED).
- The `publish` plugin makes no network or paid call and uploads nothing.

### Signing in

The plugin ships no key. Its `.mcp.json` registers `https://mcp.fal.ai/mcp-relay` without a header, so Claude Code offers fal's browser sign-in. In a session run `/mcp`, select `plugin:fal-media:fal` and choose Authenticate. From a shell:

```bash
claude mcp login plugin:fal-media:fal
```

A `claude -p` run cannot open a browser, so sign in first. `falkit doctor` cannot see the sign-in, `/mcp` shows it. The OAuth route for a plugin-shipped server is UNTESTED, because neither Claude Code nor fal documents the token lifetime or scopes.

The guard covers the tools whichever way the user signs in. A user who prefers a key runs their own user-scope server named `fal` with a key header set up in their own terminal and files. The plugin never reads, prints or stores a key. A fal key is never a file in this repository, and a key must never be written to a plan or a ledger.

## Dramaturgy hook

`dramaturgy` ships one hook, the `PostToolUse` refresh of the review page. It blocks nothing and always exits 0. Whether claude.ai and Cowork load it is UNTESTED, and so is whether those hosts load a plugin with a `bin/` folder.

## Platforms

Linux is the tested platform. On macOS or Windows the guards still load, and each runs `bash` or `python3` as a hook that fails closed. Without `bash` or Python 3.11 or newer on `PATH` they block every call they guard. That follows from `onFailure: "block"` and was not tried on either system. There, install `dramaturgy` alone.
