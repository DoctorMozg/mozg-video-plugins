# Gate and files

<!-- toc:start -->

## Contents

- The files of the run
- Opening the run
- Which gate
- The message
- The shot list in chat
- Run state
- Per act
- Revision and repair runs
- Hand-over

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

## The files of the run

| File                                   | Holds                                                                                          | Written by                                                                               |
| -------------------------------------- | ---------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------- |
| `<film>/drama/package.json`            | `scenes` and `shots` (this skill's parts) beside the earlier parts                             | this skill, in place                                                                     |
| `<film>/drama/script.fountain`         | the script, read and never changed here                                                        | `drama-script`                                                                           |
| `<film>/drama/shots.md`                | the prose view of the shots, with the speech-room table                                        | `dramakit view <package> shots --out <film>/drama/shots.md` (`--replace` on a re-render) |
| `.mz/task/<task>/state.md`             | the run state                                                                                  | this skill                                                                               |
| `.mz/task/<task>/check.json`, `judge/` | the stage check as JSON, and the files of the judge (`references/judgement.md`) with its table | this skill and `dramakit review`                                                         |

`shots.md` is never written by hand. The command replaces only a file it generated, and only with `--replace`; it refuses any other file, and a generated one that differs when `--replace` is missing, with exit 3 and a message naming the file, so a hand-written file would block it later. It prints `wrote <file>: the shots view of <slug>` on a first run, `<file> already holds the shots view of <slug>` when nothing changed and `replaced <file>: the shots view of <slug>` after a change. Render it again with `--replace` after every edit of the shots, so the view never holds a value the package holds differently.

## Opening the run

G3 is read in the newest `drama-script` run of the package, never an older one: `grep -lx 'Project: <slug>' .mz/task/*_drama_script_*/state.md | sort -V | tail -n 1` names it (a `_v2` run included). Its state holds `Status: complete` and `G3: approved <date>` or `G3: merged into ...`, and at 5 min a `G3 act <act>: approved <date>` for each act to be cut. `rejected`, no line, another status or no state at all (a glob with no match: an error in zsh, `No such file` in bash) stops the run. The `G3 open:` lines of that state go into the first message unchanged.

## Which gate

`dramakit gates <package>` prints the row of the runtime (`brief.runtime_s`; a runtime between two rows takes the next longer row, and a runtime under the first row takes the first) and, for each gate of the row, the skill that asks it. Its answer decides, and the first message of the run names the row. Read the line that holds G4. Footage mode changes nothing in the rows.

| The line that holds G4 says                                                               | The gate here                                                               |
| ----------------------------------------------------------------------------------------- | --------------------------------------------------------------------------- |
| `G3+G4+G5  asked by drama-package; drama-script, drama-shots and drama-audio ask nothing` | merged into G3+G4+G5: show the shots, ask nothing, `drama-package` asks     |
| `G4+G5  asked by drama-package; drama-shots and drama-audio ask nothing`                  | merged into G4+G5: the same                                                 |
| `G4 per act  asked by drama-audio; drama-shots asks nothing`                              | per act, asked by `drama-audio`, which runs after this skill: see 'Per act' |

In every row this skill asks no question: its message shows the shots and states who asks.

## The message

Show it in chat after the last check and the judgement, whole, and leave out a line that does not apply:

```text
G4 - shots for <slug> (<runtime_s> s, <family>, <mode>)          (add: act <act> when per act)

<shot list>
Plan: <plan line>; ledger: <ledger line>.
Checks: <summary line>; skipped: <ids and reasons>.
Speech room: <speech room>.
Judged: <H> holds, <W> warning, <I> info, <N> not applicable (add: judged by the writer, not independent, when no subagent judged).
<judge table>
Lip-sync shots: <ids>, each with the speech_ref it names and the picture or clip that goes with its voice, or none; that a voice file moves the lips is UNTESTED on the fal endpoint.
Likeness: every SHT-022 finding as it stands, with its checked line, or none.
Content risk: every SHT-035 flag as it stands, with the staging choices offered, or none.
Held constraints: every row of the carry table that reads held, with its reason, or none.
Open items: <open items>.
Waivers and kept findings: <waivers>.
Assumptions: <assumptions>.
G4 merges into <set> at this runtime. Approval comes at the end of drama-package.
Next: drama-audio.
```

`skipped: <ids and reasons>` names the lines that wait for `drama-audio` and any line that points at a part left out or a file not looked at; the lines that say there was nothing to read are one phrase (`references/checks.md`, 'Reading the skipped lines'). `<assumptions>` covers the runtime row used, every figure no data row holds and every UNTESTED claim these shots rest on. In the per-act case the `G4 merges` line is replaced by `G4 act <act> is asked by drama-audio, with the sound plan beside these shots.` No `AskUserQuestion` is called by this skill. Silence, a subagent's summary and "looks good" typed in chat are not approvals, and nothing here is approved until the skill that asks the gate asks it. The judge table holds the carry table of SHT-034 beside its rows (`references/judgement.md`). A likeness-risk finding and a content-risk flag are shown as they stand, and a staging choice is offered to the user and never made for the user; no description is reworded to get past a generator's filter.

## The shot list in chat

`dramakit view <package> shots` prints the shot list and the speech-room table from the package fields; paste both whole, and add nothing the package does not hold. The shot list has one row per shot in play order:

| Column  | Field                                                                               |
| ------- | ----------------------------------------------------------------------------------- |
| Shot    | `id`, then `scene_id` and `beat_id`                                                 |
| Seconds | `planned_s`, with `continuous` after it when the shot continues from the one before |
| Camera  | `camera.size`, `angle`, `movement`, and the note when there is one                  |
| Action  | `action`, as written                                                                |
| Looks   | `looks`, the looks the shot names; the column is left out when no shot names a look |
| Sound   | `audio_content`; for `speech_lipsync`, the speaker and the line                     |
| Must    | `criticality` and `fallback`                                                        |

In footage mode the view adds an Origin column, and the camera column is the clip and its stretch (`A001_C003 12 to 17 s`). A row is never summarised: a shortened action hides a defect from the user. The speech-room table lists a voice-over line as `none yet` until `drama-audio` writes the narration, so the writer adds the shot meant to carry each such line and the ratio of its seconds to the `planned_s` of that shot (`references/continuity-and-speech.md`, 'The speech-room table').

## Run state

The state lives in `.mz/task/<task>/state.md`, `<task>` named `<YYYY_MM_DD>_drama_shots_<task_slug>`; on a same-day collision add `_v2` to `<task_slug>`.

<!-- run-state:start -->

The first line is `schema_version: 2`. `Status` is `running`, `blocked` (an answer is awaited and has not come) or `complete`.

```text
schema_version: 2
Status: running
Phase: 1
Started: <ISO timestamp>
phase_complete: false
what_remains: [step names, in order]
Project: <slug>
Package: <film>/drama/package.json
```

Refresh `what_remains` after each step. At the hand-over set `Status: complete`, `phase_complete: true` and `what_remains: []`. A state that exists when the run opens is read and resumed from its next incomplete step, never started over.

<!-- run-state:end -->

Here `what_remains` starts as `[open, targets, scenes, shots, checks, judgement, gate]`, and three lines follow `Package:`:

```text
Mode: <mode>
Runtime row: <row>
Acts: [all]   # per act: the rows of the act table in story.md, e.g. [1: b1-b5, 2: b6-b12]
```

`Phase` is the number of the Core Process step of `SKILL.md` in progress, refreshed after each step. The standing restrictions are kept below the header as the carry table (`references/shot-reasoning.md`, 'The carry table'), a line for each entry of `brief.constraints`, made before the first shot and filled in as the shots are written:

```text
## Constraints
One location, one night. | all | s01 to s06 | carried
No face closer than a medium shot. | all | s03, s06 | absent as asked
```

At the hand-over add the gate lines under `## Decisions`, each at the start of its line, so that `grep -nE '^G[0-9]'` finds them:

```text
## Decisions
G4: merged into G3+G4+G5 (runtime_s 30)
G4 act 2: waiting for drama-audio (shots ready)
G4 open: SHT-011, shots, the lengths stay uniform until the user decides
G4 open: SHT-034, brief.constraints[2], held: the can in s04 is a real brand, SHT-035 flags it, and the user has not picked a staging choice
G4 kept: SHT-005, shots[3].camera.movement, the user wants the lean-in on the last beat, 2026-10-29
Speech room: <n> lines, <n> below audio_min_s, <n> risky at the slow end of the rate band (the ids, and who they are handed to)
```

One run writes the merged line or one `G4 act` line for each act, never both. A waiver written by `dramakit review decide` is listed there too, with the rule id, the path, the user's reason and the day. Each open item is a `G4 open:` line, and a judged finding that the user keeps becomes a `G4 kept:` line; `drama-package` reads both at the end of the run.

## Per act

When the G4 line of `dramakit gates` says `per act`, the acts are the numbers in the `act` field of the beats: the rows of the act table that `drama-story` wrote into `story.md` and `drama-script` copied into `Acts:` of its run state, never re-cut here. The shots of an act are the shots whose `beat_id` belongs to its beats, so every shot names its beat. One act is written, checked and judged before the next one begins.

- The checks run on the package as written so far, and four findings are expected until the last act, a fifth when a record of the bible is first shown in a later act. They are named in the message by rule id and path as 'later acts': TIM-013 (the shots add up to less than the runtime), SHT-031 (a beat of a later act has no shot yet), SHT-010 (the count of shots against the band of the whole runtime), SCR-023 (the motif prop cannot yet stand in a last beat) and CHR-022 (a prop, a look, a location or a character with an identity anchor that no shot of the acts so far shows). The first four printed, with exit 1, on a probe of 2026-10-29 that held the shots of the first of two acts, and CHR-022 printed on a copy of it whose first act did not show the prop (re-run 2026-10-29). None of them may stand at the last act, and any other finding is fixed.
- The carry table is made once, for the whole piece, before the first act. A row whose beat lies in a later act waits with no shots yet, a row that binds every shot is read again in every act, and at the last act no row waits.
- The scene limit still binds: a scene over it is a TIM-005 warning, and `dramakit plan` proposes the split into scenes, the later scene opening on a shot that is `continuous` with `continuity_from`.
- The sound of an act is written on its shots, and `dramakit check <package> --stage audio` needs the shots, so for every act the sound comes last. `drama-audio` is the later skill and asks that act's G4, with the shots beside the sound. This skill writes `G4 act <act>: waiting for drama-audio (shots ready)` and goes on to the next act.
- A change to the shots of an act whose sound exists, and whose G4 was asked, reopens that gate. This skill writes `G4 act <act>: reopened, waiting for drama-audio (shots changed)`, names the ids that changed, and says that `drama-audio` checks its sound against them and asks again.

## Revision and repair runs

A package that already holds `shots` makes the run a revision, and a finding sent back by `drama-package` or `drama-review` with a path that begins `scenes` or `shots`, or a hand-back from `drama-audio` that names a shot (its seconds, a split, `audio_content` or `speech_ref`), makes it a repair run. The steps are the same, with these differences:

- Two warnings at the start read the old shots. In a revision that follows a change of the bible, `dramakit check <package> --stage script --strict` may print CHR-016 on a first frame that no shot opens yet and CHR-022 on a subject that no shot shows yet: both read the shots already in the package, which this run rewrites. Name each one in the first message and go on; any other finding stops the run as usual, and step 6 (`--stage shots --strict`) must leave none of them.
- Ids stay. A shot that survives keeps its `id`, and `order` is renumbered only as far as the play order needs; a new shot gets a new id, and the id of a dropped shot is never reused, because the generation ledger joins the manifest on them.
- A repair run starts from the finding: its rule, its path and its `checked:` line are quoted in the first message, the repair is made in place, and the stage check runs again. Nothing outside `scenes` and `shots` is touched; a cause in another part goes to the skill that writes it.
- A request that follows a change of the beats starts from the copy of the package that `drama-story` or `drama-script` kept in its run folder: `dramakit beats compare .mz/task/<task>/package.before.json <package>` lists the beats added, removed and changed, and exits 1 when they differ. A beat that is gone leaves its scene and its shots on an id the package no longer has, and SHT-030 prints each of them; a beat added has no shot, and SHT-031 prints it (2026-10-29). When the run is done, the same command against a copy made at its start exits 0: the beats were not touched.
- Changing `planned_s` of a shot that carries sound can break the slot of its line (TIM-007) and the sum of its scene (TIM-001). The message names the shots that changed and the lines on them, and `drama-audio` re-checks.
- A repair of the words of one shot is `dramakit shots set <package> <shot-id> {action|start_state|end_state} "<text>"`. It writes in place, prints the old and the new text, and takes out of the tail the findings whose quoted text the edit removed, with a note for each; PKG-011 calls such a finding stale when it is left behind by any other edit. Seal, check, render `shots.md` and export again afterwards.
- The seal of `drama-package` goes stale with every change, and the message says so: seal, check and export again.

## Hand-over

Once the run state says `Status: complete`, send this message, then invoke with the Skill tool the first skill its `Next` line names that runs in this project (`dramakit gates <package>` lists the others under `not run in this project`). Invoke nothing when the run ends `blocked` (a gate left unanswered) or `aborted_by_user`, while a gate still stands on Reject, or when the user said stop; the message alone then ends the run.

The message holds:

```text
Shots stage done for <slug>.
Package: <film>/drama/package.json (scenes <n>, shots <n>, <n> s of <runtime_s> s). View: <film>/drama/shots.md.
Checks: <summary line>. Judged: <H> holds, <W> warning, <I> info. Gate: G4 merged into <set>, or G4 act <act> waiting for drama-audio; <n> open items carried (listed in the run state).
Next: drama-audio, then drama-package.
```

The hand-over never says 'approved': this skill asks no gate.
