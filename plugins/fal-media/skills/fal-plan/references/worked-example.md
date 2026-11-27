# A worked plan, start to finish

<!-- toc:start -->

## Contents

- The statement before any JSON
- The plan file
- Check
- Price
- What the numbers say
- Lowering, and the second price
- What the user is shown
- Editing the plan under way
- What this example does not show

<!-- toc:end -->

Everything here ran on 2026-10-25 with the shipped data and a scratch `FAL_MEDIA_HOME` (budget: total 30 USD, today 15 USD, ask from 5 USD). No call went to fal. Vendor prices are shown as `$...`: they change, and the commands state them.

## The statement before any JSON

> Plan `lighthouse-demo`: 2 plates (the second derived from the first by the edit endpoint), 3 clips of 4 s, 5 s and 4 s at 720p, 9:16, sound on, 1 narration line, 1 music bed of 14 s. Clip 3 continues clip 2. No local files, no person in frame. Layers: 1 plates, 2 clip 1 as the probe, 3 the rest.

Nothing is guessed in it: the resolution, the sound and the lengths were asked of the user, or given.

## The plan file

Each request began as `falkit schema ENDPOINT --template`, with the fields the shot does not need deleted, `duration` written as a string and `music_length_ms` added, because the template leaves it out.

```json
{
  "contract_version": "0.6.0",
  "plan_id": "lighthouse-demo",
  "project": "lighthouse",
  "film_folder": "..",
  "defaults": {"resolution": "720p", "aspect_ratio": "9:16", "generate_audio": true},
  "requests": [
    {"id": "lamp-plate", "kind": "image", "endpoint": "google/nano-banana-2.1", "priority": 1,
     "input": {"prompt": "A stylized paper-cut lighthouse on a rocky islet at dusk, flat layered shapes, warm lamp, no people, no text.", "aspect_ratio": "9:16", "resolution": "1K", "num_images": 1},
     "links": {"asset_id": "lamp-plate"}, "out": "media/plates"},
    {"id": "lamp-night", "kind": "image", "endpoint": "google/nano-banana-2.1/edit", "priority": 1,
     "input": {"prompt": "The same lighthouse and islet at night, the lamp lit, a beam crossing dark water, same paper-cut style.", "image_urls": ["@ref:lamp-plate"], "aspect_ratio": "9:16", "resolution": "1K", "num_images": 1},
     "depends_on": ["lamp-plate"], "links": {"asset_id": "lamp-night"}, "out": "media/plates"},
    {"id": "s01", "kind": "video", "endpoint": "bytedance/seedance-2.5/image-to-video", "priority": 2,
     "input": {"prompt": "Slow push in toward the lighthouse, clouds drifting behind it, waves rocking in layers.", "image_url": "@ref:lamp-plate", "duration": "4"},
     "depends_on": ["lamp-plate"], "expect": {"duration_s": 4, "has_audio": true}, "links": {"shot_id": "s01"}, "out": "media/takes/s01"},
    {"id": "s02", "kind": "video", "endpoint": "bytedance/seedance-2.5/reference-to-video", "priority": 3,
     "input": {"prompt": "The lamp switches on and the beam sweeps slowly across the water, wide and steady.", "image_urls": ["@ref:lamp-night"], "duration": "5"},
     "depends_on": ["lamp-night"], "expect": {"duration_s": 5, "has_audio": true}, "links": {"shot_id": "s02"}, "out": "media/takes/s02"},
    {"id": "s03", "kind": "video", "endpoint": "bytedance/seedance-2.5/reference-to-video", "priority": 3,
     "input": {"prompt": "Continue after the final moment of @Video1, the beam keeps turning, the camera drifts higher.", "image_urls": ["@ref:lamp-night"], "video_urls": ["@ref:s02"], "duration": "4"},
     "depends_on": ["lamp-night", "s02"], "expect": {"duration_s": 4, "has_audio": true}, "links": {"shot_id": "s03"}, "out": "media/takes/s03"},
    {"id": "narration-s01", "kind": "speech", "endpoint": "fal-ai/elevenlabs/tts/eleven-v3", "priority": 3,
     "input": {"text": "Every night, the same light.", "voice": "Rachel", "language_code": "en"},
     "expect": {"has_audio": true}, "links": {"narration_id": "narration-s01"}, "out": "media/audio/voice"},
    {"id": "bed", "kind": "music", "endpoint": "fal-ai/elevenlabs/music", "priority": 3,
     "input": {"prompt": "Slow instrumental night bed, soft strings and a low pulse.", "music_length_ms": 14000, "force_instrumental": true},
     "expect": {"duration_s": 14, "has_audio": true}, "links": {"cue_id": "cue-bed"}, "out": "media/audio/music"}
  ]
}
```

Things to see in it: the order is plates, probe, rest; every `@ref` target sits above its user and in `depends_on`; `@Video1` in the `s03` prompt is a prompt token for the first entry of `video_urls`, not a plan reference; no `expect` promises a pixel size (the promise trap in `contract-fields.md`); `film_folder` is the folder of the film counted from the folder of the plan (`..`: the plan lies in `drama/`) and every `out` counts from it, so `falkit fetch --plan plan.json --step s02` needs no `--out` and writes `s02-t1.mp4` to `media/takes/s02` of the film; there is no `output_dir`, which nothing reads; no `est_usd`; no `end_user_id`.

## Check

```text
$ falkit plan check plan.json
plan.json: ok, 7 request(s), 1 note(s)
  note: s01: the plan default aspect_ratio "9:16" is left out; bytedance/seedance-2.5/image-to-video allows only "auto"
$ echo $?
0
```

The note is quoted to the user: clip 1 takes its shape from the plate, which is 9:16 anyway.

## Price

```text
$ falkit estimate --plan plan.json
lamp-plate  google/nano-banana-2.1
  resolution 1K: $... per image
  1 output image x $... = $...
  expected $..., worst case $...
...
s03  bytedance/seedance-2.5/reference-to-video
  video inputs: 30.2 s added for them (their length is not known beforehand, so the limit is counted), price x 0.6
  34.2 s x $... per second (720p) x 0.6 = $...
  expected $..., worst case $...
...
total of 7 requests: expected $..., worst case $...
$ echo $?
0
$ falkit budget show
budget set 2026-10-25T01:22:30Z: total $30.00, daily $15.00, asks first from $5.00, counting every call
total: cap $30.00, left $30.00; charged $0.00, held $0.00
today 2026-10-25: cap $15.00, left $15.00; charged $0.00, held $0.00
charged is firm; held is a worst case that is still counted until the charge is known
guard: billable calls go on; up to $15.00 can still be reserved, and a call of $5.00 or more, or over half of what is left, asks first
```

## What the numbers say

1. `s03` alone is about two thirds of the expected total. The reason is the line `34.2 s`: 4 s of clip plus the 30.2 s limit that the estimator adds for any video reference. The shot's real input is the 5 s clip `s02`, so the true bill is probably lower, but the guard reserves the worst case.
1. The worst case of `s03` is above the ask threshold, so the user would be asked for it at submit. No other request is.
1. The worst-case total is a little above what today's cap leaves. Layer 3 could not finish today even if every ask were answered yes, and the guard would deny the request that crosses the cap (`cap_daily`).
1. Whether motion continuity between `s02` and `s03` is worth two thirds of the money is a creative question, and the user's.

## Lowering, and the second price

Three honest options, put to the user with their consequences:

1. Keep `s03` as it is, accept the ask, and split the plan over two days.
1. Rung 1 of the continuity ladder: `s03` takes the plate only, with a prompt that describes the beam and the camera move and does not mention `@Video1`.
1. Move `s03` to a layer 4 that is decided after the user has seen `s02`.

The user chose the plate-only option. Only the `s03` request changed:

```json
{"id": "s03", "kind": "video", "endpoint": "bytedance/seedance-2.5/reference-to-video", "priority": 3,
 "input": {"prompt": "The beam keeps turning over the water, the camera drifts higher above the lamp.", "image_urls": ["@ref:lamp-night"], "duration": "4"},
 "depends_on": ["lamp-night"], "expect": {"duration_s": 4, "has_audio": true}, "links": {"shot_id": "s03"}, "out": "media/takes/s03"}
```

`falkit plan check` stayed at `ok, 7 request(s), 1 note(s)`. The new total came to about half of the first: the worst case fits under today's left, and no request reaches the ask threshold. What was lost is said in the same breath: `s03` no longer inherits the motion of `s02`, only the place and the look.

## What the user is shown

```text
Plan lighthouse-demo: 2 images, 3 clips (13 s, 720p, 9:16, sound on), 1 speech line, 1 music bed (14 s)
Layers: 1 plates (lamp-plate, lamp-night); 2 probe (s01); 3 the rest (s02, s03, narration-s01, bed)
Estimate (falkit estimate --plan): expected <E>, worst case <W>; with one retake of every clip <W2>
Budget (falkit budget show): total left <L1>, today left <L2>; the guard asks from <A>
Asks expected: none
Uploads: none (no @file in the plan)
Stops proposed: after layer 1 (look at the plates), after s01 (look at the probe)
```

The angle-bracket values come from the two commands, never from memory. The user answers: go, or change; caps and any raise of them are the user's; and then the plan goes to `fal-run`.

## Editing the plan under way

After `lamp-plate` had run (a made-up answer through the real hooks), a word was added to its prompt:

```text
$ falkit plan status plan.json            # before
  lamp-plate     image   completed  held $...; its result is not verified yet; run falkit fetch
  lamp-night     image   planned    waits for lamp-plate
  ...
money: this plan held $...; other calls nothing

$ falkit plan status plan.json            # after the edit
  lamp-plate     image   planned    ready
  lamp-night     image   planned    waits for lamp-plate
  ...
other calls, not in this plan: 1, newest first
  2026-10-25T01:37Z  completed  $...  google/nano-banana-2.1  toolu_...
money: this plan nothing; other calls held $...
```

The call that was paid for is now outside the plan, and the plate will be offered again at full price. The right report to the user: "this edit throws away one paid plate; undo it, or accept a second plate". On a Seedance request the same edit shows `planned` with `1 call(s) sent with another input` instead.

## What this example does not show

- `@tail` and `@file`, uploads, and the summary line that lists the files that would go out as public (`media-in-inputs.md`, 'local media').
- A refused shot and the plan around it (`media-in-inputs.md`).
- A reference to a speech output in `audio_urls` (rehearsed on a second scratch plan, see `media-in-inputs.md`).
- A real run: fal was not called, the first real run is the user's, and every number printed here comes from the data the plugin ships.
