# Styled and word-timed captions: where the API ends

<!-- toc:start -->

## Contents

- What the API cannot do
- Which route for which look
- Text+ cards, as the reel did them
- Word-by-word highlight
- Burn-in and side files
- Hand-offs

<!-- toc:end -->

Provenance: the sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10) and the phone-footage reel (a real build of the author on Resolve, 2026-10-18, cited as such). No script of this skill styles anything.

## What the API cannot do

- Style a subtitle track: font, size, colour, outline, position and background have no call (`captions-style-is-ui-only`, UI-ONLY). The user styles the track in Resolve; the click path was not recorded here. Placing the cues at the right times (srt-first-rule.md) is the part a script can do.
- Export an SRT of a track: there is no call (export-srt.md reads the cues instead).
- Burn captions in with any look but the default one (below).

## Which route for which look

| The user wants                                                          | Route                                                                                                |
| ----------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------- |
| Plain subtitles, switchable                                             | SRT-first import (import-srt-first.md); the look is Resolve's default, or the user styles it by hand |
| Captions burned into the picture, default look                          | SRT-first import, then a render with burn-in: `resolve-render`                                       |
| Captions burned into the picture in a look of their own                 | `resolve-deliver`: `resolve-render` leaves the styled burn-in to it, as ffmpeg work after the master |
| A look of its own: font, colour, outline, a key word in a second colour | Text+ cards: `resolve-fusion`, with the times from the cue table of this skill                       |
| Word-by-word highlight                                                  | UNTESTED, see below                                                                                  |
| A side file for a platform                                              | `resolve-render` (SeparateFile writes TTML); an SRT of the track comes from export-srt.md            |
| Captions inside the safe area of a vertical frame                       | `resolve-deliver`                                                                                    |

## Text+ cards, as the reel did them

The reel put five two-line cards in one overlay timeline: each card is a window of frames that follows the speech of one clip, and a card is gone the frame before the next appears. The key word of each card is yellow: a card is three stacked Text+ layers (a shadow, a white layer with a mask over the key word, and a yellow layer showing only the key word). It ran on Resolve and its output was measured on rendered stills. The Fusion calls, the colour and size calibrations and the measuring are in `resolve-fusion`; none of the reel's numbers is repeated here because they belong to its font and its 1080x1920 frame.

What this skill adds is the window of each card. The cue table that `transcript_to_srt.py` or `align_to_srt.py` prints gives every cue's first timecode and its length in frames at the timeline rate, which is the window to type into the card plan. Keep the transcript file: a later CPU transcription of the same audio moved word times by up to 0.3 s in the reel.

## Word-by-word highlight

UNTESTED: nothing here has ever produced a highlight that follows single words. The data exists: a `dvr-transcribe` transcript has a start and an end for every word (transcript-to-srt.md), and Resolve's own transcript has them as timecodes (resolve-own-captions.md). The Text+ side was never built: one title per word, keyed layers or a keyed `StyledText` are all unmeasured. The reel's key-word colour is fixed per card, not timed per word. A request for karaoke-style captions is answered with the reel's card pattern and an explicit statement that word timing is a new experiment.

## Burn-in and side files

- Burn-in draws the cues in the default look: the lower third of the frame differed by 10.42 between a frame with the cue shown and one without (ledger `captions-subtitle-render-formats`). The setting and the render are `resolve-render`'s.
- A side file with `SubtitleFormat` SeparateFile is a `.ttml` next to the video, with exact times. Embedded captions in an `mp4` failed and left a 725-byte file: do not use them, and check any output with `ffprobe`.
- Burn-in puts text on the picture, so the order of the SRT before the picture still applies, and a burned-in file cannot be corrected without a new render.

## Hand-offs

- Text+ cards, titles and overlays: `resolve-fusion`.
- Render jobs, a burn-in in the default look, side files and codecs: `resolve-render`. A styled burn-in with ffmpeg, safe zones and platform delivery: `resolve-deliver`.
- Proving that the captions are in the picture: a rendered frame measured by `resolve-verify`.
- Cleaning the voice before it is transcribed: `resolve-audio`.
- Assembling a film from generated media, caption stage included: `resolve-assemble-ai-media` routes here for the cue times.
