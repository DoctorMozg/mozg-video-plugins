# Gate and files

<!-- toc:start -->

## Contents

- Files and who owns what
- The story view
- Writing the package
- The beat table
- Run state
- The gate
- How G2 meets drama-bible
- Reject, revise, show again
- Revision runs
- Hand-over

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

## Files and who owns what

| File                                      | Owner                          | Holds                                                                                                                                                     |
| ----------------------------------------- | ------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `<film>/drama/package.json`               | `drama-brief`, then each stage | The single source. This skill writes `script.beats` and `script.facts`; only `dramakit review record` and `dramakit review decide` write `tail.findings`. |
| `<film>/drama/brief.md`                   | `drama-brief`                  | The prose view of `brief`, `idea` and `outcome` included.                                                                                                 |
| `<film>/drama/story.md`                   | this skill                     | The prose the package cannot hold, and the beat table that `dramakit view` prints, pasted.                                                                |
| `.mz/task/<task>/beats-view.md`           | `dramakit view`                | The beat table as the view prints it, which the table check reads. Generated, never edited.                                                               |
| `.mz/task/<task>/state.md`                | this skill                     | The run state.                                                                                                                                            |
| `.mz/task/<task>/story-check/report.json` | this skill                     | The JSON report of `dramakit check --stage story`, which the waiver step reads (`checks-and-counts.md`, 'Waivers').                                       |

One source of truth: a prose view never holds a value that the package holds differently. The beat table of `story.md` is the table that `dramakit view <package> story` prints from `script.beats`. A figure in prose comes from a data command of this run. What `story.md` holds alone is what the package has no field for: logline, premise, time of day, the dropped first idea, want and need, motif plan, ending, the act table, the footage map, the constraint map, roles, places and props.

## The story view

`story.md` has these sections, in this order. Roles, not names, everywhere in it.

| Section                 | What it holds                                                                                                                                                                                                                                                                |
| ----------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Title line              | The title of the piece.                                                                                                                                                                                                                                                      |
| **Logline.**            | One sentence: a role, the time of day, what the role wants, what stands in the way, what is lost if it fails.                                                                                                                                                                |
| **Time of day.**        | The one time of day of the logline, and what it means.                                                                                                                                                                                                                       |
| **Premise.**            | Two or three sentences: the situation, the choice, the cost.                                                                                                                                                                                                                 |
| **First idea dropped.** | The most predictable idea for this brief, in one line, and what replaced it.                                                                                                                                                                                                 |
| Want and need           | Four bullets. Want: one verb, and the one action that shows it. Obstacle: the one layer of conflict, with at most one echo detail of another. Need (never spoken): what the hero gives up, shown once, with the beat id. Stakes: what is lost, in a form the viewer can see. |
| Motif                   | The detail and what it means in the first, a middle and the last beat, each with its beat id; or the words 'No motif.'                                                                                                                                                       |
| Ending                  | How the last beat changes what the first beat means.                                                                                                                                                                                                                         |
| Beats                   | The table of the next section.                                                                                                                                                                                                                                               |
| Constraints             | A table with the columns `constraint` and `beat`: each entry of `brief.constraints` as written, with the ids of the beats that carry it or `all` (`beats-and-budget.md`, 'Constraints: the beat that carries each'); the words 'None in the brief.' when there is none.      |
| Roles, places, props    | Roles with no given names; each `location_id` of the beats with a phrase; props, the motif first.                                                                                                                                                                            |
| Gaps and assumptions    | An assumption with its reason, or `[STORY GAP: what - why]`.                                                                                                                                                                                                                 |

`worked-example.md` holds a filled `story.md`. Footage and mixed modes add a footage map (`footage-mode.md`). Runtimes from 2 min add an act table (`long-form.md`). The roles, places and props are what `drama-bible` turns into cast, locations and assets, each place under the `location_id` its beats name, so the motif prop is listed first.

## Writing the package

1. Open `package.json`. Keep every other key and the indentation.
1. Add or replace `script.beats` with the array, and `script.facts` with the facts of the beats (`beats-and-budget.md`, 'Story facts'). At this stage `script` holds `beats` and `facts` only; `format`, `file` and `sha256` arrive with `drama-script`.
1. Never write `anchor`. Never write a name into `state_change`. Write `location_id` on every beat that happens in a place, and `plants` and `pays_off` where a setup returns (`beats-and-budget.md`, 'A beat row'). Never write a `subject_id` of a fact before the bible names its subject.
1. Print the table (next section). `dramakit view` reads the package, so a file that does not parse, or has no `script.beats`, ends with exit 2 and a message that says which.
1. Paste the table into `story.md` and write the rest of the view.

Package first, view second: when a check forces a change, the package changes and the table is printed again.

## The beat table

```bash
dramakit view <package> story --out .mz/task/<task>/beats-view.md
```

The command writes the file, or with `--replace` replaces one that an earlier run of the view wrote, and exits 0; without `--replace` a generated file that differs is kept and the exit is 3. The table holds a column for each of `id`, `start_s`, `end_s`, `function`, `state_change` and `carried_by`, and one more for each of `anchor`, `act`, `location_id`, `plants` and `pays_off` that some beat holds, so the setups and the places show in the gate text without a line of their own. A beat that lacks a field gets an empty cell: SCR-006, SCR-007 or SCR-008 names it in the check. `story.md` cannot be the target: it holds prose that no view wrote, so `--out` on it ends with exit 3 and leaves the file as it was.

Paste every line of `beats-view.md` that starts with `|` under 'Beats' in `story.md`, as printed. Then check the paste:

```bash
grep '^|' .mz/task/<task>/beats-view.md | grep -v -x -F -f <film>/drama/story.md
```

The check prints each row of the view that `story.md` lacks, compared as whole lines, and nothing when the table is current. `grep -v` ends with status 1 when it selects no line, so a clean check ends with status 1 and no output; a printed row names a beat that changed in the package, or in the paste, after the other was written. Print the view again and paste again.

## Run state

The state lives in `.mz/task/<task>/state.md`; on a same-day collision add `_v2` to `<task_slug>`. The first line is `schema_version: 2`.

```text
schema_version: 2
Status: running
Phase: 1
Started: <ISO timestamp>
phase_complete: false
what_remains: [card, beats, package, checks, judged pass, gate]
Project: <slug>
Package: <film>/drama/package.json
```

The run is one phase, so `Phase` stays 1 and `what_remains` carries the progress. Refresh it after each step. At the hand-over set `Status: complete`, `phase_complete: true`, `what_remains: []` and add the decisions:

```text
## Decisions
G2: merged with G1 (runtime_s 30), approved 2026-10-29
Template: hook-retain@1
Waivers: none
```

The G2 line takes one of three forms: `approved <date>` (with `merged with G1 (runtime_s N)` when the brief was approved in the same answer), `waiting for drama-bible (story and beats ready)`, or `rejected <date>: <reason>` while the loop runs. `drama-script` reads this line with `grep G2` on the file, and follows `waiting for drama-bible` to the `G2:` line in the state of `drama-bible`. When `drama-bible` holds the gate, each finding that stands goes under `## Decisions` as `G2 open: <rule>, <quoted beat or path>, <reason>`, where the holder reads it. A judged finding that the user keeps goes there as `G2 kept: <rule>, <quoted beat or path>, <reason>, <date>`, next to its record from `dramakit review decide`. If the file exists when the run opens, resume from the first step still listed in `what_remains`; every step is safe to repeat.

## The gate

`dramakit gates <package>` prints the gates of this package's runtime and the skill that asks each one. Read the line that starts with G2, or with G1+G2 when the brief shares the gate, and name the case in the gate text.

| The G2 line says                                 | This skill                                                |
| ------------------------------------------------ | --------------------------------------------------------- |
| `asked by drama-story`                           | Holds the gate: puts the artifact on the page, then asks. |
| `asked by drama-bible; drama-story asks nothing` | Asks nothing: previews and hands over (next section).     |

A line that starts with `G1+G2` means the brief shares the gate: `drama-brief` handed over without asking, and its `brief.md` goes into the gate text. A line that starts with `G2` means `drama-brief` held G1 already; do not show the brief again.

The text below is the gate message: it goes into the message file and onto the review page, and the chat carries the summary (hard rules). Then ask. The text:

```text
G1+G2 - brief, story and beats for <slug> (<runtime_s> s, <family>, <mode>)

<brief.md in full>
<story.md in full>

Checks: <summary line>; skipped: <ids and reasons>.
Place changes: <n> of <limit>, counted by SCR-015 (by hand when it skipped).
By hand: speakers <n> of <limit>; dialogue beats <n> of <n> (share allowed <limit>); sound-carried beats <n>.
Judged: <H> holds, <W> warning, <I> info, <N> not applicable (table above).
Waivers: <waivers>
Assumptions: <assumptions>
Approve commits to: the brief and the <n> beats as listed. Next: <skill>.
A later change to a beat reopens this gate and stales bible entries, anchors, scenes and shots.
```

The `<brief.md in full>` line goes in the merged case only, and `the brief and` stays in the sentence only then. Then one `AskUserQuestion` call with exactly two options:

```text
header: G1+G2            (G2 when the brief passed G1 already)
question: Approve the brief, the story and the <n> beats as shown?
options:
  Approve - <skill> starts from these beats
  Reject  - say what to change; the story is revised and shown again in full
```

Silence, a summary from a subagent and 'looks good' typed in chat are not approvals (hard rules). Only an answer of Approve is.

## How G2 meets drama-bible

The cast and the assets of `drama-bible` stand under G2: one gate, two artifacts, so that the user approves the story once together with the people and places that carry it. `dramakit gates` says which skill asks.

| Case                                                      | Who asks                                                                                                                                                                                                                                                                                                            |
| --------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Generated or mixed mode (the G2 line names `drama-bible`) | `drama-bible`. This skill shows `story.md` and the beats in chat as a preview, writes `G2: waiting for drama-bible (story and beats ready)`, and hands over without `AskUserQuestion`. `drama-bible` shows story, beats, cast and assets (and the brief in the merged case) and holds the one Approve and Reject.   |
| Footage mode (the G2 line names `drama-story`)            | This skill, for the story and the beats (and the brief when merged). `drama-bible` is not run, and runs after this gate only when the user wants a narrator with a chosen voice or supplies a still; it then asks G2 again for those records alone (`<plugin>/skills/drama-bible/references/footage-and-mixed.md`). |

A Reject at the shared gate carries a reason. A reason about the story or the beats comes back to this skill; a reason about the cast or an asset goes to `drama-bible`; a reason about a brief field, the runtime included, goes to `drama-brief`.

## Reject, revise, show again

Reject, or any reply that is not Approve (free text, 'Other'), is a change request. If the reply gives no reason, ask for it in one line. Then revise the package, print the table and paste it again, re-run the checks and the judged pass, and show the whole artifact again, never a diff. Write the reason under 'Decisions' in the state. Repeat until the answer is Approve.

## Revision runs

A package that already holds `script.beats` makes the run a revision. Read the beats and their facts, change only what the request touches, and keep the ids of the beats and facts that stay; the facts of a removed beat go with it, and PKG-020 names a fact or a `superseded_by` left pointing at what is gone. Before the change keep a copy of the package, `cp <package> .mz/task/<task>/package.before.json`; afterwards the comparison names the beats that were added, removed and changed:

```bash
dramakit beats compare .mz/task/<task>/package.before.json <package>
```

A changed beat prints a line of the shape `changed b3: 20-30 s -> 21-30 s (start +1 s, end 0 s, length -1 s)`, followed by a line for each field that differs. The exit status is 1 when the beats differ and 0 when they match field by field. Say what each change makes stale: bible entries that name the beat or its `location_id`, `anchor` words of the script, scenes, shots, narration and audio cues. Changing a beat after G2 reopens G2.

## Hand-over

Once the run state says `Status: complete`, send this message, then invoke with the Skill tool the first skill its `Next` line names that runs in this project (`dramakit gates <package>` lists the others under `not run in this project`). Invoke nothing when the run ends `blocked` (a gate left unanswered) or `aborted_by_user`, while a gate still stands on Reject, or when the user said stop; the message alone then ends the run. `G2: waiting for drama-bible` is the reason to invoke `drama-bible`, not a stop.

The message holds:

```text
Story stage done for <slug>.
Package: <film>/drama/package.json (<n> beats). View: <film>/drama/story.md.
Checks: <summary line>. Judged: <H> holds, <W> warning, <I> info, <N> not applicable. Waivers: <waivers>
G2: approved <date>, or waiting for drama-bible.
Next: drama-bible (cast, places and props from the roles in story.md), then drama-script (words at the beat anchors).
```

In footage mode the next skill is `drama-script`, or `drama-bible` first when the user wants a narrator with a chosen voice or supplies a still: that narrator sends the run to `drama-bible` even though `gates` lists it as not run. The hand-over never says 'approved' unless the state holds an Approve answer.
