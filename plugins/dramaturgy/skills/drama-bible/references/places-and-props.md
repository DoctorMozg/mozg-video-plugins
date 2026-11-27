# Places and props

<!-- toc:start -->

## Contents

- How many places
- A location record
- The sources of light and the close detail
- A floor plan and its blockouts
- One place at two times of day
- When an object becomes a prop
- A prop record
- An ad's product
- Sizes and heights
- What stays in the place or the character
- Records that no shot shows
- Things the owner wants out

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

## How many places

The places come from `story.md`, 'Roles, places, props'. A place the story does not list is not added, and a listed place is not dropped here: both are story changes that go back to `drama-story`. Each place costs twice: a change of place costs a beat, and the plate of the place travels with every shot that is set in it.

A beat that is set in a place carries `location_id`, the id of a location of the bible (a field of the beats, which `drama-story` writes). Those ids are the ids of the records declared here. CHR-011 reads them at `--stage bible`, and a beat location that no record declares is an error that no waiver covers: `Beat 'b2' is set in 'cellar', which is not in the location list.` (2026-10-29). The bible follows the beats: a wrong id on a beat goes back to `drama-story`, and this skill never edits `script.beats`. Beats that name no place leave the ids free, and they are chosen here.

```bash
dramakit data show family location_changes_per_minute
```

The row held 1 a minute for all five families on 2026-10-29. SCR-015 allows the rate times the runtime over 60, rounded up, and counts each switch of place between consecutive records that name one, so a place that is left and visited again counts twice. It reads the scenes once `drama-shots` has written scenes that name places, and the beats before that. A 30 s piece pays for 1 change: two places and no return. When no beat names a place, SCR-015 is skipped at `--stage bible` with 'scenes is not written yet', and the count is made by hand from the places and their order in `story.md`.

## A location record

```json
{"id": "bakery", "name": "Night bakery",
 "spec": "small bakery kitchen with a wide brick oven with a dial timer, a floury wooden bench, an iron hook on the brick wall and one hanging lamp",
 "time_of_day": "night", "lighting": "one warm lamp, flour in the air, a cold blue window"}
```

The exporter writes the record into the video prompt of every shot in the place as one line, `Setting: Night bakery, small bakery kitchen with a wide brick oven with a dial timer, ..., night, one warm lamp, flour in the air, a cold blue window.` (the name, the `spec`, the `time_of_day` and the `lighting`, in that order), and adds `The setting comes only from @Image1; do not copy people or the camera angle from it.` (probed 2026-10-29). Two consequences follow. The fields read as a list after the name, so no verbs and no sentences. And whatever the spec says is true in every shot of the place, the first one and the last one: CHR-019 warns about the words of a state in it (`The spec of the place 'bakery' holds words for a state that a shot can change: 'empty' (empty or full).`), and CHR-020 warns about a location with no spec, since the prompt of each shot set there then describes the place by its name alone.

A door, a window or a stair is set in a named wall in the `spec`, as in `a tall cream double door in the left wall, windows in the far wall`. A spec that says only `a tall cream double door` let a plate stand the door free in the middle of the room, and every shot drawn from that plate kept it there (CHR-029, UNTESTED as a general rule). The wall is a side of the room (left, right, back, far, front, a compass side) or a thing it lies behind (`the wall behind the bed`). The exporter reads the same words and writes into the prompt of the plate of the whole place which wall holds each, and no wall into a view of it, since a view moves the camera.

What the spec holds, taken from the checklist of physical-world fields:

| Field of the checklist | Goes into     | Example                                             |
| ---------------------- | ------------- | --------------------------------------------------- |
| geometry and layout    | `spec`        | small kitchen, oven on the back wall, bench between |
| materials              | `spec`        | brick oven, floury wooden bench                     |
| scale and distances    | `spec`        | wide oven, one hanging lamp                         |
| obstacles              | `spec`        | the bench between the door and the oven             |
| interaction zones      | `spec`        | where the baker works: the bench and the oven mouth |
| light sources, colour  | `lighting`    | one warm lamp, a cold blue window                   |
| side of each source    | `light`       | the lamp above, the window on the left              |
| time of day            | `time_of_day` | night                                               |

The doors, signs, furniture and lamps that never move are part of the place (CHR-006). The hook on the wall belongs to the spec; whether something hangs on it at a given second belongs to the shot (`references/cast-and-names.md`, 'The state test'). The `lighting` and the `time_of_day` go into every shot of the place too, so a lit lantern or 'everything wet' there is a state of a shot, and CHR-019 reads both fields (a copy of `harbour-morning`, 2026-10-30).

> Source: earlier pipeline of the same author: the physical-world-writer prompt, its checklist of the fields of a space. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: the six fields of a space (geometry, materials, lighting, scale, obstacles, interaction zones) become the table above; the field names of the source schema are dropped.

## The sources of light and the close detail

Two fields of a location (contract 0.10.0) say what the free text cannot. Both are optional, and neither goes into the setting line:

```json
{"light": [{"source": "one warm lamp", "side": "above"}, {"source": "cold blue window", "side": "left"}],
 "close_spec": "a wide brick oven with a dial timer"}
```

- `light` lists each source that sets the side of the shadows, with the side it falls from: `left`, `right`, `front`, `back` or `above`. The sides are named from camera side `a`, the side of the first shot of a scene (`drama-shots`, `references/continuity-and-speech.md`), so the plate of the place is drawn from that side (`references/assets-and-plates.md`); for a shot on side `b` the exporter swaps left and right and front and back, and `above` stays. Each source is one the `lighting` names, in its words, so the two never disagree. The exporter lights the people of every take and the faces of every first frame from those sides, in place of the even light of their plates, and hands the sources to the judge (`drama-package`, `references/exports.md`, 'What a request says its picture shows'). A place lit evenly, with no source that throws a shadow (an overcast beach), has no `light`. How well a take follows the side is UNTESTED.
- `close_spec` is what a close-up or an extreme close-up shows of the place behind its subject: the part nearest it, in the words of the `spec` for each piece it keeps, so the oven of the close shot is the oven of the wide one. The take of a shot at one of those sizes names it in its setting line in place of the `spec`, and its first frame says `Of the place, the picture shows only a wide brick oven with a dial timer.` A medium close-up and every wider size keep the `spec` (CHR-020, `dramakit rules show CHR-020`). One `close_spec` serves every close shot of the place, so it names the part they share; close shots of two parts of one place (the oven and the door) get the part that holds both, or no `close_spec`. No check compares it with the `spec`: whether it keeps the words of the spec is read by hand.

## A floor plan and its blockouts

Words alone do not hold a set. Given five prop plates and the whole layout in text, an edit model drew eight chairs, the steps in the wrong place and a desk turned sideways, and every take of an insert drawn from words invented its own desk and door (one 12-shot ad, 2026-11-14). A place whose shots stage people among furniture gets a `floor_plan` (contract 0.22.0): the set from above in metres, each piece an upright box, and the eye-level cameras its views are drawn from.

```json
{"width_m": 30, "depth_m": 20,
 "pieces": [{"id": "dinghy", "kind": "furniture", "of": "boat", "x_m": 18, "y_m": 9, "width_m": 1.4, "depth_m": 3.6, "height_m": 0.7},
            {"id": "fisherman-at-pier", "kind": "person", "of": "fisherman", "x_m": 15.5, "y_m": 9, "z_m": 0.6, "width_m": 0.5, "depth_m": 0.3, "height_m": 1.78, "facing_deg": 90}],
 "cameras": [{"id": "pier-west", "at": {"x_m": 11, "y_m": 8, "z_m": 1.6}, "looks_at": {"x_m": 17, "y_m": 9, "z_m": 1.2}, "lens_mm": 35}]}
```

- **Every piece the story names.** Each piece of furniture and fitting the beats name is a prop with a plate and a piece whose `of` is that prop; set dressing nobody names stays a piece without `of`. A door or a window sits inside the wall that holds it. A person piece marks where a character stands in the scene's main staging.
- **Cameras for the views.** One camera for each view of the place ('Views of a place' in `references/assets-and-plates.md`), and the view names it in `place_view.plan_camera`. `at` is the lens, eye height about 1.6 m; `lens_mm` 35 is a natural wide view and 85 a close portrait. The id `iso` is taken by the renderer's own view.
- **Render the blockouts.** `dramakit blockout render <package> --place <id>` draws grey boxes in headless Chromium, one isometric view and one per camera at the film's frame, into `blockouts/<place>/` beside the package; `dramakit blockout doctor` says what is missing. A view with a plan camera is then exported with its blockout as the first picture and asked to keep its camera and the position, size, facing and count of everything, changing only the materials; without the file the plan names the command that draws it.
- **What the checks read.** CHR-035 refuses a plan that names a piece or camera twice, a camera `iso`, an `of` the package does not hold or a camera looking at the point it stands on. The exporter names the doors and windows the light comes through that a plan camera does not see, so they are not drawn behind the subject. SHT-096 (`drama-shots`) warns when a lip-synced shot's plan camera holds the speaker's head under a tenth of the frame height.

Whether a plate drawn over a blockout keeps the set across a whole film is UNTESTED: it held in one run of one 12-shot ad (2026-11-14).

## One place at two times of day

A record holds one `time_of_day` and one `lighting`. A place the story shows at night and again at dawn is two records, `bakery` and `bakery-dawn`, with a word-identical `spec`, and each gets its own plate, since the light differs. The cost is real: on a copy of the worked example with a second record `bakery-dawn` named by the middle beat, `--stage bible` printed the warning `The beats change location 2 times (bakery to bakery-dawn at b2, bakery-dawn to bakery at b3); 30 s at 1 a minute pays for 1` (SCR-015, 2026-10-29). Two records are therefore a decision of the story, shown at the gate, and not a convenience of the bible.

A light that changes inside one scene (a lamp going out) is one record with the light that holds at the start. The change is a state of the shot.

## When an object becomes a prop

A prop is not a catalogue of the details of a frame. It is an object with a continuity of its own. The test is at least one of five criteria:

1. It takes part in the action or changes state.
1. It is handed over, moved, held, used, damaged or destroyed.
1. It must keep an identity of its own across several shots or scenes.
1. It is used as a separate reference or as a generated asset.
1. The user must control it independently of the character and the place.

An object that meets none of them stays in the place or the character. The mere mention of a detail in a description is no reason for a prop.

> Source: earlier pipeline of the same author: the prop-independence partial, its test and criteria. Russian, translated and back-translated 2026-10-28 (meaning held). Edits: the closing lines on the scope of the old fields are dropped; `location.visual_spec` and `setting_notes` become the `spec` of a location and `character.visual_spec` becomes the anchors.

The criteria are loose on the letter: a phone in a hand is held and used, so it meets the second. The deciding question is the first sentence of the source, whether the object needs a continuity of its own. In the worked example the long peel leaves its hook in the second beat and returns in the third, so a shot must show the same peel on the wall, in the hand and on the wall again. The phone is picked up once and any phone will do, so the shot text describes it and no record is made.

A prop with a plate costs one more generation, and the plate travels with every shot that shows the prop. A prop without a plate is described by its `spec` in words only: the export of the worked example without `peel-ref` printed the prop line with no reference sentence and exit 0 (2026-10-29). That suits an object whose look may drift without harm, and fails criterion 3. The starting list is the props of `story.md`, motif first; every addition is shown at the gate.

The shots can show what the beats did not name. An object that two or more shots show and that must look the same each time (a boat, a letter, a cup) is declared as a prop, since only a prop carries a `spec` and a plate to keep it alike; a reviewer reads the actions of the shots for it (SHT-036, `dramakit rules show SHT-036`). An object seen once needs no record. At G2 the bible lists as a prop, with a spec and a size, every object that the beats or the facts name in two or more places and that no character, place or prop already says; `dramakit check <package> --stage bible` warns about each one left (CHR-033, a warning with the list), and the shots are read too once they exist. Waiting for the shots cost one music video two revisions of the bible (UNTESTED as a rate; `dramakit rules show CHR-033`). An object that is set dressing goes into the spec of the place instead.

## A prop record

```json
{"id": "peel", "name": "Long wooden peel", "spec": "long ash-wood bread peel",
 "independent": true,
 "reason": "it leaves the wall in the second beat and goes back on its hook in the third, so it changes place across shots"}
```

- `independent` is `true` for every prop of this skill. A record with `independent: false` has no use: the item belongs in the spec of the place or the character.
- `reason` names the criterion and the beat. CHR-005 warns when `independent` is `true` and the reason is blank; a reason that only repeats 'it is important' passes the check and fails the judge (`references/judgement.md`). The reason is not sent to the generator, so it may name story events; the `spec` may not.
- `spec` is the permanent look: material, size, colour and wear that no beat changes. No position, no hands, no scene, and no dust that a beat shakes off; CHR-019 warns about `hung` and `dust` in the first draft of the worked example.
- `name` reads after the prop's line in the shot prompt (`Long wooden peel: long ash-wood bread peel.`), so a short noun phrase.
- `size_cm` and `size_axis` give the size of the prop along one axis, together or not at all ('Sizes and heights'). The example above gains `"size_cm": 180, "size_axis": "length"`.

## An ad's product

The thing an ad sells is a prop whatever the beats say: `product: true`, at most one per package (CHR-036), and its `reason` names the packshot and the shots that show it.

- **A photo from the user** is the look. It is a `source photo` asset (`source: user`, a `file`, `subject_id` the product) and every generated plate of the product, views and a packshot plate alike, lists it in `depends_on`, so each plate is an edit of the photo and not a new drawing of the product. The photo is never replaced by a description. Name the file in the gate message so the user sees which picture the product is.
- **No photo:** the product is designed in the bible like any prop, with a `spec` that fixes shape, material, colours and the label, the words on it spelled as the user gave them. A name or a claim the user never gave is not invented for the pack.
- **The label stays.** A plate brief of the product says what the pack shows, label included, and never carries the clause 'no text, captions or labels' of a clean sheet: the exporter keeps product plates as photo edits so the lettering survives, and a clause that bans it makes the plate drop it. The label is the one text a plate may hold.
- **Sizes and states.** `size_cm` as for any prop, so a packshot and a hand shot read the same scale. Open or closed, full or empty and the hand that holds it are states of a shot, never of the record (SHT-098 asks every shot to show the same shape, colours and words).

## Sizes and heights

A prop shares a picture with a character or another prop in most shots, and an image model that is not told how big it is draws it at a size of its own, mostly too large. So the record says it, once, and the exporter repeats it wherever the prop is drawn.

- `size_axis` is the one measure a reader would take: `height` for what stands, `length` for what lies or is carried, `width` for what spans. `size_cm` is a positive number of centimetres, and the schema asks for both or neither.
- `characters[].height_cm` is the standing height. A seen character gets one when a shot shows them beside a prop that has a size; a narrator or a voice that is never seen needs none, since CHR-025 reads only the shots that show a character.
- A gangway or an airstair always gets a size, its length or its height, alone in the frame or not: a take told nothing drew a gangway about 50 m long, and SHT-092 warns on one with no size (UNTESTED as a general rule).
- The numbers are the story's. A prop that is carried is sized to the hand that carries it, a prop that the story wants huge or tiny keeps that size in every shot, and the gate message lists the numbers as assumptions, since no row of the data holds them.

From these the exporter writes one sentence for each sized prop into the prompt of a prop plate, of a first or last frame and of a take that opens on no frame (a take on a frame leaves it to the frame), for example `The wooden oar is about 180 cm long, about as long as Mara is tall.` It measures the prop against the first character of the picture who has a height (a take also counts the characters its shot lists and the staging leaves out, after the placed): by the landmark of the body that a height reaches (the knee, mid-thigh, hip, waist, chest, shoulder, chin or the top of the head), by a part of the height for a length or a width, against the hand for what is small, and in heights of the person for what is large. A prop that follows another sized prop in the picture is also told `smaller than`, `larger than` or `about the size of` it. A prop plate states its own size and nothing beside it, and a plate of a place or a character states none. The fractions of the landmarks are rounded after Drillis and Contini (1966) as textbooks reproduce them and were not re-read on 2026-11-01, and the effect of the sentence on the models of the profiles is UNTESTED (`dramakit data show profile nano-banana-pro/prompt_parts`).

CHR-025 warns once for each prop that has no size and shares a picture with a character or another prop, and once for each character with no height who stands beside a prop that has one. It reads the shots, so it is skipped at `--stage bible` and runs at the shots. The fix is a number; a prop kept unsized on purpose, such as one that is always alone in the frame, takes a waiver with that reason.

## What stays in the place or the character

| Item                           | Stays in                         | Why                                                                |
| ------------------------------ | -------------------------------- | ------------------------------------------------------------------ |
| the oven and its dial timer    | the `spec` of the bakery         | permanent element of the place; the ring is a sound, not an object |
| the iron hook                  | the `spec` of the bakery         | never moves; what hangs on it is a shot state                      |
| the paper cap                  | the `hair` anchor of the baker   | permanent clothing stays on the character (CHR-006)                |
| the flour-white apron          | the `outfit` anchor of the baker | the same                                                           |
| a sign on the door, a calendar | the `spec` of the place          | set dressing; text on plates is never wanted                       |
| the long peel                  | a prop                           | moves, recurs, needs one look in three shots                       |

CHR-006 is judged, not scripted (`references/judgement.md`). The `--stage bible` check cannot tell a prop from a piece of set dressing, so the test above runs by hand for every record before the gate. CHR-005 reads only that a prop marked independent has a reason.

## Records that no shot shows

Every character with anchors, every location, every prop and every look of the bible is shown by at least one shot (CHR-022). A shot shows a character or a prop by listing or staging it, a look by naming it in its own `looks`, and a location through the scene that holds the shot; a character with no anchors, such as a voice on a phone or a narrator, needs no shot. A record that no shot shows is a plate made for nothing, or a bible that has drifted from the plan.

The check waits for the shots. At `--stage bible` it prints `skipped CHR-022 package.subjects_shown: shots is not written yet: the stage shots (skill drama-shots) writes it` (2026-10-29), so until then the beats stand in for the shots: a record that no beat needs is not declared. Once the shots exist, a record they leave over is cut with its plates, or kept with the user's reason (`references/judgement.md`, 'Waivers and open items'). On a copy of the contract example `harbour-morning` with a character, a location and a prop that no shot names, the check printed `Character 'mate' is in the bible and no shot shows it.` and the same for `Location 'cellar'` and `Prop 'lantern'`, as warnings, and nothing for the narrator (2026-10-29). A look that no shot names printed `Look 'ben-wedding' is in the bible and no shot shows it.`, with the fix to name it in a shot or take it out of the bible (2026-10-29). A cut takes out the plates of the record and whatever refers to its id: `grep -n '"mate"' <package>` lists them (`references/gate-and-files.md`, 'Revision runs').

## Things the owner wants out

A place, a scene or a shot may carry `keep_out`, a list of `{"what": "lamp", "instead": "Above the box there is only empty black darkness."}`. `what` is the thing as a prompt would name it; `instead` is one sentence that says what is there in its place and does not name the thing (the package is refused otherwise). The exporter cuts every clause of a prompt that names the thing, says the sentence once after the sentence that lost a clause, removes the thing from the place words the judge reads, and writes the entries into the generation plan, where a request whose prompt names the thing is refused before any call and a redraw says the sentence in place of the thing.

Write what is there, never what is absent. 'One hard white light from directly above, its lamp out of frame' names the lamp twice over; 'one hard white light falls from the black above the box' names none (CHR-030). The owner's words are kept as said in `owner_notes`, and `dramakit notes add` turns each 'no X' in them into an entry at once; `dramakit notes lift` takes one away when the owner asks, and the review page lists the entries so they can ask. Whether the cut clauses and the sentence of what is there stop a generator from drawing the thing is UNTESTED beyond the one film that showed the fault.
