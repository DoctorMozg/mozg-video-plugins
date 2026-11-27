# Budget, breaker and Platform MCP

- Setting the budget
- One home for a project
- What the caps count
- The guard's answers
- The breaker
- Orphans
- The Platform MCP

<!-- toc:start -->

## Contents

- Setting the budget
- One home for a project
- What the caps count
- The guard's answers
- The breaker
- Orphans
- The Platform MCP

<!-- toc:end -->

## Setting the budget

```bash
falkit budget set --total 5 --daily 3 --confirm-above 0.5
falkit budget show
```

What the first command prints (the numbers are the user's; measured on a scratch home, 2026-10-25):

```text
budget set: total $5.00, daily $3.00, asks first from $0.50, counting every call
guard: billable calls go on; up to $3.00 can still be reserved, and a call of $0.50 or more, or over half of what is left, asks first
```

With no budget, `falkit budget show` ends in `guard: every billable call is denied: no budget is set`. That is the intended start.

- The numbers are the user's. The model asks for the total, the daily cap (or none) and the confirmation threshold, and never picks them. For the self-test the suggestion is 5, 3 and 0.5: the total equals the test's ceiling.
- `falkit budget set` replaces the earlier budget as a whole, so every cap that should stay is given again. `--since YYYY-MM-DD` counts only calls started on that day or later.
- `--confirm-above` matters most. A guard `allow` runs the call with no prompt of Claude Code's own (hooks page, 2026-10-25), so the threshold is the only moment the user sees a billable call. The default is $5, above every call of the self-test, so nothing would ask. A call asks when its worst case is at or above the threshold, or above half of what is left. Under `claude -p` an `ask` stops the call in the default, auto and bypassPermissions modes (3 runs, Claude Code 2.1.328, 2026-11-19: the command did not run and the model got the reason as the tool's error). In an interactive session in auto mode the prompt reached nobody and the call ran (2 calls, 2026-11-19 and 2026-11-20), so in the `auto` and `bypassPermissions` modes the guard refuses an ask as `ask_unheard`, the agent asks in the chat, and `falkit allow-once` records the yes (`fal-run`, `references/guard-answers.md`). Whether the prompt reaches a person in default mode is UNTESTED.
- Raising a cap after a denial is never the model's decision. The model quotes the numbers of the denial and waits.

## One home for a project

The ledger, the budget, the journal, the upload records and the saved answers live in one folder, the home: `FAL_MEDIA_HOME` when it is set, else `$XDG_DATA_HOME/mozg-video/fal-media`, else `~/.local/share/mozg-video/fal-media` under the `HOME` that Claude Code runs with. A user who starts Claude Code with more than one `HOME` (a second profile, a home kept for one client) gets a ledger and a budget per home: one project's calls then count against two caps, and a session in the other home finds none of them to resume.

When more than one Claude home is in use, the project pins one home in its settings, merged into the file on the user's yes:

```json
{ "env": { "FAL_MEDIA_HOME": "/abs/path/to/one/folder" } }
```

The file is `.claude/settings.json` of the project folder, or `.claude/settings.local.json` when the pin is the user's alone; Claude Code ranks the local file first, and so does `falkit doctor`. The path is absolute, and the same folder serves every home.

- `falkit doctor` shows it on the `pin` line, reading only `env.FAL_MEDIA_HOME` of those two files in the working folder: `ok` when the pin names the home in use, or nothing pins one; `fail` when it names another folder (the session was started outside the project, so the settings did not reach the shell) or no absolute path; `warn` when a file cannot be read.
- `falkit budget show --project [DIR]` adds what the calls made in DIR (the working folder when left out) cost, by the folder each session recorded, and what the calls made elsewhere cost. The caps and the guard still count every call of the home.
- For a series, `--project SERIES_DIR` counts the calls made in the series folder, or `--series SERIES_ID --plan FILE`, with `--plan` once per episode, counts the calls those plans take, as `falkit ledger export` ties a call to its plan (the first plan given wins a call two of them take). The calls of other plans and those no plan takes count outside, the latter also on their own. `falkit journal list` and `stats` take `--series DIR` for the films inside the folder; a call fetched without `--plan` names no film and is counted outside.
- Each hook run records its home, pinned or not, in a file under the account's own home folder, which a changed `HOME` does not move. A paid or plan command that reads another home prints `falkit: WARNING the hooks last wrote the ledger under …`; where the hooks ran under the pin, the line says so and gives the `export FAL_MEDIA_HOME=…` that reads the same ledger. Before 2026-11-14 a pinned hook left no record, so a run outside the pin was not warned.
- A home used before the pin keeps its ledger; nothing moves its rows, and a merge of two ledgers is not built.
- Measured 2026-11-19 (Claude Code 2.1.328, `claude -p`, a probe plugin, a settings file passed with `--settings`): the `env` block reached the SessionStart, PreToolUse and SessionEnd hooks with the same values as Bash. UNTESTED: the project `.claude/settings.json` and `settings.local.json` files, the interactive session and other hosts. The `pin` line shows Bash. After the free `get_pricing` of the setup, the `answers` line counting it shows that the Post hook wrote into the pinned home.

## What the caps count

| State of a call                                                 | Counted as                                                                                                                                                                                                                      |
| --------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| reserved, pending, completed, fetched                           | held: the worst case that was reserved, until the charge is firm                                                                                                                                                                |
| verified (a fetch checked the file)                             | charged: the estimate from the measured file, by the price formula and not by fal's invoice (a speech call: its reservation without the margin, the characters sent at the recorded rate); a reference-to-video clip stays held |
| refused or failed on the call itself, with a free kind of error | charged 0: for `submit_job` any kind except `timeout` and `unclassified`, for `run_model` only `validation`                                                                                                                     |
| any other failure                                               | held at the worst case until a person settles it                                                                                                                                                                                |
| orphaned                                                        | held at the worst case                                                                                                                                                                                                          |
| settled with `falkit settle CALL --usd X --reason TEXT`         | charged X, after the dashboard showed the figure                                                                                                                                                                                |

`falkit budget show` prints both numbers per window: `charged` is firm, `held` is a worst case still counted. A cap compares the sum of both plus the new call. With a saved live price the guard reserves the larger of the bundled worst case and the worst case at that price; a call that asks holds that same figure from the question on (`fal-run`, `references/guard-answers.md`, 'How an answer reaches the session').

## The guard's answers

Every denial and ask with its text and the way out: `fal-run`, `references/guard-answers.md`. A denial is an answer: the approach changes, the same call is never repeated unchanged. An ask belongs to the user: the model states the message and waits. The rows that matter during setup are in the table of `SKILL.md`.

An ask looks like this in the prompt (numbers from a scratch ledger, 2026-10-25):

```text
submit_job on bytedance/seedance-2.5/text-to-video: up to $X (expected $Y). This call costs up to $X, at or above the confirmation threshold of $0.50.
```

## The breaker

It opens after 3 failures in a row of the kinds `auth` (401, 403, "unauthorized", "forbidden"), `lock` ("locked", "insufficient", "exhausted balance") or `unclassified` (any text the rules do not know). A failure of another kind (`server`, `timeout`, `validation`, `no_media_generated`) restarts the count, and so does a `pending`, `completed` or `refused` row. The content filter's refusals (`content_policy`, `model_moderated`) are `refused`, never a failure. A poll error of `check_job` or `get_job_result` of kind `server`, `timeout`, `validation` or `unclassified` is only noted and counts for nothing. While it is open every billable call is denied, and `falkit doctor` fails (`fail  breaker`, exit 4).

```bash
falkit breaker reset --reason "signed in again and checked with get_pricing"
falkit breaker reset
```

The first closes the breaker and prints `breaker reset: 3 failures in a row are cleared`. The second, on a closed breaker, prints `falkit: the breaker is closed (0 of 3 failures in a row), so there is nothing to reset` with exit 3. Both outputs were measured on a scratch ledger on 2026-10-25, with synthetic 401 texts handed to the plugin's own hook script.

- The cause comes first: a sign-in that is missing, expired or revoked (401, 403), an account that is locked or out of credit, or an error that nobody classified. A reset without a cause only buys three more failed calls.
- The model reports the cause and the evidence, asks, and resets on the user's yes. The reason goes into the ledger beside the reset.
- A call that failed with one of those errors keeps its worst case held. After the fal dashboard shows no charge for it, `falkit settle CALL --usd 0 --reason TEXT` releases the money (the first column of `falkit ledger show` is the call id).
- A failed free lookup (`get_pricing`, `get_model_schema`, `search_models`) is not written to the ledger, so a missing sign-in shows there at no cost and with no strike. That is why a free `get_pricing` precedes the first billable call.

## Orphans

A reservation that no hook answered within 180 s is orphaned: fal may have accepted the call and bills it if it ran, or the user declined a question that already held its worst case. `falkit orphans` lists each one with its window (`asked TIME` for a question), its marker and its held worst case. The model never submits an orphan again. The fal dashboard (or `fetch_model_requests` of the Platform MCP) shows whether it ran, then `falkit orphans --release ID --reason TEXT` frees the money or `falkit orphans --billed ID` keeps it. After `--billed` an identical call is asked about as `duplicate_billed`; after `--release` it blocks nothing. A question the user declined is also freed when its session ends: it then counts $0.00, and `falkit orphans` lists it in a second block until `falkit settle` decides it. The risk is accepted: a call that was approved and still ran at fal at that moment is undercounted until it is settled. `fal-run` carries the full procedure.

## The Platform MCP

An optional second MCP server for read-only lookups. It is off by default and the user's choice; the model offers it once and takes no for an answer. Read on 2026-10-25 from `https://fal.ai/docs/documentation/setting-up/platform-mcp`:

- Endpoint `https://api.fal.ai/v1/mcp/platform`, Streamable HTTP, header `Authorization: Key YOUR_FAL_KEY` ("not `Bearer`"). 16 tools; the server is "read-only: it can observe your account but never change it", and "write operations (like flushing a queue) are listed in the catalog but refuse to execute". It "still requires a fal API key": the OAuth relay of the main server "does not replace Platform MCP authentication", so this server needs a key although the main server signs in by OAuth (`references/sign-in.md`). Data "can lag real time by a few minutes", and answers carry an `as_of` marker. fal: "Prefer a Read-only key preset for account reads." The page also says the default `API` preset "covers model requests and some serverless request and metric tools".
- The guard knows six of the tools (class `platform_read`: no ledger row, and no decision, so Claude Code's permission flow decides): `fetch_model_requests` ("List requests made to fal models", needs `models:requests:read`), `get_usage` ("Serverless compute spend and machine-seconds by app", needs `billing:usage:read`), `list_namespaces`, `search_operations`, `describe_operation` and `invoke_operation`. The other ten concern serverless apps (`list_apps`, `fetch_requests`, `fetch_request_logs`, `get_analytics`, `fetch_events`, `list_revisions`, `get_runner_history`, `get_current_state`, `list_files`, `read_file`). The guard denies them as unaudited and `falkit doctor` then warns on `unaudited` until a maintainer adds rows.
- **Worth adding** to look up an orphan (`fetch_model_requests`), to compare fal's request history with `falkit ledger show` after a doubtful bill or a leak, or to keep that history inside Claude Code. **Not worth it** for the self-test or when the dashboard suffices. Whether the listing shows the input, where the `end_user_id` marker of a Seedance request sits, is UNTESTED.
- **What it cannot do.** `get_usage` reports serverless compute, not the cost of model generations, and the page names no balance or credit tool. The invoice stays in fal's dashboard. "The MCP server is free."
- **How to add it.** fal's command is `claude mcp add --transport http fal-platform https://api.fal.ai/v1/mcp/platform --header "Authorization: Key YOUR_FAL_KEY"`. It puts the key on a command line and into Claude Code's config in plain text, outside the secret handling of the plugin, and the line lands in shell history unless the shell skips it. So the user runs it in a terminal of their own, never the model and never in chat, with a separate key that the user creates at `https://fal.ai/dashboard/keys`: preset `READONLY` ("grants no write access"), an expiry (fal: from 1 hour to 1 year, or never; "An expired key cannot authenticate requests"), used for this server only. A key that shows up in chat is revoked there and replaced (`references/sign-in.md`). The name `fal-platform` keeps `fal` in it, so the guard's matcher covers `mcp__fal-platform__*`. `claude mcp remove fal-platform` takes it away.
- **Check.** After the user says it is added, `/mcp` shows `fal-platform` connected. The model loads `mcp__fal-platform__list_namespaces` with ToolSearch and calls it once. Whether the read-only preset carries `models:requests:read` is UNTESTED: the Platform page says the preset "covers the first-class tools" without listing them. The tools of this server are UNTESTED against the live service (`data/tools.json`).
