# Changelog

## Unreleased

## 0.49.1 - 2026-12-19

### Fixes

- Prevent raster imports from crashing on Python 3.14. ([#19](https://github.com/DoctorMozg/mozg-video-plugins/pull/19))
- Replace migrated scenes and stages atomically. ([#19](https://github.com/DoctorMozg/mozg-video-plugins/pull/19))
- Report encoder stalls during the final flush. ([#19](https://github.com/DoctorMozg/mozg-video-plugins/pull/19))

## 0.49.0 - 2026-12-03

- Animation takes keep their encoded frame count through export and editing, including at 23.976 fps.
- Render receipts record the source, assets and output hashes so export can detect stale takes.
- Stage comparisons can resume from saved rounds. Judge sheets report which frames they checked.
- A worked example shows how to composite transparent animation over a cut.

## 0.48.3 - 2026-11-30

- No change of its own.

## 0.48.2 - 2026-11-28

- No change of its own.

## 0.48.1 - 2026-11-28

- No change of its own.

## 0.48.0 - 2026-11-28

- No change of its own.

## 0.47.0 - 2026-11-28

- No change of its own.

## 0.46.0 - 2026-11-28

- `animkit takes export` writes generation-ledger 0.14.0.

## 0.45.0 - 2026-11-28

- No change of its own.

## 0.44.2 - 2026-11-27

- No change of its own.

## 0.44.1 - 2026-11-27

- `animkit stage probe` tests the camera against a solid's faces, not only its box: it is inside when a ray along each of the six axes first meets a face from behind, and a camera nearer a face than the near plane is a fault too. A camera within an open-topped box, a room or a shell no longer faults (one shot of one production rises out of a box with no lid, 2026-11-27); a card keeps the box test.

## 0.44.0 - 2026-11-27

- No change of its own.

## 0.43.3 - 2026-11-27

- No change of its own.

## 0.43.2 - 2026-11-27

- `animkit cut` takes two optional spec keys: a split's `upper_stub_r` keeps the upper sleeve round the elbow pin, so a bent forearm opens no notch, and `keep_largest` keeps only each part's largest connected region, dropping stray specks of ink from every sheet.

## 0.43.1 - 2026-11-27

- No change of its own.

## 0.43.0 - 2026-11-25

- `stage probe` measures a card by its drawing: a solid whose triangles pass within 4 mm of the card's plane on an opaque pixel is a `card_cross` fault naming the card pixel; the object the card stands against and its feet on their support are left out. `--every-frame` checks that on every frame of the take.
- `animkit stage scale STAGE --by K --out NEW` scales every length of a version 2 stage (placements, keys, sizes, the camera, keyed focus, lights, the ground); a point or spot light's intensity goes by the square, and a size below the stage's minimum is held there.
- `animkit stage cards TAKE --out FOLDER --feet X Y` turns an alpha take into a card's frames with `meta.json`, scaled and cropped to what any frame draws; `--centre-feet`, `--mirror` and a paper `--edge`.
- `animkit cut SPEC --out FOLDER` cuts a flat ink master on green into part sheets for `import --key`, with no image model: parts by seed points, grown over the shared outline, split at an elbow and capped under a joint.

## 0.42.6 - 2026-11-25

- No change of its own.

## 0.42.5 - 2026-11-24

- No change of its own.

## 0.42.4 - 2026-11-24

- No change of its own.

## 0.42.3 - 2026-11-24

- No change of its own.

## 0.42.2 - 2026-11-24

- No change of its own.

## 0.42.1 - 2026-11-24

- No change of its own.

## 0.42.0 - 2026-11-24

- 2D scenes and 3D stages follow one node rule: a stage object is a child of its `parent`, or of what it rests `on` or `against`, and moves, turns and scales with it, at a `position` with `rotate` `[pitch, yaw, roll]`; scene and stage keys hold absolute values. Readers take only version 2; `animkit migrate FILE` rewrites a version 1 scene or stage with the same poses and keeps `FILE.v1.json`.

## 0.41.2 - 2026-11-23

- No change of its own.

## 0.41.1 - 2026-11-23

- No change of its own.

## 0.41.0 - 2026-11-23

- No change of its own.

## 0.40.0 - 2026-11-23

- `animkit stage probe` tests whether two solids' triangles cross, with three-mesh-bvh 0.9.18 vendored from `contracts/three-mesh-bvh/`: an overlap warning between two solids stands only where their meshes cross (the message says so) or one's box holds the other's, so a round or irregular set piece whose box meets another's stays quiet. Cards keep the box test. `--json` lists the crossing pairs of each moment under `boxes`. Two copies of a 499k-triangle library mesh added 0.3 s to a probe moment (3.7 s against 3.4 s, RTX 4090, 2026-11-23).
- Faces that only touch count as crossing, so an object and its support usually appear among the crossing pairs; the probe still excuses an upright support pair.

## 0.39.0 - 2026-11-23

- Stage objects tilt: `pitch` and `roll` in degrees (-90 to 90, set or keyed) tip an object about its own x and z axes inside its yaw, about a `pivot` given as fractions of its untilted box (the base centre by default). The layout places the untilted box, so a hinged part stays on its mount while it turns.
- A stage object may set where its `scale` and `opacity` start, so something that appears later starts tiny or hidden on frame 0 and its keys ease from there; a toon outline is measured at scale 1, so an object that starts tiny keeps its line.
- `animkit stage probe` checks a tilted object against its own support too and skips the floats and sinks checks for it; `--json` adds `boxes`, each object's world box after yaw and tilt at every moment it checks.

## 0.38.1 - 2026-11-23

- No change of its own.

## 0.38.0 - 2026-11-22

- Stage objects take `keys` like the camera's (`at` or `offset`, `lift`, `faces` in degrees, `scale`, `opacity`), each field eased from its last value; the layout is solved on every frame, so what rests `on` or `against` a moving object rides with it. A card's `play` sets the start, rate and mode (`loop`, `once`, `hold`) of its drawings.
- `camera.focus` adds depth of field: a thin lens behind a 24 mm high frame with its focal length from `fov_y`, focused `on` an object, at a `distance` or on the target, with an `f_stop` and a `tilt` of the plane of focus; a camera key's `focus` pulls focus. One pass over the frame's depth keeps near and far apart, blurs a card by its figure, and spreads a blurred foreground by how much of each pixel it covers. Realistic focuses on the target at f/4 by default; miniature's tilt-shift is now the plane tilted -45 degrees at f/0.7, set by eye on one stage, replacing the 1.2 px blur by screen row; toon stays sharp; `"focus": false` turns it off. SwiftShader drew 24 frames of a 720x1280 stage in 32.9 s with it and 29.4 s without; the GPU showed no difference.
- A look with post effects tone-maps in its own last pass: three tone-mapped premultiplied colour, which drew a light rim around objects over a colour background, 1 px sharp and several px under blur.
- `animkit stage probe` checks every key time of an object or the camera besides the first, middle and last frames; at later moments it checks the layout of what moves and what rests on it, an object keyed to `lift` may float, and an entrance from off-frame is a warning naming its times.
- `stage-format.md` says that a `faces: "camera"` card turns to the camera on every frame; it said the camera's start.

## 0.37.1 - 2026-11-22

- A card draws GTAO's normal pass with its own alpha-tested shader; three's normal material has no map, so the card's whole rectangle occluded the wall behind it.
- A room environment defaults to `intensity` 0.5, an HDRI to 1: at 1.0 the sun of two calibration stages changed under 2% of the pixels by more than 10 grey levels; at 0.5, 52 to 81%, the frames about 15% darker. The toon look ignores the room.
- The stage judge's S6 counts a prop cut by the frame's edge, and S2 asks how far the camera stands and how big the objects are; 4 judge runs on two planted pairs, $0.31.
- The toon outline is 8% of an object's smallest side before its yaw, at most 0.025 m.
- `animkit stage render` prints its draw time and fps.
- SwiftShader is not bit-exact under parallel load either (antialiased card edges, up to 17 levels, 8 of 18 paired renders); the stage test compares frames within that noise and `anim-stage` says so.

## 0.37.0 - 2026-11-22

- 3D stage takes: the stage file and `animkit stage check|camera|probe|compare|judge sheet|judge record|render`, three looks (miniature, realistic, toon) on three.js r187, the `stage-judge` agent and the `anim-stage` skill. `takes export` and `takes manifest` read a stage file where they read a scene. The stage reads `EXT_texture_webp`, which every TRELLIS.2 GLB requires.
- `animkit stage camera` runs MoGe-2 locally on onnxruntime (`animkit doctor --fetch moge-2-vitl-normal`) or reads fal moge-3's intrinsics; on its test set the lens was off by a median of 4.7 degrees and up to 10 to 12; the height reads a tabletop as a room.
- Live calibration (2026-11-22, claude-opus-5-5, one Nano Banana 2.1 reference per look, 6 rounds each, 17 judge runs, $1.14): miniature 4 wins, realistic 4 wins, toon 3 wins; none of the three stages yet reads as its reference. Findings on the review queue: the room light drowns the sun, the judge does not count an object cut by the frame edge, the toon outline is too wide for small props. SSIM moved by at most 0.04 over every round of every look, so the compare metrics compare colour and tone, not layout.
- `stage probe` measures overlap, support and the camera on each object's box before its yaw, turned about its pivot: a wall turned 45 degrees raised overlaps and a camera fault that its geometry did not have.
- WebGL draws on the graphics card, with SwiftShader as a warned fallback (`$FFKIT_GL`); the shared renderer stops a render only when its encoder stalls.

## 0.36.2 - 2026-11-21

- No change of its own.

## 0.36.1 - 2026-11-21

- No change of its own.

## 0.36.0 - 2026-11-21

- Live replay of 7 takes of one cartoon episode with the new sheets (2026-11-21, claude-opus-5-5, 20 judge runs, $15.03): the word plate cut at the frame edge found by 2 of 2 judges (missed before), no text added in post called missing (0 of 8), the stale-prose major gone. Severity on new findings still varies between judges and after a camera-only reframe, and Q6 can still fail a beat that the art simplified.

- `judge sheet` gives each text-carrying part (a `text` part, or art or a swap with `<text`) a mask pane in the existing mask pass, and a frame line says "check: slip, which carries text, runs past the left edge" when the part's box touches a border of the picture; sheet.json frames carry `checks`. The anim-judge opens every checked frame. A cut word ("EFUND" for REFUND, 2 judges, one series) passed both judges' reading of the frame. Each text part adds one pane to the mask render, which is as wide as its panes side by side.

- `judge sheet --at FILM_S` (with `--package`) says where the take starts in the film and lists the package overlays that overlap it, in take seconds, under `## Added in post`; sheet.json gains `post` and `film_start_s`. Text, captions and bubbles laid on in post were judged missing from the take (3 takes of one series). `--facts FILE` adds design facts and owner rulings under `## Design facts and rulings`. Previous rulings are not carried into a sheet, so each judge stays independent.

- `anim-judge` rules: items added in post are never a finding by absence, design facts are not findings, two script passages that disagree fail neither, a right-to-left line is read right to left (side and order findings minor unless a zoom shows them), and a bubble or caption over a speaker's eyes or mouth is major. `anim-render` names the flags and a frames-only sheet of the composited cut.

- `judge sheet` opens a holder whose art is groups alone (`<g/>`), counts a part's `image` as drawn, and divides the shoulder dot's radius by the static `scale` of the arm and its ancestors. A world root of `<g/>` kept every figure out of the zoom grids (43 of 82 sheets of one series had none), and a bot scaled 0.1 under a world scaled 1.3 got a dot of a third of a mask pixel.

## 0.35.0 - 2026-11-21

- No change of its own.

## 0.34.0 - 2026-11-20

From a sweep of 2026-11-20 (n = 9 productions) and bugs found in two series the same day.

- `animkit takes manifest` takes a folder in place of a take and picks the newest `SHOT…-vN` or `_tN` take in it, reads `--stems FILE` (a JSON list with `gain_db` and `duck_priority`), and writes `project.series` from `--series ID --episode N` so that ffkit render files the episode in its series folder. Four productions (2026-11-17 to 2026-11-20) picked the newest take and edited levels by hand, around this command or instead of it.
- `--stems FILE` also passes the stem processing fields of assembly-manifest 1.7.0 (`target_lufs`, `filter`, `trim_from_s`, `fade_in_s`, `fade_out_s`, `loop`), and the manifest is written at 1.7.0.
- A scene keys a uniform `scale` that multiplies both axes, and `show` and `hide` set a part's visibility at a frame.
- Two moves of one part and property may touch: the second may start where the first ends. They were refused ("starts at 0.1 s, before the move before it ends at 0.1 s"), seen 2026-11-20 on a hand-written shake.
- On twos, a key with `hold: true` that falls on an odd frame shows from its own frame; the frame before it had shown the last stair of the ease. Other keys are unchanged, so walk cycles keep their timing.
- `scene visibility` measures a group part without art by its children's pixels; it called such a part "never drawn".
- Art of zero height (a lone horizontal line, a flat outline) is drawn under `boil`, and the visibility masks and depth blur see it: their filter regions were a percentage of an empty box.

## 0.33.0 - 2026-11-20

- A scene's `effects` adds camera shake (its size keyed as the camera's `shake`, in pixels, with the picture enlarged so no edge shows), haze that mixes each depth layer toward a colour by its distance behind the focal plane, and film grain that changes every frame. Each is a pure function of time and seed, so renders repeat and seek order does not matter; visibility masks skip them. On a 1376x768 four-layer panel the haze and the grain cost about 22 ms a frame each, the shake nothing measurable (2026-11-20, one scene).
- `anim-shot` walks a flat panel to a multiplane shot in `references/panel-depth.md`: crop inside the border, one clean plate per object on fal nearest first, `panel split`, a pan bound that shows no edge on any layer (|x| ≤ (1 − (1 − z)/zoom)·W/2, from the stage's own transform), and balloons parented to the speaker's layer. Two takes of the split are queued for review.
- `animkit panel split PANEL --plate P1 [--plate P2 ...] --out DIR` turns a flat panel into a multiplane scene. Each plate is the panel with one more object edited out, nearest first; a layer's matte is where a picture differs from the next, widened by depth to the near pixels beside it, and the last plate fills only the holes behind the layers, since an edit redraws the rest a little. The background is cut into `--planes` bands by its own depth, and `scene.json` holds every layer far to near with a slow push in that never shows an edge. Without onnxruntime or the model, or with `--flat`, mattes are differences only and the background is one plane. The thresholds come from three trial panels (2026-11-20, n=3) and are design values; where an object and its fill share a colour and depth (a dark sign on a dark wall), parts of it stay in the plate. About 11 to 14 s a 1376x768 panel on this machine's CPU, two thirds of it the depth model.
- `animkit depth IMAGE --out MAP.png` writes the relative depth of a picture as a 16-bit grey PNG, white the nearest, with Depth Anything V2 Small (Apache-2.0) on onnxruntime, an optional package. The 99 MB model is pinned by size and SHA-256 in the weights cache shared with the other plugins and fetched only by `animkit doctor --fetch depth-anything-v2-small`; `animkit doctor` now lists onnxruntime and the model. On this machine's CPU a 1376x768 panel takes about 2.3 s, and the map matches the transformers reference to a correlation of 0.99999 on three trial panels (2026-11-20).
- A part's `image` draws a painted layer, a PNG, JPEG or WebP file in the scene's folder, under its vector art; it takes `depth`, the camera, blur and visibility masks like any part. `scene check` refuses a file outside the folder, of another type, unreadable or over 64 MB or 7680 px a side, and a render waits until every picture has loaded. A painted panel split into layers needs it: art was SVG only.

## 0.32.0 - 2026-11-20

From the fit faults of one AI-art rig (misc-002, 2026-11-19).

- `animkit rig check` flags an arm or leg whose art box is more than twice its parent's: on that rig the two bad sheets read 2.4 and 3.9 times, clean limbs at most 1.6, and limbs across 148 existing scene files at most 0.96 (2026-11-20).
- `animkit import` places a part's pivot in the overlap within 40 px of the child's outer art, not the whole overlap, which put a pivot deep inside its parent.
- `animkit import` measures a keyed sheet's ground from its border and widens the key tolerance to cover it; it refuses a ground more than 100 levels off the key colour and names that colour. The 100 is a design value, UNTESTED against a sheet set.

## 0.31.0 - 2026-11-20

- From the late results of the UNTESTED pass (2026-11-19): measured numbers for AI part sheets and the art layout in the docs; no change of behaviour.

## 0.30.0 - 2026-11-19

From a pass over the suite's UNTESTED claims (2026-11-19): measured numbers in the docs, and the fixes below.

- `animkit judge sheet` picks each frame by number, so the frame labelled 0.5 s is the picture at 0.5 s. It used the fps filter, which kept the last frame of each step: frames came out up to half a step late (0.17 to 0.21 s at 0.5 s steps and 24 fps, measured 2026-11-19), while the zoom grids were cut at the labelled times. On six seeded test takes whose mouth moved in a 0.5 s cycle, every sheet frame showed the mouth shut, and all six judges reported a mute mouth.
- `animkit import --palette` snaps each pixel to the palette colour it looks nearest to (CIELAB, was RGB) and traces each colour on its own at twice the size, the largest as the silhouette and the rest on top. From a field report of an ink drawing whose pinkish shading came out red and whose 1 to 2 px hatching merged into blobs: on that drawing (1536x2752, three colours, 2026-11-19) the take kept 93% of the drawn edges against 64%, stray red fell from 8,689 pixels to 235, and the import took 42 s; scenes grow, 960 KB for that part. Without `--palette` the trace is unchanged.
- `animkit scene visibility` judges a part that has children together with them, so an upper arm tucked behind the torso no longer moves "while hidden" or reads as dead weight while its forearm shows; it skips a hide no longer than a glimpse (0.3 s) and a glimpse between steps where the part is not drawn, a blink rather than a cover. On 26 scenes of one five-episode cutout film (2026-11-19), the listings fell from 107 in 14 scenes to 30 in 10, at 1% more time; of 12 listings checked by eye before the change, none was a fault, and after it one of six was (two characters overlapping). The thresholds were tuned on those scenes.
- Measured on those 26 scenes: `rig check` reads 7 to 134 parts in 0.2 s, and most of its pivot findings on a whole shot scene fall on scenery (66 of 71); `animkit render` draws 9 to 12 frames a second at 1920x1080 whatever the part count with about 1.2 GB at peak, 12 a second over 180 s with no growth, and 7.9 at 3840x2160 with 4.2 GB.
- `animkit scene visibility --help` printed "30%%" for 30%.
- `animkit rig check` measures art under `translate`, `scale` and `rotate` transforms, alone or listed, as it did `matrix()`; before, a part whose paths carried a `translate` had no art box and its rest pose and sleeve stub went unchecked without a word.

## 0.29.0 - 2026-11-18

From a second field report on the same 60 s cutout film (2026-11-18), where a judge found four of the user's five faults and missed a white mug over a white hand and a sleeve flap:

- `animkit scene visibility SCENE [--part P] [--step S]` renders each part as a mask, alone and in the scene, and prints the share of its own drawing that shows step by step. It lists a part that moves while under 30% visible, one that flickers (two or more glimpses shorter than 0.3 s), one that never shows and one never drawn in frame; exit status 1 when anything is listed. The thresholds come from that one film (a document that only flickered through gaps between racks) and are UNTESTED elsewhere.
- `animkit rig check` warns when a character's upper arm (`arm_l`, `boss_arm_r`, `l_upper_arm`; a lone `arm` or a forearm is left be) rests more than 25 degrees from hanging, as an A-pose from a part sheet does, and names the `rotate` that lowers it; and when the torso's art reaches past an arm's shoulder by half the shoulder's reach, the sleeve stub that shows once the arm is lowered. On that film's four cast rigs and the fox, every raised arm and the three stubbed torsos were flagged; the 25 degrees and the half are UNTESTED on other rigs.
- `animkit import --rest PART=DEGREES` sets a part's own `rotate`, the rest pose its keyed turns add to.
- `animkit judge sheet TAKE [--scene SCENE] --out DIR [--script FILE] [--package PACKAGE] [--claims FILE] [--every S]` writes a frame every 0.5 s and, with the scene, a grid of zooms per frame placed from mask renders: each figure or prop, and hands, hand ends of one-piece arms and shoulders at 3x. `sheet.md` asks the fixed questions Q1 to Q8 (support, anatomy, pose, occlusion, text, script, claims, other); the claim list comes from the package's brief (claims, constraints, legal lines, brand) and from `--claims`. A scene changed after the take is noted on the sheet. `animkit judge record DIR --answer FILE` checks the judge's JSON against the sheet, refuses it with every fault named, writes `verdict.json` and exits 1 on a blocker or a major.
- The `anim-judge` agent answers a sheet with Read alone; `anim-render` dispatches it after the contact sheet. Calibrated on 2026-11-18 with 9 judges on the session model (Opus 5.5): eight whole-cut sheets of two cuts of one film and one synthetic take with zooms, 5 to 6 turns and about $1 each at list prices. On one film it found 4 of the user's 5 faults (the floating monitor, the white mug read as a second hand, the raised arms, the named country as a blocker) and missed the document that flickers behind a rack, which `scene visibility` lists; on the other cut it found the sleeve flaps but rated them minor on frames without zooms, and major on the synthetic take's shoulder zooms. Q6 on a cut of a longer film misreads the script, since the sheet does not say where the cut starts. Precision was spot-checked on six frames, not measured.
- A part's `draw_in` names an ancestor among whose children it paints, by its `z`, while it still moves with its parent: a forearm whose upper arm is tucked behind the torso can cross in front of the chest. Before, a part painted only among its siblings. anim-rig says to split a one-piece arm at the elbow, which on that film took a judge's majors from 8 to 2, and anim-shot to lift a hand with the forearm.
- Mask panes that share a page prefix their ids, so a part whose art uses a `clipPath` is measured in every pane; before, the second pane found the first pane's copy and lost the part.

## 0.28.1 - 2026-11-18

From a field report of one 60 s cutout film (2026-11-18):

- `animkit takes manifest --take SHOT SCENE TAKE ... [--stem KIND FILE [AT_S]] --manifest-id ID --out FILE` writes a film made of takes alone as a bound assembly manifest (1.6.0) that `ffkit render` reads as is, with no production package, ledger or bind. Each take is checked against its scene as `takes export` checks it; the takes play in the order given, cut and silent, under their voice, music, sfx or ambience stems.
- `animkit import --mirror TARGET=SOURCE` draws a part as another flipped about the middle of its parent's art, pivot included, for an off-hand limb that a part sheet got wrong (three of four left legs on that film). `rig check` now measures art under a `matrix()` transform.
- `walk` drives one-piece legs, `leg_l` and `leg_r`, as on a front-view rig from part sheets: a shuffle on the thigh's curve to 13 degrees, with no knee (UNTESTED as a walk).
- A part takes its own `scale` (above 0 to 100) and `rotate`; a keyed `scale_x` or `scale_y` multiplies the scale and a keyed `rotate` adds to the turn, so a constant size needs no one-key track.
- `animkit render` fails when the scene page asks for a file that is not there or a script throws, and serves files through symlinked folders (the shared page renderer, as in ffmpeg-render).
- The import message, anim-rig and the scene format say that an imported part has `at` equal to `pivot`, so moving a pivot means writing both; the scene format says a part id is lower case.

## 0.28.0 - 2026-11-18

- `animkit import --palette COLOURS` snaps PNG part colours to the film's palette: every pixel before tracing and every traced fill after, since the tracer averages neighbouring colours into new ones. On the fox's five sheets each part went from 49 to 227 colours to 5 or 6, with 3.5 times fewer paths and the same pivots, and passed `rig check --palette`.

- Eval cases for the three skills in `evals/`: three prompts each that should start the skill and two near-misses that should not.

- `animkit import --key COLOUR` clears a flat background from PNG part sheets that an image model drew: the key, a one-pixel rim and the key's tint in the outline. One fox from six Nano Banana calls ($0.25) imported to a rig with no findings.

- Skills `anim-rig` (build, import and check a cutout character), `anim-shot` (write a shot's scene: poses, acting presets, lip-sync, camera, type, drawn frames) and `anim-render` (render, look at frames, export takes, bind beside fal), with the plugin's hard rules in `data/hard_rules.md`.

- `animkit takes export --film FILM` also writes the `animation` section of the film's review page (review-page 0.12.0), one attempt per take, the newest of a shot chosen.

- `animkit lipsync --text` help says it takes a text file of the spoken words, which it always did.

- New plugin: classic 2D animation rendered as takes for planned shots.
