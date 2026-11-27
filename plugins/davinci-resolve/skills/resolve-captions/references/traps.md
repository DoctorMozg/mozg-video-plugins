# Traps: captions

Generated from `data/traps.json` by `scripts/render_traps.py`.
Edit the ledger, not this file.
Order: crash, hang, destructive, silent, quirk. UNTESTED means no Resolve build was checked.

## captions-async-status-polling: GetCreateSubtitlesFromAudioStatus and GetTranscribeAudioStatus

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: CreateSubtitlesFromAudio and TranscribeAudio answer True at once and finish later: cues after 4.5 s and the transcript after 7.0 s for a 3.5 s clip. Statuses seen: Initializing, Analyzing 0, Complete; a finished job can read Complete alone after 1.0 s. Failed, Cancelling, Cancelled and an Error key are declared and were never seen.
Do: Sleep 1 s, then poll the status until Complete and the result exists (cues on the subtitle track, segments in GetTranscription). Treat Failed, Cancelling, Cancelled and Error as failures, give up after three Complete reads with no result, and bound the whole wait.
Evidence: https://digitalproduction.com/2026/10/06/davinci-resolve-21-1-1/ (asynchronous since 21.1.1; Smart Reframe, scene-cut detection and quick export are declared the same way and were not run); sandbox sweep of 2026-10-17: TranscribeAudio True, ready 7.0 s; CreateSubtitlesFromAudio True, cues 4.5 s; statuses Initializing, Analyzing 0, Complete; 2 cues; sandbox sweep of 2026-10-17, two runs: transcript ready after 1.0 s with the status Complete only; in a third run ready after 4.0 s; sandbox sweep of 2026-10-17, two runs: Russian CreateSubtitlesFromAudio finished in 3.0 s, statuses Initializing, Analyzing 0, Analyzing 100, Complete; stubs 21.1.1.10, read 2026-10-21: both status types list Inactive, Initializing, Analyzing, Cancelling, Cancelled, Complete; the captions status adds Failed

## captions-autocaption-leftovers: CreateSubtitlesFromAudio with subtitles already on the timeline

Severity: silent. Status: UNTESTED.
Happens: In the two runs that were read the timeline had no subtitle track before the call. Whether new captions are added to an existing track, replace its cues or go to a second track is unknown; the manual only says they are written to the highest subtitle track.
Do: Refuse a timeline that already holds subtitle items, or have the user remove them in Resolve first, and read the track count and the cues before and after the call.
Evidence: sandbox sweep of 2026-10-17: GetTrackCount('subtitle') was 0; in another run 1 track and 2 items after CreateSubtitlesFromAudio; web research 2026-10-18: Resolve AI features for vertical edits (captions are written to the highest subtitle track)

## captions-overlapping-dialog-tracks: CreateSubtitlesFromAudio with overlapping dialogue

Severity: silent. Status: UNTESTED.
Happens: The manual states that Create Subtitles from Audio commonly fails when overlapping dialogue clips sit on multiple audio tracks. The captions are written to the highest subtitle track.
Do: Mute the other audio tracks before the call, expect the captions on the highest subtitle track, and poll GetCreateSubtitlesFromAudioStatus for the outcome.
Evidence: web research 2026-10-18: Resolve AI features for vertical edits

## captions-subtitle-render-formats: SetRenderSettings ExportSubtitle

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: With SubtitleFormat SeparateFile a render writes <name>_Subtitle 1.ttml (not SRT, times exact). BurnIn draws the text in the default look, and EmbeddedCaptions with H.264 in mp4 failed and left a 725-byte file.
Do: Convert TTML to SRT outside Resolve, and do not use EmbeddedCaptions in mp4. Check the output with ffprobe.
Evidence: sandbox sweep of 2026-10-17: render and deliver

## captions-autocaption-presets: CreateSubtitlesFromAudio captionPreset and lineBreak

Severity: quirk. Status: UNTESTED.
Happens: Only language, charsPerLine (32) and gap (0) were ever passed. The captionPreset constants (SUBTITLE_DEFAULT, TELETEXT, NETFLIX), lineBreak (LINE_SINGLE, LINE_DOUBLE), the other 24 language constants and the project settings limitSubtitleCPL and limitSubtitleCaptionDurationSec never ran, so what they change is unknown.
Do: Do not promise the look of a preset. Run one preset on a short clip, read the cues back (lines, widths, lengths) and record the result before relying on it.
Evidence: sandbox sweep of 2026-10-17, two scripts: the settings were language, charsPerLine 32 and gap 0 only; stubs 21.1.1.10, read 2026-10-21: AutoCaptionSettings, AutoCaptionPreset, AutoCaptionLineBreak and the project setting keys limitSubtitleCPL and limitSubtitleCaptionDurationSec

## captions-cue-timing-needs-alignment: word-timed captions from narration

Severity: quirk. Status: UNTESTED.
Happens: Narration manifests usually carry cue text, speaker and language but only whole-shot in and out points. Word timing is missing when speech is requested without timestamps, although the ElevenLabs with-timestamps endpoint returns character-level alignment.
Do: Time cues with the provider's timestamps or forced alignment of the audio, and use shot bounds only as a coarse fallback.
Evidence: https://elevenlabs.io/docs/api-reference/text-to-speech/convert-with-timestamps.md; source review of a private generation pipeline's export code, 2026-10-18

## captions-nested-cut-under-cues: AppendToTimeline of a timeline pool item

Severity: quirk. Status: UNTESTED.
Happens: A cut that already sits on a timeline cannot take SRT cues at their own times by appending the SRT after it. The way round is a new timeline with the SRT first and the cut nested after it. Appending a timeline's pool item with mediaType 1 ran in the reel (graphics nested above a cut); the cut as the nested item and its sound with mediaType 2 never ran.
Do: Nest the cut after the cues with mediaType 1, read the item back, and carry the sound in a separate, verified step; do not assume that mediaType 2 brings it.
Evidence: phone-footage reel build, captions and graphics (2026-10-18): graphics timelines nested with AppendToTimeline of a timeline pool item, picture only; sandbox sweep of 2026-10-17, two runs: an SRT appended after a picture queues behind it, which is why the cues must come first

## captions-speaker-detection-inconclusive: speaker detection

Severity: quirk. Status: UNTESTED.
Happens: In the test every segment was labelled 'Speaker 1', so speaker detection could not be judged.
Do: Do not rely on speaker labels without a test on multi-speaker audio.
Evidence: sandbox sweep of 2026-10-17: speech and AI

## captions-srt-cue-readback: GetItemListInTrack subtitle

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: An imported SRT is one pool item of Type Subtitle named after the file stem. Once appended, each cue is one item on the subtitle track: GetName is the cue text, a line break reads back as U+2028 (which split() counts as a blank) and GetStart is absolute, so the cue time is GetStart minus the timeline GetStartFrame.
Do: Read cues with GetItemListInTrack('subtitle', n). Compare start and length with the SRT after subtracting GetStartFrame, and compare texts after normalising U+2028 and blanks.
Evidence: sandbox sweep of 2026-10-17, two runs: the imported SRT read back as ('subs_ru', 'Subtitle', '00:00:04:12'); cue 2 held U+2028 between its two lines; Russian text, guillemets and dash unchanged; sandbox sweep of 2026-10-17: cues appended first read back as (start, length) (15, 45), (75, 45), (126, 21) at 30 fps; install measurement: item positions are absolute and a timeline starts at 86400 at 24 fps

## captions-srt-times-between-frames: ImportMedia SRT cue times

Severity: quirk. Status: UNTESTED.
Happens: The SRT of the sweep used times that fall on whole frames at 30 fps. Cue times between two frames (41.667 ms is one frame at 24 fps) and fractional timeline rates (23.976, 29.97) were never imported, so whether Resolve rounds or floors a time, and what a cue does at 23.976, is unknown.
Do: Write whole-frame times for the timeline rate and compare start and length with the SRT after import, allowing one frame. Refuse a fractional rate until a run proves it.
Evidence: sandbox sweep of 2026-10-17: the three cues of the imported SRT sit on whole frames at 30 fps (0.5, 2.0, 2.5, 4.0, 4.2 and 4.9 s); no run used another time or rate

## captions-style-is-ui-only: subtitle styling

Severity: quirk. Status: UI-ONLY. Builds: 21.1.1.10 confirmed.
Happens: The API cannot style subtitles.
Do: Use word-timed Text+ titles for styled captions, or burn in with the default look.
Evidence: sandbox sweep of 2026-10-17: what the API cannot do

## captions-transcription-quality: TranscribeAudio

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: On distorted Russian radio dialogue TranscribeAudio gave 29 % word error (digits for numerals), 77 % recall, 92 % precision and a median word timing 0.14 s off, in 1 to 4 s. CreateSubtitlesFromAudio gave 0 % word error on clear speech in 3 s.
Do: Treat transcripts of poor audio as drafts: check numerals and timing before burning captions in.
Evidence: sandbox sweep of 2026-10-17: speech and AI
