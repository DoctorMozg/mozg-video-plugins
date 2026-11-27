# Timing

<!-- toc:start -->

## Contents

- The arithmetic
- The table
- Choosing the ratio
- Fitting a line to its shot
- Lip-sync floor, cap and budget
- The whole piece
- Measured seconds replace estimates
- Sources

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

## The arithmetic

Every second in a narration record comes from one row, read in this run and not remembered:

```bash
dramakit rates show tempo.eleven_v3
```

On the worked example it prints `value: 2.584` (words per second), `band: 1.81 to 4.17`, and the evidence of 14 English lines: the rate includes the pauses inside a line, and estimating a line as its words over the pooled rate errs by 24% of the measured time on average (from -30% to +61%). The row holds a second reading of the same 14 lines, 2.51, which is the same measurement under a longer silence rule (0.2 s instead of 0.05 s at the edges of a line); the row keeps 2.584, and the 3% between the two is small against the spread between lines.

A brief that voices with `qwen3_tts@1` reads `dramakit rates show tempo.qwen3_tts` instead: `value: 2.437`, measured on 6 narration takes of one cloned voice (96 words in 39.4 s, lines from 2.00 to 2.86 words per second; the same clone's test line ran at 3.12). On 2026-11-19 three built-in `qwen3_tts` voices (Ryan, Serena, Aiden; 14 lines) ran at 2.69 to 3.10 words per second, so 2.437 overstated their time by 17.6 percent on average (from -2 to +47 percent); it binds the cloned voice only, so name it in the gate message. The row has no band, and TIM-015 is bound to `eleven_v3`, so it stays skipped for `qwen3_tts`: six takes of one voice are too few to say which pace was never measured.

Spoken words are counted as the checks count them: audio tags are cut out, and a token counts when it holds a letter or a digit, so `I'm` is one word and a lone dash is none. The seconds are the words over the value:

```text
It's your sister. Is Dad's peel still on that wall? You want me back, and you can't ask. So I'm asking.
21 words / 2.584 = 8.13 s  ->  est_duration_s 8.1
```

`est_duration_s` is that figure to one decimal place, plus the seconds of any deliberate silence the line asks for beyond the pauses the rate already holds (a `[long pause]` is a beat of its own; its length is UNTESTED for this voice, so it is stated in the gate message). TIM-015 reads the figure back against the words: it flags an estimate that implies a pace faster than the fastest measured line (the top of the band) and, for a line without a direction tag, one slower than the slowest. A figure typed by eye that stays inside the band passes, and the export builds the stems, the lip-sync floor and the cap from it, so it is still computed and never rounded to a convenient number.

## The table

`dramakit view <package> audio` prints, from the package alone, what the checks cannot show side by side. It reads the voice rate and the generator's limits from the data itself, so no number is passed to it. The checks stay the arbiter; the view is the table to read before them. Per voiced line it prints:

- the words, and the seconds at the pooled rate and at the slow end of the band;
- the written `est_duration_s`, the window of the shot and the ratio at both rates;
- `In script`, `yes` when the text is found word for word in the script and `NOT IN SCRIPT` when it is not;
- for a lip-sync line, the words against the budget and the seconds against the floor, marked `UNDER` when the voice is shorter than the generator takes.

The sound plan above it gives the second each shot starts at (the second every `range_s` is counted from) and the sound the shot is written for. The overlay table gives the characters, the seconds shown and the characters a second of every caption, a caption that the voice times being read over the span of that voice. The first lines say whether the piece is wordless. On the first draft of the worked example the lines read:

```text
| Line        | Shot | Mode       | Words | Seconds, pooled / slow end | Written | Window | Ratio, pooled / slow end | In script | Lip-sync room                                              |
| line_nell_1 | s02  | voice_over | 21    | 8.1 / 11.6                 | 8.1     | 7 s    | 1.16 / 1.66              | yes       |                                                            |
| line_nell_2 | s04  | voice_over | 7     | 2.7 / 3.9                  | 2.7     | 5 s    | 0.54 / 0.77              | yes       |                                                            |
| line_baker  | s06  | lip_sync   | 3     | 1.2 / 1.7                  | 1.2     | 4 s    | 0.29 / 0.41              | yes       | 3 of 5 words, fits; 1.2 s against the 1.8 s minimum, UNDER |
```

Read it in six ways: a ratio above the aim below; a `Written` that differs from the computed seconds by more than 0.1; an `In script` cell that reads `NOT IN SCRIPT`; a lip-sync line `UNDER` the floor or over the budget; for a caption, a speed above the limit of `references/overlays.md`; and the sound plan, which shows where every cue and overlay sits. A view that stops with exit 2 names the stage that has not written the part it needs. The view is generated: a file written with `--out` is replaced by the next run with `--replace` (without it a changed view exits 3 and the file stays) and never edited.

## Choosing the ratio

The ratio is the seconds of speech over `planned_s`. The thresholds are not the same thing.

- TIM-007 fails above the speed the route can apply. For `eleven_v3` the profile says `takes_speed: no` (`dramakit data show profile eleven_v3`), so the limit is the natural tempo and a ratio above 1 is flagged. For a voice that takes a speed the limit is the fastest speed the voice documents, `speed.elevenlabs_setting` (band 0.7 to 1.2), or the wall of the design, `speed.design_wall`, for a voice that documents none.
- No request sets a speed. The speech request writes `text`, `voice` and `language_code`, and the fal page of `eleven-v3` lists no speed field (`fal-assets`, `references/speech-and-music.md`). A ratio above 1 is an overrun of the shot, not a speed-up.
- The estimate is itself uncertain. The aim is a ratio at or under `1` minus the mean error of the row note (0.76 at 24%), and at or under `band low / value` (0.70 at 1.81 / 2.584) when even the slowest measured line must fit; the second reading is the slow-end ratio of the view at 1. Both are derived from the row and UNTESTED on a heard take.

| Ratio             | Reading                                                | Action                                      |
| ----------------- | ------------------------------------------------------ | ------------------------------------------- |
| at or under 0.76  | fits a take 24% slower than the pooled rate            | write it                                    |
| above 0.76 to 1.0 | fits at the pooled rate and has no slack               | write it and name it at the gate as a risk  |
| above 1.0         | overruns the shot at the pooled rate, TIM-007 flags it | fit it (below); never write it as it stands |

## Fitting a line to its shot

A line is counted, never set by eye:

```text
Before: "est_duration_s": 8            (typed by eye; the stem, the caption and the lip-sync floor read it)
After:  21 words / 2.584 = 8.1 s      (est_duration_s 8.1; in a 7 s shot the ratio is 1.16, so the line goes back)
```

TIM-007's limit for `eleven_v3` is the natural tempo, since the voice takes no speed (`takes_speed: no`), so a ratio above 1 is flagged: the line overruns its shot. "The voice will speed up to fit the shot" does not hold, since no request sets a speed (`eleven-v3` has no speed field).

When a line does not fit, take the first of these that costs the story least:

1. Cut words. The line is script text, so the cut is `drama-script`'s: hand back the line, its shot, its words and seconds, and the count that fits. The words that fit are `planned_s x value x aim`, rounded down: 13 for the 7 s shot at 0.76. A cut can pull the script under the density band of its text mode (DLG-001), so the hand-back also lists the room in the other voiced shots, and the words can move and not only go.
1. Lengthen the shot. The seconds are `drama-shots`' to change (`planned_s` is a whole number of seconds inside the window of `dramakit data show profile <profile>/clip_window`): hand back the shot and `ceil(seconds / aim)`, 11 s for the 21 words.
1. Move the line to the neighbouring shot of the same beat when it is longer and the picture still fits the words.
1. Split the line into two cues in the script, which are two shots (SND-001). This is `drama-script`'s and `drama-shots`' work together.
1. Fill the gap with a shot. The Fill needs section of the audio view lists each line whose voice outlasts its shot: the picture, the voice, the seconds a fill already covers and the seconds still missing, with the voiced text. Hand back the shot and the missing seconds; `drama-shots` plans a generated shot right after it with `fills`. A hold, a slow-down or a push-in of the last frame is no fill: it shows a frozen or stretched picture where a second shot was wanted.

```text
Back to drama-script: line_nell_1 on s02 (7 s) takes 8.1 s, 21 words, ratio 1.16 (TIM-007 flags
anything above 1). It fits the aim 0.76 with 13 words or fewer, or from 0.76 to 1 with up to 18.
Room at the aim in other voiced shots: s04 9 words (now 7).
Alternatively drama-shots plans s02 at 11 s.
```

After the script changes, `dramakit script fill <package>` records its hash and word count, `text` is copied again, `tts_text` and `est_duration_s` follow, and the view runs again. This skill never edits `script.fountain`, `speech_ref` or a field of `shots[]` other than `sync_sfx` and `event_s` (`references/cues.md`).

A voice-over line that opens a new scene may start ahead of the cut on its stem, by the family's `voice_over_lead_s` (`references/cues.md`, 'Sound across a cut'). The lead gives the line no second of its shot: TIM-007 and the view count it against its own shot all the same.

## Lip-sync floor, cap and budget

Three numbers bind a lip-sync line, each from its own row. They are measured on `seedance-2.5@1`, where the voice is a reference. On `h3-max@1` the voice goes as target audio on a shot that opens on a first frame or sends no plate: TIM-006 and DLG-008 are skipped there, TIM-016 holds the line to that profile's own floor (2 s on H3 and H3 Max), the export refuses a line shorter than `dramakit data show profile h3-max/target_audio_min_s` or a second line in one shot, and the vendor cuts a voice longer than the take; how closely the lips follow is UNTESTED.

| Bound  | Row                                                  | The line must                                            | Seen at                           |
| ------ | ---------------------------------------------------- | -------------------------------------------------------- | --------------------------------- |
| floor  | `dramakit data show profile <profile>/audio_min_s`   | run at least that long as a voice file                   | `view audio`, TIM-016, the export |
| budget | `dramakit rates show lipsync.words_per_15s`          | hold at most `floor(top of band x planned_s / 15)` words | DLG-008, `view audio`             |
| cap    | `dramakit data show profile <profile>/lipsync_cap_s` | fit the shot and the longest voice the endpoint takes    | TIM-006, the export               |

TIM-016 and the export read `measured_duration_s` once the voice is made, and the estimate before: in one run a line estimated at 2.3 s came out at 1.567 s and H3 refused it (2026-11-14), so the check runs again after the voices are made. `check --stage audio` names a line under the floor as TIM-016:

```text
narration[2].est_duration_s  error  TIM-016  The lip-sync line 'line_baker' runs about 1.2 s, under the 1.8 s that seedance-2.5 takes of a voice.
    fix (creative): Lengthen the line to 1.8 s or more, join it to the line beside it, or deliver it as a voice-over.
```

The export refuses the plan for the same line in its own words, and `check --group package`, a run without TIM-016, repeats them as PKG-006. A run that holds both tells the line once, as TIM-016:

```text
narration[2].est_duration_s: the line runs about 1.2 s, and seedance-2.5 takes a voice of 1.8 s at least
```

At the shortest clip the window between floor and budget is one word count. For a 4 s shot the floor asks for `ceil(1.8 x 2.584)` = 5 words and DLG-008 allows `floor(20 x 4 / 15)` = 5. A 5-word line is exactly at the floor (1.9 s), and a fast take can still come in under it: the rate band runs up to 4.17 words a second. A shot of 5 s leaves two word counts (5 and 6) and a shot of 6 s four (5 to 8), so a short lip-sync line goes in a shot of 5 s or more when the story allows. Padding a short voice with silence, or joining it to another line, is UNTESTED on Seedance (`fal-assets`).

"A lip-sync line can be three words" does not hold either: three words run about 1.2 s at 2.584 words a second, under the 1.8 s of `audio_min_s`, so TIM-016 and the export refuse them.

A line over the budget is cut by `drama-script`, given more seconds by `drama-shots`, or turned into a voice-over. A line under the floor gets words from `drama-script` or becomes a voice-over. Either change of channel is `drama-shots`' to make on the shot (`audio_content`), and this skill then rewrites the record. A lip-sync stem never leads its cut, since the words would come before the lips.

## The whole piece

TIM-008 adds the seconds of all voiced text and compares them with `brief.runtime_s`. Its finding sits on `brief.runtime_s`, quotes both figures and offers two fixes: cut the voiced text to the words that fit, or lengthen the piece. When DLG-001 already asks for a cut to no more words than the voice can say in the runtime, that finding stands for this one and TIM-008 stays quiet. Voice that fills the runtime wall to wall leaves no room for sound, so the sum of `est_duration_s` is also read against the silence the cues plan (`references/cues.md`).

## Measured seconds replace estimates

A voice file is measured with the command below, never with the settings of the request:

```bash
ffprobe -v error -show_entries format=duration -of csv=p=0 <file>
```

`dramakit package measure-voice <package> <folder>` does it for every line that has a file `<folder>/<line id>.<wav|mp3|flac|m4a|ogg|opus|aac>` and writes the length to `narration[].measured_duration_s`, to a millisecond; a line with no file is listed and exits 1. The estimate stays as the plan: TIM-007 and TIM-006 judge `measured_duration_s` where a line has one, and their finding says which figure it used. Where a line has no measured length the words at the tempo of the row are used. The mean tempo of a voice is right on average and wrong per line (three narrated episodes with one cloned voice ran 2.41, 2.61 and 2.34 words per second, a line spreading about 30 % either side; one ran 9.31 s against an estimate of 7.0 s), so a narrated film is measured before its shots are timed (UNTESTED as a way to avoid the retime).

The figure of a hand measurement with `ffprobe` goes in the same field. An MP3's stated length can exceed its decoded length by tens of milliseconds (`fal-assets`). When two or more measured lines differ from their estimates by more than the mean error of the row, the rate does not describe the chosen voice: the user is told, and the row is not edited here.

## Sources

- `dramakit rates show tempo.eleven_v3`, `speed.elevenlabs_setting`, `speed.design_wall`, `lipsync.words_per_15s`; `dramakit data show profile eleven_v3` and the generator rows named above.
- The counting rule and the formulas: the output of `dramakit view <package> audio` and of TIM-007, TIM-008, TIM-015 and DLG-008 on a copy of a contract example cut to the audio stage, read on 2026-10-29 (`references/worked-example.md`).
- The aim ratios are derived from the evidence note of `tempo.eleven_v3` and are this skill's own reading.
- The voice-over lead: `dramakit data show family sound`; a manifest export of a copy of `harbour-morning` with its voice-over moved to `s03`, the shot that opens the second scene, wrote `lead_s` 0.25 on the voice stem (2026-11-05).
