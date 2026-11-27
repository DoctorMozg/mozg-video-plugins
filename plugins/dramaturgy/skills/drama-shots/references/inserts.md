# Inserts

<!-- toc:start -->

## Contents

- An insert covers the picture, not the time
- When an insert earns its place
- Where an insert goes, by kind of piece
- How many, how long
- The floor the brief sets
- Breaking a long master
- The sound of an insert
- A lip-synced insert
- A reaction cut-in
- A face that speaks or sings: the first frame
- Re-cuts
- Interview and B-roll
- What the assembly does, and what stays for the hand
- Self-check

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

## An insert covers the picture, not the time

The piece is the shots that are not inserts, in `order`: the main line. An insert lies over it for a moment and adds no time, so the runtime, the scene lengths, the shot count and the runs of sizes count the main line only. The sound under an insert runs on unless the insert says otherwise.

| Field          | On                             | Says                                                                                                                                                                                                                                                        |
| -------------- | ------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `insert_over`  | an insert                      | the shot it is anchored to, any shot that is not itself an insert                                                                                                                                                                                           |
| `at_s`         | an insert                      | the seconds after the anchor's start where the insert starts; it may run on past the anchor's end, over cuts and scenes, but not past the end of the piece                                                                                                  |
| `insert_sound` | an insert                      | `under` (the default: the sound under it plays and the insert is silent), `add` (its own sound plays beside it), `own` (its own sound replaces the sound under it for its span), `duck` (its own sound plays beside the sound under it while the stems dip) |
| `base_sync`    | an insert that makes a request | the take is generated against the sound its anchor plays at that spot, so lips or a hit stay in time                                                                                                                                                        |
| `first_frame`  | a shot that makes a request    | an asset of kind `first frame` that opens the take; the request goes to image-to-video                                                                                                                                                                      |

```text
s01  generated  speech_lipsync  first_frame f-s01             planned_s 10    the base: a man talks to the camera
s02  generated  insert_over s01  at_s 2.5
                take_s 2  in_s 0.25  out_s 1.75               planned_s 1.5   his hands on the cup, silent
s03  generated  insert_over s01  at_s 5    insert_sound add
                take_s 2  in_s 0.5  out_s 1.5                 planned_s 1     the kettle clicks off
s04  generated  insert_over s01  at_s 7    base_sync  first_frame f-s04
                take_s 2  in_s 0.25  out_s 1.75               planned_s 1.5   his mouth, on his own words
s05  generated                                                planned_s 4     the next shot of the main line
```

The main line is `s01` and `s05`, 14 s. An insert is otherwise a shot like any other: generated, footage, a still or a title; a take with a window; a window of another take (`take_from`); a take synced to the song (`song_sync`) in a music video. `dramakit view <package> shots` lists the main line and then the inserts, each with its anchor and its start on the timeline.

Three rules hold the form, all errors that nothing waives:

- **SHT-054.** The anchor exists and is not an insert, the insert ends inside the piece (one frame of the generator is slack), it joins by a cut, nothing continues from it and it continues from nothing, and an insert nobody hears (`under`, or `base_sync`) carries no line of its own.
- **SHT-055.** A synced insert lies inside its anchor, every window of its take plays where the sound reaches it, the anchor plays a sound to follow, and the insert's request can carry it.
- **SHT-056.** A first frame names an asset of kind `first frame` that names no subject, on a generator whose request takes a first frame, in a shot that does not continue the one before it.

Two more rules hold the count and the place, and 'The floor the brief sets' tells them: SHT-084 (an error: the package holds the inserts `brief.inserts` asks for) and SHT-085 (a warning: an insert starts on a moment the piece marks). Nothing else is checked. Inserts may cross cuts, overlap one another and use a scene other than their anchor's, and how long they last is the director's call.

## When an insert earns its place

> Source: practitioner advice read 2026-10-31, not measurements: Tella on the cutaway (tella.com/definition/cutaway), StudioBinder on the cutaway shot (studiobinder.com/blog/cutaway-shot), Videomaker on motivated edits (videomaker.com/article/c3/13505-motivation), Cursa on B-roll and cutaways (cursa.app/en/page/b-roll-and-cutaways-hiding-edits-and-adding-visual-information). The wording below is the plugin's reading of them, UNTESTED as rules.

An insert is worth a request when it gives the viewer something the base cannot:

- **What the words point at.** The cup he mentions, the letter she reads, the scar.
- **What the speaker does not show.** A reaction of the one who listens, the room beyond the speaker.
- **A detail of the action.** Hands, a lock, a switch: the close shot that makes a move legible.
- **A hidden cut.** An insert across a cut of the main line hides the join between two takes.
- **Time pressed together.** Two inserts over a long explanation make it feel shorter without losing a word.

An insert that only breaks a long take for variety, with nothing new in it, reads as filler. A long take that holds a performance can stay whole: the plain base is the default.

## Where an insert goes, by kind of piece

> Source: practitioner advice as above, plus Wedio on J- and L-cuts (wedio.com/en/learn/j-cut-and-l-cut). The pairing of a kind of piece with a kind of moment is the plugin's own reading, UNTESTED.

Every kind of piece has a moment it can be cut on, and the same three serve every family. An insert starts on one of them, and SHT-085 reads its `at_s` against them.

| The piece                                               | The insert goes                                                       | SHT-085 reads                                                                                                                      |
| ------------------------------------------------------- | --------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| a voice carries it (a talking piece, a voice-over)      | at a sentence or a claim break, or on a prop's name                   | the end of each line of `narration`, the sentence breaks inside it and the words that name a prop, spread over the line by letters |
| a song carries it (a music video)                       | on a hit of the song, `brief.song.hits_s`                             | each hit; a song with no hits has the starts of its sections with music                                                            |
| a chain of causes carries it (a story, a demonstration) | on the key action of a causal beat: the hands, the prop, the reaction | the stretch of every shot with a `key` or `causal_beats`, and the second `event_s` of a sound event                                |

- **A talking piece.** Cut to the cup, the page or the listener's face at the end of a sentence, and back before the next turn of thought. An insert across a break carries the viewer over it. Start the base on the speaker's face and come back to it before the base ends.
- **A music video.** Cut on a hit, a close detail of the hands, the prop or the face of the one who sings: the hits are the bars with the strongest accents (`ffkit beats` of the ffmpeg-render plugin). Without hits the starts of the sections with music stand in, and the cut lands on the downbeat of that bar when the tempo is known (`references/cutting-and-takes.md`, 'Cutting on the bar').
- **A narrated master.** A voice-over over a single long shot is the case a plain base fails: the voice names the scissors, the key, the screen, and the picture stays on the wide view. Plan the master, then one to three inserts over it, each starting where the line says the word that names a prop of the package (`props[].name`, matched as a whole word, with or without its article, else by its last word). The check reads the same words: SHT-084 names, for a scene with no insert, the first three props its lines name and the shot and second of each, and SHT-085 counts such a word as a moment to cut on. Write the insert as the close view of the thing named, silent under the voice (`under`), 1 to 2 s; a line that names no prop and no break needs no insert for the sake of one.
- **A story piece.** Cut to the close detail that makes the key action legible: the hand on the lock, the prop that changes owner, the face that takes it in. The shot that carries the action stays on the main line.
- **A detail that would be a 1 s cut of the main line is an insert instead** when its anchor allows: a main-line shot of about a second breaks the hold of its scene (TIM-018) and the run of sizes, and a shot that long is a flash. The same close shot as an insert over a longer base adds no time, keeps the scene whole and still counts as the close view of its scene (SHT-086). Keep it on the main line only when the story needs the time it takes, or when no shot under it is long enough to anchor it.
- **Across a cut.** An insert that starts on one shot of the main line and ends on the next hides the join (`at_s` near the anchor's end, `planned_s` past it).
- **Give each insert an `order` after its anchor.** The order of two overlapping inserts decides which lies on top, and a synced insert's request waits for its anchor's.

## How many, how long

> Source: practitioner advice as above, plus PlayPlay on B-roll length (help.playplay.com/hc/en-us/articles/16166133204369). The numbers are advice for talking-head video, UNTESTED for generated pieces.

- **About three of 1.5 to 2 s each over a base of 10 to 15 s** is the advice for talking-head video. Shorter than about 1 s reads as a flash; longer than about 3 s and the viewer forgets who is speaking.
- **The take of an insert is longer than the insert.** A take is a whole number of seconds inside the clip window (SHT-001, `dramakit data show profile <profile>/clip_window`), so a generated insert of 1 or 1.5 s is always a window of a take, and a window that skips the first moments also skips the settling of the generator (`take_s`, `in_s`, `out_s`, `references/cutting-and-takes.md`). On `h3-max@1` the `fal-h3` guide (fal-media) calls a take under 5 s UNTESTED.

## The floor the brief sets

`brief.inserts` is the answer to the inserts question of `drama-brief` ('The inserts question'), asked of every family, and the package holds at least what it asks. The numbers are the family row `inserts` (`dramakit data show family inserts`), the same for every family and UNTESTED, read from the advice above and not measured on a generated piece.

| `brief.inserts` | The package holds at least                                                 |
| --------------- | -------------------------------------------------------------------------- |
| `none`          | nothing; the main line carries the piece, and SHT-084 asks nothing         |
| `key_moments`   | one insert over each scene whose main line plays 6 s or more (the default) |
| `dense`         | one insert for every 5 s of the main line, rounded down                    |

SHT-084 is an error, so the export stops until the floor is met. The ways out: add the missing insert, ask for fewer by changing `inserts` in the brief (`drama-brief`), or waive the finding with a reason the user gives, such as a recap whose rules allow only the clips it was given. SHT-085 is a warning: an insert that starts further than half a second from every break of the voice, hit of the song or key action reads as filler, and a reason on record keeps it.

```text
brief.inserts  error    SHT-084  The main line plays 20 s and holds 2 inserts; the brief asks for dense inserts, 4 here, one for every 5 s.
shots[3].at_s  warning  SHT-085  Insert 'i1' starts at 5.5 s, on no break of the voice, hit of the song or key action.
```

## Breaking a long master

A master that plays past `max_uncut_s` of the family table (`dramakit data show family max_uncut_s`) with no cut is an error of TIM-020, and an insert is the cheapest way out: it adds no time and cuts the picture in and out. Every insert gives two cuts, so a master of 6 s needs one, a master of 12 s two or three.

- **Place it so that each side keeps the limit.** A master of 6 s with an insert from 2 s to 3.5 s plays 2, 1.5 and 2.5 s. An insert from 0.5 s to 2 s leaves 4 s at the end, which still passes; one from 4.5 s to 6 s leaves 4.5 s at the front, which does not.
- **Keep the anchors.** The cut still starts on a break of the voice, a word of it that names a prop, a hit of the song or a key action (SHT-085); move the insert along the anchors of the master before a second one is added.
- **Shots joined `continuous` count together.** An insert over the join breaks both; where the stretch is longer than two limits, it takes more than one.
- **An insert is a stretch too.** One that plays longer than the limit is flagged on its own, so keep it short (about 1.5 to 2 s, see 'How many, how long').
- **Footage plays the same.** A long take of a clip is broken by an insert of a cutaway clip or a still, or split into two stretches of the clip.
- **Both rules count.** SHT-084 asks the number of inserts the brief names, TIM-020 asks the cuts the length needs; a brief with `inserts: none` still gets the second.

## The sound of an insert

| `insert_sound` | What plays                                                                             | A case                                                                                  |
| -------------- | -------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------- |
| `under`        | the sound under the insert; the insert is silent                                       | the cutaway to the cup while he goes on talking: the most common choice and the default |
| `add`          | the sound under it and the insert's own sound beside it                                | the kettle clicking off under his words, a door on the other side of the room           |
| `own`          | the insert's own sound in place of the sound under it, for its span, the stems dipped  | a cut to the street: traffic swallows the room for a moment, then his voice comes back  |
| `duck`         | the sound under it and the insert's own sound beside it, the stems dipped for its span | a phone rings over his words and the music drops away for it                            |

An insert with `under` sound carries no speech line of its own: nobody would hear it. Under `own` and `duck` each stem with a `duck_priority` dips for the insert's span: the music and effect cues of `drama-audio`, and every voice-over stem, which the export numbers one above the cues. The sound of the pictures on A1 carries no number and is never lowered: under `duck` it plays on beside the insert's sound, and a lip-sync voice, which is the sound of its clip, plays on with it. A line spoken in an insert goes with `add`, `own` or `duck`, and the insert is then a speech shot like any other, held to the same rules of speech and window (`references/continuity-and-speech.md`).

## A lip-synced insert

An insert that shows lips, a hand on a beat or a hit that must land with the sound under it is generated against that sound (`base_sync`). The take starts on the timeline at the insert's start less its `in_s`, and its request names the anchor's sound from that second for the length of the take; `falkit media prepare` cuts it before the call. The first source that fits is used:

| The anchor                                             | The insert's request gets                                                        |
| ------------------------------------------------------ | -------------------------------------------------------------------------------- |
| follows the song (a music video)                       | nothing: SHT-055 refuses, and the insert takes `song_sync` instead               |
| speaks a line that its generator takes as target audio | the part of that voice under the take (`@part:` of the voice request, fal-media) |
| made its own sound (a generator that voices its clip)  | the part of the anchor's clip under the take (`@part:` of the anchor's request)  |
| is footage                                             | the part of the clip file under the take (`@slice:`)                             |
| plays no sound                                         | nothing: SHT-055 refuses                                                         |

- **Inside its anchor.** The take follows the anchor's sound, which ends with the anchor, so the whole take lies inside it, give or take one frame of the generator.
- **A generator that takes target audio, long enough.** The insert's endpoint must have a target-audio field, which `seedance-2.5@1` has on none of its endpoints, and the take must last at least `dramakit data show profile h3-max/target_audio_min_s` (2 s): an insert of 1.5 s on H3 is a window of a take of 2 s or more.
- **The anchor's own sound comes first.** When the anchor made its own sound, the insert waits for the anchor's clip, and a new take of the anchor means a new part and a new take of the insert (`falkit plan status` names it).
- **The face comes from a frame.** A request with target audio sends no plates, so the mouth of the example holds its face only through its first frame: a frame drawn from the character's plate, close on the mouth.
- **How well a mouth follows a part cut from another clip is UNTESTED.** The first synced insert of a piece goes alone as a probe.

## A reaction cut-in

Over a master where one character speaks a lip-synced line, a cut-in of a listener who hears it breaks the stretch and shows what the words do. Give the insert `characters` of the listener alone, `insert_sound` `under` (the master's sound plays and the insert is silent) and an `at_s` on the line's words.

- **Keep the lips at the edges.** The cut-in starts after the first word of the line ends and ends before the last word starts, so the viewer sees the speech begin and finish on the speaker's mouth. SHT-088 spreads the words over the line by letters and flags a listener's insert that overlaps either edge word. A cut-in that shows the speaker is not a reaction, and a voice-over has no lips to keep.
- **It is a cut like any other.** Its start and its end each end a stretch for TIM-020, so a reaction in the middle of a long master leaves two shorter stretches, each of which still has to fit the limit.
- **`falkit plan cutins` proposes them** from the voice lines of the package and the characters of the master's shot; a take that shows only the speaker gets none.

## A face that speaks or sings: the first frame

`h3-max@1` takes a voice or a song only as target audio, on its text-to-video and image-to-video endpoints, and its reference endpoint, the one that takes plates, has no target audio. A first frame joins the two: the plates go into one image, and that image opens the take.

- **The frame asset.** Kind `first frame`, `depends_on` the plates of the subjects in the shot (the character, the location), `brief` the frame as the take should open: framing, pose, light. The plan draws it as an edit of those plates with the image profile; at a medium close-up or closer it sends the pictures of the people ahead of the place plate, whatever order `depends_on` lists them in (UNTESTED on fal). Its prompt tells the image model to compose the plates into that moment and lets the brief change a pose or a state of what they show (UNTESTED). A frame the user supplies is `source: user` with a `file`. A frame names no `subject_id`: it is a moment, not a plate of anyone, and the checks of plates would count it as one (SHT-056). The brief follows the checks of any brief, written by hand (`drama-bible`, `references/assets-and-plates.md`, 'A brief the picture can satisfy'): a size the record can keep, what holds what stands, one camera point, light from the place, and who a mirror or a glass shows.
- **The shot.** `first_frame` names the asset. The request goes to the image-to-video endpoint with the frame and, when the shot sings or speaks, the song slice or the voice line as target audio. It sends no other reference: the frame holds them. Neither shipped generator takes an aspect ratio on image-to-video, so the canvas follows the frame, and the frame is drawn at the piece's aspect ratio.
- **Speech this way.** On `h3-max@1` a lip-sync shot that opens on a first frame, or that sends no plate at all, carries its voice line as target audio, so SHT-014 lets it through; one with a plate goes to the reference endpoint and SHT-014 stops it. One sung probe saw lips follow a song this way; speech is UNTESTED. On `seedance-2.5@1` a lip-sync voice is a reference, which a request on a first frame does not send, so SHT-056 refuses a lip-sync shot on a frame there.
- **A frame opens one moment.** A take that opens on a drawn frame cannot also continue from the shot before it (SHT-056). Several shots may name the same frame; whether a frame opens two different takes well is UNTESTED.
- **A last frame ends the take.** A shot may also end on a picture (`last_frame`, SHT-062), an insert included; the forms and the lips at rest are in `references/cutting-and-takes.md`, 'A take that ends on a picture'.
- **The frame is the only source of the face.** A take on a frame sends no reference, so a character who has plates keeps the face of the frame or loses it. Stage the frame for the face: the character's face toward the camera or three-quarter to it, the eyes just past the lens unless the shot addresses the viewer (`eyes: lens`), framed no wider than medium, the lips closed at the start of a take that sings or speaks. Five warnings read this, none an error, and a reason on record keeps a shot: SHT-058 (the character faces away, or turns to profile or back, unless the shot sings or speaks at `wide` or `extreme wide`, where the figure carries who performs: from behind, in profile or in silhouette, UNTESTED), SHT-059 (the frame is `wide` or `extreme wide`), SHT-060 (a synced or lip-sync `start_state`, the `brief` of its first frame or the `brief` of its last frame, whichever asset that is, that says the mouth is open: the phrases are the row `faces` of `dramakit data show family faces`), SHT-061 (of three or more synced or lip-sync shots, more than half share one size, facing and turn, or all share one camera angle) and SHT-065 (the `brief` of the frame is framed below the face, 'from the knees down', while the staging leaves the face in the picture).
- **Where the evidence stops.** The first frames of one music video were judged by a reviewer on 2026-11-01: 5 of 9, drawn in profile or under hard light, were rejected as unlike the performer, and 3 of 3 drawn again front or three-quarter with the lips closed were passed. The take that opened on a profile invented the face. One film and no rate: that an open mouth costs the face, that three-quarter holds as well as front, and that variety among performance shots helps are all UNTESTED.
- **Turn.** `staging.subjects[].turn` is optional: `front`, `three_quarter`, `profile` or `back`. Without it `facing` implies it (`camera` is front, `left` and `right` three-quarter, `away` back), so write it only for a profile, which the facing cannot say. The loader refuses a `front` that faces `away` and a `back` that faces `camera`. The exporter sends the face view that matches (`drama-package`, 'The face of a first frame and of a take').
- **A face that is not in the frame.** A frame that cuts the face off or leaves it in shadow on purpose says so with `staging.subjects[].face` (`out_of_frame` or `hidden`), and its brief does not ask for the face. The exporter then adds no framing and no light on that face and sends no view of it, and SHT-058 to SHT-061 and SHT-065 leave the subject be. A brief framed below the face without the ruling is what SHT-065 warns of. A frame for a face that speaks or sings never carries the ruling: the face is the point of it. Whether the models hold a face out of the picture when the prompt no longer asks for it is UNTESTED.
- **A character seen in glass.** `staging.subjects[].seen_in` is optional text naming the mirror, glass or screen in which the picture shows that character on purpose, such as `the bathroom mirror`. The exporter writes it to `shows.people[].seen_in` of the frame and of the take, and the physical judge then asks one question about that character in front of the glass, so a figure standing inside the pane reads as a fault and the reflection of the named character does not. Write it together with `premise: [reflection]`; `seen_in` on a prop is not read.

```text
shots[0].camera.angle  warning  SHT-061  All 3 shots in which a face performs ('s01', 's02', 's03') are shot from one camera angle, 'eye level'.
shots[0].camera.size   warning  SHT-061  2 of the 3 shots in which a face performs ('s01', 's03') share the size 'medium close-up' and the same facing and turn (facing camera, front).
shots[1].camera.size   warning  SHT-059  Shot 's02' opens on a first frame at the size 'wide' with the face of 'The fisherman' in it, and its take sends no reference, so the face is a small part of the only picture that carries it.
shots[1].start_state   warning  SHT-060  Shot 's02' is lip-synced and opens on a first frame whose start state says 'lips parted'; an open mouth changes the face in the only picture that carries it.
```

These lines are the output of `dramakit check <package> --stage shots` on the harbour example staged to fail, run on 2026-11-05. Shot 's02' is lip-synced, `wide` and in profile, so SHT-058 lets it pass and SHT-059 still warns of the half face at that size; framed medium or closer, the same profile is flagged at `turn` as 'in profile, so the lens sees half of the face'. SHT-059 and SHT-060 skip a character who faces away, which SHT-058 names unless the shot performs wide, and SHT-061 skips a package with fewer than three performance shots.

## Re-cuts

A re-cut that merges shots moves every line hosted on a later shot to the start of the merged shot, and lines of one shot play one after the other, so the anchors SHT-085 reads for the voice move with them. Keep a cut at each line that does not follow the line before it, or move the line to a shot of its own. TIM-018 measures the longest stretch of a shot with no placed insert over it, so an insert that cuts a long merged shot clears its warning. Dropping inserts to get rid of a finding is a lower `brief.inserts`, which is a brief revision; SHT-084 judges the count as designed on a re-cut too.

## Interview and B-roll

In footage and mixed mode the classic pattern is the same model: the interview clip is the main line, the B-roll clips are inserts over it with `under` sound, so the voice runs on under them. An insert from the same clip as its anchor is allowed. A B-roll clip with a sound worth keeping (a crowd, a machine) is `add`. A generated insert synced to a footage anchor gets the clip's sound as a slice (the table above).

## What the assembly does, and what stays for the hand

`dvr-conform` (davinci-resolve) places the main line on V1 with its sound on A1, as before. Each insert goes picture only on the lowest free video track from V2 up, a later insert above an earlier one it overlaps. `add` and `duck` put the insert's sound on an audio track of its own after the stems; `own` cuts A1 under the insert and puts the insert's sound in the gap, and the pieces of A1 on either side keep their place in the source, so the lips of the base stay in time. `own` and `duck` lower the stems that carry a `duck_priority` for the insert's span: Resolve's scripting API has no ducking, so `dvr-prepare` bakes a copy of each such stem 8 dB down in those windows, and the conform plays the copy only where its dips match the plan, else the plain stem with a warning. That dip on a real film is UNTESTED. A missing insert is left out and the main line shows through. Placing a picture alone on V2 over a filled V1, and the sound alone of a video clip on A1, have not been measured in a live Resolve (UNTESTED; `dvr-conform` lists them).

What stays for the hand in Resolve: the gain of an `add` or `duck` sound against the voice, a short fade at the edges of an `own` gap, and any J- or L-cut that lets the insert's sound start before its picture.

## Self-check

- [ ] Every insert gives the viewer something the base does not (a detail, a reaction, a hidden cut, time pressed).
- [ ] The package holds the inserts `brief.inserts` asks for (SHT-084), and each starts on a break of the voice, a hit of the song or a key action (SHT-085).
- [ ] A close detail that would be a 1 s cut of the main line is an insert over a longer shot, where its anchor allows.
- [ ] Inserts leave the speaker anchored at the start and end of the base.
- [ ] Every generated insert that is not a whole number of seconds inside the clip window is a window of a take, and each insert's `order` comes after its anchor's.
- [ ] Every speech line in an insert has `add`, `own` or `duck` sound.
- [ ] A listener's cut-in over a lip-synced line starts after its first word and ends before its last (SHT-088).
- [ ] A lip-synced insert has `base_sync`, lies inside its anchor, goes to a generator that takes target audio, and opens on a first frame that holds the face.
- [ ] Every frame asset has kind `first frame` or `last frame` and no `subject_id`, and a first frame has `depends_on` its plates.
- [ ] `dramakit check <package> --stage shots --strict` shows no SHT-054, SHT-055, SHT-056, SHT-062 or SHT-084 finding, and no SHT-058 to SHT-061, SHT-065 or SHT-085 warning that has no reason on record.
