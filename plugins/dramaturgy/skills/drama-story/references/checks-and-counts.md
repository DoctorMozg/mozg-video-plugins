# Checks and counts

<!-- toc:start -->

## Contents

- What the scripted checks read at the story stage
- Reading a finding
- Findings and their fixes
- A song and its sections
- Waivers
- Skipped checks
- Counts by hand

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`. Sample output below comes from the package of `worked-example.md` and its failing variants, run on 2026-10-29. The messages quote the data of the day, so read them again in every run.

## What the scripted checks read at the story stage

`dramakit rules list --skill drama-story` prints the rules of this skill: those with a script, and those marked `reviewer` in the check column, which are judged with `judged-checklist.md`. `dramakit check <package> --stage story` runs the scripted ones next to the rules of the brief stage. On the package of `worked-example.md`:

| Rule    | Check                        | Reads                                                                                 | At the story stage                                                                                                                                               |
| ------- | ---------------------------- | ------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| PKG-018 | `package.early_quotes`       | the double-quoted text of each reviewer finding in `tail.findings`                    | runs once a reviewer finding is recorded; skipped when none is, and from the stage that writes the script on, where PKG-011 holds the quote; error, never waived |
| PKG-020 | `package.story_facts`        | the `id`, `beat_id`, `subject_id` and `superseded_by` of every fact in `script.facts` | runs once a fact is written; skipped when none is; a `subject_id` is held to the bible once it is written; error, never waived                                   |
| SCR-006 | `vocab.beat_state_change`    | `state_change` of every beat                                                          | runs; error, never waived                                                                                                                                        |
| SCR-007 | `vocab.beat_carried_by`      | `carried_by` of every beat                                                            | runs; error, never waived                                                                                                                                        |
| SCR-008 | `vocab.beat_function`        | `function` against the stage names of the template                                    | runs; error, never waived                                                                                                                                        |
| SCR-011 | `budget.hook_deadline`       | `start_s` of the first beat of the hook stage                                         | runs; skipped when no beat carries that stage                                                                                                                    |
| SCR-012 | `budget.catalyst_position`   | whether a beat of the catalyst stage reaches the template's window                    | runs; skipped when no beat carries that stage or the template places none                                                                                        |
| SCR-013 | `plan.setup_payoff`          | `plants` and `pays_off`, in time order                                                | runs once a beat plants or pays off; skipped when none does; warning                                                                                             |
| SCR-015 | `budget.location_changes`    | `location_id` of the beats                                                            | runs once a beat names a place; skipped when none does                                                                                                           |
| SCR-023 | `plan.motif_appearances`     | props listed in shots                                                                 | skipped: the shots are not written yet                                                                                                                           |
| SCR-034 | `vocab.beat_acts`            | `act` of every beat                                                                   | runs once a beat names an act; skipped when none does; error, never waived                                                                                       |
| SCR-036 | `package.payoff_beats`       | each id in `pays_off` against the ids of the beats                                    | runs once a beat pays something off; skipped when none does; error, never waived                                                                                 |
| SCR-038 | `package.beat_ids`           | the `id` of every beat against those before it                                        | runs; error, never waived                                                                                                                                        |
| TIM-002 | `budget.beats_cover_runtime` | `start_s` and `end_s` of the beats                                                    | runs; error, never waived                                                                                                                                        |
| TIM-003 | `budget.beats_per_minute`    | the beat count against the band of the family                                         | runs; warning                                                                                                                                                    |

A scripted rule with nothing to read is skipped, with a `skipped` line that names the rule and the reason: SCR-011 and SCR-012 when no beat carries their stage, SCR-013 when nothing is planted, SCR-015 while no beat names a place, SCR-034 while no beat names an act, SCR-036 while no beat pays anything off, PKG-018 while no reviewer finding is recorded, PKG-020 while the script map lists no fact, TIM-017 while no section of the song begins inside the piece, and SCR-023 until the shots exist. A skipped check is not a pass. The gate text says which checks ran and which did not, not that the story passed.

A brief without `structure_template` makes SCR-011 and SCR-012 skip with the reason 'the brief names no structure template'. That is a gap in the brief, not a pass of the hook and the catalyst: if the field is absent, route to `drama-brief`.

## Reading a finding

```text
script.beats[2].start_s  error  TIM-002  Beat b3 starts at 21 s, a gap of 1 s after beat b2, which ends at 20 s
    checked: script.beats[2].start_s is 21 but script.beats[1].end_s is 20; a beat starts where the one before it ends
    fix (creative): Make b3 start where b2 ends, at 20 s, or move the end of b2.
```

The first line is the path into the package, the severity, the rule id and the message. `checked:` names the field and the condition (the hard rules require both in every finding quoted to the user). `fix (creative)` means the repair is a story decision, not a mechanical one. Fix in `package.json` first, then paste the beat table again into `story.md` (`gate-and-files.md`).

## Findings and their fixes

Each row is the output for a package built from the worked example with one change.

| Change made                                                            | Finding                                                                                                                  | Story-side repair                                                                                                    |
| ---------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------- |
| `b3.start_s` moved to 21                                               | TIM-002 error, quoted above                                                                                              | Beats follow each other without a gap or an overlap from 0 to the runtime. Move the edge, then check the neighbours. |
| 8 beats of 7.5 s in 60 s                                               | TIM-003 warning: the beat count lies outside the band of the family                                                      | Merge beats whose change is one event, or cut the one that can go (SCR-010). Do not edit the runtime to fit.         |
| `b5.function` set to `climax`                                          | SCR-008 error: the name is not a function name of the template; the message lists the names that are                     | Use a printed name.                                                                                                  |
| `b3.function` set to `plant`                                           | The same SCR-008 error: `plant` is no stage of the template                                                              | Put the stage name back and list the plant in `plants`.                                                              |
| `b5.pays_off` emptied, `b3` still plants                               | SCR-013 warning: `b3` plants something that no later beat pays off                                                       | Pay it off in a later beat that names `b3` in `pays_off`, or drop the plant. A plant is a promise to the viewer.     |
| `b2.pays_off` names `b3`                                               | SCR-013 warning: `b2` pays off a beat that does not come before it                                                       | Name a beat that starts earlier, or move the payoff after `b3`.                                                      |
| `b3.plants` removed, `b5` still pays off `b3`                          | SCR-013 warning: `b5` pays off a beat that plants nothing                                                                | Plant something in `b3`, or name the beat that planted it.                                                           |
| `b5.pays_off` names `b9`, a beat the package does not have             | SCR-036 error: `b5` pays off a beat that the package does not have; SCR-013 adds a warning for the plant left unpaid     | Name an id from the beat table. The id is spelled as in `id`, and no waiver covers it.                               |
| A beat rewritten after a finding of a judged rule was recorded on it   | PKG-018 error: the finding quotes a text that the package no longer holds, and the script is not written yet             | Judge the rule again on the beat as it stands, so that `dramakit review record` replaces the entry (`drama-review`). |
| `b3.id` set to `b2`                                                    | SCR-038 error: the beat id `b2` is already the id of `script.beats[1]`, told at `script.beats[2].id`                     | Give one of the two beats another id, then point every `pays_off` that names it at the right one.                    |
| `b2` relabelled `development`, `b4` relabelled `catalyst` (30 to 42 s) | SCR-012 warning: the catalyst beat lies outside the window where the template puts the catalyst                          | Move the incident up, or choose another template. A slow reveal is a waiver with a reason.                           |
| An 8 s opener labelled `development` in front of the hook              | SCR-011 warning: the hook beat starts after the hook deadline; TIM-003 follows when the extra beat pushes the count over | Open on the hook. A scene of establishing is not a beat (SCR-029).                                                   |
| `b4.state_change` blank, `b3.carried_by` missing                       | SCR-006 and SCR-007 errors                                                                                               | Write what is true at the end of the beat and was not at its start; name the one channel that carries it.            |
| `b3.location_id` set to `shed`                                         | SCR-015 warning: the beats change location more often than the runtime pays for                                          | Let the beat happen where its neighbours do, or give the piece more time. A change costs a beat.                     |
| `act` written on `b1` and `b2` only                                    | SCR-034 errors, one for each beat without it: the beat names no act, though other beats do                               | Name the act of every beat, or of none (`long-form.md`).                                                             |

Read the thresholds with `dramakit data show family hook_deadline`, `dramakit data show family beats_per_minute` and `dramakit data show template one-act@1`; never copy them from a message quoted here.

## A song and its sections

A music video is also read against its song, and the package of the table above is not one. TIM-017 (`budget.song_section_edges`) is asked of the `music-video` family only. It compares the `start_s` of each section after the first with the `start_s` and `end_s` of the beats, to the tolerance for float noise in seconds, and warns at the section when no beat starts or ends there. A copy of the contract example `harbour-morning` made a music video, with sections at 0, 5 and 12 s, printed this among its findings (run of 2026-10-30):

```text
brief.song.sections[1].start_s  warning  TIM-017  The song section 'verse' starts at 5 s, and no beat starts or ends there; it falls inside beat 'b1', from 0 s to 8 s.
    checked: brief.song.sections[1].start_s is 5; script.beats[0] runs from 0 to 8, and no script.beats[] start_s or end_s is the same second
    fix (creative): End a beat at 5 s, the start of the section 'verse', and start the next one there: cut the beat that holds that second in two, or move its edge. If the cut is meant to fall off the start of the section, waive this with that reason.
```

A cut adds a beat, so the count is read again against the band (TIM-003) and the new beat gets an event of its own, never a pause (SCR-009). The first section starts the piece and asks for no edge, and a section at or past the end of the piece asks for none either. The rule can be waived, with the reason the user gives for a cut that falls off the section start.

## Waivers

Only a rule whose override is `with_reason` can be waived. SCR-006, SCR-007, SCR-008, SCR-034, SCR-036, SCR-038 and TIM-002 are `never`: fix the beat. PKG-018 is `never` too: quote the text as the beat has it. `dramakit rules show <rule>` prints the override.

A decision of the user is written by `dramakit review decide` and never by hand, because `tail.findings` has one writer. The user's reason goes into a decisions file. A scripted finding is copied by the command from the JSON report of the check, given with `--live`, and stamped with today's date:

```bash
mkdir -p .mz/task/<task>/story-check
dramakit check <package> --stage story --json > .mz/task/<task>/story-check/report.json
dramakit review decide <package> .mz/task/<task>/decisions.json --live .mz/task/<task>/story-check/report.json --role writer
```

`decisions.json` is a list with one object for each decision. A waiver names the rule, the path of the finding and the user's reason. A judged finding that the user keeps carries the finding itself beside the reason: its severity, its message, and a quote that holds an excerpt of the artifact in double quotes, found at the path.

```json
[
  {"rule": "SCR-012", "path": "script.beats[3].start_s", "decision": "waive", "reason": "<reason>"},
  {"rule": "SCR-024", "path": "script.beats[5].state_change", "decision": "keep", "reason": "<reason>",
   "severity": "info", "message": "The grey light of b6 is a second light in a one-hour night.",
   "quote": "b6 reads \"at grey light the lower rows stand alive\""}
]
```

The check then prints `waived on <date>: <reason>` under a waived finding and counts it as waived. A waiver covers the finding of its rule, path and quoted text: a path that matches no finding of the report is refused, a second waiver of the same finding is refused, a rule whose override is `never` is refused, and a waiver lapses when a later edit changes the quoted data. After the start of `b4` moved from 30 s to 31 s the check printed the finding again with `note: the waiver of <date> for SCR-012 at script.beats[3].start_s was given for other quoted text, so the finding is open again`, and the user decides anew. All decisions of a file are written, or none. The whole procedure is in `<plugin>/skills/drama-review/references/records.md`, 'Waivers, dismissals and carry-over'.

A rule is waived or kept only when `dramakit rules show <rule>` prints `override: with_reason` for it, as it does for SCR-009 and SCR-012. A kept judged finding also goes under `## Decisions` in the run state as `G2 kept: <rule>, <quoted beat>, <reason>, <date>`, and the gate text lists it.

Waive or keep only what the user decided. A reason such as 'the story needs it' is the writer's wish and waives nothing; the reason is the user's, quoted from the gate or the chat. The gate text lists every waiver (read from `tail.findings`) and every kept finding (read from the run state), so the approval covers them.

## Skipped checks

A check with nothing to read is skipped. It raises no finding and does not count as run, so `no findings` alone does not say that it held: read the `skipped` lines under the `checks:` line every time. Relabelling `b1` of the worked example from `hook` to `development` printed `no findings` and this line:

```text
skipped SCR-011 budget.hook_deadline: no beat has the function hook, the hook stage of one-act@1
```

Relabelling `b2` to `development` skipped SCR-012 the same way: `no beat has the function catalyst, the catalyst stage of one-act@1`. The deadline and the window were not tested, so give the stage to the beat that carries it. When the template places no such stage, the reason says so (`the structure template hook-retain@1 places no catalyst`), and the gate text quotes the line.

## Counts by hand

Four counts depend on what the scripts cannot read yet, the first only when SCR-015 is skipped. Make them before the gate and print the numbers in the reply.

1. **Place changes (when no beat names a place, SCR-015 skips).** Walk the beats and write the place of each. Count the switches. The check allows the rate times the runtime over 60, rounded up: read the rate with `dramakit data show family location_changes_per_minute`. A change costs a beat.
1. **Speakers.** Count the distinct voices that speak or sound in the beats. Compare with `dramakit data show family speaker_limits` for this runtime.
1. **Channels (SCR-027 and SND-007 read `carried_by` later).** Count the beats whose `carried_by` is `dialogue`, divide by the beat count and compare with the share `dramakit data show family dialogue_only_share` prints for the text mode. Make sure one beat is carried by `sound`, unless the text mode is `speech_first`. In a wordless brief no beat may be `dialogue` or `narration`.
1. **Exposition (SCR-014 reads the template later).** The first beat of the exposition stage of the template must start by the share that `dramakit data show template <name>` prints for `exposition`. Compute the second and compare with the start of that beat.

SCR-023 (the motif prop returns in the first, a middle and the last beat) reads shots, which do not exist yet. The motif is planned in `story.md` with its three beats, and `drama-shots` lists the prop later.
