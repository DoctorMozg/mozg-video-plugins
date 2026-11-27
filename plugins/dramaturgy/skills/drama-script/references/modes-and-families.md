# Modes and families

<!-- toc:start -->

## Contents

- Gate by runtime
- Run state
- Hand-over
- Generated mode
- Footage mode
- Mixed mode
- Supplied script
- Wordless pieces
- Families and templates
- English only

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

## Gate by runtime

G3 is the script gate. Gates merge by runtime, and the command prints which skill asks each of them for this package:

```bash
dramakit gates <package>
```

| The line of `dramakit gates` starts with | Who asks                 | G3 in this skill                                                                              |
| ---------------------------------------- | ------------------------ | --------------------------------------------------------------------------------------------- |
| `G3+G4+G5`                               | `drama-package`          | merged: show the script, state that approval comes at the end of `drama-package`, ask nothing |
| `G3`                                     | this skill               | G3 alone                                                                                      |
| `G3 per act`                             | this skill, for each act | G3 per act                                                                                    |

The rows are the runtimes of 30 s, 60 s, 2 min and 5 min, and the first line of the output names the one that applies. A runtime between two rows takes the next longer row (45 s uses the 60 s row), the same reading as `drama-brief` and `drama-story`, and a runtime under 30 s takes the first row. The first message of the run says which row applies.

Merged: the gate belongs to the last skill of its set, `drama-package`, so this skill asks nothing. The message holds the script, the checks, the judged table and every open item, and says that approval comes at the end of `drama-package`. The run state gets `G3: merged into G3+G4+G5 (runtime_s N)` and one `G3 open: <rule>, <quoted line or path>, <why it stands>` line for each open item, which is where the holder reads them (`references/judgement.md`, 'Waivers and open items'). An `info` finding such as SND-007 is named in the message and stays an open item until the user decides at the end of `drama-package`.

Per act: the acts are the ones `drama-story` wrote, the `act` of the beats in the package and the act table under 'Beats' in `story.md` (act, beats, ends on, tension), each act named by its number. They are copied into the run state and named in the first G3 message, never re-cut here. A 5 min piece with no act table, or with a table that disagrees with the `act` of the beats, goes back to `drama-story`. One act is written, checked, judged and gated before the next one begins. The targets are drawn for the whole runtime and split over the acts by their seconds, and an act is held to its share. The checks run on the whole script written so far, so three findings are expected until the last act: SCR-005 on the beats of acts not yet written (no anchor yet), and TIM-009 and DLG-001 while the words are below the floor of the whole runtime (the first half of the worked-example script shows all three). They go into the gate message by rule id and path as "later acts", any other finding is fixed, and none of the three may stand at the last act.

The message below goes into the message file and onto the review page, and the chat carries the summary (hard rules); then the gate asks. The message:

```text
G3 - script for <slug> (<runtime_s> s, <family>, <mode>)          (add: act <act> when per act)

<script.fountain in full>

Checks: <summary line>; skipped: <ids and reasons>.
Words: spoken <n> = <n> a minute (band <low> to <high>); script <n> (allowed <low> to <high>); speakers <n> of <limit>.
Supplied script: none, or the file and hash of brief.source_script and whether SCR-035 found nothing.
Judged: <H> holds, <W> warning, <I> info, <N> not applicable (add "judged by the writer, not independent" when no subagent could be started).
<judge table>
Open items: <open items>.
Waivers and kept findings: <waivers>.
Assumptions: <assumptions>.
Approve commits to: this text word for word. A later change reopens G3 and stales scenes, shots, narration and cues.
Next: drama-shots, then drama-audio.
```

The script is shown whole, and per act the acts written so far. `<waivers>` also lists a kept judged finding, with the rule, the quoted line, the user's reason and the date. `<assumptions>` names the row used between two rows, any figure no data row holds and a check with nothing to measure. An `info` finding that stays, SND-007 for one, is an open item.

Then one `AskUserQuestion` call with exactly two options:

```text
header: G3
question: Approve the script as shown?
options:
  Approve - drama-shots starts from this text, and drama-audio follows it
  Reject  - say what to change; the script is revised and shown again in full
```

On Reject the user's reason is asked for, the script is revised, the fields, the check and the judgement are repeated for the touched lines, and the whole script is shown again; until the Approve the run state holds `G3: rejected <date>: <reason>` (`G3 act <name>: rejected <date>: <reason>` per act). In the merged case the "Approve commits to" line is replaced by `G3 merges into G3+G4+G5 at this runtime. Approval comes at the end of drama-package.` and there is no question. Silence, a subagent's summary and "looks good" typed in chat are not approvals.

## Run state

The state lives in `.mz/task/<task>/state.md`; on a same-day collision add `_v2` to `<task_slug>`. The first line is `schema_version: 2`.

```text
schema_version: 2
Status: running
Phase: 1
Started: <ISO timestamp>
phase_complete: false
what_remains: [targets, draft, fields, check, judgement, gate]
Project: <slug>
Package: <film>/drama/package.json
Script: <film>/drama/script.fountain
Runtime row: <row>
Acts: [all]   # at 5 min the rows of the act table in story.md, e.g. [1: b1-b5, 2: b6-b12]
```

`Phase` is the number of the Core Process step of `SKILL.md` in progress, 1 to 9. Refresh it and `what_remains` after each step. At the hand-over set `Status: complete`, `phase_complete: true`, `what_remains: []` and add one of these gate lines under `## Decisions`:

```text
## Decisions
G3: merged into G3+G4+G5 (runtime_s 30)
G3: approved 2026-10-25
G3 act 2: approved 2026-10-25
G3: rejected 2026-10-25: the ending explains the joke
```

A waiver (written by `dramakit review decide`) is listed there too, with the rule id, the path, the user's reason and the day. Each open item is a `G3 open: <rule>, <quoted line or path>, <why it stands>` line, and a judged finding that the user keeps becomes a `keep` decision of `dramakit review decide` and a `G3 kept: <rule>, <quoted line or path>, <the user's reason>, <date>` line.

## Hand-over

Once the run state says `Status: complete`, send this message, then invoke with the Skill tool the first skill its `Next` line names that runs in this project (`dramakit gates <package>` lists the others under `not run in this project`). Invoke nothing when the run ends `blocked` (a gate left unanswered) or `aborted_by_user`, while a gate still stands on Reject, or when the user said stop; the message alone then ends the run.

The message is the run state's gate line, the findings summary and the line below; the gate message above carries the same `Next` line.

```text
Next: drama-shots, then drama-audio.
```

## Generated mode

Everything in `SKILL.md` and the other references is written for `brief.mode: generated`. The cast comes from `drama-bible`, the cues match it (CHR-001 and CHR-003 are skipped at this stage, so the writer compares them by hand: `references/checks.md`, 'Silent passes'), the speech band binds (DLG-001), the lip-sync words are weighed once `drama-audio` has written the narration (DLG-008), and SCR-002 applies. Lint with `--mode generated`.

## Footage mode

`brief.mode: footage`: the script is the spine of an edit made of the user's clips. It is built from the package's `footage` clips and their transcripts, and nothing in it is invented about the footage.

1. Read the material first. The clips are the `footage` entries of the package (`id`, `file`, `duration_s`, `has_audio`, `transcript_ref`, `tags`), and `dramakit footage transcript <file>` lists the segments and times of each transcript (SRT, WebVTT or `dvr-transcribe` JSON). A clip with no `transcript_ref` has unknown speech: nothing is quoted from it.
1. Quoted speech is copied from a transcript segment exactly. A quote that is in no segment is an invention. No rule of the registry checks this, so the writer does: for each quote, `grep -nF "<quote>" <file>` prints the segment, exit 0. A segment is never reworded, completed or merged with another to make a line, so a quote that the judge or PKG-010 fails is frozen: the fix is another segment, cutting the line, a claim added to the brief through `drama-brief`, or an open item (`references/judgement.md`). The transcript is the user's own material, and quoting it is not the copying that the hard rules forbid; a lyric or a line of another work that it happens to hold is not quoted.
1. A cue names the speaker by role as the footage shows ("FOREMAN"). When the footage does not tell who speaks, the user is asked; a name is never guessed. A package without declared characters has free cues, but the first declared character makes every cue count (CHR-001): a narrator with a chosen voice is declared together with every other speaker that the script cues (`<plugin>/skills/drama-bible/references/footage-and-mixed.md`, 'The cue trap').
1. A narrator `(V.O.)` says what the footage does not say, and stays inside `brief.claims` (PKG-010).
1. Action lines describe what the footage shows. A clip may be named by its `id` where the script points at it. No in point, out point or segment time stands in the text: ranges are planned by `drama-shots`.
1. `drama-bible` is skipped in footage mode, and runs only when the user wants a narrator with a chosen voice or supplies a still picture; when it is skipped, G2 stays with `drama-story` (`<plugin>/skills/drama-bible/references/footage-and-mixed.md`). Lint with `--mode footage`; SCR-002, DLG-001 and DLG-008 do not apply, so the speech band of the targets table is a guide and not a check, and TIM-009 still counts the words. A cue with no extension is the clip's own sound, and nothing is lip-synced; two blocks under one cue may follow each other when they quote different segments.
1. SND-007 prints an info finding when no beat is carried by sound. The sound of a clip can carry one, which is a change of the beats and goes back to `drama-story`; otherwise the user waives it with a reason.

```text
A001_C003.srt, segment 1:  This wall has to come down before Friday.

INT. KITCHEN - DAY

A001_C003 opens on the old wall. The foreman marks it with a pencil.

FOREMAN
This wall has to come down before Friday.

NARRATOR (V.O.)
Six weeks, one wall.

A001_C007 shows the new wall standing, bare plaster, a ladder beside it.
```

The first line above is the transcript, not part of the script. The quote under `FOREMAN` equals segment 1, and the `grep -nF` check on quoted speech proves it.

## Mixed mode

Generated shots and footage clips in one piece. Both sets of rules bind: lint with `--mode mixed`, quotes from footage are exact, generated speech stays inside the speech band, and every paragraph says which kind it is by what it describes (a named clip, or a placed scene). The bible covers the invented characters only.

## Supplied script

Any mode can carry `brief.source_script`. The words are then the user's: the lint runs with the mode of the brief, the speech band and the targets table only measure them, and a finding on them is the user's to decide. The steps and the findings are in `references/supplied-script.md`.

## Wordless pieces

`brief.wordless` is true: no dialogue, no narration, no voiced line. The script carries everything in action and sound. DLG-001 is skipped, since no speech band applies, DLG-013 reports speech that stands in the script anyway, TIM-009 reads the lower band that `dramakit rates show script.wordless_band` gives (`references/speech-and-sound.md`, 'Budgets'), and a beat carried by sound is still wanted (SND-007). A first draft at the length of a spoken script overruns that band, so the count comes before the draft.

The judge returns `not_applicable` for DLG-005, DLG-006, DLG-007, DLG-009, DLG-010 and DLG-011, since the script holds no spoken line for them to read (`references/judgement.md`); a piece that is not ordered wordless but has no spoken line gets the same answers. Two things replace them: each object the story rests on gets an action line of its own, because no line can name it, and the mute test of `references/fountain-craft.md` holds for every sentence.

DLG-013 holds the piece to its order. It reports a dialogue block in the script with the speaker and the words counted and, once those parts exist, a lip-sync shot or a narration line with words. It is a warning, and the fix is to take the speech out and let the picture or the sound say it, or to lift the wordless order in the brief when the user wants speech (`dramakit rules show DLG-013`).

A line of on-screen text is not speech, and it stays inside `dramakit data show profile seedance-2.5/in_frame_text_max_words`. If the user wants no text at all, the brief says so and no card is written.

## Families and templates

The structure template of the brief names the stages the scenes follow, in order. Read it: `dramakit data show template <structure_template>` prints `stages` and `hook_stage`. The speech band of the family and the text mode is the row `speech_band`.

| Family      | In the script                                                                                                                                                    | Row or template to read                                      |
| ----------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------ |
| narrative   | A hero, a want, an obstacle, a turn, a ring. A beat carried by sound.                                                                                            | `one-act@1`, `four-stage@1`                                  |
| social      | The first lines are the hook, and it lands inside the deadline.                                                                                                  | `hook_deadline`, `hook-retain@1`, `micro-drama@1`, `recap@1` |
| ad          | Every factual statement is inside `brief.claims` (PKG-010). The family has its own speech band.                                                                  | `ad-abcd@1`, `ad-promo@1`, `speech_band`                     |
| explainer   | A voice leads and the picture shows what it says. Claims as for an ad, and its own speech band.                                                                  | `question-answer@1`, `speech_band`                           |
| music-video | The song of the user and its section list (`brief.song.sections`) set the order. No lyric is written, quoted or paraphrased. Scene headings follow the sections. | `song-map@1`                                                 |

SCR-014 (the exposition deadline) is skipped, with its reason on a `skipped` line, for a template without an `exposition` fact and for a piece with no beat whose `function` is the stage that fact names (`catalyst` in `one-act@1`, `setup` in `four-stage@1`): see `references/checks.md`, 'Silent passes'. Otherwise the beat that opens the exposition stage must start no later than the deadline, and the script puts what the viewer must know into that beat, in speech or in the state of an object. Read the fact with `dramakit data show template <structure_template>`.

## English only

`brief.language` is `en` by contract in version 1. A brief in another language is stopped before anything is written, and the stop is said in one line.
