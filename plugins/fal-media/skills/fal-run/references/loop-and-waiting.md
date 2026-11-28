# Loop and waiting

<!-- toc:start -->

## Contents

- Loading the tools
- The tools and their inputs
- One pass of the loop, rehearsed
- Waiting without blocking the session
- Statuses and what to do with each
- More than one request at once
- `falkit fetch`
- The ledger at each round
- Why `expiration_seconds` and `store_payload` stay unset
- Ledger states

<!-- toc:end -->

Vendor facts were read on 2026-10-25 from fal's pages: MCP (`https://fal.ai/docs/documentation/setting-up/mcp`), queue (`.../model-apis/inference/queue`), webhooks (`.../model-apis/inference/webhooks`) and media expiration (`.../model-apis/media-expiration`). Claude Code facts come from `https://code.claude.com/docs` (tools reference and interactive mode), same day. The `falkit` and hook behaviour below was run offline on 2026-10-25: hook payloads built by hand, a local stand-in for the CDN, no fal call, no key. Everything that depends on a real fal reply is UNTESTED, so the first real run is the user's and one job is watched before more are submitted.

## Loading the tools

```text
ToolSearch   query: select:mcp__plugin_fal-media_fal__submit_job,mcp__plugin_fal-media_fal__check_job,mcp__plugin_fal-media_fal__get_job_result,mcp__plugin_fal-media_fal__cancel_job,mcp__plugin_fal-media_fal__upload_file
```

- The short names come from `<plugin>/data/tools.json`; the prefix is Claude Code's name for a tool of the plugin's server `fal` (`<plugin>/.mcp.json`). A keyword search can return the tools of another server, so the exact-name form is the only one used.
- The user's own user-scope server named `fal` gives the same short names under `mcp__fal__`: `select:mcp__fal__submit_job,mcp__fal__check_job,mcp__fal__get_job_result,mcp__fal__cancel_job,mcp__fal__upload_file`. Try the plugin's prefix first; when it does not load and the user has that server, try this one. The prefix that returns all five schemas serves the whole run. A user-scope entry at the same URL hides the plugin's, so usually only one of the two loads.
- Passes when each of the five names returns a schema. `get_pricing`, `get_model_schema` and `search_models` belong to planning (`fal-plan`).
- A name that loads under neither prefix means the plugin is disabled, no server is connected, or the browser sign-in is missing: stop and hand over to `fal-init`.
- The guard's matcher covers both prefixes, and the hard rules allow only these two. The tools of a server under another name are never used, however they are named.

## The tools and their inputs

| Tool             | Class    | Inputs                                                                                                                                                                                      | Notes                                                                                                                                                                                                                                      |
| ---------------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `submit_job`     | billable | `endpoint_id`, `input`; optional `expiration_seconds`, `store_payload`                                                                                                                      | Replies at once with `request_id`, `status_url`, `response_url`, `cancel_url`. Every call starts a chargeable job.                                                                                                                         |
| `check_job`      | free     | `endpoint_id`, `request_id`; optional `status_url`                                                                                                                                          | Status only, costs nothing. Writes a ledger row only when the status changes.                                                                                                                                                              |
| `get_job_result` | free     | `endpoint_id`, `request_id`; optional `response_url`                                                                                                                                        | The output of a COMPLETED job. Call it on the poll that saw COMPLETED when that answer holds no result; fal's MCP server puts the result into the COMPLETED answer of `check_job` already.                                                 |
| `wait_for_jobs`  | free     | `jobs`: 1 to 32 items, each with a unique whole `index` (0 up), `endpoint_id`, `request_id` and optional `status_url`, `response_url`; optional `timeout_seconds` 0 to 40 (read 2026-11-14) | Waits for the jobs and returns each with its `result`. The Post hook files every job that ended with a result or an error, matched by request id and endpoint, as `check_job` and `get_job_result` would; a job still out changes nothing. |
| `cancel_job`     | free     | `endpoint_id`, `request_id`; optional `cancel_url`                                                                                                                                          | Queued: removed and never processed. Running: "may still complete" (queue page). Billing of a cancel is not stated.                                                                                                                        |
| `upload_file`    | upload   | `prepare_upload` with `file_name` and `file_size` (1 B to 90 MB), or `url`, or small `data`                                                                                                 | Only for the media forms of a plan (`references/media-forms.md`); a file outside a plan: `fal-assets`.                                                                                                                                     |
| `run_model`      | billable | like `submit_job`                                                                                                                                                                           | Not used for plan steps: it waits 45 s, then leaves a job; the guard answers `async_only` on every endpoint but `google/nano-banana-2.1` and the five speech ones. A lone `sync_ok` request: `fal-assets`.                                 |

`endpoint_id` is the `endpoint:` line of `falkit plan next`; `request_id` is read from the submit reply, or from the `out:` line of `falkit plan status`. The 45 s wait, the optional fields and the sentence "Do not resubmit to check progress: another `run_model` or `submit_job` call creates a new billable job" are on the MCP page (2026-10-25).

## One pass of the loop, rehearsed

Plan `paper-boat.json`: an image plate, then a 4 s Seedance `reference-to-video` clip that takes the plate as `image_urls: ["@ref:puddle-plate"]`. Shown as run on 2026-10-25; the two MCP steps are the hook payloads that a real call would have produced.

```text
$ falkit plan check paper-boat.json                       paper-boat.json: ok, 2 request(s)          exit 0
$ falkit estimate --plan paper-boat.json                  total of 2 requests: expected $0.922, worst case $0.9681   exit 0
$ falkit budget show                                      total: cap $5.00, left $5.00 ...           exit 0
$ falkit plan next paper-boat.json                        next: puddle-plate (image) / endpoint: google/nano-banana-2.1 / input: { ... }   exit 0
  submit_job {endpoint_id, input}  guard: Reserved up to $0.042 for google/nano-banana-2.1; $4.958 of the budget remains.
$ falkit plan status paper-boat.json                      puddle-plate  image  pending  held $0.042; job RID is still out     exit 75
  check_job x3 (IN_QUEUE, IN_PROGRESS, COMPLETED), then get_job_result
$ falkit plan status paper-boat.json                      puddle-plate  image  completed  ... its result is not verified yet; run falkit fetch   exit 0
$ falkit fetch --plan paper-boat.json --step puddle-plate --out generated --name puddle-plate
  fetched   generated/puddle-plate.png / 1024x576, no sound, 3062 bytes / verified; the charge is $0.04 (estimated from the files)   exit 0
$ falkit plan next paper-boat.json                        next: boat (video, take 1); input has image_urls: [the plate's fal URL] and end_user_id: boat-a1   exit 0
  ... the same five moves for the clip ...
$ falkit plan next paper-boat.json                        every request is verified (2 request(s))   exit 0
```

Three details that the transcript shows. The clip's `@ref` was replaced by the plate's fal URL only after the plate was verified, so a dependent request is submitted soon after its parent, before that URL expires. A Seedance input carries `end_user_id` (`boat-a1`: step id, take number): it is stored with the request payload (unless `store_payload` is `false`), so the dashboard search for an orphan can use it; that search is UNTESTED against the real dashboard. And the clip's charge stayed at the held worst case after `falkit fetch`: `verified; the worst case stays: this endpoint can take reference videos, which change the price and do not show in the finished file`. The user settles it from the dashboard (`references/recovery.md`, 'Settle: the real charge').

## Waiting without blocking the session

`falkit` makes no account call, so the shell cannot learn the state of a job. Only `check_job` and `wait_for_jobs` read it, and only the model calls MCP tools. Waiting is therefore a timer that wakes the session, and each wake-up is one poll.

```text
Bash   run_in_background: true   command: sleep 60      # returns a task id at once
```

- Claude Code starts the command as a background task and, when it exits, tells the session; the next turn begins there. Measured on 2026-10-25: a 20 s timer was accepted, other tool calls ran in between, the notification arrived after the exit with code 0. The output file of the timer need not be read.
- A foreground `sleep` blocks the turn and is refused by the harness. A foreground command that outruns its timeout (default 2 min, at most 10) is moved to the background, except one that starts with `sleep` (Claude Code tools reference, 2026-10-25).
- The notification is a system event. It carries no answer of the user and approves nothing; it only starts the next poll.
- Background tasks end when Claude Code exits. The jobs do not: fal keeps them in its queue, and a new session resumes from `falkit plan status`. Unattended runs (`claude -p`, CI) have a time limit on background commands; a long batch belongs in an interactive session.
- The `Monitor` tool is the alternative: a script that prints one line per tick gives one notification per tick (a watch lasts 5 min by default, 30 at most). It is not simpler for a single timer.

How often to poll, and why:

| Request kind             | First check after | Then every | Never further apart than |
| ------------------------ | ----------------- | ---------- | ------------------------ |
| image, speech, music     | 20 s              | 30 s       | 180 s                    |
| video (Seedance, H3 Max) | 90 s              | 60 s       | 180 s                    |

- A floor, because each poll costs a model turn and two hook processes on the ledger lock. fal states no polling interval and no rate limit on status or result calls (queue page, 2026-10-25), so the floor is cost, not a rule.
- A ceiling, because fal keeps the stored result about 1 hour after completion, or about 6 minutes when it is 10 KB or larger, and for the storage period when payload storage is on (queue result page and webhooks page, 2026-10-25). A reply that is only file links is small, so the hour should apply (the pages do not say what is measured), yet 180 s apart still gives two looks inside the shorter window. That `get_job_result` follows the same windows is UNTESTED.
- A reply that carries `poll_after_seconds` is obeyed when it asks for longer ("Respect `poll_after_seconds` when present", MCP page). Its unit is not stated on the page; the name says seconds.
- UNTESTED: no latency of Seedance 2.5 or H3 Max was measured. The first real take sets the numbers: write down the minutes between the submit and the COMPLETED poll and use them for the rest of the run.

## Statuses and what to do with each

| `check_job` status     | Meaning (queue page, 2026-10-25)                                   | Do                                                                                                                 |
| ---------------------- | ------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------ |
| IN_QUEUE               | "Request is received and stored. Waiting for an available runner." | Wait. Not an error, and not a reason to cancel or resubmit.                                                        |
| IN_PROGRESS            | "fal's dispatcher has routed the request to a runner."             | Wait. fal re-queues a request whose runner failed (up to 10 times); the page does not say which status shows then. |
| COMPLETED              | "Result is stored and available for retrieval"                     | `get_job_result` now unless the answer already holds the result, then `falkit fetch`.                              |
| COMPLETED with `error` | `error` and `error_type` are "present only if the request failed"  | A failure or a refusal: `references/refusals-and-failures.md`. Nothing to fetch.                                   |
| any other word         | The page lists no other status.                                    | Quote it to the user as it came; do not guess a meaning and do not resubmit.                                       |

A tool error on a poll (`check_job` or `get_job_result` itself failing) of kind server, timeout, validation or unclassified is only a note in the ledger: the call stays `pending` and the breaker stays closed (rehearsed with 503, 502, a timeout and an unknown text). Poll again at the next wake-up, and tell the user after three such errors in a row; the job may still be running. An error that names the sign-in or the account (401, locked) marks the call `failed`, keeps its money held and counts toward the breaker; the job may still run, and the next poll that shows COMPLETED takes the call back to `completed` (rehearsed). Tell the user at once, and do not resubmit.

A reply that carries the job's own status, FAILED, or COMPLETED with an error, is fal saying how the job ended, not a failed poll: the call is filed `failed` with the reason (a 422 such as `audio_duration_too_short` is kind validation) and is no longer out, so `plan next` offers the request again once its input is mended. A call that an older falkit left `pending` after such a reply is freed by one more `check_job` on its request id.

## More than one request at once

- After the first submit of a run, the next request waits until the first `check_job` shows IN_QUEUE or IN_PROGRESS. The reply parsers read the `submit_job`, `run_model` and `wait_for_jobs` replies of the user-scope server correctly (22 calls, 2026-11-19); the `check_job` and `get_job_result` shapes of the plugin's own server are UNTESTED; a submit whose reply was not read shows up as an orphan after one payment, not after a whole batch.
- `falkit plan next` keeps offering independent ready requests while a job is out (rehearsed on `harbour-morning.json`: with the image plate out, it offered `narration_s01` and exited 0, and the video shots showed `waits for harbour-plate`). When nothing independent is left it says `nothing to run now; a job is out, or a result waits for falkit fetch` and exits 75. A request that waits for the upload of a local file is held back the same way: with no job out, the words are `nothing to run now; a request waits for the upload of a file`, also exit 75, and the way on is `references/media-forms.md` (run 2026-10-30).
- Each submit passes the guard on its own. Worst cases add up against the caps; the guard does not bound the count of jobs, so keep no more out than one wake-up can poll.
- fal runs as many jobs at once as the account's concurrency limit allows and queues the rest (research of 2026-10-18: 2 for a new account, up to 40; not re-read today). A queued job is still a reserved job.
- One timer serves every job that is out: at each wake-up, `check_job` each of them once, or send them all in one `wait_for_jobs`. Its reply stands for `check_job` and `get_job_result` on each job that ended with a result in it; a job it returns still out is polled again at the next wake-up.

## `falkit fetch`

`falkit fetch --plan PLAN --step ID` downloads the files of every call of the step that has a result and is not yet `verified` (a candidate take too), checks them with `ffprobe` against the step's `expect`, and records the call as `verified`. `falkit fetch CALL --out DIR` takes a call by its `tool_use_id` or request id. Useful flags: `--last-frame` (also saves `NAME.last.png` of a video), `--url URL` (a link by hand; nothing is written to the ledger, so the file does not count as verified).

Where the files go, and what they are called:

- A plan with a `film_folder` and a request with an `out` needs no `--out`: the files go to `<plan folder>/<film_folder>/<out>` (a plan from `dramakit` uses `media/plates`, `media/frames`, `media/takes/ID`, `media/audio/voice`, `media/audio/music`) and are named `ID-tN`. `N` is the place of the call among the calls of that request in the ledger, oldest first, refused and failed calls counted, so the name stands for one row of `falkit ledger show`. Where an older call of the request left a file `ID-tM` in that folder and the plan no longer matches that call (an unmarked request whose input was edited), `N` goes past `M`. The same call fetched again gets the same name.
- An `--out` that is another folder than the plan's is refused, with both folders named, unless `--outside` is given.
- A request without a planned folder (an older plan, or no `out`) needs `--out DIR`, and without `--name` the file is named after the call id, as for `falkit fetch CALL`.
- Nothing is overwritten: a name that is taken is refused. A take that is already `verified` is left out of a `--step` run with a line `not fetched, CALL: ...`, as is a failed or refused one (journaled once) and one still out; a run with several calls prints a heading `CALL:` over each and, with `--json`, one document `{"calls": [...]}`. `--call CALL` picks one call of the request, and `--name` needs it when the request has several calls to fetch. When no call can be fetched, the one that stands for the request says why, and a pending one exits 75.

Checked on 2026-11-01 against made-up ledger rows and fake downloads (no fal call, no real CDN); the retake route by call was not run as a whole.

| Exit | Line printed (rehearsed)                                                                                    | Do                                                                                                           |
| ---- | ----------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------ |
| 0    | `fetched ...`, the `ffprobe` facts, `verified; the charge is ...`                                           | Go on with `falkit plan status`.                                                                             |
| 75   | `the call D1 is pending: it has no result yet`                                                              | Poll `check_job` or `wait_for_jobs`.                                                                         |
| 3    | `the call X finished, but its reply holds no file links`                                                    | `get_job_result` has not run. Run it, then fetch again.                                                      |
| 3    | `the call X is already verified: PATH`                                                                      | Nothing to do; the file exists.                                                                              |
| 3    | `rejected URL / kept as DIR/NAME.mp4.rejected / length is 2.00 s, the plan expects 4 s ...`                 | Report the mismatch. The take stays `completed` and its worst case stays held; a re-take is the user's call. |
| 3    | `http://... is refused: only https is allowed`, `the host 'example.com' is not one of fal's download hosts` | Only fal's CDN hosts download. Never add a host.                                                             |
| 3    | `the ledger has no call with the id 'X'`                                                                    | Wrong id: read `falkit ledger show`.                                                                         |
| 4    | `falkit: ffprobe is not installed or is not on PATH` (rehearsed)                                            | `falkit doctor`, then `fal-init`.                                                                            |
| 1    | a download or a last frame failed (read from the code, not run)                                             | Read the line; fetch again once; a second failure goes to the user.                                          |

Run `falkit fetch` once on a failed or refused call too (exit 3): only that puts the failure in the journal. Nothing is ever overwritten: a second rejected fetch of the same name is kept as `NAME.mp4.rejected.2`. `plan status` says `run falkit fetch` for a `completed` step even when the result links were never read; the exit-3 line above is the real signal (a proposal for `falkit`, not a bug of this skill).

## The ledger at each round

The takes gate (step 11) comes before the hand-over (step 12), so each round writes an export of its own first, with `<n>` the round of `--gate takes-<n>`:

```bash
falkit ledger export --plan PLAN --out <film>/review/ledger-takes-<n>.json
dramakit takes observe <film>/drama/package.json --ledger <film>/review/ledger-takes-<n>.json --json > <film>/review/observed-takes-<n>.json
dramakit review page <film>/drama/package.json --observed <film>/review/observed-takes-<n>.json --no-open
```

- The export is the record of the round, written for every plan. `--out` never replaces a file (`already exists and is never replaced`) and needs its folder (`the folder ... does not exist`); `review/` stands once a review page of the film has been written. A recast plan is given with another `--plan`, as at the hand-over. Each kept take carries what the judge saw at the out point of each window (`observed`) and the stretches that may be cut (`usable`). A take made against a speaker's voice file (`target_audio_url` or `audio_url`, a relip included) speaks from 0 s, so the scan's bad start does not shorten its `usable` head and the bind delivers the first word; a stretch typed with `review --use` still wins.
- The two `dramakit` lines run only where the dramaturgy plugin is installed and the plan was exported from `<film>/drama/package.json`; `dramakit` is called by its bare name, which the dramaturgy plugin puts on PATH while it is enabled. `takes observe` holds each kept take against the plan of its shot and gives each take that differs one proposal: `start_state` (the next shot starts from the frame the take ended on), `carried_sentence` (a sentence carries what a hand holds into the next shot) or `retake`. It exits 0 whatever differs and 2 when an input cannot be read. `review page --observed` writes those rows into the drama section of the same page; it exits 0, 1 when the section breaks the review-page contract, 2 when an input cannot be read or the page cannot be written. `--no-open` leaves the opening to `falkit review-page`, which follows with the round message.
- An exit 1 or 2 is said in the round message, and the gate goes on without the proposals.
- What the proposals mean for the answers, and who makes the package edit: `references/judging.md`, 'What stays with the user'.

Run on 2026-11-04 on the contract examples `harbour-morning` (package and ledger, laid out as a film): `takes observe` exited 0 with one take that differs (`s03`, a `start_state` for `s04`) and exited 2 for an export that was not there; `review page --observed --no-open` exited 0 and wrote the rows into the drama section. No film's round has gone through it (UNTESTED).

## Why `expiration_seconds` and `store_payload` stay unset

Both are optional fields of `submit_job` and `run_model` (MCP page, 2026-10-25). The guard neither prices nor hashes them, so only this rule keeps them out.

- `expiration_seconds`: "Positive CDN lifetime in seconds for generated media. Omit to use the account default." Fal's media page says expired files "are permanently deleted and cannot be recovered" and does not state the default. A short value shrinks the window in which `falkit fetch` can work; a long one is a storage choice that belongs to the user. Leave unset unless the user names a number.
- `store_payload`: "Set to `false` to disable request payload storage in fal and omit `recipe.input` from the response." The stored input is where the `end_user_id` marker of an orphan is searched in fal's request history; without it an orphan can only be decided by time and endpoint. A user who wants storage off for privacy accepts that, and the reply says so once.

## Ledger states

`reserved` (the guard held the worst case) to `pending` (a request id exists) to `completed` (the result links are stored) to `fetched` to `verified` (`ffprobe` passed; the charge is firm). Side exits: `refused`, `failed`, `cancelled`, `orphaned` and `released`. Held money counts against the caps until a charge is firm: a `verified` call whose price depends on a hidden input, a `refused` or `failed` call that was not turned away on the submit itself, and a `cancelled` call keep their worst case until `falkit settle` (`references/guard-answers.md`, 'Money words'). `falkit ledger show` prints one line per call with the state, reserved, held and charged sums, and the request id; `--state STATE`, `--since DAY` and `--json` filter it.
