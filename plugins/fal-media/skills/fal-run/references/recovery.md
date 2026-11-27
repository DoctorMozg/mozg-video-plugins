# Recovery

<!-- toc:start -->

## Contents

- Resume after an interruption
- Orphans
- Notes: what a hook could not read
- Settle: the real charge
- The breaker
- A result that is gone
- Cancel
- Health of the ledger

<!-- toc:end -->

Every command below was run offline on 2026-10-25 against a scratch ledger with hook payloads built by hand; the outputs quoted are the ones printed. The dashboard steps need the user's eyes: the model cannot open fal's dashboard, and the Platform tool `fetch_model_requests` (class `platform_read` in `<plugin>/data/tools.json`) is UNTESTED against the live server.

## Resume after an interruption

A closed or compacted session loses nothing that matters: fal keeps queued and running jobs, and the ledger keeps what was reserved. A background timer does die with the session.

```bash
falkit plan status PLAN                  # exit 75 while a job is out
falkit ledger show --state pending       # every open call, with its request id
```

| `plan status` shows                                                                | Meaning                                                                               | Do                                                                                                                                                                                                                                                                                       |
| ---------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `pending ... job ID is still out` and `out: ENDPOINT, job ID; cancel_job stops it` | A request id exists.                                                                  | `check_job` with that `endpoint_id` and `request_id`, then the loop of `SKILL.md`.                                                                                                                                                                                                       |
| `completed ... its result is not verified yet; run falkit fetch`                   | The job finished.                                                                     | `falkit fetch --plan PLAN --step ID` (`--out DIR` too when the plan names no folder for the request). On `holds no file links`, run `get_job_result` first.                                                                                                                              |
| `reserved` with no job id, younger than 180 s                                      | The submit reply is not booked yet, or the question to the user is still open.        | Wait. Never submit.                                                                                                                                                                                                                                                                      |
| `reserved` or `orphaned`, older than 180 s                                         | No hook answered: the call may be running, or the user declined the question.         | See Orphans.                                                                                                                                                                                                                                                                             |
| `refused`, `failed`, `cancelled` (the plan is `stuck`)                             | The step ended without a file.                                                        | Report it (`references/refusals-and-failures.md`); a re-take is the user's call. A job still `pending` that fal's own answer reports as failed (`job_outcome: failed`): `falkit note CALL --failed --text REASON`, then `falkit settle CALL --usd 0` when the dashboard shows no charge. |
| `planned ... ready`                                                                | Not submitted yet.                                                                    | Start at `falkit plan next`.                                                                                                                                                                                                                                                             |
| `stuck` with `its input has N problem(s)`                                          | The step's input does not pass the plan's own checks (from the code, not run).        | Report the first problem; the plan is changed through `fal-plan`.                                                                                                                                                                                                                        |
| `stuck` with `the output of STEP has no recorded link`                             | A step that this one refers to has no fal address on record (from the code, not run). | `falkit note CALL --output URL` for the parent, with the address from the dashboard; otherwise a re-take of the parent, which is the user's call.                                                                                                                                        |
| `other calls, not in this plan: N, newest first`                                   | The plan changed after a submit (rehearsed: one edited word of a prompt).             | Read the old call before `plan next`: it was the same intention under another input, and the step is offered again as a new purchase. Ask the user.                                                                                                                                      |

A call that was asked about has a `reserved` row from the question on, marked asked. A crash after the user's yes leaves an orphan to list. A no leaves the row too, since no hook hears of a call that did not run: the end of the session that asked frees it, and while that session goes on it is an orphan once 180 s have passed (see Orphans).

## Orphans

An orphan is a reservation that no hook answered within 180 s, or a call in state `orphaned`. It may have started a job, or it is a question the user declined. It stays counted at its worst case, and an identical call is refused (`duplicate_orphaned`), so resubmitting is never the way out.

1. **List them.** `falkit orphans` prints `N orphan(s): ...`, one line each: call id, endpoint, the sent window (`asked TIME` for a call that was only put to the user), the marker (`none` for endpoints without one), the worst case and `not decided`. Exit 0 either way; with none it prints `no orphans: every reservation got an answer from the hooks`.
1. **Holds freed at a session end** come after the orphans in the same listing (`--json`: `released_at_session_end`): `N hold(s) freed when their session ended: ...`, one line each with call id, endpoint, `asked TIME`, `freed TIME`, marker and worst case, then the risk in plain words. The session put the question to the user and never saw an answer, so its end freed the hold. The call counts $0.00, `falkit ledger show` prints it as `released` with `reason released at session end ...`, and an identical call is no longer refused as a duplicate of it. **Accepted risk:** a call that the user approved and that was still running at fal when the session ended is undercounted until it is settled. The user looks each one up on the dashboard: `falkit settle CALL --usd X` sets the charge of a call that ran, and `falkit settle CALL --usd 0` takes one that did not run off the list. A request id or a result that turns up later (`falkit note`, or a poll of the job) counts the call again at its worst case until a charge is measured.
1. **The user looks at fal's dashboard,** request history (fal stores request inputs and outputs for 90 days, media-expiration page, 2026-10-25), for that endpoint around the sent time. For Seedance the marker (`end_user_id`, such as `boat-a1`) is in the stored input, which is why `store_payload` stays unset (the search by marker is UNTESTED against the real dashboard). On H3 Max, nano-banana and the other endpoints without `end_user_id` a plan's take is marked by its `seed`, the number `falkit orphans` prints as the marker. Without a marker, only time and endpoint identify the request, so the request id is the reliable key: `falkit note CALL --request-id RID` records one that a hook could not read.
1. **Decide, with the dashboard's words as the reason.** A row marked `asked` may be a question the user declined: ask which answer was given, and let the dashboard decide, where a declined call has no request.
   - No request: `falkit orphans --release CALL --reason "TEXT"`. Output: `released CALL ...: the $W it held is free and it counts for $0.00`, then `an identical call is no longer refused as a duplicate of it`. A missing `--reason` exits 2.
   - A request exists and its output is still on the dashboard: `falkit note CALL --request-id RID --output URL` (see Notes below) turns the orphan into a completed call, `falkit fetch CALL --out DIR` fetches it (rehearsed: `verified; the charge is $0.882`), and `falkit settle CALL --usd X` sets the dashboard's figure.
   - A request exists and no output is left: `falkit orphans --billed CALL --reason "TEXT"` keeps the worst case as the charge (`confirmed CALL ... as billed`), then `falkit settle CALL --usd X` with the dashboard's figure. The call stays an orphan, and an identical call is asked about as `duplicate_billed`.
1. **Never resubmit,** whatever the dashboard shows. Before the decision an identical call is denied (`duplicate_orphaned`); after `--billed` it is asked about as `duplicate_billed` and the text names the `falkit note` line (rehearsed 2026-10-25, `references/guard-answers.md`, 'Repeats after an orphan, and the live price').

## Notes: what a hook could not read

Every parser of a fal reply is UNTESTED, so a reply may arrive that the Post hook could not read: no request id, no output links. The model saw the reply; the ledger did not.

```bash
falkit note CALL --request-id RID                          # the id that fal gave in the reply
falkit note CALL --output https://v3.fal.media/files/... --output https://...   # links copied from the reply or the dashboard
falkit note CALL --text "reply had no status_url"          # a remark kept with the note
```

`CALL` is the `tool_use_id` printed by `falkit ledger show`. Rehearsed output: `noted for CALL (ENDPOINT): request id ... and 1 output address(es)`, then `CALL is now completed` and `next: falkit fetch CALL --out DIR`. A note is refused (exit 3) when the call is already `verified` or `fetched`, already has another request id, when the id belongs to another call, when the call already holds output addresses (kept from its first completion, because the stored result expires), or when an address is not https on one of fal's hosts; no flag at all exits 2. A signed address is stored without its query or port, and the note says so. Links must be copied from a real reply or the dashboard, never made up.

## Settle: the real charge

`falkit settle CALL --usd X --reason "TEXT"` writes the cost read off the dashboard. It replaces the worst case, wins over every later answer, and frees the rest of the reservation: `settled CALL (ENDPOINT) at $0.88; it was counted at $1.9866 as a firm charge, state verified`. CALL is a call id or a request id. `--usd 0` frees a call that fal did not bill (rehearsed on a cancelled job: `settled H1 ... at $0.00`). A negative amount exits 2.

The figure is the user's, from the invoice or the dashboard. An estimate is never entered: the held worst case is what protects the caps until the real number is known. `falkit fetch` estimates the charge from the files where the files fix the price (rehearsed for an image and a Seedance text-to-video clip, and printed on the `verified;` line), and a speech call from the characters its reservation was priced on (`counted from the request, not read off the dashboard`; UNTESTED against an invoice); a reference-to-video clip stays at its worst case until a settle.

## The breaker

Three failures in a row of the kinds authentication, lock and unclassified open it, and every billable call is then denied. Stop at the first such failure and tell the user what the error text said. `falkit doctor` prints the `breaker` line. After the cause is understood (the sign-in, the balance, the account): `falkit breaker reset --reason "TEXT"`, which prints `breaker reset: 3 failures in a row are cleared`. It is refused with exit 3 while closed. A reset is never a way to keep a loop going.

## A result that is gone

If the poll shows COMPLETED late, or `get_job_result` fails, or a link answers 403, 404 or 410 (`falkit` prints `the server answered 404; the link has probably expired or was never valid`), nothing in this plugin can bring the file back: "Expired files are permanently deleted and cannot be recovered" (fal media-expiration page, 2026-10-25). fal keeps a stored result about 1 hour, about 6 minutes from 10 KB, and for the storage period when payload storage is on (queue result page, 2026-10-25); that `get_job_result` follows those windows is UNTESTED; the user-scope server's `wait_for_jobs` in result mode returned a job 25 minutes old in full (2026-11-19), and generated files were still served at 18.6 days (n=9). Do not loop on `falkit fetch`.

1. Tell the user: the call, the request id, the time of COMPLETED and the error text.
1. The user checks the dashboard for the output (history keeps inputs and outputs for 90 days by default, per the media page). A link copied from there goes in with `falkit note CALL --output URL`, then `falkit fetch CALL --out DIR`.
1. If nothing is left, the held worst case stays until the user settles it, and a re-take (`falkit plan next PLAN --step ID`) is a new purchase that needs their yes.

## Cancel

`cancel_job` only when the user asks, with `endpoint_id` and `request_id`. A queued request is removed and never processed; a running one "may still complete if the app does not handle cancellation", and the pages do not say whether a cancelled running job is billed (queue and MCP pages, 2026-10-25). The queue page lists the REST answers: 200 removed from the queue, 202 cancellation signal sent and the request can still complete, 400 already finished, 404 unknown id or another account; on 2026-11-19 the user-scope server answered `cancellation_requested` for two jobs already running, and both completed with a full file and counted as charged in the ledger (billing of a cancelled running job is UNTESTED, and so are the other answers), so a cancel is followed by one more `check_job`. The ledger therefore keeps the worst case: `falkit ledger show` prints `cancelled ... held $0.042`, and the step is `stuck` (`held $0.042; cancelled`). The user reads the dashboard and settles (`falkit settle CALL --usd 0 --reason "TEXT"` when it shows no charge). A re-take is `falkit plan next PLAN --step ID`.

## Health of the ledger

`falkit doctor` prints one line per check: `python`, `claude`, `ffprobe`, `ffmpeg`, `key`, `home`, `ledger`, `budget`, `breaker`, `orphans`, `unaudited`, `prices`, `schemas`, `tools`, `uploads`, `answers` (16 on 2026-10-30). Rehearsed: all `ok` in a clean scratch home with exit 0, and exit 4 with a `Fix:` text for no budget, a home open to other users (mode 0775) and an open breaker. A damaged ledger is reported by `falkit ledger show` and `falkit doctor` and is never repaired by hand; spending stops (`ledger_damaged`) until the user has looked. A damaged `uploads.jsonl` is reported by `falkit doctor` with its first bad line and the reason; nothing is denied, but a file on that line looks not uploaded. The `key` line checks that no `FAL_KEY` sits in the environment: the plugin's server takes no key.
