# What comes back, fetching it, and sound into Resolve

<!-- toc:start -->

## Contents

- What each endpoint returns
- Fetching and checking with `falkit fetch`
- Reading the codec
- The AAC trap
- Conversions that ran
- Where each file goes next
- Not measured

<!-- toc:end -->

Provenance: read on 2026-10-25. Output fields come from the plugin's pinned schemas (2026-10-24). The fetch rules come from `<plugin>/src/falkit/fetch_cli.py`, `fetch_verify.py`, `fetch_probe.py`, `fetch_render.py` and `fetch_files.py`. The Resolve facts come from the sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10 on Linux) and from the Resolve plugin's trap ledger (`<plugin>/data/traps.json` of `davinci-resolve`, build 21.1.1.10, entries `media-pool-aac-input-silent`, `render-aac-not-selectable`, `assemble-ai-media-aac-decodes-past-picture`). The ffmpeg runs of 2026-10-25 used synthetic tones and clips made by ffmpeg 6.1.1. No real file from fal has gone through `falkit fetch`, through ffprobe or through Resolve.

## What each endpoint returns

| Endpoint group                                            | Answer fields                                                                                                 | File                                                                                                      |
| --------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------- |
| image endpoints                                           | `images[]` (`url`, `content_type`, `file_name`, `file_size`, `width`, `height`); `description` on nano-banana | PNG by default, `jpeg` or `webp` on request                                                               |
| `eleven-v4`, `eleven-v3`, `multilingual-v2`, `turbo-v2.5` | `audio` (`url`, `content_type`, `file_name`, `file_size`); `timestamps` only when asked                       | MP3 by default (only v4 has `output_format`; fal's example links end in `.mp3`)                           |
| `text-to-dialogue/eleven-v3`                              | `audio`, `seed`                                                                                               | MP3 (example link)                                                                                        |
| `fal-ai/elevenlabs/music`, `elevenlabs/music/v2.5`        | `audio`                                                                                                       | MP3 by default; the schema says "MP3 format" while `output_format` also lists PCM, mu-law, A-law and Opus |
| Seedance 2.5 (for contrast)                               | `video`, `seed`, `draft_id`                                                                                   | MP4 by the example link; the frame rate and the audio codec of the clip are not documented in the schema  |

`file_size`, `width` and `height` are optional in the schemas: fal may leave them out, so the measured values come from `ffprobe`, never from the answer.

## Fetching and checking with `falkit fetch`

```bash
falkit fetch CALL --out DIR --name plate-01
falkit fetch --plan plan.json --step narration-01
falkit fetch --plan plan.json --step narration-01 --out DIR   # when the plan names no folder for the request
falkit fetch CALL --out DIR --json
falkit fetch --url "https://v3b.fal.media/files/b/EXAMPLE/file.png" --out DIR --kind image
```

- `CALL` is the `tool_use_id` or the request id of a finished call in the ledger. `--plan PLAN --step ID` finds every call of that request that has a result and is not yet verified (`--call CALL` picks one) and checks the files against that request's own `expect`; the `--expect-*` options are refused beside it. `--kind` is read from the price data for a call, so it is given only for `--url`. `--url` fetches a link by hand with no ledger entry. `--out` is left out only for `--plan --step` on a plan with a `film_folder` and an `out` on the request: the files go to `<plan folder>/<film_folder>/<out>` named `ID-tN` (`fal-run`, `references/loop-and-waiting.md`, for the numbering and for `--outside`).
- Only https links on fal's hosts are taken. The file is written as `NAME.part`, checked, then renamed; a name that is taken is refused, so nothing is overwritten. The suffix is the link's own (`.mp3`, `.png`, `.glb`) or the kind's usual one.
- Checks per kind: the server's media type must match (`image/*` for an image, `audio/*` for speech and music); an image needs a picture; speech and music need sound, no picture and a length; then the `expect` values. A length may differ by the larger of 0.5 s and 3 percent; width and height must match exactly; a frame rate within 1 percent; sound yes or no.
- A 3D model (`mesh`) is checked by its layout, as `ffprobe` cannot read it: a `.glb` must be a whole glTF 2.0 binary with a JSON chunk and at least one mesh; an `.obj`, `.mtl`, `.fbx` or `.usdz` beside it by its opening; a picture among its files (a texture, a thumbnail) as an image. A link of no known suffix is named `.glb` and checked as one.
- Exit statuses: 0 every file good; 75 the call is still running (wait and ask again, never submit again); 3 a file was rejected or the call cannot be fetched; 1 a failure (a download that did not finish, a ledger write that did not land); 4 `ffprobe` is missing.
- A rejected file stays as `NAME.rejected` and does not count as a result. The text report then shows `rejected`, `kept as ...` and each problem; the closing line `verified; the charge is ...` appears only when every file is good.
- Fetch straight after the first completion. fal keeps a job's result about 1 hour after completion, about 6 minutes when it is 10 KB or larger, and for the storage period when payload storage is on (fal queue result page, 2026-10-25); that `get_job_result` follows the same windows is UNTESTED; the user-scope server's `wait_for_jobs` in result mode returned the full result of a job 25 minutes old (2026-11-19, payloads stored by default); reads at 2 hours and 1 day were not made. Generated files answered HEAD 200 at 18.6 days (png) and 11.9 and 7.9 days (h264; n=9, 2026-11-19), so the CDN lifetime is at least 18.6 days. A lost link is recovered from the request history on fal's dashboard (90 days) with `falkit note CALL --output URL`; `fal-run` owns that.
- `expect.width` and `expect.height` of an image request are exact pixel counts that fal does not state beforehand. Leave them out until the first plate has been fetched and measured.

## Reading the codec

```bash
ffprobe -v error -select_streams a:0 -show_entries stream=codec_name,sample_rate,channels -of default=nw=1 FILE
falkit fetch CALL --out DIR --json
```

- The text report of `falkit fetch` prints duration, size, frame rate and "with sound", not the codec, and cuts the sha256 to 12 characters. The JSON report holds the codec as `files[].probe.audio_codec` and the whole digest, and the ledger keeps the same probe.
- Quote the codec of every audio file that is headed for Resolve, in the reply, next to the file name.

## The AAC trap

What was measured, and on which day (Resolve Studio 21.1.1.10, Linux, this install):

- **Input.** AAC audio in any container imports but renders as silence; only Resolve's log says "Failed to decode the audio samples" (the sandbox sweep of 2026-10-17). PCM, FLAC and MP3 decode. `.ogg`, `.opus` and `.ac3` files do not import, WebM with Opus imports its picture only, and AC3 in Matroska plays about 25 dB too loud (the same sweep).
- **Output.** `SetRenderSettings` with `AudioCodec` `aac` returns False for mp4 and mov, with H.264 or H.265 (the sandbox sweep of 2026-10-17). Resolve then falls back without a word: `mp3` returned True and the file held PCM. A render that must be AAC is made with `flac` and remuxed with ffmpeg; that belongs to `resolve-render` and `resolve-deliver`.
- **Length.** A 2.000 s AAC stream beside a 48-frame picture at 24 fps decoded to 96,967 samples at 48 kHz, about 20 ms past the picture, and a plain PCM conversion kept that (ledger entry `assemble-ai-media-aac-decodes-past-picture`, ffmpeg 6.1.1, 2026-10-21, no Resolve involved). The same 20 ms showed on 2026-10-25 on a synthetic tone (below).

What was not measured:

- Any real fal file through Resolve: ElevenLabs speech and music, Seedance clips.
- The audio codec of a Seedance 2.5 clip. Its schema is silent. fal's example for Seedance 2.0 shows AAC-LC (UNTESTED for 2.5), so a clip is treated as AAC until `ffprobe` says otherwise.
- MP3 inside Resolve from ElevenLabs specifically. MP3 decodes in the tests of that sweep, which used other files.

Consequences, until a real run says otherwise:

1. Keep ElevenLabs on `mp3_44100_128` (or the v2.5 MP3 formats). Do not choose `opus_*` (the sweep found `.opus` not importing), `ulaw_8000` or `alaw_8000`.
1. Treat the soundtrack of every Seedance clip as AAC: read the codec, and let the assembly chain convert it (`dvr-prepare` makes PCM at the project rate for clips and stems).
1. A single sound file that goes to Resolve by hand is converted first with the commands below.
1. After any import, listen or measure: a silent track is the symptom, and Resolve's return values do not report it.

## Conversions that ran

All on 2026-10-25 with ffmpeg 6.1.1 on synthetic files made by ffmpeg itself; each ended with exit 0 and an `ffprobe` read-back.

```bash
ffmpeg -i in.m4a -c:a pcm_s24le -ar 48000 out.wav
ffmpeg -i in.mp3 -af "aresample=48000,apad=whole_len=96000,atrim=end_sample=96000" -c:a pcm_s24le out_fit.wav
ffmpeg -i clip.mp4 -map 0:V:0 -map 0:a:0 -c:v copy -c:a pcm_s24le -ar 48000 clip_pcm.mov
```

| Source (2.000 s tone)         | Result of the plain conversion                   | Read-back                                                |
| ----------------------------- | ------------------------------------------------ | -------------------------------------------------------- |
| AAC in M4A, 44.1 kHz          | `pcm_s24le`, 48 kHz, 96,967 samples              | about 20 ms longer than 2.000 s                          |
| MP3, 44.1 kHz                 | `pcm_s24le`, 48 kHz, 96,000 samples              | exact; the container length of the MP3 had read 2.0376 s |
| Opus in OGG, 48 kHz           | `pcm_s24le`, 48 kHz, 96,000 samples              | exact                                                    |
| MP4 clip, H.264 plus AAC      | picture `h264` copied, sound `pcm_s24le`, 48 kHz | the container is MOV; the picture was not re-encoded     |
| MP3, with the fit chain above | `pcm_s24le`, 96,000 samples                      | exactly the sample count asked                           |

- The length of a WAV in samples is `duration_ts` in `ffprobe -v error -select_streams a:0 -show_entries stream=duration_ts,time_base,sample_rate -of csv=p=0 FILE` when `time_base` is 1/48000 (`-count_frames` counts packets, not samples).
- The fit chain pads or cuts to an exact count: N is `round(seconds x rate)` for a stem that must equal a stretch of picture. The assembly chain does this itself for the stems and clips it prepares; the commands are for files that skip it.
- A converted file is a new name next to the original. The fetched file is never overwritten.
- FLAC is the lossless intermediate when PCM is not wanted: `ffmpeg -i in.mp3 -c:a flac out.flac`.
- Container tags (such as a provenance label some generators write) can disappear in an ffmpeg step. The Resolve plugin's traps `deliver-ffmpeg-strips-provenance-tags` and `assemble-ai-media-mov-drops-container-tags` give the flag (`-map_metadata 0 -movflags +use_metadata_tags`) and were measured on an MP4 and a MOV, not on audio files.

## Where each file goes next

| File                    | Next stop                                                                                        | Condition                                                        |
| ----------------------- | ------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------- |
| Plate                   | `fal-seedance` (an `image_urls` item, or `@ref:ID` in a plan)                                    | size and bars checked; the people question settled with the user |
| Voice line              | `fal-seedance` (audio reference), or a `voice` stem for `resolve-assemble-ai-media`              | never both for one lip-sync shot; 1.8 to 30.2 s for a reference  |
| Music bed               | `resolve-assemble-ai-media` (a cue); `resolve-audio` for the bed, ducking and loudness           | the user chose the take by ear                                   |
| Anything with AAC       | convert to PCM, then `resolve-media-pool` for one file, or the assembly chain for a batch        | codec quoted                                                     |
| A batch with its ledger | `fal-run` (`falkit ledger export`), then `dvr-manifest bind` through `resolve-assemble-ai-media` | owned by those skills                                            |

## Not measured

A real fal answer body for any endpoint here, the real size in pixels of a nano-banana plate, the real length of an ElevenLabs line per word, and everything on the Resolve side for fal-made files. The first real run and the invoice comparison are still to do.
