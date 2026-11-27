# Kling motion control: a reference performance drives a still

<!-- toc:start -->

## Contents

- When to use it
- What the endpoints take
- Writing the request
- Price
- What a plan check says
- Judging the take
- What is not known

<!-- toc:end -->

## When to use it

A shot needs a performance that prompts do not deliver: a dance, a choreography, a gesture sequence, any body movement that is easier to show than to describe. A prompt-only attempt of a dance on a text-to-video model came back as sways or a squat; a reference performance carries the movement instead. The character is a still (a verified plate, or a frame of an earlier take), the performance is a video of a real person moving, and the endpoint puts the one on the other.

Not for a shot where the movement is simple, or where there is no reference performance. Not for a face swap in a finished take (`fal-h3`, `references/recast.md`).

Two endpoints were called once, in a probe of one still and one reference; the rest rests on the fal model pages and the pinned schemas (read 2026-11-12) and is UNTESTED live. The first take goes alone, and the user looks at it before more are made.

## What the endpoints take

| Endpoint                                          | Price per second | Elements |
| ------------------------------------------------- | ---------------- | -------- |
| `fal-ai/kling-video/v3/pro/motion-control`        | $0.168           | yes      |
| `fal-ai/kling-video/v3/standard/motion-control`   | $0.126           | yes      |
| `fal-ai/kling-video/v2.6/pro/motion-control`      | $0.112           | no       |
| `fal-ai/kling-video/v2.6/standard/motion-control` | $0.07            | no       |

The input (pinned schema, `falkit schema ENDPOINT --template` prints it):

- `image_url` (required): the character still. The page asks for clear body proportions, no occlusion, and the character on more than 5 percent of the picture.
- `video_url` (required): the reference performance, a realistic style character with the whole body or the upper body visible, the head included, unobstructed.
- `character_orientation` (required): `video` takes the orientation of the reference, suits complex movement, and allows a reference of up to 30 s; `image` takes the orientation of the still, suits following the camera movement of the reference, and allows up to 10 s.
- `keep_original_sound` (default true): keeps the sound of the reference video in the take.
- `prompt` (optional), `enable_safety_checker`: the plugin never sets the latter.
- `elements` (v3 only): one face element for identity, named `@Element1` in the prompt, only with `character_orientation` `video`.

The page states no output length, resolution or frame rate.

The pinned schema adds file limits (`limit_description`): the still up to 10 MB and at least 340 px a side, with an aspect ratio of 0.40 to 2.50; the reference up to 100 MB, at least 340 px a side and at least 3 s long, up to 30.05 s. `falkit plan check` does not test these, so a reference under 3 s is a refusal from fal that costs nothing but a round trip (UNTESTED).

## Writing the request

A request of kind `video` with one of the four endpoints; there is no separate plan kind. The still is `@ref:<plate id>` (with the plate in `depends_on`) or `@frame:<take id>:<seconds>`. The reference is the user's own local file as `@file:PATH`, or a URL after `falkit upload`; either way it goes up to fal and is public to anyone with the address, so a reference that shows a person is shared only with their agreement.

```json
{
  "id": "dance",
  "kind": "video",
  "endpoint": "fal-ai/kling-video/v2.6/pro/motion-control",
  "input": {
    "image_url": "@ref:mara-plate",
    "video_url": "@file:reference/dance.mp4",
    "character_orientation": "video",
    "keep_original_sound": false,
    "prompt": "A dancer in a sunlit rehearsal hall, warm light, steady camera"
  },
  "depends_on": ["mara-plate"]
}
```

- **Prompt.** Describe the scene, who the character is, the place, the light and the style. Do not describe the movement: the reference carries it, and words about it compete with it. Start with a minimal prompt and add only what a take shows missing. Ask for steady light and a steady camera. This is the fal guide's advice (fal.ai/learn/devs/kling-video-2-6-motion-control-prompt-guide, 2026-01-11); the plugin has not measured it.
- **Not a continuation of the still's pose.** Measured once, with `character_orientation` `video`, on a v3 pro and a v2.6 standard endpoint: the take dropped the pose of the still, opened on the first pose of the reference, and the face shape and hair drifted from the still. So a motion-control take does not carry on from a still or a take in another pose: cut into it, or pick a reference whose first pose matches the still. UNTESTED for `elements` and for `character_orientation` `image`. `falkit plan check` notes every request with the orientation `video`.
- **Match the two.** A still and a reference that differ in wardrobe or build (a coat against bare arms, a slight figure against a broad one) cause artefacts, and so does a wrong orientation. Pick the orientation from the job, not the default: `video` for a dance, `image` when the camera of the reference should be followed.
- **Sound.** Set `keep_original_sound` to `false` unless the user says the reference sound is theirs to use. A reference cut from a recording usually carries music with someone else's rights, and `falkit plan check` notes every request that leaves the field out or true.
- **Output.** The still sets the background and the look. The take is judged like any other take.
- Every run is a paid call: it needs the user's yes like any other (the cap with the guard's ask, `fal-run`).

## Price

Billed per second at the rate of the endpoint (page: "$0.168 per seconds"). The page does not say whose seconds. `falkit estimate` counts the seconds of the reference video, so a 12 s dance costs $2.016 on v3 pro and $0.84 on v2.6 standard, and the worst case adds 5 percent. That the output lasts as long as the reference, and how fal rounds the seconds, is UNTESTED: the page states neither, and `falkit settle` takes the figure of the dashboard.

- The measured length is read from the local file: `falkit estimate --plan` and `falkit plan next` price an `@file:` reference by the seconds `ffprobe` reads, and the output says `measured`. A reference given as a URL is priced by its upload record (`falkit upload --file-url`).
- A reference whose length cannot be read (a missing file, or no upload record for a URL) is counted at the limit of its orientation, 30 s (video) or 10 s (image): $5.04 on v3 pro with `video`. The guard never prices below that.
- A reference over the limit of its orientation cannot be priced, so the guard denies the request.

## What a plan check says

`falkit plan check` reads the reference with `ffprobe` when it is a local file, and reports a reference longer than its orientation allows, an `elements` field with `character_orientation` `image`, a missing orientation (the schema), the sound notice above, and a notice on the pose of the still for the orientation `video`. A reference given as a URL is checked by the price rule only.

## Judging the take

The take is fetched, probed and judged by the physical judge like any other take (`fal-run`, `references/judging.md`). `falkit judge sheet` draws a video reference as one strip of eight frames beside the take's pictures, so the judge sees the motion the take should follow; there is still no question that the movement follows it, so the person looks at the take beside the reference before it is kept.

## What is not known

UNTESTED, and said so in every offer to the user:

- whether the take follows the choreography, and how closely;
- how a still with a different build from the performer comes out;
- the length and the frame rate of the output;
- whether `elements` keeps the face steady;
- what the filter does to a real performer's reference (reported as it stands, like any refusal).
