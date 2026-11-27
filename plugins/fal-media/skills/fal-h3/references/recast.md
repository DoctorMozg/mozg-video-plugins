# Recast, insert and extend: a take mended by H3 Max

<!-- toc:start -->

## Contents

- What it does
- Limits
- Price
- What is not known
- How a plan gets one
- Insert and extend

<!-- toc:end -->

## What it does

`minimax/h3-max/recast` takes a finished video and a photo of a person and returns the video with that person in the place of the one on screen. The fal page says the model preserves the motion, the camera, the shot timing and the audio of the source. The schema says of `reference_image_urls`: "One photo per new person. By default they replace the main people in the video from left to right, each in every shot they appear in." (pinned schema; fal model page `minimax/h3-max/recast/llms.txt`, read 2026-11-01).

It is the retake for a take that is right in everything but the face. The plugin applies it only to a take it generated itself, with a photo the user supplies and the person agreed to (`fal-run`, `references/retakes.md`). It is not a way past a refusal: a take the filter refused has no file to recast.

## Limits

| Field                   | Rule                                                                                                                                                                                | Source                                  |
| ----------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------- |
| `video_url`             | "5 to 30 seconds long, with no single shot longer than 15 seconds"                                                                                                                  | page, 2026-11-01                        |
| `reference_image_urls`  | 1 to 4 photos, one per new person                                                                                                                                                   | pinned schema                           |
| `resolution`            | `768P` or `1080P`; the schema default is `1080P`, the dearer one                                                                                                                    | pinned schema, page                     |
| `prompt`                | optional, at most 2,000 characters, which `falkit plan check` enforces: who becomes whom, or what else to keep or change; fal's guidance is to leave it out or write one plain line | pinned schema; fal guidance, 2026-11-14 |
| `enable_safety_checker` | the schema says "Authorized callers may set false to request relaxed screening"; the plugin never sets it                                                                           | pinned schema, hard rule                |
| `enhance_realism`       | optional, off unless set; the plugin leaves it unset                                                                                                                                | pinned schema                           |

- `falkit recast` refuses a take under 5 s or over 30 s before anything is written (4.99 s and 30.01 s are refused, 5.0 s and 30.0 s are taken). A take over 15 s gets a note: falkit cannot see cuts in a file, and what fal does with a longer shot is not stated.
- The command sends one photo. A take with several people is swapped by fal's left-to-right rule, and what happens to the others is UNTESTED.

## Price

Billed per second of output video at the resolution asked: $0.30 at 768P and $0.45 at 1080P, reference images free (page, read 2026-11-01). `falkit estimate` counts the seconds of the source video, so a 12 s take costs $3.60 at 768P and $5.40 at 1080P, and the worst case adds 5 percent.

- The seconds are the measured ones once `falkit upload --file-url` has recorded the take; before that, `falkit plan check` and `falkit estimate` count the 30 s limit ($13.50 at 1080P) and `falkit recast` prints the price for the measured length of the take.
- That the output lasts as long as the source, and how fal rounds the seconds, is UNTESTED: the page states neither. `falkit settle` takes the figure of the dashboard.

## What is not known

Nothing of a recast has been seen on a real file, and no paid call was made while it was built. UNTESTED, and said so in every offer to the user:

- whether the lip-sync of the take survives the swap;
- whether the wardrobe and the hair of the character survive it;
- how a face turned from the lens, or a hand in front of it, comes out;
- what a refusal of the filter looks like for this endpoint (reported as it stands, like any other).

The first recast goes alone, at 768P, and the user looks at the result before more are made or the take is replaced.

## How a plan gets one

`falkit recast PLAN --take ID --photo FILE --resolution 768P --out NEW` writes a new plan of one request, `<ID>-recast`, whose `video_url` is the fetched file of the take and whose `reference_image_urls` is the photo, both as `@file:` forms. It changes neither the plan of the film nor the ledger. The result is fetched beside the take as `<ID>-recast-tN`. The steps, the consent and the handover: `fal-run`, `references/retakes.md`.

## Insert and extend

Two more H3 Max endpoints mend a take in place (fal model pages `minimax/h3-max/insert-video/llms.txt` and `minimax/h3-max/extend-video/llms.txt`, read 2026-11-05):

| Endpoint                      | What it does                                                                                                                                                                 | Sizes                    | Price                                                                                             |
| ----------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------ | ------------------------------------------------------------------------------------------------- |
| `minimax/h3-max/insert-video` | Puts a new scene of 5 to 13 s (`duration`) between `start_time` and `resume_time` of the source and returns the whole video                                                  | `480p`, `768p` (default) | $0.05 or $0.06 for each second of the new scene only; reference tokens as on H3 Max               |
| `minimax/h3-max/extend-video` | Adds 0.71 to 15 s of new footage after a source of 1.625 to 60 s; `continuation` returns a 1.625 s repeat of the source's end and then the new footage, `extended` the whole | `480P` to `2K`           | $0.05, $0.08, $0.16 or $0.32 for each second; falkit counts every second of the output (UNTESTED) |

- They are offered, never sent on their own: `falkit judge offer PLAN --step ID` prices both for a flagged take, each at the smallest size as tall as the size the plan asks of the take, and an insert smaller than the take only at the size the person accepts (`fal-run`, `references/judging.md`). An insert at 768p of a 1080P take brings the whole take down to 768p.
- The request the person says yes to holds `video_url: "@ref:<take>"` and `repairs: {kind: insert or extend, of: <take>}`; `falkit plan check` and `falkit estimate` price it without the take's length (an insert by its generated seconds, a continuation by its repeat and new footage). The plan check refuses a `start_time` under 1.625 s.
- Nothing of either has been seen on a real file: whether the new scene matches the take around it, whether `color_match` holds the colour, and what the dashboard bills are UNTESTED. The first goes alone, and the person looks at it before the take is replaced.
