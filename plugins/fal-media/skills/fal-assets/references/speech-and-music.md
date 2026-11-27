# Voice lines, music and sound on fal

<!-- toc:start -->

## Contents

- Speech endpoints
- A voice line: inputs and habits
- Dialogue in one file
- A voice line as a Seedance audio reference
- Qwen 3 TTS and voice design
- Music endpoints
- A music bed: instrumental, length, format
- A music video: the user's own track
- Sound effects and ambience beds
- Checks
- Not covered

<!-- toc:end -->

Provenance: read on 2026-10-25, the sound endpoint on 2026-11-05. Fields and limits come from the plugin's pinned schemas (fetched from fal's OpenAPI on 2026-10-24; `falkit schema ENDPOINT` prints them) and from fal's pages (llms.txt) for `fal-ai/elevenlabs/tts/eleven-v4`, `eleven-v3`, `multilingual-v2`, `fal-ai/elevenlabs/text-to-dialogue/eleven-v3`, `fal-ai/elevenlabs/music` and `elevenlabs/music/v2.5`. Habits come from a short film build and from an earlier pipeline's notes on Seedance 2.5 references. No endpoint here has run through the plugin: nothing below was heard, and every statement about how a file sounds or how long it runs is UNTESTED on fal.

## Speech endpoints

All five answer synchronously (`sync_ok` true), so `run_model` is allowed; a call that outlives the wait comes back as a request id and is read with `check_job` and `get_job_result`, never submitted again.

A speech call is charged at the characters its reservation was priced on: `falkit fetch` takes the reservation without its 5 percent margin and says on the `verified;` line that the figure is counted from the request, not read off the dashboard. The count is the worst-case one (for voice design the `text` and the `prompt` together), since what fal bills is UNTESTED; `falkit settle CALL --usd X` with the dashboard figure replaces it.

| Endpoint                                       | Characters per call                                        | Fields beyond `text` and `voice`                                                                                                                          |
| ---------------------------------------------- | ---------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `fal-ai/elevenlabs/tts/eleven-v4`              | 5,000 (the plugin's cap, assumed; ElevenLabs lists 10,000) | `stability`, `similarity_boost`, `seed`, `language_code`, `output_format`, `apply_text_normalization`, `timestamps`; no `speed`, `style`, `previous_text` |
| `fal-ai/elevenlabs/tts/eleven-v3`              | 5,000                                                      | `stability`, `language_code`, `apply_text_normalization`, `timestamps`; no `output_format`                                                                |
| `fal-ai/elevenlabs/tts/multilingual-v2`        | 10,000                                                     | `stability`, `similarity_boost`, `style`, `speed` (0.7 to 1.2), `previous_text`, `next_text`, `language_code`, `apply_text_normalization`, `timestamps`   |
| `fal-ai/elevenlabs/tts/turbo-v2.5`             | none in the data                                           | the same fields as `multilingual-v2`                                                                                                                      |
| `fal-ai/elevenlabs/text-to-dialogue/eleven-v3` | 5,000 over all `inputs[].text` together (assumed)          | `inputs[]` of `text` and `voice`, `stability`, `use_speaker_boost`, `pronunciation_dictionary_locators`, `seed`, `language_code`                          |

- `falkit estimate` refuses a text over the cap with exit 1 (checked 2026-10-25 with 5,200 characters on v4). Split a longer text at sentence ends, one call per piece.
- fal's pages state no maximum for any of these (read 2026-10-25). The caps are the plugin's data (`max_chars`): v3 and `multilingual-v2` from ElevenLabs' own model page (2026-10-24), v4 and the dialogue endpoint assumed. The 5,000 of v4 is the stricter of two figures and UNTESTED on fal.

## A voice line: inputs and habits

```json
{
  "id": "narration-01",
  "kind": "speech",
  "endpoint": "fal-ai/elevenlabs/tts/eleven-v4",
  "input": {
    "text": "The lamp turns once a minute, and nobody has watched it in years.",
    "voice": "Rachel",
    "language_code": "en",
    "output_format": "mp3_44100_128",
    "timestamps": true
  },
  "expect": { "has_audio": true }
}
```

- `voice` is a premade name as plain text; the default is `Rachel`. fal's v4 page lists 20 example names (Aria, Roger, Sarah, Laura, Charlie, George and others, read 2026-10-25); the default, Rachel, is not among them. No endpoint lists the voices. The dialogue schema says "the name or the ID of the voice". Whether an arbitrary ElevenLabs voice id works through fal is UNTESTED. Cloning or designing a voice has no endpoint in the plugin's data, so the plugin cannot price it.
- One character keeps one `voice`, one endpoint and the same `stability` and `similarity_boost` for every line. In a short film build the clip generator (Kling) voiced each clip on its own, and the same character scored 0.24 to 0.41 against herself in speaker-embedding similarity between shots (a one-off measurement in that build with ECAPA-TDNN embeddings; whether a listener minds is not known there). A line made on its own and attached to the clip is the remedy the research proposes (below, UNTESTED on fal).
- `seed` gives best-effort repeatability only: "identical output is not guaranteed" (fal's v4 page).
- `language_code` is ISO 639-1. fal's `multilingual-v2` page says it "enforces a language" and that an unsupported code returns an error; the v4 page says only "for speech generation and text normalization". No page lists the supported languages, Russian included: the cheapest check is a one-sentence test line in the target language, priced by `falkit estimate`, heard before the long text goes out.
- v3 and v4 have no `previous_text` and `next_text`. Lines generated separately may differ in tone at the joins; `multilingual-v2` and `turbo-v2.5` take the neighbouring text for exactly that reason (fal's multilingual page).
- Bracketed audio tags: the v4 page names `[whispering]` and IPA between slashes inside `text`, the dialogue page shows `[excited]`, `[applause]` and an accent cue in its examples, and the v3 page names none (2026-10-25). Listen for a tag spoken aloud instead of performed.
- `timestamps: true` adds a `timestamps` list to the answer. The page types its items as void and describes both character-level (input) and word-level (output) timing: read the first result before captions are tied to it. A short film build used word timestamps to time captions and graphics.
- Splitting one line at a word: save the answer's `timestamps` list to a file, then `falkit media split AUDIO --timestamps FILE --at-word N` cuts before the Nth word (1-based, from 2) in the middle of the pause that precedes it. It writes two WAV parts with 0.1 s fades and a timestamps file for each (the second shifted to start at 0), by default `<stem>a` and `<stem>b` beside the audio, and never replaces a file; `--out DIR`, `--names A B` and `--json` change where and how. A pause under 0.2 s is reported, since the fades may then touch the words. Fetch does not save timestamps itself, so the list is saved by hand.
- Settings stay out of the text. Numbers and dates are read according to `apply_text_normalization` (`auto` by default).

## Dialogue in one file

```json
{
  "inputs": [
    { "text": "[excited] Was that the door just now?", "voice": "Aria" },
    { "text": "Only the wind.", "voice": "Roger" }
  ],
  "language_code": "en",
  "stability": 0.5
}
```

- The answer is one `audio` file and a `seed`. There is no per-speaker segment list and no timestamps in the output schema (2026-10-24), so a line cannot be cut out without listening for it.
- fal's page accepts `stability` 0.0, 0.5 or 1.0 and rounds other values to the nearest; the schema says 0 to 1.
- When separate stems, separate timing or a line that may be retaken alone are needed, make one single-voice call per line instead.

## A voice line as a Seedance audio reference

- Schema of `bytedance/seedance-2.5/reference-to-video` (2026-10-24): `audio_urls` takes MP3 or WAV, up to 10 files, each 1.8 to 30.2 seconds and at most 15 MB, combined at most 30.2 seconds. The prompt names them `@Audio1`, `@Audio2` and so on. ElevenLabs' default output, MP3 at 44.1 kHz and 128 kb/s, is an accepted format, so no conversion is needed.
- An earlier pipeline's notes call a request with an audio reference and no image or video reference invalid on its Replicate and BytePlus routes. Its research (2026-08-25) recommends attaching the recorded line as `@Audio1` for non-English speech, as "the single most reliable lever" for one voice across many clips, while its own gap list says that consistency across separate generations is unverified (ByteDance claims it, one independent review says nobody checked, a 2.0-era source calls it unreliable). None of this is in fal's schema; all of it is UNTESTED on fal.
- A line under 1.8 seconds is below the floor. Two ways, both UNTESTED on Seedance: join two lines of the same character into one file, or pad the end with silence. The ffmpeg commands ran on 2026-10-25 (ffmpeg 6.1.1) on a synthetic 1.0 s tone: `-af "apad=whole_dur=2" -c:a libmp3lame -b:a 128k` gave an MP3 of 2.04 s, and `-filter_complex "[0:a][1:a]concat=n=2:v=0:a=1[a]"` joined two files into one of 3.03 s.
- A lip-sync clip carries its speech inside its own soundtrack, mixed with ambience. A `voice` stem over that shot, or attached to it, doubles the voice and stops the plan of `resolve-assemble-ai-media` (the blocker `voice_over_lipsync`; its premise, that the speech is baked into the clip, is UNTESTED research there). The line is one or the other for a shot: `fal-seedance` decides which.
- How many words fit a clip of 4, 8 or 15 seconds is not settled: the dramaturgy plugin's rates are pending an experiment on `eleven_v4`. Time the real file with `ffprobe` before the clip's duration is fixed.

## Qwen 3 TTS and voice design

Four more speech endpoints, all `submit_job` (`sync_ok` false, UNTESTED for a synchronous run). Prices and limits are rows of `data/models.json`, read from fal's pages on 2026-11-06; the guard holds the worst case before any of them runs.

| Endpoint                                | Makes                                                        | Reserved                                                                                             |
| --------------------------------------- | ------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------- |
| `fal-ai/qwen-3-tts/text-to-speech/1.7b` | a voice line, in a preset `voice` or a cloned voice          | $0.09 per 1,000 characters of `text`                                                                 |
| `fal-ai/qwen-3-tts/voice-design/1.7b`   | a voice line in a voice described by `prompt`                | $0.09 per 1,000 characters of `text` and `prompt` together (billing of `prompt` UNTESTED)            |
| `fal-ai/qwen-3-tts/clone-voice/1.7b`    | a speaker embedding (safetensors, no audio) from `audio_url` | $0.0008 per started minute; unmeasured audio is held at the 300 s the page allows, $0.004            |
| `fal-ai/minimax/voice-design`           | a `custom_voice_id` and a preview line from `prompt`         | $3.00 per voice plus $0.03 per 1,000 characters of `preview_text` (500 at most; the sum is UNTESTED) |

- On the text-to-speech endpoint `prompt` and `voice` are ignored once `speaker_voice_embedding_file_url` is passed (fal's schema).
- `max_new_tokens` defaults to 200 codec tokens, about 16 s of speech at a 12.5 Hz codec rate (an estimate), and a longer line may be cut short without an error. UNTESTED: raise it for a long line and check the length of the file.
- The clone endpoint returns a safetensors embedding, no audio and no duration, so the reservation stays as the charge. `falkit fetch` keeps it as a `.safetensors` file after checking its layout (no ffprobe, no sound check), hashes it and records it in the ledger. Pass its link as `speaker_voice_embedding_file_url`; fal outputs are said to expire after about 7 days (UNTESTED), and then the kept file goes up again with `upload_file`, under the consent rule below.
- The reference audio is a person's voice; it goes up under the default consent of uploads, named in the reply.

## Music endpoints

Both answer through the queue (`sync_ok` false), so the MCP tool is `submit_job`, then `check_job` and `get_job_result`.

| Endpoint                  | `prompt` mode                                                                             | `composition_plan` mode                                                                                                                                                 | `output_format` default |
| ------------------------- | ----------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------- |
| `fal-ai/elevenlabs/music` | `prompt` up to 4,100 characters, `music_length_ms` 3,000 to 600,000, `force_instrumental` | `positive_global_styles`, `negative_global_styles`, `sections[]` with `section_name`, `duration_ms` (3,000 to 120,000), local styles and `lines` (required, the lyrics) | `mp3_44100_128`         |
| `elevenlabs/music/v2.5`   | the same three fields                                                                     | `chunks[]` (1 to 30) with `text`, `positive_styles`, `negative_styles`, `duration_ms`, `context_adherence`, `audio_reference`; `seed` works only in this mode           | `mp3_48000_192`         |

- The id of the second endpoint has no `fal-ai/` prefix.
- The modes do not mix (fal's pages, 2026-10-25). `music_length_ms` is "used only in conjunction with prompt" and `force_instrumental` "can only be used with prompt", on both endpoints. `respect_sections_durations` (v1) has an effect only with a plan, and `seed` (v2.5 only) "can only be used with composition_plan". The pages do not say whether a prompt and a plan may be sent together: send one.
- The answer is one `audio` file. The schema calls it "MP3 format" while `output_format` also offers PCM, mu-law, A-law and Opus; the type of a non-MP3 answer is not documented.

## A music bed: instrumental, length, format

```json
{
  "id": "music-bed",
  "kind": "music",
  "endpoint": "fal-ai/elevenlabs/music",
  "input": {
    "prompt": "Slow instrumental bed, low strings and a single piano, sparse and cold.",
    "music_length_ms": 20000,
    "force_instrumental": true,
    "output_format": "mp3_44100_128"
  },
  "expect": { "duration_s": 20, "has_audio": true }
}
```

- Instrumental is the default of this skill. In `prompt` mode `force_instrumental: true` "guarantees" it (schema). In plan mode the flag cannot be used: leave every section's `lines` as `[]`, and name vocals in the negative styles (v1) or `negative_styles` (v2.5). That an empty `lines` yields no singing is UNTESTED. Lyrics are never written by this skill; a song with words needs lyrics from the user.
- Always name `music_length_ms`. Without it `falkit estimate` counts the longest piece, ten minutes (checked 2026-10-25), and the model picks any length. Billing is per started minute, so a 20 s bed bills as one minute.
- fal's ElevenLabs overview page and the music model page disagree on the price per minute (`models.json`, 2026-10-24; the model page was read again on 2026-10-25), and the plugin keeps the higher figure as a ceiling. Which one is billed is UNTESTED (the invoice comparison is still to do).
- Name `output_format` as `mp3_44100_128` on both endpoints. The v1 schema ties 192 kb/s MP3 to ElevenLabs' Creator tier and 44.1 kHz PCM to its Pro tier; the v2.5 default is a 192 kb/s MP3. Which tier sits behind fal's key is unknown. A short film build noted in code that MP3 is what every tier gets.
- Music is not deterministic. A short film build booked five music jobs for one score; plan two or three takes and choose by ear.

## A music video: the user's own track

- The track belongs to the user. It is never generated here, and no lyrics are written, transcribed or paraphrased.
- Uploading it follows `uploads-and-privacy.md`: the reply names the file, whose address is public; consent is given by default.
- Seedance takes a reference of at most 30.2 seconds in all (above), so a longer track goes up in windows. Cutting to the beat and the mix are the Resolve plugin's: `resolve-audio` (its `references/duck-bed.md` names the plan check, `ffkit music check-plan`), the cut itself `resolve-assemble-ai-media`.

## Sound effects and ambience beds

A bed of ambience under a scene, or a sound effect, is a plan request of kind `sound` to `fal-ai/stable-audio-25/text-to-audio`. Its page and schema were read on 2026-11-05; it has not run through the plugin, so how it sounds is UNTESTED. It is a queue endpoint (`sync_ok` false): `submit_job`, then `falkit fetch`.

```json
{
  "id": "alley-bed",
  "kind": "sound",
  "endpoint": "fal-ai/stable-audio-25/text-to-audio",
  "input": {
    "prompt": "A narrow night-market alley at night: crowd murmur, sizzling stalls, footsteps on wet cobbles. No voices, no music.",
    "seconds_total": 30
  },
  "expect": {"duration_s": 30, "has_audio": true},
  "out": "media/audio/ambience"
}
```

- `prompt` is required: the place and what sounds in it. Whether the model keeps out the voices and music a prompt says no to is UNTESTED: listen.
- Always name `seconds_total`, whole seconds from 1 to 190. Left out, the clip runs 190 s. `plan check` holds `expect.duration_s` to it within 0.5 s.
- `num_inference_steps` (4 to 8, default 8) and `guidance_scale` (1 to 25, default 1) are optional; `seed` carries the take's marker (`fal-plan`), so leave it out.
- The price is "$0.2 per audio" (model page), the same for 1 s and 190 s. `falkit estimate` prices each call at $0.20 and refuses `seconds_total` above 190. UNTESTED against a billed call.
- `falkit fetch` checks it as it checks speech and music: sound, no picture, a length near `expect.duration_s`. A file served without an extension is named after the audio type the server sends.

## Checks

```bash
ffprobe -v error -show_entries format=duration,format_name:stream=codec_name,sample_rate,channels -of default=nw=1 line.mp3
```

- Expected for ElevenLabs' default: `codec_name=mp3`, `sample_rate=44100`, `channels=1` or `2`. A different codec or `opus` means a different `output_format` was sent.
- Measured on 2026-10-25 with ffmpeg 6.1.1 on a 2.0 s tone that ffmpeg itself encoded to MP3: the container duration reads 2.037551 s while the decoded sound is exactly 96,000 samples at 48 kHz (2.000 s). An MP3's stated length can exceed its decoded length by tens of milliseconds. Six real ElevenLabs eleven-v3 lines (1.7 to 3.6 s, 44.1 kHz mono) and two elevenlabs/music/v2 cues (48 kHz stereo) read the same length in the container as decoded, within 0.1 ms (2026-11-19); an ffmpeg-written 24 kHz MP3 from another vendor read 0.062 s longer in the container. The 0.5 s or 3 percent tolerance stays.
- `falkit fetch` checks a speech or music file for sound, no picture and a length; with `expect.duration_s` it allows 0.5 s or 3 percent, whichever is larger. The check cannot judge a voice, a tag read aloud or a wrong language: listen.

## Not covered

Speech-to-text, dubbing, a workflow for choosing among designed voices, singing with lyrics, sound effects timed to a picture, and the Seedance clip itself (`fal-seedance`).
