# Triage: the dialog, rounds, hand-off and run state

<!-- toc:start -->

## Contents

- The triage dialog
- When the owner said no
- Allowances of the brief
- Rounds
- Hand-off to the owning skill
- Canon findings
- Human checks
- Run state
- Footage and mixed modes

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`. `<round>` is the folder of one round, `.mz/task/<task>/r1/` or `r2/`.

## The triage dialog

This skill has no gate, so it asks no Approve and Reject question. The user triages, and the dialog below is the whole of it.

1. Show the findings in chat as a table grouped by severity, errors first: number, rule, path, message, fix kind, owner (the table in 'Hand-off to the owning skill'), status. Findings that already carry a waiver are listed apart and not asked about again; the gate printed them as `kept … (earlier decision carried)`. An error is the exception when its waiver does not name the user (`by` left out or `agent`, as on a waiver written before 0.10.0): `dramakit check` keeps it standing, so it is asked about again with the earlier reason shown beside it. A finding whose waiver was given for other quoted text (the `note:` line of the gate or of `dramakit review record`) is asked about again, with the earlier reason shown beside it. Plain defects that no rule names ('No rule' in `review.md`) are listed under the table and not asked about: they are not findings, and the user decides whether to pass one to its owner. When SCR-037 or SHT-034 was judged, its carry table is shown under the findings table as the judge wrote it (`references/judge-brief.md`, 'Constraints and content risk'), so that a `held` row reaches the user with its reason and the user sees every constraint, not only the ones that failed.
1. Ask with `AskUserQuestion`, errors one by one and warnings and info in groups that share a rule or an owner. The options are **Fix**, **Waive with a reason** and **Dismiss as wrong**, and, once a Fix was applied (after round 2, no round follows) while the finding still stands because its quote did not change, **Resolve** (fixed elsewhere). This skill proposes one and marks it '(Recommended)', with its reason in one line: Fix on an error or a warning unless the finding reads wrong (Dismiss) or the brief asks for what it names (Waive); nothing is marked on info. A rule whose override is `never` (`dramakit rules show <rule>`) is offered no Waive. A scripted finding is offered no Dismiss: a script that seems wrong is a bug to report, not a finding to dismiss. A scripted finding of a rule whose override is `never` is therefore not asked about at all, since Fix is its only option: it stands in the table as `Fix (no choice)` and goes to the hand-off.
1. Under a run contract of `findings auto-fix` (`dramakit autonomy <package>` prints it with the user's words), a finding whose proposed option is Fix is not asked about either: it stands in the table as `Fix (run contract)` and goes to the hand-off. A Fix waives nothing, so the finding stays standing until the repair clears it. Only the findings whose proposal is Waive, Dismiss or Resolve, and info with no proposal, are asked, up to four questions in one `AskUserQuestion` call, one finding per question.
1. A Waive is followed by one question in chat for the reason. The user's words go on record unchanged, and no reason is ever composed here. A proposal is not an answer: a finding the user has not answered stays undecided, and an error is never waived without the user's answer.
1. Write the decisions to `<round>/decisions.json`, each waiver with `"by": "user"`, and run `dramakit review decide` (`references/records.md`, 'Waivers, dismissals and carry-over'). Read its output: a refusal names the reason and nothing is written.

A **Resolve** follows a Fix that the owning skill has applied: the finding was right, the repair moved something the quoted text only mentions, and so the quote still holds. It needs a note that says what changed and where, taken from the owning skill's report, and `dramakit review decide` refuses it while the package is unchanged since the round that judged the finding. It is not a Dismiss, since the judge did not misread, and not a Waive, since the finding no longer needs a reason to go on. Offer it only where the Fix was applied; otherwise Fix, Waive and Dismiss are the options.

Every decision is the user's. A finding is never waived, dismissed or softened because it looks small, and the verdict is never changed by hand.

## When the owner said no

When the user's earlier words say no to a thing in a picture ("no lamp on top"), every question about it is worded so that the option marked '(Recommended)' removes the thing: it leaves the thing out of the spec, the briefs and the shot words and adds a `keep_out` entry with the sentence of what is there instead (`dramakit notes add`, `drama-bible`, 'When the owner says no'). 'Hide the fixture', 'keep it out of frame' and 'crop it out afterwards' are offered only as the non-recommended options, with the cost of each in one line: the words still name the thing, so the generator draws it again in plates, views and first frames (one film's trace, UNTESTED as a general rate). A finding that quotes a named absence (CHR-030) is a Fix of this kind.

## Allowances of the brief

A finding that quotes a thing in `brief.allowances` for its rule arrives as an info note that says `allowed by the brief` and names the owner's words, so there is nothing to waive and it is not asked about again. List such notes apart, with the allowance they name. A hit on another thing still goes through the dialog, and so does a moving vehicle (SHT-092), which stays a warning that suggests the restage. When the user's words in triage show that a brand, a likeness, a vehicle or a lyric image is wanted and no allowance records it, propose one through `drama-brief` instead of waiving the same finding in each round.

## Rounds

At most two revise rounds. A round is judges, gate, record, triage and, for each Fix, a repair by the owning skill. The counter lives in the run state (`Round: 1 of 2`) and every round has its own folder, `r1`, `r2`.

Round 2 repeats the scripted half in full and judges again the passes that held a standing finding in round 1. It announces its own number of runs first, and the user may ask for every pass instead. After round 2 the findings still open are reported as they stand, with their waivers, and no third round starts. A Fix of round 2 that edits the script of an episode is followed by the canon re-check, which runs inside round 2 and is not a third round (`references/records.md`, 'The canon re-check'). The reason for the cap is judge noise: a blind judge flipped a beat count by one on identical text (one observation, plugin design, 2026-10-18), so a long loop would chase differences between runs.

A finding is never repaired by editing a check, the data or the contract, and this skill never edits the artifact. The repair belongs to the skill that writes the part.

## Hand-off to the owning skill

The owner is the skill that writes the part at the `path` of the finding:

| Path begins with                                                | Owner           |
| --------------------------------------------------------------- | --------------- |
| `brief`, `footage`                                              | `drama-brief`   |
| `script.beats`                                                  | `drama-story`   |
| `characters`, `locations`, `props`, `assets`                    | `drama-bible`   |
| any other `script` key, or a script place (`script.fountain:6`) | `drama-script`  |
| `scenes`, `shots`                                               | `drama-shots`   |
| `narration`, `audio_cues`, `overlays`                           | `drama-audio`   |
| `tail`                                                          | `drama-package` |

The `skill` field of the finding is the owner of the rule, which is usually the same skill. When the two differ, the hand-off names both and the writer of the part repairs it.

For each owner, one message: the skill name, then one line per finding with rule, path, message, fix kind and suggested fix. A `mechanical` finding can be applied by the owner without a question to the user; a `creative` one goes through the owner's own dialog. If the owning skill is not installed, the user repairs the part by hand and the next round shows the result.

A content-risk finding (SHT-035) goes to `drama-shots` as the judge wrote it, with its kind and its staging choices. The user picks a choice in the dialog of that skill, and nobody here words a replacement for the shot, since a rewording made to pass a filter is not a repair.

A finding for a `held` row of the carry table is not repaired by a writer either. The user picks a staging choice, keeps the departure with a reason (Waive), or has the constraint changed, which belongs to `drama-brief`.

## Canon findings

A finding of a CAN rule on an episode of a series blocks its export, and the user's choices differ from the dialog above (`references/records.md`, 'The canon round'). The table of findings marks each one that blocks.

- **A scripted canon finding** (CAN-001 to CAN-011) is offered **Fix** and **Retcon**. Fix goes to the owner of the path. Retcon is for the case that the script is right and the canon should have been otherwise: it goes to `drama-series`, which proposes the change and records it only on the owner's words. No Waive, no Dismiss.
- **A judged canon finding** (CAN-012 to CAN-016) is offered **Fix**, **Retcon** and **Rule it wrong**. Rule it wrong is the owner's word that the judge misread, recorded by `drama-series` as a ruling on the rule, the episode, the path and the quote; canon stays as it is. It is the one decision that opens the export for a judged finding, and the number of rulings per rule is the only calibration data the canon pass has.
- **No waiver, no dismissal.** `dramakit review decide` accepts both on a judged canon rule, and the export gate ignores them, so offering either only hides the block. If the user asks for one, say that it does not open the export and offer Rule it wrong.
- **The words are the owner's.** A ruling or a retcon is written with the user's words unchanged. A proposal, silence or the option marked '(Recommended)' left unanswered is not an answer, and nothing here composes a ruling.
- **After a fix or a retcon**, the episode gets a new canon round: the export compares `tail.canon` with the script and the bible as they are.

## Human checks

Some rules are settled by a person, not by reading: lines said aloud, an audition where the plan prints one, and characters seen side by side. Whenever a speakability rule was judged (`SND-005`, `SND-009`, `DLG-009`, `DLG-010`), queue one item per round:

```bash
dramakit queue add <film>/drama/review_queue.md --plugin dramaturgy --check "Read the spoken lines aloud at the planned pace and mark any that trip" --affects SND-005 DLG-009
```

CHR-007 (characters differ in silhouette) ends with a person looking at the character plates side by side, as silhouettes only. `drama-bible` leaves that look to this skill, so whenever CHR-007 was judged, queue it the same way:

```bash
dramakit queue add <film>/drama/review_queue.md --plugin dramaturgy --check "Look at the character plates side by side as silhouettes and mark any two that read alike" --affects CHR-007
```

An identical open item is refused with exit 2; that means it is already queued. `dramakit queue list <file> --open` shows what waits, and `dramakit queue close <file> <ID>` closes an item after the person has done it. The open items are named in `review.md`. The audition (`references/evaluators.md`, 'Depth by runtime') is asked, planned and handed to `fal-assets` of the `fal-media` plugin by `drama-audio`, never here. This skill reports its status as that run state holds it: `not run`, `planned` or `done`.

## Run state

The state lives in `.mz/task/<task>/state.md`; on a same-day collision add `_v2` to `<task_slug>`. The first line is `schema_version: 2`.

```text
schema_version: 2
Status: running
Phase: 1
Started: <ISO timestamp>
phase_complete: false
what_remains: [scripted half, plan, judges, gate, record, triage, hand-off]
Project: <slug>
Package: <film>/drama/package.json
Stage: <stage>
Round: 1 of 2
```

`Phase` is the round number. Refresh `what_remains` after each step. At the hand-over set `Status: complete`, `phase_complete: true`, `what_remains: []` and add:

```text
## Decisions
Runs: <n> judges (<passes>). Audition: <audition>
Round 1: <n> fix, <n> waive, <n> dismiss
Open: <n> errors, <n> warnings
Verdict: <verdict>
Queue: review_queue.md, <n> open items
```

If the file exists when the run opens, read `Phase` and resume from the next incomplete step; every step is safe to repeat: the plan, view and rules commands overwrite their files, a gate rewrites its accepted file (repeat it only while the artifact is as the judge read it: a quote that a repair removed is withdrawn), a record replaces the judged entries and keeps the decisions on them, and a second waiver is refused.

## Footage and mixed modes

- Add `--files` to the scripted half when the package names clip, cue or song files, so the checks that need them on disk can run. Without it they are listed as skipped.
- `dramakit rules list --mode footage` leaves out the judgement rules that apply to generated shots only. The passes that remain are the Footage column of the table in `references/evaluators.md`, 'Depth by runtime', and what they read is in the same file, 'Extra readings'.
- Findings on the inventory or the transcript quote `footage` paths and go to `drama-brief`.
