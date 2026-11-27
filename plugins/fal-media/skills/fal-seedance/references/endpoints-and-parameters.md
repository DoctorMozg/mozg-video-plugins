# Seedance 2.5 endpoints and parameters

<!-- toc:start -->

## Contents

- Which endpoint
- Fields by endpoint
- Duration, resolution and aspect ratio
- Sound, seed, codec, bitrate and draft
- The call and the result
- Price
- Time
- Where the sources disagree
- Not measured
- Sources

<!-- toc:end -->

## Which endpoint

Ids come from `<plugin>/data/models.json`, fields from the schemas pinned on 2026-10-24. `falkit schema ENDPOINT` prints the fields and `falkit schema ENDPOINT --template` a request skeleton (both exit 0, run 2026-10-25).

| Endpoint                                    | Takes                                                               | Choose it when                                                                                       |
| ------------------------------------------- | ------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------- |
| `bytedance/seedance-2.5/text-to-video`      | `prompt`                                                            | no picture exists, or a prompt is only being probed                                                  |
| `bytedance/seedance-2.5/image-to-video`     | `image_url`, optional `end_image_url` and `prompt`                  | one plate is the first frame and its own shape sets the frame                                        |
| `bytedance/seedance-2.5/reference-to-video` | optional `image_urls`, `video_urls`, `audio_urls`, `prompt`, `task` | several things must look identical, a clip continues another, a recorded voice or footage is in play |

All three are queue endpoints (`sync_ok` false in the data): `submit_job`, `check_job`, `get_job_result`, then `falkit fetch`. The guard denies `run_model` for them: it "waits only 45 s" and "a timeout would leave a running job with no recorded id" (the guard's own words in a scratch run on 2026-10-25, no network).

## Fields by endpoint

`req` is required, `opt` optional, `-` not in the schema.

| Field                                    | Values                                                | text | image       | reference |
| ---------------------------------------- | ----------------------------------------------------- | ---- | ----------- | --------- |
| `prompt`                                 | text                                                  | req  | opt         | opt       |
| `image_url`                              | one URL                                               | -    | req         | -         |
| `end_image_url`                          | one URL, the last frame                               | -    | opt         | -         |
| `image_urls`, `video_urls`, `audio_urls` | lists of URLs, limits in the references file          | -    | -           | opt       |
| `task`                                   | `auto`, `reference` (default), `editing`, `extension` | -    | -           | opt       |
| `duration`                               | string: `auto` or `"4"` to `"30"`                     | opt  | opt         | opt       |
| `resolution`                             | `480p`, `720p` (default), `1080p`                     | opt  | opt         | opt       |
| `aspect_ratio`                           | `auto`, `21:9`, `16:9`, `4:3`, `1:1`, `3:4`, `9:16`   | opt  | `auto` only | opt       |
| `generate_audio`                         | boolean, default true                                 | opt  | opt         | opt       |
| `seed`                                   | integer                                               | -    | -           | opt       |
| `draft`, `bitrate_mode`, `codec`         | see below                                             | opt  | opt         | opt       |
| `end_user_id`                            | set by `falkit`, never written in a plan              | -    | -           | -         |

Start every request from `falkit schema ENDPOINT --template`. The reference-to-video skeleton ships `duration: "auto"` and `resolution: "720p"` (printed 2026-10-25), and both cost more than a planned request should: replace them, and delete `draft`, `bitrate_mode` and `codec` unless the user asked for them. fal's workflows guide: "Build the second frame by editing the first, never by writing a fresh text-to-image prompt."

## Duration, resolution and aspect ratio

- **Duration** is a string, whole seconds from `"4"` to `"30"`, or `auto` to let the model decide. Nothing below `"4"` exists, so a 2 s beat still costs 4 s. Absent or `auto` is priced as 30 s and asks at the guard (a text-to-video request without `duration` asked on 2026-10-25, the same one with `"6"` was reserved). An integer fails `falkit plan check`: an earlier pipeline's backend writes integers, the pinned schema says string, and the schema wins.
- **Length of the file.** `"5"` arrived as 5.041667 s and `"4"` at 1080p as 4.041667 s, one frame more at 24 fps (earlier pipeline probe, 2026-08-20). `falkit fetch` accepts a difference up to the larger of 0.5 s and 3 percent.
- **Resolution** has a default of 720p. Probe at `480p`. fal's reference-to-video page says to iterate there and re-run the winning seed at 720p; a seed does not repeat a take (see below), so the re-run is a new take. `1080p` is listed by the schema, and priced in `<plugin>/data/models.json` as a ceiling marked UNTESTED: plan it only when the user asks, and say the sources disagree (table below).
- **Aspect ratio** of image-to-video is `auto`: the frame follows the plate, so the plate decides it (fal's prompt-examples article) and is made in the wanted ratio. `falkit plan check` drops a plan default `aspect_ratio` for image-to-video with a note (run 2026-10-25). On the other two, `auto` lets the model choose: write the ratio for shots that will be cut together.
- **Frame rate** is 24 fps (fal's guides; every file an earlier pipeline probed on 2026-08-20 was 24/1).

Output sizes published on fal's three model pages (2026-10-25). The plugin has probed no Seedance file yet; image-to-video followed the plate in an earlier pipeline's runs (846 x 484 at 480p, 1904 x 1088 at 1080p, 2026-08-20), so this table is for text-to-video and reference-to-video.

| Ratio | 480p      | 720p       |
| ----- | --------- | ---------- |
| 21:9  | 992 x 432 | 1470 x 630 |
| 16:9  | 864 x 496 | 1280 x 720 |
| 4:3   | 752 x 560 | 1112 x 834 |
| 1:1   | 640 x 640 | 960 x 960  |
| 3:4   | 560 x 752 | 834 x 1112 |
| 9:16  | 496 x 864 | 720 x 1280 |

`falkit fetch` compares width and height exactly, so a plan promises `duration_s` and `has_audio` only, until one fetch has printed the probe of a real file.

## Sound, seed, codec, bitrate and draft

- **`generate_audio`** (default true) makes "sound effects, ambient sounds, and lip-synced speech" in the same pass (schema). The price is the same with or without sound, so it is a creative choice and never a saving. With `false` the file has no audio track, and `expect.has_audio` must say so.
- **`seed`** exists on reference-to-video only. `falkit plan check` refuses it on the other two (run 2026-10-25), but the guard does not read field names: a hand-typed `submit_job` with `seed` on image-to-video was reserved in a scratch run. Inputs therefore come from `falkit plan next`, never from memory. A seed does not repeat a take: the same body with `seed: 42`, sent twice, gave different clips (PSNR 16.4 and 16.8 dB; an earlier pipeline, 2026-10-04), and the schema itself says results "may still vary slightly". Whether a seed carries from 480p to 720p is UNTESTED, and this measurement is against it.
- **`draft`**: leave it out. It is a 480p preview with a `draft_id` to finish at 1080p within seven days, its price is unstated (the guard asks), and the finishing endpoint `bytedance/seedance-2.5/draft/complete` has no pinned schema and no price rule in the plugin (`falkit schema` exits 1, the guard denies it). A draft cannot be completed through this plugin.
- **`bitrate_mode: high`** is unpriced and asks; the estimate counts the standard rate. Leave it out unless asked. One vendor article (vs-2.0, 2026-08-18) says bitrate control is not exposed, the schema has the field.
- **`codec`** is `auto`, `H264` or `H265`, with no price effect stated. With `auto` an earlier pipeline got h264 8-bit at 480p and hevc 10-bit at 1080p (2026-08-20). Set it only when the next stop needs one.

## The call and the result

- `falkit plan next plan.json --step ID` prints the input to send, with `end_user_id` set to `<id>-a<take>` (for example `s01-a1`). It is the one field kept in fal's request history, and `falkit orphans` finds a call that got no reply by it. Send the input exactly as printed.
- The result holds `video` (a file), `seed` (the seed used, reported even where the input has none) and `draft_id`.
- **COMPLETED is a status, not a clip.** In an earlier pipeline's probes of 2026-08-30 all 10 refused requests of the refusal-rate probe were refused at the result call and none at submit, and 4 of 8 re-read jobs whose status read `Completed` answered `get_job_result` with HTTP 422 `content_policy_violation`. A result counts after `falkit fetch` and `ffprobe`.
- Read `get_job_result` at the first COMPLETED. fal keeps a job's result about 1 hour after completion, about 6 minutes when it is 10 KB or larger, and for the storage period when payload storage is on (fal queue result page, 2026-10-25); that `get_job_result` follows the same windows is UNTESTED; the user-scope server's `wait_for_jobs` in result mode returned the full result of a job 25 minutes old (2026-11-19, payloads stored by default); reads at 2 hours and 1 day were not made. This result is a file record, `seed` and `draft_id`, so the hour should apply. Running the loop is `fal-run`.

## Price

Prices are never copied into skill text: `falkit estimate` prints them, with the rule that made each figure.

- **Rule on fal's page** (reference-to-video, 2026-10-25): tokens = height x width x (input video seconds + output seconds) x 24 / 1024, priced per 1000 tokens by resolution. Image and audio references and generated sound add nothing. Any video reference makes its seconds count like output seconds, and multiplies the price by 0.6. The per-second figures on the pages are ceilings for 16:9 frames; the token rule is the authority; `get_pricing` read 0.0214 USD per 1000 tokens on 2026-11-19, 2.27 % under the bundled rate, and a dashboard figure to settle the unit is still missing (an earlier pipeline's 4 s clip at 480p, 864 x 496, is 40,176 tokens).
- **What `falkit` counts as the worst case** (`<plugin>/data/models.json`; each line seen in `falkit estimate` output on 2026-10-25):

| Input                       | Counted as                                         | Effect                                     |
| --------------------------- | -------------------------------------------------- | ------------------------------------------ |
| `duration` absent or `auto` | 30 s                                               | asks from the confirmation threshold       |
| any `video_urls`            | 30.2 s of input added to the output, price x 0.6   | see the ratios below                       |
| `draft: true`               | the 480p rate                                      | asks, the price is unstated                |
| `bitrate_mode: high`        | the standard rate                                  | asks, the price is unstated                |
| `task: editing`             | like `reference`: the estimator never reads `task` | can be below the bill, see the next bullet |

- **Video reference, ratio to the same request without it** (480p, `falkit estimate`, 2026-10-25): 5.1 for a 4 s clip, 3.6 for 6 s, 2.4 for 10 s, 1.2 for 30 s, which is `(30.2 + d) x 0.6 / d`. The real input is shorter than 30.2 s, so the real bill is lower; against an invoice this is UNTESTED. Trim the reference to the segment the shot needs, because input seconds are billed (fal's reference-to-video page and workflows guide).
- **`task: "editing"`** coerces `aspect_ratio` and `duration` to `auto`, so the billed length follows the source video, which the estimate cannot know. For a long source, compute `2 x source seconds x 0.6` at the rate by hand and say so.
- **Resolution**: the same clip at 720p estimates at about 2.1 times the 480p price (the per-second rates in `falkit estimate`, 2026-10-25), so a 720p re-run of a good 480p take is a second, dearer purchase.
- **Honest levers**: a shorter `duration`, `480p`, fewer takes, a shorter or no video reference. **Not levers**: `generate_audio`, `est_usd` in a plan (neither the estimator nor the guard reads it), `draft`.
- **Settlement.** For text-to-video and image-to-video `falkit fetch` books an estimated actual from the file (length, pixels). A reference-to-video call stays at its worst case, because a video reference changes the price and leaves no trace in the file: the user reads the figure on the fal dashboard, then `falkit settle CALL --usd FIGURE --reason 'dashboard'` records it (exit 0 in a scratch ledger). The figure is never guessed.
- **Refusals.** Whether fal bills a refused request is UNTESTED. fal's pricing page (2026-10-25) says "You pay only for successful outputs" and that server errors are never billed, and is silent on a refusal; an earlier pipeline's report quotes a fal FAQ line that a 422 "may still be charged if a runner spent GPU time", and its key could not read billing data. A refusal answered on the submit itself counts as free in the ledger; one that arrives at `get_job_result` (the usual shape for Seedance) keeps its worst-case reservation until the user settles it, `falkit settle CALL --usd 0 --reason 'dashboard shows no charge'` if the dashboard shows none.

## Time

Wall clock from submit to result, all from earlier pipeline runs, all with the default endpoint. Nothing else is measured; any other figure is UNTESTED.

| Case                                           | n      | Seconds                           | Source                              |
| ---------------------------------------------- | ------ | --------------------------------- | ----------------------------------- |
| image-to-video, 480p, 5 s, sound off           | 24     | min 67.7, median 162.0, max 480.7 | camera probes, 2026-08-20           |
| image-to-video, 1080p, 4 s                     | 1      | 248.2                             | same                                |
| reference-to-video, 480p, 4 s, 16:9, sound off | 9      | median 194, range 172 to 370      | earlier pipeline report, 2026-10-04 |
| reference-to-video, 480p, 30 s                 | 1 each | 349.7, 603.8 and 2061.1           | multishot probes, 2026-08-30        |

No job queued before it started (every job started within 0.3 s in that run). Not measured: 720p, sound on, video references (fal's reference-to-video page calls generations with video inputs the slowest of the three endpoints), text-to-video. The plugin design speaks of clips that take 35 to 65 minutes; no Seedance source for that was found. Plan for minutes to over half an hour per clip and never promise a time. Waiting without polling the model is `fal-run`.

## Where the sources disagree

| Topic                | One source says                                                                                      | Another says                                                                                | Used here                                          |
| -------------------- | ---------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------- | -------------------------------------------------- |
| Token notation       | `@Image1`: schemas, `llms.txt`, API page, fal guides, an earlier pipeline                            | `[Image1]`: prose and examples of the reference-to-video model page                         | `@Image1`; which one the model prefers is UNTESTED |
| 1080p                | schema and `llms.txt` list it; an earlier pipeline received a 1904 x 1088 clip                       | model pages, landing FAQ and workflows guide: 480p or 720p; vs-2.0 article: no 1080p on fal | listed, not planned unless asked                   |
| Bitrate control      | schema has `bitrate_mode`                                                                            | vs-2.0 article (2026-08-18): not exposed                                                    | field left out unless asked                        |
| Per-second price     | page headline per second                                                                             | token rule on the same page                                                                 | token rule; headline is a ceiling                  |
| `duration` type      | an earlier pipeline writes an integer                                                                | pinned schema: string                                                                       | string                                             |
| Model page vs schema | page lacks `task`, `draft`, `bitrate_mode`, `codec`, says `end_user_id` is "required for B2B access" | schema: all optional                                                                        | schema                                             |

Order of trust when sources differ: the pinned schema, then fal's `/api` and `llms.txt`, then model pages and guides (they lag), then an earlier pipeline's code (it targets its own backend).

## Not measured

- Any Seedance file through `falkit fetch` (no live run was made while writing this skill).
- Every dollar figure against an invoice: the token rule, the 0.6 factor, the 30.2 s assumption.
- Whether 1080p is served on fal today.
- Time at 720p, with sound on, with video references, for text-to-video.
- Whether a refused request is billed, and whether `get_job_result` follows the stored-result windows (about 1 hour, about 6 minutes from 10 KB).
- Which token notation the model follows better; Russian speech; the output of `task` values `editing` and `extension`; a seed carried from 480p to 720p.

## Sources

Read on 2026-10-25: the three model pages, their `/api` and `llms.txt` (fal.ai/models/bytedance/seedance-2.5/...), the `draft/complete` `llms.txt`, the landing page fal.ai/seedance-2.5 ("Last updated: October 20, 2026"), fal's guides (prompting guide, 2026-08-07; workflows, 2026-08-12; prompt examples, 2026-08-12; Seedance 2.5 versus 2.0, 2026-08-18), the MCP page, the queue result page and the pricing page. The schemas pinned in `<plugin>/data/schemas/`. An earlier pipeline as of 2026-10-06: its probes and its report of 2026-10-04. Runs of `falkit` and of the guard hook on scratch plans and a scratch ledger, 2026-10-25, without network.
