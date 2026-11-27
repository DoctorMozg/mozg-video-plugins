# Worked example: Frost Fires

<!-- toc:start -->

## Contents

- The brief
- The story card
- The beats
- The facts
- `story.md` as written
- The checks
- The judged pass
- Four drafts that fail
- The gate and the hand-over

<!-- toc:end -->

A 60 s English piece, written for this plugin. Every output quoted as a run comes from a real run of 2026-10-29 on the package below, and those that name a fact from a run of 2026-11-05 on the same package with its facts; the rest is the example's own. The run behind it, step by step, is `SKILL.md`, 'Core Process'.

## The brief

The package after `drama-brief` (excerpt):

```json
{"mode": "generated", "family": "narrative", "runtime_s": 60, "aspect_ratio": "16:9", "resolution": "720p",
 "platform": "youtube", "audience": "adult viewers of quiet short films", "youngest_viewer_age": 14,
 "idea": "One night in a blossoming orchard, a frost coming, not enough firewood.",
 "outcome": "The viewer understands what saving the blossoms cost the grower.",
 "tone": "tense, tender, restrained", "language": "en", "text_mode": "visual_first", "wordless": true,
 "structure_template": "one-act@1", "generator_profile": "seedance-2.5@1",
 "style_line": "Night orchard in bloom, firelight against blue cold, photographed like a patient documentary."}
```

The run statement (numbers from `dramakit data show family beats_per_minute`, `hook_deadline`, `location_changes_per_minute`, `speaker_limits` and `dramakit data show template one-act@1`):

```text
Runtime 60 s, family narrative, mode generated, text mode visual_first, wordless true.
Template one-act@1: hook, catalyst, development, turn, ending.
Beats: 4 to 6. Hook starts by 6 s. Catalyst reaches 6 s to 12 s. Place changes paid for: 1. Speakers: 2.
Idea (brief.idea): one night in a blossoming orchard, a frost coming, not enough firewood.
Constraints (brief.constraints): none.
```

## The story card

Written in chat before any beat. Roles, not names.

```text
Most predictable first idea, dropped: an old man tends a dying plant in a greenhouse at night.
Who wants what from whom: an orchard grower wants to save the blossoms; the cold is the force against her, not a person.
Without it: this year's fruit is gone by sunrise.   Why now: the wind has just dropped, and the coldest hour comes before dawn.
Want (one verb, one action): save, by lighting and feeding fire baskets row by row.
Need (never spoken, shown once): to let go of her father's ladder, by breaking it into the fire.
Obstacle: frost and too little fuel. One layer, the outer. One inner echo, in one detail: her hand stops on a rung.
Stakes, as the viewer sees them: blossoms that glaze white.
Motif: the ladder. Time of day: the last hour before dawn.
Swap test: make her a baker with a failing oven and the ladder, the wind and the frost all drop out. The story is specific.
```

## The beats

Printed by `dramakit view <package> story` and pasted from it (`gate-and-files.md`):

| id  | start_s | end_s | function    | state_change                                                                                                  | carried_by | location_id | plants                                 | pays_off |
| --- | ------- | ----- | ----------- | ------------------------------------------------------------------------------------------------------------- | ---------- | ----------- | -------------------------------------- | -------- |
| b1  | 0       | 10    | hook        | an unguarded blossoming orchard becomes a ring of lit fire baskets                                            | visual     | orchard     |                                        |          |
| b2  | 10      | 20    | catalyst    | the wind drops, so tending the fires becomes racing the frost                                                 | sound      | orchard     |                                        |          |
| b3  | 20      | 30    | development | with the last log burning down she passes the old ladder and chooses to feed only the lower rows              | visual     | orchard     | the old ladder she chooses not to burn |          |
| b4  | 30      | 42    | development | the choice fails: the lower baskets gutter too and their blossoms glaze white                                 | visual     | orchard     |                                        |          |
| b5  | 42      | 52    | turn        | she breaks the ladder into the lower baskets and the fires climb back                                         | visual     | orchard     |                                        | b3       |
| b6  | 52      | 60    | ending      | at grey light the lower rows stand alive, the upper rows black, and the ladder's rails lie charred in the ash | visual     | orchard     |                                        |          |

Six beats of 8 to 12 s, the upper end of the band. The view adds a column for each field that some beat holds: here the place of every beat, the plant in `b3` and its payoff in `b5`.

## The facts

Written into `script.facts` beside the beats. The view prints no fact, so `story.md` holds none; the package is their one source (`beats-and-budget.md`, 'Story facts').

```json
[{"id": "f1", "beat_id": "b1", "subject": "the ladder", "kind": "at",
  "value": "the ladder leans on the oldest tree", "superseded_by": "f3"},
 {"id": "f2", "beat_id": "b4", "subject": "the lower rows", "kind": "alive",
  "value": "the blossoms of the lower rows are glazing white", "superseded_by": "f4"},
 {"id": "f3", "beat_id": "b5", "subject": "the ladder", "kind": "free",
  "value": "the ladder is broken up and burning in the lower baskets"},
 {"id": "f4", "beat_id": "b6", "subject": "the lower rows", "kind": "alive", "value": "the lower rows stand alive"},
 {"id": "f5", "beat_id": "b6", "subject": "the upper rows", "kind": "alive",
  "value": "the upper rows are black, lost to the frost"}]
```

Five facts for the states the script and the shots lean on: where the ladder is until it burns, and which rows live. The wind and the logs change within one beat each and nothing later reads them, so they are no facts. No `subject_id` yet: `drama-bible` binds each subject it declares, such as the ladder, once it names it.

## `story.md` as written

```markdown
# Frost Fires

**Logline.** In the last hour before dawn an orchard grower lights fire baskets against a killing frost, and when the fuel runs out she burns the ladder her father carved to keep the lower rows alive.

**Time of day.** The last hour before dawn, the coldest of the night. Held to the first grey light of the last beat, which is the same hour ending.

**Premise.** On the one night the orchard is in full bloom, the wind drops and the frost comes down the slope. She has fuel for half the night. She rations it toward the lower rows and still loses them; to save them she has to burn the one thing nobody was meant to burn.

**First idea dropped.** An old man tends a dying plant in a greenhouse at night; replaced by a frost night in an orchard, with fire baskets and a ladder to burn.

## Want and need

- Want: save the blossoms, shown by lighting and feeding the baskets.
- Obstacle: the frost and the fuel. Echo of the inner layer: her hand stops on a rung in b3.
- Need (never spoken): to let go of what her father left, shown once in b5.
- Stakes: this year's fruit, seen as blossoms glazing white in b4.

## Motif

The ladder. b1: it leans on the oldest tree with her lantern hung from a rung, rungs worn, initials carved. b3: she passes it and looks away. b5: it is fuel. b6: the rails lie charred and the lantern hangs from a branch. It means her father's place, then what she kept instead of the orchard, then the price.

## Ending

The wind that fluttered the flames in b1 returns at grey light and reads as danger over. The ladder that b1 showed as a keepsake now reads as what the night cost.

## Beats

(the table above, pasted from the view)

## Constraints

None in the brief.

## Roles, places, props

- Roles: the orchard grower.
- Places: `orchard`, an orchard on a slope, lower rows and upper rows, the oldest tree at the top.
- Props: the ladder, the lantern, the fire baskets, the last logs.

## Gaps and assumptions

- That a calm clear night is the frost night is general knowledge; no data row holds it. The picture has to show it.
- The beat band and the template shares are derived for short AI video and carry the evidence mark UNTESTED.
```

## The checks

The step is `dramakit check <package> --stage story`. For the package above it printed `no findings`, exited 0 and listed these `skipped` lines for the rules of this skill:

```text
skipped PKG-018 package.early_quotes: the package records no finding of a rule that a reviewer decides, so there is no quote to hold to its text
skipped SCR-023 plan.motif_appearances: shots is not written yet: the stage shots (skill drama-shots) writes it
skipped SCR-034 vocab.beat_acts: no beat of the script map names an act
```

The other `skipped` lines of the run belong to the rules of the brief stage (narration, a song, a recorded finding). These ran: PKG-020, SCR-006, SCR-007, SCR-008, SCR-011, SCR-012, SCR-013, SCR-015, SCR-036, SCR-038, TIM-002 and TIM-003. SCR-015 counted no change of place in six beats that all say `orchard`, against one paid for. SCR-023 waits for the shots, and SCR-034 for an act, which a 60 s piece does not name (`references/long-form.md`).

By hand, printed in the gate text:

```text
Speakers 0 of 2. Dialogue beats 0 of 6 (visual_first allows 0.34).
Sound-carried beats 1 (b2). Exposition: the catalyst stage starts at 10 s, inside the template's 15 s.
```

## The judged pass

The writer's own pass; one read, not independent. Each line quotes a beat or the card.

- SCR-009 holds. Every row ends elsewhere than it began; b4 ends on 'blossoms glaze white'.
- SCR-010 holds. Take out b4 and b5 has no reason to sacrifice; take out b3 and b4 has no cause. Swap b3 and b4 and 'the choice fails' comes before the choice.
- SCR-029 holds. b1: 'a ring of lit fire baskets', the place is the background of lighting them.
- SCR-032 holds. b2 is heard (the wind drops), b3 seen (the last log), b4 follows her choice, b5 follows b4. The joins read but, therefore, but, therefore, therefore.
- SCR-016 holds. Want: 'save', filmed as lighting baskets. One obstacle.
- SCR-017 holds. The need is in the card and shows once, in b5, against the want.
- SCR-018 holds. The past sits in the worn rungs and carved initials of the ladder. Nobody speaks.
- SCR-028 holds. b1 opens on her lighting the baskets.
- SCR-025 holds. b3 and b5 are her choices; only the catalyst happens to her.
- SCR-026 holds. The choice in b3 costs the upper rows, the choice in b5 costs the ladder. The ending is partial, not a moral.
- SCR-019 holds. One outer layer; the echo is the hand on the rung.
- SCR-020 holds. No rival. The middle (b4) shows the first plan was wrong, and the turn returns to the ladder of b1.
- SCR-021 not_applicable. The piece has a hero.
- SCR-022 holds. b1's wind is ordinary and b6's wind is danger over; the ladder moves from keepsake to price.
- SCR-024 finding (info). The grey light of b6 is the only change of light. It is the same hour ending and the outcome of the night, not a new scene. The user may read it otherwise.
- SCR-030 holds. The loss is visible. The swap test fails, and `story.md` names the dropped first idea.
- SCR-033 holds. The ladder moves from relic to fuel to price.

## Four drafts that fail

Typical first drafts, with the repair.

1. A postcard. Draft `b1`: 'a quiet orchard at night'. It fails SCR-009 and SCR-029. Repair: 'an unguarded blossoming orchard becomes a ring of lit fire baskets'.
1. Two events. Draft `b2`: 'the wind drops and she finds the ladder'. It fails SCR-010. Repair: two beats. The ladder reaches the screen in b3 as something she passes.
1. A pair that does not close. Draft `b3` lists the plant and no later beat names `b3` in `pays_off`. The check prints:

```text
script.beats[2].plants  warning  SCR-013  Beat 'b3' plants 'the old ladder she chooses not to burn', and no later beat pays it off.
    checked: script.beats[2].plants lists 1 plant at 20 s, and no later beat names 'b3' in pays_off
    fix (creative): Pay it off in a later beat that names 'b3' in pays_off, or take the plant out of 'b3'.
```

Repair: `b5` gets `"pays_off": ["b3"]`.

1. A replacement turned round. Draft facts: `f4` (the lower rows stand alive, `b6`) names `f2` (glazing white, `b4`) in `superseded_by`, and `f2` names none. The check prints:

```text
script.facts[3].superseded_by  error  PKG-020  Fact 'f4' is replaced by 'f2', which the story does not establish after it.
    checked: script.facts[3].superseded_by is 'f2', of beat 'b4' at 30 s; 'f4' is of beat 'b6' at 52 s
    fix (creative): Name a fact that the story establishes after 'f4', or move 'f2' later.
```

Repair: the earlier fact names the later one: `f2` gets `"superseded_by": "f4"`, and `f4` none.

## The gate and the hand-over

`dramakit gates <package>` prints `G1+G2  asked by drama-bible; drama-brief and drama-story ask nothing`: the runtime is 60 s, so G1 and G2 are merged, `drama-bible` follows in generated mode and the gate belongs to it. This skill shows the story and the beats as a preview, writes the state and hands over:

```text
## Decisions
G2: waiting for drama-bible (story and beats ready)
Template: one-act@1
Waivers: none
```

```text
Story stage done for frost-fires.
Package: FrostFires/drama/package.json (6 beats, 5 facts). View: FrostFires/drama/story.md.
Checks: no findings; skipped PKG-018 (no reviewer finding is recorded), SCR-023 (the shots are not written yet) and SCR-034 (no act to read). Judged: 15 holds, 0 warning, 1 info, 1 not applicable. Waivers: none.
G2: waiting for drama-bible.
Next: drama-bible (the orchard grower, the orchard, the ladder and the rest from the roles in story.md), then drama-script.
```
