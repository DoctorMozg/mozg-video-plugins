# Physics in a clip

<!-- toc:start -->

## Contents

- What SHT-050 asks
- The nine questions
- Before and after
- Writing a finding
- What the writer does with a finding
- A strike that has to land
- Dance
- Big vehicles
- What is not tested

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

## What SHT-050 asks

A generator draws the `action` of a shot as one unbroken take of `planned_s` seconds, so the sentence has to be something a single take can hold. A body that must turn in mid-stride, a crate that moves with nothing behind it or a net that becomes birds comes back as a clip that shows the break. SHT-050 asks whether each generated shot can happen as written inside its clip. A shot with an internal cut (`references/camera-language.md`, 'Internal cuts') is read set-up by set-up, since each set-up is one take.

The rule is judged, because a script reads words and cannot tell which way a body faces from a verb, or whether a push is shown. It is a taste option: a finding is an `info` at most, and the user may keep the shot with a reason. The neighbours keep their own part: the count of actions and the phases they need are SHT-007, the seconds paid for each causal beat are SHT-002, eyelines and props across a cut are SHT-027 and the clothes of a character are SHT-039. The eighth question touches SHT-007 and SHT-002 on purpose, since one beat can still ask for more change than its seconds hold. The ninth has a scripted half: SHT-068 reads the verbs of the pre-pose table against the first frame and SHT-069 reads the words of an appearance and of two states, and the judge reads what their words miss.

## The nine questions

Each shot is read against all nine. The fields to read are those of `references/fields-and-export.md`; `facing` is on the screen, as the contract has it.

| No. | The question                                                       | Read                                                         | A finding looks like                                                                                  |
| --- | ------------------------------------------------------------------ | ------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------- |
| 1   | Does a body move the way it faces?                                 | `action` beside `staging.subjects[].screen` and `facing`     | a subject that faces right and walks off to the left; one that faces away and walks at the lens       |
| 2   | Does a motion that needs contact show the contact?                 | `action` and `props`                                         | a crate that slides, a boat that pushes off, a door that swings, with nothing named to move it        |
| 3   | Does one body pass through another?                                | `action` beside the subjects of `staging`                    | two people who pass each other in a doorway; a hand that reaches through a table                      |
| 4   | Does a subject keep one identity from the first frame to the last? | `action`, `start_state` and `end_state`                      | a net that becomes gulls; a man who turns into the boy; a cup at the start and a lamp at the end      |
| 5   | Is each place held by one thing, and each thing in one place?      | `start_state`, `action` and `end_state`                      | a lantern on its hook and in his hand at once; a cat on the chair where the baker sits                |
| 6   | Does the camera fight the subject?                                 | `camera.movement` and `camera.note` beside `action`          | a pan to the right after a boat that leaves to the left; a push in on a subject that runs at the lens |
| 7   | Does an effect come before its cause?                              | `action` and `causal_beats` in the order they are written    | the window breaks and then the stone flies; the light is on and then a hand finds the switch          |
| 8   | Does the progression fit the seconds?                              | `start_state` and `end_state` beside `planned_s`             | a tide that comes in, lifts the boat and carries it out to sea in four seconds                        |
| 9   | Can the take start from its first picture and reach its last?      | `action` beside `start_state`, the frame and the shot before | a seated man who walks off at once; a cat that is on the rail with nothing that brought it            |

A step backwards is fine when the `action` says it is one, and a piece whose premise is the impossibility (a dream, a transformation) breaks questions 3 to 5 on purpose; the user keeps those shots with that reason.

Four such breaks have a name the package carries: `premise` lists `reflection` (a figure in glass or a mirror), `one_becomes_many` (one figure becoming many), `strike_break` (a strike with a break) and `body_part_closeup` (a close-up of a hand or a foot) for a shot that holds one on purpose. The export copies the list to the request, so fal-media probes the class before the batch and its judge reads the break as meant, not as a fault. SHT-066 is the scripted half of this rule for those four: it warns on a generated shot whose words name a class while `premise` is empty (`references/checks.md`; the word lists are English; 32 of 47 fires were true, 4 doubtful, all from one film, 2026-11-19; false fires read burst or swinging as an adjective or hips, and a lying mirror shard as a reflection; recall UNTESTED).

## Before and after

```text
1  Before: facing right   "The fisherman walks off to the left along the pier."
   After:  facing right   "The fisherman walks to the right along the pier, toward the boat."

2  Before: "The crate slides across the deck."
   After:  "He pushes the crate across the deck with both hands."

3  Before: "The baker and the girl pass each other in the narrow doorway."
   After:  "The girl waits at the side while the baker comes through."

4  Before: s05  "The net rises and becomes a flock of gulls."
   After:  s05  "The net is thrown up and hangs open against the sky."
           s06  "Gulls lift off the pier."   (a cut between them)

5  Before: "The lantern hangs on its hook, and he holds it up to the window."
   After:  "He lifts the lantern from its hook and holds it up to the window."

6  Before: movement pan, note "pans right along the quay"   action "The boat drifts out to the left."
   After:  movement track, note "follows the boat out until the mist closes round it"

7  Before: "The window breaks, and the stone sails through it."
   After:  "The stone flies at the window, and the glass breaks round it."

8  Before: planned_s 4   "The tide comes in, lifts the boat and carries it out to sea."
   After:  planned_s 4   "The tide lifts the boat off the mud."   (the rest goes to the next shots)

9  Before: start_state "gulls sit on the rail"   "A cat is on the rail, and the gulls scatter."
   After:  start_state "gulls sit on the rail"   "A cat jumps up onto the rail, and the gulls scatter."
```

## Writing a finding

A finding names the shot, the number of the question and the text that breaks it. Its path is the field that holds that text: `shots[1].action` for most questions, `shots[3].camera.movement` for the sixth, `shots[2].planned_s` for the eighth. The quote is a short phrase of the field that `grep -nF` finds, and the condition that fails is read from the second field. A row of the judge's table:

| Rule    | Result        | Quoted text                          | Field and condition read                                                                                     |
| ------- | ------------- | ------------------------------------ | ------------------------------------------------------------------------------------------------------------ |
| SHT-050 | finding, info | walks off to the left along the pier | `shots[1].action` against `shots[1].staging.subjects[0].facing`: question 1, he faces right and is sent left |

A shot that passes all nine has no row. A plan with no finding answers holds and quotes the action that asks the most of one take.

## What the writer does with a finding

- Reword the `action` so that one take can hold it (questions 1, 2, 3, 5 and 7): the motion follows the facing, the push is named, one body waits while the other passes, an object is in one place at a time and the cause comes first.
- Move the change to a cut (4 and 8): two shots, each with one identity or one stage of the progression. Each new shot pays for its own beats (SHT-002), and a shot that follows straight on may continue the first (`references/continuity-and-speech.md`, 'Continuous shots').
- Make the camera and the subject agree (6): change the word of `camera.movement` or the `action`. The words are the closed list (SHT-004), and `static` agrees with any action.
- Start the take where its first picture is (9): put the subject in the frame or the `start_state` in the pose the `action` starts from, bring a newcomer in with a move the take plays, or start from where the shot before left its subject.
- Shorten the progression or give it the seconds (8): bring `end_state` nearer to `start_state`, or lengthen `planned_s` inside the window (`dramakit data show profile <profile>/clip_window`).
- Keep the shot with a reason when the impossibility is meant: a `G4 kept:` line (`references/judgement.md`, 'Waivers and open items').

After an edit the scripted check runs again before the judge does (`references/judgement.md`, 'Applying the result').

## A strike that has to land

Question 2 has a case of its own. A swing, a kick or a punch that breaks something, in a wide take with a spin in the same action, came back in 4 of 5 takes of one H3 Max package with the target broken and the strike short of it, and SHT-020 warns on that wording (`dramakit rules show SHT-020`, UNTESTED beyond that package). Naming the distance in `start_state` did not help: two of the four failures named it. Two patterns, the cheaper first, both UNTESTED:

1. **One shot at medium size.** The strike at `medium`, with one positive sentence on where it meets its target: 'the bat meets the glass at shoulder height, and the glass bursts'.
1. **A base shot and a close insert.** The base shot ends at the top of the backswing, and the contact goes in a close insert on the target (`references/inserts.md`).

A move the shot also asks for, a spin or a pivot, goes before the wind-up or after the impact, never into the swing.

## Dance

A routine, a spin, a lift or two people dancing together came back badly in every dance take of one film made on H3 Max and Seedance, the slow dance of a couple worst, and the judges passed them (SHT-091, UNTESTED as a general rule). The words in an `action` are read for a dance word beside a routine, footwork, a spin, a twirl, a dip, a lift off the floor, or a waltz, a tango, a slow dance, a partner or 'together'. Write the dance as small sharp moves a clip can hold, such as a shoulder roll, a head turn, a hair flick or a held pose, one or two to a take, and let a cut carry the change from one to the next. A couple is two shots of one person each, or one held pose.

A limit of the brief that puts dance in every shot (`brief.constraints`) pushed the film into dance everywhere, and SHT-091 warns on it. Ask the user to name the shots or the sections that dance (`drama-brief`, `references/brief-fields.md`, 'Constraints'). Where a routine is the premise of the piece, keep the shot with a reason.

## Big vehicles

A yacht, a plane, a train or a car that moves inside a take came back wrong in one film made on H3 Max and Seedance: the yacht drove away like a car, a taxiing jet failed, and the judges passed several of these takes as the best possible scale (SHT-092, UNTESTED as a general rule). The words in an `action`, a state or a causal beat are read for a vehicle word beside a word of motion, and a small boat is left out. Write the leaving as two shots: the vehicle at rest in the first, the same place without it in the second, and a shot of the people on the quay or at the door in between to carry the time. A take may hold a vehicle that stands.

A gangway or an airstair is a prop with a size: `size_cm` and `size_axis` (its length for a gangway, its height for an airstair) go in the bible beside a person's height (`drama-bible`, `references/places-and-props.md`), because a take told nothing drew a gangway about 50 m long. Where the motion of a vehicle is the premise of the piece, keep the shot with a reason.

## What is not tested

The questions are the plugin's own reading of what a video model draws badly inside one clip, and no run compared clips written with them and without. A survey of AI-generated video evaluation (arXiv 2410.19884, version 2 of 2026-03-19) separates errors against the physics of the world from errors of consistency between frames, and its section on common error types is the nearest public ground for the two families. That section is a taxonomy: it gives no rate and names no model, and it tests none of the nine questions. `dramakit rules show SHT-050` lists the entry as `UNTESTED`. A finding is advice for the writer and the user, never a measurement of the clip.
