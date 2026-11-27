# Records: findings, quotes, recording and decisions

<!-- toc:start -->

## Contents

- The fields of a finding
- Quote and path
- Recording in the package
- The canon round
- Waivers, dismissals and carry-over
- The verdict of a round
- The file review.md
- Sources

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`. `<round>` is the folder of one round (`references/triage.md`, 'Run state').

## The fields of a finding

A finding has the shape of `$defs/finding` in `contracts/production-package/schema.json`: `rule` and `message` are required and nothing else may be added. The judge writes some fields and the gate fills the rest from the rule's own row, so a judge can neither invent a tier nor claim a status.

| Field           | Written by                 | Content                                                                                                 |
| --------------- | -------------------------- | ------------------------------------------------------------------------------------------------------- |
| `rule`          | judge                      | the id of a rule of the pass, such as `SCR-029`                                                         |
| `tier`          | gate                       | from `dramakit rules list --json`                                                                       |
| `severity`      | judge, lowered by the gate | `info`, `warning` or `error`, never above the ceiling of the tier (the header of `dramakit rules show`) |
| `message`       | judge                      | what is wrong at that place, one sentence                                                               |
| `quote`         | judge                      | the field, the exact text and the condition (next section)                                              |
| `skill`         | gate                       | the owner of the rule                                                                                   |
| `path`          | judge                      | one place in the package or the script (next section)                                                   |
| `fix_kind`      | judge, defaulted by gate   | `mechanical` or `creative`; the gate writes `creative` unless the judge claimed `mechanical`            |
| `suggested_fix` | judge                      | optional; names what else the quoted text carries (`references/judge-brief.md`, 'A finding')            |
| `status`        | gate                       | always `unverified`: only a script verifies. A dismissal by the user sets `contradicted`                |
| `refs`          | judge                      | the ids the finding touches, such as `b1` or `s02`                                                      |
| `waiver`        | `dramakit review decide`   | `reason` in the user's words, `on`, a real calendar day, and `by`: `user`, or `agent` when left out     |

A finding stands while it has no waiver and its status is not `contradicted`. The definition of `fix_kind` and the closed list of rules are in `references/judge-brief.md`.

## Quote and path

PKG-011 (`dramakit rules show PKG-011`, override `never`) makes every judged finding quote the field and the condition it checked. Form: the field path, `is` or `reads`, the exact text in double quotes, a semicolon, the condition that fails.

```text
script.beats[0].state_change is "an empty misty harbour becomes a working morning"; the change belongs to the place and nobody acts in it
script.fountain:3 reads "Mist lies on flat water" and no person acts in the line
```

Not a quote: `the first beat is weak` (no text of the artifact), `shots[].action` (a wildcard names no place).

The `path` names one place: dotted keys into the package, a bracket holding an index or the id of the item (`shots[2].action` or `shots[s03].action`, one place when `s03` is the third shot), or the script file and a line (`script.fountain:3`), where the file is `script.file` of the package or its basename and lines count from 1 as in `script.txt`. A path to a whole list or object is allowed when the quoted text lies somewhere inside it.

`record` and `decide` store a place in a list by the id of its item, where the item has one that no other item of the list shares, and only while the quote still lies there; so a beat or a shot added in front moves neither a finding nor its waiver. An entry that has already gone stale is kept as written until the next `record`, which drops it (see below). A script line has no id: lines added above it move the place, and the finding is judged again.

`dramakit review gate` checks what a script can check about a finding. It cannot judge the condition, so the user still reads each one. The steps, in order:

1. The rule belongs to the pass, the severity word exists and every required field is non-empty text.
1. The quote is not the message.
1. The quote holds at least one double-quoted excerpt of 3 or more characters (shorter pieces prove nothing; the length is an engineering choice, UNTESTED), and every excerpt is found in the artifact: any text of the package without its tail, a script line or a script paragraph. Case, spacing, curly quotes and long dashes do not matter, and an ellipsis splits an excerpt into pieces that are looked up one by one.
1. The path names a place, and at least one excerpt lies under it.
1. No other finding of the same answer has the same rule and place (an index and the id of the item at it are one place).

A finding that fails a step is withdrawn and printed with its reason. It is not repaired and not asked again; `review.md` lists it under 'Withdrawn by the gate'.

A defect that no rule names still matters to the user. The judge lists it in `no_rule`, and the gate checks its quote and place like a finding's and prints `no rule PATH: message`. That line goes into `review.md` under 'No rule' and is never written to `tail.findings`.

## Recording in the package

`tail.findings` of the package holds two kinds of entry:

1. **Judged findings**, the open set of the review. `dramakit review record` replaces the entries of the rules judged in this round with the findings the gate kept and leaves the entries of other rules alone, but for a judged one whose quoted text is gone from the package: that goes with a `note:` line, so that a fix between rounds does not leave PKG-011 red. The format has no place for a stale entry, so the note in `review.md` is where it stays visible. The history of earlier rounds lives in `review.md`, not in the package. An old entry that nobody decided and no judge repeated goes: it could name a place that the artifact no longer has and trip PKG-011. A waiver or a dismissal stays with its finding (next section).
1. **Waiver records of scripted findings**: a copy of the live finding with a `waiver`, written by `dramakit review decide --live`. `dramakit check` matches a recorded waiver to a live finding by the rule, the place (an index or the id of the item) and the quoted text, and stops counting it. A scripted finding is never copied for any other reason: the check run is its one source, and a retyped copy drifts.

The schema requires `tail` with `findings` and `provenance`, so for a package that has no tail yet `dramakit review record` creates one with an empty `provenance`. `drama-package` fills `provenance` later and must keep `tail.findings` when it does.

```bash
dramakit review record <package> <all rules> <round>/*.accepted.json
```

The list of rules is the `all rules:` line of `dramakit review plan`, so the entries of a pass that was not run stay as they are; the list holds the idle rules too, so an earlier finding of a rule that now has nothing to read is cleared. The rules of the `cut` pass are on that line only in a round on the bound cut: its findings are recorded like any other, with paths into the package, and a later round on the package leaves them. The command refuses a finding of a rule outside that list and then writes nothing (exit 2). It prints a `note:` line for each decision it lets go and ends with `record: <n> earlier findings kept, <n> judged findings written`; every `note:` line goes into `review.md`. The file stays canonical JSON (two-space indent, one trailing newline), written through a temporary file.

After any write: `dramakit check <package> --stage <stage> --group package` (`--stage package` for the whole package) exits 0 and prints no PKG-011 or PKG-018 finding. Once the script exists, PKG-011 holds every recorded quote to the text of the package and the script. Before it exists PKG-011 is listed as skipped and PKG-018 holds each quote to the text of the package, so the gate's look-up is not the only one.

## The canon round

On an episode of a series (`brief.series` set) every round adds the `canon` pass, rules CAN-012 to CAN-016, and the scripted half adds CAN-001 to CAN-011. A round on the bound cut does not. `dramakit review view` writes `canon_sheet.txt` into the round folder, one numbered question for each rule with the canon as of the episode's start quoted from the bible, and the judge answers from that file (`references/judge-brief.md`, 'The canon of a series').

```bash
dramakit review plan <package> --skill drama-review
```

That command prints the canon pass alone, with its five rules and one judge run. For the whole package the pass joins the others in the same plan.

`dramakit review record` with the canon rules in its list does two things beyond the findings: it records `tail.canon` with the sha256 of the bible and of the script the round judged and the time, and it refuses a package that is no episode. The record is what lets the export gate know that a round happened and at which text, so a script or a bible edited afterwards needs the canon re-check below. A round that did not reach the canon pass leaves `tail.canon` as it was.

A judged canon finding is kept like any other, and the export gate reads it from `tail.findings`: it stands until a ruling of the owner on the same rule, episode, path and quote, or until a new round no longer finds it. Its `waiver` or `contradicted` status does not count. The two rounds of the cap hold for canon too, with one exception that is no round: the canon re-check of an applied fix.

### The canon re-check

Any edit of the script after a canon round stales `tail.canon`, and `dramakit package export` then refuses the episode (`tail.canon.script_sha256`). That happens whenever the user picks a Fix in the triage of round 2 that touches the script, even by one word. The route is to run the canon pass once more inside the same round, in a folder of its own such as `<round>/canon-2/`:

```bash
dramakit review plan <package> --skill drama-review
dramakit review view <package> <round>/canon-2
dramakit review rules <rule ids> <round>/canon-2/canon.rules.md
dramakit review gate <package> <rule ids> <round>/canon-2/canon.answer.json <round>/canon-2/canon.accepted.json
dramakit review record <package> <rule ids> <round>/canon-2/canon.accepted.json
```

Here `<rule ids>` are the five canon rules, CAN-012 to CAN-016, as `plan` prints them for the canon pass. One fresh `dramaturgy:drama-judge` reads the canon sheet of the repaired text, exactly as in a round. The re-check is not a third round: it keeps the number of the round it runs in, starts no other pass, asks no triage and hands nothing to a writer. It may judge only the canon rules, replace the judged canon findings and renew `tail.canon`, and it leaves the findings of every other rule alone. It may not run after round 2 for any other reason, repair anything or reopen a finding of another pass. A canon finding it keeps is triaged by the owner like any other (Fix, Retcon or a ruling), and a Fix that touches the script again needs the re-check again. This route was measured once in a field session and is UNTESTED beyond it.

## Waivers, dismissals and carry-over

Four decisions exist, and only the user takes them.

- **Fix.** Nothing is written. The owning skill repairs the artifact (`references/triage.md`), and the next round shows whether the finding is gone.
- **Waive.** Go on despite the finding. Allowed only where the `override` of the rule is `with_reason` (the header of `dramakit rules show <rule>`); a rule with `never` takes no waiver, whatever the reason. The reason is the user's own words, never composed here, and `"by": "user"` records that the answer is the user's. The date is today's, written by the script from the machine clock, so the day is real. A second waiver on the same finding is refused: the first stays on record. Only the user waives an error: `decide` refuses an error waiver whose `by` is not `user`, and `dramakit check` keeps an error standing under such a waiver with a note that says why. A waiver that names nobody, as every one written before 0.10.0 does, reads as `agent`.
- **Resolve (fixed elsewhere).** The finding was right and the owner's Fix was applied, but the text the finding quotes did not change, so a later look still finds the quote. A repair that moves an item the quoted field only mentions is the usual case, such as inserts shifted in time while the shot's action stays as written. Only for a judged finding, and only after the Fix was applied: the package must differ from the one the finding was judged on, which `dramakit review record` records on each finding as `judged_sha256` and `decide` compares with the package now. A package that is unchanged is refused. A finding recorded before that digest existed is resolved on the note alone, and the command says that the change was not checked. The decision needs a `note` that says what changed and where, taken from what the owning skill reported that it changed, such as `inserts i3 and i8 moved from 1.0 s to 1.5 s`; a blank note is refused. A resolved finding stops standing at every gate and the review page, and `tail.findings[].resolution` keeps the note and the day. It does not carry like a dismissal: a later round that finds the same finding again replaces the entry, so it is open again, and `dramakit review record` prints a `note:` line. A resolved finding takes no waiver or dismissal. Use Resolve where Fix was done and the quote still holds, Dismiss where the judge misread, Waive where the finding is right and the user goes on anyway.
- **Dismiss as wrong.** The judge misread the text. Only for a judged finding: its status becomes `contradicted` and it stops standing. An entry at that place whose quoted text is gone from the package and the script, such as a kept finding after a repair rewrote its beat, is dropped instead, with a `note:` line: a stale quote fails PKG-011 whatever its status. A scripted finding believed wrong is a bug of the check: report it to the plugin's maintainers, never edit the check.

The decisions of a triage go into `<round>/decisions.json`; the reasons are typed by the user:

```json
[
  {"rule": "SCR-029", "path": "shots[0].action", "decision": "waive", "reason": "The quiet opening is the point of this piece.", "by": "user"},
  {"rule": "SCR-016", "path": "shots[2].action", "decision": "dismiss"},
  {"rule": "TIM-012", "path": "shots[3].action", "decision": "resolve", "note": "inserts i3 and i8 moved from 1.0 s to 1.5 s"}
]
```

```bash
dramakit review decide <package> <round>/decisions.json --live <round>/live.json --role reviewer
```

A judged finding must already be in `tail.findings`, which `dramakit review record` sees to; a decision on one that is not there is refused. `--role` tells the command who is deciding, so that the refusal names a command that role can run: with `reviewer` it says to record the round first, with `writer` (the skills that write a part) it names `keep`, and without it both are named. `--live` is needed only when a decision waives a scripted finding: the script copies that finding from the check output and refuses a place the output does not hold. `decide` is all or nothing. It prints `waived RULE PATH on DATE`, `dismissed RULE PATH` or `resolved RULE PATH` for each decision, a `note:` line for each entry it drops, and `decide: <n> written`. A refusal is printed as `refused RULE PATH: reason` (for instance a blank reason, a rule whose override is `never`, an error waived not by the user, a dismissal of a scripted finding, a second waiver) and ends with `decide: <n> refused, nothing written` and exit 1. The word `keep` belongs to the writer skills and is not used here.

Carry-over: a decision belongs to a finding by its rule, its place and its quoted text, whether an index or the id of the item names the place. In the next round `dramakit review gate` prints `kept RULE PATH (earlier decision carried)` for a finding with the same three, and `dramakit review record` writes the decision onto the new entry, `by` included. Only the user waives an error: a waiver the agent gave, or one that names nobody, does not carry onto a finding that is an error, so the gate prints `kept RULE PATH` with a `note:` that the waiver is not the user's and the finding stands, and `dramakit review record` writes the entry without it (a dismissal beside it still carries). A finding at the same rule and path with other quoted text is a new finding: the gate prints a `note:` that the waiver was given for other quoted text, so the finding is open again, and the user decides again. A decided finding that no judge repeats stays on record while its quoted text stands in the artifact, and `dramakit review record` drops it with a `note:` line when the text is gone.

## The verdict of a round

The verdict is advice for the user's triage and decides nothing: the user alone moves a package on. It is the lowest of three words, in the order `ship`, `revise`, `redo`:

1. The word of the judge of the `general` pass, printed by the gate as `verdict:`.
1. The band of the rubric, on the stages story, script and package, printed by the gate on the `rubric:` line with its reason, such as `band redo (total below …)` or `band revise (zero on guarded criterion …)`. `ship` needs a high total and no zero on a guarded criterion (hook, turn, visual causality, producibility); `revise` is the middle; `redo` is a low total. The cut-offs are data of the plugin that only the gate applies, from desk research of 2026-10-18 on story craft, UNTESTED on AI video, so no number is repeated here: `dramakit data list review` prints them, and `dramakit data show review rubric.ship_from` shows one with its sources (also `rubric.revise_from` and `rubric.guarded_criteria`), for the user and never for a judge. The judge is never shown them, so that it cannot score toward a band.
1. A cap: any error that still stands, scripted or judged, and any rule still unjudged after its repeat hold the verdict at `revise`. A waived, dismissed or resolved error does not stand.

The runtime gate (an estimate of the piece within a tolerance of the target) is the job of the scripted half: `dramakit rules show TIM-008`, `TIM-009` and `TIM-013`. A failure there is a standing finding and caps the verdict like any other.

## The file review.md

`review.md` sits beside `package.json` and is a prose view: it holds no value the package lacks, apart from the history of rounds. Scripted output is pasted as the tool printed it. One block per round, never edited after the round closes:

```text
# Review of <slug>

- Artifact: <stage> (<owner>), runtime <runtime_s> s, class <class> s, family <family>, mode <mode>
- Package: <package>
- Runs: <n> judges (<passes>). Audition: <audition>

## Round 1

### Scripted checks

<check output>

### Judgement

<gate lines>

| #   | Severity | Rule    | Where  | Fix kind | Owner       | Decision   |
| --- | -------- | ------- | ------ | -------- | ----------- | ---------- |
| 1   | warning  | SCR-029 | <path> | creative | drama-story | <decision> |

Withdrawn by the gate: <lines or none>. Unjudged: <rule ids>, or none. No rule: <lines or none>.
Notes of the record: <lines or none>.

### Rubric

<rubric lines>

### Verdict

<verdict>, the lowest of the judge's word, the rubric band and the cap of standing errors.

## Open after the last round

<open items>
```

A round on the bound cut is a block of its own, `## Cut round <n>`, that names the manifest it read. Its `### Scripted checks` holds `cut_checks.txt` as printed, since `dramakit check` reads no cut, and it has no rubric and no verdict of its own: the `cut` pass is no `general` pass (`references/evaluators.md`, 'The cut round').

The rubric block exists for the stages story, script and package only. When SCR-037 or SHT-034 was judged, the block of the round also holds the carry table, which the judge wrote as the `evidence` of that rule (`references/judge-brief.md`, 'Constraints and content risk'). It is copied unchanged from `<pass>.answer.json` under the findings table, because neither the gate nor the package keeps the evidence of a `checked` entry.

## Sources

- Plugin design, 2026-10-18: depth by runtime, the plan for this skill (no gate of its own, two revise rounds at most), six evaluators with one subagent run each, and one observation that a blind judge flipped a beat count by one on identical text, the reason for at most two rounds and for reading each finding as one sample.
- An agent report of 2026-10-18 that triaged the findings of an earlier pipeline of the same author: some of them asserted a rule without checking its condition (`dramakit rules show PKG-011`, evidence 2).
- Desk research of 2026-10-18 on story craft: the twelve-criterion grid of the rubric and its bands, adapted from the coverage forms of the film trade. Untested on AI video. Only the first criterion has a data row: `dramakit data show family hook_deadline`, evidence 1.

Two incidents of the validator of an earlier pipeline of the same author shaped the gate and the fix field. The first is a triage of validator findings on one fixture run: the fix it names is to confirm a violation with a quote from the field actually viewed, which is what the quote and the gate enforce. In the same triage a suggested repair that struck a phrase would have deleted the only surviving anchor of a character's proportions, which is why `suggested_fix` names what else the quoted text carries.

> Source: earlier pipeline of the same author: validation triage report of 2026-09-01, read 2026-10-25. Russian, one finding, paraphrased. The run belongs to a third-party screenplay fixture, so no text of it is used.

The second is the effect of a closed list. Before a rule with a code existed, validators of that pipeline reported overloaded shots under five invented codes, 19 findings in all. With a rule to cite, a validator found the planted overloads (`dramakit data show profile seedance-2.5/beat_price_s`, evidence 2: a small sample, measured under a retired ceiling, not a test of the current price).

> Source: earlier pipeline of the same author: a comment in its findings statistics script, last revised 2026-09-01 and since removed, read 2026-10-25. English, one comment: the five codes and the count of 19 findings.

Three habits of a critic prompt come from the serial micro-drama prompt library of the same author: a flag list that has a matching list of things not to flag for a declared mode, score caps written as conditions and not as a mood, and a closing line that a sound script is to be called sound.

> Source: serial micro-drama prompt library of the same author: the critic prompt of a motion-comic narrator, read 2026-10-25. English, quoted in part; the library is the author's own, so a short quotation needs no licence. The prompt is of a different domain, and only its form is used.

The prompt has a section headed 'Do NOT flag for documentary mode', a section headed 'Score caps' with a ceiling per condition (for instance, a story that is unclear from the audio alone caps the score), and ends with: 'Be constructive. If solid, say so with high score.' The matching parts here are the standing choices of the judge brief, the guarded zeros and the cap of the verdict, and the empty findings list that is a valid answer.
