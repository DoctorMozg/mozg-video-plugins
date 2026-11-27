# Assets and plates

<!-- toc:start -->

## Contents

- The asset record
- Plates by kind
- A brief the picture can satisfy
- What the exporter adds
- Dependencies and the making order
- Look plates
- Views of a place
- Where a plate goes
- Files of the user and the library
- Library plates and a new state
- Face views
- What the checks read
- Hand-over to the plates

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

## The asset record

```json
{"id": "baker-ref", "kind": "character reference", "subject_id": "baker", "priority": 1, "source": "generate",
 "brief": "The baker, full figure, facing the camera, centred on a plain grey ground: male, early 40s, short dark hair under a paper cap, flour-white apron over a grey shirt, guarded and tired. Only the subject on a plain ground, no props, text, captions or labels. One single uncropped image filling the whole canvas edge to edge."}
```

| Field        | Holds                                                                                             |
| ------------ | ------------------------------------------------------------------------------------------------- |
| `id`         | a short token, unique among the assets                                                            |
| `kind`       | a short noun phrase that reads after 'the': `location plate`, `character reference`, `photo`      |
| `source`     | `generate`, `user` or `library`                                                                   |
| `subject_id` | the character, look, location or prop the picture shows                                           |
| `brief`      | for `generate`, the description of the picture; for `user` and `library`, what the file shows     |
| `priority`   | a whole number; the exporter writes 1 for a plate that sets none, and the contract examples set 1 |
| `depends_on` | the assets whose finished picture this one starts from                                            |
| `file`       | `user` and `library` only: the path of the file, relative to the folder of the package            |

A `generate` asset has a `brief` and no `file`. A `user` or `library` asset has a `file` and no need of a `brief`. Either mistake stops the export, and `dramakit check <package> --stage bible` reports it now as CHR-014, an error that takes no waiver (2026-10-29): `The asset 'peel-ref' is to be generated and has no brief, which is its prompt.`, `The asset 'peel-ref' is to be generated and names the file 'assets/peel.png'; only an asset the user or the library gives names a file.`, `The asset 'peel-ref' comes from the user and names no file.`

`kind` is inserted into a sentence: the exporter writes `Image 1 is the location plate of Fishing harbour, used only for the layout, materials, colours and light of the place` for a parent; the words after `used only for` follow from the kind (a face view, a first frame, a character, a location or a prop sheet each have their own, any other kind `what it shows`). A phrase that cannot follow 'the' breaks the sentence.

`subject_id` is what puts the picture into a shot. The exporter sends a shot the assets of every subject the shot shows, and an asset with no `subject_id` goes to no shot: on a copy of the worked example with the subject removed from `baker-ref`, the plan still held the request for the plate and the shots sent only the place and the prop (2026-10-29). The plate would have been paid for and never used. CHR-016 now warns: `Asset 'baker-ref' is to be generated and shows no character, look, location or prop, and no asset starts from it, so no shot is sent its picture.` An asset that another asset lists in `depends_on` is not flagged: its picture is the start of that asset.

A first frame is the one picture made for a moment rather than a subject: kind `first frame`, no `subject_id`, `depends_on` the plates it is drawn from, and a `brief` of the frame the take opens on. `drama-shots` names it in the shot it opens (`first_frame`); a frame that no shot opens on is flagged by CHR-016 once the shots are written, and a frame that names a subject by SHT-056 (`drama-shots`, `references/inserts.md`, 'A face that speaks or sings'). Its prompt keeps the people, places and objects of its plates as designed and composes them into the moment of the brief, and where the brief changes a pose or a state (a figure crouches, a wall has burst) the brief wins; the plates themselves stay as they are, a frontal figure on grey, a place whole. Whether the image model lets the brief win against its plates is UNTESTED.

A last frame is the picture a take ends on: kind `last frame`, no `subject_id`, and a `brief` of the frame the take lands on. `drama-shots` names it in the shot it closes (`last_frame`, `references/cutting-and-takes.md`, 'A take that ends on a picture'). Its `depends_on` decides how it is drawn. With the shot's own first frame first, it is an edit of that frame: the prompt asks to keep the place, light, framing and people of Image 1 and change only what the brief changes, so the brief names the change and nothing else. With plates, it is drawn like a first frame, composed from them. A shot may also end on the first frame of the next shot, and that frame is drawn once, as a first frame. The edit sentence is the plugin's own and UNTESTED.

A photo the user gives to be the starting point of one plate has kind `source photo`, `source: user` and a `file`, and the plate drawn from it lists it in `depends_on`. It may name the subject it shows, but the exporter sends it to no shot: a photo of a character kept as `character photo` goes with every shot of that subject, and ten of them fill a generator's picture limit. Only the plates that name a source photo take it as their edit input. CHR-016 flags a generated source photo that no asset starts from. A prop plate whose brief or prop spec names a printed item (printed, a card, a licence, a ticket, a document, a page and the like) and whose brief forbids text, captions or labels is not an edit: the exporter draws it from the brief's words alone and sends no photo, because an edit copied the item with its lettering (UNTESTED beyond one case). Every prop plate ends with the words that forbid text, so the printed item is what decides; a car or an animal from a photo stays an edit. It says so in an export note. Write such a brief as a full description that stands without the photo; a clause such as 'like picture 1' is cut from the prompt. An edit of a copy of the photo with its printed lines blanked came out right once (UNTESTED beyond it), but no field of the package marks a file as blanked, so keeping that edit means pointing the exported request at the blanked file by hand.

## Plates by kind

One plate is one picture of one subject. The style line is not written into a brief: the exporter appends it to every plate prompt (next section), and a copy in the brief puts it in twice. CHR-017 warns about the copy, with a mechanical fix.

| Kind of plate | The brief says                                                                                       | The brief leaves out                              |
| ------------- | ---------------------------------------------------------------------------------------------------- | ------------------------------------------------- |
| character     | full figure, facing the camera, neutral pose and expression, plain ground; the anchors word for word | props in the hands, a scene, any event, any light |
| look          | as the character, with the `outfit` of the look (and its `hair`) in place of the anchor words        | the outfit of the anchors or of another look      |
| location      | the place empty; the `spec` and the `lighting` word for word, each source of `light` from its side   | people, action, light of one moment               |
| prop          | one object alone on a plain ground; the `spec` word for word, with the angle                         | hands, a scene, any light                         |
| user photo    | in `brief`, what the file shows (the plate is the file)                                              | everything the file does not show                 |

Seven rules sit under the table. Each is measured or sourced.

1. **Frontal first.** A character plate is a frontal portrait on a neutral ground in a neutral pose. The later shots read a plate as the frontal picture, so a three-quarter canon would mislead frontal shots. A second angle is a second asset and is added only when shots need it. A shot that stages the character facing away (`staging`, `facing` `away`) needs one from behind, since a frontal plate shows no back (UNTESTED); the beats show the need, or `drama-shots` hands it back. Its brief carries the anchors like the first, and it joins every shot of the character ('Where a plate goes').
1. **The anchors win.** Where the anchors and any other description disagree on sex, age, hair, outfit, base expression or build, the anchor holds, because every later shot repeats it word for word (CHR-009). A look is the one exception, and it is declared (`references/cast-and-names.md`, 'Looks').
1. **The spec wins on places and props.** The `spec` of a place or a prop goes into every shot prompt, so the plate repeats it word for word (CHR-018). `fal-assets` (plugin `fal-media`, reference `plates.md`) says it as 'copy descriptions word for word': a paraphrase is a different subject to the model.
1. **No transient state.** A temporary pose, a wound, a held object or light of one moment baked into a plate leaks into every frame that cites it. The exporter lights a character, a look or a prop plate evenly (next section), so its brief names no light; a location plate keeps the `lighting` of its record, which holds in every shot of the place. CHR-019 reads the briefs as well as the records, but only for the words of its list, so the rest are read by hand (`references/cast-and-names.md`, 'The state test').
1. **Hold the empty frame, in positive words.** On a character or a prop plate the clause that keeps the subject alone on a plain ground is stated, because a plate that loses its clauses comes back standing in a street. `nano-banana-pro` has no negative channel, and a negation that names a defect can draw it, so the clause says what is there. The clean-sheet clause of `fal-assets`, `only the subject on a plain ground, no props, text, captions or labels`, is the form of the worked example. A place plate gets its clause from the exporter (next section), which holds the place empty of people, props and anything lying on the ground, so its brief does not write one. A plate with a parent has no plain ground either: its brief says how the subject sits in the parent's picture (next section).
1. **One picture filling the frame.** The plate ends with `One single uncropped image filling the whole canvas edge to edge`, which `fal-assets` gives to stop contact sheets and borders. The ratio is not written: the exporter gives every plate the aspect ratio of the brief and the resolution of the profile (9:16 and 2K in the worked example, `dramakit data show profile nano-banana-pro@1`).
1. **No text.** A readable label is copied into every shot that cites the plate. Signs and captions stay out of the brief (CHR-006 keeps them in the place anyway). The label of an ad's product is the exception: its plates are photo edits that keep it ('An ad's product' in `places-and-props.md`).

> Source: earlier pipeline of the same author: the image-prompt-writing prompt, its rules for reference plates. English, paraphrased. Edits: the media plate kind and the paragraph on tool calls are dropped; the incident reference is dropped; 'reference portrait' becomes 'plate'.

> Source: `plugins/fal-media/skills/fal-assets/references/plates.md` of this suite, read 2026-10-28. English, paraphrased. Edits: the film ratio and the clean-sheet and fill-the-frame clauses are taken as they stand; the third-party tip of 3 to 5 references per subject is left out because it is UNTESTED.

## A brief the picture can satisfy

An image model draws what the brief says, so a brief that cannot all be true draws something that is wrong. Eight checks by hand, run on every brief of an asset before the gate and on any frame or take that is briefed in words. None is scripted: CHR-025 reads sizes, and no check reads these words. They are the plugin's own reading of a live run of 2026-11-01, in which a prop was drawn at twice its size, an upright object had nothing to hold it, fallen fragments came as large flat panes and a landmark of another city stood behind the place; the eighth comes from a first frame of a person before a mirror pane (one film, nano-banana-pro, 2026-11-01), which was drawn with their own reflection in the glass in place of the figure the brief meant, and was right at the second draw once the brief said who the glass shows. The list is UNTESTED as a list, and the eighth rests on that one case.

1. **A size the brief can keep.** The words of size in a brief agree with `size_cm`: a prop of 60 cm is not 'a metre-long shard', and where the record states the size the brief adds none of its own.
1. **Say what holds it.** Something that stands, leans or hangs has what it stands on, leans against or hangs from named: 'wedged upright between two floor tiles', not 'standing'. With nothing named it is drawn floating or held by nothing.
1. **Fragments are pieces, not panes.** What breaks is briefed as pieces of a stated size ('palm-sized shards across the floor'), never as a smaller copy of the whole.
1. **A landmark belongs to the named place.** A skyline, a bridge or a tower in a brief belongs to the place the location names; a landmark of another city is drawn as it is and breaks the place in every shot.
1. **One camera point.** The brief describes the picture from one place, not 'seen from the street and from the roof'.
1. **Light from the place's own sources.** The light comes from the sources that the `lighting` of the place names, a lamp or a window; a brief does not add a sun to a cellar. Where the place lists them in `light`, a location plate is seen from camera side `a` and says each source from its side in those words, `the lamp hangs above, the cold blue window on the left`, since the takes and the judge read the sides from it (`references/places-and-props.md`, 'The sources of light and the close detail'). UNTESTED on fal.
1. **Never write both sides of a contradiction.** 'The whole face clearly seen' beside 'the face in deep shadow', 'a closed door' beside 'steam leaving the open door': a shot that needs both is two shots. A frame whose face is kept out of the picture on purpose says so in the staging (`face`, `drama-shots`, `references/fields-and-export.md`), and its brief does not ask for the face; the exporter then adds no framing and no light on it.
1. **A reflection says who is in it.** For a mirror, a glass or any reflecting surface the brief says who or what the surface shows, how much of them, and that nobody else is in it: 'on its surface, framed by its steel edges, the second man from the chest up; he is the only figure in the glass'. Without it the surface shows the nearest person, who is usually the one standing before it. That wording drew the right figure at the second draw of the case above; as a cure for other surfaces and other models it is UNTESTED.

## What the exporter adds

A plate prompt is five parts in this order: the pictures it starts from, the brief, a sentence on the size of each sized prop the picture shows, the style line and a closing sentence: for a character, a look of a character or a prop one that lights the subject evenly, for a location one that holds the place empty (`dramakit data show profile nano-banana-pro/prompt_parts`; the order of the pictures, the brief and the style line is measured on 28 recorded requests, the size and light sentences are UNTESTED). The size sentence stands next to the brief it qualifies; a prop plate gets its own size alone, a first or last frame the sizes of the props of its shot against the first person of the shot who has a height (`references/places-and-props.md`, 'Sizes and heights'), and a plate of a character or a place none. From the worked example, on 2026-10-28, and the contract example, on 2026-10-29:

```text
bakery-plate  (no parent):
  Empty night bakery kitchen: small bakery kitchen with a wide brick oven with a dial timer, a floury wooden bench, an iron hook on the brick wall and one hanging lamp. One warm lamp, flour in the air, a cold blue window. One single uncropped image filling the whole canvas edge to edge. Warm lamplight and drifting flour against one cold blue window, photographed like a quiet indie drama.

fisherman-ref (parent harbour-plate, contract example):
  Image 1 is the location plate of Fishing harbour, used only for the layout, materials, colours and light of the place. Keep these as the pictures show them. The fisherman on the same pier, full figure: male, late 50s, short grey hair under a dark wool cap, yellow oilskin coat, dark trousers, rubber boots, calm and weathered. Soft dawn light and low mist, muted blues with one yellow accent, photographed like a calm documentary. Light the subject evenly with soft, neutral light and faint shadows; any other lighting in this prompt belongs to the scenes, not to this plate.
```

Since 2026-11-01 a location plate such as `bakery-plate` ends with one more sentence: `Only the place itself: no people, no props, nothing lying on the ground, no text, captions or labels. Any object, creature or effect the style names belongs to the scenes, not to this plate.` In a live run of that day, four place plates under a style line that named a prop and two effects came back with the prop and the effects lying in them; redrawn with the first sentence and a line cut to light and colour, all four came back clean. The two changes were made together, and the second sentence is UNTESTED.

A first frame or a last frame that shows a face has more: the framing named by body part, the anchors of its people, a line that lights the faces, and the face view that fits the shot among its start pictures. They are told with the exports in `drama-package`, `references/exports.md`, 'The face of a first frame and of a take'; the framing is measured on one frame and the rest is UNTESTED.

The style line reaches every plate and every shot, so it names medium, light, palette and texture and nothing that stands in a picture. CHR-024 warns when it names a character, a location or a prop of the package; on a copy of the contract example whose line read `... low mist on the small blue boat ...` it printed `The style line names the prop 'boat', and the plan adds the line to every plate and shot prompt, so it would be drawn into every picture.` (2026-11-01). An effect such as sparks is no record, so CHR-024 cannot see it. CHR-026 reads the line for generic place, era and object words, sparks and shattered glass among them, and for edit words such as 'hard cuts' (`dramakit data show family style_words.setting`, and `style_words.edit`); a setting word is an error on H3 and H3 Max and a warning elsewhere. A word neither list holds is still judged under CHR-010 ('references/judgement.md').

A plate that redraws a person from a picture of that person, such as a character plate made from the character's sheet, a look plate or a face view, gets the style line less each clause that names a colour (`dramakit data show family style_words.colour`). The palette belongs to the scenes, and an edit can drain the person's own colours toward it: a character plate made by an edit under a near-monochrome line kept 8 % of the saturation of its sheet (n 1). That leaving the clause out keeps the colour is UNTESTED. A place plate, a character drawn new from a place plate, and a first or last frame keep the whole line. The whole clause goes, medium words included, so a line that gives its colours a clause of their own ('paper-cut look, teal and orange') loses nothing else.

Two edits follow. The brief of a child says how the subject sits in the parent's picture ('on the same pier'), and no brief ever holds the style line. A plate with a parent goes to `fal-ai/nano-banana-pro/edit`, a plate without one to `fal-ai/nano-banana-pro`.

## Dependencies and the making order

`depends_on` lists the assets whose finished picture a plate starts from. Two uses are sound.

- **A wide outdoor view, then a subject in it.** `harbour-plate`, then `fisherman-ref` with `depends_on: ["harbour-plate"]`: the chain passes on the parent's state, which holds on wide outdoor views.
- **A picture of the user, then a plate made from it.** `oven-photo` (`source: user`), then `bakery-plate` with `depends_on: ["oven-photo"]`. The exporter sends the file itself, as an `@file:` entry whose path is read from the plan file (`@file:../Refs/oven.jpg` for a plan written beside the package, with the photo in `Refs/`), and the plate request carries no dependency (probed 2026-10-29).

A third use, the plate of a look made from the plate of its character, is the plugin's own choice and UNTESTED against the model ('Look plates').

A chain collapses on interiors and close shots, so there the parent is dropped and the view is described in words. A parent shot as a model on a stand drags the stand into the child. Both are recorded in `fal-assets` from fixture runs. In the worked example, an interior, no asset has a parent.

The graph is acyclic and the parents are real assets (CHR-013, an error that takes no waiver). The exporter orders the plates thus: the first waiting plate whose generated parents are all made, the order of the package breaking ties; a parent that is a `user` or `library` asset counts as made. A child listed before its parent is still exported after it (probed 2026-10-28). Two defects are errors at `--stage bible` (2026-10-29), each told at the `depends_on` that causes it: `The assets 'bakery-plate', 'baker-ref' wait for one another, so none of them can be made first.` for a cycle, printed at every `depends_on` of the circle, and `Asset 'baker-ref' depends on the asset 'nope', which the package does not have.` for a parent that is no asset. The export refuses the same two.

## Look plates

A look of a character who has a plate gets a plate of its own (CHR-023): an asset whose `subject_id` is the id of the look and whose `depends_on` lists the plate of the character. The chain keeps the face that is already drawn and changes the clothes. The brief is the brief of the character plate with the `outfit` of the look in place of the anchor outfit, and the `hair` of the look in place of the anchor hair when the look sets one; the other anchors stay word for word, and, like any brief with a parent, it says how the subject sits in the parent's picture.

```json
{"id": "ben-wedding-ref", "kind": "character reference", "subject_id": "ben-wedding", "priority": 1, "source": "generate", "depends_on": ["ben-ref"],
 "brief": "Ben in his wedding clothes on the same plain grey ground, full figure, facing the camera: male, late 20s, short fair hair under a green knitted hat, navy suit over a white shirt and a yellow tie, nervous and warm."}
```

The export makes the plate of a look an edit of the plate of the character, and its inputs sentence keeps the person and takes the clothes from the brief: `Image 1 is the character reference of Ben, used only for the face, hair, build and clothes of the person. Show the person from Image 1 dressed as this brief says; their clothing from Image 1 is not used. Ensure the features of the person from Image 1 remain completely unchanged.` A look that sets `hair` takes the hair from the brief too: `Show the person from Image 1 dressed and with their hair styled as this brief says; ...` The plate is lit evenly like any character plate (2026-10-29).

Two checks read a look plate. On a copy of `harbour-morning` with `ben`, his look and a plate for each, they printed these (2026-10-29):

- CHR-009 holds the brief to the anchors with the outfit of the look in place of the anchor outfit. A brief that kept the overalls printed `The brief of asset 'ben-wedding-ref' does not repeat the identity anchors of 'ben' in the look 'ben-wedding' word for word: outfit 'navy suit over a white shirt and a yellow tie'.`, with a mechanical fix.
- CHR-023 asks for the plate and for its parent. With `ben-ref` and no plate for the look it printed `The look 'ben-wedding' of 'ben' has no plate of its own, though 'ben' has the plate 'ben-ref'.`, and for a look plate that lists no plate of Ben, `The plate 'ben-wedding-ref' of the look 'ben-wedding' is not made from a plate of 'ben'.`

### An identity master

A character whose face has to hold across looks names one picture as the master of it: an asset of kind `identity master` whose `subject_id` is the character, either the photo the user gives (`source: user`) or a face sheet generated from that photo. The first such asset of the character is the master. A look plate of that character lists the master in `depends_on`, with a picture of the garment (kind `garment`, `subject_id` the look) or none and the clothes in words, and never a photo of the person in the outfit and never the plate of another look: every step of an edit chain moves the face a little, and one master keeps every look on the same face. CHR-028 warns for a look plate that lists a given picture of the person that is not the master, or the plate of another look; a character with no master is not checked. All of this is UNTESTED against a finished film.

The exporter acts on the master in three places. It writes `shows.people[].identity` on every request that shows the person, the master itself excepted, as the `@file:` or `@ref:` marker of the master, so that the face check compares with it and not with the plates the request sends, and the request waits for the master when it is drawn. It sends the master first among the person's pictures. On an H3 take that sends references, the master is the picture used for the face, hair and build, and a look plate beside it is used only for the clothes and its face is not used. The inputs sentence of a look plate then reads `Image 1 is the identity master of Ben, used only for the face, hair and build of the person. Image 2 is the garment of Ben, used only for the cut, colour and material of the clothes. Show the person from Image 1 wearing the clothes from Image 2 as this brief says.`

A look of a character who has no plate needs none, and CHR-023 does not ask: its clothes reach the shots as words from the record. A photo of the person in that look that the user supplies, declared with the look as its `subject_id`, stands in place of the plate and needs no parent. It is a photo of a person, so the question about the face comes first, and SHT-022 warns once for the character and that photo, at its place in `assets`, naming the shots that name the look (`references/likeness-and-cast-design.md`).

## Views of a place

A place has one plate, drawn from one point, and every shot there is sent it as its setting. A shot staged from the other side of the room, or close on a booth, is sent a picture of the wrong view, and the take may open on that view before it cuts to the planned one (4 of 11 takes of one live episode, H3 Max, 2026-11-07, where the plate was the only picture of the place; the cause is UNTESTED). So a place that a scene stages from more than one side, size or angle gets a plate for each of those views, planned here and drawn as an edit of the base plate.

```json
{"id": "booth-view-b", "kind": "location view", "subject_id": "office", "source": "generate", "depends_on": ["office-plate"],
 "place_view": {"side": "b", "size": "medium", "angle": "eye", "faces": "the booth by the far wall"},
 "brief": "The same office from the far end, the booth by the far wall in the middle of the picture."}
```

- **The establishing wide first.** The base plate is the establishing wide from side `a` at eye level, and it may carry a `place_view` of its own; the other views are its children, so they keep its walls, fittings and light.
- **One view for each camera the scene needs.** Read the beats of every scene in the place: a beat that crosses the line of action, closes on a fitting (a booth, a desk, a door) or looks down from a height asks for the view of that side, size (`wide`, `medium` or `close`) and angle (`eye`, `high` or `low`). `faces` says in words what the view looks toward. The shots are not written yet, so the list is a plan: `drama-shots` names the view of each shot and hands back a shot that wants a view the bible lacks.
- **A view is a place, not a scene.** Its brief is the brief of the base plate seen from another point: the view's own words (what it faces, what is near and far); the exporter drops the place's whole `spec` and `lighting` from a view's prompt where the brief repeats them word for word, since a part the view does not face (a cabin in an apron view) would be drawn into it and the base plate is the reference for the light, no people, no props lying about, the same light, written as a full description of what the camera sees in layers (the ground and the far end, the fittings in the middle, what is nearest). The exporter makes the view from that text, with the base plate as a reference and not as the picture to change: the request stays on the edit endpoint because the plate must be an input, but the prompt opens with the camera and the framing in words (where the camera stands, what fills the middle, what is near and what is far), then names Image 1 as the reference for the materials, fittings, colours and light of the place and says that this is a new picture with a framing, camera position and distance of its own. On side `b` it adds a line that left and right in the description are as seen from side `a` and swap from this side, since a brief that says benches on the left would otherwise pin the base view. That a reference keeps the fittings of an interior across views is UNTESTED; the chain collapses on interiors ('Dependencies and the making order').
- **A view lit differently from its place.** A place has one `light` and one `lighting` for all its views, so a view that faces the outdoors (an apron, a street, a terrace) of a place lit indoors would be drawn and staged under the lamps it does not show. Give that view `place_view.light`, optional words for how it is lit (`flat overcast daylight`): in the plate of the view and in every take staged from it they replace the lighting of the place and the sources in its `light`, and the plate is then a reference for materials, fittings and colours only. A view without one keeps the light of the place. SHT-093 flags an outdoor view that names none under an indoor light. That a view drawn with its own light keeps it in the take is UNTESTED.
- **Did the view move?** `dramakit plates compare BASE VIEW` correlates the two picture files on a 32 by 32 grid of grey pixels, as they are and with the base mirrored (ffmpeg, no model), and prints `unmoved`, `mirrored` or `moved`; it exits 1 when the view did not move and 0 when it did. Run it on a view as soon as it is fetched, before shots are staged from it. On the two views of the 0.16.0 live check it printed `unmoved` (correlation 0.98) for the medium view and `mirrored` (0.997) for the wide one, and an unrelated picture came out at -0.36. The threshold of 0.9 is the plugin's choice from those three pairs: how a view that did move correlates is UNTESTED.
- **What was measured.** Edits of the base plate moved the camera in none of five tries (nano-banana-pro/edit): in 2026-11-07 the close low view moved once in three, with side `b` wide as the base again and side `a` medium as the base mirrored; on 2026-11-08 the camera-first prompt gave the base again for the medium view and the base mirrored for the wide one. The prompt described above, which asks no camera move of an edit, is UNTESTED: no plate has been made with it yet.
- **Only places.** A view is `place_view` on an asset whose `subject_id` is a location; a character has face views instead ('Face views').
- **A series.** `dramakit series plates add <file> --subject <place> --state <state> --view <name> --parent <base plate> --side a|b --size wide|medium|close --angle eye|high|low --faces "<words>"` records the view in the library; `series cast` copies it to the episode with the other plates of the place. The four words are given together or not at all.

## Where a plate goes

All assets of a subject go to every shot that shows the subject, in the order of the package, the place first (on an H3 generator the people come first, so that the face comes from the first picture). A face view is no asset of this kind: it goes only to a shot that stages the character turned to its side ('Face views'). On a copy of the worked example with a second baker plate, `baker-side`, shots `s01`, `s02`, `s04`, `s05` and `s06` each sent the place, `baker-ref`, `baker-side` and, where the prop is in frame, the peel, while the shot without a character sent the place alone (2026-10-29). The prompt then reads `The baker's identity comes only from @Image2 and @Image3`. A second plate is therefore not free: it joins every shot of its subject, and two plates that show the subject differently pull the picture two ways.

A shot that names a look sends the plates of the look in place of the plates of its character. On a copy of the contract example with Ben in the `ben-wedding` look, `s02` sent the place, the plate of the fisherman and `ben-wedding-ref`, and not `ben-ref` (2026-10-29). A look with no plate of its own sends the plates of the character, and the prompt then adds the clothes to what is not copied from them: `do not copy the clothes, pose, background or lighting from it.` The look plate is what holds the clothes across the shots that name it; without one they rest on the words of the look alone, which is UNTESTED against the model.

## Files of the user and the library

An image the user supplies is a `source: user` asset with a `file`, a path relative to the folder of the package (`../Refs/oven.jpg` for a file in `Refs/` of the film). A file from the library of the user is `source: library`, the same way. The bible does not copy, move or open the file, and it does not upload it: `fal-assets` and `fal-plan` ask before a file leaves the machine, since an upload is public. CHR-014 looks for the file only when the check runs with `--files`, so that is the form to run once such an asset exists. A picture of a person is the case in `references/likeness-and-cast-design.md`.

A plate that a generator drew and that is kept, such as one judged good in an earlier run and pinned so that a new export does not draw it again, is a `source: user` asset with its `file` and `generated: true`. The likeness check (SHT-022) then reads it as the generated plate it is, not as a photograph, unless its `depends_on` chain reaches a real photo, a `user` or `library` asset without `generated`: a plate drawn from a photo keeps the face of the photo, and the warning names that photo. Without the field, a kept plate of a character is read as a photograph, and SHT-022 warns once for the character and the plate, naming the shots that show the character.

A `brief` on such an asset says what the file shows, in a line, for the reader of the gate. The exporter does not copy it into a prompt: with `subject_id` set to `bakery`, the plate made from `oven-photo` read `Image 1 is the photo of Night bakery, used only for what it shows`, and without it `Image 1 is the photo, used only for what it shows.`, and nothing more of the brief either way (2026-10-29).

A photo of a person that cannot stand as the plate (a helmet, dark glasses, a far figure, a cropped frame) feeds a clean base plate instead. The photo stays a `source: user` asset with no `subject_id`; the base plate is a generated asset whose `subject_id` is the character, whose `depends_on` lists the photo and whose brief is that of a character plate, anchors word for word. The shots then send the base plate and not the photo: on a copy of the contract example with a photo behind `fisherman-ref`, the plan made the plate an edit of `@file:../Refs/fisherman.jpg`, and `s02` and `s03` sent the harbour plate and `fisherman-ref` as their pictures (2026-10-29). The exporter tells the model to keep what the photo shows, so whether a helmet or dark glasses go is UNTESTED.

The likeness flag stands for the base plate, because it is made from a face (`references/likeness-and-cast-design.md`). SHT-022 reads a character whose own asset is the file of the user: on that copy `--group vocab` printed `no findings` for the base plate and one warning for each shot of the fisherman once the photo carried `subject_id: fisherman` (2026-10-29). The check stays silent on the base plate, so the likeness line of the gate message names it, and whose face the photo shows is asked before the photo is declared. The base plate exists to make the photo usable before any request; after a refusal it is not made again to slip past the filter (`references/likeness-and-cast-design.md`, 'After a refusal').

## Library plates and a new state

In an episode of a series, `dramakit series cast` adds one asset per library plate of the state a subject is in over the episode's story days: `source: library`, the plate's `file` as a path from the package, `plate_id`, and an `id` equal to the plate id; a face view keeps its `view`. A plate of a character who is no real person carries `generated: true`; a plate of a real person is read as the photo it was drawn from, so SHT-022 weighs its likeness. At a flashback day the plates of the earlier state are the ones copied. A library plate is made already: it is never re-briefed or drawn again here, and a parent that is a library asset counts as made ('Dependencies and the making order'). An asset of the episode's own under the id of a library plate is refused by the cast run.

A new look or state of a series subject (a coat torn from this episode on, a hat sliced off) is a proposed state, not a new design. Its plate is a generated asset whose `subject_id` is the subject, whose `depends_on` lists the plate of the state or look it changes (the library plate, or the plate of the look the shots wear), and whose brief is that plate's brief with only the change written in. It exports as an edit of the parent plate, the way a look plate does ('Look plates'), and `fal-assets` makes it as an edit from that parent. Drawn from nothing, the subject would be a different person to the model.

The brief says the change as what is there now, in the words of the state's `changes` (`a black bowler hat sliced flat across the crown, the cut edge clean`), and never as an absence (`without the crown`): an image model told what to leave out tends to draw it, which is UNTESTED here. CHR-031 flags an absence word and a brief that holds none of the words of `changes`. The state itself enters canon through the episode's `series_delta`, and the entry names its plate: `plate` is the id of that asset. The package is refused when `plate` names no asset, an asset of another subject, or one that depends on no plate. From the shot after `at` the exporter sends this plate in place of the plate of the old look, and the shot at `at` keeps the old plate and states the change as its ending; the kept plate joins the series library when the episode closes (`drama-series`). The wording is read against the state the `series_delta` starts: CHR-009 accepts the words the state sets for an anchor (its outfit, hair, base expression or build) in place of the anchor, and CHR-019 does not tell again a state that the state's record names, so the brief repeats the anchors the state leaves alone. Those rules read the delta only once it is in the package file, so write the started state into `series_delta` when the plate is briefed, not at the package stage.

## Face views

A face sheet is one kept picture of a character with several faces on a grid: usually a row of turns (front, three-quarter, profile) and a row of expressions. A shot sees one angle of a face, so the sheet is cut into one picture for each angle, and the exporter sends the one that fits the shot beside the other pictures of the character.

The sheet is a kept file before it is cut: `source: user` or `library`, a `file`, `generated: true` when a generator drew it, and the `subject_id` of the character. A sheet that is still to be generated is drawn through `fal-assets` and kept first; the command refuses an asset that has no file. Open the sheet and look at every panel before naming it: a panel named for an angle it does not show sends the wrong face to every shot that asks for that angle, and the command cannot tell.

```text
dramakit faces crop <package> --asset fisherman-ref --grid 2x4 --views front,three_quarter_left,three_quarter_right,profile_left,,,,
```

`--grid` is rows by columns. `--views` has one entry for each panel in reading order, row by row from the top left, and an empty entry skips a panel, as for the row of expressions. The names are `front`, `three_quarter_left`, `three_quarter_right`, `profile_left` and `profile_right`. Left and right are the way the face points on the screen, as with `facing`: a face that looks toward the left edge of the picture is `three_quarter_left`. A view the sheet does not draw is left out of the list; the others are cut.

Each named panel is cut with 1 % of it dropped on every side, which loses the gutter lines a generated sheet has, and written to `<film>/media/plates/<sheet>-<view>.png` as a PNG without the metadata of the sheet. An asset follows the sheet in `assets` for each file: kind `face view`, `source: user`, `generated: true`, the `subject_id` and the `depends_on` of the sheet, the `view` and the `file`. The package is written once, and sealed anew when it was sealed. On a 800 by 400 test sheet with this call the command printed (2026-11-01):

```text
harbour-morning: cut 4 face views out of fisherman-ref
  front: ../media/plates/fisherman-ref-front.png (196x196)
  three_quarter_left: ../media/plates/fisherman-ref-three_quarter_left.png (196x196)
  three_quarter_right: ../media/plates/fisherman-ref-three_quarter_right.png (196x196)
  profile_left: ../media/plates/fisherman-ref-profile_left.png (196x196)
tail.provenance was made again for the new files
```

The command writes nothing and exits 2 when the asset has no file or shows no character, a file or an asset of a new name exists already, the list has not one entry for each panel or names a view twice, a panel would be under 16 pixels, or `brief.film_folder` is missing or names no folder that exists. It never replaces a file: a view cut wrongly is removed (its file and its asset) and cut again. Whether the picture model keeps more of a face from a cut panel than from the whole sheet is UNTESTED.

The exporter chooses the view of a shot from `facing` and `turn` of the character in the staging of the shot (fields of `drama-shots`): the front for a face to the lens, the three-quarter or profile view of the side the face points to otherwise, the three-quarter view of that side where the sheet has no profile, and none for a face turned away or to the back, where the sheet stands alone. It sends the view beside the sheet to a first frame and to a shot that takes references, behind the other pictures and left out, with a line in the report, where the generator takes no more. Cut every view a shot may ask for, since a view that is missing is not made up from another angle. The table is in `drama-package`, `references/exports.md`, 'The face of a first frame and of a take'.

## What the checks read

Each defect below was put into the fixed draft of the worked example on 2026-10-29, the ones about looks into a copy of the contract example `harbour-morning` with a character `ben`, a look `ben-wedding` and a plate for each, and `dramakit check <package> --stage bible` told it before any export:

| Defect                                                          | Rule and severity                   |
| --------------------------------------------------------------- | ----------------------------------- |
| two records (a look included), or two assets, share an id       | CHR-012, error                      |
| `depends_on` names no asset, or the assets wait for one another | CHR-013, error                      |
| `subject_id` names no character, look, location or prop         | CHR-013, error                      |
| a plate to generate has no brief, or names a file               | CHR-014, error                      |
| an asset of the user or the library names no file               | CHR-014, error                      |
| the file of such an asset is not on disk                        | CHR-014, error, only with `--files` |
| an asset with no `subject_id` that no asset starts from         | CHR-016, warning                    |
| the style line repeated in a brief                              | CHR-017, warning, mechanical fix    |
| a brief that does not repeat the `spec` of its place or prop    | CHR-018, warning, mechanical fix    |
| the anchors missing from the brief of a character or look plate | CHR-009, warning, mechanical fix    |
| `brief.image_profile` missing, unknown or in another revision   | CHR-021, error                      |

An error is fixed in the package and takes no waiver. A warning is fixed or waived with the user's reason, and a mechanical fix is a line that the finding prints and that can be applied as it stands. CHR-018 prints one only for a spec with no state word; for a spec with one the fix is creative and sends the writer to CHR-019 first (`references/checks-by-hand.md`, 'What the stage check reads'). What no rule reads is a state word outside the list of CHR-019, in a brief or in a record: the state test finds it (`references/cast-and-names.md`). None of these waits for `drama-package`.

## Hand-over to the plates

Nothing is generated in this skill. After G2 and the script and the shots, `drama-package` exports the generation plan, `fal-plan` prices and orders it with the plates first, and `fal-run` makes them, with `fal-assets` as the guide for plates, voice lines and uploads. A plate that the user wants to see before the script is written is made through `fal-assets` after a plan is shown and approved; this skill never starts it.
