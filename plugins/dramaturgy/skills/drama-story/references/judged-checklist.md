# Judged checklist

<!-- toc:start -->

## Contents

- How to judge
- Beats
- Hero
- Conflict
- The whole piece
- A fresh judge

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`. The rule statements are data: `dramakit rules show ID` prints the statement, the tier and the evidence. The holds and finding lines below are this skill's reading of them.

## How to judge

1. Print the list for this brief: `dramakit rules list --skill drama-story --family <family> --mode <mode> --check reviewer`. Each rule it prints is to be judged. The rules about a hero (SCR-016, 017, 018, 019, 020, 022, 025, 026, 028) belong to the families narrative, social and ad; for explainer and music-video they drop out of the list.
1. Try to find a finding for each rule. Look for the beat that breaks it. `holds` is a quoted beat or card line that meets the holds line, not the absence of an objection.
1. Give one result per rule: `holds`, `finding` or `not_applicable`. A finding is a `warning` when it is to be fixed before the gate and an `info` when it is only arguable, a note for the user; it never goes above the ceiling of the rule's tier. Quote the beat id and the words that the result rests on, and name the field. A result with no quote does not count.
1. Fix every warning in the package, then in `story.md`, and judge again. A warning that stays at the gate is a finding the user keeps: `dramakit review decide` records it with the user's reason, `G2 kept: <rule>, <quoted beat>, <reason>, <date>` goes under `## Decisions`, and the gate text lists it (`checks-and-counts.md`, 'Waivers'). The writer edits no `tail.findings` by hand. SCR-009 is the only judged rule that can end as an error; SCR-033 never goes above info.
1. A rule is `not_applicable` when the artifact holds none of what its statement reads, whatever the reason: the layer is missing, the brief orders a wordless piece, or the piece has none, such as a music video with no spoken line. The evidence names what is absent and where it was looked for; a rule with something to read is judged. Rules that do not apply say so with the reason (SCR-021 when the piece has a hero, SCR-033 when the card names no motif).

Print the result as a table in the reply, one row per rule: id, result, the beat or card line quoted.

## Beats

The joins and the swap named under SCR-010 and SCR-032 are written out in `beats-and-budget.md`, 'Order: therefore, but and the swap'.

### SCR-009 The beat ends in a different state

- **Holds:** the start and the end of every beat differ in position, knowledge, decision or balance of power. Write the two states side by side; they differ.
- **Finding:** a postcard ('a quiet orchard at night'), two neighbouring beats with the same end state, or an `interlude` beat that holds a look while the solo, break or drop plays.
- **Look at:** the `state_change` rows.

### SCR-010 One event, and the beat cannot be cut

- **Holds:** each row holds one event. Take any beat out and what follows stops making sense. Swap two neighbouring middle beats and read the chain again: it breaks.
- **Finding:** two changes joined by 'and'; a beat whose removal leaves the story clear and whole; two middle beats that swap with nothing lost, so the order carries no cause.
- **Look at:** each row, then the removal test in order, then one swap of two neighbouring beats between the hook and the ending. A piece with no two such beats skips the swap.

### SCR-029 No beat only establishes the place

- **Holds:** the place is the background of an action in every beat, the first included.
- **Finding:** 'a wide view of the town at dawn' as a beat. The opposite error is measured: when establishing beats vanished, the first paragraph packed place, portrait and first action into 155 to 285 words (`dramakit rules show SCR-029`). Keep the first row to one action.
- **Look at:** b1 and every row whose verb is 'shows' or 'is'.

### SCR-032 The change has a cause that can be seen or heard

- **Holds:** each change follows from something done or sounded in this beat or the one before. 'Therefore' or 'but' fits between every two neighbouring rows.
- **Finding:** 'she realises', 'it dawns on him', a jump with no cause on screen; a pair of rows that joins only with 'and then'.
- **Look at:** the verb of each row and the beat before it, then the word between each pair.

## Hero

### SCR-016 One want, one obstacle, no subplot

- **Holds:** the card names the want as one verb that can be filmed as one action ('save', 'carry', 'open'), and one obstacle. No second story is followed.
- **Finding:** a want such as 'to find happiness'; a second character whose own plan the beats follow.
- **Look at:** the card, b1 and b2.

### SCR-017 The need is never spoken, and shows once

- **Holds:** the need appears in the card only. In the beats it shows once, as what the hero gives up inside the decision beat, and it conflicts with the want: getting the want costs the need's opposite. Measured: the paid choice appeared in 9 of 9 texts with the rule against about 2 of 9 without (`dramakit rules show SCR-017`).
- **Finding:** a row that states the lesson ('she learns to let go'); a want and a need that point the same way.
- **Look at:** the decision beat, the card.

### SCR-018 Backstory sits in an object or a body

- **Holds:** the past is carried by a worn, carved, scarred, stained or missing thing that is in the frame. Measured: backstory told in words in 1 of 9 final texts against 6 of 9 (`dramakit rules show SCR-018`).
- **Finding:** a flashback beat, a remembered line, a row that begins 'after' or 'once'.
- **Look at:** rows with 'remembers', 'once', 'after', 'used to'.

### SCR-028 The hero enters already doing

- **Holds:** b1 shows the hero doing what shows the want.
- **Finding:** the hero waking, arriving, looking, standing or being introduced.
- **Look at:** b1.

### SCR-025 The hero acts

- **Holds:** every turn after the catalyst comes from what the hero does or decides. The catalyst may happen to the hero; the response is an act.
- **Finding:** rescue by luck, a rival's mistake, weather that solves the problem.
- **Look at:** the turn beats and the beat after the catalyst.

### SCR-026 A free choice at each turning point, not a fable

- **Holds:** at each turning point the hero could have done otherwise at a cost, and the outcome is not forced by a moral. Ask 'what else could she do, and what would it have cost?' and answer from the beats.
- **Finding:** a choice with no cost; an ending that proves a thesis ('the greedy lose').
- **Look at:** the turning-point beats and the ending.

## Conflict

### SCR-019 One layer of conflict

- **Holds:** one layer carries the piece to the end: outer (the obstacle), interpersonal (someone else) or inner (the hero). A second layer is at most an echo in one detail.
- **Finding:** two layers each get beats of their own (a quarrel with a neighbour and a fight with the weather).
- **Note:** a serial micro-drama library asks for all three layers; this rule follows the screenwriter prompt for a single piece. For `micro-drama@1` flag the rule as possibly too strict (UNTESTED).

### SCR-020 No antagonist added for conflict

- **Holds:** where nobody resists the hero, the middle beat reframes what was seen and the turn ties back to the opening.
- **Finding:** a rival, a villain or a nosy neighbour who appears only to create friction.
- **Look at:** the roles list in `story.md` and the middle beat. The run behind the rule did not test it: no brief provoked an antagonist (`dramakit rules show SCR-020`).

### SCR-021 A piece with no acting character

- **Holds:** when the brief orders a process, an object or an environment, each beat is a step or a change in the state of the object. No hero, want or sacrifice appears.
- **Finding:** a hero invented for a time-lapse of a bridge being built.
- **Note:** not applicable when the piece has a hero.

## The whole piece

### SCR-022 A ring, not a cliffhanger

- **Holds:** the last beat makes the first read differently through a change of meaning, not a repeat of the picture. Name the first-beat detail and the last-beat detail and say what changed.
- **Finding:** a cut at the most interesting moment; the first image simply returning; an open question to the viewer.
- **Series exception:** `micro-drama@1` ends on its cliffhanger by design, and the rule says 'single piece'. State the case in the gate text.

### SCR-024 One time of day, named first and held

- **Holds:** the logline, which opens `story.md`, names one time of day, and nothing after it contradicts it. A change comes only with a real turn. Measured: named in 9 of 9 texts with the rule against 5 of 9, held 9 of 9 against 3 of 9 (`dramakit rules show SCR-024`).
- **Finding:** two times of day for looks; a time never named.
- **Footage:** only a time of day that the clips show may be claimed.

### SCR-030 A concrete stake, and an idea that is not the first

- **Holds:** the loss is concrete and visible (what, whose, by when). The swap test fails: change the hero's name and job and the story breaks. The 'First idea dropped' line of `story.md` names the most predictable first idea and what replaced it. Whatever the hook promises, a later beat delivers: a threat shown in the first beat is real by the last (the promise of the premise, `craft-sources.md`, section 3).
- **Finding:** 'the stakes are emotional'; a default hero, job or name. One default given name appeared in 15 of 33 scripts of ten skills (`dramakit rules show SCR-030`). Names are `drama-bible`'s; `dramakit data show names llm_defaults.en` prints the defaults.
- **Look at:** the card and the 'First idea dropped' line.

### SCR-033 The motif means something different at the end (taste)

- **Holds:** one detail returns in the first beat, a middle beat and the last, is named in words, and its meaning has moved by the end.
- **Finding:** a prop that is only a prop; two motifs; a motif that returns unchanged.
- **Note:** a taste option. The run behind it could not tell the arms apart, because the motif was already present in every text (`dramakit rules show SCR-023`). Skip when the story has none, and write 'no motif' in the card.

## A fresh judge

A result given by the writer of the draft is one read, not an independent one. For 2 min and 5 min pieces the gate text offers an independent read by `drama-review`, or by a fresh subagent briefed as follows.

- Hand over: the folder of `dramakit review view <package> .mz/task/<task>/judge` (its `view.json` is the package without its tail, so no earlier finding is evidence), `story.md`, the rule statements from `dramakit review rules <rule ids> .mz/task/<task>/judge/rules.txt` (the ids are the all-rules line of `dramakit review plan <package> --skill drama-story`), and the holds and finding lines of this file.
- Withhold: the writer's reasoning, the card's rationale and any result already reached.
- Ask for: per rule, `holds`, `finding` (as a `warning` or an `info`) or `not_applicable`, the quoted beat or line, and one line of repair.
- Where the results differ, the fresh judge's finding stands until the writer shows the quoted beat that meets the holds line. Say in the reply how many independent reads were made; one is not a sample.
