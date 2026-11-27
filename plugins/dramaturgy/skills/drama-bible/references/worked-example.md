# Worked example: night-bakery

<!-- toc:start -->

## Contents

- The start
- Targets
- First draft and the checks
- What the checks leave
- The final records
- The judgement pass
- A photo of the user as a parent
- The gate

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

The example is the plugin's own: the 30 s vertical short of the script stage, with the same invented baker and invented caller, run in a scratch folder on 2026-10-29 (re-run 2026-10-29). The paths are those of the film folder `NightBakery`, where the run kept its package under `.mz/dramaturgy/night-bakery/` and the photo in `assets/`; the lines that name the photo (the CHR-014 message and the `@file:` entries) follow the form measured on 2026-11-01 for a photo in `Refs/`. Every command output below was printed by the command shown above it, from the project root. Lines that carry nothing for this skill are left out, `...` marks a cut, and `[exit N]` is the exit status, added after each command. The counts of the summary lines are cut too, since they change with every rule the plugin gains. The script, the scenes, the shots and the narration that the export uses were built for the test, with the baker's voice id and the narration lengths adjusted so that the export runs; in a real run they come after this stage. No user was asked: the run ends at the gate message.

## The start

```text
$ dramakit health
...
[exit 0]
$ dramakit check NightBakery/drama/package.json --stage story
no findings
...
[exit 0]
$ dramakit check NightBakery/drama/package.json --stage bible
dramakit: NightBakery/drama/package.json: characters is missing: the stage bible (skill drama-bible) writes it
[exit 2]
```

`health` printed no `fail` line. The story is whole and the bible is missing, which is the state this skill starts from. The three beats are set in one place: `location_id` is `bakery` on each, as in the contract example `harbour-morning`, so SCR-015 already counted the place changes of the beats at the story stage. `dramakit view NightBakery/drama/package.json brief` shows the brief fields: mode `generated`, family `narrative`, 30 s, 9:16, tone 'dry, tender', language `en`, `image_profile` `nano-banana-pro@1`, `voice_profile` `eleven_v3@1`, and the style line 'Warm lamplight and drifting flour against one cold blue window, photographed like a quiet indie drama.' Constraints: one location, one night; no face closer than a medium shot. The roles, places and props of the story, and the gate of the row:

```text
$ grep -n -E '^- (Roles|Places|Props):' NightBakery/drama/story.md
21:- Roles: the baker; the sister, heard only
22:- Places: the night bakery
23:- Props: the peel
[exit 0]
$ dramakit gates NightBakery/drama/package.json
...
    G1+G2     asked by drama-bible; drama-brief and drama-story ask nothing
...
[exit 0]
```

The first message of the run named that gate (30 s is the first row: G1 and G2 merged, asked here) and asked three questions, each with the answer assumed. No answer came in the scratch run, so the assumptions stood: names that fit the world, every reference generated, the closest presets for the voices.

## Targets

Written in chat before the first record. Each figure is read from the row named.

| Budget                | Row read                                                            | For this piece                          |
| --------------------- | ------------------------------------------------------------------- | --------------------------------------- |
| Speakers              | `family speaker_limits`, narrative: up to 120 s, 2                  | 2: the baker and the sister             |
| Characters in a frame | `profile seedance-2.5/characters_in_frame_max`: 3                   | 1 at most: the sister is never in frame |
| Place changes         | `family location_changes_per_minute`, narrative: 1; 30 s pays for 1 | 0: one place, one night                 |
| Plates                | one per seen character, place and prop that needs a look of its own | 3: the place, the baker, the peel       |

Decisions stated with them. The baker is seen: anchors, a hook, a plate and a voice. The sister is a voice on a phone: a `voice` and nothing else, so she costs no plate. The peel is the motif and passes the prop test (it leaves the wall and returns). The oven with its dial timer and the hook stay in the place. The cap and the apron stay in the baker's anchors. The phone is picked up once and any phone will do, so the shot text describes it. One human figure is in the cast, so the gate carries the likeness line.

## First draft and the checks

Draft 1, written quickly, with the faults of a first pass: the sister is named by the first name that came, the plate of the baker has no `subject_id`, the briefs paraphrase, and the specs carry what happens in the story.

```text
characters[1]  id nell, name "Elara Voss"
assets[1]      baker-ref  no subject_id; brief "A tired man in his early forties with short dark hair under a paper cap, wearing a flour-white apron over a grey shirt, standing on a plain grey ground."
locations[0]   spec "... a floury wooden bench, an empty iron hook on the brick wall and one hanging lamp"
props[0]       spec "long ash-wood bread peel, grey with dust, hung on an iron hook on the wall"
```

The `checked:` lines of the output are left out.

```text
$ dramakit check NightBakery/drama/package.json --stage bible --strict
characters[1].name  warning  CHR-008  Character 'nell' is named 'Elara Voss', and models choose the given name 'Elara', the family name 'Voss', the full name 'Elara Voss' again and again.
    fix (creative): Give the character a name that fits the world of the story and is on none of these lists.
locations[0].spec  warning  CHR-019  The spec of the place 'bakery' holds words for a state that a shot can change: 'empty' (empty or full).
    fix (creative): Move the state to the shots that show it (start_state, end_state or tracked); a word that is true in every shot of the subject stays, with a waiver on record.
props[0].spec  warning  CHR-019  The spec of the prop 'peel' holds words for a state that a shot can change: 'hung' (a position), 'dust' (wear that a beat changes).
    fix (creative): Move the state to the shots that show it (start_state, end_state or tracked); a word that is true in every shot of the subject stays, with a waiver on record.
assets[0].brief  warning  CHR-018  The brief of asset 'bakery-plate' does not repeat the spec of 'bakery' word for word: 'small bakery kitchen with a wide brick oven with a dial t...'.
    fix (creative): Settle the state words in the spec of 'bakery' first (CHR-019), then add the spec to the brief of 'bakery-plate', word for word.
assets[1].subject_id  warning  CHR-016  Asset 'baker-ref' is to be generated and shows no character, look, location or prop, and no asset starts from it, so no shot is sent its picture.
    fix (creative): Set subject_id to the character, look, location or prop the picture shows, or take the asset out.
assets[2].brief  warning  CHR-018  The brief of asset 'peel-ref' does not repeat the spec of 'peel' word for word: 'long ash-wood bread peel, grey with dust, hung on an iron...'.
    fix (creative): Settle the state words in the spec of 'peel' first (CHR-019), then add the spec to the brief of 'peel-ref', word for word.
...
skipped CHR-001 vocab.characters_exist: shots is not written yet: the stage shots (skill drama-shots) writes it
skipped CHR-003 vocab.names_identical: shots is not written yet: the stage shots (skill drama-shots) writes it
...
[exit 1]
```

All the findings are warnings, and the order of the fixes matters. The two CHR-019 findings go first, because the fix of each plate says so: a copy of the spec as it stands would carry `an empty iron hook` into the brief, so the state is taken out of the spec, and only then is the brief written from it. The name becomes `Nell`, a name from the world of the story and on none of the lists. The plate of the baker gets `subject_id: baker`. Draft 2 does these two things and nothing else, and it meets a finding that was invisible before, because CHR-009 reads only the plates whose subject is the character or one of its looks:

```text
$ dramakit check NightBakery/drama/package.json --stage bible --strict
...
assets[1].brief  warning  CHR-009  The brief of asset 'baker-ref' does not repeat the identity anchors of 'baker' word for word: sex 'male', age_range 'early 40s', base_expression 'guarded and tired'.
    fix (mechanical): Add to the brief of 'baker-ref', word for word: 'male'; 'early 40s'; 'guarded and tired'.
...
[exit 1]
```

The CHR-008 and CHR-016 findings are gone, and the two CHR-019 and the two CHR-018 findings stand. In draft 3 the specs lose their states (the hook is `an iron hook on the brick wall`, the peel is `long ash-wood bread peel`), and the briefs are rewritten from the records (anchors, spec and lighting copied, never re-derived), with the frame clauses of `references/assets-and-plates.md`:

```text
$ dramakit check NightBakery/drama/package.json --stage bible --strict
no findings
...
skipped CHR-001 vocab.characters_exist: shots is not written yet: the stage shots (skill drama-shots) writes it
skipped CHR-003 vocab.names_identical: shots is not written yet: the stage shots (skill drama-shots) writes it
...
[exit 0]
```

Of the other skipped lines, CHR-022, CHR-025 and SCR-023 also wait for the shots, and the rest name a feature or a record this package does not have (no look, no song, no catalyst, no setup to pay off, no recorded finding to quote), which is what they should say for a 30 s piece with three beats.

## What the checks leave

Draft 3 is clean, and the check says so about the form of the records. Two things stay by hand.

The first is a state outside the word list of CHR-019. On a copy of draft 3, `bandaged left hand` added to the `outfit` anchor and to the plate brief of the baker printed `no findings`. A word the list knows is told in a brief alone: `holding the peel in both hands` added to the plate brief of the baker printed a warning at `assets[1].brief` for `holding` and `in both hands` (2026-10-30). The state test (`references/cast-and-names.md`) reads each word of each record against every beat that shows the subject, and this is where it earns its place.

The second is what the generator receives when a state stays in a record. The shots are not written at this stage, so a copy that holds the whole package was built for the test (the bible of draft 3 on scratch shots that place the baker and the peel in their `staging`), with the three flagged phrases put back into the specs and the plate briefs. The check flags them (the two CHR-019 findings of draft 1), and the export runs on:

```text
$ dramakit package export NightBakery/drama/package.json --generation-plan NightBakery/drama/plan.json
wrote NightBakery/drama/plan.json: the generation plan of night-bakery, ...
left out audio_cues[0]: the video request of shot s03 makes the sound with the picture
[exit 0]
$ dramakit check NightBakery/drama/package.json --group package
no findings
...
[exit 0]
s02  Setting: Night bakery, small bakery kitchen with a wide brick oven with a dial timer, a floury wooden bench, an empty iron hook on the brick wall and one hanging lamp, night, one warm lamp, flour in the air, a cold blue window.
s06  Long wooden peel: long ash-wood bread peel, grey with dust, hung on an iron hook on the wall.
s06  Starting state: the loaves stand on the bench. He hangs the peel back on its hook, white with flour, and picks up the phone.
```

The generator receives every phrase in every shot that lists the subject. The first shot of the peel is told that the hook is empty and that the peel hangs on it; the last one calls the peel grey with dust and white with flour in two sentences. Neither the export nor the package group of checks reads those phrases; CHR-019 does. Whether the peel hangs on the hook, and whether it is dusty, shaken clean or white with flour at a given second, is the state of the shot (`start_state`, `end_state` and the `tracked` level of `drama-shots`). The same shots after the fix:

```text
s02  Setting: Night bakery, small bakery kitchen with a wide brick oven with a dial timer, a floury wooden bench, an iron hook on the brick wall and one hanging lamp, night, one warm lamp, flour in the air, a cold blue window.
s06  Long wooden peel: long ash-wood bread peel.
s06  Starting state: the loaves stand on the bench. He hangs the peel back on its hook, white with flour, and picks up the phone.
```

## The final records

```text
{"id":"baker","name":"The baker","role":"protagonist","identity_anchors":{"sex":"male","age_range":"early 40s","hair":"short dark hair under a paper cap","outfit":"flour-white apron over a grey shirt","base_expression":"guarded and tired"},"silhouette_hook":"flour-white apron against the dark","height_cm":176,"voice":{"profile":"eleven_v3@1","voice_id":"Roger","description":"low, tired, few words"}}
{"id":"nell","name":"Nell","role":"voice on the phone, never on screen","voice":{"profile":"eleven_v3@1","voice_id":"Rachel","description":"dry, warm, a little hoarse"}}
{"id":"bakery","name":"Night bakery","spec":"small bakery kitchen with a wide brick oven with a dial timer, a floury wooden bench, an iron hook on the brick wall and one hanging lamp","time_of_day":"night","lighting":"one warm lamp, flour in the air, a cold blue window"}
{"id":"peel","name":"Long wooden peel","spec":"long ash-wood bread peel","independent":true,"reason":"it leaves the wall in the second beat and goes back on its hook in the third, so it changes place across shots","size_cm":180,"size_axis":"length"}
{"id":"bakery-plate","kind":"location plate","subject_id":"bakery","priority":1,"source":"generate","brief":"Empty night bakery kitchen: small bakery kitchen with a wide brick oven with a dial timer, a floury wooden bench, an iron hook on the brick wall and one hanging lamp. One warm lamp, flour in the air, a cold blue window. One single uncropped image filling the whole canvas edge to edge."}
{"id":"baker-ref","kind":"character reference","subject_id":"baker","priority":1,"source":"generate","brief":"The baker, full figure, facing the camera, centred on a plain grey ground: male, early 40s, short dark hair under a paper cap, flour-white apron over a grey shirt, guarded and tired. Only the subject on a plain ground, no props, text, captions or labels. One single uncropped image filling the whole canvas edge to edge."}
{"id":"peel-ref","kind":"prop reference","subject_id":"peel","priority":1,"source":"generate","brief":"One long ash-wood bread peel, lying alone and centred on a plain grey ground. Only the object on a plain ground, no hands, text, captions or labels. One single uncropped image filling the whole canvas edge to edge."}
```

No asset has a parent: the scene is an interior, where a chain collapses (`references/assets-and-plates.md`). The hook of the baker is built from his `outfit` anchor. The sister has no anchors, no hook and no plate. The style line is not in any brief; the exporter appended it to each plate prompt, and a test copy with the line repeated inside the brief of the place plate printed CHR-017 (`The brief of asset 'bakery-plate' repeats the style line of the brief, which the plan appends to every plate prompt.`).

The package is written first and the view second:

```text
$ dramakit view NightBakery/drama/package.json bible --out NightBakery/drama/bible.md
wrote NightBakery/drama/bible.md: the bible view of night-bakery
[exit 0]
```

The file begins with the line `<!-- generated by dramakit view bible: render it again instead of editing it -->`, then `# night-bakery: bible` and the four tables, `## Characters`, `## Locations`, `## Props` and `## Assets`, one row per record. A second run on the same package printed `already holds the bible view of night-bakery` and changed nothing.

## The judgement pass

```text
$ dramakit review plan NightBakery/drama/package.json --skill drama-bible
class 30 s (brief.runtime_s 30)
pass general: ... CHR-006,CHR-007,CHR-010
all rules: CHR-006,CHR-007,CHR-010
...
[exit 0]
```

No subagent was started in this run, so the pass is the fallback of `references/judgement.md` and the table says so. The rule statements were written to `.mz/task/<task>/judge/rules.txt` as in `references/judgement.md`, and the brief lines came from `dramakit view <package> brief | grep -E '^- (style_line|tone):'`.

| Rule    | Result         | Quoted text                                                                    | Field and condition read                                                           |
| ------- | -------------- | ------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------- |
| CHR-006 | holds          | "it leaves the wall in the second beat and goes back on its hook in the third" | `props[0].reason` names a move and a beat; the hook and the oven stay in the place |
| CHR-007 | not_applicable | none                                                                           | one character has anchors (`characters[0]`); `nell` has none                       |
| CHR-010 | holds close    | "Warm lamplight and drifting flour against one cold blue window"               | `brief.style_line` against `locations[0].lighting`; the plate briefs add no style  |

Judged by the writer, not independent. Every quote was found with `grep -nF -- "<quote>" NightBakery/drama/package.json`, exit 0: the reason on line 109 and the style line on line 14 of the scratch file. The `close` on CHR-010 stands: 'photographed like a quiet indie drama' leaves the level of realism to the generator, and nothing in the records contradicts it.

## A photo of the user as a parent

If the user supplies a photo of the real oven wall, it becomes the first asset and the parent of the place plate. A placeholder file stood in for the picture in this run:

```text
{"id":"oven-photo","kind":"photo","source":"user","file":"../Refs/oven.jpg","brief":"The user's photo of the oven wall of the real bakery.","priority":1}
{"id":"bakery-plate", ... ,"depends_on":["oven-photo"]}
```

The file is looked for only under `--files`. Without it the run printed `no findings`, with a skipped line for CHR-014; with it and no file in place:

```text
$ dramakit check NightBakery/drama/package.json --stage bible --strict --files
assets[0].file  error  CHR-014  The file '../Refs/oven.jpg' of the asset 'oven-photo' was not found at 'NightBakery/drama/../Refs/oven.jpg'.
    fix (creative): Put the file at that path, or point the asset at the file.
...
[exit 1]
```

With the file at that path the same command printed `no findings`, exit 0. The photo is the parent of `bakery-plate`, so CHR-016 does not ask for a `subject_id` on it. In the plan, written beside the package, the plate became an edit that starts from the file, with no dependency on another request, and the prompt opened with the sentence of the exporter:

```text
bakery-plate  fal-ai/nano-banana-pro/edit  image_urls ["@file:../Refs/oven.jpg"]
Image 1 is the photo, used only for what it shows. Keep these as the pictures show them. Empty night bakery kitchen: ...
```

With `subject_id: bakery` on the photo the sentence read `Image 1 is the photo of Night bakery, used only for what it shows.`, and every shot in the place also sent the photo itself, before the plate: `s01` sent `@file:../Refs/oven.jpg`, `@ref:bakery-plate` and `@ref:baker-ref`. Without it the photo only fed the plate, and `s01` sent the two plates. That is a choice shown at the gate. An `@file` entry is an upload, which `fal-plan` shows and the user decides.

## The gate

The runtime is 30 s, the first row of the table in `references/gate-and-files.md`: G1 and G2 merged, asked here. The message shows the brief, the story and the records, and ends with the question:

```text
G1+G2 - brief, story, beats, cast and assets for night-bakery (30 s, narrative, generated)

<brief.md in full>
<story.md in full>
<bible.md in full>

Checks: no findings; skipped: CHR-001, CHR-003, CHR-022, CHR-025 and SCR-023 (the shots are not written yet), and the rules with nothing to read in this package (no look, no song, no catalyst, no setup to pay off, no finding to quote).
By hand: roles 2 of 2; places 1 of 1; props 1 (4 left in the place or the character); speakers 2 of 2; characters in one frame 1 of 3; place changes 0 of 1; plates 3; state words found by hand: none (the three that CHR-019 flagged are moved to the shots).
Likeness: 1 human figure (the baker). The filter refused figures in the record of 2026-08-26 and none of 87 plate sends on 2026-10-04; today is unknown. A refusal stands and the options are yours.
Judged: 2 holds, 0 warning, 0 info, 1 not applicable (judged by the writer, not independent).
<judge table>
Open items: none.
Waivers: none.
Assumptions: the voices are the closest presets, Roger and Rachel, and are heard only after the plan is approved; raw voice ids are UNTESTED; the likeness record is a digest that its row marks UNTESTED.
Approve commits to: the brief, the 3 beats as shown, 2 characters, 1 place, 1 prop and 3 assets. Next: drama-script.
A later change to a record reopens this gate and stales the script cues, the scenes, the shots, the narration speaker_ref and the plates.
```

Then `AskUserQuestion` with header `G1+G2` and exactly Approve and Reject. The example stops here: the answer is not known, so the run state holds `what_remains: [gate]` and no `G2:` line. A Reject loops with its reason; an Approve writes `G2: merged with G1 (runtime_s 30), approved <date>`, and the hand-over message follows.
