# Post-production endpoints the guard prices

<!-- toc:start -->

## Contents

- What is priced
- What is left out, and why
- How a call is bounded

<!-- toc:end -->

## What is priced

These endpoints have a price rule and a pinned schema, so a direct call is priced by the guard instead of being denied. No plan skill writes a request for them yet. Each price is read from the model page (`https://fal.ai/models/ID/llms.txt`, 2026-11-12) and is UNTESTED against a billed call.

| Endpoint                                  | Page price                                                                            | Counted by the guard                                                             |
| ----------------------------------------- | ------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------- |
| `topaz/upscale/video/precision`           | $0.10, $0.20, $0.60 per 10 s of output at 720p, 1080p, 4K (30 fps)                    | seconds of `video_url` at $0.06 a second, the 4K rate                            |
| `fal-ai/bytedance-upscaler/upscale/video` | $0.0072 a second at 1080p, up to $0.1148 at 8K; x2 above 30 fps, x4 above 60; pro x10 | seconds of `video_url` at the rate of `target_resolution`, with those factors    |
| `lightricks/ltx-2.5/alpha-gen`            | $0.10, $0.25, $1.00 a second of input at 1080p, 1440p, 2160p                          | seconds of `video_url` at $1.00, the dearest tier                                |
| `mirelo-ai/sfx2.0/video-to-audio`         | $0.010 a second per sample until 2026-12-13, then $0.015                              | `duration` (default 10 s) times `num_samples` (default 2) at $0.015 all the time |
| `elevenlabs/sound-effects/v3`             | $0.002 a second                                                                       | `duration_seconds`, or 30 s when it is left out                                  |
| `fal-ai/elevenlabs/sound-effects/v2`      | $0.002 a second (page read 2026-11-23)                                                | `duration_seconds`, or 22 s when it is left out                                  |
| `fal-ai/sam-audio/separate`               | $0.05 per 30 s of output, $0.025 more per extra candidate                             | started 30 s blocks of `audio_url`, each with its candidates                     |
| `fal-ai/demucs`                           | $0.0007 "per seconds"                                                                 | seconds of `audio_url` (the page does not say whose seconds)                     |
| `fal-ai/kling-video/ai-avatar/v2/pro`     | $0.115 "per second" of output (page read 2026-11-28)                                  | seconds of `audio_url`: the page says the output matches the audio length        |

## What is left out, and why

- `fal-ai/rife/video` and `fal-ai/film/video`: billed per compute second, which nothing before the call bounds.
- `topaz/interpolate/video`: billed by the frames it generates, which depend on the frame rate and the size of the source, and the page gives no formula for a slowdown factor above 1. Falkit holds neither number before the call.
- `veed/video-background-removal`: billed per 30 frames, and a price rule knows seconds, not frames, so the frame rate of the input would be a guess.

A call to any of these is denied by the guard as an endpoint with no price rule.

## How a call is bounded

- A video or sound priced by its length is priced by the seconds measured at upload (`falkit upload --file-url`). Where the vendor states no longest input, an input of unknown length cannot be priced, and the guard denies the call until the file is uploaded through falkit.
- A tier or size the request cannot state (the shorter side of a video, the size an upscale reaches) is counted at the dearest tier the page lists.
- Mirelo is counted at the rate that starts on 2026-12-13 for every day, so its estimate is 50 percent high before that date.
