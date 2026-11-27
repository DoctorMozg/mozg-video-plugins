# Shot reasoning

<!-- toc:start -->

## Contents

- The order of decisions
- Where each answer lands in the package
- One goal per shot
- The intensity ladder
- Standing restrictions
- The carry table
- Motivating a movement
- Self-check

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

## The order of decisions

> Source: earlier pipeline of the same author: the shot-reasoning partial of its director agent. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: the second person becomes the impersonal; the size in the truce example is spelled as the closed word of the plugin.

The camera is not chosen first. The narrative answer comes first, and the graphic decision that follows from it comes second. The reverse order gives frames that are technically correct and dramatically accidental.

Two questions about the viewer come before everything else. For each shot: what must the viewer **know**, and what must the viewer **feel**? Then the conversion step: what must the viewer **see** in order to know it? The answer to the third question is the content of the frame, and the four pairs below work on it. If the description is overloaded and something must give, the priority is unambiguous: the idea is understood first, everything else after. Neither light nor angle saves a frame in which the viewer did not understand what it is about.

**Four pairs.** Every decision about a frame has a paired narrative ground. The graphic side is what gets filled in, but it is derived from the narrative one:

| What is decided              | What it follows from                                      |
| ---------------------------- | --------------------------------------------------------- |
| where the shot is taken from | whose point of view the viewer takes in this shot         |
| size                         | how far, emotionally, the viewer stands from what happens |
| angle                        | what the viewer's attitude is to what is seen             |
| a cut or a movement          | whether two points of view are compared here              |

Physical distance reads as emotional distance: choosing a size is not choosing a frame border but choosing how close the viewer is allowed to come. The questions partly overlap, which is normal; they do not define four independent fields. The fourth is partly between shots: it concerns the link with the neighbouring shot, not only this one.

A line of reasoning looks like this. Two opponents sign a truce, but one of them remains a mortal enemy to the other, so the viewer must not come close to him in any frame of the scene; from this, no size closer than `wide` is taken on him anywhere, even at the moment of the signature. The narrative answer here **restricts** the set of allowed frames before a single one is chosen. That is how it should work: it cuts away first, and what is left is filled.

## Where each answer lands in the package

The goal, the know-feel-see answers and the ladder step below are not fields. They are the writer's reasoning, shown in the table in chat, and each one leaves a trace in fields that the checks and the judge can read.

| Answer                                  | Where it shows                                                                                        |
| --------------------------------------- | ----------------------------------------------------------------------------------------------------- |
| what the viewer sees                    | `action`, `start_state`, `end_state` and `causal_beats` of the shot                                   |
| how close the viewer stands             | `camera.size`                                                                                         |
| the attitude to what is seen            | `camera.angle`                                                                                        |
| whose point of view                     | `camera.angle` (`first-person`), `staging.camera_side`, `staging.subjects[].facing`                   |
| whether two points of view are compared | the cut to the neighbour: its `camera.size`, `camera.angle`, `camera.movement` and `transition`       |
| what the beat changes                   | `script.beats[].state_change` and `function`, which the judge reads as the narrative reason (SHT-005) |
| a restriction that outlives the shot    | the standing restrictions and the carry table below                                                   |

A shot is checked against its beat, not against the writer's memory of why it was framed that way: a reason that no field shows is a reason the judge cannot find.

## One goal per shot

> Source: earlier pipeline of the same author: the shot-reasoning partial of its director agent. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: the last sentences, which name the validator of the original and its fields, are rewritten for the fields of the package and the judge.

Acceptance test: name exactly one of four things that the shot must carry beyond doubt.

| Goal        | What it means in practice                                              |
| ----------- | ---------------------------------------------------------------------- |
| action      | what exactly happens: the event reads by itself, without a caption     |
| personality | who this character is: what he or she is like, not what he or she does |
| expression  | what the character feels now                                           |
| mood        | what the atmosphere of the moment is, whoever is in the frame          |

The goals are separate, and so are the decisions made for them: a frame set up for personality need not carry expression. Above all four stands the meaning of the shot in the scene, the reason it exists at all; if the named goal does not serve it, the wrong goal was chosen. The test works before generation: it constrains the description, so that what stays in the frame is what works for the goal. The goal does not become a field of the package, and the judge does not receive it: a shot is read through its fields. So the goal reaches the check only through them, and it is worded so that what it is read from stands in `action`, `end_state` and the camera note.

## The intensity ladder

> Source: earlier pipeline of the same author: the shot-reasoning partial of its director agent. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: the second person becomes the impersonal; "the writer of the shots" replaces the second person in the last sentence; the paragraph after the table, on how a step lands in the fields, is the plugin's own.

An intensity step replaces an epithet. Tension is set by the camera position relative to what is established, not by the word "tenser". The scale works on shots with a character: a graphic shot and the first shot without a character get no step, since there is nothing to count from.

| Step | Camera position                                        | What it gives                             |
| ---- | ------------------------------------------------------ | ----------------------------------------- |
| 0    | not moved relative to the previous shot                | no contrast at all                        |
| 1    | behind the character                                   | neutral, the viewer watches from the side |
| 2    | closer to the line of his sight, at about medium level | the viewer is drawn into the situation    |
| 3    | turned to face the character, wide-angle               | most anxious                              |

Step 0 is not a neutral option but a failure mode: every shot is generated from an independent prompt, and if the camera position in neighbouring shots is not assigned explicitly, no contrast arises by itself. Direction works reliably, magnitude does not: the third step is more anxious than the second, but by how much is set by nothing. The 180-degree rule is kept by the writer of the shots: no model holds it between separate generations, so the screen geometry of neighbouring shots is entirely the writer's responsibility.

A step has no field of its own. The plugin lands it through `staging.subjects[].facing` (`away` puts the camera behind the character, `camera` in front, `left` or `right` in between), `staging.camera_side` and the size and angle words, and the table in chat names the step of every shot with a character. That `facing` carries the ladder is the plugin's reading of the export, not a measurement (UNTESTED).

## Standing restrictions

> Source: earlier pipeline of the same author: the shot-reasoning partial of its director agent. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: `constraints.invariants` becomes the standing-restrictions line of the targets table and of the run state; the second paragraph, with the pointer to `brief.constraints`, is the plugin's own.

If a narrative ground lives longer than one shot, its place is the standing restrictions, not only the description of the current frame. A rule of the form "this character is no closer than `wide` in this scene" outlives the shot, and if it is not recorded, the next shot will not see it.

The restrictions are written once, in the targets table in chat and in the run state, and every later shot of the scene is read against them. A restriction that holds for the whole piece is already in `brief.constraints`, which this skill reads and never edits: the contract example `harbour-morning` carries "No face closer than a medium shot.", and with it `medium close-up` and `close-up` are barred wherever a face is in frame. No scripted rule reads `brief.constraints` against the sizes, the actions or the props, so the writer applies it and the judge confirms it (SHT-034, `references/judgement.md`).

## The carry table

The standing-restrictions line of the targets table and of the run state is a table made before the first shot, one row for each line of `brief.constraints`: the constraint word for word, the beat that carries it, the shots that do, and a status. It is shown in chat beside the targets. A script that meets a constraint does not make the shots meet it, because the shots add what the script left open, such as a prop, a branded object or a gesture.

- `carried`: something the user asked for is seen or heard in the named shots.
- `absent as asked`: something the user ruled out is in no shot, prop or line.
- `held`: the constraint cannot be carried as written. The shot that would carry it is flagged under SHT-035 and needs a staging choice from the user, or it runs into a limit of the generator profile such as `characters_in_frame_max`. It goes back to the user with the reason.

The night bakery of `references/worked-example.md`, read off its final plan:

| Constraint                         | Beat | Shots                                                                                     | Status          |
| ---------------------------------- | ---- | ----------------------------------------------------------------------------------------- | --------------- |
| One location, one night.           | all  | s01 to s06, all in `sc1`                                                                  | carried         |
| No face closer than a medium shot. | all  | s03 and s06, the closest faces, at medium; s02 and s04 are close-ups of a timer and hands | absent as asked |

The table is filled in three steps:

1. Before the first shot, copy each constraint and its beat from the constraint map of `story.md` (`all` marks a limit that holds throughout; with no map, read the beat from the script), and write the status aimed for: `carried` for something asked for, `absent as asked` for something ruled out.
1. Add the shots to the row as they go into the list.
1. At the gate, read every row again against the file that ships. The judge makes a table of its own from that file (`references/judgement.md`), and the two are compared.

A constraint that no scene of the script carries is not made good in the shots: it goes back to `drama-script` (SCR-037), or to `drama-story` when the map names no beat for it, as a `G4 open:` line. A `held` row is never dropped without a word: it is an open item with its reason (`references/gate-and-files.md`), the user picks a staging choice or keeps the departure with a reason, and a change of the constraint itself goes to `drama-brief`. A restriction that the writer adds for a scene, such as "this character is no closer than `wide` in this scene", is a row of the same table; the judge reads the rows of the brief only.

## Motivating a movement

> Source: earlier pipeline of the same author: the shot-reasoning partial of its director agent. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: `locked camera` becomes `static`, the closed word; a sentence on a measured probe of negated camera phrases is added to the third bullet; the last bullet's clause about the model configuration profile becomes the closed list of movements.

Movement raises involvement and assigns the viewer a point of view, but by itself it does not shift the emotional tone; the tone is carried by the content of the scene.

- Motivate a movement by involvement or by the assignment of a point of view. The wording "move the camera to heighten the drama" is replaced by a concrete one: whom the viewer follows, through whose eyes the viewer looks, what must enter the frame during the move.
- In scenes with a strong charge of their own (a climax, a shock, a disaster) the contribution of movement is overlapped by the content, and a static frame works there no worse. The return from movement is higher in scenes that are weakly charged.
- Static is a choice, not the absence of one. It is worded positively: "the camera is locked", not "the camera does not move". On Seedance 2.5 a negated camera phrase held as well as a locked camera in a probe of 16 shots (0 of 12 drifted, one model, one frame), so SHT-020 does not flag it (`dramakit data show profile seedance-2.5/negated_camera_phrases`, UNTESTED for any other generator); the positive wording is still the default.
- The viewer does not tell the carrier apart (dolly, steadicam, handheld); what counts is the opposition of static to moving. Weight in the description is spent on the carrier only where the character of the shake itself is needed: `handheld` is the one carrier among the closed movements, and the closed list outranks this rule.

## Self-check

> Source: earlier pipeline of the same author: the shot-reasoning partial of its director agent. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: the last item names the standing restrictions instead of `constraints.invariants`; the item after it, on the carry table, is the plugin's own.

- For every shot, are "know" and "feel" named and converted into "what the viewer will see"?
- Is the size of each shot derived from the narrative answer, not chosen first?
- Is exactly one goal named per shot (action, personality, expression or mood), and does it serve the meaning of the shot in the scene?
- For every shot with a character, is the camera step named, the zero step included?
- Does the side from which the camera looks at the line between the characters stay the same in neighbouring shots?
- Is every movement motivated by involvement or by a point of view, not by the hope of an emotional shift?
- Did every restriction that lasts longer than one shot reach the standing restrictions?
- Has every line of `brief.constraints` a row of the carry table, with its shots and its status, and does each `held` row carry its reason?
