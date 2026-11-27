# Beats and budget

<!-- toc:start -->

## Contents

- State the run
- Where each number lives
- A beat row
- State change: before and after
- Order: therefore, but and the swap
- Carried by: the mute test
- Sizing and tiling
- Stages, plants and payoffs
- Story facts
- Constraints: the beat that carries each
- Story beat and causal beat
- Inputs that change where beats come from

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

## State the run

Write this block in chat before the first beat. Every number in it is printed by a command in the next section, never typed from memory.

```text
Runtime 60 s, family narrative, mode generated, text mode visual_first, wordless true.
Template one-act@1: hook, catalyst, development, turn, ending.
Beats: 4 to 6. Hook starts by 6 s. Catalyst reaches 6 s to 12 s. Place changes paid for: 1.
Idea (brief.idea): one night in a blossoming orchard, a frost coming, not enough firewood.
Outcome (brief.outcome): the viewer understands what saving the blossoms cost the grower.
Constraints (brief.constraints): none.
```

The figures above are the sample for `worked-example.md`. A new run prints its own.

## Where each number lives

| Need                  | Command                                                 | Compute                                                                                                                                                                                               |
| --------------------- | ------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Beats for the runtime | `dramakit data show family beats_per_minute`            | The band of the family times runtime over 60. The check rounds the ends outward. Read the evidence note of the row for where its source puts a beat: a small scene, not a frame.                      |
| Hook deadline         | `dramakit data show family hook_deadline`               | A share of the runtime or a number of seconds, by family. The hook beat starts by it.                                                                                                                 |
| Catalyst window       | `dramakit data show template <name>`                    | The `catalyst` line gives a stage and a share; multiply the share by the runtime. A beat of that stage must reach the window. A line that says `none` means no window: write 'none' in the run block. |
| Exposition            | the same template row                                   | The `exposition` line gives the stage and the latest share at which it starts, or `none`.                                                                                                             |
| Place changes         | `dramakit data show family location_changes_per_minute` | Rate times runtime over 60, rounded up. A change costs a beat.                                                                                                                                        |
| Speakers              | `dramakit data show family speaker_limits`              | The limit for this runtime.                                                                                                                                                                           |
| Dialogue share        | `dramakit data show family dialogue_only_share`         | The largest share of beats that dialogue alone may carry, by text mode.                                                                                                                               |
| Beat price            | `dramakit data show profile seedance-2.5/beat_price_s`  | Read only to size an event (see 'Story beat and causal beat').                                                                                                                                        |

A figure that none of these rows holds is an assumption, and the gate text says so. The template shares and the density bands are derived for short AI video and carry the evidence mark UNTESTED in their rows; the gate text repeats it when a decision rests on one.

## A beat row

```json
{"id": "b2", "start_s": 10, "end_s": 20, "function": "catalyst",
 "state_change": "the wind drops, so tending the fires becomes racing the frost", "carried_by": "sound",
 "location_id": "orchard"}
```

- `id`: `b1`, `b2` and on, in order. Letters and digits, no spaces. Each id once: SCR-038 reports an id that a second beat takes, an error that nothing waives.
- `start_s`, `end_s`: seconds on the runtime. Each beat starts where the one before it ends.
- `function`: a stage name of the template and nothing else (SCR-008).
- `state_change`: one phrase for what is true at the end and was not at the start.
- `carried_by`: `visual`, `dialogue`, `sound` or `narration`.
- `location_id`: the place the beat happens in, a snake_case id such as `orchard`, the same id for the same place in every beat. A beat with no place of its own leaves it out. `drama-bible` declares each id in `locations` (CHR-011 reads this from the bible stage), and SCR-015 counts the changes of place from these ids once any beat names one.
- `plants`: one phrase for each thing the beat sets up for later: an object, a promise or a question.
- `pays_off`: the ids of the beats whose plants this beat pays off.
- `act`: the number of the act, counted from 1; on every beat or on none (`long-form.md`).
- `anchor` stays absent. `drama-script` fills it with words of the script.

The schema makes `function`, `state_change` and `carried_by` optional; SCR-006, SCR-007 and SCR-008 make them mandatory.

## State change: before and after

A state change names what is different, not what the film does. It has one event and one cause that a viewer can see or hear (SCR-010, SCR-032). It uses no word of feeling that the picture cannot show, no camera term and no name.

| Draft                                     | What is wrong                                                                           | Row                                                                                               |
| ----------------------------------------- | --------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------- |
| 'a quiet orchard at night'                | A postcard: the end equals the start (SCR-009) and the beat only establishes (SCR-029). | 'an unguarded blossoming orchard becomes a ring of lit fire baskets'                              |
| 'tension builds'                          | A mood with no event and no cause (SCR-032).                                            | 'the wind drops, so tending the fires becomes racing the frost'                                   |
| 'the wind drops and she finds the ladder' | Two events in one beat (SCR-010).                                                       | Two beats, one event each.                                                                        |
| 'she remembers her father'                | Backstory told as an inner state (SCR-018).                                             | 'she passes the old ladder and chooses to feed only the lower rows': the object carries the past. |
| 'the lower rows go dark'                  | No cause on screen (SCR-032).                                                           | 'the choice fails: the lower baskets gutter too and their blossoms glaze white'                   |
| 'she learns to let go'                    | The need is named (SCR-017).                                                            | 'she breaks the ladder into the lower baskets and the fires climb back'                           |

The test for a row: a viewer who sees only the picture and hears only the sound can tell the start of the beat from its end. The removal test of SCR-010 follows: take the beat out, and what comes after must stop making sense. If it still reads, the beat was never a beat.

## Order: therefore, but and the swap

A row can pass its own test (SCR-009, SCR-010) and still stand in the wrong place. Two reads of the whole chain catch that. The joins are a working rule of two writers (`craft-sources.md`, 'Therefore and but') and the swap is the plugin's own read; neither is measured on generated video (UNTESTED). They are how SCR-032 and SCR-010 are judged on order (`judged-checklist.md`).

1. **Therefore or but.** Put one of the two words between every pair of neighbouring rows: 'therefore' when the second beat is what the first one causes, 'but' when the second beat works against what the first one set going. A pair that takes only 'and then' has no cause between its beats: change the second row so that it follows from the first, or cut it. A row that names its own cause ('the wind drops, so tending the fires becomes racing the frost') carries its join with it.
1. **The swap.** Swap two neighbouring beats between the hook and the ending and read the chain again. If the story reads the same, the order carries no cause and the beats are a list. If it breaks, the order was doing the work. A piece too short to have two beats between its hook and its ending skips the swap and reads the joins alone.

```text
b1 but b2:        the ring is lit, but the wind drops
b2 therefore b3:  the frost is racing, so she feeds only the lower rows
b3 but b4:        she feeds the lower rows, but the choice fails
b4 therefore b5:  the lower baskets gutter, so she breaks the ladder into them
b5 therefore b6:  the fires climb back, so at grey light the lower rows stand alive
Swap b3 and b4:   'the choice fails' now comes before the choice it undoes

Draft b4:         'a fox crosses the slope'
b3 and then b4:   nothing in b3 causes the fox, and swapped the two read the same
```

The swap moves beats; the swap test of the story card (SCR-030) changes the hero's name and job. Where a source fixes the order, the order stays: the user's script is cut in its own order and the sections of a song keep theirs. A failed join or swap there is a finding for the gate or a change to what a beat does, never a reordering.

## Carried by: the mute test

Name the channel without which the change would not reach a viewer who has only the others. One channel per beat, even when two help.

1. Mute the sound. If the change still arrives, the beat is `visual`.
1. Remove the picture. If a sound alone makes the change arrive, the beat is `sound`: an event that strikes eye and ear together, a silent event answered by a fitting sound off screen, or a sound that decides what follows.
1. A line spoken on screen that itself changes the state is `dialogue`. A line that accompanies an action is carried by the action.
1. A voice over the picture that supplies what the picture cannot is `narration`. It needs a voice profile.

The wordless brief allows `visual` and `sound` only. The text mode caps the share of `dialogue` beats (`dialogue_only_share`), and a piece that is not speech-first needs one `sound` beat (SND-007, read later by `drama-script`). A piece where every turning point rests on a spoken line is a radio play, and a piece where no beat is carried by a physical event is talk; both are Raskin's markers of imbalance (`craft-sources.md`, section 4).

## Sizing and tiling

- The first beat starts at 0 and the last ends at the runtime. No gap and no overlap (TIM-002, never waived).
- Use whole seconds, or whole bars inside a song section. A shot that shows its whole take lasts whole seconds, so an edge at 16.67 s needs a window of a longer take there. A song section that starts between two seconds keeps its edge (TIM-017, 'Inputs that change where beats come from'). With `brief.song.bpm` the shots of a section are cut on bars, so an edge inside a section sits on a whole bar, counted from the first section that is not silent (`<plugin>/skills/drama-shots/references/cutting-and-takes.md`, 'Cutting on the bar'). No rule reads either.
- Lengths follow the event. A decision beat needs the room to be seen; an unequal tiling passes.
- Count first, cut second: choose the number of beats inside the band, then place the edges. A count outside the band is fixed by merging or splitting events, never by editing `runtime_s` or the check.

## Stages, plants and payoffs

Every `function` is a stage name that `dramakit data show template <name>` prints, and nothing else: a `function` of `plant` or `payoff` is an SCR-008 error.

- The hook stage is the first beat, and it starts by the hook deadline. A template with no hook stage (`recap@1`) lets the first beat carry the hook.
- A beat that sets something up lists it in `plants` and keeps its stage name. The beat that pays it off lists the id of the planting beat in `pays_off`. Any beat may plant, the hook and the catalyst included.
- SCR-013 reads time order, not the order of the array: a plant is paid off by a later beat that names it, and a payoff names an earlier beat that plants. It tells three faults apart: a plant nobody pays off, a payoff whose named beat does not come before it, and a payoff whose named beat plants nothing (`checks-and-counts.md`, 'Findings and their fixes'). An id that no beat has is SCR-036, an error that nothing waives and that the story stage reports; the plant it was meant to pay off shows as unpaid under SCR-013 as well.
- With several pairs (2 min and up), `long-form.md` says how to follow them.
- The template is a field of the brief, set by `drama-brief`. When the story fits another template better (`dramakit data list template` prints them with their families), say so at the gate and send the change to `drama-brief`; never switch the template inside the beats.

## Story facts

A story fact is one thing a beat makes true that a later stage must keep: who is where, who holds what, who knows what, who has left, what is alive or dead, how two people stand, a count. `script.facts` holds them beside the beats, one atomic fact each, tied to the beat that establishes it. Later stages keep them: `drama-script` judges its lines against the facts still in force, and the general pass of `drama-review` labels each fact kept or broken. Write a fact for each state that a later beat, line or shot leans on; a detail nothing later touches is no fact. How many facts a piece needs is not measured (UNTESTED).

```json
{"id": "f1", "beat_id": "b1", "subject": "the ladder", "kind": "at",
 "value": "the ladder leans on the oldest tree", "superseded_by": "f3"}
```

- `id`: `f1`, `f2` and on, each once.
- `beat_id`: the beat that establishes the fact.
- `subject`: who or what the fact is about, as the story words it: a role or a thing, never a name.
- `subject_id`: left out at this stage. `drama-bible` binds it to the character, location or prop that the subject is, once the bible names it; in a revision run whose bible is written, bind it here.
- `kind`: `alive` (living or dead), `exited` (left the story), `holds` (has an object), `knows` (knows a thing), `at` (is at a place), `relation` (stands to someone), `counter` (a count), `free` (anything else).
- `value`: the fact in words, as it stands at the end of its beat.
- `superseded_by`: the id of the fact that replaces it when a later beat changes it, such as the ladder that leans on the tree in `b1` and burns in `b5`. The replacement comes later in the time of the story: a later beat, or later in the list within the same beat. With no `superseded_by` the fact holds to the end.

PKG-020 holds the list at the story stage: an id taken twice, a `beat_id` the map does not have, a replacement the package does not have or one the story establishes earlier are errors that nothing waives; a `subject_id` is held to the bible once the bible is written (`checks-and-counts.md`). `worked-example.md` lists the facts of the orchard piece.

In an episode of a series the facts are also what the series takes from the episode. `drama-package` drafts `series_delta` from them, citing each by its id with the beat that shows it, and `drama-series` adds them to the canon when the episode is closed. So, in an episode:

- every change the series must keep after the episode is a fact on the beat that makes it true;
- a change to a fact of the bible is a new fact that states the new state; the bible fact it replaces is named beside it in the gate text by its canon id (`e02-f1` for a fact an earlier episode's close entered, as `facts` of the bible holds it), since `superseded_by` points only at facts of this package;
- a character who leaves or dies gets a fact of kind `exited` or `alive`, and one who returns gets a fact of their own;
- a secret told to a character is a `knows` fact on the beat where they learn it.

`series_delta` itself is not written at this stage.

## Constraints: the beat that carries each

`brief.constraints` holds the limits the user gave: things to include, things to avoid, brand rules and limits for young viewers. They outrank the idea (`craft-sources.md`, 2.3), so read them before the first beat and list them in the run block. After the cut, give every entry a row in the constraint map of `story.md` (`gate-and-files.md`, 'The story view'): the entry as written and the beat that carries it. The map is the first two cells of each row of the carry table that the shots stage keeps and that the judges of SCR-037 and SHT-034 write (constraint, beat, script lines or shots, status), so it also tells `drama-script` in the scene of which beat each must-include has to stand.

- An entry that asks for something: the id of each beat in which it is seen or heard.
- An entry that rules something out, or a limit that holds throughout: `all`, after every row has been read for it.
- An entry that no beat can carry without breaking the idea: a `[STORY GAP: ...]` for the gate. It is neither dropped nor reworded in the map.

A limit on shots, voice or sound still gets its row, because the carry table has one row for each entry. Sample entries for the orchard piece, whose brief holds none:

| constraint                      | beat       |
| ------------------------------- | ---------- |
| The old ladder is in the piece. | b1, b3, b5 |
| No animals appear.              | all        |

## Story beat and causal beat

A story beat is a small scene with one event. The shots stage splits it into causal beats, each one action of the main subject with a visible result, and prices an action at `dramakit data show profile seedance-2.5/beat_price_s` seconds. The beat-density section of the prompts of an earlier pipeline of the same author says one script beat usually splits into three or four actions, while the price printed by that command, divided into the length of the beat, allows fewer (the sources disagree, `craft-sources.md`, section 5). Do the division for each beat and write the event so that this many actions tell it. Name no shot size, angle or movement here.

## Inputs that change where beats come from

- **A script supplied by the user.** `brief.source_script` names the file kept beside the package (`file`, relative to the package folder) and its `sha256`. Read that file. Cut the beats from the script in its order and leave its words alone. Read the logline, the want and the need out of it. Invent nothing it lacks. Where it breaks a rule, report the finding at the gate and let the user decide; never rewrite the user's script to pass a check. In `story.md`, give for each beat the first words of its passage, which is where `drama-script` finds the anchor of the beat.
- **A song.** The family is `music-video` and the template `song-map@1`. The beats follow `brief.song.sections` (the name and `start_s` of each section), with edges on the section boundaries: each section after the first begins where one beat ends and the next starts, and a section that a beat runs across is a TIM-017 warning at `brief.song.sections[<i>].start_s` that names the beat (`references/checks-and-counts.md`, 'A song and its sections'). A stretch with no singing (a solo, a break or a drop; the section names say which, and where they do not, the user is asked) takes the stage `interlude`: a beat with an event of its own, never a pause ('the lantern drifts on through the solo' is a postcard, 'the lantern snags in the reeds, so the current must work it free' is a beat; SCR-009, SCR-029). The stage may stand between any two sections, so its place in the list that `dramakit data show template song-map@1` prints says nothing about its place in the song. A `brief.song` with no `sections` has no list yet (the brief carries `[BRIEF GAP: song.sections - ...]`), and from this stage on `dramakit check <package> --stage story` reports that as the error PKG-016, which no waiver covers. Ask the user for the sections before mapping any beat, and send the answer to `drama-brief`, which records it in the field. No lyric is written or copied. The rules about the hero (SCR-016 and its neighbours) drop out of the list for this family: print the list with `dramakit rules list --skill drama-story --family music-video`.
- **No acting character.** A process, an object, an environment: the beats are steps of the process or changes in the state of the object (SCR-021). No hero, want or sacrifice is invented. The story card becomes a process card: first state, last state, what carries the change, the ring.
- **A series episode** (`micro-drama@1`). The stages end on a cliffhanger by design, while SCR-022 speaks of a single piece. Say which case applies in the gate text. The rule on one layer of conflict (SCR-019) may be too strict for this template; the gate text flags it as untested. An episode whose brief names a series also serves its window slot (`long-form.md`, 'An episode of a series').
- **Footage or a mix.** `footage-mode.md`.
