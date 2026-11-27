# Prompts written by an agent

A redraw is made from the prompt the code amended with the judge's findings. An agent can write that prompt again instead, from the picture the request is for. The two writers are `fal-media:stills-writer` (Nano Banana Pro and 2.1) and `fal-media:takes-writer` (Seedance 2.5, H3 and H3 Max), both on Opus with Read alone. An agent-written prompt needs no approval of its own: the guard's ask is what gates the spend, and the provenance is recorded.

## A redraw

1. `falkit judge redraw PLAN --step ID --answer FILE` adds `<root>-redraw<n>` with the code's amended prompt, its draft. A request the user sent back takes `--by user --sentence TEXT` in place of the answer (`references/judging.md`, Redraws); the writer's steps below are the same.
1. `falkit write brief PLAN --step <redraw id>` prints the writer's whole input as JSON: the draft and its hash, what a rewrite keeps (anchor lines, reference sentences and their order, named things, the draft's sentences that relate two of them, literals, sizes), the model's rules, the `length` block (the cap as a hard number, the words of the draft, whether the draft is near or over the cap, what to cut first and what is never cut: relations, attachments, counts and named parts), the earlier tries of the chain with their findings and the registry's corrections, `keep_out`, and, with `--notes FILE`, the owner's words as written. The owner's words come from the production package's `owner_notes`: the session writes the entries for the request's scene, shot and place to a file and passes it through `--notes`. The plan does not carry them.
1. The writer named in the brief's `writer` field gets that JSON alone. Its reply is the prompt text, saved to a new file.
1. `falkit write freeze PLAN --step <redraw id> --prompt FILE` runs the check and records the prompt. A refusal exits 3 and names the reasons: the same brief goes to the writer once more with them, and `--attempt 2` is passed. A second refusal keeps the code's draft, records `prompt_source.by` as `code` and says so. Then `falkit plan check`, and the redraw goes on as any other request.

`falkit write check PLAN --step ID --prompt FILE` runs the check alone. It refuses a prompt that is the draft with words added, loses an anchor line or a reference sentence, changes the order of the references, drops a named thing, a literal or a cover title, names a `keep_out` thing, or runs past the profile's cap (the brief states that cap). UNTESTED: that writers meet the cap on the first try with the length block; the first redraws after this change show it. A prompt that names a kept-out thing is refused whatever the reason it names it for: "no X" and "X out of frame" both draw X.

## A first draft

`falkit write list PLAN [--steps ID,ID]` lists the pictures and takes with no call and no recorded writer, and the agent each one needs. Each goes through brief, writer and freeze as above. `falkit plan check` then prints one note, `prompts: N of M written by agents`, which the plan message carries. The paid comparison below tied: 4 of 10 first looks passed for each arm over 20 H3 Max takes on 5 shots, so no first draft is written by an agent unless the user asks for it, and `fal-plan` does not dispatch one. That is one comparison on one model, so whether agent first drafts help elsewhere is UNTESTED. The writer of a redraw stays as described above.

## The comparison

`falkit write ab PLAN --steps ID,ID --prompts DIR --out FILE` writes a plan beside PLAN that draws each named take from the code's prompt and from the writer's (`DIR/<id>.txt`, after the same check), both sides carrying `prompt_source`. On an endpoint with an `end_user_id` the take is followed by `<id>-agent`: the same request on the same `seed`. On an endpoint whose seed marks each take (H3, H3 Max) two takes cannot share a seed, so the take is replaced by `<id>-code-1`, `<id>-code-2`, `<id>-agent-1` and `<id>-agent-2`: each arm draws twice, every draw takes the seed of its own marker, and the draws carry no joints (cut the plan to the shots under test, or the neighbours' joints name a request that is gone). Takes of an endpoint with no `seed` field (Seedance's image-to-video and text-to-video) are refused. A seed does not repeat a take, so the comparison is of prompts under like settings, not of identical pictures. The plan goes through the guard like any other.

`falkit write ab-report PLAN [--json]` reads the judge records of such a plan and counts, by arm and by shot, the takes that passed on their first look. A take with no judged file is counted apart.

`falkit write stats PLAN` reports, from the ledger and the judge records, the share of first redraws of a chain that passed on their first look, for the agent's prompts against the code's. A redraw with no judged take is counted apart. The numbers are small: read them as a count, not a rate.

## Where the provenance shows

`prompt_source` is on the request in the plan (`by`, `agent`, `draft_sha256`, `attempt`). The review page shows it under each attempt, so a take is read together with who wrote its prompt.
