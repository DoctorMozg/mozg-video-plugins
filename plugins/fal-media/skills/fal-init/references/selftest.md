# Self-test

- Preconditions
- The test folder
- The plan
- Free contact
- The estimate and the yes
- The image
- The first clip
- The second clip, left pending
- Closing
- When something stops the run
- What the user gets back

The first real contact with fal. Expected cost about $2, ceiling $5 (plugin design, 2026-10-18). It is the user's own run: the model proposes each step, runs the `falkit` commands and the MCP calls the user has approved, and stops at the first surprise. What it measures: the sign-in, the parsers of fal's bodies, the unit of the Seedance price, the cost question before a clip, and the resume path. The raw bodies become fixtures for the parsers; the dashboard comparison closes the run.

Uppercase words such as `FOLDER`, `CALL`, `REQUEST_ID` and `URL` below are placeholders. The MCP tool names carry the prefix `mcp__plugin_fal-media_fal__` (`mcp__fal__` for a user-scope server, see `references/sign-in.md`).

<!-- toc:start -->

## Contents

- Preconditions
- The test folder
- The plan
- Free contact
- The estimate and the yes
- The image
- The first clip
- The second clip, left pending
- Closing
- When something stops the run
- What the user gets back

<!-- toc:end -->

## Preconditions

All of them hold before the first billable call. Each has the output that proves it.

1. `falkit doctor` ends in exit 0 and `fail` appears nowhere (a budget exists, and the `ml` packages are installed).
1. `falkit budget show` ends in `guard: billable calls go on` and its `left` figures cover the worst case of the plan (next sections). The suggestion of the skill is `falkit budget set --total 5 --daily 3 --confirm-above 0.5`: the total equals the ceiling, and the threshold makes each clip ask.
1. The user reported `/mcp` with a checkmark for the `fal` server, and the tools are loaded. They may be deferred: load them with ToolSearch in one call, `select:` followed by the full names of `search_models`, `get_model_schema`, `get_pricing`, `run_model`, `submit_job`, `check_job` and `get_job_result`.
1. A free `get_pricing` has answered and the `answers` line of `falkit doctor` counts at least 1 (the Post hook runs).
1. The user named a test folder: a path that does not exist yet, outside real work. An example pattern is `<test folder>/fal-media/selftest_<date>`. The disk has room for some tens of megabytes (`df -h` of the parent).

## The test folder

```bash
test ! -e FOLDER && mkdir -p FOLDER/files FOLDER/raw && echo made
```

Pass: it prints `made`. An existing path means a different path, never reuse. Layout: `plan.json`, `files/` for outputs, `raw/` for fal's bodies, `INDEX.md` for one line per file.

## The plan

The prompts are people-free and plain on purpose. Write this to `FOLDER/plan.json` (`output_dir` is optional and left out):

```json
{
  "contract_version": "0.1.0",
  "plan_id": "selftest-1",
  "project": "selftest",
  "requests": [
    {
      "id": "still",
      "kind": "image",
      "endpoint": "google/nano-banana-2.1",
      "input": {
        "prompt": "A small wooden boat moored at an empty pier at dawn, calm water, low mist, flat pastel illustration.",
        "aspect_ratio": "16:9",
        "resolution": "1K",
        "num_images": 1
      }
    },
    {
      "id": "clip-a",
      "kind": "video",
      "endpoint": "bytedance/seedance-2.5/text-to-video",
      "input": {
        "prompt": "A paper boat drifts across a still puddle in soft morning light, slow gentle ripples.",
        "duration": "4",
        "resolution": "480p",
        "aspect_ratio": "16:9",
        "generate_audio": true
      },
      "expect": { "duration_s": 4 }
    },
    {
      "id": "clip-b",
      "kind": "video",
      "endpoint": "bytedance/seedance-2.5/text-to-video",
      "input": {
        "prompt": "Rain falls on a quiet empty harbour at dusk, moored boats rocking gently.",
        "duration": "4",
        "resolution": "480p",
        "aspect_ratio": "16:9",
        "generate_audio": true
      },
      "expect": { "duration_s": 4 }
    }
  ]
}
```

`duration` is the string `"4"`: `auto` or a missing duration is priced as the longest clip, 30 s (`falkit estimate` says so: "duration auto or not given: counted as 30 s"). Resolution, aspect ratio and sound are explicit. Check it:

```bash
falkit plan check FOLDER/plan.json
```

Pass: exit 0. A different request needs the fields of `falkit schema ENDPOINT --template`.

## Free contact

No money moves. Every body is saved: `get_pricing` and `get_model_schema` answers are kept by the Post hook under `seen/` of the ledger home (the path is in the `home` line of `falkit doctor`) and are copied with `cp`; the answers of the other tools are written verbatim, unedited, to `FOLDER/raw/NN_<tool>[_<request id of the plan>].json` (`.txt` if the body is not JSON), numbered in the order of the calls (`01_search_models.json`, `02_run_model_still.json`, `03_submit_job_clip-a.json`, and so on). A body that holds something shaped like a key is masked and noted in `INDEX.md`.

1. `search_models` with `{"query": "seedance 2.5 text to video", "limit": 3}`. Pass: a list of models. Save the body.
1. `get_pricing` once for each endpoint of the plan, one id per call: `{"endpoint_id": "google/nano-banana-2.1"}` and `{"endpoint_id": "bytedance/seedance-2.5/text-to-video"}`. The tool accepts several ids, but the Post hook splits such an answer by endpoint only when its rows have the shape of fal's REST page (UNTESTED as MCP; single-id answers for nano-banana-2.1 and Seedance 2.5 were read on 2026-11-19). A throttled reply carries `retry_after_seconds`: wait that long in a background command and ask once more. Then `falkit prices`, whose line starts with one of four marks. Pass: both endpoints listed, exit 0. `ok`: the body was understood and is within 5% of the bundled price. `ABOVE` (exit 1): above the bundled price by more than 5%, so the guard now asks before that endpoint; record the line. `--`: the price was read but not compared, because the unit is not one that the plugin can convert (the line ends in `not compared: the unit '...' is not one that can be compared`). For Seedance the bundled rule counts per 1000 tokens, derived from a price per second, so its line is the unit finding either way: record the percent gap of an `ok` or `ABOVE` line, or the `--` line. `??`: the hook kept the answer, but no price row could be read from it (another body shape, or a throttle): the saved file is the first parser fixture, so copy it and name it in the report.
1. `get_model_schema` once for each of `bytedance/seedance-2.5/text-to-video`, `bytedance/seedance-2.5/image-to-video` and `bytedance/seedance-2.5/reference-to-video`. One id per call: an answer for several cannot be split and is dropped. Then `falkit models drift`. Pass: exit 0, or exit 1 with the differences listed (a finding for the maintainer, not a failure of the setup).
1. Copy the saved answers: `cp -r SEEN_FOLDER/get_pricing SEEN_FOLDER/get_model_schema FOLDER/raw/` where `SEEN_FOLDER` is the `seen` folder inside the ledger home.

## The estimate and the yes

```bash
falkit estimate --plan FOLDER/plan.json
falkit budget show
```

The model states the expected and worst-case totals of the plan, what is left of the total and the daily cap, the ceiling of $5, and that Claude Code asks once for each clip (the threshold of 0.50). Pass: the user answers yes in words. Every price comes from these two commands, never from memory. A `cap_daily` or `cap_total` denial later means the user raises a cap or splits the test over two days; the model decides neither.

## The image

```bash
falkit plan next FOLDER/plan.json
```

Pass: it prints `next: still (image)`, the endpoint, a price line and the exact `input`. Send the MCP tool `run_model` (this endpoint is `sync_ok`; plan steps in `fal-run` go by `submit_job`, and the self-test is where the shape of a synchronous reply is measured) with `endpoint_id` and that input, unchanged. Pass: a reply with an image URL, saved raw, and `falkit ledger show` lists the call as `completed`. A call still `reserved` after the reply means the Post hook did not understand it: stop, the raw body is the finding. If `run_model` returns a request id instead of an output (it waits 45 s), the job runs: `check_job`, then `get_job_result`, and no second `run_model`. Then:

```bash
falkit fetch --plan FOLDER/plan.json --step still --out FOLDER/files --name selftest-still
```

Pass: exit 0, a file in `FOLDER/files`, and the ledger state `verified`.

## The first clip

```bash
falkit plan next FOLDER/plan.json
```

Pass: `next: clip-a (video)` with an `end_user_id` of `clip-a-a1` inside the input. That marker ties the call to the request in `falkit plan status`, so the printed input is sent exactly. Send `submit_job` (a Seedance endpoint is not `sync_ok`, and `run_model` is denied as `async_only`). The cost question appears first; the user answers it. Pass: a reply with `request_id`, `status_url`, `response_url` and `cancel_url`; saved raw; `falkit ledger show --state pending` lists the call with that request id.

Then wait and poll, never a second submit:

1. Wait in a background Bash command (`sleep` with `run_in_background`, never in the foreground), for the time the reply names in `poll_after_seconds` when it asks for longer, else 90 s the first time and 60 s after, never over 180 s apart. `fal-run` carries the polling procedure (`references/loop-and-waiting.md`).
1. `check_job` with `{"endpoint_id": "bytedance/seedance-2.5/text-to-video", "request_id": "REQUEST_ID"}`. Save the first reply and the one that reads `COMPLETED`.
1. On `COMPLETED`, call `get_job_result` at once with the same two fields, and save it. fal keeps the result about 1 hour after the request completes, about 6 minutes when it is 10 KB or larger, and for the storage period when payload storage is on (fal queue result page, `https://fal.ai/docs/inference-api/queue/result.md`, read 2026-10-25). That `get_job_result` follows the same windows is UNTESTED; the user-scope server's `wait_for_jobs` in result mode returned the full result of a job 25 minutes old (2026-11-19, payloads stored by default); reads at 2 hours and 1 day were not made.
1. `falkit fetch --plan FOLDER/plan.json --step clip-a --out FOLDER/files --name selftest-clip-a`. Pass: exit 0 (exit 75 means the job is still running: wait, poll again), the ledger state `verified`, and the file within the plan's `expect` (4 s).

## The second clip, left pending

1. `falkit plan next FOLDER/plan.json` offers `clip-b`. Send `submit_job` with the printed input and answer the cost question. Save the body.
1. `falkit plan status FOLDER/plan.json`. Pass: exit 75 and a line saying clip-b is `pending`, with `1 out`. Do not poll, do not fetch. The job keeps running and bills after the session ends, and the ledger holds its worst case until the fetch. If the user abandons the test, `cancel_job` with `endpoint_id` and `request_id` stops it (fal's docs do not say whether a job already running is still billed, so the reservation stays).
1. Write `INDEX.md` for the files so far, tell the user what to do next, and stop here for now: the user comes back after a gap, in this session or in a new one (`claude --continue`); only the plan path is needed, because the ids are in `falkit ledger show --state pending`. The longer the gap the more the test shows. Record the clock time of the submit, of the first `COMPLETED` poll and of `get_job_result`; the dashboard shows when the job finished.
1. After the gap: `check_job`, then `get_job_result`, both saved, then `falkit fetch --plan FOLDER/plan.json --step clip-b --out FOLDER/files --name selftest-clip-b`. No second submit; the guard denies an identical call in flight (`duplicate_in_flight`). Pass: `falkit plan status FOLDER/plan.json` exits 0 and all three requests read `verified`.
1. If the result is gone: save the error text raw, ask the user to copy the output address from the fal dashboard, record it with `falkit note CALL --output URL`, and fetch again. Say how long the gap was.

## Closing

```bash
falkit ledger show
falkit budget show
falkit orphans
falkit doctor
```

Pass: the three self-test calls read `verified`; `falkit orphans` says `no orphans: every reservation got an answer from the hooks` (exit 0); `falkit doctor` exits 0.

Money: the user reads the charges of the three requests on the fal dashboard, in the Active MCP account. Charges in another account mean that the sign-in was not what fal billed by: a finding. The model compares the charges with the `charged` figures of `falkit ledger show` (the ledger's figure is a formula, not an invoice). Where they differ, `falkit settle CALL --usd X --reason "fal dashboard, DATE"` writes the dashboard figure; the model never invents X.

`INDEX.md`: one line per file, written last, shown to the user:

```text
files/selftest-still.png | still: boat at a pier | google/nano-banana-2.1 | call TOOL_USE_ID | verified
files/selftest-clip-a.mp4 | clip-a: paper boat on a puddle, 4 s 480p | bytedance/seedance-2.5/text-to-video | call TOOL_USE_ID | verified
raw/03_submit_job_clip-a.json | submit_job reply, clip-a | bytedance/seedance-2.5/text-to-video | call TOOL_USE_ID | parser fixture
plan.json | the plan of this test | - | - | -
```

The call id is the first column of `falkit ledger show`.

## When something stops the run

| Event                                              | What the model does                                                                                                                                                    |
| -------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| A guard denial                                     | Quote the rule and the message. Change the approach, never repeat the call. `fal-run` lists the answers (`references/guard-answers.md`).                               |
| A guard ask                                        | The question belongs to the user. State it with the cost and wait.                                                                                                     |
| `/mcp` with a cross, or a 401 or 403 from a tool   | Stop. The sign-in step: `references/sign-in.md`. After 3 in a row the breaker opens; resetting it is the user's decision after the cause is understood.                |
| A billable call that returns an error or no answer | Read `falkit ledger show` and `falkit orphans` before anything else. Never resubmit; `falkit orphans` is the way out for a call no hook answered.                      |
| A refusal of the content filter                    | Report it as it is and save the body (a valuable fixture). Never rewrite the prompt to get past it.                                                                    |
| A call that stays `reserved` after a reply         | The reply was not understood. Save the body raw, stop, and name it in the report.                                                                                      |
| `falkit fetch` exits 3 or 1                        | Read its message; nothing is overwritten, and a file that failed the check is kept as `NAME.rejected`. Report it. Exit 4 means `ffprobe` is missing (`falkit doctor`). |
| Spend nears the ceiling of $5                      | Stop. A retake needs a fresh estimate and the user's yes.                                                                                                              |

## What the user gets back

- The server that answered (the plugin's `plugin:fal-media:fal` or a user-scope `fal`) and the account that was billed.
- The UNTESTED items now measured, each as confirmed, refuted or still open: the sign-in through a server that a plugin ships (`/mcp` with a checkmark, a priced `get_pricing`), the parsers (every call reached its state without a `falkit note`), the Seedance unit (`falkit prices`), the cost question before a clip, the wait of the stored result.
- The folder with `raw/` ready to become parser fixtures, and `INDEX.md`.
- The money: the ledger figures against the dashboard, and the `falkit settle` lines written, if any.
- The next step: `fal-plan`.
