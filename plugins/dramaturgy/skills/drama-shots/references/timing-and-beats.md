# Timing and beats

<!-- toc:start -->

## Contents

- The rows that bound the seconds
- Scene and shot
- Prefer the longest meaningful shot
- The causal beat
- One generation is not one set-up
- The price of a beat and the ceiling
- Arcs: where a cut is not allowed
- The pair rule
- Spare time and inserts
- Narrated films
- Is the time enough
- Beats with no physical phases
- Lengths that are not chosen
- Key shots and holds by register
- No stretch without a cut
- Chains of continuous shots
- A music video
- From beats to shots

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

## The rows that bound the seconds

Every number below is read once at the start of the run and written into the targets table in chat. None of them is copied from this file.

| Row                                                  | Bounds                                                   | Read by                  |
| ---------------------------------------------------- | -------------------------------------------------------- | ------------------------ |
| `profile <profile>/clip_window`                      | the whole seconds a shot may last                        | SHT-001                  |
| `profile <profile>/beat_price_s`                     | the seconds one causal beat needs                        | SHT-002, `dramakit plan` |
| `profile <profile>/arc_floor_s` and `arc_link_max_s` | the pair rule below                                      | SHT-003                  |
| `profile <profile>/internal_cut_min_s`               | the shortest shot that may carry an internal cut         | SHT-018                  |
| `profile <profile>/scene_limit_s`                    | the longest scene                                        | TIM-005, `dramakit plan` |
| `profile <profile>/continuation_tail_s`              | how much of the previous clip a continuous shot is given | the export               |
| `profile <profile>/handle_s`                         | the seconds asked before and after a shot's planned part | the export               |

`dramakit data show profile <profile>` prints all the profile rows, and `dramakit data show profile <profile>/beat_price_s` prints the evidence for one. The beat price is calibrated on generator experiments and its own note says it is not a fact; the arc floor, the link ceiling and the scene limit are doctrine statements of an earlier pipeline of the same author. Say so in the targets table, and do not argue a number with a rule: change the shot, or waive the rule with the user's reason. On `h3-max@1` the beat price, the arc floor and the link ceiling are carried over from Seedance 2.5 and UNTESTED there, and SHT-002 and SHT-003 are skipped; its `internal_cut_min_s` is none, so a shot that names a cut and packs several beats is split at the cut (SHT-018).

The band of the shot count (`dramakit data show family shot_count_generated`) stays out of the targets: in five runs of an earlier pipeline of the same author, a number stated before the shots became the number the plans kept (n 5). SHT-010 compares the count with the band once the shots exist (step 5 of 'From beats to shots'); the band is arithmetic never tried on AI video (UNTESTED).

## Scene and shot

> Source: earlier pipeline of the same author: its shared partial on scenes and shots. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: field names and limits are the plugin's (`scenes`, `shots`, `transition`, the scene limit row); the closing sentence on the violation is joined with the plugin's own account of what the checks see.

A scene is a continuous piece of action in one place or one event; a shot is one generation clip inside it. The border between them runs along the event, not along the camera.

- A change of angle, point of view, lens, size, camera movement or clip length does not start a new scene: these are different `shots` of the same scene.
- A continuous single-topic action up to the scene limit, in one place, is one scene with several shots. This is a default, not a preference: such a piece is split into scenes for the sake of drama only when the user asks for chapters, episodes, different places or different times.
- An event longer than the scene limit is cut into scenes no longer than the limit, and the first shot of each later scene is set to `continuous` with `continuity_from`. Such a cut breaks no rule and does not count as extra scenes.

A violation looks like this: a continuous single-topic piece is laid out as many scenes of one shot each, so the editing beats have been promoted to scenes. TIM-005 counts the seconds of a scene; whether a scene is one action in one place is judged (SHT-013), and nothing in the check output shows a wrong cut. The night bakery of `references/worked-example.md` is a case: its six shots cut into one scene per script beat, in one room on one night, printed `no findings` (2026-10-29), and only the plan's `3 clips for 30 s` hinted at it, where the one-scene plan says `1 clip for 30 s`.

## Prefer the longest meaningful shot

> Source: earlier pipeline of the same author: its shared partial on beat density. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: "the director" becomes the writer of the shots; the figure for a physically long beat is dropped; the fixed boundaries of the user become the brief and the runtime.

Prefer long shots. First look for the longest meaningful shot in the window of the chosen model, keeping the development of the action and of the camera. When feasibility is equal, choose the longer shot and fewer generation calls. This is a preference, not a minimum length: a finished gesture is not stretched with an empty pause, and the ceiling of beats, the total running time and the limits fixed by the brief are not exceeded. A short shot must follow from the material or from a limit of the profile, not be the usual default. TIM-012 asks the judge this question. The preference stops at the uncut limit: a master that plays past `max_uncut_s` of the family table runs on only where inserts break it, and TIM-020 checks that ('No stretch without a cut').

The price of a beat below is a lower bound for the layout, not proof that the action will have time to run. The ceiling on the number of beats stays a constraint. After the layout, the writer checks the time for preparation, movement, contact, consequence and camera ('Is the time enough'). One physically long beat can take far more than its price, and that is no reason to invent extra beats. The longer window is chosen by the execution and by what the profile allows, with the constraints of the brief kept.

## The causal beat

> Source: earlier pipeline of the same author: its shared partial on beat density. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: the counting is attached to the field `causal_beats` and to SHT-002; the two paragraphs are joined; the sentence on the failing timing conflict is rewritten for the gate and the brief; the sentence on two or three shots a minute is dropped, the shot count being a data row (SHT-010).

A **causal beat** is one action of the main subject of the shot with a visible result, which fits one phrase: who, does what, what changed. The phases of one action are one beat: "inserts the key, turns it and pushes the door" is one beat, "unlocks and opens the door", and so is the direct physical consequence of an action ("drops the mug, and it breaks"). A new beat begins where the subject goes over to another action, a new event happens in the frame, or a new actor enters with an action of their own. Camera movement and micro-movements inside the same action (a glance, a breath, a trembling hand) are not beats. Background, extras and weather are not beats either, even when they give the subject a reason for the next action: the beat is that action, and the reason is part of it. They become a beat of their own only when they physically intervene in the action, as a passer-by blocks the door or a gust of wind tears the letter from the hands. Changing from one vehicle to another, or changing clothes inside a shot, is already two beats.

`shots[].causal_beats` holds one phrase per causal beat, and SHT-002 counts them against the seconds. A beat of the script is larger than a causal beat: one script beat usually breaks into three or four causal beats, an action, the partner's answering action and its result. Count causal beats, not script beats: beats that were packed into one piece of the script are counted for each shot separately. How many shots come out of a minute is a consequence of the material and the window of the profile, not a goal. If the mandatory actions do not fit after the free time has been redistributed and the own borders rebuilt, report a concrete timing conflict to the user (which beat, how many seconds short, which options remain: a longer runtime through `drama-brief`, a shorter beat through `drama-script`). Do not shrink actions to the price automatically and do not delete them from the script.

## One generation is not one set-up

> Source: earlier pipeline of the same author: its shared partial on beat density. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: the profile that "declares an internal cut" becomes the row `internal_cut_min_s`; the speech clause cites SND-001; the passage on profiles with a list of lengths is cut to one sentence; the figure of 4 to 10 seconds a beat is dropped; the identity clause names the references of the plugin; a parenthesis on the start frame of the next shot is added.

A shot is one generation, not one camera set-up. A profile that documents an internal cut renders several set-ups in one call, and each set-up after the cut declares its own size and angle. So the length of a shot is set not by how many things fit into one continuous take but by how many fit into the window of the profile. Consecutive beats of one scene are packed into one shot while three limits hold: every packed beat keeps at least the price in seconds; the pack does not go past the top of the window; the pack does not cross the border of the scene. A beat that no longer has its price goes to the next shot: a window that is not filled to the top is not a place for an extra beat. A pack with a cut is not made if it would come out shorter than the length from which the profile documents a cut, and unlinked beats then go as separate shots. A pack also ends before the line of another speaker, a character or a voice-over: a shot has at most one voiced segment (SND-001, owned by `drama-audio`).

Below the length from which the profile documents a cut, a shot holds one set-up. Only an arc is packed into such a shot, linked beats at their price up to the top of the window, and everything unlinked falls apart into separate shots. Packing more into a shot than the window allows is impossible on any profile: the remainder goes to the next shot, and an action that does not fit the window is a reason to rebuild the split or to return the conflict. A profile that lists allowed lengths instead of a range gives the nearest listed length, never shorter than the execution needs; rounding down does not shorten the physical phases of an action.

A cut costs identity. The start frame anchors only the first set-up, and after the cut it holds nothing. So a pack stops at a cut (what follows becomes a shot of its own, with its own start frame) when a face or an object behind the cut must stay recognisable and a single start frame anchors it, with no reference that holds through the whole generation. In the other cases the three limits decide. `dramakit data show profile <profile>/reference_limits` says what the profile documents about references.

## The price of a beat and the ceiling

> Source: earlier pipeline of the same author: its shared partial on beat density. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: the figures (four seconds, the working rate, 10, 20 and 30 s with 2, 5 and 7 beats) are replaced by the rows; the validator is SHT-002; the sentence about a shot longer than the window is rewritten for SHT-001; a sentence on the floor of the quotient is added; the Before and After blocks are the plugin's own, and the example of nine beats of the original is not carried over.

The price of a beat is the row `beat_price_s`. The length is derived from the number of causal beats: N beats need at least N times the price and usually take somewhat more, with the window of the profile cutting from above. Six beats are one generation, not six calls at a short length. Below the price per beat the model does not work the action through: it skips actions, glues phases and diverges from the text. Above it a beat takes the time its physical execution needs, or air, by the rules below, and not because there happens to be room.

The **ceiling** is the reverse side of the same price: it is checked on `causal_beats` of one shot against its `planned_s`, and each causal beat gets at least the price in seconds. SHT-002 floors the quotient, so a shot that is just under two prices pays one beat. A take shorter than the price, which H3 Max allows from 2 s, still holds one: SHT-046 asks every generated shot for a causal beat, so SHT-002 never asks for none. On H3 Max the price itself is carried over from Seedance 2.5 and UNTESTED. A shot longer than the window is counted by the same price; that no profile renders it is a separate finding of SHT-001 about the length, not a reason to skip the count. Above the ceiling the model skips actions, glues phases and diverges from the text. A length above the price is by itself no finding.

The length that falls to a beat above its price is the time of physical execution, or air for weight, inertia, reaction and the after-life of the frame, and not a place for extra events. The timing segments and the "beats" in the prompt guides of generators are phases of a prompt; there can be more of them than causal beats (one beat often takes two or three segments), and they do not change the ceiling.

Before (the plan as first written; the arithmetic is the SHT-002 line printed on 2026-10-29):

```text
s03  planned_s 5   causal_beats: "the timer rings", "the baker turns"
     Shot s03 holds 2 causal beats, more than the 1 that 5 s pays for at 4 s a beat
```

After (the beat that belongs to another action goes to its own shot, and the timer gets a close-up):

```text
s02  planned_s 4   causal_beats: "the timer reaches zero and rings"
s03  planned_s 4   causal_beats: "he turns, lifts the peel off its hook and dust falls from it"
```

## Arcs: where a cut is not allowed

> Source: earlier pipeline of the same author: its shared partial on beat density. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: none beyond the plugin's vocabulary.

An arc decides where a cut is not allowed. Count the causal beats of a piece and walk the borders between neighbouring beats. At each border ask one question: is the meaning of the next beat lost if one does not see how the previous one passes into it without a break? Where the answer is yes, a cut would kill the cause: those beats go in one set-up for their whole length, with no internal cut between them. Where the answer is no, a cut is legitimate, and its place is inside the same shot, with a new size and a new angle after it.

The test has to filter, and what it filters out does not go anywhere: it stays in the same shot, behind the cut. A common subject, a common location and a common time do not make an arc: three actions of one person in a row are three set-ups, not one. Remove the cut in the mind: if the cause of the next beat does not change, there is no arc. An arc is when the next beat is called up by the previous and the same subject holds: "rakes the ash out of the firebox, fishes a charred key out of it, pockets it". But "pushes the wardrobe, the wardrobe falls on the door, the door jams" is not an arc: the fall and the jam are direct physical consequences of the push, that is one beat and not three, and the subject also moved on the way from the person to the wardrobe and then to the door.

## The pair rule

> Source: earlier pipeline of the same author: its shared partial on beat density. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: the "floor" is the row `arc_floor_s`, the "band of the short shot" is the row `arc_link_max_s`; chains are runs of `transition: continuous`; the passage on user-fixed segments is dropped, since the package has no field for them; the last paragraph is joined with the plugin's own band of the shot count; the figures are replaced by the rows; the sentence on SHT-003 and the judge is the plugin's own.

The floor is counted not on one shot but on a chain of consecutive shots with `transition: continuous`. A chain is the layout's claim that the action inside it does not break. It begins with the shot to which the first `continuous` is attached: that shot itself stands on `cut`, but the frame is inherited from it, and it is a link of the chain on a par with the others. A chain does not cross the border of a scene: if a scene itself opens with a shot on `continuous` (that is how a scene joined to the one before it is marked), that shot is the head, and the last shot of the previous scene does not enter the pairs.

A pair of neighbouring links that together reach the arc floor, while both links stay inside the link ceiling, is an arc not yet cut apart. Check the pair on the same two conditions as any arc: does the same subject hold, and is the beat of the second link called up by the beat of the first? If both hold, the arc was cut instead of being assembled: the linking is declared, and the shots were not derived for it. If at least one fails, there was no arc: the same `continuous` is set when a new character, object or vehicle enters, and a chain, in claiming continuous time, promises neither a common subject nor a cause. SHT-003 reads the first half of this (a continuous pair of generated shots in one scene, both inside the link ceiling, together at the floor, with a shared character), and the judge reads the second half with SHT-005 and SHT-007.

Such a chain is rebuilt by the rules of packing above: only a chain that fits the window goes into one shot as a whole, and a chain of several tens of seconds fits no window. Padding a pair up to the floor with air is still forbidden: a chain shorter than the floor claims nothing beyond inheriting the frame.

The pair is counted, not the sum of the whole chain, because the floor is needed inside one shot. Five links of five seconds make twenty-five, but no pair reaches the floor, and padding a pair with air is barred by the same ban, so the floor is not violated by such a chain. That does not make it right: whether the packing above assembles it into one shot is decided by the profile and not by the floor, and the floor cannot see that from durations alone.

The band of the short shot is asked of the same pair, not of the whole chain. Two links within the link ceiling join into one shot from the floor up to twice the ceiling, and the price of a beat is kept by itself: such a rebuild is legitimate, and it is visible from durations alone, without reading `action`. A link longer than the ceiling may carry two or three beats or one physically long beat; whether it can be joined with its neighbour is a question about beats, not about layout. So it does not enter a pair and takes out of the count only its own two borders. A chain 12-10-10-10 is three linked short shots next to a link outside the band: what the long one holds cannot be seen from durations, while the pair 10+10 is fully visible, and the floor counts it as usual.

The window of the profile separates a legitimate cut from a defective one, and without a window the floor is not counted at all. A window that does not reach the floor cannot hold a pair of that length, and the floor stays silent. Where the window does not hold a whole arc, the arc is cut, and a link next to the cut may come out longer than the ceiling: such a cut is made by the window, not by a mistake of the layout. That needs no exception of its own: a link longer than the ceiling is outside the band and so enters no pair. Only that link leaves the count, not the whole chain: in a chain 7-7-13 the pair 7+7 remains a cut arc, and the floor counts it.

The source text sets no ceiling on the number of shots, and the floor is not laid on their length: a board of only short shots is not touched by the floor while the shots are not chained. A piece of scattered actions falls apart into short shots with a `cut` and fresh anchors between them and no chains at all, the floor is silent, and whether to pack such a board into fewer shots is decided by the packing above. What is caught is not a short board but a cut arc. This plugin does set a band on the shot count (SHT-010, `family shot_count_generated`); it is a theory that was never tried on AI video (UNTESTED), a warning at most, and the user may waive it with a reason.

## Spare time and inserts

> Source: earlier pipeline of the same author: its shared partial on beat density. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: the figure for the after-life of a still beat is dropped; the test of an insert is tied to SHT-012 and the spare time to TIM-011; the last sentence, on the fields of an insert, is the plugin's own.

When the beats do not fill the running time. After the beats are parsed and packed into shots, a scene may not fill up: that is air, not an error. It is spent on purpose: a still beat gets a long after-life, and in a shot whose content is stillness itself the after-life is longer still; or a found arc is stretched above the price. Beats must not be invented for the unoccupied time. And the air must not be smeared in an even layer by inflating every shot: a board on which all shots are of one length is a sign that the length was not chosen (SHT-011 for the lengths, TIM-011 for the choice).

A separate case of a long shot is one whose content is stillness: waiting, watching, an unbearable pause. It too is chosen for the material and does not come out by itself, and it carries no cut of the main line inside; past the uncut limit, inserts break it (TIM-020, 'No stretch without a cut').

A shot with no causal beat at all is either that or a deliberate insert of its own class: a title, an insert on a still object, an animated archive photo. There is no other beatless shot: a piece without the subject's action is not a shot but a wasted call, and it is packed into a neighbouring shot, unless the scene border forbids it. There is one test: name the class of the insert; if it cannot be named, there is no beat and no shot (SHT-012). In this plugin an insert shot has an empty `causal_beats` and says its class in `action` ("an insert on the oven timer"), and `origin` is `title` or `still` when the piece is not generated. SHT-046 warns of a generated shot with an empty list, and the writer waives it with the class of the insert as the reason. A window of another shot's take (`take_from`) is neither: its picture and its beats are those of the shot that made the take, SHT-052 refuses a `causal_beats` written on it, and SHT-012 and SHT-046 do not read it.

## Narrated films

The average pace of a voice is right across a film and wrong for a single line: three narrated episodes voiced by one cloned voice ran 2.41, 2.61 and 2.34 words per second, and a line spread about 30 % either side (one ran 9.31 s against an estimate of 7.0 s). Shots timed from the estimate came out too short for some lines. In a film with voice-over or narration the lines are voiced first with a cheap speech pass and measured (`dramakit package measure-voice`, described in the `drama-audio` timing reference), and each shot is timed to the measured lines. TIM-007 and TIM-006 read `narration[].measured_duration_s` in place of the estimate and name the figure they used. This order is UNTESTED as a way to avoid retiming; the speech pass costs a little, and the final voice may differ in length from the cheap one, so a line voiced again is measured again.

## Is the time enough

> Source: earlier pipeline of the same author: the shot-timing partial of its director agent. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: the Blueprint, `video.motion` and `camera.description` become the package, `action` and `camera.note`; the return of one corrected scene by a tool is dropped, the repair going through the check instead; `report_blocker` becomes a conflict reported in chat; the sentence on fixed segments is dropped; the closing sentence on `risks` is the plugin's own; the figures of the working rate are replaced by the row.

After the split into beats, check the time of each shot before the shots are handed over. The number of beats limits overload but does not measure the duration of execution: one beat may include a long approach, the work of a mechanism and the completion of a camera move.

1. Break the mandatory action into preparation, travel, contact, visible consequence and completion. Take into account the starting position, the distance, the support, the mass, the occupied hands, the character of the movement and the needed legibility of the result. Add the time of the necessary angle or camera pass, and of speech. Do not assign universal seconds by the type of action, and do not add a new pause that the material does not need.
1. Consecutive dependent phases must fit in total. Parallel ones may overlap only if they are physically compatible and the needed events are visible in the chosen composition. The camera is not counted as a beat, but its pass takes time; a camera move does not replace the travel of an object.
1. Where their order or time matters for the execution, write the local phases from 0 to `planned_s` into `action` and the related angles into `camera.note`. `end_state` must be reached by the actions shown inside the shot. Do not add the service estimate as a new field of the package.
1. Prefer the longest meaningful shot in the window of the profile, keeping the total running time. If the actions do not fit, raise the length to a supported value not shorter than the needed execution. Do not pick the minimum sufficient time automatically, and do not add empty pauses. The working rate, a little above the price of a beat, is a starting reference; one physically long beat may take well beyond it without adding a fictitious second beat. The price itself, at least the row `beat_price_s` per beat, is still kept.
1. Keeping the given total running time, move free time from other shots within the flexible part, or change the own split by completed actions. Keep causality, the cast, the objects, the mandatory angles and the continuous camera movement. Raising the number of short shots creates no time by itself. Do not count on generating a long source and then taking the mandatory action from its first one or two seconds: the model may perform it later, and in the pipeline the length of the shot and of the request must be the same.
1. Recompute the affected `planned_s`, `scenes[].duration_s` and the later borders; check the joints, the outgoing and incoming states and the sum of the lengths (TIM-001). If the execution is impossible within these limits, report the conflict with the shot, the mandatory phases and the concrete limit.

When a scene comes back from a check with its timing found infeasible, change only the lengths, the descriptions or the split that are needed, and keep the ids of the untouched shots. Keep the time budget of the scene unless the brief changed it: the seconds of one scene are not taken from another by an edit. If that cannot be avoided, report the time that is needed and the borders it touches for a joint recount. Rewording with "faster", or moving the event into `end_state` without a shown transition, does not fix a shortage of time.

Examples for the self-check:

- One beat "takes out the key and opens the door" includes freeing the occupied hand, the approach, taking out the key, the work of the lock and the opening. If 4 seconds are assigned to it, check all the phases; the phrase "one beat" does not justify the chosen length.
- The camera rises from a support to the face while the hero shifts a heavy panel. Both the movement of the panel relative to the support and the final angle must read; a face that the camera has reached does not prove that the move was done.
- A handover ends after the border of the shot: raise the available time, or move the own border with agreed states, keeping the interception itself. If a fixed border is incompatible, report the conflict.

Where the doubt stays and the sum is fixed, say it in `risks` of the shot, in one line a person can act on: the phase that may not fit, and what would be cut first.

## Beats with no physical phases

A reaction, a realisation, a reveal and a hold have no distance, mass or contact to count, so the phases of 'Is the time enough' give them no seconds. Their time is what the viewer needs to take the beat in. The plugin words them as a physical beat is worded, in order and in three parts: what is shown first, what changes, and what is held at the end. This section is the plugin's own plain reasoning and is UNTESTED; no run has compared one wording with another.

| Beat        | Shown first                           | What changes                              | Held at the end               |
| ----------- | ------------------------------------- | ----------------------------------------- | ----------------------------- |
| Reaction    | the cause, in frame or just done      | the face or the body                      | the changed face              |
| Realisation | the look that goes to the thing       | the face, as the thing is taken in        | the face, or the thing it saw |
| Reveal      | the cover, or the frame about to open | the cover going or the frame opening      | the thing, whole and readable |
| Hold        | the subject in its stillness          | nothing, but one small thing keeps moving | the whole shot                |

```text
reaction     "The fisherman reads the letter, and his face goes still."
realisation  "The fisherman's eyes go to the ring on her hand, and his smile stops."
reveal       "The fisherman pulls the cloth off, and the lantern stands in full view."
hold         "The fisherman stays at the pier edge, and the steam from the cup keeps rising."
```

- The names of the beats are the writer's, for planning. An `action` shows only what the camera sees: "realises" is an invisible state and "does not look up" a negated action, and SHT-020 flags both (a copy of `harbour-morning` with each in `s02`, 2026-10-30). The four sentences above printed nothing from SHT-020 or SHT-015 in the same copy.
- Time is carried by verbs of state and by order: "goes still", "stays", "keeps rising", and "then" or "as" between the parts. An adverb of time ("slowly", "for a long moment") sets no seconds; the seconds are `planned_s`, and the order is the sentence (plain reasoning, UNTESTED).
- A reaction, a realisation and a reveal are each one causal beat, so each costs at least the price (`dramakit data show profile <profile>/beat_price_s`), and the seconds above the price go to the held part, where the viewer reads. A hold is the case of 'Spare time and inserts' whose content is the stillness, and it takes the length its material asks. Where the order matters, the seconds go into `action` as in 'Is the time enough' ("0 to 2 s: the fisherman pulls the cloth off. 2 to 5 s: the lantern stands in full view").
- A hold is not one gesture stretched over a long window, which SHT-007 flags. The sentence names what keeps the eye, the face that stays or the steam that rises, so that the judge can tell a chosen stillness from a stretched gesture. The hold after a peak is the air that TIM-010 looks for.

## Lengths that are not chosen

Three patterns give the look of a rhythm and are not one.

- **A mechanical short-long pattern.** Lengths that alternate, a short shot and a long one and a short one and a long one, or that climb by a fixed step, come from the pattern and not from the beats. SHT-011 flags only a plan whose shots are all one length: a copy of `harbour-morning` at 4, 8, 4 and 8 s printed no SHT-011, and at 4, 4, 4 and 4 s it printed one (2026-10-30). The writer reads the lengths in play order beside the functions of the beats, and the judge reads them with TIM-010 and TIM-012: each short shot follows from its material, and each long one from a beat that needs the seconds.
- **Every clip at its maximum.** The longest meaningful shot (TIM-012) is not every shot filled to the top of the window (`dramakit data show profile <profile>/clip_window`). The top is a limit and the beats choose the length: seconds past the price go to the beats that need them, and air spread over every shot is a finding of TIM-011. A copy of `harbour-morning` with all four shots at the top of the window printed SHT-011, and with two of them two seconds shorter it printed none (2026-10-30), so a plan near the top passes the script and is left to the judge.
- **Three of one length in a row.** SHT-072 reads `planned_s` on the main line in play order and warns at the third of three shots whose lengths lie within one frame of the generator (one over its `output_fps`), a longer run being one finding; two in a row pass. The contract example `harbour-morning` (four shots of 4 s) prints `4 shots in a row last the same to one frame (4 s, 4 s, 4 s, 4 s), so the cut ticks at one beat.` at `shots[2].planned_s`, and a copy with its second shot at 5 s prints nothing from it (scratch copies, 2026-11-05). The run of three and the one-frame tolerance are UNTESTED as a measure of a mechanical cut.

Both are mended the same way: the length is set shot by shot from the targets table ('Prefer the longest meaningful shot', 'Is the time enough'), and the lengths are read in play order once more before the gate.

## Key shots and holds by register

Two fields let the cut lean on chosen shots. Both are optional, and a plan without them is read as before.

- **Key shots.** `shots[].key` marks the shot the piece opens on, the one it turns on and the one it ends on: `opening`, `turn` or `ending`, at most one of each, so one to three key shots or none (the loader refuses a second of a kind and names both paths). SHT-073 holds each key shot apart from its neighbours: a size neither shot beside it on the main line has, and a hold longer than every other shot of its scene by more than one frame. On a copy of `harbour-morning` with `s02` as the turn at 4 s beside `s01` at 4 s it printed `Key shot 's02' (turn) lasts 4 s, and 's01' of scene 'sc1' lasts 4 s, so it is not the longest hold of its scene.`, and with `s04` as the ending it printed that and `Key shot 's04' (ending) is 'wide', as 's03' beside it, so the cut does not set it apart.`; the turn at 5 s passed (scratch copies, 2026-11-05). A key is a claim about the story, so it goes on the shots the beats lean on (the hook, the turn, the ending of the script map), not on the best-looking ones. The manifest and the generation plan carry the key on.
- **The register.** `brief.register` (`elegiac`, `reverent`, `dreamlike`, `wry` or `urgent`) sets a band of seconds for every shot: `dramakit data show family registers` prints the base, the shortest and the longest hold of each. TIM-018 holds each shot of the main line inside the band of the register and a key shot at least at its base; a brief with no register is skipped. On a copy of `harbour-morning` set to `urgent` it printed `Shot 's01' lasts 4 s, and the urgent register holds a shot 2.5 s at most.` for each of the four shots, and set to `elegiac` no TIM-018 line (2026-11-05). The five bands are taken as facts from a public open-source pipeline, cited in the row with its commit and licence, and are UNTESTED on a cut.
- **The band is screen time.** It applies to `planned_s`, the seconds shown, never to the length of a take. The short ends lie below some clip windows (`dramakit data show profile <profile>/clip_window`): every shot of the `urgent` band is shorter than the shortest take of `seedance-2.5` and of plain `h3`, so there it is a window of a longer take (`references/cutting-and-takes.md`), whose price is the take's seconds.
- **Inserts are left out** of SHT-072, SHT-073 and TIM-018, since an insert takes its length from what it covers (`references/inserts.md`).
- **The longest hold of a band is a ceiling, not a licence.** A shot may keep the longest hold of its register only where inserts break it into stretches of the uncut limit or less (TIM-020, next section); the band itself is not changed by it.

## No stretch without a cut

Viewers tire of a picture that stays as it is, so no stretch of picture plays longer than `max_uncut_s` without a cut. The value is a suite rule of 2026-11-07, one for every family, and UNTESTED as a measure of attention: `dramakit data show family max_uncut_s` prints it with its source. TIM-020 is an error, so the export stops until a cut is added or the user waives the finding with a reason.

- **What ends a stretch.** A change of main-line shot whose `transition` is not `continuous`, and the start and the end of an insert. Shots joined `continuous` are one stretch, so two of 2.5 s joined so add up to 5 s. A change of shot that lies under an insert is no cut, and an insert is itself a stretch of its own length.
- **What it reads.** `planned_s` and `transition` of the main line and `insert_over` and `at_s` of the inserts, at the shots stage and for generated and footage shots alike (a footage shot plays its stretch of the clip, and its `planned_s` is that length). The re-check of the bound cut (SHT-077) runs it again on the lengths the edit bound.
- **What the finding says.** On a copy of `harbour-morning` with `s01` at 6 s it printed `From s01 at 0 s to s01 at 6 s the picture plays 6 s with no cut, over the 4 s a stretch may last.`, naming the stretch from shot and second to shot and second (scratch copy, 2026-11-07).
- **The ways out.** An insert over the master, 1.5 to 2 s long, placed so that each side keeps the limit: a master of 6 s with an insert from 2 s to 3.5 s plays 2, 1.5 and 2.5 s, and passes (`references/inserts.md`, 'Breaking a long master'). Or two shots of different sizes cut together, as a window of one longer take (`references/cutting-and-takes.md`). Or a `continuous` join set to a cut. The longest hold of a register band does not lift it.

## Chains of continuous shots

> Source: earlier pipeline of the same author: the prompt of its director agent. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: the profile "with an internal cut" is the row `internal_cut_min_s`; "the three limits" refer to 'One generation is not one set-up'; the sentence on the `agent_selected_timings` mode is dropped; the second paragraph, on what a continuous shot needs at export, is the plugin's own.

Derive the number of shots from the causal beats of the piece. Count a chain of `transition: continuous` on a profile with an internal cut as a whole: if it fits the window as a whole, assemble it into one shot, placing a cut at every border where the arc does not forbid cutting; if it does not fit, pack shots by the three limits and not one shot per link. A pack with a cut that would come out shorter than the length from which the profile allows a cut is not made: the links between which a cut is legitimate then stay separate shots. The pack also ends at a cut by the rule 'A cut costs identity', and before the line of another speaker.

At export, a continuous shot must name the shot it continues in `continuity_from`, and its request then carries the last seconds of that clip as a video input (`@tail:s03:3` on 2026-10-29; the seconds are the row `continuation_tail_s`) and waits for that clip. A continuous shot with an empty `continuity_from` passes `check --stage shots` and makes the export stop: `shots[3].continuity_from: a continuous shot names the shot it continues from`, exit 1 (run of 2026-10-29 on a scratch copy). A `continuity_from` that names a footage shot, a still or a title is warned by SHT-045 at that stage, since only a generated clip has an end to take. A scene has no transition field, so a scene joined to the previous one by `continuous` has its first shot set to `continuous` with `continuity_from`, and that shot carries the joint. `drama-package` records that a continuation is priced with its video input and cost more than three plain clips together on the contract example, so every `continuous` is a claim worth its cost: set it where the action is one take, and `cut` where the camera changes.

## A music video

A piece of the family `music-video` plays its song whole from the start, so the `start_s` of each entry of `brief.song.sections` is also its second in the piece, and the `function` of a beat names a stage of the template `song-map@1` (`dramakit data show template song-map@1`). The pacing comes from the song and not from the story alone. This section is the plugin's own plain reasoning and is UNTESTED; the sections and the rows are read, never recalled.

- Cuts land on every section boundary, a stretch with no singing included. The `planned_s` of the shots before a section add up to its `start_s`, and no shot straddles two sections. A window of a take may last any length, so the sums are exact; a plan of plain shots only, in whole seconds, comes as near as whole seconds allow. No scripted rule reads this, so the writer sums the lengths section by section. A section shorter than the clip window is a window of a longer take (`references/cutting-and-takes.md`).
- With `brief.song.bpm` the cuts inside a section fall on bars, counted from the first section that is not silent; the bar counts by stage and the arithmetic are in `references/cutting-and-takes.md`, 'Cutting on the bar'. A singer who mouths the song can be a take synced to it, whose windows keep their place on the song, in a location without a plate (same file, 'A take synced to the song').
- Inside a section the length of the shots, the tempo of the camera and the light follow the energy of its stage:

| Stage                   | The shots                                                                                                                     |
| ----------------------- | ----------------------------------------------------------------------------------------------------------------------------- |
| intro                   | the hook of the piece (`hook_stage` of the template)                                                                          |
| verse, the status quo   | the longest shots of the piece, a static or slow camera, soft light                                                           |
| pre-chorus              | each shot a little shorter than the one before, the camera starting to move                                                   |
| chorus, the desire      | the shortest shots of the piece, one or two bars where the song has a tempo, a moving camera, the strongest contrast of light |
| bridge, the turn        | a change that the shots on both sides do not share: the size, the angle and the light together                                |
| last chorus, the payoff | the pace of the chorus again, with the strongest image of the piece                                                           |
| interlude               | a scene with an event in it, never a pause                                                                                    |
| outro                   | the last image, held                                                                                                          |

- Energy comes from the length of the shot and the content of the frame, not from stronger words. A chorus camera still names its amplitude and its visible result, and an intensifier still overshoots (`references/camera-language.md`, 'Amplitude, result and intensifiers').
- An interlude is a solo, a break or a drop. `drama-story` gives it a beat with an event of its own, and the shots show that event, cut as often as its energy asks; a shot that only holds a look while the solo plays shows no action.
- The song is the sound of the piece, so the shots are written `audio_content: none`: an `ambience` shot would put generated sound under the song (`<plugin>/skills/drama-audio/references/modes-and-gates.md`, 'A music video').

## From beats to shots

The procedure that the sections above add up to, in the order of the work:

1. List the causal beats of every script beat, one phrase each (who, does what, what changed). Mark the borders that are arcs by the test above.
1. Pack the beats of the scene into shots by the three limits (a music video packs by the sections of its song, 'A music video'). A shot gets `planned_s` of at least the price per beat, plus the execution time of its phases, and no more than the window allows.
1. Count each shot: `floor(planned_s / price)` is the ceiling of its `causal_beats`. Fill `causal_beats` with the real count.
1. Give the spare seconds to the beats that need them, not to every shot; list the inserts with their class.
1. Mark the key shots, if the piece leans on any, and read the lengths in play order: no three of one length in a row, each key shot the longest of its scene, and with a register every length inside its band ('Lengths that are not chosen', 'Key shots and holds by register').
1. Add the lengths up per scene (TIM-001) and for the piece (TIM-013, and the last line of `dramakit plan`), and compare the count of shots with the band of the row `shot_count_generated`.
1. Run `dramakit plan <package>`: it proposes whole-second clips that hold the beats of each scene at the price, cut at the scene border and at the scene limit. It counts script beats, reads no shot and no speech, and exits 0 whenever it prints a plan, so its clips are a floor to compare with, not the shot list.
