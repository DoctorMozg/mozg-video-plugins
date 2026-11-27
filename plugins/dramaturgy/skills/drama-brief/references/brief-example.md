# Worked examples

<!-- toc:start -->

## Contents

- A generated brief: the paper boat
- A footage brief: the sourdough recap
- A music video: the lantern song
- What the three show

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`. The three runs were made on 2026-10-25 and their commands were run as written, except `dvr-transcribe` (no model was at hand). On 2026-10-29 the three briefs were checked again: each passes `dramakit brief missing` and `dramakit check ... --stage brief` (the footage brief with `--files`), and each `brief.md` below is the output of `dramakit view`. The user's answers were simulated, because the run had no `AskUserQuestion` tool. Rows that checks read are named and never quoted, so no number below is a value to copy. The runs were made while `seedance-2.5@1` was the only generator profile, so each brief names it; a new brief is offered `h3-max@1` (`interview.md`, 'The generator'), and its `resolution` is read from the tiers of that generator. The runs were also made before the film folder: the commands below name the package where a new brief writes it, `<film>/drama/package.json`, and the excerpts carry no `film_folder` line, which a new brief sets to `..`. They came before `brief missing` asked `palette` as well, so the two generated briefs hold no `palette` line; a new generated or mixed brief writes one, `colour` unless the film is black and white by design (`interview.md`, 'The palette'). The same holds for `style_family`, asked from contract 0.10.0: a new generated or mixed brief writes the family of the medium its style line names (`interview.md`, 'The style family').

## A generated brief: the paper boat

The request:

> Make a 45 s video for my kids' bedtime channel. A paper boat leaves a bathtub, floats across the garden after the rain and reaches the sea, while a grandfather tells his granddaughter how he folded it. Vertical, for YouTube Shorts. The little ones are about 4.

Stock was taken in one message: runtime, platform and age were settled; the family `narrative`, the template `one-act@1` and the generator `seedance-2.5@1` were proposed from the data; the feeling at the end, what must not appear and speech were open. The user answered "sleepy and safe, no thunder, nothing dark", then in the one `AskUserQuestion` call picked "Nothing spoken" and "About 4", and left tone and style to the assistant.

The first draft of the idea, written as a chain of changes, had findings on the PKG-009 checklist:

```text
1. A paper boat leaves the bathtub.
2. It floats across the garden after the rain.
3. A stream carries it to the sea.
4. A grandfather tells his granddaughter how he folded it.
```

| Item               | Reading                                                                                        | Result  |
| ------------------ | ---------------------------------------------------------------------------------------------- | ------- |
| Places             | bathroom, garden, shore: two changes, more than `location_changes_per_minute` pays for at 45 s | finding |
| Backstory in words | clause 4 needs a spoken telling, and "Nothing spoken" removes it                               | finding |
| Beats held         | four clauses, inside the range `beats_per_minute` gives at 45 s                                | holds   |
| Hook               | clause 1 is already a change, so the turn does not wait for `hook_deadline`                    | holds   |

Two fixes went to the user: keep one place and drop the telling, or keep the trip and lengthen the runtime until two place changes are paid for (which also changes the gate case). The user took the first. The chain after the fix:

```text
1. A girl sets a paper boat on a puddle in the garden after the rain.
2. Wind pushes the boat toward the drain.
3. A snail on the kerb blocks the way and the boat turns.
4. The sun comes out and the boat reaches the far edge.
```

Second reading: zero place changes, no backstory, four clauses inside the range, four beats at the generator's `beat_price_s` fit in 45 s, one character in frame against `characters_in_frame_max`. All pass. The cut is recorded in `assumptions` ("idea: ... at the user's choice").

The `brief` in `package.json`:

```json
{
  "mode": "generated",
  "family": "narrative",
  "runtime_s": 45,
  "aspect_ratio": "9:16",
  "resolution": "720p",
  "platform": "youtube_shorts",
  "audience": "children about 4 years old, on a kids' bedtime channel",
  "youngest_viewer_age": 4,
  "idea": "A girl sets a paper boat on a puddle in the garden after the rain. Wind pushes it toward the drain, a snail on the kerb blocks the way, and the sun comes out as the boat reaches the far edge.",
  "outcome": "The little ones feel sleepy and safe when the boat arrives.",
  "tone": "tender, slow: long held shots, soft sound",
  "language": "en",
  "style_line": "Warm lamp light on wet stone, teal and amber, a paper-cut look.",
  "text_mode": "visual_first",
  "wordless": true,
  "structure_template": "one-act@1",
  "generator_profile": "seedance-2.5@1",
  "image_profile": "nano-banana-2.1@1",
  "constraints": [
    "Nothing scary: no thunder, no dark corners.",
    "One place: the garden after the rain."
  ],
  "assumptions": [
    "resolution: 720p chosen by the user at G1 with its price per second of take",
    "tone: tender, slow chosen by the assistant at the user's request",
    "style_line: chosen by the assistant at the user's request",
    "image_profile: nano-banana-2.1@1 chosen by the assistant, the default image profile",
    "music_profile: left out, no music is generated",
    "claims: none, the piece is fiction",
    "idea: the trip from the bathtub to the sea was cut to one place, the garden after the rain, at the user's choice",
    "disclosure: left out, the user will decide at delivery"
  ]
}
```

`dramakit view PaperBoat/drama/package.json brief --out PaperBoat/drama/brief.md` wrote `brief.md`, and `dramakit brief missing` exited 0 with `not asked` lines for `voice_profile` (the piece is wordless), `source_script` and `song`:

```markdown
<!-- generated by dramakit view brief: render it again instead of editing it -->
# paper-boat: brief

## Fields

- mode: generated
- family: narrative
- runtime_s: 45
- aspect_ratio: 9:16
- resolution: 720p
- platform: youtube_shorts
- audience: children about 4 years old, on a kids' bedtime channel
- youngest_viewer_age: 4
- idea: A girl sets a paper boat on a puddle in the garden after the rain. Wind pushes it toward the drain, a snail on the kerb blocks the way, and the sun comes out as the boat reaches the far edge.
- outcome: The little ones feel sleepy and safe when the boat arrives.
- tone: tender, slow: long held shots, soft sound
- language: en
- style_line: Warm lamp light on wet stone, teal and amber, a paper-cut look.
- text_mode: visual_first
- wordless: true
- structure_template: one-act@1
- generator_profile: seedance-2.5@1
- image_profile: nano-banana-2.1@1
- constraints:
  - Nothing scary: no thunder, no dark corners.
  - One place: the garden after the rain.
- assumptions:
  - resolution: 720p chosen by the user at G1 with its price per second of take
  - tone: tender, slow chosen by the assistant at the user's request
  - style_line: chosen by the assistant at the user's request
  - image_profile: nano-banana-2.1@1 chosen by the assistant, the default image profile
  - music_profile: left out, no music is generated
  - claims: none, the piece is fiction
  - idea: the trip from the bathtub to the sea was cut to one place, the garden after the rain, at the user's choice
  - disclosure: left out, the user will decide at delivery

## Gaps

None.
```

`brief.runtime_s` is 45 s, so G1 merged into G2: the view was shown in the chat, the reply said that approval comes with the beats at the end of `drama-bible`, which holds that gate in generated mode, and no `AskUserQuestion` was called. The run state got `G1: merged into G2 (runtime_s 45)`.

`dramakit check ... --stage brief` printed `no findings` and exited 0. Below the `checks:` line stood `skipped PKG-007 vocab.profiles_exist: narration is not written yet: the stage audio (skill drama-audio) writes it`, because the brief names no voice profile and the check waits for the narration, and the standing `skipped PKG-011` line.

## A footage brief: the sourdough recap

The request:

> I filmed my sourdough: two clips (dough_mix.mp4, oven_rise.mp4), a photo of the finished loaf (loaf_after.png) and a recording of the room (room_tone.wav). Make a 15 s Reel that recaps it, vertical, with a voice-over that says what I did. Mention the flour I used. My followers who bake should want to try it.

`dvr-probe --json --origin footage` on the four files exited 1, as expected for a photo and a sound file. `dramakit footage inventory` with `--into` over the package then printed:

```text
inventory_probe.json: dvr-probe inventory, 2 clips, 0 not probed, 2 not footage

clips:
  dough_mix  8 s   30 fps  audio     /abs/dough_mix.mp4
  oven_rise  12 s  30 fps  no audio  /abs/oven_rise.mp4

not footage, so not a clip:
  /abs/loaf_after.png: a still picture
  /abs/room_tone.wav: sound only

into package.json:
  added dough_mix
  added oven_rise
footage of package.json: 2 clips, 2 added
```

The photo and the room recording went into `constraints` by name. The user had a transcript of the first clip; `dramakit footage transcript` listed two segments, and one said "Flour, water, salt, and a spoon of starter." The user was asked in turn 1 whether the video may state it, said yes, and the confirmation went into `assumptions`. The flour brand was asked for too; the user answered "later", so it stayed a gap.

The `footage` block of the package after that run (paths shortened):

```json
[
  {
    "id": "dough_mix",
    "file": "/abs/dough_mix.mp4",
    "duration_s": 8.0,
    "fps": 30.0,
    "has_audio": true
  },
  {
    "id": "oven_rise",
    "file": "/abs/oven_rise.mp4",
    "duration_s": 12.0,
    "fps": 30.0,
    "has_audio": false
  }
]
```

`dramakit view SourdoughRecap/drama/package.json brief --out SourdoughRecap/drama/brief.md` wrote `brief.md`:

```markdown
<!-- generated by dramakit view brief: render it again instead of editing it -->
# sourdough-recap: brief

## Fields

- mode: footage
- family: social
- runtime_s: 15
- aspect_ratio: 9:16
- resolution: 1080x1920
- platform: instagram_reels
- audience: my followers who bake bread at home
- youngest_viewer_age: 18
- idea: A recap of my sourdough, from mixing the dough to the finished loaf, with a voice-over that says what I did.
- outcome: My followers who bake should want to try it.
- tone: calm, proud: like showing a friend, steady hands and unhurried cuts
- language: en
- text_mode: balanced
- wordless: false
- structure_template: recap@1
- voice_profile: eleven_v3@1
- claims:
  - The dough is flour, water, salt and a spoon of starter.
- constraints:
  - Use only the two clips and the after photo.
  - Supplied sound: room_tone.wav (3 s of room tone), set aside by the inventory.
- assumptions:
  - resolution: 1080x1920 chosen by the assistant, the vertical timeline size for the platform
  - structure_template: recap@1 chosen by the assistant, the closest template to a recap of work shown in clips
  - music_profile: left out, no music is generated
  - disclosure: left out, the user will decide at delivery
  - claims: the dough line was read from dough_mix.srt and confirmed by the user
  - claims: [BRIEF GAP: claims - the flour brand to mention is not named]

## Footage

| id | file | duration_s | fps | has_audio |
| -- | -- | -- | -- | -- |
| dough_mix | /abs/dough_mix.mp4 | 8 | 30 | true |
| oven_rise | /abs/oven_rise.mp4 | 12 | 30 | false |

## Gaps

- [BRIEF GAP: claims - the flour brand to mention is not named]
```

Three things to see. `style_line`, `palette`, `style_family`, `generator_profile` and `image_profile` are absent, and `dramakit brief missing` prints them as `not asked` because footage keeps the look, the colour and the medium of its clips and generates nothing, so they need no entry; `music_profile` and `disclosure` are absent and each has its `assumptions` entry. The template `recap@1` names a before-and-after recap of work, which fits a loaf only loosely, so the choice is recorded as the assistant's. The gap marker stands once, in `assumptions`, and the view lists it under Gaps.

The checks of this skill (PKG-007, TIM-004 and PKG-008 with `--files`) found nothing. Without `--files`, PKG-008 is listed as skipped with the reason that the clip files were not looked at. A moved file gave a PKG-008 error that names the clip; a clip with duration 0 gave one too. The PKG-009 table in this run read: three clauses inside the range `beats_per_minute` gives at 15 s; clips total more than `runtime_s`; one voice-over against `speaker_limits`; the first clip shows the dough at once, inside `hook_deadline`.

## A music video: the lantern song

The user brought a 40 s lullaby and its sections. The length came from `ffprobe -v error -show_entries format=duration -of csv=p=0`, which printed `40.000000`, and the stage names from `dramakit data show template song-map@1`. The `idea` is "A paper lantern drifts down a quiet river at night, from the first note of the lullaby to the last." and the `outcome` "The child settles toward sleep by the last note." The song and its sections are the field `brief.song`; the constraints hold only "No lyric is written, transcribed or quoted anywhere."

```json
{
  "file": "/abs/lantern_song.wav",
  "length_s": 40.0,
  "sections": [
    { "name": "intro", "start_s": 0 },
    { "name": "verse", "start_s": 6 },
    { "name": "chorus", "start_s": 16 },
    { "name": "bridge", "start_s": 26 },
    { "name": "outro", "start_s": 32 }
  ]
}
```

Speech was asked as always and the answer was "Nothing spoken", so `wordless` is `true`, `text_mode` is `visual_first` and `voice_profile` is left out, which `dramakit brief missing` prints as `not asked`. The assumptions of that run:

```json
[
  "tone: hushed, slow chosen by the assistant at the user's request",
  "style_line: chosen by the assistant at the user's request",
  "image_profile: nano-banana-2.1@1 chosen by the assistant, the default image profile",
  "music_profile: left out, the song is supplied",
  "claims: none, the piece is fiction",
  "resolution: 720p chosen by the user at G1 with its price per second of take",
  "disclosure: left out, the user will decide at delivery"
]
```

`dramakit check ... --stage brief --files` printed `no findings` and exited 0, with PKG-012, PKG-013 and PKG-014 among the checks that ran: the runtime equals the length of the song, and `ffprobe` measures the file at the length the brief records. Without `--files`, PKG-014 is listed as skipped with the reason that the song file was not looked at. The same package with `runtime_s` 20 gave two warnings: PKG-013, the song cut off before its end, and TIM-004, which names the family range and is the line to quote if a user asks for a shorter cut than the family allows. A `length_s` that is not the length of the file gave a PKG-014 error that names both figures, and so did a missing file. Without `song` it gave `PKG-012 The brief is for a music video and records no song.` and exited 1, with PKG-013, PKG-014 and PKG-015 skipped for the same reason. With `song` and no `sections` it printed `no findings`: the gap `[BRIEF GAP: song.sections - the user gave no section list]` stood in `assumptions` and, through the view, under Gaps in `brief.md`. From the story stage on the same package gives the error PKG-016, so `drama-story` asks for the sections before it maps beats.

The song analysis was tried on a 12 s synthetic song, clicks with a sung tone from 1 to 4.6 s and from 6.2 to 11.4 s, and its tone-only stem, both in `Refs/` (2026-11-05):

```text
$ dvr-analyze-music Refs/song.wav --vocals --stem Refs/vocals.wav --out drama/song-analysis.json
Refs/song.wav: vocal activity heard in Refs/vocals.wav (the stem)
  spans     2: 1.000-4.600, 6.200-11.400 s
  levels    loud voice -15.4 dB, threshold -41.4 dB (rule UNTESTED)

wrote the song analysis to drama/song-analysis.json
$ dramakit brief song drama/package.json --analysis drama/song-analysis.json
{
  "vocal_activity": [
    {
      "from_s": 1.0,
      "to_s": 4.6
    },
    {
      "from_s": 6.2,
      "to_s": 11.4
    }
  ]
}
```

With those two spans pasted, `brief.song` read `{"file": "../Refs/song.wav", "length_s": 12.0, "vocal_stem": {"file": "../Refs/vocals.wav", "sha256": "bbaee197...4355"}, "vocal_activity": [{"from_s": 1.0, "to_s": 4.6}, {"from_s": 6.2, "to_s": 11.4}]}`, the brief check loaded it, and the manifest export carried the stem as `project.vocal_stem`. A brief whose song file had one byte more was refused (exit 2): `the song analysis drama/song-analysis.json measured the song with sha256 c78c68df..., and brief.song.file ../Refs/song_v2.wav has sha256 223799d5...; analyse that file`. Downbeats are left out of this example: Beat This! ran on the clicks, but a click track has no bars, so what it printed says nothing about a song.

The lyric file and the register were tried on scratch copies of the contract example made a music video, each with a two-line LRC file in `Refs/` (2026-11-05):

- `"lyrics_file": {"file": "Refs/lyrics.lrc", "sha256": "63acad1b...4c1f"}` inside `brief.song` loaded, the brief check ran (its one finding was TIM-004 for the 16 s runtime of the copy), and `dramakit view <package> brief` printed the path and the hash on the song line and no word of the file.
- The same object on `brief` itself was refused with exit 2: `brief.lyrics_file is no member of the brief: the words belong to the song, as brief.song.lyrics_file, and a brief without a song has none`.
- Read back, a lyric file outside the film folder was refused (`... outside the film folder ...: put the lyric file inside the film folder and record it again`), and so was the file with one line added (`the lyric file ... has changed since brief.song.lyrics_file.sha256 recorded it ...; record the file again, or bring back the one recorded`).
- `"register": "dreamlike"` loaded and the view printed `- register: dreamlike`; `"solemn"` was refused with exit 2: `brief.register must be one of ['elegiac', 'reverent', 'dreamlike', 'wry', 'urgent'], got 'solemn'`.

The lantern brief above predates the field. Its `hushed, slow` lullaby matches `dreamlike` and would get it as a proposal in the draft; the paper boat's `tender, slow` matches none and keeps no register.

## What the three show

- The idea is judged as a chain of changes before it is written down anywhere, and the failing reading goes to the user with two fixes, not one decision.
- A fact in a clip or a transcript is a claim only after the user confirms it, and a fact the user does not have yet is a gap in both files.
- A question left unanswered is explained in `assumptions` under its own name, so `dramakit brief missing` lists nothing and a later stage can tell "unknown" from "not applicable".
- The idea, the wanted outcome, a supplied script, a song and its lyric file each have a field in the brief, the lyric file as a path and a hash only, so the checks that read them (SCR-035, PKG-012 to PKG-016) find them; none lives in `constraints` or only in the view.
- The same `brief missing` and `view` calls, the same check call and the same gate decision serve all three modes.
