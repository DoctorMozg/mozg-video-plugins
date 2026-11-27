# Worked example

<!-- toc:start -->

## Contents

- The start
- Open the run, read the numbers, map the voice
- The first narration
- Fit the seconds
- The cues
- The overlays
- Check
- Judge
- Gate, audition and hand-over
- What the run showed

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

One run of the Core Process on a 30 s piece, with the printed output of the commands that matter, paths shortened: `<task>` is `.mz/task/2026_10_29_drama_audio_night_bakery`, and the package is `NightBakery/drama/package.json`. The earlier skills were not run: the package was prepared by hand to the state they leave, and the script edits and the brief field that `drama-script` and `drama-brief` handle in this run were made by hand and are marked. The judge was the writer, because no subagent could be started. Every story detail is invented for this example. The run was made on 2026-10-29. The output below keeps what holds from one version to the next: the findings, which checks were skipped, the exit status. A later run is compared on those, and the `checks:` summary line is left out.

## The start

The brief says `generated`, `narrative`, 30 s, 9:16, tone "dry, tender", `text_mode` `balanced`, `voice_profile` `eleven_v3@1`, `image_profile` `nano-banana-pro@1`, one claim ("No real bakery or brand is named."), and a constraint "Captions on, for viewers who watch without sound." The cast is Nell (voice Rachel, "dry, warm, a little hoarse") and the baker (voice Roger, "low, dry, a little tired"). There are six shots of 4, 7, 4, 5, 6 and 4 s, each placing the baker and the peel it lists in its `staging`; s06 is `speech_lipsync` with `speech_ref` `line_baker`, the other five are `ambience`. `narration`, `audio_cues` and `overlays` are `[]`, and `tail.provenance` is `{}` because the seal belongs to `drama-package`. The spoken lines of the script: two voice-overs of Nell on an answering machine, and one line of the baker at the end.

## Open the run, read the numbers, map the voice

```text
$ dramakit health
[ok  ] rules file: ...
...                                                                     (exit 0, no fail line)
$ dramakit check NightBakery/drama/package.json --stage shots
no findings                                                             (exit 0)
$ dramakit gates NightBakery/drama/package.json
night-bakery: 30 s, generated; the row up to 30 s asks 2 questions
    G1+G2     asked by drama-bible; drama-brief and drama-story ask nothing
    G3+G4+G5  asked by drama-package; drama-script, drama-shots and drama-audio ask nothing   (exit 0)
$ grep -nE '^G3' "$(grep -lx 'Project: night-bakery' .mz/task/*_drama_script_*/state.md | sort -V | tail -n 1)"
14:G3: merged into G3+G4+G5 (runtime_s 30)                              (exit 0)
$ grep -nE '"(mode|family|runtime_s|text_mode|wordless|voice_profile|music_profile|youngest_viewer_age|song)"' NightBakery/drama/package.json
5:    "mode": "generated",
6:    "family": "narrative",
7:    "runtime_s": 30,
15:    "text_mode": "balanced",
18:    "voice_profile": "eleven_v3@1",                                   (exit 0)
```

`wordless`, `music_profile`, `youngest_viewer_age` and `song` did not print: they are absent. The G4 line says that `drama-package` asks it, merged into G3+G4+G5, so this skill asks nothing. The run state is created (`Phase: 1`).

The numbers, each read from a row in this run (`rates show tempo.eleven_v3`, `lipsync.words_per_15s`, `subtitles.cps_adult`; `data show profile eleven_v3`, `seedance-2.5/audio_min_s`, `lipsync_cap_s`, `clip_window`), and put in chat:

```text
Voice: eleven_v3@1, 2.584 words a second (band 1.81 to 4.17; the row's note: a line errs by 24% of its time on average, from -30% to +61%). No speed is sent, and TIM-007 holds a line to the natural tempo.
Aim: ratio at or under 0.76; from 0.76 to 1 fits only at the pooled rate and is named at the gate; above 1 goes back.
Tags: 1 to 3 a line; no SSML break. Default voice Rachel.
Lip-sync: voice file of 1.8 s at least (5 words), 30.2 s at most; 16 to 20 words in 15 s (5 words in 4 s). Clip window 4 to 30 s.
Captions: 42 characters a row, 2 rows, 20 characters a second (no young viewer is set).
```

The map of the voice, from the script:

| Shot | Script line                                                                                                          | Speaker   | Channel      | `audio_content`  | `speech_ref` |
| ---- | -------------------------------------------------------------------------------------------------------------------- | --------- | ------------ | ---------------- | ------------ |
| s02  | "It's your sister. Is Dad's peel still on that wall? You want me back, and you can't ask. So I'm asking." (21 words) | Nell V.O. | `voice_over` | `ambience`       | none         |
| s04  | "I'm coming at six. Keep one warm." (7 words)                                                                        | Nell V.O. | `voice_over` | `ambience`       | none         |
| s06  | "Door's open, Nell." (3 words)                                                                                       | baker     | `lip_sync`   | `speech_lipsync` | `line_baker` |

s01, s03 and s05 have no line and get no segment. Both speakers have a voice.

## The first narration

Three records, `text` copied from the script, one tag each, `est_duration_s` from the words over 2.584:

```text
{"id": "line_nell_1", "shot_id": "s02", "speaker_ref": "nell", "delivery_mode": "voice_over", "tts_text": "[tired] It's your sister. Is Dad's peel still on that wall? You want me back, ... So I'm asking.", "est_duration_s": 8.1}
{"id": "line_nell_2", "shot_id": "s04", "speaker_ref": "nell", "delivery_mode": "voice_over", "tts_text": "[warm] I'm coming at six. Keep one warm.", "est_duration_s": 2.7}
{"id": "line_baker", "shot_id": "s06", "speaker_ref": "baker", "delivery_mode": "lip_sync", "tts_text": "[quietly] Door's open, Nell.", "est_duration_s": 1.2}
$ dramakit check NightBakery/drama/package.json --stage audio
narration[0].tts_text  warning  TIM-007  The line line_nell_1 takes 8.13 s to say in a shot planned at 7 s, a ratio of 1.16 against a limit of 1
    fix (creative): Cut the line to 18 words or fewer, or plan the shot at 9 s or more.
narration[2].est_duration_s  error  TIM-016  The lip-sync line 'line_baker' runs about 1.2 s, under the 1.8 s that seedance-2.5 takes of a voice.
    fix (creative): Lengthen the line to 1.8 s or more, join it to the line beside it, or deliver it as a voice-over.
2 findings: 1 error, 1 warning, 0 info                                  (exit 1)
```

The check names two lines: the overrun of the first and the short voice of the baker's. It does not say how much room the other lines have. This is the point where it is tempting to fix those two and stop.

## Fit the seconds

`dramakit view NightBakery/drama/package.json audio` prints the sound plan and the table of the voiced lines (the columns Speaker and Voiced text are left out here):

```text
| Line        | Shot | Mode       | Words | Seconds, pooled / slow end | Written | Window | Ratio, pooled / slow end | In script | Lip-sync room                                              |
| line_nell_1 | s02  | voice_over | 21    | 8.1 / 11.6                 | 8.1     | 7 s    | 1.16 / 1.66              | yes       |                                                            |
| line_nell_2 | s04  | voice_over | 7     | 2.7 / 3.9                  | 2.7     | 5 s    | 0.54 / 0.77              | yes       |                                                            |
| line_baker  | s06  | lip_sync   | 3     | 1.2 / 1.7                  | 1.2     | 4 s    | 0.29 / 0.41              | yes       | 3 of 5 words, fits; 1.2 s against the 1.8 s minimum, UNDER |
```

Two lines are wrong. `line_nell_1` runs 8.1 s in 7 s, which TIM-007 flagged. `line_baker` is 1.2 s against a floor of 1.8 s, which TIM-016 flagged, and the export would refuse the plan for it. Both lines go back to `drama-script`, with the numbers and the room that the other voiced shots have at the aim (`planned_s x 2.584 x 0.76`, rounded down: 9 words in s04):

```text
Back to drama-script: (1) line_nell_1 on s02 (7 s) takes 8.1 s, 21 words, ratio 1.16; it fits the aim with 13 words or fewer, or from 0.76 to 1 with up to 18.
Alternatively drama-shots plans s02 at 9 s (ratio 0.90, fits only at the pooled rate), taking 2 s from s05; the aim would need 11 s, and the other shots can give 3 s at most (down to the 4 s clip minimum).
(2) line_baker on s06 (4 s, lip-sync) is 3 words, 1.2 s; TIM-016 asks for 1.8 s at least, which is 5 words, and DLG-008 allows 5 in this shot.
Room at the aim in other voiced shots: s04 9 words (now 7).
```

*By hand, in place of `drama-script`; the shot keeps its 7 s and the words are cut.* A first cut to 13 words, the count that fits the aim, left the script at 23 spoken words, and the script stage said:

```text
script.fountain  warning  DLG-001  The script speaks 46.0 words per minute, below the 60 that the balanced band of the narrative family allows
    fix (creative): Add dialogue to reach 30 words or more, or declare visual_first as the text mode.
```

A cut moves words out of a text mode's band. The answer is the middle road: line 1 keeps 16 words (ratio 0.88, named at the gate), line 2 takes two words (9 words, room used), and the baker's line gets "Come in." (5 words). The three edits, and the hash and word count recorded the way `drama-script` records them:

```text
- It's your sister. Is Dad's peel still on that wall? You want me back, and you can't ask. So I'm asking.
+ It's your sister. Is Dad's peel still on that wall? You can't ask. So I'm asking.
- I'm coming at six. Keep one warm.
+ I'm coming at six. Keep one warm for me.
- Door's open, Nell.
+ Door's open, Nell. Come in.
$ dramakit script fill NightBakery/drama/package.json
night-bakery: filled script.sha256 and script.words (sha256 95edbf5e3927..., 127 words)
anchors: all 3 beats are found in script.fountain, in order            (exit 0)
$ dramakit check NightBakery/drama/package.json --stage script
no findings                                                             (exit 0)
```

The three records are rewritten from the new script (`text` word for word, `tts_text` with the same tag, `est_duration_s` from the words), and the view runs again:

```text
| Line        | Shot | Mode       | Words | Seconds, pooled / slow end | Written | Window | Ratio, pooled / slow end | In script | Lip-sync room                                              |
| line_nell_1 | s02  | voice_over | 16    | 6.2 / 8.8                  | 6.2     | 7 s    | 0.88 / 1.26              | yes       |                                                            |
| line_nell_2 | s04  | voice_over | 9     | 3.5 / 5.0                  | 3.5     | 5 s    | 0.70 / 0.99              | yes       |                                                            |
| line_baker  | s06  | lip_sync   | 5     | 1.9 / 2.8                  | 1.9     | 4 s    | 0.48 / 0.69              | yes       | 5 of 5 words, fits; 1.9 s against the 1.8 s minimum, fits |
```

`line_nell_1` stands at 0.88: it fits only if the voice runs at the pooled rate or faster, which the gate message says. `line_baker` is at the floor and at the budget, 5 words in a 4 s shot, so a slow take can still come in under 1.8 s: that is a risk of the shot, named at the gate too.

## The cues

Two cues. The timer is a sound that decides what the baker does next (beat b2 is carried by sound); the bed starts where the turn does, at 15 s, in timeline seconds. The bed is first written without its `source`, and the check says so before any export is tried:

```text
$ dramakit check NightBakery/drama/package.json --stage audio
audio_cues[1].source  warning  SND-010  The music cue cue_bed names no source, so no request composes it and the stem it plans has no file.
    fix (creative): Set the source: generate to have the music composed, user or library for a file that someone supplies (with its file).
1 finding: 0 errors, 1 warning, 0 info                                  (exit 0)
```

Both cues get `source` written, and the check is silent:

```text
{"id": "cue_timer", "kind": "sfx", "shot_id": "s03", "intent": "a kitchen timer rings twice, loud in the quiet room", "intensity": 3, "duck_priority": 2, "source": "generate"}
{"id": "cue_bed", "kind": "music", "range_s": {"start_s": 15, "end_s": 30}, "intent": "a slow warm piano bed that stays under every voice", "intensity": 1, "duck_priority": 1, "source": "generate"}
```

The first dry export is refused, and nothing is written:

```text
$ dramakit package export NightBakery/drama/package.json --generation-plan <task>/plan_r1.json
did not write <task>/plan_r1.json: the generation plan of night-bakery cannot be made (1 problem)
brief.music_profile: the brief names no music profile, so the plan cannot compose 1 music cue
left out audio_cues[0]: the video request of shot s03 makes the sound with the picture   (exit 1)
```

`check --stage audio` had said nothing about this, while `dramakit check <package> --group package` names it as PKG-006 at `brief.music_profile`. The field belongs to `drama-brief`: "Back to drama-brief: `brief.music_profile` is not set and `cue_bed` is a generated music cue (3 to 600 s, instrumental). The profile in the data pack is `eleven_music_v2.5@1`." *By hand, in place of `drama-brief`: the field is set.* The export again, and the proof that the timer reaches a video prompt:

```text
$ dramakit package export NightBakery/drama/package.json --generation-plan <task>/plan_r1.json
wrote <task>/plan_r1.json: the generation plan of night-bakery, 12 requests (6 video, 2 image, 3 speech, 1 music)
left out audio_cues[0]: the video request of shot s03 makes the sound with the picture   (exit 0)
$ grep -o 'Audio: [^"]*' <task>/plan_r1.json
Audio: the natural ambience of the setting, no music. Ending state: the baker presses play.
Audio: the natural ambience of the setting, no music. Ending state: he faces the peel.
Audio: a kitchen timer rings twice, loud in the quiet room, no music. Ending state: the timer is ringing.
Audio: the natural ambience of the setting, no music. Ending state: the peel is in his hands.
Audio: the natural ambience of the setting, no music. Ending state: the loaves stand on the bench.
Audio: @Audio1 carries the voice of the baker; preserve its spoken voice and timing, with precise lip articulation and continuous natural micro-expressions. Add no music. Ending state: the phone is at his ear.   (exit 0)
```

The `left out` line says someone else makes the timer, and the third `Audio:` line shows who: it holds the intent of `cue_timer`, on a shot written `ambience`. The music request is `elevenlabs/music/v2.5` with `music_length_ms` 15000 and `force_instrumental` true. The three speech requests carry the tagged text, the voice of the speaker (Rachel, Rachel, Roger) and `language_code` `en`.

## The overlays

The brief asks for captions. Rows break at sentences, at 42 characters or fewer, and a caption holds two rows. `line_nell_1` has four sentences (17, 33, 14 and 14 characters), so it is two captions with their own ranges, the second starting after its first ten words at 4 + 10 / 2.584 = 7.9 s; the other two lines are one caption each, equal to their line, so the voice times them:

```text
{"id": "cap_nell_1a", "kind": "caption", "shot_id": "s02", "rendered_in": "post", "text": "It's your sister.\nIs Dad's peel still on that wall?", "range_s": {"start_s": 4.0, "end_s": 7.9}}
{"id": "cap_nell_1b", "kind": "caption", "shot_id": "s02", "rendered_in": "post", "text": "You can't ask.\nSo I'm asking.", "range_s": {"start_s": 7.9, "end_s": 10.2}}
{"id": "cap_nell_2", "kind": "caption", "shot_id": "s04", "rendered_in": "post", "text": "I'm coming at six.\nKeep one warm for me."}
{"id": "cap_baker", "kind": "caption", "shot_id": "s06", "rendered_in": "post", "text": "Door's open, Nell.\nCome in."}
```

The speeds, from the Overlays table of the view, and where the manifest puts the captions:

```text
| id          | kind    | shot_id | range_s       | Characters | Seconds shown | Characters a second |
| cap_nell_1a | caption | s02     | 4 to 7.9 s    | 51         | 3.9           | 13.1                |
| cap_nell_1b | caption | s02     | 7.9 to 10.2 s | 29         | 2.3           | 12.6                |
| cap_nell_2  | caption | s04     |               | 40         | 3.5           | 11.4                |
| cap_baker   | caption | s06     |               | 27         | 1.9           | 14.2                |
$ dramakit package export NightBakery/drama/package.json --assembly-manifest <task>/manifest_r1.json
wrote <task>/manifest_r1.json: the assembly manifest of night-bakery, 6 shots, 4 stems, 4 cues
left out audio_cues[0]: the video of shot s03 carries the sound with the picture   (exit 0)
{"cue_id": "cap_nell_1a", "kind": "caption", "shot_id": "s02", "start_s": 0, "end_s": 3.9, "timing_source": "manual"}
{"cue_id": "cap_nell_1b", "kind": "caption", "shot_id": "s02", "start_s": 3.9, "end_s": 6.2, "timing_source": "manual"}
{"cue_id": "cap_nell_2", "kind": "caption", "shot_id": "s04", "stem_id": "line_nell_2", "speaker_id": "nell", "start_s": 0, "end_s": 3.5, "timing_source": "estimate"}
{"cue_id": "cap_baker", "kind": "caption", "shot_id": "s06", "stem_id": "line_baker", "speaker_id": "baker", "start_s": 0, "end_s": 1.9, "timing_source": "estimate"}
```

Every cue keeps its `shot_id`, which is the proof that no range left its window (TIM-014 is silent for the same reason). The four stems of the manifest are the three voices and the music bed, with `offset_s` 15 and `duck_priority` 1; the stem of `line_baker` carries `lip_sync: true`. The run of 2026-10-29 wrote the bed 2 and the timer 1, and its voice stems carried no number; the values above follow the ducking order of `references/cues.md`, under which the exporter gives each voice stem 3, one above the timer, so the bed dips under `line_nell_2`, the one voice-over in its range; the number on `line_baker`, a lip-sync line, does nothing (`references/cues.md`, Ducking).

## Check

```text
$ dramakit check NightBakery/drama/package.json --stage audio --strict
no findings                                                             (exit 0)
skipped PKG-013 package.song_runtime: the brief records no song
skipped PKG-017 package.cue_files: no audio cue names a file
skipped SND-011 plan.cue_files_named: the package has no audio cue from the user or the library
...
$ dramakit check NightBakery/drama/package.json --group package
no findings
skipped PKG-005 package.profile_revisions: the provenance records no profile revisions to compare with the brief   (exit 0)
$ dramakit package export NightBakery/drama/package.json --generation-plan <task>/plan_r1.json
dramakit package export: <task>/plan_r1.json exists, and an export never replaces a file   (exit 3)
```

Every `skipped` line is read; the skipped checks here have nothing to measure in this piece (no song, no cue file, no second act). The group check is clean on `narration`, `audio_cues` and `overlays`, and its one skipped check that matters here is the seal's. After any later edit the exports go to fresh paths (`plan_r2.json`).

## Judge

`dramakit rules list --skill drama-audio --check reviewer` lists SND-005, SND-008 and SND-009, and `dramakit review plan <package> --skill drama-audio` says that the pass judges those three with one judge run at 30 s. The files of the judge are written by the review commands of `references/judgement.md`:

```text
$ dramakit review view NightBakery/drama/package.json <task>/judge
$ dramakit review rules SND-005,SND-008,SND-009,PKG-010 <task>/judge/rules.txt
$ ls <task>/judge
audio.txt  rules.txt  script.txt  view.json                            (exit 0)
```

No subagent could be started, so the writer read `audio.txt`, `rules.txt` and `script.txt` in a separate step with the rule rows of the skill in view, and the table says so:

```text
Judged: 5 holds, 0 warning, 0 info, 0 not applicable; judged by the writer, not independent.
```

| Rule            | Result       | Quoted line                                                                                 | Field and condition read                                                                                                                   |
| --------------- | ------------ | ------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------ |
| SND-005         | holds, close | "[tired] It's your sister. Is Dad's peel still on that wall? You can't ask. So I'm asking." | narration[0].tts_text: four sentences of one thought each, 6.2 s in the 7 s of s02 (ratio 0.88); breathable, close to the slot             |
| SND-009         | holds        | "[warm] I'm coming at six. Keep one warm for me."                                           | `brief.tone` is "dry, tender"; the warm tag fits the wording and the voice of Nell, "dry, warm, a little hoarse"                           |
| SND-004 tag fit | holds        | "[quietly] Door's open, Nell. Come in."                                                     | the voice of the baker is "low, dry, a little tired"; a quiet tag contradicts neither the voice nor the line                               |
| SND-008         | holds        | "a kitchen timer rings twice, loud in the quiet room"                                       | beat b2 (10 to 20 s) is carried by sound; `cue_timer` sits on s03 (11 to 15 s) and decides what the baker does next                        |
| PKG-010         | holds        | none                                                                                        | no figure, date, comparison or product in 3 lines and 4 captions; `brief.claims` holds "No real bakery or brand is named.", none breaks it |

Every quote is found in the package (`grep -nF -- "<quote>" NightBakery/drama/package.json` printed one line each, exit 0). The listen is queued, because reading is not hearing, and a second add is refused:

```text
$ dramakit queue add NightBakery/drama/review_queue.md --plugin dramaturgy --check "Listen to the voiced lines at the planned pace and mark any tag spoken aloud or any line that trips" --affects SND-005 SND-009
Q1  dramaturgy  open
    Listen to the voiced lines at the planned pace and mark any tag spoken aloud or any line that trips
    affects: SND-005, SND-009      (exit 0)
dramakit: that check is already open as Q1: 'Listen to the voiced lines at the planned pace and mark a...'   (exit 2)
```

## Gate, audition and hand-over

At 30 s the G4 line says that `drama-package` asks, so nothing is asked here. The message, built from the re-read package, with the sound plan pasted as `dramakit view <package> audio` printed it:

```text
G4 - sound plan for night-bakery (30 s, narrative, generated)

# night-bakery: audio
Wordless: no. 3 voiced lines, 2 cues, 4 overlays.

## Sound plan

| Shot | Starts | Runs | Sound | Voiced line | Cues | Overlays |
| -- | -- | -- | -- | -- | -- | -- |
| s01 | 0 s | 4 s | ambience |  |  |  |
| s02 | 4 s | 7 s | ambience | line_nell_1 (nell, voice_over, 6.2 s) |  | cap_nell_1a (caption, 4 to 7.9 s); cap_nell_1b (caption, 7.9 to 10.2 s) |
| s03 | 11 s | 4 s | ambience |  | cue_timer (sfx, generate) |  |
| s04 | 15 s | 5 s | ambience | line_nell_2 (nell, voice_over, 3.5 s) | cue_bed (music, generate, 15 to 30 s) | cap_nell_2 (caption) |
| s05 | 20 s | 6 s | ambience |  |  |  |
| s06 | 26 s | 4 s | speech_lipsync | line_baker (baker, lip_sync, 1.9 s) |  | cap_baker (caption) |

(the voiced lines, cues and overlays tables follow, unchanged)

Checks: no findings; skipped: CHR-011, CHR-023, DLG-013, PKG-011, PKG-013 to PKG-015, PKG-017, PKG-018, PKG-021, SCR-012 to SCR-014, SCR-034 to SCR-036, SHT-003, SHT-016, SHT-017, SHT-024, SHT-025, SHT-033, SHT-040, SHT-041, SHT-045, SHT-048 and SND-011, each because this piece has nothing for it to measure; PKG-005, no seal yet.
Seconds: 30 spoken words = 11.6 s of voice in 30 s (row tempo.eleven_v3); tightest ratio 0.88 on line_nell_1; 0 lines above 1, 1 line above the aim 0.76.
Voices: nell = Rachel, baker = Roger; default voice for: none.
Lip-sync: line_baker on s06, 1.9 s against a floor of 1.8 s; that the voice drives the mouth is UNTESTED.
Sound: cue_timer (sfx, generate), cue_bed (music, generate); made with the picture: cue_timer; to be supplied: none.
Captions: 4 overlays, the fastest 14.2 characters a second; youngest viewer age: not set.
Left out by the dry export: audio_cues[0]: the video request of shot s03 makes the sound with the picture.
Judged: 5 holds, 0 warning, 0 info, 0 not applicable; judged by the writer, not independent.
(the five rows of the judge table above, unchanged)
Open items: none.
Human checks waiting: Q1, listen to the voiced lines for a tag spoken aloud or a line that trips.
Waivers: none
Assumptions: runtime row up to 30 s; 2.584 words a second is the pooled rate of 14 lines and a line errs by 24% on average; the aim 0.76 is derived from that and UNTESTED on a heard take; line_nell_1 at 0.88 and line_baker at the floor fit only at that rate.
G4 merges into G3+G4+G5 at this runtime. Approval comes at the end of drama-package.
Next: drama-package.
```

The audition is for per-act runs, so there is none here. The run state ends as below, and the `grep` that `drama-package` runs on it finds the gate line:

```text
$ grep -nE '^(G[0-9]|Verdict:|Open:|Queue:|Project:)' <task>/state.md
7:Project: night-bakery
13:G4: merged into G3+G4+G5 (runtime_s 30)      (exit 0)
```

The hand-over:

```text
Audio stage done for night-bakery.
Package: NightBakery/drama/package.json (narration 3 lines, audio_cues 2, overlays 4).
Checks: no findings. Judged: 5 holds, 0 warning, 0 info. Gate: merged into G3+G4+G5.
Audition: not run. Open items carried: 0, listed in the run state. Human checks waiting: 1, in the review queue.
Next: drama-package.
```

## What the run showed

- The first check named the overrun of one line (TIM-007) and the short voice of another (TIM-016). The view showed both, and how much room each line has, which no check reports, so the view runs before the cues are written.
- A cut that fits a shot can pull the script under the density band of its text mode (DLG-001). The hand-back lists the room in the other voiced shots, so the words can move and not only go.
- A cue the export would drop is SND-010's finding before any export; the `left out` line is printed for it too, but it is the `Audio:` sentence of the shot that proves who makes the sound (`references/cues.md`).
- A refusal about `brief.music_profile` is a hand-back to `drama-brief`, found at the first dry export or at the group check, never at the audio stage.
- UNTESTED in this run: the heard take (pace, tags, lip-sync), the independent judge, and everything that costs money.
- The run predates beds, sync sound and sound that runs past a cut: its sound is a timer on an `ambience` shot and a music cue. `references/cues.md` shows a generated bed, a `sync_sfx` shot and a voice-over lead on copies of the contract example, run on 2026-11-05.
