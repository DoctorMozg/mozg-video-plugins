# Media forms and uploads

<!-- toc:start -->

## Contents

- The six forms
- What ran and what did not
- The steps for a request that waits for uploads
- A worked example: an insert synced to the voice of a take
- Upload facts and privacy

<!-- toc:end -->

## The six forms

A request's `input` may hold six string forms that stand for media (generation-plan contract, `contracts/README.md` of the suite):

| Form                             | Stands for                                                                                                                                                    | Needs an upload |
| -------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------- |
| `@ref:<request id>`              | The output file of an earlier request, by the URL fal gave it.                                                                                                | No              |
| `@tail:<request id>:<seconds>`   | The last seconds of the video output of an earlier request, cut from its fetched file.                                                                        | Yes             |
| `@file:<path>`                   | A local file, such as a picture the user supplies. A relative path counts from the plan file.                                                                 | Yes             |
| `@slice:<path>:<from>:<to>`      | The sound of a local file from second `<from>` to second `<to>`, made into a tag-free WAV.                                                                    | Yes             |
| `@part:<request id>:<from>:<to>` | The sound of the fetched output of an earlier request (audio, or the sound track of a video) from second `<from>` to second `<to>`, made into a tag-free WAV. | Yes             |
| `@frame:<request id>:<seconds>`  | The frame the video output of an earlier request shows at second `<seconds>`, cut from its fetched file as a tag-free PNG: the first frame of a later take.   | Yes             |

- `falkit plan next` resolves `@ref` once the parent is verified (rehearsed on 2026-10-25: the clip's `image_urls` held the plate's fal URL). That URL lives as long as the file does, so a dependent request is submitted soon after its parent.
- `@ref:<request id>#<N>` is picture N (from 1) of a call that made several (`num_images` above 1); `@ref:ID` and `@ref:ID#1` are the first. `plan check` refuses a number above the request's `num_images` (1 when it sets none), and the request waits for `ID` as for any `@ref`. A request that holds `@ref:ID#2` is held by the findings of that picture alone.
- `@slice` is a part of a song for the `target_audio_url` of a clip (`fal-h3`). The last two colons divide the path from the two seconds, so a path may hold colons; the seconds have up to 3 decimals and `<to>` is after `<from>`. The form depends on no request, and `media prepare` refuses a source that is missing, has no sound or ends before `<to>`, and a slice under 2 s for H3 Max.
- `@part` is the same cut taken from the output of an earlier request instead of from a local file: a voice line, a music cue, or the sound of a clip (a take whose words an insert must speak). It has the grammar of `@slice`, depends on the named request like `@tail`, and is cut from that request's fetched file, so the request is fetched first. `plan check` refuses a request that makes a picture, a video asked for `generate_audio: false`, a part in a picture or video field, and a part under 2 s for the H3 Max `target_audio_url`; `media prepare` refuses a video with no sound stream and a `<to>` beyond the length of the output, naming both. A retake of the named request makes the part stale (see the worked example).
- A continuous shot uses `@tail` to hand the end of the shot before it to the next one as a video reference. The parent must be fetched first: the cut is made from the local file.
- `@frame` hands on a single picture instead: the frame shown at the out point of the earlier shot's window, as the first frame of the next take. It names an earlier video request listed in `depends_on`, like `@tail`, and goes in a field that takes a picture; `plan check` refuses a frame of a request that makes no video and a frame in a field for a video or a sound. `media prepare` cuts the last frame shown at or before the second, refuses a second more than 0.05 s past the end of the video, and refuses a near-black frame (mean grey below the motion scan's black level, 6 of 255): the refusal names the last bright frame before it and the form to write, so the out point of the window moves there and the cut and the frame agree. A retake of the named request is another fetched file, so the recorded frame no longer stands for it, as for a part. A take with an open blocker holds every request that cuts a tail, a part or a frame from it. The judge sheet numbers a cut frame with the other pictures, found through the upload records, so the judge can mark a fault the frame already shows (`in_first_frame`). No edit reaches a cut frame: `judge redraw` draws the take it was cut from again, as the next `-redraw<n>` request of its chain with the fault's sentence in its prompt, and the judged take's redraw cuts its first frame at the same second of that new take, so send the new take first. When that take cannot be drawn again (two redraws spent, a later request of its chain, or a request with a call that already took its output), the judged take is flagged for the person instead. A joint between the two takes is judged on its own and never redraws. Built on 2026-11-04 and checked in unit tests; the mend is UNTESTED on a real take.
- The four local forms go out as uploads, public to anyone with the URL. An upload is recorded by the sha256 of the file and reused, which keeps the `input` of a request identical from one `plan next` to the next. A request whose uploads are not recorded yet is not offered.

## What ran and what did not

`@tail:`, `@file:`, `falkit media prepare` and `falkit upload --file-url` were built on 2026-10-28 and run on 2026-10-30 in a scratch home with made-up fal answers; `@slice:` and `@part:` were built and run the same way on 2026-10-31, on a synthetic tone and with a fake PUT: `plan check`, `plan next`, `plan status`, `media prepare` with a real cut, a retake of the named request, and the refusals of `falkit upload`. No call went to fal. `@frame:` was built on 2026-11-04 and checked in unit tests and on real cuts of a synthetic clip (the frame at a second, the near-black refusal and the frame it offers); no plan holding it went through a scratch home, and no frame was uploaded. Whether a generator opens exactly on a cut frame is UNTESTED (it needs a paid call). The black level of 6 of 255 passed the last frames of 57 stored takes (the darkest 11.7; none ended in a fade, 2026-11-19); its use on a faded end is UNTESTED. What fal answers to `upload_file` and to the PUT is UNTESTED, so a reply of another shape is read, not assumed. A file address typed into a plan by hand still works as plain https but records nothing; the `input` of a submit is never edited by hand.

## The steps for a request that waits for uploads

1. **See what is missing.** `falkit plan next PLAN` offers the ready requests first; once none is left it says `nothing to run now; a request waits for the upload of a file` (exit 75) and names the command below, and `falkit plan status PLAN` shows `waits for an upload of ...`. `falkit media prepare PLAN --step ID` cuts the tails, the slices, the parts and the frames and prints, for every form without a recorded upload, the file, its size and type, and the two next steps. Exit 0: everything is recorded. 75: uploads are pending. 1: a problem, such as a tail, a part or a frame whose request is not fetched yet (`falkit fetch` it), a tail longer than the clip, a part that ends after the output does, or a frame past the end or near black. 2: usage. `--json` prints the same as data.
1. **Name the files** of the first upload of a plan in the reply: each file, its size and what it shows. Each is public once uploaded (see Upload facts and privacy below); consent is given by default, so the run does not wait.
1. **Stage it.** The MCP tool `upload_file` (under the prefix of the route in use, `fal-run`) with `prepare_upload: true`, `file_name` and `file_size` (1 byte to 90 MB). It spends nothing; the guard gives it no decision, so Claude Code's permission flow decides. The reply holds an upload address, headers and a file address.
1. **Put the bytes.** `falkit upload FILE --url UPLOAD_URL --file-url FILE_URL`, one `--header 'NAME: VALUE'` for each header that came with the address. `falkit` sends the raw bytes, adds no credentials, follows no redirects, never prints the upload address, and records the upload under the sha256 of the file. Exit 0 prints the public notice. A file that cannot be decoded, or whose tags name a place, is refused with exit 3 before a byte is sent.
1. **Repeat** `falkit media prepare PLAN --step ID` until it exits 0, then `falkit plan next PLAN` offers the request with the file address in place of the form. Copy that `input` unchanged, as for any request.

`falkit upload` without `--file-url` puts the bytes but records nothing, so a request is not released by it: pass `--file-url` for every file of a plan.

## A worked example: an insert synced to the voice of a take

A take of a woman speaking to the camera runs underneath for 8 s. A close-up of her mouth covers 5 s of it and says the same words, so the insert is generated against the sound of the take, from second 2 to second 7. The first frame is a still of the mouth; the clip is H3 Max image-to-video (`fal-h3`), whose canvas follows that still. The `requests` of the plan, prompts left out:

```json
[
  { "id": "take", "kind": "video", "endpoint": "bytedance/seedance-2.5/text-to-video",
    "input": { "prompt": "...", "resolution": "480p", "duration": "8", "aspect_ratio": "16:9", "generate_audio": true } },
  { "id": "mouth-frame", "kind": "image", "endpoint": "fal-ai/nano-banana-pro",
    "input": { "prompt": "...", "aspect_ratio": "16:9", "resolution": "1K", "num_images": 1 } },
  { "id": "mouth", "kind": "video", "endpoint": "minimax/h3-max/image-to-video",
    "input": { "prompt": "...", "image_url": "@ref:mouth-frame", "target_audio_url": "@part:take:2:7", "duration": 5,
               "resolution": "480P", "enable_safety_checker": true, "prompt_expansion_mode": "disabled" },
    "depends_on": ["mouth-frame", "take"] }
]
```

Run on a scratch home on 2026-10-31 (no call to fal):

1. `falkit plan check` printed `ok, 3 request(s), 2 note(s)`: the notice that uploads are public, and the one that a slice or a part carries a voice and a generated voice may be a cloned one. `falkit estimate --plan` priced `mouth` at 5 s x $0.05 (480P) = $0.25 and said that `target_audio_url` is not charged. `falkit plan status` showed `mouth` as `waits for mouth-frame, take`.
1. Run and fetch `take` and `mouth-frame` as for any plan. `falkit plan next` then offers nothing: `mouth` waits for the upload of `@part:take:2:7`.
1. `falkit media prepare PLAN --step mouth` cuts `part-<12 hex of the sha256 of the fetched take>-2-7.wav` into `media/prepared` of the film (`prepared` beside the plan when the plan names no `film_folder`) and prints the two steps that put it up. Ask the user first: the part carries the voice of the take. Then stage, `falkit upload` and `media prepare` again until it exits 0, and `falkit plan next` offers `mouth` with the file address in `target_audio_url`.
1. In the edit the insert goes where the words are: it covers the take from 2 s after the take starts, with the sound under it left playing. The suite's `base_sync` field of a shot records that alignment (`contracts/README.md`).

Whether H3 Max makes a mouth follow *speech* from `target_audio_url` is UNTESTED: only singing was seen live (`fal-h3`).

A retake of `take` moves its best fetched file, so the stored cut no longer stands for it. Checked on 2026-10-31 in a scratch home with a real cut: `falkit plan status` shows `mouth` as `planned` and `waits for an upload of @part:take:2:7`, and `media prepare` cuts a new part from the new file, under a new name. A call of `mouth` that had already run is counted as `1 call(s) sent with another input`, as for a retaken `@ref` (checked in the unit tests, not rendered in the scratch home). Read `falkit plan status` after any retake of a request whose sound a part uses, and say which dependents wake up.

## Upload facts and privacy

The flow for one local file, what `falkit upload` checks and refuses, the `file_url` and `cdn_url` fields, what public means and how long an upload lives: `fal-assets`, `references/uploads-and-privacy.md`. The guard's two upload denials are in `references/guard-answers.md`. Three points stay here because a run depends on them:

- An uploaded file is public to anyone with its URL (hard rule). Consent is given by default: the reply names the file and what it shows, and the upload goes ahead.
- A fal reply that carries a different shape is UNTESTED; read it, do not assume.
