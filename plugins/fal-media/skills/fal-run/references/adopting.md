# Adopting passed work into a plan exported again

<!-- toc:start -->

## Contents

- When it applies
- The steps
- What decides a request
- A picture the judge repaired
- A fix chain carried into the new plan
- A picture or take the judge drew again
- A call made outside any plan
- Reading the output
- What an adoption changes
- Exit codes
- What stays with the user

<!-- toc:end -->

Built and tested offline on scratch ledgers; UNTESTED against rows that a live hook wrote. The output below is shaped like the real one, with made-up ids, words and hash.

## When it applies

A package exported again (`r2` after `r1`) writes a new plan file. `falkit plan status` matches a call to a request by the endpoint and the sha256 of the resolved input, so a request whose prompt was reworded matches nothing. It shows `planned` again, work the user already passed would be paid for twice, and every later request that takes `@ref:` of it cannot be offered.

`falkit plan adopt` lets a passed result of the old plan file stand for the same request of the new one when only the wording changed. NEW and OLD are two exports of the same package, so they usually share the `plan_id`. Where the real content changed (another reference, a longer clip, a new resolution), nothing is adopted and the request is made again as a new purchase.

## The steps

1. **Name the two files.** NEW is the plan just exported and OLD the plan of the earlier export (`film/drama/export/r2/plan.json` and `film/drama/export/r1/plan.json`). OLD stays where it is: the calls recorded for it are what the adoption reads.
1. **Look first.** `falkit plan adopt NEW --from OLD --reason "wording of the prompts only" --dry-run`. It writes nothing and sends nothing.
1. **Show the list to the user.** Quote the lines as printed, counts included. A `refused` line names what differs, and that request is made again. An `unjudged` note means nobody has looked at the old file: say so, and open the file if the user wants to see it.
1. **Run it for real after a yes.** The same command without `--dry-run`. The last line then reads `N row(s) written to the ledger`, and a second run writes nothing new.
1. **Go on with the loop.** `falkit plan status NEW`, then `falkit plan next NEW` (`fal-run`, steps 2 and 4). The adopted requests count as done, and the rest go through the loop as usual.

`--step ID` (repeatable) looks at the named requests only. The conditions still apply: an upstream request left out is not adopted, so a request that needs its output is refused.

## What decides a request

The walk follows the order of NEW's requests. A request is adopted when all of these hold:

1. It has no verified take of its own yet, and no call of it is out.
1. OLD has a request of the same id, the same kind and the same endpoint.
1. The take that `falkit plan status OLD` shows for it is verified and has a fetched or recorded output.
1. Nobody sent the take back. A `redo` in the ledger (from `falkit review`) stops it, and so does the standing of the take in the journal (`falkit journal`), where the physical judge's verdicts live: a judge's `redo`, such as a flag, stops it unless the agent or a user passed the file (a user's verdict outranks the agent's, and that one outranks the judge's). A take nobody judged may be adopted, and its line says `unjudged`.
1. The two inputs are equal apart from the `prompt` field and the take marker. Each is resolved the way `falkit plan next` sends it: OLD with OLD's outputs, NEW with NEW's outputs, adoptions made earlier in the same run included.

Any other difference refuses the request and names the fields: another reference, a duration, a resolution, image addresses, a field that only one side has. The walk follows the plan order, so an adopted first frame lets the clip that takes `@ref:` of it be compared and adopted in the same run. A request whose upstream request was not adopted is refused with `its input refers to ID, which has no result yet`.

## A picture the judge repaired

When the old plan holds fixes of a picture (`falkit judge fix` added `<request>-fix<n>`, each with `fixes` naming the picture it edits), the picture and its fixes form a chain, and the old plan's answer to "what stands for this request" is the last picture of the chain that passed, not the first.

- The walk takes the last link of the chain in the order of the old plan file that has a verified take with an output and was not sent back. In a chain a link also has to be vouched for: the physical judge or a user passed it. The agent's own `pass` alone does not vouch for a fix, because a fix exists since something was wrong.
- The inputs are compared at the head of the chain, the request of NEW against the request of OLD that was repaired, so a fix whose own prompt says what was changed does not count as a difference.
- The adopted call is the call of the fix. The line says `the call of the fix s05-fix1`, `falkit plan status NEW` says `adopted from plan.json, fix s05-fix1`, and the `adopted` row carries `fix_step`.
- When NEW repairs the picture itself (it holds its own fix of the request), nothing of OLD's chain is taken: the fixes of NEW stand as they are.
- A chain with no link that passed is refused: `no picture of its chain in the old plan passed: s05-fix1 was judged redo by the judge: <reason>; s05 was not passed by the judge or by a user`, newest first.
- A picture the judge flagged and nobody passed is refused even when it has no fix: `the old take was judged redo by the judge: <reason>`. Whoever wants it anyway passes it with `falkit review --by user --verdict pass`, and the next run takes it.

## A fix chain carried into the new plan

When the plate itself is unchanged in NEW, its old call stands as the plate's own take, the flagged picture included, so the fix call cannot stand for it and a request that took the fix picture would differ in `image_urls`. `plan adopt` therefore writes the fix chain of OLD into NEW before it walks the requests.

- A chain is carried when the plate request is equal in OLD and NEW (kind, endpoint, every input field, the prompt too), NEW has no fix or redraw of the plate and no request with the fix's id, the old chain is a plain line of fixes, the last link the judge or a user passed (and every link before it) has a verified take, and no request of NEW that takes the plate has a call of its own yet.
- The fix requests are copied from OLD in place after the plate, and every request of NEW that takes the plate now takes the last carried fix, so a request that is still unpaid also builds on the repaired picture. Calls and verdicts stay where they are: each fix call matches its request by its input, so no row is written for it, nothing is paid again and no call is counted twice.
- A plate whose brief changed is not carried. The line reads `not carried: plate-fix1 of plate: plate changed in the new plan (prompt), so its picture needs a new judgment`; judge the new picture (`falkit judge`). Where only the wording changed and the user confirms it, the rules above still adopt the chain's last passed call for the plate.
- Other reasons for `not carried` are printed the same way: no link was passed, a request already called the plain picture, or the chain holds redraws or repairs.
- `--dry-run` prints `would carry` and writes nothing; a real run edits the NEW plan file in place and ends with `the plan file was edited`. A run limited by `--step` does not edit it. `--json` adds `carried` and `not_carried`.

UNTESTED against a live film; built and run on scratch ledgers only.

## A picture or take the judge drew again

When the old plan holds redraws of a request (`falkit judge redraw` added `<request>-redraw<n>`, each with `redraws` naming the request it draws again), the request, its fixes and its redraws form one chain, and the rules of a repaired picture hold for it.

- The last link in the order of the old plan file that has a verified take with an output, was not sent back and was passed by the judge or a user stands for the request. The agent's own `pass` alone does not vouch for a link of a chain.
- The adopted call is the call of the redraw. The line says `the call of the redraw s05-redraw1`, `falkit plan status NEW` says `adopted from plan.json, redraw s05-redraw1`, the review page says the same beside the take, and the `adopted` row carries `redraw_step`.
- A chain none of whose links passed is refused with the reason of each, newest first, as for fixes. The inputs are compared at the head of the chain, the request itself.
- Whether an old redraw cured its fault is not decided here: the walk only takes over what the judge or the user passed.

## A call made outside any plan

A line or picture made with a lone call (a `submit_job` by hand, not `falkit plan next`) belongs to no request, so `ledger export` leaves it without `links` and the edit cannot place it. `--call` lets one such call stand for one request, on the user's word:

1. **Verify the call.** `falkit fetch TOOL_USE_ID --out DIR` writes the file and checks it; only a verified call can stand. Fetch never overwrites, so DIR is a new folder.
1. **Look first.** `falkit plan adopt PLAN --call TOOL_USE_ID --step ID --reason "the user's words" --dry-run`.
1. **Ask.** The inputs are not compared: the call may say other words than the request, so the reason is the whole ground. The user says yes to each call and request.
1. **Run it** without `--dry-run`. One `adopted` row is written, with no old plan file in it; `plan status` then counts the call as the request's take, and `ledger export --plan PLAN` gives it the request's `links`, such as its `narration_id`.

A call is refused when it is not verified, ran on another endpoint, has a file judged redo, or already stands for another request; a request with a verified take of its own is skipped. `--call` takes exactly one `--step`, and does not go with `--from` or `--legacy`.

## Reading the output

One line for each request, then a line of counts.

```text
plan pier-scene from plan.json (plan pier-scene, sha256 4b1e07c9a3d2): wording of the prompts only
  pier-plate  adopted  call toolu_01; prompt 41 -> 38 words
  s01         adopted  call toolu_02; prompt 63 -> 58 words; unjudged: nobody has looked at the old file
  s05         adopted  call toolu_05; the call of the fix s05-fix1; prompt 40 -> 37 words
  s02         refused  its input differs in resolution ("720p" -> "1080p")
  s03         skipped  it already has a verified take
adopted 3, refused 1, skipped 1; dry run, nothing written
```

| Line      | Meaning                                                                                                                                                                                                                                                                                                                  |
| --------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `adopted` | The old call stands for the request: its id, the prompt change as word counts before and after, and `unjudged` where it applies.                                                                                                                                                                                         |
| `refused` | The request looks like its old counterpart but cannot stand on it: the fields that differ, a verdict `redo` on the old take (with its reason), an input that refers to a request with no result yet, a local file with no recorded upload yet, or an old take that already stands for another request. It is made again. |
| `skipped` | Nothing to adopt: the request already has a verified take or is already adopted, a call of it is still out, the old plan has no request of that id, the kind or endpoint differs, the old plan has no call for it, or its old take is not verified (the line names its state) or has no fetched or recorded output.      |

The last line ends with `dry run, nothing written` or with `N row(s) written to the ledger`. `--json` prints one document with the keys `plan`, `plan_id`, `from_plan_id`, `from_file`, `from_file_sha256`, `reason`, `dry_run`, `written`, `counts`, `requests` (an adopted request carries `fix_step` where a fix stands for it) and `ledger`.

## What an adoption changes

- One `adopted` row is appended to the ledger for each adopted request, under the ledger lock: the new plan's `plan_id` and the request id, the id of the adopted call, the sha256 of the new request's resolved input, the old plan's id, the old plan file's sha256, its folder and file name (such as `r21/plan.json`, since two exports often share the name `plan.json`), the reason and the time.
- The adoption holds only while the new request's input still has that sha256. A later change to the request makes it `planned` again.
- `falkit plan status NEW` shows the request as `verified` with `adopted from` and the old folder and file name, and with `--json` the call carries an `adopted` object.
- `falkit plan next NEW` counts the request as done and offers the requests that wait on its output; the output link of the adopted call resolves `@ref:` for them.
- `falkit ledger export --plan NEW` exports the adopted call as the take of NEW's request: the step id, the plan id and the links come from NEW.
- `falkit review-page --plan NEW` adds a note beside the take, because its prompt is not the one the plan holds now.
- Nothing is sent to fal and nothing is paid. The money of an adopted call is the call's own, already in the ledger.
- An older `falkit` reads an `adopted` row as a damaged line, and so it does an `adopted` row that carries `fix_step` or `redraw_step`, so every install that shares the `falkit` home is updated before the first real run.
- The command reads the journal as well as the ledger, because the physical judge's verdicts are only there. A damaged line of the journal or a cut-off last row is a warning on stderr, and the verdicts that could be read are used; a journal that cannot be read at all stops the run (exit 1), since adopting without the judge's word could carry a flagged picture over.

## Exit codes

| Exit | Meaning                                                                                                                                                                                               |
| ---- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 0    | The command ran, also when some requests were refused or skipped.                                                                                                                                     |
| 1    | A plan file breaks the contract or the order of its requests, or the journal cannot be read; the problems are on stderr.                                                                              |
| 2    | A usage error: a file that is missing, NEW and OLD the same file, or a `--step` that NEW does not have.                                                                                               |
| 3    | The ledger has a damaged line and the run was not a dry run. `falkit` never repairs the ledger; `falkit doctor` names the line. A dry run on a damaged ledger still prints, with a warning on stderr. |

## What stays with the user

- Whether only the wording changed is the user's decision. The agent shows the `--dry-run` list and runs the command for real only after a yes.
- A request whose real content changed is made again, and so is a request refused for a `redo` verdict. Both go through `falkit plan next` as new purchases, with their price stated first (`fal-run`, step 3).
- NEW is not edited to make a request fit. The one edit `plan adopt` makes is the carried fix chain above, shown first by `--dry-run`. A change to a plan, a prompt or a reference goes through `fal-plan`.
