# Checks

<!-- toc:start -->

## Contents

- What the script stage checks
- Running the check
- Silent passes
- Reading the report
- Filling the fields

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`. `<film>` is the film folder (`NightBakery`), and `<task>` is the run folder under `.mz/task/` (`2026_10_25_drama_script_night_bakery`).

## What the script stage checks

`dramakit check <package> --stage script --strict` runs the scripted rules of every stage up to the script and counts the rules of later stages as left for them. It ends with a `checks:` line that counts the rules run, skipped and left for later stages, and one `skipped` line for each check that could not run. The scripted rules of this skill and their groups:

| Group    | Rules                                                | What they catch                                                                                                    |
| -------- | ---------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------ |
| fountain | SCR-001, SCR-002, SCR-003, SCR-004, DLG-012          | a broken file, metadata, named feelings, camera words, speech in an action line                                    |
| speech   | DLG-001, DLG-002, DLG-003, DLG-004, DLG-008, DLG-013 | pace outside the band, too many speakers, repeated phrases, stock lines, lip-sync load, speech in a wordless piece |
| budget   | SCR-005, SCR-014, TIM-009                            | anchors, the exposition deadline, the length of the script                                                         |
| plan     | SCR-027, SND-007                                     | too many beats on dialogue alone, no beat carried by sound                                                         |
| package  | SCR-035                                              | the script departs from the words of the user's script (`references/supplied-script.md`)                           |

The `reviewer` rules are judged by hand (`references/judgement.md`). Some of the scripted checks pass or skip without measuring anything at this stage: see 'Silent passes'.

Severity decides what blocks. An error blocks. A warning blocks under `--strict`. An `info` finding (SCR-027 and SND-007 are of this kind) never blocks: it is fixed, or named in the gate message with the reason it stays. A finding with a waiver on record does not count (`references/judgement.md`, 'Waivers').

## Running the check

```bash
dramakit check <package> --stage script --strict
```

It exits 0 when no error stands (and no warning, with `--strict`), 1 when one does, and 2 when it cannot run. The message of an exit 2 names the missing part and the skill that writes it, such as `script.format is missing: the stage script (skill drama-script) writes it` before the fields of step 5 are filled. A finding with a waiver on record prints a `waived on <date>: <reason>` line, `waived on <date> by the agent: <reason>` where the agent gave it, and does not count. `--group <name>` runs one group of the table alone, which is quick while one kind of finding is fixed; the run that counts is the whole one. `--json` prints the report as data (`findings`, `ran`, `skipped`, `later`), the form that a waiver reads (`references/judgement.md`, 'Waivers and open items'). `dramakit rules list --skill drama-script` names the rules of this skill.

## Silent passes

A check that finds nothing has not always measured something, and a skipped one has measured nothing. The cases to know:

- SCR-014 measures the first beat whose `function` is the exposition stage of the template (`dramakit data show template <name>` prints it: `catalyst` for `one-act@1`). With no such beat it is skipped (`no beat has the function catalyst, the exposition stage of one-act@1`), and so it is for a template that places no exposition, such as `recap@1`. The targets table names that beat; when there is none, the gate message says under Assumptions that the exposition deadline was not measured.
- SCR-013, SCR-034 and SCR-036 belong to `drama-story` and read the same beats. SCR-013 is skipped when no beat plants or pays off anything, SCR-036 when no beat pays anything off, and SCR-034 when no beat names an act, which holds for every piece under 2 min.
- DLG-008 is skipped at this stage: its `skipped` line says that narration is not written yet, because `drama-audio` writes the records it weighs. The words one clip carries stay in the targets table until then.
- CHR-001 and CHR-003 hold the cues to the character list and are skipped as well (`shots is not written yet`), so a cue spelled `NEL` for `NELL` raises no finding at this stage. The cues are compared by hand: `grep -nE '^[A-Z][A-Z0-9 .()-]+$' <film>/drama/script.fountain | grep -vE '^[0-9]+:(INT|EXT|I/E)[. ]'` prints them, and each one, without its extension in brackets, is the `id` or the `name` of a character of the package, in capitals. The bakery prints `NELL (V.O.)` and `BAKER` against `nell` and `baker`.
- A rule whose modes exclude the brief is not listed at all, neither as run nor as skipped. In footage mode DLG-001, DLG-008 and SCR-002 are absent from the report.
- SCR-035 is skipped when the brief records no supplied script (`the brief records no supplied script, so none is kept as it came`). A pass of it means something only with a supplied script (`references/supplied-script.md`).
- DLG-013 is skipped unless the brief orders a wordless piece (`the brief does not order a wordless piece`). In a wordless piece it is the check that finds speech in the script (`references/modes-and-families.md`, 'Wordless pieces'), and DLG-001 is skipped there, since no speech band applies.
- DLG-012 finds speech by its quotation marks, and unquoted speech by `I` or `you`, a question mark or a leading dash. A line of speech with none of these and no cue reads as an action line to the lint, so the writer reads for it.
- No scripted check reads `brief.constraints`, a list of free-text entries that no script can hold a scene against, so a clean report says nothing about a thing to include or a thing to avoid. SCR-037 is judged by hand (`references/judgement.md`), and before it the writer reads each row of the constraint map of `story.md` against the scenes.

## Reading the report

- The path column says where: `script.words` for the length, `script.beats[1].anchor` for an anchor, a file and line for a line of the script.
- `checked:` is the field and the condition the check read. A `creative` fix is a suggestion and the writer's choice; a `mechanical` one is applied as printed.
- A finding of another skill's rule is named to the user and handed to its owner (`dramakit rules show <rule>` prints `skill:`). CHR-001 and CHR-003 belong to `drama-bible` and hold the cues to its character list, but they do not run here (see 'Silent passes'): a misspelled cue is fixed here, a missing character goes back to `drama-bible`.
- Every check that did not run has a `skipped` line with its reason, and the `checks:` line counts them. They are not passes: the gate message names those that concern this stage.
- The report is exact in `--json`: each finding carries `rule`, `severity`, `path`, `quote`, `skill`, `status` and, when waived, `waiver`.

## Filling the fields

The fields `script.sha256` and `script.words` are read by PKG-003 and PKG-004, rules of `drama-package` that run after this stage, so this stage fills them from the file with one command:

```bash
dramakit script fill <package>
```

The command writes the hash of the bytes of `script.file` and the word count that PKG-003 compares (the `words` of `dramakit fountain lint --json`), leaves a value that is already right alone, and prints `<slug>: filled` with the fields it wrote, or that both already match. It then checks the anchors and prints `anchors: all <n> beats are found in <file>, in order`, exit 0. When anchors do not fit it prints `<n> anchors of <n> beats do not fit <file>:` and one line for each, with the path of the anchor in the package and the reason (words not in the script, or no anchor at all), and exits 1; the fields are written all the same. Exit 2 means the command could not run, such as `script.file is missing: the stage script (skill drama-script) writes it`. The command never writes `script.format`, `script.file` or an anchor: those are the writer's (`SKILL.md`, step 5). Any edit of the text makes the fields stale, so the command runs again after the last edit, and a package that `drama-package` sealed earlier needs its seal again (`dramakit package seal`, run by that skill). With a supplied script `script.sha256` is the hash of `script.fountain`, which differs from `brief.source_script.sha256` unless the file went in byte for byte (`references/supplied-script.md`).
