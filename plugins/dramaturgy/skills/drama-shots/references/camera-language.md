# Camera language

<!-- toc:start -->

## Contents

- The three fields and the note
- Size
- Angle
- Movement
- Amplitude, result and intensifiers
- Shots built on a face reference
- A locked camera is a deliberate choice
- A face that sings
- Internal cuts
- Optics
- Composition
- Contrast between neighbouring shots
- Text in the frame
- What generators fail at
- Likeness and content risk
- Self-check

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

## The three fields and the note

> Source: earlier pipeline of the same author: the camera vocabulary partial of its director agent. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: the field names are the plugin's (`camera.size`, `camera.angle`, `camera.movement`, `camera.note`); the sentence about the schema rejecting a foreign value becomes SHT-004; the third paragraph, on printing the closed words and on the exporter line, is the plugin's own.

The camera is set by three independent axes, and none of them lives in prose. Each axis has its own field with a closed vocabulary: size is `camera.size`, angle is `camera.angle`, movement is `camera.movement`. The value is taken from the table below verbatim, without additions and without own wordings. The axes are never mixed in one value: they are chosen on different grounds and carried out by the models with very different reliability, and the fields do not allow it either.

`camera.note` stays and carries exactly what the list cannot express: the extent of a movement and its visible result, the optics, the composition, and on a shot with an internal cut the set-ups by seconds. The order inside the line is the old one: first what refines the axes, then optics and composition.

The closed words are printed by `dramakit data show family camera`, and SHT-004 refuses any other word in an error that nothing waives (a shot of origin `generated` needs all three). A word the list lacks (whip pan, dolly zoom, rack focus, crane) goes into the note. The exporter writes the line as `Camera: <size> shot, <angle>, <movement>; <note>.`, so the note reads as the continuation of the movement word: "push in; slow, until the bell and the dial fill the frame". The sentence `One continuous shot, no cuts.` follows the line unless the shot names a cut ('Internal cuts'). The words outside the list that the vendor guides use are in `dramakit data show profile <profile>/camera_terms`, examples and not a closed list.

## Size

> Source: earlier pipeline of the same author: the camera vocabulary partial of its director agent. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: the words are spelled as the plugin spells them, without "shot"; "POV" becomes the closed word `first-person`; the second person becomes the impersonal; the last sentence, on the runs of close-ups, is the plugin's own.

Axis 1. Size is the most reliable axis. It is the main lever: of the three axes the models carry out size noticeably better than the others, and it carries the main dramatic load. The first column of the table is the whole vocabulary of `camera.size`; nothing outside these six rows is accepted.

| Term               | What falls into the frame                                                  | Dramatic task                                                        |
| ------------------ | -------------------------------------------------------------------------- | -------------------------------------------------------------------- |
| `extreme wide`     | the subject is barely distinguishable, the frame is about the surroundings | scale, the position of a person in space                             |
| `wide`             | the whole subject and its relation to the surroundings                     | where we are and where the action takes place: context and geography |
| `medium`           | roughly from the waist                                                     | action and surroundings on equal terms                               |
| `medium close-up`  | head and shoulders                                                         | dialogue and legible emotion                                         |
| `close-up`         | a face or a detail filling the frame                                       | reaction, emotional closeness                                        |
| `extreme close-up` | part of an object, the edges cut by the frame                              | the texture of a detail, a motif object, an insert                   |

- **Cause or reaction: the reaction by default.** When both do not fit in the frame (an explosion, or the face that looks at it), the face is taken. It is a default, not a ban: the opposite choice is allowed, but it has to be justified.
- **A `close-up` on a face needs a stated expression.** A close-up on a neutral face does no dramatic work: if a face is taken large, what is on it is said as well. The rule does not extend to a detail (a hand, a lock, an object): there the texture does the work.
- **Size is aimed at someone.** It chooses whom the viewer starts to read; taking one character large does not give the same effect on the others in a wide shot.
- **Adjacent values are poorly told apart.** Contrast is built by skipping a step: `wide` to `medium close-up` reads, `medium` to `medium close-up` hardly does.
- **Imbalance harms both ways.** Close-ups in a row dull the effect as much as wides in a row; `wide` by default is the same defect as `close-up`.
- **`extreme close-up` does not merge the viewer with the character by itself.** The effect rests on an identification built up by that moment, and a short video may not have built it. Where "from inside the character" is needed, a point of view (`first-person`) is more reliable.

A `medium close-up` does not count as a close-up for the runs of close-ups (SHT-009); `close-up` and `extreme close-up` do (`dramakit data show family camera`, `close_sizes`).

## Angle

> Source: earlier pipeline of the same author: the camera vocabulary partial of its director agent. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: the words are spelled as the plugin spells them; the permission to leave the field empty is dropped, because SHT-004 asks for all three fields, and `eye level` is the neutral default instead.

Axis 2. Angle has medium reliability. The first column is the whole vocabulary of `camera.angle`.

| Term           | Dramatic task                                                |
| -------------- | ------------------------------------------------------------ |
| `eye level`    | a neutral attitude, the viewer on a level with the subject   |
| `low angle`    | superiority, threat, the power of the object over the viewer |
| `high angle`   | vulnerability, oppression, the object under a gaze           |
| `overhead`     | a diagram, detachment, a look from outside the situation     |
| `first-person` | the viewer takes the point of view of a particular character |

Angle is carried out worse than size but better than movement. It is set explicitly where it carries meaning; where it carries none, `eye level` is the default, and a default is better than a random value.

## Movement

> Source: earlier pipeline of the same author: the camera vocabulary partial of its director agent. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: `locked camera` becomes `static`, the closed word; the exception for a shot made of several set-ups is moved to 'Internal cuts' and made to follow the profile row.

Axis 3. Movement is the weakest axis. It is the only axis where reliability is low **and** where the models differ from each other most. The direction of a move is carried out reliably, the magnitude is not: the same term gives now a barely visible shift, now a travel across the whole frame. All the rules below follow from this.

The first column is the whole vocabulary of `camera.movement`. `track` covers what is also called `follow`: the task is the same, so the value is the same.

| Term                   | Dramatic task                                                           |
| ---------------------- | ----------------------------------------------------------------------- |
| `static`               | the camera is locked; a choice, not the absence of a choice (see below) |
| `push in`              | closing in on the object, a narrowing of attention                      |
| `pull out`             | revealing context, letting go; works for endings                        |
| `track`                | accompanying a moving object                                            |
| `pan`                  | revealing space horizontally                                            |
| `tilt up`, `tilt down` | revealing space vertically                                              |
| `orbit`                | going round an object, examining it                                     |
| `handheld`             | the subjectivity of presence, the instability of a point of view        |

**One movement per shot.** If the movement has two tasks, that is two shots. The rule is carried out by the field: `camera.movement` holds one value, and a second movement does not fit. The one exception is a shot long enough for an internal cut (below).

## Amplitude, result and intensifiers

> Source: earlier pipeline of the same author: the camera vocabulary partial of its director agent. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: `locked camera` becomes `static`; "description" becomes "note"; the clause about `handheld` taking no amplitude is dropped, because the plugin counts `handheld` as a moving camera (SHT-016); the pointers to the measured rows and to SHT-015 to SHT-017 are added.

**A travelling movement gets a physical description besides the term.** The term sets the direction, the description sets the amplitude: `push in` in one word gives a sluggish approach, `push in` together with "the camera physically moves toward the object" is a full move. An extended description works as an amplitude regulator, not as a way to clarify what was meant. Hence the working definition: a travelling movement without an amplitude description is weak, with one it is a full move. `static` holds the frame in place and takes the camera nowhere, so it has no amplitude to describe.

**A travelling movement must have a visible result.** What enters the frame or leaves it by the end of the shot is written: "the nearest cars grow larger and leave the edges of the frame", "from the asphalt up to the hanging traffic lights and the sky above them". A movement set by a direction alone, with no result, falls short, and for exactly that reason the result is removed where a recognizable face is needed.

**Intensifiers work against themselves.** "Sharply", "rapidly", "sweepingly", past a threshold of force, give not a stronger movement but an unreadable frame: the geometry smears and the model draws in space that was not in the source frame. Energy is set by the content of the frame and the length of the shot, and the force of the movement stays moderate.

**Strong movement is incompatible with a recognizable face.** Where the character must be recognizable from the reference, `static` or a weak movement is taken: the bare term with no amplitude description and no named result. With a full move the model sacrifices identity for the change of angle. A named result drives the camera as much as a description of the sweep, so on such shots both are removed at once, and this is the only case in which a travelling movement stays with neither a sweep nor a result.

**Description is not spent on the quality of movement.** The smoothness of the start, the inertia, the intermediate phases are a layer for which the pipeline has no control units at all, and words do not improve it. The freed volume goes to the staging of the frame and to what is in the frame.

What the plugin measured and what it only believes:

| Claim                                                                | Where it stands                                                                                                                             |
| -------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------- |
| an intensifier overshoots; a physical description sets the amplitude | measured, one probe of 9 shots with one sample per arm, one model and one frame: `dramakit data show profile seedance-2.5/camera_amplitude` |
| a bare direction travels little, a named result travels far          | the same row, second entry                                                                                                                  |
| both levers come off on a face-reference shot                        | a rule of the digest that the probe did not test on a face reference (UNTESTED): `profile seedance-2.5/face_reference_camera`               |

SHT-015 flags the intensifier words it knows (a short list that holds "sharply" and "sweepingly" but not "sharp" or "sweeping", which are plain camera words; the rule is wider than the list, so an intensifier that is not on it passes). SHT-016 flags a moving camera without a note, or with a note that is only a direction or a pace, on a shot without a face reference. `handheld` counts as moving there, so on such a shot it also needs a note that names what the shake makes visible. SHT-017 flags the opposite fault, described next.

## Shots built on a face reference

A shot is built on a face reference when a character in its `characters` has an asset (an entry of `assets` whose `subject_id` is that character or the look the shot names for that character). On such a shot a moving camera keeps its note bare: a direction or a pace such as "slow", with no description of the sweep and no visible result. SHT-017 warns when the note says more.

| Shot                                         | Movement | The note                                                 |
| -------------------------------------------- | -------- | -------------------------------------------------------- |
| no character with an asset                   | moving   | the physical move and its visible result, no intensifier |
| a character with an asset (a face reference) | moving   | a direction or a pace only                               |
| any                                          | `static` | none needed                                              |

## A locked camera is a deliberate choice

A generator drifts out of a locked camera in a good share of its takes, however the prompt words it, and a take drawn again does not reliably fix that (the judge's static questions were 114 of the failures in 428 judged takes, 27 %; a locked H3 Max camera drifted in about 23 % of its takes). So `static` is chosen for a shot only where the cut depends on it, and then the shot sets `camera.hold_required: true`: an insert or a composite over the shot, a match cut on its framing, a graphic laid over a fixed frame, a split screen. A `static` shot without `hold_required` is exported with a slow push in, a move the models tend to make anyway, and a drift of it costs a trim to the steady part of the take and not a redraw. Prefer `push in` with a plain note on a shot nothing is laid over. Whether naming a slow push in fails less often than "locked off" is UNTESTED.

When the shot needs an energetic move and a recognizable face, they are split: a shot of the move on the space or an object, and a static shot on the face.

## A face that sings

A shot made against the song (`song_sync`) frames its singer either for the mouth or for the figure. On a generator that takes them, the export turns the choice into sentences of the prompt (`drama-package`, `references/exports.md`):

| Size                     | How the singer is staged                                                          | What the take is told                                                                      |
| ------------------------ | --------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------ |
| `medium` or nearer       | any turn: the mouth is what the shot is about                                     | the mouth follows the voice, and the head fills at least a third of the frame height       |
| `wide` or `extreme wide` | `facing: away` or turn `back`; turn `profile`; or `face: hidden` for a silhouette | the mouth follows the voice, and the singer sings from behind, in profile or in silhouette |

- SHT-058 lets a wide performance shot sung from behind or in profile through, since there the figure and not the face carries who performs; a wide singer staged toward the lens is told nothing of a turn, and on a first frame SHT-059 still warns that the face is a small part of the picture (`references/inserts.md`).
- A person whose face is `out_of_frame` is not told to sing.
- Beside the singing, a music video gives a fifth of its runtime and each interlude to pictures in which no face performs, and shows no lyric line literally as it is sung (SHT-074 to SHT-076, `references/checks.md`).
- The sentences are the plugin's own after the singing recipe of another pipeline. Whether they bring the lips nearer to the sung line, or keep a wide singer turned from the lens, is UNTESTED.

## Internal cuts

> Source: earlier pipeline of the same author: the camera vocabulary partial of its director agent. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: the opening paragraph and the two closing paragraphs, on SHT-018 with its probe and on the sentence that asks for one shot, are the plugin's own; the length from which the profile allows a cut is the row `internal_cut_min_s`, not a figure; where the original names the camera description the note is named; the permission to cut follows the row and SHT-018.

An internal cut is a change of set-up inside one generated clip. The profile row `internal_cut_min_s` (`dramakit data show profile <profile>/internal_cut_min_s`) is the shortest shot that may carry one, and none means that the generator documents no internal cut at all; below it, a shot holds one set-up, and a shot that cuts inside one generation while packing several causal beats is an error that nothing waives (SHT-018).

**An internal cut is written second by second.** The set-ups are listed in order and the second of each transition from the start of the shot is named: "0 to 9 s: close-up of hands on a lock, light handheld. Cut at 9 s. 9 to 16 s: wide from the doorway, low angle, slow push in". A set-up without a named second is not a cut but an ambiguity: the prompt composer may not complete it by itself and will leave one set-up for the whole shot. The size is declared for every set-up, including those after the cut, because the start frame anchors only the first. The three fields hold the first set-up entirely; the set-ups after the cut stay in the note beside their seconds, and name their own size, angle and movement in words.

**A cut costs identity.** After a cut the start frame holds nothing more, and a face after the cut is recognizable exactly as far as the references of the shot hold it; what anchors on the chosen model is told by its profile. So if the face is anchored by the start frame alone, the camera goes past the cut to where recognizability does not decide: onto an object, onto the space, onto what the character sees. A shot that needs a recognizable face to the very end is held as one set-up at any length. Where a reference holds the face for the whole generation, a cut is legitimate.

SHT-018 reads the words "cut to", "cut between", "cut back to", "cut away to", "jump cut", "match cut", "smash cut", "cross cut" and "intercut", and a cut placed on a second of the shot ("Cut at 4 s", "cut at 0:04"), in the action, both states, each causal beat and the note, on a shot of two or more causal beats below the row. A 10 s shot of two causal beats with "Cut at 4 s" or "cut at 0:04" in its note printed an error, and "the cut comes after four seconds" printed `no findings` (probes of 2026-10-29), so a cut worded another way is still the writer's to keep out and the check is a net.

**The prompt asks for one shot where no cut is named.** The camera line of a generated shot is followed by `One continuous shot, no cuts.`, and a shot whose `action`, `start_state`, `end_state` or note carries one of the words above is left without it, so the set-ups of an internal cut reach the generator as written. The list is the one of SHT-018 and it reads words. On harbour copies of 2026-10-30, 'a coat cut to the knee' in an action took the sentence away, and 'The cut comes after three seconds' in a note left it in beside that note, so the prompt contradicted itself. A cut is therefore written 'Cut at N s', and a 'cut to' that is no edit is worded another way ('a coat that ends at the knee'). The effect of the sentence on a generator is UNTESTED.

## Optics

> Source: earlier pipeline of the same author: the camera vocabulary partial of its director agent. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: the optics go into `camera.note`; the sentence about the schema closing the axes against numbers is shortened.

Optics comes after the movement and only where it carries meaning. Its reliability is as low as that of movement, so the request is worded as an effect, not a number: the direction ("wider", "only the face sharp") the model carries out, the magnitude it does not.

| Term            | Dramatic task                                                      | What to add                                        |
| --------------- | ------------------------------------------------------------------ | -------------------------------------------------- |
| `wide angle`    | space presses on a person, distortion at close range               | "the walls diverge toward the frame edges"         |
| `long lens`     | compressed depth, surveillance, isolation in a crowd               | "the background piles onto the back of the head"   |
| `deep focus`    | the background has equal rights, the character is inside the world | "both the face and the street behind it are sharp" |
| `shallow focus` | the background is struck out, the character stays alone            | "only the face is sharp, the street is blurred"    |

- **Numbers are not written.** Focal lengths in millimetres and apertures are not read by the model: the vendors have no vocabulary of optics at all, or have a slot and no list of values. The axes are closed against numbers by their fields, and optics remains the only place where a number can still physically be written, so the rule is addressed to it alone.
- **Optics does not replace size.** A blurred background does not make a medium shot large, and a wide angle does not make it wide: what falls into the frame is decided by size, and decided earlier.
- **The meaning of a shot must not rest on optics.** Like leading lines, optics is a request, not a guarantee. If the shot falls apart without it, the decision was taken with the wrong tool.

## Composition

> Source: earlier pipeline of the same author: the camera vocabulary partial of its director agent. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: "the screenwriter decides ... you answer" becomes the split between `drama-script` and this skill; the last sentence says that the plan has no compositing step, where the original says that its own pipeline has none; the bullet on relative size is the plugin's own.

- **One readable action.** Exactly one action is visible in the frame, and nothing drowns it: neither clothing in which it sinks, nor an angle that hides the main thing, nor a second character busy with something. The script decides which action in a beat is the one; this stage answers for the frame not eating it (SHT-007).
- **The silhouette check.** The action must read as a silhouette, so it is worded through the contour: "a hand with a key raised above the head against the window", not "he shows the key". The returned frame is checked the same way.
- **Tonal contrast marks dominance.** In a scene with two figures it is said explicitly who is lit more contrastingly: "the man in bright light, the woman in shadow". Without it the model chooses the focal character, and not always the right one. Where the scene rests on equality or confrontation and there is no focal character, an equal tonal weight is set, also explicitly, because the model reads silence in its own way.
- **Leading lines are requested but not relied on.** To direct the eye by perspective, the edge of a table or a strip of light is a legitimate request, but its execution is not guaranteed: the plan has no step that composites or repaints a generated frame. The meaning of a shot must not rest on leading lines.
- **Relative size is said.** Plates are made apart and carry no common scale, so a frame that holds a child beside an adult or a person beside a ship says how they compare (SHT-037; `references/continuity-and-speech.md`, 'Recurring objects and relative size').

## Contrast between neighbouring shots

> Source: earlier pipeline of the same author: the camera vocabulary partial of its director agent. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: `locked camera` becomes `static`; "the camera description" becomes "the note"; the rules and rows that bind the run lengths are added as pointers; the statement that the earlier pipeline has no editing stage becomes a pointer to the takes and windows the plugin plans.

At every cut the size changes, and with it **at least one** of the two remaining axes, angle or movement. A cut here is both the border between shots and an internal cut where the profile allows one: two set-ups inside one shot differ along the same axes as two neighbouring shots. Neighbouring shots that coincide in size and in movement merge into one and waste the running time. If on a pair of shots both remaining axes carry no meaning, a contrast in size is enough, and static is stated explicitly in both as `static`: a random angle added for the sake of the rule is worse than a step of size without it.

Contrast is also where size takes its meaning: by itself it means nothing, and the neighbourhood gives it a value. So the sizes are planned side by side at the level of the scene, not chosen one shot at a time, and then it is visible where the row sags. The checks that bind it are SHT-008 (the longest run of one size), SHT-009 (the longest run of close-ups) and SHT-028 (a plan that repeats itself in most of five ways); the allowed runs are in `dramakit data show family same_size_run` and `close_up_run`, and SHT-006 asks the judge whether the sizes carry the turns of the story. A scene of three shots or more also shows a far, a middle and a close size, and a cut moves the size: SHT-086 and SHT-087 read the far, the close and the step (`references/cutting-and-takes.md`, 'Far, middle and close in every scene').

Two limitations carry over with the rule:

- **Fast montage is planned, shot by shot.** A shot can show a window of a longer take, and one take can serve several shots with others between them, so a fast cut is written at the lengths the music or the action asks, on the bar where the song has a tempo (`references/cutting-and-takes.md`). The assembly places the windows as planned, and a hand recut in Resolve stays possible inside each take. Internal cuts of a profile are still written beforehand in the note.
- **"The camera stays, the subject grows"** is expressed by the growing scale of the subject in the descriptions of neighbouring shots, not by a push in: a push in is already another decision, and the model carries it out.

## Text in the frame

Text that must be legible inside a generated frame stays within a few words; longer text is an overlay added in post by `drama-audio` (`overlays[].rendered_in` is `post`). The limit is the row `in_frame_text_max_words` of the generator profile, which the source of the row calls a figure no source gives (`dramakit data show profile <profile>/in_frame_text_max_words`). SHT-019 reads quoted text after words such as "reads", "written" or "labelled" in the action, the states and the causal beats, and the text overlays of generated shots. It is skipped until `overlays` exists (`skipped SHT-019 ... overlays is not written yet`, run of 2026-10-29), so at this stage the writer counts the words of every sign, screen and label, and a long line is left out of the picture.

## What generators fail at

SHT-020 flags six kinds of wording in the action, the states and the causal beats of a generated shot. The word lists are the plugin's own, and the rule is wider than the lists.

| Kind                                                       | Looks like                                               | Instead                                                                                                                                          |
| ---------------------------------------------------------- | -------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| a negated action                                           | "does not move", "never looks up"                        | what the character does instead, an action someone could mime at once                                                                            |
| an invisible state                                         | "feels guilty", "remembers", "decides"                   | something the camera can see: a posture, a glance, a gesture                                                                                     |
| a precise interception                                     | "catches the thrown cup mid-air"                         | a common whole-body action: reaching, stepping, turning                                                                                          |
| hand work in many steps                                    | three or more distinct hand verbs in a sentence          | one or two visible hand steps, the rest in other shots                                                                                           |
| a rapid-cut montage in one clip                            | "rapid cuts", "montage"                                  | one continuous action in the clip, the cuts between separate shots                                                                               |
| a spin into a strike that breaks something, in a wide take | "spins and swings the bat into the window, which bursts" | the contact in a close insert, or the strike at medium size; the spin before the wind-up or after the impact (`references/physics-in-a-clip.md`) |

The sixth kind is read only at the sizes `wide` and `extreme wide`, and its words were matched on one package (UNTESTED). Quoted speech is not read, and a clause about the camera is spared: negated camera phrases are not flagged (`dramakit data show profile <profile>/negated_camera_phrases`, UNTESTED).

## Likeness and content risk

SHT-022 warns where a character stands on a reference that the user supplied or that comes from the library, the photo of a look that a shot names included, because a generator may refuse a real person's likeness. It warns once for each character and reference and names the shots, the first three and then a count. A kept plate marked `generated: true` is read as a generated plate and not flagged, unless its `depends_on` chain reaches a real photo (`drama-bible`, `references/likeness-and-cast-design.md`). The flag describes the risk and is shown to the user as it stands. It never suggests rewording a description, changing a reference or any other way round a filter, and no wording is changed to get a likeness through. The filter moves, so every statement about it carries a date (`dramakit data show profile <profile>/likeness_filter`). A kept flag is an open item at the gate.

SHT-035 is the same duty for the rest of the content policy of the generator. It is judged, because a script cannot tell a staged scuffle from graphic violence or a shop sign from a real brand. A shot that shows graphic violence and gore, harm to a minor, sexual content, hate, self-harm, or a real brand, copyrighted character or artwork in frame is flagged to the user before any generation, because a flagged input is refused with `content_policy_violation` and the refusal is not retryable (`dramakit data show profile <profile>/content_filter`, the policy as dated in the row; it moves, so a flag names a risk and never a certainty). The flag names the category, the shot and the choices below, and it goes to the gate as an open item. The writer reads for it while writing the shots, so that the choices stand in the first gate message, and the judge confirms. The user picks a choice, or keeps the shot as written with the risk on record.

| Staging choice                                                             | What the viewer sees instead                          |
| -------------------------------------------------------------------------- | ----------------------------------------------------- |
| the act off screen                                                         | the place, or a witness, while it happens             |
| the aftermath instead of the act                                           | the shot starts after it                              |
| implication through sound or reaction                                      | the ear and a face carry it, and the act is not drawn |
| a generic object in place of a brand or character, with the user's consent | an unmarked can, a plain figure of the same role      |
| a wider size                                                               | the figure is small and no detail reads               |

A staging choice changes what the shot shows and is the user's to pick; the list is the plugin's own craft advice, untested against refusals of the generator. Rewording keeps what is shown and changes only how the text says it. It is never done, and no alias, softer synonym or spelling is made up to pass a filter (the hard rules of `SKILL.md`).

## Self-check

> Source: earlier pipeline of the same author: the camera vocabulary partial of its director agent. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: the field names are the plugin's; the permission to leave the angle empty is dropped (SHT-004); the item on a moving face-reference shot follows the plugin's face-reference rule; the item on content risk is the plugin's own.

- Are `camera.size`, `camera.angle` and `camera.movement` filled on every generated shot, each with a closed word?
- Does the note hold anything that now lies in the fields, such as the angle, or a bare movement term without an amplitude and a result?
- Does every `close-up` on a face state the expression?
- Are there three shots in a row of the same size? They are separated by skipping a step.
- On a shot with several set-ups: is the second of every set-up named, are all three axes declared in every set-up, and does the camera past the cut avoid relying on a face that one start frame anchors?
- Does every travelling movement name both a physical description of the amplitude and a visible result, except on shots with a recognizable face, where there is neither?
- Is there a shot with a recognizable face and a strong movement at once?
- If optics is set, is it set as an effect, not a number?
- Is there exactly one action in every frame, and does it read as a silhouette?
- In scenes with two figures, is it said who is lit more contrastingly?
- Is the row of sizes viewed whole at the level of the scene, not assembled one shot at a time?
- Does any shot show what the content policy restricts, and was the user told before any generation, with the staging choices and no reworded description?
- At every cut, does the size change together with at least one of the remaining axes, or do both axes stay `static` in both shots by design?
