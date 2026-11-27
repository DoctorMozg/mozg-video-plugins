# Modes and gates

<!-- toc:start -->

## Contents

- Footage and mixed
- A wordless piece
- A music video
- Gate by runtime
- The gate message
- Sketches
- Run state
- The audition and its cost question
- Hand-over

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

## Footage and mixed

The brief says `mode: footage`, or `mixed` for a piece with both kinds of shot. Every rule below applies to a shot by its `origin`: a `footage`, `still` or `title` shot follows this section, a `generated` shot follows the other references.

- Voice-over only. A `lip_sync` line on a footage shot passes `check --stage audio` and exports as a voice stem flagged `lip_sync` over the user's own picture, which no voice can sync to (run of 2026-10-29 on a copy of `kitchen-recap`). SND-002 binds generated and mixed briefs only, so no check guards this. Every line of a footage shot is `voice_over`.

- The user's speech comes first. A voice-over line goes on a shot whose clip has no sound (`has_audio` false) or no speech inside the cut. For a clip with a transcript:

  ```bash
  dramakit footage transcript <file>
  ```

  A segment that overlaps the seconds from `in_s` to `out_s` of the shot is speech in the cut. The line moves to another shot, or `drama-shots` is asked for other in and out points, or the line goes. A clip with `has_audio` true and no transcript has unknown speech: the line is not placed on it until the user says what is in it.

- Voices. `brief.voice_profile` must be set for any voiced line, and PKG-007 stops the check with an error when it is not (`drama-brief` sets it). The same run skips SND-003, SND-004, TIM-007 and TIM-015, which bind the voice profile: a skipped check measured nothing, so the `skipped` lines are read at every run. A narrator that `drama-bible` declared (a cast entry with a voice) is named in `speaker_ref`, as in a generated piece. A footage package that declares none leaves `speaker_ref` out: the line is voiced with the default voice of the profile (`dramakit data show profile eleven_v3/default_voice`), and the gate message names it so that the user can ask for another.

- Sound. A generated `sfx` or `ambience` has no video request to ride on in a footage shot, and SND-010 says so: "the sound is never made" (`references/cues.md`, 'Cues the export drops'). The sounds are `library` or `user`, each names its `file` (SND-011), and each intent names what the file holds. The clip's own sound is the sound of the shot; `drama-shots` writes `audio_content` for it.

- Text. The user's recorded speech is captioned from its transcript (`references/overlays.md`, 'Captions of footage speech'); the voice-over lines are captioned like any line.

- `still` and `title` shots. The Resolve conform of this suite places video only, so these shots are black gaps unless the user supplies a clip or places a still by hand. A voice-over line on such a shot is kept and the gap is named at the gate (`drama-package` lists it in its hand-over).

## A wordless piece

`brief.wordless` true orders no spoken line and no voice-over; absent means false. `narration` is `[]`, and the key is still written.

- Sound is the story: cues carry the beats whose `carried_by` is `sound` (`references/cues.md`, 'Sound as drama').
- `brief.text_mode` cannot be `speech_first` for such a piece (the contract says so).
- Overlays are cards and labels only, and only when the brief allows text. A brief that wants no text at all gets `overlays: []`.
- `dramakit view <package> audio` opens with `Wordless: yes` and no voiced line. A narration line with words in a wordless piece is a DLG-013 finding: delete it, and if the story needs words, the brief is wrong and goes back to `drama-brief`.

## A music video

`brief.family` is `music-video` and the template `song-map@1`. The user supplies the track; no lyric is written, transcribed or paraphrased here.

- `narration` is `[]` unless the user asked for spoken words; the track is the voice of the piece.
- The song is `brief.song`: `file`, `length_s` and `sections` (`name` and `start_s`; a section ends where the next one starts, and the last at `length_s`). `grep -n -A30 '"song"' <package>` prints it. A music video without it stops `check --stage audio` with PKG-012, and the fix is `drama-brief`'s, as is a runtime far from the length of the song (PKG-013). `dramakit check <package> --stage audio --files` also finds the file on disk and measures it with ffprobe against `length_s` (PKG-014); without ffprobe on the PATH that one check reports skipped with its reason.
- The song reaches the assembly manifest by itself. The exporter reads `brief.song.file` and writes one `music` stem for it, with the file, its sha256, status ok and the `length_s` of the brief as `duration_s`. The stem is called `song`, or takes the id of the `music` cue that places the song. That cue has `source: user`, runs over the whole runtime and carries the intent and the `duck_priority`; it names no `file`, because SND-011 exempts a user music cue in a piece that records a song. A file named on it would make a second stem beside the song (run of 2026-10-29). A user or library cue with its own `file`, such as a sting, gets a stem of its own, and a `generate` music cue adds a planned stem under the song, which is rarely meant.
- The cut sits on the section boundaries, an instrumental stretch included, which `drama-story` maps to the stage `interlude` (`references/cues.md`, 'Footage and supplied sound'). Shots written `ambience` by `drama-shots` would put generated sound under the song: ask `drama-shots` for `none`.
- `overlays` carry no lyric. A user who wants lyric captions supplies the text and the second of each line.

## Gate by runtime

G4 is the sound gate. `dramakit gates <package>` prints the gates of this package's runtime and the skill that asks each one; a runtime between two rows takes the longer row, and the command, not this text, says which. Read the line that holds G4 and name the case in the first message of the run.

| The line that holds G4 says        | This skill                                                                 |
| ---------------------------------- | -------------------------------------------------------------------------- |
| `G3+G4+G5  asked by drama-package` | merged into G3+G4+G5: show the sound plan, state that `drama-package` asks |
| `G4+G5  asked by drama-package`    | merged into G4+G5: the same                                                |
| `G4 per act  asked by drama-audio` | G4 per act, asked here: this skill runs after `drama-shots` for every act  |

Merged: the gate belongs to the last skill of its set, `drama-package`, so this skill asks nothing. The message holds the sound plan, the checks, the judged table and every open item, and says that approval comes at the end of `drama-package`. The run state gets `G4: merged into G3+G4+G5 (runtime_s 30)` (or `G4: merged into G4+G5 (runtime_s 45)`) and one `G4 open:` line for each open item.

Per act (the G4 line says `per act`): the acts are the rows of `Acts:` in the run state of `drama-script`, copied from the act table of `story.md` and never re-cut here; an act is a number. One act is written, checked, judged and gated before the next begins. The lines, cues and overlays of an act are the ones on its shots (the shots whose `beat_id` belongs to the act) and, for a `range_s`, the ones inside its seconds. The checks run on the package as written so far; TIM-008 reads the whole piece, so a total that only the later acts clear is named in the message. Shots are written before sound, so this skill always runs after `drama-shots` for an act and asks that act's gate, with the shots of the act (the rows of `shots.md`) shown beside the sound; `drama-shots` has written `G4 act <act>: waiting for drama-audio (shots ready)` in its own state. A change that `drama-shots` makes to an approved act afterwards reopens that act's G4, and this skill asks again. The five-gate run ends with G5, asked alone by `drama-package`.

## The gate message

It goes into the message file and onto the review page, and the chat carries the summary (hard rules); then ask. A part that does not apply is left out.

```text
G4 - sound plan for <slug> (<runtime_s> s, <family>, <mode>)          (add: act <act> when per act)

<sound plan>

Checks: <summary line>; skipped: <ids and reasons>.
Seconds: <n> spoken words = <n> s of voice in <runtime_s> s (row tempo.eleven_v3); tightest ratio <n> on <ids>; <n> lines above the aim.
Voices: <voices>; default voice for: <ids>.
Lip-sync: <ids>, each with its line and seconds; that the voice drives the mouth is UNTESTED.
Sound: <ids> by kind and source; made with the picture: <ids>; to be supplied: <ids>.
Captions: <n> overlays, the fastest <n> characters a second; youngest viewer age: <n>, or not set.
Left out by the dry export: <left out lines>.
Judged: <H> holds, <W> warning, <I> info, <N> not applicable (add: judged by the writer, not independent, when no subagent judged).
<judge table>
Open items: <open items>.
Human checks waiting: <human checks>.
Waivers: <waivers>
Assumptions: <assumptions>
Approve commits to: these lines, cues and overlays as shown. A later change reopens G4 and stales the plan and the manifest.
Next: drama-package.
```

A part that does not apply is left out, and `none` stands where a list is empty. A kept judged finding is listed with the waivers. In the merged case the `Approve commits to` line is replaced by `G4 merges into <set> at this runtime. Approval comes at the end of drama-package.` and there is no question.

The sound plan is `dramakit view <package> audio`, run again on the package as it stands and pasted unchanged, not rebuilt from memory. A gate message never carries a number that a command did not print, the seconds and ratios of that view included.

Two gate lines carry a figure that the user may overrule. When `youngest_viewer_age` is set and captions exist: "the children's caption speed applies up to age 12 by the plugin's own choice; a desk search of 2026-10-29 found no source that names the age, so it is UNTESTED". When a line sits between the aims of `references/timing.md`: the ratio and the words that would fit.

Then one `AskUserQuestion` call with exactly two options:

```text
header: G4
question: Approve the sound plan as shown?
options:
  Approve - drama-package starts from these lines, cues and overlays
  Reject  - say what to change; the sound plan is revised and shown again in full
```

When the gate is per act the header reads `G4 act <act>`. On Reject the reason is asked for, the owner of the cause is named (the words go to `drama-script`, the seconds to `drama-shots`, the voices to `drama-bible`, the sound and captions are fixed here), the touched records are repeated through the check and the judgement, and the whole message is shown again. Silence, a subagent's summary and "looks good" typed in chat are not approvals.

## Sketches

Before a per-act page, the act's shots can be sketched, as `drama-package` does at its gate. With `falkit` installed, `dramakit package export <package> --sketch-plan <film>/drama/export/sketches/G4-act<act>-<n>.json` writes one 1K picture request for each generated shot new or changed since the last approval (exit 3: take the next `n`; exit 1 with `no generated shot is new or changed`: nothing to sketch). `falkit estimate --plan` prices it, and one `AskUserQuestion` offers Sketch (the count and the price) or Skip. On Sketch, `fal-run` runs the plan; a plate it starts from is uploaded only with the user's yes. The pictures land in `review/sketches/`, the page shows the newest of each shot, and no export cites them. Without `falkit` the page goes on without sketches, and the summary says so.

## Run state

The state lives in `.mz/task/<task>/state.md`, `<task>` named `<YYYY_MM_DD>_drama_audio_<task_slug>`; on a same-day collision add `_v2` to `<task_slug>`. The first line is `schema_version: 2`.

```text
schema_version: 2
Status: running
Phase: 1
Started: <ISO timestamp>
phase_complete: false
what_remains: [open, numbers, map, narration, fit, cues, overlays, check, judgement, gate, audition, hand-over]
Project: <slug>
Package: <film>/drama/package.json
Runtime row: <row>
Acts: [all]   # per act: the rows of the act table in story.md, e.g. [1: b1-b5, 2: b6-b12]
Audition: <audition>   # per-act runs only
```

`Phase` is the number of the Core Process step of `SKILL.md` in progress. Refresh it and `what_remains` after each step. At the hand-over set `Status: complete`, `phase_complete: true`, `what_remains: []` and add the gate lines under `## Decisions`. `drama-package` collects them with a `grep` for lines that begin with `G4`, so every line begins with it:

```text
## Decisions
G4: merged into G3+G4+G5 (runtime_s 30)
G4 act 2: approved 2026-10-28
G4 open: SND-006, overlays[0].text, 21.8 characters per second stands until drama-shots can give the shot 5 s
G4 kept: SND-009, "I'm coming at six. Keep one warm for me.", the warm tag stays because Nell smiles as she says it, 2026-10-28
```

The lines show the cases side by side: one run writes the merged line, or one `G4 act <act>` line for each act, because no gate set holds G4 alone and whole. In a per-act run the state of `drama-shots` holds `G4 act <act>: waiting for drama-audio (shots ready)` for the same act, and the approved line written here answers it.

## The audition and its cost question

Only when the G4 line of `dramakit gates` says `per act`. An audition is a paid listen to how the dialogue scenes sound, made as voice lines on fal. This skill makes no paid call: it plans the audition and hands it to `fal-assets` of the `fal-media` plugin, which holds the cost cap. The cost question is asked here, once, because the lines and the voices are final at this stage. The status goes to the run state as `Audition: not run`, `planned` or `done`, the one form that `drama-review` and `drama-package` use for it too. The steps:

1. Pick the dialogue scenes: a scene with a `lip_sync` line, or with lines of two or more speakers. List per scene the line ids, the speaker and voice of each, and the characters of each `tts_text`.
1. The audition uses the requests of the plan. The dry export of this run already holds one speech request per line, with the endpoint, the voice, the tagged text and the language of the final voice, so the audition sounds like the result. Hand `fal-assets` the file of the dry export and the list of request ids to price and run; the id of a speech request is the id of its line. A plan of several requests goes on to `fal-plan` and `fal-run`, which offer one step alone with `falkit plan next <file> --step <id>`.
1. Show the plan in chat before any price exists: scenes, lines, voices, the number of requests and the total characters. The price is `fal-assets`' to print (`falkit estimate --plan`, then `falkit budget show`), quoted as it stands; this skill adds no figure of its own and sets no cap.
1. Ask with one `AskUserQuestion` call, header `Audition`, options Approve and Reject, with the figures `fal-assets` printed. Nothing is submitted before the answer Approve. An Approve writes `Audition: planned`; a Reject, or no answer because the tool is denied or unavailable, writes `Audition: not run`, which leaves SND-005 and SND-009 as human checks (`references/judgement.md`, 'The human listen').
1. Files that come back are measured, not trusted: `ffprobe -v error -show_entries format=duration -of csv=p=0 <file>` for each. The measured seconds replace `est_duration_s` (`references/timing.md`), the table and the checks run again, and a line that now overruns its shot goes back through the fitting. The person listens for a tag spoken aloud, a wrong tone and a take that trips on its words, and the result is queued. Set `Audition: done` once the files are measured.

A voice line that has been approved can be the audio reference of its clip: the same request, the same text and the same voice. A finished request is not reused: an identical one is a new take, billed again, which the guard of `fal-run` asks about first (`duplicate_finished`; measured 2026-11-19 on one voice line, $0.0082). The flow of this section has not been run against `fal-assets`: UNTESTED.

## Hand-over

Once the run state says `Status: complete`, send this message, then invoke with the Skill tool the first skill its `Next` line names that runs in this project (`dramakit gates <package>` lists the others under `not run in this project`). Invoke nothing when the run ends `blocked` (a gate left unanswered) or `aborted_by_user`, while a gate still stands on Reject, or when the user said stop; the message alone then ends the run.

The message holds:

```text
Audio stage done for <slug>.
Package: <film>/drama/package.json (narration <n> lines, audio_cues <n>, overlays <n>).
Checks: <summary line>. Judged: <H> holds, <W> warning, <I> info. Gate: merged into <set>, or act <act> approved <date>.
Audition: <audition>. Open items carried: <n>, listed in the run state. Human checks waiting: <n>, in the review queue.
Next: drama-package.
```

The hand-over never says "approved" unless the run state holds an Approve answer. In a per-act run `Next` names `drama-package` after the last act; it asks G5 alone.
