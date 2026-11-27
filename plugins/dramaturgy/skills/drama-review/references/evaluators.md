# Evaluators: depth, passes and what a judge is given

<!-- toc:start -->

## Contents

- Depth by runtime
- The passes
- Extra readings
- Running a round of passes
- The answer and the gate
- The cut round
- A pass on the contract example

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`. `<round>` is the folder of one round, `.mz/task/<task>/r1/` or `r2/` (`references/triage.md`, 'Run state').

## Depth by runtime

Plugin design, 2026-10-18, says what each length adds. It says neither which rule each pass reads nor what becomes of the rules of a pass that does not run yet, so the split is a plugin decision of 2026-10-28 and UNTESTED: no run has compared it with another split. The ladder and the split are data of the plugin: `dramakit data list review` prints the rows and `dramakit data show review class.120` one row with its sources. `dramakit review plan` prints them applied to the package at hand and is the authority; a test of the plugin compares this table with the plan of every class and mode.

| Runtime class | Generated and mixed                                                                 | Footage                                                               | Audition                                                   |
| ------------- | ----------------------------------------------------------------------------------- | --------------------------------------------------------------------- | ---------------------------------------------------------- |
| 30 s          | `general`                                                                           | `general`                                                             | none                                                       |
| 60 s          | `general`, `pacing`                                                                 | `general`, `pacing`                                                   | none                                                       |
| 120 s         | `general`, `pacing`, `continuity`, `theme-tone`                                     | `general`, `pacing`, `theme-tone`                                     | none                                                       |
| 300 s         | `general`, `pacing`, `continuity`, `theme-tone`, `speakability`, `generator-linter` | `general`, `pacing`, `theme-tone`, `speakability`, `generator-linter` | dialogue scenes, paid; planned by `drama-audio`, read here |

Each pass of a row is one judge run; an audition is not one. A footage row has no `continuity` because every rule of that pass applies to the generated and mixed modes only (`dramakit rules list --mode footage` leaves them out), and a pass with no rule does not run. `--skill` and the family of the brief narrow the rules the same way, so the plan of one skill runs some of the passes of its row and never one that the row lacks.

The class is the first of 30, 60, 120 and 300 s that is at least `brief.runtime_s`; a longer piece takes the last. The scripted half runs in full at every class.

A pass that does not run at the class does not drop its rules: they fall to the `general` pass, so no judgement rule goes unread at 30 s. Deeper means more specialists with narrower reads, not more rules.

An audition is a paid listen to how dialogue sounds, made as voice lines on fal. This skill never makes a paid call and never asks for one: `drama-audio` asks the cost question once, when the G4 line of `dramakit gates` says `per act`, hands the audition to `fal-assets` of the `fal-media` plugin, which holds the cost cap, and records the status in its run state as `Audition: <audition>` (`<plugin>/skills/drama-audio/references/modes-and-gates.md`, 'The audition and its cost question'). Where the table shows an audition, `dramakit review plan` also prints an `audition:` line that says the same. This skill reads the status with `grep -h '^Audition' .mz/task/*_drama_audio_<task_slug>*/state.md`, where a run state with no such line and no run state at all (zsh answers `no matches found`) both read as `not run`, and reports it as it stands. Until the status is `done`, the speech rules stay open as human checks (`references/triage.md`, 'Human checks').

## The passes

- `general`: the whole artifact in one read. It takes every judgement rule that no specialist takes (concept, structure, characters, dialogue, the declared mode, and in an ad the one action asked of the viewer, SCR-042) and gives the verdict. On the stages story, script and package it also scores the rubric (`references/rubric.md`). It labels each beat, spoken line and fact and the end of the core conflict, words that the gate counts and that never become findings (`references/judge-brief.md`, 'Labels').
- `pacing`: the rhythm of beats and shots against the runtime. Extra reading: the clip plan.
- `continuity`: what holds across cuts, such as eyelines, screen direction and props (SHT-027), an object that returns declared as a prop (SHT-036), the size of subjects that share a frame (SHT-037), clothes that change on a cut and never inside one clip (SHT-039), an ad's product that changes its shape, colours or label from shot to shot or from the user's photo (SHT-098), a move into, onto, out of or off something that no position records (SHT-083), and a line of the script that breaks an earlier line or a story fact still in force, quoted with both places (SCR-039; `references/judge-brief.md`, 'Plot holes'). Below 120 s SCR-039 falls to `general` with the other rules of this pass. Extra reading: the ledger. SHT-039 reads the `action` and the `looks` of the shots in play order from `view.json`; SHT-083 reads the `action` and the `positions`.
- `theme-tone`: tone, claims, style and motif against the brief, and the constraints of the brief: each thing to include is in a scene (SCR-037) and in a named shot (SHT-034), and nothing to avoid is in any. The judge answers each rule with a carry table (`references/judge-brief.md`, 'Constraints and content risk'). In a music video whose brief records a lyric file it also reads that no lyric line is shown literally as it is sung (SHT-076), from `lyrics.txt`.
- `speakability`: how lines sound said aloud. Extra reading: the speech rates.
- `generator-linter`: what the video model is asked to do in each shot, what the content policy of the generator restricts in a shot (SHT-035), and whether the action of a shot can happen inside one clip (SHT-050). Extra reading: the profile rows.
- `cut`: the bound cut, never the package, so it joins no runtime class and runs alone in a round given the manifest that `dvr-manifest bind` wrote (`dramakit review plan <package> --cut <file>`). It judges the hook on the frames by the hook deadline (SCR-040), the story with the sound off (SCR-041), the pace on the bound lengths (TIM-019) and, in a music video, the anchor image of the chorus and the bridge (SHT-079); the scripted SHT-077 and SHT-078 come with the round (see 'The cut round'). A round on the package idles its rules.

Each judgement rule names its pass in the `evaluator` field of the rules file, and `dramakit review plan` prints the passes with their rule ids.

On an episode of a series the scripted half also holds the package to the canon of its bible, CAN-001 to CAN-011 (`dramakit check --group canon`, read at the episode's story time). Every finding of them blocks and none is waived; a piece that is no episode never runs them. CAN-018 is a warning too: when the series sets `format.next_card` and the bible lists the next episode, the call to action names it by number and by title. CAN-017 is the other warning among them: it reads the world rules of the bible, not the package, and flags a rule that says episodes stand alone while `format.continuity` is serial or unset; the owner answers it with `drama-series`, which sets the field when they say episodes carry nothing over (the word list is UNTESTED).

## Extra readings

A pass reads `view.json`, `script.txt`, `audio.txt`, `shots.txt`, `parts.txt`, `timeline.txt`, `lyrics.txt` when the round folder has it, and its own `<round>/<pass>.rules.md`. Some passes read one file more, `<round>/<pass>.inputs.md`, made from the output of a command so that the judge never works from memory:

| Pass               | The file holds                                                           | Made with                                                                                                                                                                                                                                                                                                |
| ------------------ | ------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `general`          | with a rubric: the data rows its criteria need and the brief view        | `dramakit data show family hook_deadline`, `dramakit data show template <structure_template>`, `dramakit data show family speech_band`, `dramakit data show profile <profile>/beat_price_s` and `.../clip_window`, `dramakit producibility <package>` and `dramakit view <package> brief`, into one file |
| `pacing`           | the clip plan (generated and mixed modes)                                | `dramakit plan <package>`                                                                                                                                                                                                                                                                                |
| `continuity`       | the ledger, with its axis flips                                          | `dramakit ledger <package>`                                                                                                                                                                                                                                                                              |
| `theme-tone`       | nothing: the brief is in `view.json`, and the lyric file in `lyrics.txt` |                                                                                                                                                                                                                                                                                                          |
| `speakability`     | the speech rates                                                         | `dramakit rates list`                                                                                                                                                                                                                                                                                    |
| `generator-linter` | the profile rows that the shots are held to                              | `dramakit data show profile <profile>/beat_price_s`, `.../clip_window` and `.../content_filter`, into one file                                                                                                                                                                                           |

For the rubric inputs of `general` that is, command by command:

```bash
dramakit data show family hook_deadline > <round>/general.inputs.md
dramakit data show template <structure_template> >> <round>/general.inputs.md
dramakit data show family speech_band >> <round>/general.inputs.md
dramakit data show profile <profile>/beat_price_s >> <round>/general.inputs.md
dramakit data show profile <profile>/clip_window >> <round>/general.inputs.md
dramakit producibility <package> >> <round>/general.inputs.md
dramakit view <package> brief >> <round>/general.inputs.md
```

The brief view gives the rubric the gaps of the brief and, when the tail holds a waiver, ends with 'Accepted risks': one line for each rule whose findings an earlier round waived, who waived them and why, never the findings (`references/rubric.md`). A judge weighs it for the rubric only and judges every rule on the artifact as it stands.

SHT-035 reads the `content_filter` row, so the file of the pass that holds the rule (the plan names it) takes `dramakit data show profile <profile>/content_filter` too, written with `>>` after the other rows or with `>` when the file is new.

A footage package has no clip plan and no profile: `pacing` and `generator-linter` read the view alone, and the rubric inputs of `general` leave out the profile rows. The passes it runs are the Footage column of the table in 'Depth by runtime'. The command output is written to the file as it is printed, never summarised.

## Running a round of passes

Once per round, from the repository that holds the package:

```bash
dramakit check <package> --stage <stage> > <round>/check.txt; echo "exit $?" >> <round>/check.txt
dramakit check <package> --stage <stage> --json > <round>/live.json
dramakit review plan <package> --skill drama-<stage>
dramakit review view <package> <round>
```

The first two commands exit 1 when a scripted finding blocks; that is a result to quote in `review.md` (the last line of `check.txt` holds the exit status), not a failure of the round. A package that stops before the stage exits 2 with a message that names the missing part and the skill that writes it, which stops the round. For the whole package use `--stage package` and leave out `--skill`: `--skill drama-package` plans no run, since the package owns no judgement rule of its own.

`dramakit review plan` prints a `class` line, one `pass` line per pass with its rule ids, an `idle` line for each rule whose parts the package holds empty (`narration` `[]` for SND-005 and SND-009), an `all rules:` line that joins them all, idle rules included (the list `dramakit review record` takes), and `judge runs: <n>`. No judge reads an idle rule: `review.md` gives it `not_applicable` with the reason of its line, and a pass whose every rule idles is not run. The rules of the `cut` pass idle with `no bound cut` in every round on the package and stay off its `all rules:` line, so recording such a round leaves what a cut round found. That count is the commitment: it is shown to the user, with the audition status, before the first judge starts. `dramakit review view` writes into the round folder what the judges read: `view.json` (the package without its tail), `script.txt` (the script, one numbered line each) `audio.txt` (the brief fields, the voices, the beats, the shots and the narration, audio cue and overlay lists, one item to a line, for the rules about sound) and `shots.txt` (each shot in play order with its act, its seconds on the timeline and its beat, then its fields as paths below the shot, for the rules about shots; `--act <act>` keeps the shots of one act and the shot on either side), `parts.txt` (every other value of the package, one to a line under its path) and `timeline.txt` (the main line against the runtime, each beat with its seconds, the main-line shots that fill it and their sum, its inserts, then each song section with its beats, the count of each camera size and angle and every shot's camera). It prints how many package keys, script lines, audio lines, shots, part lines and timeline lines it wrote. A package with shots whose brief records a lyric file (`brief.song.lyrics_file`) also gets `lyrics.txt`: each line of an LRC file at its second of the song with its section and the shots on screen, or a plain file numbered and marked untimed, and the report says which. A lyric file whose bytes no longer match the hash of the brief stops the view with exit 2 before any file is written; the brief records the file again first (`drama-brief`). The words stay in the round folder and never enter the package.

Once per pass, with the ids of the plan line:

```bash
dramakit review rules <rule ids> <round>/<pass>.rules.md
```

The command writes one line per rule, the id, the highest severity the rule may carry and the statement, as in `SCR-029 (warning at most): …`, and refuses an id that is no judgement rule. Then comes the extra reading, if the pass has one. The judge is a fresh subagent: the `Agent` tool with `subagent_type` set to `dramaturgy:drama-judge`, the plugin's read-only judge with Read and Grep alone, never `general-purpose` (it can write and run commands, which a judge needs neither of) and never a fork (a fork carries the writer's context into the read), and no `model` argument, so the session default applies. Its prompt is these lines and nothing more:

```text
Read <plugin>/skills/drama-review/references/judge-brief.md and follow it.
Round folder: <round>
Pass: <pass>
Rubric: <rubric>
```

with `<plugin>` and `<round>` written as absolute paths. No opinion about the artifact, no earlier finding and no word from the writer goes into the prompt. The passes do not depend on each other, so all judges start in one message and run side by side. A judge never sees another judge's answer.

A run is not cheap. The two judges of the example below, each with a rubric and a 16 second package, took about 16 and 20 minutes and 239,000 and 271,000 tokens (two runs on 2026-10-25, session default model; UNTESTED as typical figures). The user is told to expect minutes, not seconds, when the number of runs is stated.

## The answer and the gate

The judge returns one JSON object as its final message. The orchestrator writes that text, unchanged, to `<round>/<pass>.answer.json`; a header or an indent that the tool adds around the object is not part of the answer, and the gate reads from the first `{` to the last `}`. Then it runs:

```bash
dramakit review gate <package> <rule ids> <round>/<pass>.answer.json <round>/<pass>.accepted.json
```

The gate prints one line per finding, a rubric line, any problem and a summary, and exits 0 only when nothing was withdrawn, unjudged or wrong in form (1 otherwise, 2 when it cannot run). The lines:

| Line                                              | Meaning                                                                                          | Action                                                                                         |
| ------------------------------------------------- | ------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------- |
| `kept RULE PATH`                                  | the rule, the quote and the place checked out; the finding went to `<pass>.accepted.json`        | none                                                                                           |
| `kept RULE PATH (earlier decision carried)`       | the same, and the user decided this finding in an earlier round for this very quoted text        | none; the decision stays (`references/records.md`, 'Waivers, dismissals and carry-over')       |
| `note: the waiver of DATE for RULE at PATH …`     | a waiver of an earlier round was given for other quoted text, so the finding is open again       | list it in `review.md` as a note; the finding goes to the triage as a new one                  |
| `withdrawn RULE PATH: reason`                     | the finding cannot be confirmed against the artifact (`references/records.md`, 'Quote and path') | list it in `review.md` under 'Withdrawn by the gate'; do not repair or re-ask                  |
| `no rule PATH: message`                           | a plain defect that no rule names; its quote and place checked out                               | list it in `review.md` under 'No rule'; it is never recorded                                   |
| `withdrawn no rule PATH: reason`                  | such a note whose quote or place cannot be confirmed                                             | list it in `review.md` under 'Withdrawn by the gate'                                           |
| `note: RULE answered finding and no …`            | the judge claimed a finding and none survived                                                    | list it in `review.md` as a note                                                               |
| `problem: …`                                      | an entry of `checked`, the verdict or the rubric is malformed                                    | list it in `review.md`; a rule it leaves unjudged is repeated once (below)                     |
| `verdict: V; unjudged: IDS`                       | the verdict word (`none given` when missing) and the rules the judge never answered              | repeat the pass for the unjudged rules once                                                    |
| `rubric: TOTAL of 24; zero on LIST; band B (WHY)` | the rubric total, its zero criteria and its band, with the reason for the band                   | to `review.md`; the band joins the verdict (`references/records.md`, 'The verdict of a round') |
| `label left out KIND PATH: reason`                | a label of the `general` pass whose kind, word, unit or quote does not hold; it is not counted   | list it in `review.md` as a note; it never withdraws a finding or fails the gate               |
| `labels: KIND WORD N, …`                          | the count of each word of each label kind, in the order of `dramakit data list review`           | to `review.md` beside the rubric line; advisory, it never moves the verdict                    |
| `gate: …`                                         | how many findings were kept, withdrawn and left unjudged                                         | to `review.md`, one line for each run                                                          |

A gate line `note: the waiver of DATE for RULE at PATH is not the user's …` means that a waiver the agent gave, or one that names nobody, stands for no error: the finding is kept without it, goes into `review.md` as a note and goes to the triage, where only the user waives it.

A judge that returns nothing usable is met before the triage. An answer with no `{`, or one on which the gate exits 2, is dispatched once more with the same prompt. An API error, a usage limit or a judge the user stopped is not dispatched again: the rules of that pass go into `review.md` under 'Unjudged' as `no return`, which holds the verdict of the round at `revise`, and the user is told which pass came back empty.

A finding of SCR-039 that quotes one place, or two of which one is part of the other, is withdrawn like any other (`withdrawn SCR-039 PATH: SCR-039 needs 2 quoted excerpts, …`); a plot hole is never written in by hand.

The gate prints no line for the `evidence` of a `checked` entry. For SCR-037 and SHT-034 that evidence is the carry table, so the orchestrator reads it from the answer file and carries it to `review.md` and to the triage (`references/records.md`, 'The file review.md'). A table in that evidence and a finding whose quote holds a second excerpt passed the gate on 2026-10-29 in an answer written by hand on a copy of the contract example; no judge has written either yet: UNTESTED.

A repeat is one more fresh judge for the same pass over only the rules it missed: the ids go to `dramakit review rules` into `<pass>-2.rules.md`, the extra reading is copied to `<pass>-2.inputs.md`, the prompt says `Pass: <pass>-2`, the gate reads `<pass>-2.answer.json`, and the user is told the run was added. A rule still unjudged after the repeat is listed in `review.md` under 'Unjudged' and holds the verdict of the round at `revise` (`references/rubric.md`).

The orchestrator never edits an answer, never adds a finding the judge did not write, and never lowers a severity by hand (the gate lowers it to the ceiling of the tier). Disagreement with a finding is the user's to express in the triage (`references/triage.md`).

The accepted files of all passes of the round, the repeats included, are recorded together (`references/records.md`, 'Recording in the package').

## The cut round

The bound cut is reviewed in a round of its own, once `dvr-manifest bind` of the `davinci-resolve` plugin has written its manifest and `dvr-transcribe --check` has heard it. A speech record exists only for a line that failed the check, so before the check every shot reads as said as written. The round needs ffmpeg and every take of the manifest on disk: a take that is not there stops `review view` with exit 2 before a frame is taken.

```bash
dramakit review plan <package> --cut <file>
dramakit review view <package> <round> --cut <file>
dramakit review rules <rule ids> <round>/cut.rules.md
```

`<file>` is the manifest that `dvr-transcribe --check` wrote. The plan prints `round: the bound cut, read by the cut pass alone` and one `cut` pass at any length, with no audition. Beside the files of every round, the view writes:

- `cut.txt`: a head line with the bound and the planned seconds, the hook deadline of the family with the shots the cut plays by then, and each shot and insert in play order with its scene, beat, key, song section, where it plays, its bound and planned length, a gap or a skip, and its speech records, or `no record: said as written, or not checked`;
- `sheet-01.png` and on, five shots to a sheet, three frames of each at a sixth, a half and five sixths of its window, and `sheets.txt`, which gives each cell its shot, its second in the take and its second on the cut;
- `cut_checks.txt`: the scripted SHT-077 and SHT-078 with their findings, or why one did not run;
- `motion.txt`: the motion of each window against the near-static value (0.4: 28 of 736 takes fall under it, median 4.69, 2026-11-19), UNTESTED as a threshold until a person labels takes still or moving (clip queued).

The judge sees the takes inside their windows, in the order and at the lengths the edit bound. It never sees the grade, the titles, the transitions, the mix or a rendered master, so no rule of the pass reads them; a rendered file is for `resolve-verify` of the `davinci-resolve` plugin. One `dramaturgy:drama-judge` reads the round with `Pass: cut` and `Rubric: no`, and the gate and the record are those of any pass, with `<round>/cut.answer.json` and `<round>/cut.accepted.json`. `dramakit check` reads no cut and lists SHT-077 and SHT-078 as skipped, so `cut_checks.txt` is the scripted half of this round and goes into `review.md` as printed (`references/records.md`, 'The file review.md').

A finding of the cut goes to the writer of its path, usually `drama-shots` (`references/triage.md`, 'Hand-off to the owning skill'), and the user hears with it where the fix lies: a change of the plan there, a new take through `fal-media`, or a re-cut of the same takes through `resolve-assemble-ai-media`. Whether three frames of a shot carry what a viewer reads in motion is UNTESTED.

## A pass on the contract example

The steps above ran twice on 2026-10-25 on a copy of `contracts/production-package/examples/harbour-morning.json` (stage story, family social, mode generated, 16 s). On 2026-10-29 the commands and the shapes of the lines below were checked again on a fresh copy, with answers written by hand in place of a judge. The copy had defects put in: the narrator told a backstory in words, and the second beat recorded no change. Each round was one fresh `general` judge. Two samples prove little about judges: UNTESTED.

Round 1, the plan (rule ids shortened) and the gate:

```text
class 30 s (brief.runtime_s 16)
pass general: <n> rules: SCR-009,SCR-010,SCR-016,...,SCR-032,SCR-033
all rules: SCR-009,SCR-010,SCR-016,...,SCR-032,SCR-033
judge runs: 1

kept SCR-009 script.beats[1].state_change
kept SCR-016 shots[2].action
kept SCR-018 script.fountain:6
kept SCR-022 script.fountain:14
kept SCR-029 shots[0].action
kept SCR-030 script.beats[0].state_change
rubric: 13 of 24; zero on 3, 4; band redo (total below …)
verdict: revise; unjudged: none
gate: 6 kept, 0 withdrawn, 0 unjudged
```

Of the six findings, two fell on the defects put in (SCR-009, SCR-018), one on a shot that the example already had (SCR-029, an opening with nobody in frame) and three were calls of judgement (SCR-016, SCR-022, SCR-030). No quote was withdrawn. The word of the judge was `revise` and the band was `redo`, so the verdict of round 1 was `redo`. The triage was played in scratch files with reasons written for the test: SCR-029 and the scripted TIM-009 waived, SCR-016 dismissed, the other four judged findings fixed.

Round 2 followed four repairs written by hand for the test, one per fix. The gate kept one finding (SCR-030, aimed at a stock image that a repair had brought in), the rubric came to 16 of 24 and the band to `revise`. The shot text of SCR-029 had not changed, and the second judge found that its rule held. The waiver of round 1 stays on record while its quoted text stands in the artifact, and leaves it only when that text goes (`references/records.md`, 'Waivers, dismissals and carry-over'). One pair of runs cannot say how often two judges differ on the same text: UNTESTED. A finding that vanishes between rounds is not proof of a repair.

The two rounds changed the skill in two places:

- The judge of round 1 wrote that the hook deadline, the turn position and the speech band were not in its files, so a pass with a rubric now gets `<pass>.inputs.md`.
- The judge of round 2 saw that the repair named a boot that no shot, prop or asset holds, a defect that no rule names, and left it inside an evidence string. The `no_rule` list exists for that.
