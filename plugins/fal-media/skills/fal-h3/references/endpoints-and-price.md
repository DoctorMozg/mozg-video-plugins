# H3 Max endpoints and price

<!-- toc:start -->

## Contents

- Which endpoint
- Fields by endpoint
- Reference limits
- Duration, resolution and aspect ratio
- Price
- Plain H3
- Repairs: insert, extend and lip-sync
- Worked estimates
- Time
- Where the sources disagree
- Not measured
- Sources

<!-- toc:end -->

## Which endpoint

Ids come from `<plugin>/data/models.json`, fields from the schemas pinned on 2026-10-31 by `scripts/pin_schemas.py` (public documents, no key). `falkit schema ENDPOINT` prints the fields and `falkit schema ENDPOINT --template` a request skeleton.

| Endpoint                            | Takes                                                                           | Choose it when                                                                |
| ----------------------------------- | ------------------------------------------------------------------------------- | ----------------------------------------------------------------------------- |
| `minimax/h3-max/text-to-video`      | `prompt`, optional `target_audio_url`                                           | no picture exists, a prompt is only being probed, or a song slice is pinned   |
| `minimax/h3-max/image-to-video`     | optional `image_url` and `end_image_url`, `prompt`, optional `target_audio_url` | a plate is the first frame, or a last frame is given too                      |
| `minimax/h3-max/reference-to-video` | `reference_image_urls`, frames, `prompt`                                        | several things must look identical across a shot, or a middle frame guides it |

All three are queue endpoints (`sync_ok` false in the data): `submit_job`, `check_job`, `get_job_result`, then `falkit fetch`. The guard denies `run_model` for them.

## Fields by endpoint

`req` is required, `opt` optional, `-` not in the pinned schema.

| Field                                          | Values                                                                                                            | text | image | reference |
| ---------------------------------------------- | ----------------------------------------------------------------------------------------------------------------- | ---- | ----- | --------- |
| `prompt`                                       | text                                                                                                              | req  | req   | req       |
| `prompt_expansion_mode`                        | text; the page lists `disabled`, `balanced` (default), `quality`                                                  | req  | req   | req       |
| `duration`                                     | number, 0.92 to 15, default 5                                                                                     | opt  | opt   | opt       |
| `resolution`                                   | `480P`, `768P` (default), `1080P`                                                                                 | opt  | opt   | opt       |
| `aspect_ratio`                                 | text-to-video: `21:9` `16:9` (default) `4:3` `1:1` `3:4` `9:16`; reference: the same six and `adaptive` (default) | opt  | -     | opt       |
| `image_url`, `end_image_url`                   | one URL each, first and last frame                                                                                | -    | opt   | opt       |
| `middle_image_url`, `middle_frame_time`        | one URL and seconds from the start                                                                                | -    | -     | opt       |
| `reference_image_urls`                         | list of URLs                                                                                                      | -    | -     | opt       |
| `reference_video_urls`, `reference_conditions` | lists; the guard denies a request that holds one                                                                  | -    | -     | opt       |
| `reference_audio_urls`                         | list of clips, 2 to 15 s each and 15 s together; priced by its tokens (see Price)                                 | -    | -     | opt       |
| `target_audio_url`                             | one URL or a base64 data URI                                                                                      | opt  | opt   | -         |
| `seed`                                         | integer                                                                                                           | opt  | opt   | opt       |
| `enable_safety_checker`                        | boolean, default true; never set false here                                                                       | opt  | opt   | opt       |
| `sync_mode`                                    | boolean, default false (base64 instead of a URL)                                                                  | opt  | opt   | opt       |
| `end_user_id`                                  | none: the take marker goes in `seed` (`fal-plan`)                                                                 | -    | -     | -         |

Start every request from `falkit schema ENDPOINT --template`. The skeleton ships `duration: 5`, `resolution: "768P"`, `enable_safety_checker: true`, `sync_mode: false` and `prompt_expansion_mode: "balanced"` (printed 2026-10-31); `falkit plan check` refuses a request without `prompt_expansion_mode` (run 2026-10-31).

## Reference limits

- **H3 Max guide** (published 2026-09-02): "adding up to 12 files across all three" lists, with no per-kind limit stated. Reference clips run "2 to 15 seconds each". "A request with reference audio needs at least one reference image or video alongside it"; the plugin sends reference audio only as the voice of a person the request shows speaking (`falkit plan check` refuses any other sound), and the plan check does not test that an image or a video stands beside it.
- **Base H3 guide** (published 2026-07-31, the base MiniMax H3 model, not H3 Max): "up to 9 images, 3 video clips of 2 to 15 seconds each, and 3 audio clips, up to 12 files total". Read here only as the stricter limit, so a plan keeps reference images at 9 or fewer (UNTESTED above 9 on H3 Max).
- Neither guide says whether the 12 files include the first, middle and end frames. UNTESTED.

## Duration, resolution and aspect ratio

- **Duration** is a number of seconds in a closed window, 0.92 to 15, and fractions are priced as given. The output "can run up to about 0.7 s longer than requested" (model page). With `target_audio_url` the page asks for at least 2 s. `falkit plan check` and the estimate both refuse a duration outside the window. The H3 Max guide says clips run 5 to 15 s with 5 as the default; the schema window is followed, and a duration under 5 s is UNTESTED.
- **Length of the file.** `falkit fetch` holds a file to `expect.duration_s` within the larger of 0.5 s and 3 percent. For H3 Max it also accepts up to 0.7 s of extra length (price-data fact `duration_overrun_seconds`, from the "up to about 0.7 s longer than requested" line of all three pages), never a file shorter than the tolerance allows, so `expect.duration_s` carries the requested length. Measured on the 70 takes one run kept (2026-11-01, 1080P), every one ran longer than asked and within the 0.7 s: 2 s gave 2.336 s, 3 s 3.072 s, 4 s 4.48 s, 5 s 5.184 s, 6 s 6.592 to 6.624 s, 9 s 9.44 s, 12 s 12.288 s, 13 s 13.696 s. A cut takes its window from second 0 at the planned length and leaves the tail unused.
- **Resolution** has a default of 768P. `480P` is the probe. `1080P` is a "latent refinement from a native 768P source", so it is a new take at twice the 768P rate and cannot be had by re-running a 768P take. A middle frame needs native 480P or 768P. The H3 Max guide lists only "480P and 768P" and sends 2K work to the base H3 model; the pinned schema also lists `1080P`, and the schema is followed (UNTESTED).
- **Aspect ratio.** Image-to-video has no `aspect_ratio`: the canvas follows `image_url` (or `end_image_url` alone). Reference-to-video defaults to `adaptive`, and its canvas follows `image_url` when one is given. Text-to-video defaults to 16:9. The guide says 21:9 is "available on text-to-video only" yet gives reference-to-video the same six ratios; the pinned schemas list 21:9 on both (UNTESTED on reference-to-video). Output sizes are not published on the three pages. Measured (2026-11-01): image-to-video follows its first frame, so a 2752x1536 plate (a 2K picture, not exactly 16:9) gave 1928x1076, and reference-to-video at 16:9 1080P gave 1920x1080.
- **Frame rate, size and sound.** The H3 Max guide says "At 16:9 that is 1344 by 768 at 24 fps" and "fal states 24 fps for 768p output at 16:9". Of one run's takes at 1080P (2026-11-01), the 70 kept all carried AAC 32 kHz stereo, and the three whose frames were counted ran at 24 fps (107, 124 and 158 frames for 4.46, 5.17 and 6.58 s); 480P and other ratios are UNTESTED. The reference-to-video page rounds `middle_frame_time` "to the nearest frame at 24 fps".

## Price

Rates per second of requested output, list prices from 2026-11-16 (the text-to-video and image-to-video pages, and the reference-to-video page without a date, read 2026-11-21; the rates are unchanged since 2026-10-31):

| Resolution | List per second | Promotion to 2026-10-31 | Promotion 2026-11-01 to 11-15 |
| ---------- | --------------- | ----------------------- | ----------------------------- |
| 480P       | $0.05           | $0.0325                 | $0.035                        |
| 768P       | $0.08           | $0.052                  | $0.056                        |
| 1080P      | $0.16           | $0.104                  | $0.112                        |

The promotions ended with 2026-11-15, so the list rate is the one in force from 2026-11-16. Plain H3 image-to-video (read 2026-11-21) still states $0.05, $0.06, $0.13 and $0.16 at 480P, 768P, 2K and 4K. `falkit estimate` prints the source URL and read date of each rate and, beside it, the last `get_pricing` quote the hook saved; a gap over 5 percent either way is a `MISMATCH:` line, and only a quote above the rate makes the guard ask. fal's own `estimate_cost` answered `quantity_unavailable` for H3 Max at 1080P (n=1, 2026-11-20) until given `unit_quantity {quantity: duration, unit: "seconds"}`; `falkit estimate` prices from the table and needs neither.

The guard reserves at list rates, so a promotion never lets it under-reserve; the live-price comparison (`price_live`) sets fal's quote beside the bundled rate per minute.

Reference-to-video adds reference tokens (reference-to-video page, 2026-10-31):

- 4,096 tokens are included in every request, shared by all references; beyond that $0.02 per 1,000, prorated.
- A square reference image counts 1,024 tokens (1024 x 1024 and 2048 x 2048). Each picture counted 1,824 in all 87 results at 16:9 1080P (2026-11-01, 1 to 5 pictures) and in all 12 results at 9:16 768P (2026-11-12, 4, 6 and 7 pictures: 7,296, 10,944 and 12,768 tokens), and `falkit estimate` counts that for those two shapes. Upload records hold no pixel size, so the request's shape stands for the picture's; any other shape is counted at the largest figure measured, 1,824, as an upper bound (UNTESTED there).
- First, middle and end frame images count (output width / 32) x (output height / 32) tokens each: 576 for a square 768p canvas, about 1,008 for 16:9 768p. `falkit estimate` counts 1,008 for every frame and says so; other canvases are UNTESTED.
- The guide gives "An image's token count is its width times its height, divided by 1024". That fits a 1024 x 1024 image and a 1344 x 768 frame (1,008 tokens), but not the model page's 2048 x 2048 upload counted at 1,024, so it is not used.
- Reference audio adds "approximately 80 tokens per second" of audio, whatever the resolution (reference-to-video page, read 2026-11-05): 10 s adds 800 tokens to those of the images and frames before the included 4,096 are taken off. `falkit estimate` counts the length measured at upload; audio of unknown length, such as the output of an earlier request, counts the 15 s a request may hold together (1,200 tokens, at most $0.024 past the included ones). The page calls the rate approximate, so the count is UNTESTED against an invoice.
- Reference videos: the page (read 2026-11-05) gives their tokens only as examples at exactly 24 fps and says "a fixed tokens-per-second rate is only an approximation", so a request that holds one is unpriceable and the guard denies it.
- `target_audio_url` has no stated charge; the estimate counts none and says so. The guide agrees on generated sound ("No endpoint lists an audio surcharge on generated sound") and says reference video is "priced on its length and on the resolution you are generating at", which fits a request with one being unpriceable.

## Plain H3

The base model's three endpoints, `minimax/h3/text-to-video`, `image-to-video` and `reference-to-video` (pages and schemas read 2026-11-02), are priced beside H3 Max:

- $0.05, $0.06, $0.13 and $0.16 a second at 480P, 768P, 2K and 4K; 2K and 4K upscale a native 768P result. The default is 2K, so a request names its resolution.
- `duration` is a whole number of seconds from 5 to 15, default 5. The pages do not say whether the requested or the generated seconds are billed; the estimate counts the requested ones (UNTESTED against an invoice), and no output length is measured.
- Reference-to-video: the first 5 reference images are free and each further one costs $0.08; frames are not charged. Reference videos and audio have no stated price, so a request with one is not priced. There is no `middle_image_url` and no `reference_conditions`.
- `target_audio_url` (text-to-video and image-to-video) takes a clip of at least 2 s, as on H3 Max.
- Which of the two models makes the better clip for a shot is not settled; no plan uses plain H3 by default.

## Repairs: insert, extend and lip-sync

Three endpoints change a take that exists. Pages and schemas read 2026-11-05 (llms.txt of each, schemas pinned the same day); all three are queue endpoints, and `falkit judge` offers them, never runs them alone.

| Endpoint                      | Billed                                                                                                                | Fields that set the price                                                                                                                             | Estimate                                                                                                                 |
| ----------------------------- | --------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------ |
| `minimax/h3-max/insert-video` | "Only the newly generated scene duration is billed, not the full output video": $0.05 a second at 480p, $0.06 at 768p | `duration` 5 to 13 s (default 5), `resolution` `480p` or `768p` (lower case, default 768p), `reference_image_urls`                                    | the generated seconds at the rate, plus reference tokens past the 4,096 included at $0.02 per 1,000                      |
| `minimax/h3-max/extend-video` | "per second of generated video": $0.05, $0.08, $0.16 and $0.32 at 480P, 768P, 1080P and 2K                            | `duration` 0.71 to 15 s of new footage (default 5), `resolution` (default 768P), `output` `extended` (default) or `continuation`, the source's length | `extended`: the source plus the new footage; `continuation`: the 1.625 s repeat of the source's end plus the new footage |
| `fal-ai/sync-lipsync/v2/pro`  | "$5 per minute", no rounding stated                                                                                   | the lengths of `video_url` and `audio_url`                                                                                                            | a started minute of the longer input: $5 for a 5 s take                                                                  |

- Insert: `start_time` (1.625 to 60 s) and `resume_time` mark the cut; the source may run 60 s and 50 MB. The page states no tokens per reference image, so each counts 1,824 tokens, the largest per-image figure measured on reference-to-video and above its page figure of 1,024 for a square image, as an upper bound (UNTESTED for insert; no insert result was measured). Whether the source video adds reference tokens is not stated. A reference video has no stated token price, so a request with one is denied.
- Extend: the page does not say whether the source in an `extended` output is billed, so the estimate counts the whole output (UNTESTED). A source the upload records do not hold counts at the 60 s limit. `reference_audio_urls` is denied until a token price for it is read. The page adds that the continuation "may be longer because of frame rounding"; the 5 percent margin covers a small overrun.
- Lip-sync: neither page names a longest input or which input sets the minutes, so an input of unknown length is denied rather than guessed. `sync_mode` (`cut_off` default, `loop`, `bounce`, `silence`, `remap`) does not change the estimate.
- None of the three can be settled from its file: the worst case stays until `falkit settle` takes the dashboard figure.

## Worked estimates

Run offline with `falkit estimate --endpoint ID --input JSON` on 2026-10-31 (the repair rows on 2026-11-05), nothing sent to fal:

| Request                                                                        | Expected | Worst case |
| ------------------------------------------------------------------------------ | -------- | ---------- |
| image-to-video, 10 s, defaults (768P)                                          | $0.80    | $0.84      |
| image-to-video, 4 s, 768P, with `target_audio_url`                             | $0.32    | $0.336     |
| reference-to-video, 5 s, 768P, four references, shape not named                | $0.464   | $0.4872    |
| reference-to-video, 5 s, 768P, five references, shape not named                | $0.50048 | $0.525504  |
| reference-to-video, 5 s, 768P, four references, a first frame, shape not named | $0.48416 | $0.508368  |
| text-to-video, 15 s, 1080P                                                     | $2.40    | $2.52      |
| reference-to-video, 5 s, 768P, four references, audio of unknown length        | $0.48608 | $0.510384  |
| reference-to-video with `reference_video_urls`                                 | exit 1   | not priced |
| insert, defaults (5 s, 768p)                                                   | $0.30    | $0.315     |
| insert, 8 s, 480p, five reference images                                       | $0.50048 | $0.525504  |
| extend, defaults, source of unknown length (60 + 5 s)                          | $5.20    | $5.46      |
| extend, `continuation`, defaults (1.625 + 5 s)                                 | $0.53    | $0.5565    |
| lip-sync, inputs of unknown length                                             | exit 1   | not priced |

The page's own examples ($0.40 and $0.42048 for four and five square images) hold for square pictures only; the rows above count the measured 1,824 a picture, so they sit higher. The H3 Max rows were re-run on 2026-11-12 after the bound changed.

## Time

Not measured for H3 Max: UNTESTED. The page says `prompt_expansion_mode: "balanced"` returns "in about a second" and `"quality"` "spends up to ~30s". Nothing else is promised about waiting.

## Where the sources disagree

- Text-to-video and image-to-video say billing is "per second of video generated"; reference-to-video says it "uses the requested output duration". The guard counts the requested seconds (the page's own example, 5 s at 768P in November, is 5 x the rate). If fal bills the generated length, a clip up to 0.7 s longer costs up to 0.7 x the rate more, and the 5 percent margin of the worst case covers that only from 14 s: for a 5 s clip at 768P the gap is up to about $0.036. UNTESTED against an invoice; `falkit settle` takes the dashboard figure.
- The guide says billing is "per second of output", which settles neither reading above.
- Promotions are dated on the text-to-video and image-to-video pages and absent from reference-to-video. The bundled rate is the list rate for all three.
- The pages show `prompt_expansion_mode` with a default; the pinned schema lists it as required, and `plan check` follows the schema.

## Not measured

- Any H3 Max file through `falkit fetch`: size, frame rate, sound, length against the request.
- Whether `get_job_result` returns `reference_tokens` through this plugin's route. The output schema of reference-to-video has the field ("the first 4096 rows are included in the clip price"); when it is there it is quoted in the reply beside the estimate.
- Faces and real people beyond one consenting portrait that passed at 768P on 2026-10-31 (`prompting-and-audio.md`), and what a refusal looks like; the guides are silent on them.
- Sound made with the picture, and the lip-sync of a double-quoted line.
- Whether a clip under 5 s, 1080P, 21:9 on reference-to-video, or more than 9 reference images is accepted.
- Seed repeatability (the guide: "a repeated seed is a reference point and not a guarantee of an identical frame"), sung lip-sync beyond one clip, Russian speech, the cost of non-square references.

## Sources

Read 2026-11-21 (prices only): the three H3 Max `llms.txt` pages below and `https://fal.ai/models/minimax/h3/image-to-video/llms.txt`. Read 2026-11-05: `https://fal.ai/models/minimax/h3-max/insert-video/llms.txt`, `https://fal.ai/models/minimax/h3-max/extend-video/llms.txt`, `https://fal.ai/models/fal-ai/sync-lipsync/v2/pro` and its `llms.txt`. Read 2026-10-31: `https://fal.ai/models/minimax/h3-max/text-to-video/llms.txt`, `https://fal.ai/models/minimax/h3-max/image-to-video/llms.txt`, `https://fal.ai/models/minimax/h3-max/reference-to-video/llms.txt`. Schemas: `https://fal.ai/api/openapi/queue/openapi.json?endpoint_id=minimax/h3-max/ENDPOINT`, pinned in `<plugin>/data/schemas/`. Guides: `https://fal.ai/learn/tools/how-to-use-minimax-h3-max` (H3 Max, published 2026-09-02) and `https://fal.ai/learn/devs/minimax-h3-prompting-guide` (base MiniMax H3, published 2026-07-31), both read 2026-10-31.
