# Long form: 2 minutes and 5 minutes

<!-- toc:start -->

## Contents

- What changes with the runtime
- Acts
- Loops and the motif tracker
- The midpoint continuity check
- Tension across the acts
- Counts at length
- Dividers in an explainer
- A use-case ladder
- An episode of a series

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`. The extras below are `story.md` tables for what the package has no field for: where an act ends, how tense it is, the motif and the midpoint ledger. The act of a beat, a plant and its payoff are beat fields.

## What changes with the runtime

Four runtime rows matter here. A runtime between two rows takes the next longer row (45 s uses the 60 s row), and the gate text states the row used.

| Runtime | Beats                        | Extras in `story.md`                                                                |
| ------- | ---------------------------- | ----------------------------------------------------------------------------------- |
| 30 s    | `beats_per_minute` times 0.5 | none; one turn and at most one motif                                                |
| 60 s    | `beats_per_minute` times 1   | none                                                                                |
| 2 min   | the same band times 2        | act table, `act` on every beat or on none                                           |
| 5 min   | the same band times 5        | act table, `act` on every beat or on none, motif tracker, midpoint continuity check |

- The beat count comes from `dramakit data show family beats_per_minute`, never from this table: print the band and use it (`craft-sources.md`, section 5 says where the sources put it differently).
- The extras follow the same row as the gates. `dramakit gates <package>` says which skill asks which gate at this runtime, and whether the brief had its own gate or went in with the beats.
- At 5 min the gates G3 and G4 run per act. The act table below is what `drama-script` and `drama-shots` split by, so write it carefully and keep it equal to the `act` of the beats.

## Acts

An act is a run of consecutive beats that ends on a turn the audience could name in one sentence: a decision, a discovery, a door that closes. The package holds the act of each beat in `act`. `story.md` holds this table under 'Beats' for what the field cannot say, where each act ends and how tense it is; its `act` column holds the whole number of the field, from 1, and its `beats` column is read off `act`. The later gates name an act by that number (`G3 act 2`):

```text
| act | beats | ends on | tension |
| -- | -- | -- | -- |
| 1 | b1 to b5 | she decides to cross the ice | rising |
| 2 | b6 to b12 | the crossing fails and the map is wrong | high |
| 3 | b13 to b20 | she turns back with the other's child | falling |
```

- Two acts is the default for 2 min, split at a midpoint turn that reframes what was seen (SCR-020 asks the same of a story with no antagonist). Cooper and Dancyger count one or two acts as a legitimate and often best construction for a short film (`craft-sources.md`, section 4).
- `four-stage@1` makes the stages the acts: setup, complication, development and climax, with an epilog. The shares are in `dramakit data show template four-stage@1`, whose evidence note says how they were derived and that they are untested at this length.
- The catalyst check still reads the whole piece: a beat of the catalyst stage must reach the window of the template, so the first act is short.
- Each act ends on a beat whose `state_change` is a decision or a discovery. The first beat of the next act changes the situation; if it only continues, the act break is wrong.
- `act` is a whole number from 1, written on every beat or on none. The first beat in time is in act 1, and from one beat to the next the act stays or goes up by one (SCR-034, an error that no waiver covers). Giving an act to some beats and not to others is the same error. Findings from three numberings of the six beats of `worked-example.md`:

```text
script.beats[3].act  error  SCR-034  Beat 'b4' jumps from act 1 to act 3; no beat is in act 2.
script.beats[0].act  error  SCR-034  The first beat 'b1' is in act 2, and the story begins in act 1.
script.beats[4].act  error  SCR-034  Beat 'b5' is in act 1, after beat 'b4' in act 2; the acts do not go back.
```

## Loops and the motif tracker

An open loop is a question the viewer carries from the beat that plants it to the beat that answers it. The package holds the pairs: the planting beat lists the question in `plants`, the answering beat names the planting beat in `pays_off`, and SCR-013 reads both. `story.md` keeps no second list of them.

```json
{"id": "b2", "plants": ["who left the lamp lit"]}
{"id": "b9", "pays_off": ["b2"]}
```

- Every loop closes before the end of a single piece. A plant that no later beat names in `pays_off` is a finding of SCR-013, and so is a payoff that names a beat which plants nothing or does not come before it. A payoff that names an id no beat has is an SCR-036 error. Before the gate an open plant gets its payoff beat or leaves the story.
- Plant early and answer late. Closing a major loop does not open two minor ones; that is a serial rule, and a single piece ends in a ring (SCR-022).
- At 5 min write each plant into `plants` from the first draft, and run `dramakit check <package> --stage story` after each cut of the beats: it names every plant that is still unpaid.

**The motif tracker** (5 min). One detail, with every appearance and what it means there:

```text
| beat | the detail is | it means |
| -- | -- | -- |
| b1 | a brass key on a nail | the house is hers |
| b9 | the key in the stranger's hand | the house is borrowed |
| b24 | the key left on the table | the house is let go |
```

The first, a middle one and the last appearance are the minimum (SCR-033; SCR-023 reads the shots later). At 5 min a motif that appears in one act only has not carried the piece. Keep it to one motif: a second one blurs both.

## The midpoint continuity check

A long piece drifts: what the hero holds, knows or wants at beat 14 is not always what beat 13 left. Make the check at the beat nearest the middle of the runtime, before the gate. The check is the plugin's own (UNTESTED).

1. Write the ledger at the end of that beat in `story.md`, under 'Midpoint ledger':

   ```text
   Midpoint ledger (after b13, 150 s of 300 s)
   Where: the ridge hut, night. Holding: the radio without a battery. Knows: the bridge is out.
   Wants: to reach the valley. Obstacle now: the river. Open plants: b4 (the sealed crate), b6 (the dog). Motif: the key, in the stranger's hand.
   ```

1. Read the second half against the ledger alone. Does every beat after the midpoint start from a state the ledger holds? A beat that needs an object, a fact or a place that the ledger lacks is a drift: fix the first half or the second.

1. Ask three questions of the ledger. Is the want still the want, or has it changed? A change is an act turn, and the act table says so. Is every plant of the first half paid, still open on purpose, or dropped? A dropped plant is a finding. Does the midpoint beat reframe what was seen before it?

1. Keep the ledger in the file; the next stages read it when they ask where the story stood.

Desk research of 2026-08-21 (earlier pipeline of the same author) found that staged writing buys conformance to the plan, not consistency across stages (`craft-sources.md`, section 5). The ledger is this skill's guard against drift between the halves, nothing more.

## Tension across the acts

From 2 min the tension column of the act table follows the tension wave of the serial micro-drama library (`craft-sources.md`, section 3): never hold a constant peak, follow a high beat with a medium one, and keep the peak for the last act. Mark each act low, medium, high or rising. Two high acts in a row, or a last act lower than the one before, is a finding for the gate text, not a check.

## Counts at length

The hand counts of `checks-and-counts.md` scale with the runtime: place changes by `location_changes_per_minute`, speakers by `speaker_limits` for the runtime, and the exposition by the share of the template. Print them in the gate text with the allowed figure beside each. At 5 min, count place changes per act as well, so that one act does not spend the whole allowance.

## Dividers in an explainer

Before each new chunk of concepts an explainer gives the viewer a calm divider: a chapter screen alone with its title, or a question put to the viewer, or else a breathing beat in which no new concept arrives. Mark the divider or the beat in the act table next to the chunk it opens. The judged rule SCR-043 reads it; no number of concepts or seconds is set, since none has been measured. A review of one explainer, 2026-11-21, found question-led dividers worked; UNTESTED on other films.

## A use-case ladder

An explainer that shows usage modes writes them as one section: start here, the next step, and where many users end up. The threshold of each step comes from `brief.claims`, never from a figure the writer invents; a step with no claim behind it is left without a threshold. Seen in one client pilot of 2026-11-21, UNTESTED on other films.

## An episode of a series

An episode whose brief names a series (`brief.series`) is written into a plan the series already has: the slot of the window it fills, and the canon as of its first story day. Both are read before the story card, and neither is written here.

`dramakit series show --as-of DAY --series DIR`, with the episode's first story day and the series folder, prints the canon at that day: the status, state and plates of every character, place and prop, who holds each prop, who knows each secret, and the loops open going into the episode (on episode 3 of the series-bible contract's fiction example, `loops open going into e03: what-the-letter-says (major, window e02 to e04)`, 2026-11-05). The slot is the entry of the bible's `window` whose `episode` is this one, also shown in `series/handbook.html`: its `purpose`, its `focus` character, the `loops`, `secrets` and `payoffs` it moves, and a `tension` from 1 to 5. `drama-series` writes the window on the owner's words; a story that cannot serve its slot goes back there, and the slot is never edited to fit the beats.

- **The purpose is the spine.** The story card answers it, and the focus character carries the change of the episode.
- **Each loop of the slot is moved or closed by a named beat.** A beat that only mentions a loop does not move it. A loop past the last episode of its window is listed when the window is written, so it closes in this episode or the window is planned again through `drama-series`. A question the episode leaves open for later episodes is a new loop: its words, `major` or `minor`, the episodes it should close within, and the beat that opens it.
- **Each secret of the slot is revealed, to whom, in which beat, or kept on purpose.** A character uses a secret only after the beat in which they learn it, and `series show` says who knows it going in.
- **Each payoff due in this episode lands** in a beat that shows it, built on the setup the bible records.
- **Canon as of the first day holds.** A character the bible has as exited or dead does not act, speak or appear unless the episode is set earlier (a flashback day) or the story returns them on purpose, which is then a fact of the episode.
- **The tension of the slot** sets how hard the episode presses (1 calm, 5 the peak). What a number means for the beats is not measured (UNTESTED).
- **Plants and payoffs of the beats still close inside the episode.** `plants` and `pays_off` (SCR-013) are the episode's own questions; the series' loops are a separate list and live in the bible.

The beats that change canon are written as story facts, since the series takes its canon from them (`beats-and-budget.md`, 'Story facts'). The episode ends on its cliffhanger (`micro-drama@1`), and the gate text names the slot it serves.
