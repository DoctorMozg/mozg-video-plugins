# References and continuation

<!-- toc:start -->

## Contents

- Tokens and numbering
- Limits
- One job per reference
- How many references
- The task field
- A recorded voice
- Continuing a clip
- A plan that continues a clip
- Check the references before the first submit
- What the other checks do not see
- Sources

<!-- toc:end -->

## Tokens and numbering

- Reference-to-video takes three lists: `image_urls`, `video_urls`, `audio_urls`. The prompt names a file by its place in its own list: `@Image1` is the first of `image_urls`, `@Video1` the first of `video_urls`, `@Audio1` the first of `audio_urls`. Image-to-video has no tokens: `image_url` is the first frame.
- Numbering follows payload order. When a list changes, the prompt is rewritten, never renumbered by guess. Every file is named in the prompt, and no token names a file that is not in the lists (an earlier pipeline's rule for its Seedance 2.5 profile).
- `@Image1` is the notation of the pinned schemas, `llms.txt`, fal's guides and an earlier pipeline. fal's reference-to-video model page prints `[Image1]` in its prose and examples. The plugin writes `@Image1`; which notation the model follows better is UNTESTED, and one A/B at 480p would settle it.
- In a plan, a file is `@ref:ID` (the output of an earlier request), `@tail:ID:SECONDS` (the end of an earlier clip), `@frame:ID:SECONDS` (the frame an earlier clip shows at that second) or `@file:PATH` (a local file) at the place of the URL. A form inside a sentence is not a reference (`fal-plan`).

## Limits

Source: the pinned schema (2026-10-24) and fal's reference-to-video `llms.txt` (2026-10-25). The limits sit in field descriptions, not in `maxItems`, so `falkit plan check` does not enforce them (input limits, not built on 2026-10-25 or on 2026-10-30).

| Medium | Files | Each file                                                                                | Together      |
| ------ | ----- | ---------------------------------------------------------------------------------------- | ------------- |
| Images | 30    | 30 MB; JPEG, PNG, WebP, BMP, TIFF, GIF, HEIC, HEIF                                       | -             |
| Videos | 10    | MP4 or MOV; 1.8 to 30.2 s; 200 MB; 300 to 6000 px a side; ratio 0.4 to 2.5; 24 to 60 fps | 30.2 s in all |
| Audio  | 10    | MP3 or WAV; 1.8 to 30.2 s; 15 MB                                                         | 30.2 s in all |
| All    | 50    | -                                                                                        | -             |

- An earlier pipeline's backend counts files and nothing else; a file that breaks a limit makes the provider refuse the whole job. Whether such a refusal is billed is UNTESTED (`references/endpoints-and-parameters.md`, 'Price').
- Counts below the cap work: 28 images in one request were delivered twice on 2026-10-04 (an earlier pipeline, group `pool`, 480p, 4 s).
- The length of a video or audio reference is unknown to `falkit estimate`. Measure each one with `ffprobe` before it goes up, and keep the total of each medium within 30.2 s.

## One job per reference

- **Image**: the look of a thing or a place (identity, wardrobe, set, palette). **Video**: camera movement, performance, timing, or footage to edit. **Audio**: a voice or a sound. An image and a video must not do the same job (fal's prompting guide, 2026-10-25).
- Say the job and its limit in the prompt: "`@Image1` controls only the look of the boat. Do not copy its pose." (the pattern is fal's). A precise reference displaces words: name the token as the source of the move ("the camera path of `@Video1`") instead of describing the move again (an earlier pipeline).
- Several pictures of one thing are best as separate files: the provider documents separate views as more stable, and a sheet of one subject seen from several angles is allowed as a plate but risks drawing its own layout into the clip (UNTESTED here). A collage of different things is never one reference. The angle is named inline ("the back and hem match `@Image3`"), because an unnamed extra plate reads as a second character (an earlier pipeline's Seedance 2.5 profile).

## How many references

fal's reference-to-video page: "More references is not automatically better. Each one competes for influence. Start with the two or three that carry the concept, then add." An earlier pipeline's 2.5 profile allows 4 plates of one asset (the canonical plate and three views) and, when more than five subjects are in frame, one angle-matched plate per subject. The "5 to 6 references in all" figure of its Seedance 2.0 profile does not apply to 2.5.

## The task field

| Value                 | What fal says                                                           | Plan note                                                                                                   |
| --------------------- | ----------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------- |
| `reference` (default) | the supplied media guide the clip                                       | the normal case; leave `task` out                                                                           |
| `auto`                | the model decides from the prompt and the references                    | not planned: the model may pick `editing`, which coerces `duration`                                         |
| `editing`             | modifies a reference video; `aspect_ratio` and `duration` become `auto` | billed length follows the source and the estimate can fall below the bill; footage goes up as a public file |
| `extension`           | continues a reference video; `aspect_ratio` becomes `auto`              | fal: describe what happens next. Whether the output repeats the source is UNTESTED                          |

For `editing`, fal's workflows guide names what changes and what holds, and warns that audio comes out of the same pass: an edit that removes the rain removes its sound unless the prompt stops that. `falkit estimate` never reads `task` (the same price for all four values, run 2026-10-25).

## A recorded voice

- A recorded line goes in `audio_urls` and is named `@Audio1`. fal's workflows guide and an earlier pipeline both say an audio file needs at least one image or video reference beside it. Each file lasts 1.8 to 30.2 s; shorter lines are joined or padded (`fal-assets`, UNTESTED on Seedance).
- The prompt says whose voice it is and when it speaks: "`@Audio1` is the voice of the robot in `@Image2`, spoken from 1 s to 3 s".
- An earlier pipeline sends a direct external voice as `@AudioN` with no placeholder video (the black-video layout belongs to Seedance 2.0) and suggests it as the lever for a voice that must stay the same, for non-English speech especially (medium confidence). UNTESTED on fal.
- One voice per shot: in the clip (quoted lines, or `@Audio1`) or as a `voice` stem laid in Resolve later, never both. The assembly manifest calls the first kind `speech_lipsync`, and a `voice` stem over it blocks the Resolve plan (`voice_over_lipsync`).

## Continuing a clip

The rungs (plates, last frame, whole clip, tail), what each carries over and what each costs: `fal-plan`, `references/media-in-inputs.md` ('The continuity ladder'). What Seedance adds:

- In a plan, plates and the whole clip (`@ref:CLIP` in `video_urls`) need no upload. The last frame (`falkit fetch CALL --out DIR --last-frame` saves `NAME.last.png`, sent as `@Image1`) is a local file: write its path as `@file:PATH` in `image_urls`. A frame at a chosen second, such as the out point of the earlier shot's window, is `@frame:CLIP:SECONDS` in `image_urls`, or in `image_url` of image-to-video as the first frame; `media prepare` cuts it and refuses a near-black frame, naming the last bright one before it. Whether Seedance opens exactly on a cut frame is UNTESTED. A cut tail is `@tail:CLIP:3` in `video_urls`, and `falkit media prepare PLAN --step ID` cuts it. All three are uploads (`fal-assets`) and the request waits until they are recorded (`fal-plan`, `references/media-in-inputs.md`). A `file_url` typed in by hand still works as plain https, with no record. The upload to fal is UNTESTED.
- Image references add nothing to the price (fal's reference-to-video page), so the last frame is the cheapest rung that carries a pose, and it is the method fal's prompting guide gives for continuing a clip. The upload makes the frame a public file: the user's yes comes first (`fal-assets`).
- `plan check` printed `ok` on 2026-10-25 for `@tail:` with an unknown request id, with 0 seconds and with 31 seconds. Since local media was built it refuses those, a tail with no seconds, one of 0.5 s, and one whose request is missing from `depends_on` (run 2026-10-30). It accepts 20 s of a 4 s clip, which `falkit media prepare` stops after the fetch.
- An earlier pipeline cuts a 3 s tail and writes: "Continue after the final moment of `@Video1`", keeping velocity, camera direction, spatial state and momentum, without replaying, restarting, looping or summarizing. With only a last frame, the frame becomes `@Image1` and the prompt never mentions `@Video1`. fal words the frame version as "Use `@Image1` as the exact first frame and continue forward from that moment ... Do not replay".
- No measurement of how well any rung holds continuity was found, so the choice is UNTESTED, and so is the best tail length: an earlier pipeline's Seedance 2.5 profile names none, and 3 s is that pipeline's tail constant. A tail is cheaper than the whole clip, yet `falkit estimate --plan` counts 30.2 s of input for either; `plan next` and the guard count the measured seconds of a tail whose upload is recorded (2026-10-30).
- A cut costs identity: only `@ImageN` references persist across cuts (an earlier pipeline), so every shot of a chain repeats its plates in `image_urls`.

## A plan that continues a clip

Run on 2026-10-25: `falkit plan check` printed `ok, 3 request(s)`, `falkit estimate --plan` exited 0 and priced `s02` with the line "video inputs: 30.2 s added", and `falkit plan next --step s02` exited 1 with "waits for plate, s01". The scene is a toy diorama with no people. Run again on 2026-10-30 with `"@tail:s01:3"` in place of `"@ref:s01"` in `video_urls`: `plan check` printed `ok, 3 request(s), 1 note(s)` (the note says that the plan uploads local media and that anyone who has the address can download it), `estimate --plan` priced `s02` the same as with the whole clip ($4.79 at 480p and 6 s, the 30.2 s line), and `plan next --step s02` exited 1 with the same "waits for plate, s01".

```json
{
  "contract_version": "0.1.0",
  "plan_id": "paper-boat",
  "project": "paper-boat",
  "defaults": { "resolution": "480p", "generate_audio": true },
  "requests": [
    {
      "id": "plate",
      "kind": "image",
      "endpoint": "fal-ai/nano-banana-2",
      "priority": 1,
      "input": {
        "prompt": "A hand-folded paper boat on a rain puddle between wet paving stones, toy-diorama look, soft overcast light, wide frame, no people.",
        "aspect_ratio": "16:9",
        "resolution": "1K",
        "num_images": 1,
        "output_format": "png"
      }
    },
    {
      "id": "s01",
      "kind": "video",
      "endpoint": "bytedance/seedance-2.5/image-to-video",
      "priority": 2,
      "input": {
        "image_url": "@ref:plate",
        "prompt": "Locked camera. A breeze nudges the paper boat across the puddle until its bow touches the far edge. Rain taps softly, no music.",
        "duration": "6"
      },
      "depends_on": ["plate"],
      "expect": { "duration_s": 6, "has_audio": true },
      "links": { "shot_id": "sh01" }
    },
    {
      "id": "s02",
      "kind": "video",
      "endpoint": "bytedance/seedance-2.5/reference-to-video",
      "priority": 3,
      "input": {
        "prompt": "Continue after the final moment of @Video1: keep the boat's drift, the framing and the rain, and do not replay or restart it. @Image1 sets the puddle, the paving and the overcast light only. 0-3 seconds: the boat rests against the edge and turns slowly. 3-6 seconds: a ripple carries it back toward the middle and it settles, still. Locked camera. Rain taps softly, no music.",
        "image_urls": ["@ref:plate"],
        "video_urls": ["@ref:s01"],
        "duration": "6",
        "aspect_ratio": "16:9"
      },
      "depends_on": ["plate", "s01"],
      "expect": { "duration_s": 6, "has_audio": true },
      "links": { "shot_id": "sh02" }
    }
  ]
}
```

## Check the references before the first submit

`falkit plan check` does not count references or read tokens (input limits, not built on 2026-10-25 or on 2026-10-30); of the `@tail:` rules below it tests the request, `depends_on` and the seconds too. This check does, per reference-to-video request: the three limits and the total of 50, every file named once as `@ImageN`, `@VideoN` or `@AudioN`, no token beyond its list, no bracket notation, no request without any reference, audio only beside an image or a video, and the form of `@tail:` with its request in `depends_on` and 1.8 to 30.2 s. It cannot know the seconds of a `@ref:` file: measure those. Run it as `python3 -I - plan.json` with the script on stdin (heredoc `<<'PY'`), or save it as `check_refs.py` and run `python3 -I check_refs.py plan.json`.

```python
import json
import re
import sys

LIMITS = {"image_urls": ("Image", 30), "video_urls": ("Video", 10), "audio_urls": ("Audio", 10)}
TOKEN = re.compile(r"@(Image|Video|Audio)(\d+)")
BRACKET = re.compile(r"\[(?:Image|Video|Audio)\d+\]")
TAIL = re.compile(r"@tail:([^:]+):(\d+(?:\.\d+)?)$")

plan = json.load(open(sys.argv[1], encoding="utf-8"))
order = [r["id"] for r in plan["requests"]]
problems, checked = [], 0
for request in plan["requests"]:
    if not request["endpoint"].endswith("/reference-to-video"):
        continue
    checked += 1
    rid, fields = request["id"], request.get("input", {})
    prompt = fields.get("prompt") or ""
    lists = {key: fields.get(key) or [] for key in LIMITS}
    if not any(lists.values()):
        problems.append(f"{rid}: no reference at all; text-to-video is the endpoint for that")
    for key, (kind, limit) in LIMITS.items():
        if len(lists[key]) > limit:
            problems.append(f"{rid}: {len(lists[key])} {key}, the limit is {limit}")
        for number in range(1, len(lists[key]) + 1):
            if f"@{kind}{number}" not in prompt:
                problems.append(f"{rid}: {key}[{number - 1}] is never named as @{kind}{number}")
    for kind, number in TOKEN.findall(prompt):
        held = len(lists[f"{kind.lower()}_urls"])
        if not 1 <= int(number) <= held:
            problems.append(f"{rid}: the prompt names @{kind}{number}, the list holds {held}")
    if BRACKET.search(prompt):
        problems.append(f"{rid}: bracket tokens in the prompt; write @Image1, @Video1, @Audio1")
    if sum(map(len, lists.values())) > 50:
        problems.append(f"{rid}: more than 50 files in all")
    if lists["audio_urls"] and not (lists["image_urls"] or lists["video_urls"]):
        problems.append(f"{rid}: audio references need an image or a video reference")
    for entry in lists["video_urls"]:
        if not entry.startswith("@tail:"):
            continue
        found = TAIL.match(entry)
        if not found:
            problems.append(f"{rid}: {entry} is not @tail:<request id>:<seconds>")
            continue
        source, seconds = found.group(1), float(found.group(2))
        if source not in order[: order.index(rid)] or source not in request.get("depends_on", []):
            problems.append(f"{rid}: {entry} needs the earlier request {source} in depends_on")
        if not 1.8 <= seconds <= 30.2:
            problems.append(f"{rid}: {entry} must last 1.8 to 30.2 s")
print("\n".join(problems) or f"ok, {checked} reference-to-video request(s) checked")
sys.exit(1 if problems else 0)
```

Run on 2026-10-25 against the plan above, it printed `ok, 1 reference-to-video request(s) checked` and exited 0. Against copies of that plan with one fault each it exited 1 and named the fault, while `falkit plan check` printed `ok` with exit 0 for every copy: a token beyond the list, bracket tokens, audio with no picture, `@tail:` without `depends_on`, `@tail:s01:31`, 31 images and no reference at all. On 2026-10-30 `plan check` still printed `ok` for the token beyond the list, the bracket tokens, the audio with no picture, the 31 images and the missing reference, and refused the two `@tail:` copies.

## What the other checks do not see

- `falkit plan check` passes five of the seven faults above (the two `@tail:` faults it refuses). It does check unknown fields (`seed` on text-to-video and image-to-video), the `duration` type and values, the `task`, `resolution` and `aspect_ratio` values, and the dependency order.
- `falkit estimate --plan` shows the 30.2 s of video input in its line for the request: quote that line to the user with the totals.
- The guard checks money only. It reserved an image-to-video input with a `seed` field in a scratch run, so a request is never typed by hand.
- Faces and real people in a reference are the user's decision before any upload, and the filter's verdict is reported as it stands (`references/prompting-and-filter.md`).

## Sources

fal's reference-to-video `llms.txt`, `/api` and model page, and the prompting and workflows guides, read 2026-10-25; the pinned schema of 2026-10-24; an earlier pipeline's Seedance 2.5 profile (read 2026-10-06; last changed 2026-10-05) and its video-model code; that pipeline's report (2026-10-04); runs of `falkit` and the script above on scratch plans, 2026-10-25 and 2026-10-30.
