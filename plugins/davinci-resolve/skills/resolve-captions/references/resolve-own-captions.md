# Resolve's own AI captions and transcripts: what was measured

<!-- toc:start -->

## Contents

- The two calls
- What was measured
- Job statuses
- Quality
- Settings
- Not measured
- Choosing between this and an SRT

<!-- toc:end -->

Provenance: sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10, Linux). "Stub" is `/opt/resolve/Developer/Scripting/DaVinciResolveScript.pyi`, read on 2026-10-21. The script that wraps the calls is in own-captions-script.md.

## The two calls

- `MediaPoolItem.TranscribeAudio(useSpeakerDetection, transcribeAsNestedClip)` transcribes the audio of a clip. `GetTranscription()` reads it back as an object: `language` and `segments`, each with `start` and `end` as timecode strings, `text`, `speaker` and `words` (each with `start`, `end`, `text`); the text `(...)` marks silence (stub). `ClearTranscription()` removes it. Progress: `Project.GetTranscribeAudioStatus()`.
- `Timeline.CreateSubtitlesFromAudio(autoCaptionSettings)` writes cues to a subtitle track from the audio of the timeline. Progress: `Project.GetCreateSubtitlesFromAudioStatus()`.

Both answer True at once and finish later: since 21.1.1 they run asynchronously (`captions-async-status-polling`). Reading the result right after the call finds nothing.

## What was measured

| What                                                                                                  | Result                                                                                                                                                                            | Runs       |
| ----------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------- |
| `GetTranscription` before any transcription                                                           | None                                                                                                                                                                              | one run    |
| `TranscribeAudio` on a 3.5 s English clip                                                             | True; ready after 7.0 s; statuses `Initializing`, `Analyzing 0`, `Complete`; 1 segment, 0 of 11 words wrong                                                                       | one run    |
| `CreateSubtitlesFromAudio` with the clip on A1, settings language English, `charsPerLine` 32, `gap` 0 | True; cues after 4.5 s, the same statuses; subtitle tracks 0 before and 1 after; 2 cues of 60 and 46 frames: "Good morning. This is a warm-up" and "test for speech recognition." | one run    |
| Russian captions on clear speech                                                                      | 3.0 s, statuses `Initializing`, `Analyzing 0`, `Complete`; text equal to a faster-whisper transcript (error 0.0)                                                                  | two runs   |
| `ClearTranscription`                                                                                  | True; the transcript is gone on read-back                                                                                                                                         | three runs |
| `TranscribeAudio(useSpeakerDetection=True)` on the Russian radio clip                                 | segments labelled None and `Speaker 1` in turn; one distinct speaker                                                                                                              | two runs   |
| `Project.GenerateSpeech`                                                                              | the answer is the string "Required Package, 'AI Speech Generator' is not Installed." and no file is made                                                                          | one run    |

## Job statuses

Statuses seen live: `Initializing`, `Analyzing 0` (and `Analyzing 49`, `Analyzing 51`, `Analyzing 100`), `Complete`. A finished job may answer `Complete` alone after 1.0 s. The stub also lists `Inactive`, `Cancelling`, `Cancelled`, `Failed` (captions only) and an `Error` key; none of them was seen live (UNTESTED). The sweep's own poller notes that the status can fall back to `Inactive` before the text is readable, and `Inactive` is also what a job that has not started reads. So the wrapper waits for the result itself, not for the status alone, and gives up when `Complete` shows three times with no result (a choice of the wrapper).

## Quality

- Clear speech: 0 of 11 words wrong in English, error 0.0 in Russian, both against a faster-whisper transcript, not a human reference.
- Distorted Russian radio dialogue: `TranscribeAudio` gave a word error of 29 percent, recall 0.77 and precision 0.92 against faster-whisper, with a median word-start offset of 0.14 s and a maximum of 1.58 s over 19 matched words, in 1 to 4 s (`captions-transcription-quality`). An earlier run on the same clip counted numerals and gave 41 percent, with segment starts off by up to 9.1 s. The sweep's later script leaves digits and the numeral words out of the count because Resolve writes digits where the reference has words. Both figures are real; they measure different things.
- So: treat transcripts of poor audio as drafts. Check numerals and timing before burning captions in.

## Settings

`AutoCaptionSettings` (stub): `language`, `captionPreset`, `charsPerLine`, `lineBreak`, `gap`.

| Key             | Values                                                                           | Status                                                                            |
| --------------- | -------------------------------------------------------------------------------- | --------------------------------------------------------------------------------- |
| `language`      | a `resolve.AUTO_CAPTION_*` constant, 26 listed, default `AUTO_CAPTION_AUTO`      | `AUTO_CAPTION_ENGLISH` and `AUTO_CAPTION_RUSSIAN` ran; the other 24 are UNTESTED  |
| `charsPerLine`  | 1 to 60, default 42                                                              | 32 ran                                                                            |
| `gap`           | 0 to 10 frames, default 0                                                        | 0 ran                                                                             |
| `captionPreset` | `AUTO_CAPTION_SUBTITLE_DEFAULT`, `AUTO_CAPTION_TELETEXT`, `AUTO_CAPTION_NETFLIX` | UNTESTED, including what the Netflix preset sets (`captions-autocaption-presets`) |
| `lineBreak`     | `AUTO_CAPTION_LINE_SINGLE` (default), `AUTO_CAPTION_LINE_DOUBLE`                 | UNTESTED; both cues of the English run were single-line                           |

Pass the constants of the `resolve` object, never strings. A third-party report says the string forms are rejected; here `CreateSubtitlesFromAudio` was only ever run with constants (`python-string-enum-keys-rejected`). The stub also lists the project settings `limitSubtitleCPL` and `limitSubtitleCaptionDurationSec`; whether the call reads them is UNTESTED.

## Not measured

- Overlapping dialogue on several audio tracks: the manual says the call commonly fails there and writes to the highest subtitle track. Mute the other tracks first. UNTESTED (`captions-overlapping-dialog-tracks`).
- A timeline that already holds subtitle items: where the new cues go is unknown (UNTESTED, `captions-autocaption-leftovers`). The wrapper refuses such a timeline.
- Speakers: detection could not be judged on one speaker (`captions-speaker-detection-inconclusive`).
- A failed job: `Failed`, `Cancelled` and `Error` were never produced, so the failure branch of the wrapper is checked offline only.
- Sound of a nested timeline as the source of captions.

## Choosing between this and an SRT

Resolve's route needs no local model and the cues are born on the timeline at their own times, so the SRT-first order does not apply. It follows Resolve's own splitting, not the rules of cue-rules.md, and gives no control over wording: a mistake is fixed by hand in Resolve. An SRT built outside Resolve (transcript-to-srt.md, align-known-text.md) follows the kit's rules and, with known text, keeps the wording. When the speech is known as text, prefer the SRT route.
