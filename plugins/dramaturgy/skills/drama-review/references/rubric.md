# Rubric: the twelve criteria

<!-- toc:start -->

## Contents

- When the rubric is used
- The twelve criteria
- Stakes by family
- Ads

<!-- toc:end -->

## When the rubric is used

The rubric looks at the whole piece, so it is scored by the `general` pass of a review of the stages story, script and package (`Rubric: yes` in the judge's prompt) and nowhere else. The other stages hold parts that no one can score as a piece.

The scale is 0 absent, 1 partial, 2 clear. The evidence of each score names the field or the line that was read.

A score is an opinion, and it is never a finding. A criterion scored 0 or 1 becomes a line of `review.md` with its evidence. It becomes a finding only when a rule of the pass names the defect and the judge wrote that finding with a quote, like any other. A defect that no rule of the pass names is not a finding.

The risks that earlier rounds accepted are weighed as well as the gaps of the brief. The brief view in `<pass>.inputs.md` ends, when the tail holds a waiver, with a section 'Accepted risks': one line for each rule whose findings were waived, with the number of places, who waived them and each reason once. The findings themselves stay in the tail, which a reviewer does not read. A risk that the user waived is a choice of the user and is read like the standing choices of the brief: the criterion it bears on is scored on the rest of the piece, and the evidence names the rule id. A risk that the agent waived is no choice of the user and counts like any other defect. The section serves the rubric only: it never makes a rule hold and never removes a finding.

The twelve criteria leave out two things that rules judge. Whether the artifact honours the constraints of the brief (SCR-037, SHT-034) and whether a shot shows what the content policy of the generator restricts (SHT-035) are findings with a quote, never scores, and a high total does not stand in for them.

## The twelve criteria

| #   | Criterion         | A 2 reads like this                                                                                                                             | Rules that bear on it              |
| --- | ----------------- | ----------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------- |
| 1   | Hook              | by the hook deadline of the family a question, an image or a conflict is moving                                                                 | SCR-011, SCR-028                   |
| 2   | One idea          | one sentence says who wants what against what                                                                                                   | PKG-009, SCR-016                   |
| 3   | Stakes            | read by family, see 'Stakes by family'; where stakes are the engine, failure has a visible cost                                                 | SCR-030                            |
| 4   | Turn              | one reversal recolours the earlier beats, where the structure template puts it                                                                  | SCR-020, SCR-025, SCR-026          |
| 5   | Escalation        | each beat narrows the options or raises the cost, and none repeats a state                                                                      | SCR-009, SCR-010, TIM-010          |
| 6   | Ending            | the opening question is answered on an image or an action, with no moral stated                                                                 | SCR-022, SCR-026                   |
| 7   | Visual causality  | each beat shows subject, action and result, so the story survives with the sound off                                                            | SCR-032, SCR-003, SCR-027          |
| 8   | Subtext           | feeling shows in behaviour and props, and no line names what the picture already shows                                                          | DLG-010, SCR-018, SCR-003          |
| 9   | Speech economy    | speech stays inside the limits of the family and the voice, in short sentences, one speaker to a shot                                           | DLG-001, DLG-005, TIM-009, SND-005 |
| 10  | Character clarity | each character has a want, a flaw, a visual hook and a voice of their own                                                                       | CHR-007, CHR-004, SCR-016          |
| 11  | Producibility     | read from the class of the shots, not scored by opinion: 2 when at most 15 percent of the generated shots are high risk, 1 up to half, 0 beyond | SHT-095, SHT-002, SHT-021, TIM-005 |
| 12  | Freshness         | concrete, surprising specifics that survive swapping the setting; no stock phrases or stock names                                               | SCR-030, CHR-008, DLG-004          |

The numbers that criteria 1, 4, 9 and 11 need are in `<pass>.inputs.md`, beside the brief view: the hook deadline of the family, the turn position of the structure template, the speech band and, in generated mode, the beat price and the clip window of the generator profile, and the class of each generated shot with its summary line. A number that is not there is not guessed: the evidence says that it is missing.

Criterion 11 is not an opinion. The `producibility:` line of `dramakit producibility` says `rubric criterion 11 reads N of 2`, and the judge enters that N with the line as its evidence. The criterion keeps its place among the twelve, its scale of 0 to 2 and its guard, so the total stays out of 24 and the cut-offs are unchanged; what changes is where the score comes from: the 14 of 20 earlier runs that scored it 1 saw takes pass the physical judge 19 percent of the time anyway, so the old score neither predicted nor drove a fix. The cut-offs on the share of high-risk shots are heuristics (UNTESTED). A package with no generated shot has no class: the command refuses, and the criterion is 2 with that refusal as its evidence.

## Stakes by family

Criterion 3 is read by the family of the brief, since a comedy ad or a music video has low stakes by structure, and a score of 1 for every such piece says nothing about it. The scale stays 0, 1 or 2 for every family, so the total stays out of 24 and the cut-offs of `dramakit data show review` apply unchanged.

| Family                   | What criterion 3 scores                                                                                                 | A 2 reads like this                                                                           |
| ------------------------ | ----------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------- |
| `narrative`, `explainer` | stakes: what failure costs                                                                                              | each scene shows who wants what, what is in the way and what a failure costs                  |
| `social`, `ad`           | the want of the moment: what the viewer is promised in the hook and whether the ending pays it off                      | the want is plain by the hook deadline and the last shot pays it off or turns it, on an image |
| `music-video`            | the payoff of the song: what each section gives the eye that the ear is promised, and whether the last section lands it | each section has a visible want or change, and the closing image answers the opening one      |

A piece of a family with stakes as its engine that has none is scored 0 or 1 as before. A piece of the other families that has no want of the moment, or whose ending pays nothing off, is scored the same way. The evidence names the field or line read and says which reading was used. The split of the families is the plugin's own and UNTESTED: it rests on 16 rubric runs of 2026-11 in which stakes scored 1 in 16 of 20 scores (mean 1.0 of 2) for comedy ads and music videos.

## Ads

An ad is scored on the same twelve criteria; the brief's `call_to_action`, `legal`, `brand`, `versions` and `aspects` change what the judge reads in four of them, never the scale or the cut-offs.

- **Criterion 2, one idea.** The one thing the viewer is asked to do is the action of `brief.call_to_action`. A line, title or super of the script that asks a second action is SCR-042's finding with a quote, and it also lowers this score. A brief with no call to action is read as before.
- **Criterion 6, ending.** The ending is the packshot and the end card, and the end card is the user's words: its action is no stated moral, and naming it costs nothing. The ending still answers the opening on an image, so a packshot that answers nothing is read as partial.
- **Criterion 7, visual causality.** The product is seen doing what the ad claims, with the sound off; a product that shows only on the packshot is partial.
- **Criterion 12, freshness.** Words the user supplied (the action, the link, a legal line, the brand name) are never read as stock phrases; the script around them still is.

Whether the product looks the same in every shot, whether each version keeps a packshot and whether the legal supers hold long enough are rules with their own findings (SHT-098, SHT-097, SND-019), not scores.
