# Gate and files

<!-- toc:start -->

## Contents

- Files and who owns what
- Opening the run
- Writing the package
- The bible view
- Run state
- The gate
- How G2 meets the other skills
- Reject, revise, show again
- Revision runs
- Hand-over

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

## Files and who owns what

| File                        | Owner                          | Holds                                                                                                                                                                                                                           |
| --------------------------- | ------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `<film>/drama/package.json` | `drama-brief`, then each stage | The single source. This skill writes `characters`, `locations`, `props` and `assets`, and the `subject_id` of each story fact it binds; only `dramakit review decide`, `review record` and `review gate` write `tail.findings`. |
| `<film>/drama/bible.md`     | this skill, rendered           | The prose view of the four lists. It never holds a value the package holds differently.                                                                                                                                         |
| `<film>/drama/story.md`     | `drama-story`                  | Read here for 'Roles, places, props'; never edited here.                                                                                                                                                                        |
| `<film>/drama/brief.md`     | `drama-brief`                  | Shown in the gate text when the gate is merged with G1; never edited here.                                                                                                                                                      |
| `.mz/task/<task>/state.md`  | this skill                     | The run state.                                                                                                                                                                                                                  |
| `<film>/Refs/<file>`        | the user                       | The file of a `user` or `library` asset, named by `assets[].file` relative to the folder of the package (`../Refs/<file>`).                                                                                                     |

One source of truth: the package is written first, and the view is rendered from it after every change. A bible has no prose the package lacks, so the view holds nothing of its own.

## Opening the run

1. `dramakit health` exits 0 and prints no `fail` line; a `fail` line ends the run.
1. `dramakit check <package> --stage story` exits 0. An exit 2 names the skill to go back to: `brief is missing: the stage brief (skill drama-brief) writes it`, `script.beats is missing: the stage story (skill drama-story) writes it`.
1. Read the brief fields with `dramakit view <package> brief`: `mode`, `family`, `runtime_s`, `aspect_ratio`, `tone`, `language`, `style_line`, `voice_profile` and `image_profile`. A `generate` asset with no `image_profile` in the brief cannot be planned (CHR-021, `references/assets-and-plates.md`); the run goes back to `drama-brief` and never edits the brief.
1. Read 'Roles, places, props' of `story.md` (`references/checks-by-hand.md`, 'Coverage of the story').
1. Read what the newest `drama-story` run of the package left, never an older one: `grep -lx 'Project: <slug>' .mz/task/*_drama_story_*/state.md | sort -V | tail -n 1` names it (a `_v2` run included), and `grep -nE '^G2' <that state>` prints `G2: waiting for drama-bible (story and beats ready)` and every `G2 open:` line. A glob with no match (an error in zsh, `No such file` in bash) or no path printed means that no story run of the package left a state. The open lines are carried into this gate, unchanged and tagged with the skill that left them.
1. Say in chat which gate is asked here (next sections) and that one judgement run is planned.

## Writing the package

1. Open `package.json`. Keep every other key and the indentation.
1. Add or replace `characters`, `locations`, `props` and `assets`, then bind the story facts: the `subject_id` of each fact in `script.facts` whose subject is a record (`references/cast-and-names.md`, 'Binding the story facts'). Never write `tail` or `brief` here, nor any other field of `script`.
1. Check that the file parses: `python3 -I -c 'import json,sys; json.load(open(sys.argv[1]))' <package>` exits 0.
1. Run the stage check and read its skipped lines (`references/checks-by-hand.md`), then the state test by hand.
1. Render the view.

Package first, view second: when a check forces a change, the package changes and the view is rendered again.

## The bible view

```bash
dramakit view <package> bible --out <film>/drama/bible.md
```

It renders the four lists as tables from the package, so a record is never copied by hand. The first run prints `wrote <film>/drama/bible.md: the bible view of <slug>`. A second run on an unchanged package prints `already holds` and changes nothing; after a change to the package it exits 3 and keeps the file until `--replace` is added, then prints `replaced`. It replaces only a file that it generated: a file that does not begin with its own first line is left alone, with exit 3. It exits 2 when the bible is not written (`characters is missing: the stage bible (skill drama-bible) writes it`). The same text, without `--out`, goes to the screen.

## Run state

The state lives in `.mz/task/<task>/state.md`; on a same-day collision add `_v2` to `<task_slug>`. The first line is `schema_version: 2`.

```text
schema_version: 2
Status: running
Phase: 1
Started: <ISO timestamp>
phase_complete: false
what_remains: [read, cast, places and props, assets, package, checks, judged pass, gate]
Project: <slug>
Package: <film>/drama/package.json
```

The run is one phase, so `Phase` stays 1 and `what_remains` carries the progress. Refresh it after each step. At the hand-over set `Status: complete`, `phase_complete: true`, `what_remains: []` and add the decisions:

```text
## Decisions
G2: merged with G1 (runtime_s 30), approved 2026-10-29
Cast: baker (seen), nell (voice only)
Waivers: none
```

The G2 line takes one of four forms: `approved <date>`, `merged with G1 (runtime_s N), approved <date>`, `rejected <date>: <reason>` while the loop runs, and, for a footage package that only gets a narrator or a still, `approved <date> (records added to the story approved on <date>)`. `drama-script` follows `waiting for drama-bible` in the state of `drama-story` to the `G2:` line here and looks for `approved <date>`, so the word and the date are always on the line. Each finding that stands goes under `## Decisions` as `G2 open: <rule>, <quoted line or path>, <why it stands>`; a judged finding the user keeps goes as `G2 kept: <rule>, <quoted line or path>, <the user's reason>, <date>`. `drama-package` collects both with `grep` on the state files. If the file exists when the run opens, resume from the first step still listed in `what_remains`; every step is safe to repeat.

## The gate

`dramakit gates <package>` prints the row of the runtime (`brief.runtime_s`; a runtime between two rows takes the next longer row) and, for each gate of the row, the skill that asks it. Read the line that holds G2 and name the case in the gate text.

| The line that holds G2 says                                            | The gate here                                                                           | Why                                                                                           |
| ---------------------------------------------------------------------- | --------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------- |
| `G1+G2  asked by drama-bible; drama-brief and drama-story ask nothing` | G1 and G2 merged: brief, story, beats, cast and assets are approved by one answer       | `drama-brief` and `drama-story` handed over without asking; their files go into the gate text |
| `G2  asked by drama-bible; drama-story asks nothing`                   | G2 alone: story, beats, cast and assets                                                 | `drama-brief` held G1; do not show the brief again                                            |
| `G1+G2  asked by drama-story; drama-brief asks nothing`                | None here: `drama-story` asks, and the line adds `not run in this project: drama-bible` | footage mode with nothing declared (`references/footage-and-mixed.md`)                        |
| A set such as `G2+G3+G4+G5` or `G1+G2+G3+G4+G5 asked by drama-package` | None here: show `bible.md`, write `G2: merged into <set>`                               | a run contract (`dramakit autonomy`) merged the gates; the line ends `(run contract: ...)`    |

G2 is asked whenever this skill runs; the merged case is asked once, by the last skill of its set that runs in the project, and here that is this skill. The gate text names the case. In footage mode the line names `drama-bible` again as soon as a narrator or a still is declared, and the gate then covers those records alone.

The text below is the gate message: it goes into the message file and onto the review page, and the chat carries the summary (hard rules). Then ask. The text:

```text
G1+G2 - brief, story, beats, cast and assets for <slug> (<runtime_s> s, <family>, <mode>)

<brief.md in full>                          only in the merged case
<story.md in full>
<bible.md in full>

Checks: <summary line>; skipped: <ids and reasons>.
By hand: roles <n> of <n>; places <n> of <n>; props <n> (<n> left in the place or the character); speakers <n> of <limit>; characters in one frame <n> of <limit>; place changes <n> of <limit>; plates <n>; state words found by hand: <n>.
Likeness: the dated line of references/likeness-and-cast-design.md, with the content-risk flag of any record, as it stands.
Judged: <H> holds, <W> warning, <I> info, <N> not applicable.
<judge table>
Open items: <open items>; those carried from drama-story are tagged with it.
Waivers: <waivers>.
Assumptions: <assumptions>, covering the figures no data row holds and the evidence marked UNTESTED that this bible rests on.
Approve commits to: the brief (in the merged case), the beats as shown, and the <n> characters, <n> places, <n> props and <n> assets of the bible. Next: drama-script.
A later change to a record reopens this gate and stales the script cues, the scenes, the shots, the narration speaker_ref and the plates.
```

The `By hand` line is made of the coverage of the story and the counts for the gate (`references/checks-by-hand.md`), and ends with the state test of `references/cast-and-names.md`, which covers the words that the CHR-019 list does not know. A count that could not be made is said so on the line and never guessed.

Then one `AskUserQuestion` call with exactly two options:

```text
header: G1+G2            (G2 when the line says so)
question: Approve the brief, the story, the beats, the cast and the assets as shown?
options:
  Approve - drama-script starts from these records
  Reject  - say what to change; the bible is revised and shown again in full
```

Silence, a summary from a subagent and 'looks good' typed in chat are not approvals (hard rules). Only an answer of Approve is.

## How G2 meets the other skills

| Case                                              | What this skill does                                                                                                                   |
| ------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------- |
| `drama-story` wrote `G2: waiting for drama-bible` | Holds the one gate: story, beats, cast and assets (and the brief when merged), then writes the `G2:` line that `drama-script` follows. |
| `drama-story` already holds an approved G2        | Footage mode only (`references/footage-and-mixed.md`): shows the new records and asks G2 for them.                                     |
| This skill is skipped (footage, nothing invented) | Asks nothing and writes nothing; `drama-story` holds G2.                                                                               |

A Reject at the shared gate carries a reason. A reason about a record or an asset stays here; a reason about the story or a beat goes back to `drama-story`, which changes `script.beats` and stales what the bible says about it; a reason about a brief field, the runtime and the style line included, goes to `drama-brief`.

## Reject, revise, show again

Reject, or any reply that is not Approve (free text, 'Other'), is a change request. If the reply gives no reason, ask for it in one line. Then revise the package, render the view again, re-run the checks and the judged pass, and show the whole artifact again, never a diff. Write the reason under 'Decisions' in the state. Repeat until the answer is Approve.

## Revision runs

A package that already holds `characters` makes the run a revision. Read the records, change only what the request touches, and keep the ids of the records that stay. Say what the change makes stale:

- a renamed `id` breaks every reference to it: `shots[].characters`, `shots[].props`, `scenes[].location_id`, `narration[].speaker_ref`, `assets[].subject_id`, `assets[].depends_on` and `script.facts[].subject_id`. `grep -n '"baker"' <package>` lists them before the rename; CHR-013 tells an asset's `subject_id` or `depends_on` that is left behind, and PKG-020 a fact's;
- a changed name makes every cue of the script that spells the old one an error (CHR-003);
- a changed anchor, `spec` or plate `brief` stales the plate made from it, and a plate that was already made is made again as a new paid call (`fal-plan` treats a changed prompt as a new request);
- a changed hook or voice stales nothing before the script, and the shots that name the character are read again;
- a record handed back by a later stage, such as a `G4 open:` line from `drama-shots` that names `props[0].spec` and a state the shots change, is read with the state test and rewritten here; `grep -n 'open:' .mz/task/*/state.md` lists the lines;
- a request that follows a change of the beats: `drama-story` keeps the package from before the change in its run folder, and `dramakit beats compare .mz/task/<task>/package.before.json <package>` lists the beats added, removed and changed, a changed `location_id` included (`location_id: 'bakery' -> 'cellar'`). Exit 1 means the beats differ. A beat set in a place that no record declares is a CHR-011 error; a role or a prop the new beats drop leaves a record and a plate nobody asked for, which CHR-022 tells once the shots follow the new beats;
- a waiver or a kept finding is tied to the quoted text, so a record rewritten after it needs the user's answer again (`<plugin>/skills/drama-review/references/records.md`, 'Waivers, dismissals and carry-over').

A package that already holds shots makes the rules that wait for the shots read the old ones. A warning of CHR-016 on a first frame that no shot opens yet, or of CHR-022 on a subject that no shot shows yet, about a record this revision adds is left for `drama-shots`, named among the stale downstream parts and not waived. Any other finding of the stage check is fixed in this run.

Changing a record after G2 reopens G2.

## Hand-over

Once the run state says `Status: complete`, send this message, then invoke with the Skill tool the first skill its `Next` line names that runs in this project (`dramakit gates <package>` lists the others under `not run in this project`). Invoke nothing when the run ends `blocked` (a gate left unanswered) or `aborted_by_user`, while a gate still stands on Reject, or when the user said stop; the message alone then ends the run.

The message holds:

```text
Bible stage done for <slug>.
Package: <film>/drama/package.json (<n> characters, <n> locations, <n> props, <n> assets). View: <film>/drama/bible.md.
Checks: <summary line>. Judged: <H> holds, <W> warning, <I> info, <N> not applicable. Waivers: <waivers>.
G2: approved <date>, merged with G1 when it was.
No plate has been made: they are generated through fal-media after the plan is approved.
Next: drama-script (words at the beat anchors, cues spelled as the cast names them).
```

The hand-over never says 'approved' unless the state holds an Approve answer.
