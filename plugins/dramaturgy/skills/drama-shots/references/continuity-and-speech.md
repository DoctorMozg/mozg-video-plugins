# Continuity and speech

<!-- toc:start -->

## Contents

- Staging and the camera side
- Tracked states
- Start and end states
- Continuous shots
- Looks
- Recurring objects and relative size
- A hand holds one thing
- Reading the ledger
- Which shot carries a line
- The speech-room table
- Lip-sync shots
- Voice-over shots

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

## Staging and the camera side

No generator holds the axis between two separate generations, so every prompt restates the positions, the facing and the camera side (`dramakit rules show SHT-026`; its evidence is desk research of 2026-10-18 on camera language, an agent report not checked again). The staging record is where this skill does it:

- `camera_side` is `a` or `b`: the side of the scene's line of action the camera stands on. The two sides are named once per scene (the side of the first shot is `a`) and kept for all its shots.
- `subjects` lists each character and prop in the frame with `screen` (`left`, `center`, `right`) and `facing` (`left`, `right`, `camera`, `away`). Left and right are on the screen, not the subject's own sides.
- `reason` is the cause the audience can see for a deliberate flip of the side or of the screen direction at a cut ("The boat swings round the pier end, so the camera now watches it from the open-water side." in the contract example `harbour-morning`).

What SHT-026 reads, at a cut inside a scene: a change of `camera_side`, two subjects that swap their left-right order, and a facing that flips from `left` to `right` or back (run of 2026-10-29: "'baker' faces right in 's04' and left in 's05'"). It reads nothing about a subject staged in only one of the two shots, and a turn between `camera` and `left` is not a flip for it; that is for the judge, with eyelines (SHT-027). SHT-026 is skipped while no shot has staging (the skipped line says so, `no shot of the package carries staging`), and a shot without a record is left out of the comparison (the first line of the ledger counts the staged ones), so every generated shot with a person in it gets a staging record. `subjects: []` is a statement that the frame is empty.

A flip is allowed with a reason, and the better fix is usually the cheaper one: stage the next shot as the last was staged. A reason is for a flip the story needs, not for one that the writer drifted into.

## Tracked states

A tracked state is a thing that only goes one way, such as health, integrity, condition or distance travelled. `tracked` lists, for each shot in which it is visible, the level that the shot shows: an integer, `0` untouched, rising from one shot to the next in play order. The same `id` and `state` are compared within their scope (SHT-025, an error that nothing waives): across the whole piece, or within one scene for a state of scope `scene`.

- Track what a viewer would notice if it jumped back: a wound, a stain, a crack, a fire, a pile of snow. Do not track what goes both ways (a door that opens and closes): it has no level.
- The first appearance sets the base. A thing that never changes in the piece is not tracked.
- A shot in which the level changes is given the level it ends on, so that the next shot, which starts there, reads the same number, and `end_state` says that level in a picture.
- A level cannot fall for the story's sake either. A prop that is "reset" within its scope is another state, or another prop, with its own id.
- `scope` says how far a level holds: `film` across the piece, `scene` within one scene, after which it may start again (mud washed off between two days). Left out, the name of the state decides: a wound, an injury or damage holds for the film; a position, a mood, something held, wet or dirty, open or closed, lit, empty or full holds for its scene; any other name holds for the film, as every level did before contract 0.10.0. Where a name is both (`wet wound`), the film wins. At a scene change the scope of the later entry decides. A continuous joint into a new scene still keeps the level whatever the scope, since SHT-024 compares the pair as one take.

The night bakery tracks the `condition` of the peel: `0` grey with dust, `1` the dust shaken off, `2` white with flour. In the first draft the last shot reset it to `0`, and SHT-025 said: "The 'condition' of 'peel' falls from level 1 in 's05' to level 0 in 's06', and a tracked state never falls."

## Start and end states

Both are pictures. The ledger prints them one under the other, shot after shot, and the writer reads the end of each shot against the start of the next. The check compares them only for a continuous pair and only for one defect, the same words in the same order with a negation on one side ("the door is open" and "the door is not open").

## Continuous shots

A shot with `transition: continuous` carries on the shot named in `continuity_from` (the previous shot in play order, when the field is empty, for the checks; the export needs the field). It starts from where that shot ended, so the pair is compared as one take (SHT-024, an error that nothing waives):

- the camera side is the same;
- every subject staged in both has the same `screen` and the same `facing`;
- every tracked state present in both has the same level, not a higher one;
- the `end_state` of the earlier and the `start_state` of the later do not differ by a negation.

The fix printed with every such finding is the honest one: stage the later shot as the earlier is, or change the transition to a cut. A subject who turns or crosses the frame between the two shots is a cut, not a continuation, and so is a character who changes clothes between them (SHT-041, 'Looks' below). Use `continuous` for one take that exceeds the window, or that a cut would spoil; everything else is a `cut`, because a continuation costs a video input and ties the shot to its predecessor (`references/timing-and-beats.md`, 'Chains of continuous shots').

The later clip starts from the last seconds of the earlier one (the row `continuation_tail_s`), and its prompt says to continue after the final moment of that clip and not to replay, restart or loop it. Two duties follow, and no scripted rule reads either:

- The later shot does not replay the action the earlier one finished. Its `start_state` says what has finished and what stays fixed, and its `action` is the first new action, which is also how the vendor's guide words a continuation (`dramakit data show profile seedance-2.5/prompt_parts`).
- A shot that another continues ends with its subject in frame, lit and readable, because its last frames are what the next clip starts from. A last frame with the subject out of the frame, in deep shadow or hidden gives the next clip nothing to carry on from (plain reasoning, UNTESTED).

Neither is measured by the check (`references/checks.md`, 'What passes silently'), so each continuous pair is read for both by hand.

The seam of a continuous pair is five things, worded the same way in the `end_state` of the earlier shot and in the `start_state` of the later one:

- **Pose.** How each subject stands, sits or holds itself at the cut, and what its hands carry ("the fisherman stands beside the boat with the coiled rope in his hand").
- **Heading.** The way each subject and the camera are facing or moving at the cut, and a motion that goes on across it ("the boat drifts left at walking pace"). The `facing` of the staging holds the first part.
- **Object positions.** Where each prop and subject stands in the frame and how far from the others ("the boat is a body length from the pier, on the right"). The `screen` of the staging holds the side.
- **Background.** What lies behind the subjects: the set, who else is in view, the weather.
- **Light.** Where it comes from, its colour and the time of day, as the location names them (`time_of_day` and `lighting` of `locations[]`).

The tail of the earlier clip carries all five into the later one as pictures, so a start state that words one of them otherwise puts two pictures into one request (plain reasoning, UNTESTED). A change of any of the five between the two clips is a cut, unless the `action` of the later shot shows it happen. SHT-024 compares the camera side, the `screen` and `facing` of the subjects staged in both, the tracked levels and a negation between the two states; the rest of the five is read by hand with the two duties above.

```text
Before: s02 end_state    "the rope is coiled and he turns toward the boat"
        s03 start_state  "he sits in the stern with an oar in his hand under a bright noon sun"
After:  s03 start_state  "the fisherman stands beside the boat with the coiled rope in his hand, in the low sun"
```

## Looks

A look is a change of clothes that a beat shows. `drama-bible` declares it in `characters[].looks` and draws a plate of its own for it (`<plugin>/skills/drama-bible/references/cast-and-names.md`, 'Looks'). This skill names it in `looks` of each shot that wears it: a list of look ids, at most one for each character the shot places. A character with none named wears the anchors, so a look is named in every shot where it is worn and not only in the first, and CHR-022 flags a look that no shot names. A change of clothes that the beats show and the bible does not declare goes back to `drama-bible` as a `G4 open:` line, and a stain, a tear or a wet coat is a state, worded in `start_state` and `end_state` (`drama-bible`, 'The state test').

- **Clothes change on a cut and never inside one clip (SHT-039, judged).** A shot names the looks in force for the whole clip, so a change of clothes has no place inside it. A shot whose action is the change, such as "he pulls on the white coat", becomes two shots, one in the old clothes and one in the new, each naming its own look or none, and the beat that shows the change needs both. No script reads the words of an action for this (`references/checks.md`, 'What passes silently'), and whether a generator keeps the clothes through a change inside one clip is untested; a probe is queued.
- **A look belongs to a character of the shot (SHT-040, an error that nothing waives).** Every look a shot names is worn by a character in its `characters`, and a character wears at most one look in a shot. The fix printed for the first is to place the character or take the look out, and for the second to keep one look and cut to a second shot for the other. An id that no character lists is SHT-030.
- **A change that stays is a state or a look from that shot on (SHT-094, a warning).** A shot whose `action` cuts, removes, puts on, tears, burns, soaks or breaks something worn (a hat sliced across the crown) changes the character for every later shot. A later shot that still names the old look, or none, is sent the old plate and shows the change undone. In a film of its own the changed character is a look of its own with a plate edited from the old one (`drama-bible`), named in the `looks` of the shots after the change; the shot itself keeps the old look as its start. In an episode of a series the change is an entry of `series_delta.states_started` with `at` set to the shot, which `drama-bible` plans a plate for. The rule reads English words and a look or state at the shot or its scene silences it; the word lists are UNTESTED.
- **A continuation keeps its looks (SHT-041, a warning).** The later clip starts from the last seconds of the earlier one, where the clothes are already on, so each character who stands in both shots wears the same look in both, or the anchor outfit in both. The fix is the same look in the two shots or a cut; a character who stands in only one of them is not compared.
- **The shot text agrees with the look (SHT-049, a warning).** The look carries the clothes into the prompt, so an `action` or a state that names other clothes puts two outfits into one prompt. A garment named in the shot text is a garment of the look. The script reads one case: a garment of the anchor outfit that the look does not keep, worded in the `action`, the `start_state` or the `end_state` as the outfit writes it, is flagged at that field. A garment worded another way, a garment of another look and a change of clothes inside the clip are not read, so the writer reads the shot text against the look and the judge of SHT-039 reads for the change (`references/checks.md`, 'What passes silently'). If the old clothes are really in the frame, as an object or on someone else, the warning is waived with that reason.

```text
Before: s05  looks fisherman-town  "He takes off the oilskin coat and pulls on the dark suit."   SHT-039 (judged)
After:  s05  no look               "He lifts the dark suit off its peg and holds it up."           cut
        s06  looks fisherman-town  "He fastens the top button and looks at the door."
```

```text
Before: s02  looks fisherman-town  "A fisherman in a yellow oilskin coat coils a wet rope on the pier."   SHT-049
After:  s02  looks fisherman-town  "A fisherman in a dark suit coils a wet rope on the pier."
```

## Recurring objects and relative size

The reference pictures of a shot are made apart, so two defects are invisible to every script and are left to the judge (`references/judgement.md`).

- **A recurring object is a prop (SHT-036).** An object that is seen in two or more shots and must look the same each time, such as a boat, a letter or a cup, is declared a prop and listed in `props` of every shot that shows it. The export picks the reference images of a shot by the subject each asset shows, so an object that is not a prop has no plate and no spec to keep it alike across the shots. The props belong to `drama-bible`: an object found while the shots are written goes back there as a `G4 open:` line, and the shots list its id once it exists. An object seen once needs no record.
- **Relative size is said (SHT-037).** Plates carry no common scale, so a frame with a child beside an adult, a person beside a ship or a mouse beside a chair can come out with both at one size. When a frame holds subjects of very different sizes, the text says how they compare: through the `build` anchor of each character, which `drama-bible` measures against a person or an object the piece shows and the export repeats in the description of the character in every shot that lists them, or against a named object of known size in the same frame, such as "the girl's head reaches the fisherman's belt" in the `start_state`. Whether a stated ratio holds in the clip is unmeasured (UNTESTED).

## A hand holds one thing

A hand that holds one thing and then takes another may come out of a take as a third hand, a dropped prop or the prop drawn twice; that is the plugin's reading, UNTESTED. SHT-070 reads the `action` and the `start_state` of each generated shot:

- **Free the hand first.** When the start or the words before the take have a hand holding something, the `action` sets it down before the take ("sets the cup down and picks up the letter") or names the hand that is free ("takes the letter in her free hand").
- **A prop held is not taken again.** A lantern in his hand at the start is lifted, swung or passed, never picked up.
- **One copy of each prop.** A prop the shot lists is asked for once, never as "another cup" or "a second lantern"; a second copy is a prop of its own, with its own plate (SHT-036).

`dramakit data show family actions.take_verbs` prints the take verbs; the words for holding, for a freed hand and for a second copy are the plugin's own and UNTESTED as lists, so a hand said in other words is missed.

## Reading the ledger

`dramakit ledger <package>` prints the shots in play order with the scene, the camera side, the transition, who stands where, the tracked levels and both states, and marks every flip. It exits 0 even with a flip, because `check` is the judge. The line to read first is the second half of the first line, `N flips (M without a reason)`. Two of the outputs of 2026-10-29, the final plan and the first draft of the worked example:

```text
night-bakery: 6 shots in play order, 6 staged, 0 flips (0 without a reason)
night-bakery: 6 shots in play order, 6 staged, 5 flips (5 without a reason)
```

An explained flip prints `! axis flip` with a `reason` line (the contract example `harbour-morning`); an unexplained one prints `! order flip without a reason` and the objects that swapped. `dramakit ledger <package> --json` prints the same for a script to read.

## Which shot carries a line

The seconds of a line, the shot that carries it and the split of the script into clips belong to this skill (`drama-script` says so in its hand-off), and the line itself, its delivery and its record belong to `drama-audio`. The two meet in the field `speech_ref` and in one table. The join is made in three places:

- on a lip-sync shot, `speech_ref` names the id that its line will carry, after the speaker, numbered when the speaker has several lip-sync lines (`line_baker`; `line_nell_1` and `line_nell_2`); a voice-over shot names none, and `drama-audio` links that line by its own `shot_id`. The narration is written after the shots, so the id points at a record that does not exist yet and `drama-audio` gives the line that id. SHT-032 reads that a lip-sync shot names a line, that no other shot does and that no line is named twice. It does not read whether the line exists: `line_missing` passed `--stage shots` and `--stage audio` (exit 0) and `dramakit package export`, and only PKG-002 refused it in the full check ("Shot 's06' plays the narration line 'line_missing', which the package does not have."). Once the lines are written, SHT-042 reads that the named line sits in the shot with `delivery_mode` `lip_sync`, and refuses the id of a voice-over line or of a line of another shot;
- the speech-room table (`dramakit view <package> shots`, shown in chat), one row per spoken line, names the shot that is meant to carry it and the room it has;
- the shot makes the room: a window long enough, one voiced segment per shot (SND-001, owner `drama-audio`), the speaker in `characters` and in the frame for a lip-sync line (SND-002).

`drama-audio` writes the narration record with its own `shot_id` and, for a lip-sync line, the id that `speech_ref` names, and the slot ratio of the record is judged there (TIM-007).

## The speech-room table

`dramakit view <package> shots` prints one row per spoken line of `script.fountain`, dialogue and voice-over alike, in the order of the script. Its columns:

| Column                     | How it is made                                                                                                                |
| -------------------------- | ----------------------------------------------------------------------------------------------------------------------------- |
| ref, line                  | the id the line will carry, and its first words as the script has them                                                        |
| words                      | counted from the line                                                                                                         |
| seconds, pooled / slow end | words divided by the rate `tempo.eleven_v3` (`dramakit rates show tempo.eleven_v3`), and by the slowest rate of its band      |
| shot, window               | the shot that carries it, and its `planned_s`: a lip-sync line by its `speech_ref`, a voice-over line by the narration record |
| ratio, pooled / slow end   | seconds divided by the window; one or less fits (TIM-007 reads the same ratio)                                                |
| lip-sync room              | for a lip-sync line: the words against the budget of the clip, and the seconds against `audio_min_s` (`fits` or `UNDER`)      |

Before `drama-audio` writes the narration, the shot cell of a voice-over line reads `none yet` and its ratio cell is empty. The writer then names the shot meant to carry the line, takes its `planned_s` as the window and divides the seconds by it, and the table in chat shows those two cells filled in; the run state keeps the line as `Speech room:` (`references/gate-and-files.md`, 'Run state').

The estimate is a pooled rate with an error: the row's own note says that estimating a line as its words over the pooled rate errs by about a quarter of the measured time on average and by more for lines of a few words, so a ratio near one is a risk, and the slow end of the band is written beside the pooled figure. The rates and the rows are read, never recalled: `dramakit rates show tempo.eleven_v3`, `dramakit rates show lipsync.words_per_15s`, `dramakit data show profile <profile>/audio_min_s`.

A row that does not fit is solved in the shots first (a longer window, a different shot), and only then sent back: a line that cannot fit any window goes to `drama-script` with the limit and the shot, and the text is never cut here.

## Lip-sync shots

A lip-sync shot is a shot with `audio_content: speech_lipsync`. What it needs, each with the rule or the row that says so:

- A generator that speaks: the row `speech_audio` of the profile is true, or the request of the shot takes the voice as target audio (SHT-014, an error that nothing waives). On `h3-max@1` the voice goes as target audio, so the shot opens on a first frame or sends no plate (`references/inserts.md`, 'A face that speaks or sings'); speech this way is UNTESTED, and a shot that must send a plate becomes a voice-over (the next section) or the brief is revised to `seedance-2.5@1`. TIM-006, TIM-016 and DLG-008 are measured on Seedance 2.5 and are skipped on another generator, and the `skipped` lines say so.
- The speaker is in the frame and in `characters` (SND-002; the export names the speaker in the audio sentence). A speaker staged `facing: away` shows no mouth for a voice to move, so the speaker faces the camera or turns to the side (plain reasoning, UNTESTED).
- The window is longer than the voice: the voice of a lip-sync shot fits inside the shot and under the cap `lipsync_cap_s` (TIM-006), and the words fit the budget of the clip (DLG-008, `lipsync.words_per_15s`, scaled by the length of the clip). Both run at the audio stage, when the narration exists.
- The voice file is at least `audio_min_s` long, because the endpoint takes no shorter file as an audio reference. TIM-016 flags a shorter line as soon as the narration exists, by its measured length once the voice is made, at `check --stage audio` or earlier when the package already holds its lines: "The lip-sync line 'line_baker' runs about 1.2 s, under the 1.8 s that seedance-2.5 takes of a voice." (run of 2026-10-30). The export refuses the same line, and `check --group package`, a run without TIM-016, names it as PKG-006. A line that is too short is lengthened in the script or delivered as voice-over, which is for `drama-script` and `drama-audio`; the speech-room table names it early, as `UNDER`.
- A picture or a video goes out beside the voice. The fal guide of 2026-08-18 asks for at least one image or video reference with any audio, and the later endpoint pages do not say so (`audio_needs_reference`), so a lip-sync shot that sends its voice alone is a warning and not a stop. SHT-038 reads: "Shot 's02' is a lip-sync shot that sends its voice with no picture or video beside it; the guide of seedance-2.5@1 asks for one and later vendor pages no longer say so." (run of 2026-10-29). Any asset that shows a subject of the shot or a look it names meets the check, a location plate included, and so does a continuation of a generated shot; the plate of the speaker is the one worth sending. The fix is to list the speaker in `characters` of the shot and give the speaker an asset, or to continue the shot from a generated one. If the voice renders well alone, the warning is waived with a reason (`references/checks.md`, 'Waivers').
- The mouth must read. The size is the writer's choice, and a brief that rules out close faces puts the lips small at a medium shot: write that in `risks`, and do not move the size against the brief.
- A moving camera on a lip-sync shot is a moving camera on a face reference: a plain note (`references/camera-language.md`).

That an uploaded voice drives the lips is a working rule of the earlier pipeline of the same author, and no vendor page and no run shows it on the fal endpoint (`dramakit data show profile seedance-2.5/audio_reference_lipsync`, UNTESTED). Whether the generator takes a voice with no picture is untested as well, and a probe is queued; until a clip settles it, SHT-038 warns and does not stop the export. The gate message lists every lip-sync shot and says so.

On H3 and H3 Max the evidence runs the other way: one production (2026-11-28, three H3 Max image-to-video takes with the voice in `target_audio_url`) laid the voice on frame-exact as a soundtrack while the mouths ran free, so that voice does not drive the lips there (three takes, one production). Lips that follow a voice come from Kling AI Avatar v2 Pro (`fal-ai/kling-video/ai-avatar/v2/pro`) made from the approved still plus the voice, or from a relip; `falkit plan check` notes the case.

## Voice-over shots

A voice-over line is carried by a shot of `ambience`, because nobody on screen speaks it. It still takes a window: the voice plays over the picture, and TIM-007 compares the estimated seconds with the window of its shot. One voiced segment per shot, so two voice-over lines are two shots, or one is shortened by the script. Between lines, the picture does the work: the night bakery runs its first voice-over over a wide shot of a man who does not answer it.
