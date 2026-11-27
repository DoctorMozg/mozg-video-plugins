# Cast and names

<!-- toc:start -->

## Contents

- Size the cast
- Ask only what the story leaves open
- Names
- Identity anchors
- Height
- Looks
- The silhouette hook
- Voice
- A rig for an animated character
- The state test
- Binding the story facts
- A character record, before and after
- An episode of a series

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

## Size the cast

The roles come from `story.md`, 'Roles, places, props'. Each role is one of four things: seen (anchors, a hook, usually a plate), heard only (a `voice`, no anchors, no plate), mentioned only (no record), or a footage speaker (a record with `id`, `name` and `role` and nothing more, `references/footage-and-mixed.md`). The cheapest character is a voice: Nell in the worked example is a voice on a phone, so she has a `voice` and no anchors, no hook and no plate. A narrator is the same kind of entry (`id` `narrator`, a `name`, a `role` and a `voice`; the contract example `harbour-morning` has one), so that `drama-audio` gives every line the same voice and the cue `NARRATOR (V.O.)` names a declared speaker (CHR-001).

Three rows give the limits. Print them and put the figures in the first message of the run:

```bash
dramakit data show family speaker_limits
dramakit data show profile <profile>/characters_in_frame_max
dramakit data show family location_changes_per_minute
```

`speaker_limits` is how many characters may speak, by runtime and family (DLG-002, read when the script is written). `characters_in_frame_max` is the most characters one shot keeps in frame before the generator stops telling them apart (SHT-021, read when the shots are listed). `location_changes_per_minute` is what the places of the story can cost (SCR-015). A second evidence row of `speaker_limits` holds economy limits per runtime, from desk research on story craft and marked UNTESTED. The cast never exceeds the roles of the story, and a role with no beat to carry gets no record; CHR-022 flags a seen character that no shot shows once the shots exist (`references/places-and-props.md`, 'Records that no shot shows').

## Ask only what the story leaves open

One message in plain chat, at most three short questions, each with the answer that is assumed when the user does not give one:

```text
Names: are there names for the baker and the caller? Assumed: names that fit the world of the story, shown at the gate.
Images: is there a photo, drawing, logo or product shot to use as it is? Assumed: none; every reference is generated.
Voice: is there a voice in mind for each speaker? Assumed: the closest presets of the voice profile, shown at the gate.
```

An image the user names becomes a `source: user` asset (`references/assets-and-plates.md`). Nothing is uploaded here: `fal-assets` uploads it later, under the default consent of uploads. When a person is to be seen on screen, add the dated likeness note of `references/likeness-and-cast-design.md` to the same message, as a flag and not as a question.

## Names

The names that a language model reaches for first are a measured problem: one default given name appeared in 15 of 33 scripts whichever skill wrote them (`dramakit rules show CHR-008`). CHR-008 flags a character name that holds a given name, a family name or a full name from the six lists of `dramakit data show names llm_defaults.en`, matched on whole words. The lists live in the data and are not copied here.

```text
Before: nell  name "Elara Voss"  -> CHR-008 warning: the given name, the family name and the full name are on lists
After:  nell  name "Nell"        -> no finding
```

1. A name the user gave is kept, even a listed one; CHR-008 is then waived with the user's reason (`override: with_reason`) through `dramakit review decide` (`references/judgement.md`, 'Waivers and open items').
1. Otherwise the name comes from the world of the story: the trade, the place, the period, the language of the setting. The first name that arrives is the one the lists record, so it is dropped.
1. A role is a name too. "The baker" and "The fisherman" are in the contract examples and pass CHR-008.
1. A name that belongs to a real person, famous or private, is never used (`references/likeness-and-cast-design.md`).

The `name` is what the script cues and the shot prompts use, and the `id` is what shots, scenes, assets and narration refer to. A cue matches a character by id or by name, ignoring case, separators and a leading "the": `BAKER` matches "The baker". A near spelling does not match. On a copy of the worked example with the cue `NELLIE` against the name "Nell", `dramakit check <package> --group vocab` printed `error CHR-003` and exit 1: `The script gives lines to 'NELLIE', but the character list spells the name 'Nell' (id 'nell').` (2026-10-29). CHR-001 and CHR-003 are skipped at the bible stage and read the cues and the shots later, so the spelling is settled here and the script follows it. An id is a short stable token that matches `^[A-Za-z0-9][A-Za-z0-9_.-]*$`. Renaming an id later breaks every reference to it: `grep -n '"baker"' <package>` lists them.

## Identity anchors

Five keys, all or none: `sex`, `age_range`, `hair`, `outfit`, `base_expression`. A character placed in a shot needs all five, and so does one that carries any of them (CHR-002 runs at the bible stage): `Character 'baker' has some identity anchors and lacks: hair, outfit.` An object with only some of them is a defect, not a draft.

| Key               | Holds                                                                    | Example                             |
| ----------------- | ------------------------------------------------------------------------ | ----------------------------------- |
| `sex`             | one word                                                                 | male                                |
| `age_range`       | a range, not a number                                                    | early 40s                           |
| `hair`            | colour and length, headwear that stays on                                | short dark hair under a paper cap   |
| `outfit`          | the clothes worn unless a look replaces them, with permanent accessories | flour-white apron over a grey shirt |
| `base_expression` | the neutral face; an emotion of one moment belongs to the shots          | guarded and tired                   |
| `build`           | optional: height and build against a person or an object the piece shows | a head shorter than Ben             |

`build` is the one optional key. Plates are drawn apart and carry no common scale, so a frame that holds a child beside an adult, or a person beside a ship, can come out with both at one size (`dramakit rules show SHT-037`, UNTESTED). Where the beats stage such a pair, the characters get a `build` that says how the two compare, and every shot repeats it like any anchor; without one, each shot of the pair has to name an object to measure against.

The checks treat `build` as an anchor. A character with a `build` and none of the five fails CHR-002, and the plate brief repeats it word for word: on a copy of the contract example `harbour-morning` with a `build` added to the fisherman, CHR-009 printed `... word for word: build 'a head taller than the boat hook'.` until the brief repeated it, and then `no findings` (2026-10-29).

The anchors are the only description of the character that reaches every video prompt, apart from the look a shot names (next section). On the worked example the prompt of a shot with the baker carried `The baker: male, early 40s, short dark hair under a paper cap, flour-white apron over a grey shirt, guarded and tired.` (2026-10-29), copied from the record. The contract has no other field for a permanent trait besides `build`, so a trait that every shot must show (a cap, glasses, a scar that is not a wound of the story) sits inside one of the five.

Every take that shows a character repeats the anchors whole, and the exporter no longer trims them, so a long description is paid for in each take: three people with 60 to 80 words each take up to half of a take's 3,000-character budget before the shot is told, and the details of each person are the first to drift as a prompt grows. CHR-034 warns above 40 words in all. Keep only what the camera must hold identical (face, hair, build, clothes, one distinctive mark) and put the rest in the prose of the bible; whether shorter anchors give better takes is UNTESTED.

The anchors go into the plate brief, word for word (CHR-009). Case, punctuation and the order of the anchors are free; a word run missing from the brief is a finding with a mechanical fix. The check reads only the briefs of generated assets whose `subject_id` is the character or one of its looks. A plate with no `subject_id` is invisible to it and is told by CHR-016 instead: on the first draft of the worked example the baker plate had no `subject_id` and the check printed CHR-016 for it, and once the id was added it printed CHR-009 for the paraphrased brief (2026-10-29).

A shot that opens on a first frame is prompted by motion alone, and its prompt keeps one short line for each character the shot lists, read from three anchors: `sex`, `hair` (the hair of the look the shot names, where the look sets one) and `base_expression`. A mark that has to hold in every take, such as an eyeliner or a scar, therefore goes into `hair` or `base_expression` when it belongs to the face; one that stays in `outfit` is left out of the line, as are `age_range` and `build` (`drama-shots`, `references/fields-and-export.md`). Where a shot rules a face `hidden`, the line says `face hidden in deep shadow` in place of `base_expression`, so a character who is always faceless can say so in `base_expression` as well.

An anchor is copied from the record, never rebuilt from the story text, from the visual spec of a place or from an earlier prompt: the same wording is substituted into every shot of the character, so a rebuilt anchor is a different person from the next shot on.

> Source: earlier pipeline of the same author: the image-prompt-writing prompt, its passage on identity anchors. English, paraphrased. Edits: the tool call that fetches the anchors is dropped; the anchors are read from the record of the package.

> Source: earlier pipeline of the same author: the validator prompt, its passage on missing identity anchors. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: the code `missing_identity_anchors` is replaced by CHR-002.

## Height

A seen character also has a `height_cm`, the standing height, which is no anchor: it is not copied into a prompt as a description but used to measure the props that share a picture with the character (`references/places-and-props.md`, 'Sizes and heights'; CHR-025). It is chosen for the story and the age of the anchors, and a child beside an adult gets the height of a child. A character who is never seen needs none.

## Looks

A character who changes clothes in the story gets one `looks` entry for each other set of clothes: an `id` that is unique among the ids of the characters, locations, props and looks and names the wearer and the occasion (`ben-wedding`), the `outfit` and, only when the hair changes with it, the `hair`.

```json
{"id": "ben", "name": "Ben", "role": "protagonist", "silhouette_hook": "green knitted hat",
 "identity_anchors": {"sex": "male", "age_range": "late 20s", "hair": "short fair hair under a green knitted hat", "outfit": "grey work overalls", "base_expression": "nervous and warm"},
 "looks": [{"id": "ben-wedding", "outfit": "navy suit over a white shirt and a yellow tie"}]}
```

The anchors stay the base. A shot that names no look in its own `looks` shows them; a shot that names one shows the `outfit` of the look in place of the anchor outfit, and its `hair` in place of the anchor hair when it sets one. The other anchors hold in every look.

```text
Before: ben  outfit "grey work overalls, later a navy suit for the wedding"   one plate, both outfits in its brief
After:  ben  outfit "grey work overalls"   look ben-wedding "navy suit over a white shirt and a yellow tie"   two plates
```

1. A look replaces the outfit and does not add to it, so its `outfit` names everything worn, a permanent accessory included: glasses in the anchor outfit are gone from a look that does not name them.
1. A change of clothes that the story shows is a look, and a stain or a tear is a state (the state test below). The clothes of a look hold in every shot that names it.
1. A look is declared only for a change that a beat shows. It costs a plate when the character has one (`references/assets-and-plates.md`, 'Look plates'; CHR-023 asks for it) and a name in every shot that wears it, and CHR-022 flags a look that no shot names.
1. The change itself happens on a cut. A change of clothes inside one clip is untested on the generator, so the beat that shows it is staged as two shots, each in its own clothes (a look, or the anchor outfit); SHT-039 is read by a reviewer at the shots gate, and the user may waive it.

## The silhouette hook

A viewer recognises a character by the silhouette, by one strong object or by the colour of the clothes, and not by the face, because faces, details of clothing and small objects do not match from shot to shot. Each seen character gets one such mark (CHR-004), recorded as `silhouette_hook`, and the script keeps the same mark in its text.

> Source: earlier pipeline of the same author: the screenwriter partial on speech and subtext, its first and last sentences on the mark of a character. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: "give each character such a mark" becomes the field `silhouette_hook`.

A hook that no anchor repeats reaches no prompt. The text `against the dark` of the baker's hook appears nowhere in the exported plan of the worked example (0 matches, 2026-10-29), while the apron it names is in the `outfit` anchor of every baker shot. So the hook is built from an anchor: a colour of the outfit, a shape of the hair or a permanent accessory. For a character with looks the mark has to outlast them: a look replaces the outfit, so a hook that lives in the anchor outfit is gone from the shots of a look unless the look names it again. The hat of Ben sits in the `hair` anchor, which the wedding look leaves alone, so it stays.

Two seen characters need two different hooks (CHR-007, judged): told apart by shape, object or colour, and not by name or face. A piece with one seen character has nothing to compare, and the judge returns `not_applicable` with that reason.

## Voice

Every speaker gets one `voice`, seen or not, a narrator included. `profile` is `brief.voice_profile`. `voice_id` is required for a character who speaks a narration line, and CHR-015 reads both defects at the bible stage as errors that take no waiver: `The voice of the character 'Nell' names no voice_id.` and `The voice of the character 'The baker' is a voice of 'eleven_v2@1', and the brief names 'eleven_v3@1'.` (2026-10-29). The export stops on the same two. The id is a preset name of the voice profile: `dramakit data show profile eleven_v3/voice_field` lists twenty examples, and whether a raw voice id is accepted is UNTESTED. `description` is the sound in a few words ("dry, warm, a little hoarse"), which `drama-audio` reads when it writes delivery.

A character who speaks on screen needs a plate too, because the vendor guide published on 2026-08-18 asks for a picture or a video beside a voice (`dramakit data show profile seedance-2.5/audio_needs_reference`); the later endpoint pages do not, and no clip has settled it. The plate of the speaker is that picture. A lip-sync shot that sends a voice with none gets the warning SHT-038 at the shots gate, and the export sends the voice all the same (2026-10-29). A plate needs an image profile in the brief, which CHR-021 reads at the bible stage. Nell, a voice on a phone whose narration lines run over shots of the baker, has no plate, and the export of the worked example asked for none.

A voice that is designed from a description, not picked from presets, is written once and kept as a file. The `description` says what is heard: pitch, pace, grain and breath, in under 500 characters. It names no real person (a likeness of a voice is a likeness, and a clone of a real voice needs that person's consent recorded in the bible). It gives an accent by its sounds ("rounded vowels, a rolled r") and not by its label, and it holds no channel or effect word (AM radio, tape, reverb): the sound of a period or a place is added in post, never asked of the voice. Once made, the voice lives in the series library as an embedding file (`dramakit series library add voices`), not as a vendor voice id, because an id that the vendor expires would break the voice of a series without a word; `dramakit` refuses a bible that keeps a voice as a MiniMax custom voice id.

Two speakers get two different voices. The pick is the user's taste: the closest presets are proposed, and the choice is heard only when `fal-assets` makes a voice line after the plan is approved. Delivery, audio tags and tempo are `drama-audio`'s.

> Source: earlier pipeline of the same author: the validator prompt, its passage on the recorded voice of a character. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: the recorded voice file is dropped, since this contract has no audio path; the id, the profile and the description remain.

## A rig for an animated character

A character that an animated shot draws (`engine: animated`) carries a `rig`: `palette`, the colours of its art as `#RRGGBB`, and `mouths`, `basic` (the mouths A to F) or `extended` (adding G, H and X). `anim-rig` builds the puppet from it, and `animkit rig check --palette` refuses a colour outside it. A character only fal draws needs no rig. The anchors still hold: the rig's art shows the same hook and outfit, drawn flat.

## The state test

A record is durable: it acts on every shot where its subject appears. The question for every word in an anchor, a look, a `spec` and a plate brief is whether it is true in every appearance of the subject. At this stage there are no shots, so the beats of the story stand in for them: each beat that shows the subject is read with its `state_change`, the first and the last most closely, since a one-way change (a wound, dust, flour) shows there and a position that comes back (hung, lifted, hung) shows only in between. A word that fails belongs to the shots (`start_state` and `end_state` of `drama-shots`), and `drama-shots` repeats the test on its shots and hands a failing record back.

Fails the test: a wound, a pose, a position (hung on a hook, lying on the bench), an emotion of one moment, a held object, wet or dirty after an event, open or closed, lit or unlit, empty or full, and wear that a beat changes (dust that falls, flour that settles). Passes: build, colours, materials, size, and wear that no beat changes.

```text
Before: bakery spec "... an empty iron hook on the brick wall ..."   peel spec "long ash-wood bread peel, grey with dust, hung on an iron hook on the wall"
After:  bakery spec "... an iron hook on the brick wall ..."         peel spec "long ash-wood bread peel"
```

CHR-019 reads the anchors, the outfit and hair of the looks, the hook, the `spec` of a place or a prop, the `time_of_day` and `lighting` of a place and the brief of every plate to generate against a word list for these kinds of state, and warns (`dramakit rules show CHR-019`; English only, and UNTESTED as a list). A brief is not told a state that the records of its subject already name, and `empty` is not read in a brief, where it frames the picture, nor `lying` in the brief of a prop, where the object lies alone on its ground (2026-10-30). On the first draft of the worked example it flagged `empty` in the place, `hung` and `dust` in the prop, and in the before record below `crying` and `holding` (2026-10-29). The warning matters because nothing else stops the words: with the same specs the export exited 0 and `dramakit check <package> --group package` printed `no findings`, while the prompts of both `s02` and `s06` carried `an empty iron hook`, `grey with dust` and `hung on an iron hook` (2026-10-29). Where the peel hangs at a given second is a state of the shot. One-way states (a wound, a destruction) are never rolled back in later shots and never written into the record either: the contract keeps their level per shot in the `tracked` list of the shot.

The list is a net and not the test. A state outside it passes: `bandaged left hand` added to the `outfit` anchor and to the plate brief printed `no findings` (2026-10-30). A word the list knows is told wherever it stands, the lighting of a place and a plate brief included: `holding the peel in both hands` in the brief of the baker plate, with the anchors copied intact, printed a warning for `holding` and `in both hands` (2026-10-30). So the reading by hand stays for every word the list does not know.

> Source: earlier pipeline of the same author: the physical-world-writer prompt, its passage on states per shot. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: `shot_contexts` and `states` become the shot states of `drama-shots`.

> Source: earlier pipeline of the same author: the validator prompt, its passage on state in the visual description. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: `visual_spec` becomes the anchors and the `spec` fields; `states[]` becomes the shot states.

## Binding the story facts

`drama-story` writes the story facts into `script.facts` with a `subject` in the story's words and no `subject_id` (`<plugin>/skills/drama-story/references/beats-and-budget.md`, 'Story facts'). Once the records exist, bind each fact whose subject is a record of this bible: write the `id` of that character, location or prop into its `subject_id`, and change nothing else of the fact. A subject that is no record stays unbound: a part of a place (the lower rows of an orchard), a crowd, a thing that needs no record of its own.

```text
Before: {"id": "f1", "beat_id": "b1", "subject": "the ladder", "kind": "at", "value": "the ladder leans on the oldest tree", ...}
After:  {"id": "f1", "beat_id": "b1", "subject": "the ladder", "subject_id": "ladder", "kind": "at", "value": "the ladder leans on the oldest tree", ...}
```

From the bible stage on, PKG-020 holds every `subject_id` to the ids of `characters`, `locations` and `props`, an error that nothing waives: `script.facts[2].subject_id is 'dinghy'; the ids in characters[].id, locations[].id and props[].id are 'fisherman', 'narrator', 'harbour', 'boat'` (the harbour example with a wrong id, 2026-11-05). A fact names a state a beat changes, so its words never go into an anchor, a `spec` or a plate brief: the state test above fails them.

## A character record, before and after

```text
Before: id baker   hair "dark hair"                 outfit "white apron, holding the peel"   base_expression "crying"   hook (none)
After:  id baker   hair "short dark hair under a paper cap"   outfit "flour-white apron over a grey shirt"   base_expression "guarded and tired"   hook "flour-white apron against the dark"
```

The first row fails four ways. The held peel (`holding`) and the tears (`crying`) are one moment, which CHR-019 warns about (the state test). No hook exists, which CHR-004 warns about. The hair does not say what stays on, which only a reader sees. The second row passes, and its hook is built from the `outfit` anchor.

## An episode of a series

An episode of a series (`brief.series` set) does not design its recurring cast: it copies it. `dramakit series cast <package>` writes every cast member, place and prop of the bible named in `brief.series.bible` into the package word for word, without the members that hold canon over time (`states`, `status`, `person`, `shared`), and adds the library plates of the state each subject is in over the episode's story days (`references/assets-and-plates.md`, 'Library plates and a new state'). A character who is dead or has exited as of the episode's start is not copied, and a line says so for each; an episode set before the exit, or one whose `series_delta` returns an exited character, still has the character, and a dead one comes back only by a retcon. On episode 3 of the series-bible contract's fiction example it printed `copied 2 characters, 2 locations, 1 prop and 4 plates as of day 9 into <package>` and `left out bo: exited as of day 9` (2026-11-06); it exits 2 for a package that names no series. Run it once `drama-story` has cut the beats, before any record is written by hand.

- **A copy is never redesigned.** Name, anchors, hook, voice, height and spec stay as the bible words them, since the bible is what every episode repeats. A field that must change for this episode is a state of the subject or an edit of the bible: it goes to `drama-series`, which records it on the owner's words. The canon check of the series flags a cast field that differs from the bible with no state or retcon behind it.
- **What the episode does not show is dropped from the episode.** The copy holds every subject of the series, and CHR-022 warns about each location, prop and anchored character that no shot shows once the shots exist. A subject that no beat of this episode needs is taken out of the package with its library plates; the bible keeps it. A later `series cast` replaces the copies and brings every subject back, so the drop is made after the last cast run and made again after a new one.
- **A guest** is a character, place or prop of this episode alone. It is written as in a single film, under an id that no bible record carries, and a new `series cast` leaves it in place; a record under a bible id is replaced by the bible's copy.
- **A proposed cast entry** is a guest meant to recur. It is written as a guest and named in the gate message as proposed for the series, and it enters the bible only through `drama-series` on the owner's words; until then the next episode does not have it.
