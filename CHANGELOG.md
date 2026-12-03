# Changelog

All notable changes are listed here. The format follows Keep a Changelog; versions follow semver.

## [Unreleased]

## [0.49.0] - 2026-12-03

### Added

- animation: take receipts, resumable stage comparisons, and coverage for judge-sheet checks.
- ffmpeg-render: shared render preflight, reproducible verification receipts, live frame progress, and evidence for montage picks.

### Fixed

- Animation takes preserve their encoded frame count when assembled in FFmpeg, including at 23.976 fps.
- FFmpeg checks bound media hashes before encoding, detects unexpected frozen tails, and refreshes graphics when a declared dependency changes.

## [0.48.3] - 2026-11-30

`plan status` stops waiting on a fix once a redraw of its root follows it.

### Fixed

- fal-media: a redraw added after a fix answers the fix's redraw decision, so `plan status` and `plan next` no longer wait on it.

## [0.48.2] - 2026-11-28

A plan-check note for lip-sync avatar takes asked to act.

### Changed

- fal-media: `plan check` notes a Kling avatar take whose `shows.motion` names an action or an end state.

## [0.48.1] - 2026-11-28

A ledger export over two data folders that hold one call, and a note on Kling avatar takes.

### Fixed

- fal-media: `ledger export --home` reads a call found in two ledgers once, from its fuller copy, instead of refusing.

### Changed

- fal-media: the H3 skill notes that a Kling avatar take may burn in subtitles and animates a still.

## [0.48.0] - 2026-11-28

Batches through the spend guard, a lip-sync avatar model, and the first word of a speaking take kept.

### Added

- fal-media: the guard prices and holds `submit_jobs` batches item by item (reply parsing UNTESTED); Kling AI Avatar v2 Pro, priced by the seconds of its voice.
- ffmpeg-render: `--take-gain FILE`, the level of a take's own sound by shot.

### Changed

- fal-media: `plan check` notes that an H3 voice in `target_audio_url` drives no lips.

### Fixed

- fal-media: a measure window no longer starts after the take's first speech, so a speaking take keeps its first word at the bind.

### Known

- The lip-sync price still counts a started minute; the billed figure of a settled relip would settle it.

## [0.47.0] - 2026-11-28

Eleven reports from a production run of lip-synced takes closed; one stays open.

### Added

- Contracts: generation-plan 0.20.0, `shows.people[].build`, read by the physical judge (`build:NAME`).
- fal-media: a relip on the user's word without a measured offset; the root picture on the sheet of a chained fix.

### Changed

- fal-media: `judge fix` and `judge redraw` by the user are filed over takes that already have calls, and name them.
- fal-media: the guard hook reads the data folder the CLI pinned in the same session.

### Fixed

- fal-media: relip of a take whose voice is a trimmed file; `plan check` prices a lip-sync of local files; the user's fix sentence is kept whole; a lip-synced take keeps its first word at the bind.
- ffmpeg-render: a custom graphics page gets its font.

### Known

- The fal-media guard still refuses `submit_jobs` batches (send jobs one by one); holding a batch needs a ledger change and one billed call to learn the reply.

## [0.46.0] - 2026-11-28

Ten reported gaps closed, and two more cheap-TV pieces.

### Added

- ffmpeg-render: the `venetian-blind` transition and the `template:slam_banner` graphics page.
- fal-media: `judge pair --supersede` for a joint retaken on one side; `ledger derive --step` for a cut that belongs to one request of a shared call.
- dramaturgy: `series plates retire` and `replace`; `narration[].start_s` for a line that starts later in its shot; SND-020 for a vertical piece with speech and no captions.

### Changed

- Contracts: production-package 0.27.0, generation-ledger 0.14.0, series-bible 0.8.0, all additive.
- fal-media: a later user pass keeps the stretch the user typed on the same take.
- ffmpeg-render: a portrait end card is sized for the portrait frame.

### Fixed

- ffmpeg-render: a title shot that only carries an end card plans; black under an end card is not unplanned.
- fal-media: a root take replaced by a passed redraw is not gap-checked; one voice call cut into two lines binds both.

## [0.45.0] - 2026-11-28

Three cheesy transitions for a parody of local TV.

### Added

- ffmpeg-render: three 1990s DVE transitions, `card-flip`, `spin-away` and `ripple`, for a parody of a cheap local TV ad.

## [0.44.2] - 2026-11-27

A redraw after a re-export.

### Fixed

- fal-media: a redraw, fix, keep or relip moves a request whose only calls were proven sent with another input, such as those of the plan before a re-export.

## [0.44.1] - 2026-11-27

A camera that rises out of an open box.

### Fixed

- animation: `stage probe` tests the camera against a solid's faces, so a camera within an open-topped box or a room is no fault; one shut in by faces, or nearer a face than the near plane, still is.

## [0.44.0] - 2026-11-27

A close-up of hands that grew faces: the plan warns of it, the judge asks of it, and the face measure says what it saw.

### Added

- dramaturgy: SHT-100 warns when a generated close-up of a body part holds a character the staging does not place.
- fal-media: the judge asks `face_shown:NAME` of a face staged out of the frame (UNTESTED; a hidden face is not asked).

### Changed

- fal-media: `measure faces` tells a person with no matched face apart from faces that match nobody the request shows.

## [0.43.3] - 2026-11-27

A judge question that cut the fault it asked about.

### Fixed

- fal-media: an `earlier_fault` question of a judge sheet quotes the fault whole, and the docs say a redo's reason is the fault seen.

## [0.43.2] - 2026-11-27

Two cut sheet keys from one cutout series, and captions that keep a number's sign.

### Added

- animation: `animkit cut` spec keys `upper_stub_r` (a round elbow on the upper arm) and `keep_largest` (stray specks dropped).

### Fixed

- ffmpeg-render: a caption keeps a number's `%` or currency sign at its edge.

## [0.43.1] - 2026-11-27

A series check that refused the plates its own commands took.

### Fixed

- dramaturgy: CAN-004 accepts a library plate of the implicit state `base` for a subject that lists no states.

## [0.43.0] - 2026-11-25

Stage tools from one cutout series, made animkit commands.

### Added

- animation: `stage probe` faults a solid that passes through a card's drawing (`card_cross`), and `--every-frame` checks that on every frame.
- animation: `animkit stage scale` makes a life-size stage tabletop size, keyed focus and lights included.
- animation: `animkit stage cards` turns an alpha take into a card's frames with its feet point.
- animation: `animkit cut` cuts a flat ink master into part sheets for `import --key`.

## [0.42.6] - 2026-11-25

A miscount in the ledger export.

### Fixed

- fal-media: `ledger export` counts the file records it leaves out without the derived files, which could make the warning say -1.

## [0.42.5] - 2026-11-24

Trimmed voice lines bind.

### Fixed

- davinci-resolve: `dvr-manifest bind` binds a trimmed voice line or cue (`falkit ledger derive --how trim`) in place of its fetched file; before, the untrimmed file was bound and its stem ran past its shot.

## [0.42.4] - 2026-11-24

A ruling that survives a reworded finding.

### Fixed

- dramaturgy: `series ruling record` renews a ruling when a later canon round rewords its finding, so the episode's export is no longer blocked by a finding the owner already ruled wrong.

### Changed

- fal-media: the refusal of an unpriced endpoint names the priced one that differs only by the `fal-ai/` prefix.

## [0.42.3] - 2026-11-24

The lip-sync lines of animated shots reach the mix.

### Fixed

- dramaturgy: export marks a voice stem `lip_sync` only when its shot's take carries sound; an animated shot's take is silent, so its line is now a plain voice stem.
- ffmpeg-render: a `lip_sync` voice stem whose shot file has no sound is mixed with a warning; before, it was left out of the film and nothing said so.

## [0.42.2] - 2026-11-24

A caption fix.

### Fixed

- ffmpeg-render: a burned caption line keeps a quote or bracket whose partner stays in the line; before, the edge punctuation cut took one quote of a pair and left the other.

## [0.42.1] - 2026-11-24

A series cast fix.

### Fixed

- dramaturgy: `series cast` takes a logo overlay of the brand's logo instead of refusing it as a library logo named 'None'.

## [0.42.0] - 2026-11-24

One node rule for 2D scenes and 3D stages, and a series close fix.

### Changed

- animation: scenes are `scene_version` 2 and stages `stage_version` 2. Each part or object is a node that moves, turns and scales with its parent; a stage object resting `on` or `against` another is its child and now turns with it. Scene keys of x, y, rotate and scale hold the value itself, and stage keys are channels: `x`, `y`, `z`, `pitch`, `yaw`, `roll`, `scale`, `opacity`. Stage objects take `parent`, `position` and `rotate` in place of `at`, `offset`, `lift`, a number `faces`, `pitch` and `roll`. Version 1 files are refused; `animkit migrate FILE [--dry-run]` rewrites one in place with the same poses frame for frame, keeps `FILE.v1.json`, and names each object that now turns with a turning support.

### Added

- tools: a named shared block, `<!-- shared:NAME:start -->`, holds a plugin's `data/shared/NAME.md` word for word; the scene and stage references share their Nodes section through it.

### Fixed

- dramaturgy: `series close` takes a loop that the bible already planned for the episode instead of failing on a repeated id.

## [0.41.2] - 2026-11-23

A redraw chain that could not finish, and two judge options.

### Fixed

- fal-media: a later redraw of a chain now answers the earlier redraw's redo, so `plan next` can reach "every request is verified".

### Added

- fal-media: `judge fix --by user --sentence TEXT`, and `--drop QUESTION` on `judge fix` and `judge redraw`.

## [0.41.1] - 2026-11-23

Fixes from two series on 0.41.0.

### Added

- ffmpeg-render: `--caption-places FILE` moves manifest captions off faces; `verify` warns of a caption over a face and of a logo too narrow to read.
- fal-media: a price row for ElevenLabs sound effects v2.

### Fixed

- dramaturgy: a plate brief that names its own ground (such as chroma green) no longer also gets the grey backdrop sentence.
- fal-media: a ledger row written by a newer falkit is reported as needing an upgrade, not as damaged by hand.

## [0.41.0] - 2026-11-23

Hand-made voice lines bind; ffkit draws logos and burns captions from the manifest.

### Added

- fal-media: `falkit plan adopt --call TOOL_USE_ID --step ID` lets a verified call made outside any plan stand for one request, so `ledger export` carries the request's links and the edit binds it.
- ffmpeg-render: `ffkit render` draws `logo` cues (new `logo` template) and burns `caption` cues from a bound manifest.

### Changed

- fal-media: an `adopted` ledger row may name no old plan file; an older `falkit` reads such a row as damaged.

## [0.40.0] - 2026-11-23

Stage overlaps by real geometry.

### Added

- animation: the stage probe tests whether two solids' triangles cross (three-mesh-bvh 0.9.18, vendored); `--json` lists the crossing pairs per moment.

### Changed

- animation: an overlap warning between two solids stands only where their meshes cross or one's box holds the other's; cards keep the box test.

### Known gaps

- Faces that only touch count as crossing, so two set pieces placed face to face without a relation still warn.

## [0.39.0] - 2026-11-23

Hinged objects on the 3D stage.

### Added

- animation: stage objects take `pitch` and `roll`, set or keyed, about a `pivot` in their own box; the layout keeps the untilted place, so a lever swings about its hub.
- animation: a stage object's `scale` and `opacity` may start below 1, so an entrance can start tiny or hidden.
- animation: `animkit stage probe --json` reports each object's world box at every moment it checks, under `boxes`.

### Changed

- animation: the probe checks a tilted object against its own support and skips its floats and sinks checks.

### Known gaps

- A tilted object's box is the box of its turned bounds, so it can be larger than the mesh; overlap warnings about tilted objects are coarse.

## [0.38.1] - 2026-11-23

dramaturgy times voiced lines by their measured length.

### Fixed

- dramaturgy: where `package measure-voice` set `measured_duration_s`, it now replaces `est_duration_s` in the voice stems of the edit manifest (length, the start of the next line of the shot, the caption that writes the line), insert anchors, the reaction window, the caption reading speed, the least target audio of a lip-sync generator, `dramakit view audio` and the review page. The export read only the estimate, so `dvr-manifest check --strict` warned `stem_beyond_shot` on lines that fit their shot.

## [0.38.0] - 2026-11-22

Moving objects and depth of field on the 3D stage.

### Added

- animation: per-object `keys` on a stage (`at` or `offset`, `lift`, `faces`, `scale`, `opacity`), relations solved on every frame, and card `play` (start, rate, `loop`, `once`, `hold`).
- animation: `camera.focus` for depth of field from a thin lens, with focus pulls by camera key and a tilted plane of focus; realistic and miniature focus by default.
- animation: `animkit stage probe` checks moving objects at their key times and warns on an entrance from off-frame.

### Changed

- animation: miniature's tilt-shift is a plane of focus tilted -45 degrees at f/0.7 instead of a 1.2 px blur by screen row.

### Fixed

- animation: looks with post effects drew a light rim around objects over a colour background; they now tone-map in their own last pass.

### Known gaps

- Miniature's focus strength was set by eye on one stage; on other stages it is UNTESTED. Blur follows a stage's real scale, so a set far from the camera blurs little.
- Where a blurred foreground edge crosses a surface that passes through the plane of focus, its blur can be about a pixel narrower on those rows (seen at 6x zoom on a test stage).

## [0.37.1] - 2026-11-22

Fixes for the gaps the first 3D stage match loops found.

### Fixed

- animation: a cutout card drew its whole rectangle into the ambient-occlusion pass, so a wall behind it showed a dark box around the figure; the card now draws that pass with its own alpha-tested shader.
- animation: the room environment defaults to `intensity` 0.5 (an HDRI keeps 1), so a stage's sun casts a shadow a viewer sees; on two stages the sun changed under 2% of the pixels at 1.0 and 52 to 81% at 0.5, the frames about 15% darker.
- animation: the stage judge counts a prop cut by the frame's edge as a fault (S6) and asks how far the camera stands and how big the objects are in the frame (S2); on a planted crop pair S6 went from a tie to the whole frame.
- animation: the toon outline is 8% of an object's smallest side, at most 0.025 m, so small props keep their shape.
- animation: `animkit stage render` prints its draw time and fps.
- animation, ffmpeg-render: no GL is bit-exact under parallel load; SwiftShader's antialiasing varied a few card-edge pixels by up to 17 levels in 8 of 18 paired renders, so the stage test compares frames within that noise and the docs no longer promise identical software frames.

### Known gaps

- The match loop has not been run again since these fixes.

## [0.37.0] - 2026-11-22

3D stage takes in animation: a set of GLB props, cutout cards and primitives seen through a camera, matched to a reference frame in judged rounds.

### Added

- animation: the stage file (`stage_version` 1: objects in metres placed by `at`, `on` or `against`, a camera with an intent and keys, sun, point and spot lights, a room or HDRI environment) and `animkit stage check|render`, drawn by three.js r187 in headless Chrome in three looks: miniature, realistic and toon. `animkit takes export` and `takes manifest` read a stage file where they read a scene.
- animation: `animkit stage camera REF` estimates the lens, pitch, roll and height of a reference frame with MoGe-2 on onnxruntime (pinned weights, `animkit doctor --fetch moge-2-vitl-normal`), or reads fal moge-3's intrinsics; the lens was off by a median of 4.7 degrees on its test set, and the height is a guess.
- animation: `animkit stage probe` (objects never seen, a camera inside an object or under the ground, blank frames, page errors; floating, sunken and overlapping objects, scale and exposure as warnings), `animkit stage compare` (SSIM per region, palette, edges, tone) and `animkit stage judge sheet|record` with the `stage-judge` agent, calibrated on 4 planted pairs (recall 4 of 4).
- animation: the `anim-stage` skill; `anim-shot` and `anim-render` point to it.
- fal-media: prices for Hunyuan 3D 3.1 Rapid, Tripo H3.1, Meshy T2.5, fal moge-3 and SAM 3D; `falkit fetch` inspects each GLB (triangles, texture sizes, compression, size) for a stage; the `fal-assets` set-pieces reference (source image, model per job, face caps, a three-model bake-off on one prop, n=1).
- contracts: `three/` holds the vendored three.js r187 and its addons for animation and dramaturgy; `weights.json` pins MoGe-2.

### Changed

- ffmpeg-render, animation: WebGL in a graphics page draws on the graphics card when Chrome finds one and falls back to SwiftShader with a warning; `$FFKIT_GL` set to `gpu` refuses the fallback and `software` forces it. A graphics render stops only when its encoder stalls, not after a fixed time.
- dramaturgy: the blockout takes three.js from `contracts/three/`; its output is unchanged.

### Known gaps

- The match loop ran once per look on 2026-11-22 (6 rounds each, 17 judge runs): none of the three stages reads as its reference yet. The room light drowns the sun, the judge does not count an object cut by the frame edge, and the toon outline swamps small props. The probe measured turned boxes by their world box until the last commit of this release.

## [0.36.2] - 2026-11-21

### Changed

- dramaturgy: in the blind viewer round, an open answer states the brief's outcome when it gives the outcome's main feeling, thought or action; detail clauses may be missing. The narration arm gets one open run per probe run, and the outcome and open coverage go by the majority of runs. Answer files are now `open.runK` and `probes.runK` in every arm; rounds written before must be run again with `viewer view`. A live calibration of 2026-11-21 found one false alarm in four films from a grader that wanted every clause. Both changes are UNTESTED live.

## [0.36.1] - 2026-11-21

### Changed

- dramaturgy: the blind viewer round no longer asks an outcome probe, which was answered `cannot_tell` in every calibration film. The grader marks whether each open answer to "What is the point of the film?" states the brief's outcome, and a narration that misses it is a finding. `viewer key` must be run again for old keys. UNTESTED live.

## [0.36.0] - 2026-11-21

Fixes for the findings of three earlier productions (two cartoon series and a product explainer), and the drama stages now chain.

### Added

- dramaturgy: each stage skill invokes the next running stage after its hand-over unless a gate stops it; `dramakit shots set`; TIM-025 (explainer poster frame), SCR-043 (chapter dividers), CAN-018 (next-episode card); series-bible 0.7.0 `format.next_card`; production-package 0.26.0 `brief.brand.clear_zone`, exported to the manifest.
- ffmpeg-render: `ffkit graphics still` and `ffkit graphics keepout` (pages sampled through the shared renderer's new `sample`), `render --review-crf`, `render --refresh-graphics`, verify `stem_short`, `music_ends_early` and `poster_solid`; assembly-manifest 1.8.0 `project.brand.clear_zone`.
- animation: judge sheets list post overlays (`--at`), design facts (`--facts`) and text running past the frame edge; the anim-judge reads them.
- publish: upload-listing 0.2.0 (declared series, Short tags, category id), `--script`, `--earlier` with several files, the `listing-pick` agent.
- fal-media: `falkit media split`; `falkit estimate` names its price source and shows fal's saved quote with a mismatch line.

### Fixed

- animation: judge sheets had no zooms for figures under an empty group holder, nor shoulder tiles on scaled arms.
- dramaturgy: TIM-018 held a shot broken by inserts against its whole length; SHT-085 and the export disagreed on where a second voice line starts; PKG-011 names a stale finding.
- publish: LST-012 flagged a series line's numbers in any language.
- fal-media: a `get_pricing` answer for several endpoints was not kept.

## [0.35.0] - 2026-11-21

A blind viewer round: a judge that never sees the package reads the words heard in the finished film, and its answers show which meanings the narration carries.

### Added

- ffmpeg-render: `ffkit viewing MASTER --out DIR` and the film-viewing contract 1.0.0 (transcript of the mix, timed contact sheets).
- dramaturgy: `dramakit viewer key|ask|view|grade-sheet|gate`, the `drama-viewer` (blind) and `viewer-keeper` agents, the `viewer.md` reference of drama-review and a calibration board with a live test.

### Changed

- ffmpeg-render: `jsonschema` is an optional requirement.

## [0.34.0] - 2026-11-20

A film of animkit takes reaches ffkit without hand glue, ffkit mixes stems the way five productions had scripted by hand, and its verify speaks per shot. assembly-manifest moves to 1.7.0 and to the ownership of ffmpeg-render.

### Added

- animation: `animkit takes manifest` picks the newest take of a folder, reads `--stems FILE` and writes `project.series` from `--series` and `--episode`; a chain test renders takes through `ffkit render` into the series folder.
- ffmpeg-render: stem `target_lufs`, `filter: phone`, `trim_from_s`, `fade_in_s`, `fade_out_s` and `loop` (assembly-manifest 1.7.0).
- ffmpeg-render: `--graphics-cache DIR`, file overlay `w`, `h` and `fit`, progress lines per pass, `ffkit verify --graphics`.
- animation: uniform `scale`, `show` and `hide` actions.
- fal-media: `falkit note --failed`, `falkit judge keep`, the speech check at an H3 fetch.

### Changed

- assembly-manifest 1.7.0 is owned by ffmpeg-render; dramaturgy writes it, davinci-resolve reads it and ignores the stem processing fields.
- ffmpeg-render: `unplanned_freeze` is one warning per shot, holds under graphics are planned, a new `frozen_without_voice` warning; the `next:` line no longer names `dvr-deliver`.
- fal-media: `facing: center` is recorded as `camera`.

### Fixed

- ffmpeg-render: `verify` fails a voice stem cut at the film's end.
- animation: touching moves are accepted; a held key on an odd frame on twos lands on its frame; zero-height art is drawn under `boil`; a group part is measured by its children.

## [0.33.0] - 2026-11-20

Painted layers, local depth and panel split for motion comics in animation, three scene effects, and episodes rendered into series folders. No contract changed shape; the shared weights pins gain one model.

### Added

- animation: a part's `image` draws a painted PNG, JPEG or WebP layer from the scene's folder, with depth, camera, blur and visibility masks like any part.
- animation: `animkit depth` writes a 16-bit relative depth map with Depth Anything V2 Small (Apache-2.0) on onnxruntime, an optional package; the 99 MB model is pinned by size and SHA-256 and fetched only by `animkit doctor --fetch depth-anything-v2-small`.
- animation: `animkit panel split` peels a flat panel into layers from its clean plates, guided by depth, and writes a multiplane scene with a push in; `anim-shot` walks it in `references/panel-depth.md`, with a pan bound that shows no edge.
- animation: a scene's `effects` adds camera shake, haze by depth and film grain, each a pure function of time and seed.

### Changed

- ffmpeg-render: `ffkit render` writes an episode of a series into a folder named for its `series_id` under `--out`.

## [0.32.0] - 2026-11-20

The fal guard stops asking where nobody hears the question, and three fit faults of AI-art rigs are fixed. No contract changed shape.

### Added

- fal-media: `falkit allow-once CALL [--reason TEXT]` records a yes given in the chat to a refused call; the identical call may then run once within 30 minutes, caps still in force.

### Changed

- fal-media: in the `auto` and `bypassPermissions` permission modes the guard refuses a call it would ask about, as `ask_unheard`, and tells the agent to ask with `AskUserQuestion`; in auto mode a hook's ask ran the call with no prompt (2 calls, 2026-11-19 and 2026-11-20). Other modes ask as before; whether a prompt shows in the default mode is UNTESTED.
- animation: `rig check` flags a limb sheet more than twice its parent's size, a pivot is placed within 40 px of its joint, and import measures a keyed sheet's ground before keying and refuses one far off the key.
- dramaturgy: `tempo.qwen3_tts` carries three built-in voices (2.69 to 3.10 words per second, 14 lines, 2026-11-19) beside the one cloned voice.

## [0.31.0] - 2026-11-20

The late results of the UNTESTED pass in the docs, and one new shot check. No contract changed shape.

### Added

- dramaturgy: SHT-099 stops, at the shots stage, a generated shot held tight in a place with no close view and no first frame drawn over the plate; `falkit plan check` refused such a take only after export. An error with no waiver.

### Changed

- fal-media, ffmpeg-render, animation, dramaturgy: measured numbers, with source, population and date, in place of UNTESTED claims.

## [0.30.0] - 2026-11-19

A pass over the suite's UNTESTED claims: measured numbers replace guesses in the docs, and the bugs the measurements found are fixed. No contract changed shape.

### Fixed

- ffmpeg-render: `fadeblack`, `fadewhite`, `dip-black`, `dip-white`, `flash` and `zoom-punch` showed the next shot first; they now play the shots in order. Captions burn with complex shaping (Devanagari conjuncts form) and drop letter spacing for Arabic and Indic text.
- animation: judge-sheet frames were up to half a step later than their labels; `rig check` measures art under `translate`, `scale` and `rotate`; `scene visibility --help` prints 30% once.
- davinci-resolve: `dvr-doctor recover` and its log read Resolve's files under the account home; `dvr-conform plan` blocks timeline sizes Resolve cannot set; `dvr-tracks apply` accepts a rate-rounded audio length; title macros get only their text inputs written.
- dramaturgy: CAN-001 skips an exit the episode records itself; CHR-033 skips verbs and body words.

### Changed

- ffmpeg-render: `reframe --box` warns when the tracker loses the box for good.
- davinci-resolve: the series luma limit is 10 (was 3); `dvr-transcribe --check` reads British and American spellings.
- dramaturgy: SHT-092 reads more vehicle motion.
- fal-media: the location check reads WebP and TIFF EXIF, XMP and IPTC.
- All plugins: measured numbers, with source, population and date, in place of UNTESTED claims; the claims still open are marked UNTESTED in the docs.

## [0.29.0] - 2026-11-18

A judge for animated takes, from a second field report of the same 60 s cutout cartoon.

### Added

- animation: `animkit scene visibility` lists a part that moves while hidden, flickers or never shows; `rig check` flags raised rest arms and sleeve stubs, and `import --rest` sets a rest turn; `animkit judge sheet` and `judge record` with the `anim-judge` agent, dispatched by `anim-render`; a part's `draw_in` paints it among an ancestor's children, so a forearm can cross in front of the torso.

### Fixed

- animation: mask panes on one page prefix their ids, so a clipped part is measured in every pane.

## [0.28.1] - 2026-11-18

Fixes and additions from a field report of a 60 s cutout cartoon made with the suite.

### Added

- animation: `animkit takes manifest` for a film of takes alone, rendered by `ffkit render` with no package or bind; `import --mirror` for an off-hand limb; `walk` on one-piece legs; a part's own `scale` and `rotate`.

### Fixed

- ffmpeg-render and animation: the page renderer served no file under a symlinked folder and rendered blank frames with exit 0 when a page's script was missing or threw; it now follows symlinks (`..` still cannot leave a mount) and fails the render.
- fal-media: a sound billed by the second (ElevenLabs sound effects) settles at the asked length when its file runs that long, where its worst case stayed held.
- animation docs: moving a pivot means moving `at` with it; part ids are lower case.

## [0.28.0] - 2026-11-18

A release for classic animation. It brings basic animations and cartoons made the classic way, without fal's generative networks. The new `animation` plugin draws a shot from a scene with `animkit` on this machine: cutout rigs with pivots, mouth and eye sets, the principles as presets, Rhubarb lip-sync, a multiplane camera, motion graphics and kinetic type, and drawn frames with exposure sheets and in-betweens. Art comes as SVG, as PSD layers or as keyed PNG part sheets that an image model drew, flattened to the film's palette on import. dramaturgy marks a shot `engine: animated`; its take is left out of the generation plan, rendered by animkit, exported as a ledger, and bound beside fal's takes in one manifest that Resolve and ffmpeg-render read. production-package goes to 0.25.0, generation-ledger to 0.13.0 and review-page to 0.12.0 (all additions); the other contracts stay. Two test films were made (2026-11-18, $0.26 on fal): a lip-synced showcase and a fox rigged from six Nano Banana part sheets. Whether the lip-sync reads as the words when heard and how the fox's joints look at full size wait for a person to watch the films, and AI-art parts beyond that one character are UNTESTED. A paid trigger eval of the three animation skills met 14 of 15 cases (44 of 45 trials, $2.80); the one below fired the right skill and then chained into anim-rig in a session limited to the Skill tool. Each plugin's changelog lists its changes.

### Added

- animation: the new plugin, `bin/animkit` (`doctor`, `scene check`, `render`, `lipsync`, `inbetween`, `import` with `--key` and `--palette`, `rig check`, `takes export`), and the skills `anim-rig`, `anim-shot` and `anim-render`.
- dramaturgy: `engine: animated` and `animation.technique` on a shot and a character's `rig` (production-package 0.25.0); SHT-045 reads a continuation across the fal and animated engines.
- davinci-resolve: `dvr-manifest bind` takes several ledgers and writes each take's `generation.provider` (generation-ledger 0.13.0).

### Changed

- fal-media, davinci-resolve, dramaturgy: write review-page 0.12.0, which adds the `animation` section.
- ffmpeg-render: its page renderer is a synced copy of `contracts/pagerender/`, shared with animation.
- fal-media: `falkit fetch` notes each glTF extension a GLB requires, such as Trellis 2's WebP textures; the guard drops the 20 library writers the fal server replaced and points polls at `wait_for_jobs`.

## [0.27.0] - 2026-11-15

A release for ads. It plans an ad's deliverables, not only its story: a call to action with its link, legal supers, a brand kit, the product and its packshot, cut-downs and aspect versions. dramaturgy asks the brief for them and checks the plan; ffmpeg-render draws end cards and legal supers from the manifest inside the safe area of each placement and reframes the master's takes for another aspect; Resolve keeps them as markers; publish puts the link in every description and caption. The hold of a legal super rests on BCAP guidance, the shortest cut-down on Google Ads Help, and the safe areas on YouTube's and Meta's pages (all read 2026-11-15); TikTok's comes from a third party and is UNTESTED, and the whole path is UNTESTED on a real ad. production-package goes to 0.24.0 and assembly-manifest to 1.6.0 (both additions); the other contracts stay. The judge's answer skeleton and `prop_shape` are released under a waiver, UNTESTED against a calibration round. A paid trigger eval of the six dramaturgy skills the ad work touched met 43 of 45 cases (2026-11-15); the two below fail the same on 0.26.0. The ff-render and publish ad cases were not run with a model and stay UNTESTED. Each plugin's changelog lists its changes.

### Added

- dramaturgy: ad fields in the brief and the package, PKG-021 to PKG-023, CHR-036, SCR-042, SHT-097, SHT-098, TIM-021 to TIM-024 and SND-019, `package export --assembly-manifest OUT --version ID --aspect RATIO`, and ad guidance in the brief, bible, shots, audio, review and package skills.
- ffmpeg-render: end cards and legal supers drawn from the manifest, the `legal_super` template, `data/aspect_safe.json` and `ffkit reframe-film`.
- publish: LST-016, the call-to-action link in every description and caption.
- fal-media: `falkit fetch` checks and keeps the files of a 3D call (GLB by its layout; OBJ, MTL, FBX, USDZ by their opening), Trellis 2 is priced and pinned, the guard lets `search_request_history` through as free, and it knows the 23 other tools the fal server lists (17 free readers, 5 library writers asked, `send_feedback` denied).
- fal-media: `falkit judge ingest` files a judge agent's answer and lists the sheets left in waves; judge sheets print an answer skeleton.

### Changed

- davinci-resolve: reads assembly-manifest 1.6.0 and marks end-card and legal cues.
- dramaturgy: SHT-004 takes `low` and `high`, CHR-015 names the voices it knows, TIM-009 says how many words to cut.
- fal-media: judge answers are no longer refused for slips that break no verdict; ElevenLabs Music v2.5 chunk lines over 200 characters are refused; `review --code` takes a scale tag as printed; ledger notices are quieter.

## [0.26.0] - 2026-11-15

A release that holds a take against its set and its staging. In one 12-shot ad (2026-11-14) judges passed takes whose set contradicted the plan and the shot before, and a woman speaking into the lens with her back to the man she addressed. dramaturgy now draws a place's floor plan as grey-box blockouts and stages each face's eyes; the physical judge asks `set_layout`, `facing_whom`, `eyes_off_lens`, `eyes_to_lens` and `prop_shape` from them. Calibration rounds of 2026-11-15 on fresh takes of that ad, labelled before judging: `set_layout` and `facing_whom` held (6 of 6 held-out fault rows caught, 1 of 8 control judgements failed), `eyes_off_lens` held (3 of 3 fault rows, 0 of 8 controls); `prop_shape` caught props that drifted from their pictures but passed every prop the prompt renamed for the shot, and is released under a waiver, UNTESTED. `eyes_to_lens` is UNTESTED. generation-plan goes to 0.19.0, production-package to 0.23.0, series-bible to 0.6.0, generation-ledger to 0.12.0 and review-page to 0.11.0 (all additions); assembly-manifest 1.5.0 and song-analysis 0.2.0 stay. Each plugin's changelog lists its changes.

### Added

- dramaturgy: floor plans of a place (production-package 0.22.0, series-bible 0.6.0), `dramakit blockout render` and `doctor` (three.js 0.187.0 vendored, optional playwright), eyelines (`eyes`, `looks_at`, production-package 0.23.0) and props held by a character (`positions[].by`, production-package 0.21.0).
- fal-media: judge questions on the set and staging, `held_track` for a held prop, `falkit ledger derive` for a file made from a take, `falkit measure speech` (YAMNet) for unplanned talk, `falkit review --by agent --use`, and generation-plan 0.17.0 to 0.19.0 (`held_by`, `in_frame` faces, `shows.extras`, `blockouts`, `eyes`).
- ffmpeg-render: eased template motion with `counter` and `end_card`.

### Changed

- fal-media: `plan check` refuses a take of a set drawn from words alone, counts a plate of the same floor plan under another name, refuses fields fal takes only beside another and `has_audio: false` on H3; a job fal refused after submit is filed `failed`; `extra_person` allows people the prompt asks for (its round held); a lost prop picture is unverified.
- davinci-resolve: a crop of a take binds in the take's place; a last voice stem past the pictures fails the check.
- ffmpeg-render: `plan` and `render` say which cues go undrawn and how much of a voice stem is cut.

## [0.25.0] - 2026-11-14

A release that counts prompt budgets in characters and raises them. In 814 judged calls of the plugin's own films (H3 327, Nano Banana 484; journal, 2026-11-14), with the film and the picture count held, each 1,000 characters moved the odds of a pass by about x0.8 (not significant) while each reference picture moved them by x0.67 to x0.78 (significant), so the text budget rose from 250 words (about 1,450 characters) to 3,000 characters and the cap of 4 pictures stays. generation-plan goes to 0.16.0 (an added field); production-package 0.20.0, series-bible 0.5.0, review-page 0.10.0, assembly-manifest 1.5.0 and song-analysis 0.2.0 stay. Every new path has tests; the budgets are UNTESTED as thresholds.

### Added

- generation-plan 0.16.0: a request's `context` may carry `prompt_chars`, the characters of its prompt; `dramakit` writes it beside `prompt_words`, and `falkit` reads 0.1 to 0.16.

### Changed

- dramaturgy: a take on references and a first frame have a soft budget of 3,000 characters; over it SHT-089 warns with the characters of each part and the prompt is sent whole. The exporter trims only past a ceiling of 6,000 characters, under MiniMax's 7,000 for H3, in the same order as before. SHT-089 cites the journal analysis and the vendor limits; CHR-034 keeps its 40 words of anchors with a new reason.
- fal-media: the prompt writers' cap is 3,000 characters for every model (`max_chars` in `data/writer_profiles.json`, `max_chars`, `draft_chars` and `aim_chars` in the brief), and `falkit write check` refuses by characters. The plates reference drops its word range, and the recast reference gives its 2,000-character prompt limit and fal's advice to leave the prompt out or keep it to one line.

## [0.24.0] - 2026-11-14

A release that keeps the 0.23.0 run contract through a compaction, bounds the guard's offer log, and closes two field reports of a phone-footage reel build. No contract changed shape (generation-plan 0.15.0, production-package 0.20.0, series-bible 0.5.0, review-page 0.10.0, assembly-manifest 1.5.0, song-analysis 0.2.0 stay). Every new path has tests; the live effect is UNTESTED where a line says so.

### Added

- fal-media: a `Run contract` line in the run state of `fal-run`, written when the run opens from `dramakit autonomy <Package>`, or from the user's own words for a plan written by hand; each round reads the line, so the takes mode survives a compaction.
- ffmpeg-render: `ffkit cuts check` marks a cut that clips nothing but sits under 60 ms (`--guard-ms`) from a word as `tight-out` or `tight-in` and warns under the table; the exit status does not change.

### Changed

- fal-media: `plan_offers.jsonl` drops expired and damaged lines whenever an offer is written, so it no longer grows with every `plan next`.
- ffmpeg-render: `ffkit captions cards --words-time output` drops each word whose middle lies outside every voiced shot and names it in a warning, so a word heard over a voice-off shot becomes no card.

## [0.23.0] - 2026-11-14

A release that cuts the approval prompts of a film run: consent to upload is given by default, a run contract asked once merges the gates and leaves only exceptions to the user, and the fal guard stops asking about a share of the budget that a checked plan already showed. In the transcripts of one film workspace, 286 of about 416 answers to a question that offered a recommended option took it (read 2026-11-13). No contract changed shape (generation-plan 0.15.0, production-package 0.20.0, series-bible 0.5.0, review-page 0.10.0, assembly-manifest 1.5.0, song-analysis 0.2.0 stay); the run contract is a file of dramaturgy's own, not a contract. Every new path has tests; the effect on a whole film run is UNTESTED.

### Added

- dramaturgy: `dramakit autonomy PACKAGE` shows or records the run contract in `autonomy.json` beside the package: gates `every`, `brief-and-final` or `final-only`, takes `every` or `flagged`, findings `ask` or `auto-fix`, with the user's words. `drama-brief` asks it once per film.
- fal-media: `falkit plan next` records each input it offers, with its worst case, in `plan_offers.jsonl` of the fal-media home.

### Changed

- dramaturgy: `dramakit gates` merges the questions of a row by the run contract: `brief-and-final` keeps the first question and asks every later gate once at the package, `final-only` asks every gate once there. drama-story and drama-bible ask nothing when G2 is merged into the last gate.
- dramaturgy: under `findings auto-fix`, `drama-review` hands a proposed Fix to its owner without a question (`Fix (run contract)`); Waive, Dismiss and Resolve proposals are asked, up to four per call.
- fal-media: consent to upload is given by default. No skill asks before an upload; the reply names each file that went up. The series-bible consent stop of `falkit upload` and `plan check` stays.
- fal-media: the guard does not ask "more than half of what remains" for an input `plan next` offered in the last 24 h, when its price is within the worst case shown. The confirm threshold and the caps are unchanged.
- fal-media: under `takes flagged`, `fal-run` asks only about flagged takes, prefilter fails and picks; a clean take keeps the judge's pass, and Go or Stop is asked only with another question or a layer over the shown estimate.

## [0.22.1] - 2026-11-13

A fix release folded from the 0.22.0 field reports: hook command strings, fal-media judge and estimate gaps, ffkit weights and music-plan check, a shared media probe. No contract changed shape (generation-plan 0.15.0, production-package 0.20.0, series-bible 0.5.0, review-page 0.10.0, assembly-manifest 1.5.0, song-analysis 0.2.0 stay); two vendored modules joined `contracts/` (`mediaprobe`, `weights`) and are not schemas. Every new path has tests; the live effect is UNTESTED where a line says so.

### Added

- ffmpeg-render: `ffkit doctor weights [--fetch beat-this-final0|yunet-2023mar]` and `ffkit music check-plan`.
- fal-media: the judge sheet draws frames of a video reference; `judge record --by agent` is accepted; `plan next` waits on a decided redraw (exit 5).
- A shared media-probe module (`contracts/mediaprobe`) and a shared weights module (`contracts/weights`), vendored with a sync check.

### Changed

- hooks.json in davinci-resolve, dramaturgy and fal-media gives each hook one `command` string and no `args`. Both forms ran in Claude Code 2.1.322; Codex is UNTESTED.
- fal-media: `estimate --plan` prices a local motion reference by its measured length; the colour_holds judge question reads a declared look and fails a drain by default.
- ffmpeg-render: the 0.22.0 line saying the Beat This! weights come from `dvr-doctor` is superseded; `ffkit doctor weights --fetch` fills the same cache.

### Removed

- Clean break in davinci-resolve: `dvr-analyze-music --plan`, `--bpm` and `--json` are gone, use `ffkit music check-plan`; librosa left the requirements.

### Queued

- A held-prop question was tried for the judge and reverted: it did not catch the case it was written for. A scan-side check is queued.

## [0.22.0] - 2026-11-12

A release for ffmpeg-render's reel finishing, one shared ffmpeg runner and the move of beat analysis out of davinci-resolve. Contracts: generation-plan 0.15.0, production-package 0.20.0, series-bible 0.5.0, review-page 0.10.0 and assembly-manifest 1.5.0 stay; the `song-analysis` description now names `ffkit beats` as a writer and its shape is unchanged. Every new path has tests; the live effect is UNTESTED where a line says so.

### Added

- ffmpeg-render: `ffkit cuts check` and `snap` (decay-aware cut points on the frame grid, no-room and overlap cases reported), a 40 ms fade at a phrase end, speech islands and a voice cut, music sections with a bed plan (`fit --length`, `--drop-at`), reel `titles` and `labels`, `render --master prores|dnxhr_lb|none`, per-language words for a card with no end, and 12 trigger evals for the two skills (12 of 12 passed, one run, no ablation).
- A shared ffmpeg runner (`contracts/mediarun`), vendored into all five plugins with a sync check; every plugin reports a missing program the same way.

### Changed

- ffmpeg-render: loudness is fitted by trial AAC encodes of the delivered file (gain and limiter ceiling) instead of `loudnorm`; the limit on the legal range is applied after the caption and title burns; dips, fades, flashes and zoom punches are written-out expressions with peaks on the cut; HDR sources are tone-mapped or refused; verify no longer flags colour jumps between shots of one source, and warns on loudness, true peak and a voice cut that is too short; light commands no longer import numpy or opencv.
- davinci-resolve: beat and downbeat analysis moved to `ffkit beats`; `dvr-analyze-music` reads its file with `--beats FILE`. Resolve-side skills point at `ffkit beats`.
- fal-media: the H3 Max token estimate counts reference images per shape (1,824 for the shapes measured), and an insert counts its reference images at that figure (UNTESTED for inserts).
- dramaturgy: a review record drops judged findings whose quote is gone from the package; the exporter's role sentence for whole-person pictures is shorter (UNTESTED on fal).

### Removed

- Clean breaks, with no compatibility path: `ffkit reel snap` is gone, use `ffkit cuts check` and `ffkit cuts snap`; `loudnorm` is gone from the reel and delivery path; `dvr-analyze-music --downbeats` and `--hits-share` are gone, and the Beat This! packages (`beat-this`, `einops`, `soxr`, `rotary-embedding-torch`, `tqdm`) left the requirements of davinci-resolve; the missing-program message is now "is not on the PATH of this run" in every plugin.

## [0.21.0] - 2026-11-12

A release for ffmpeg-render's short vertical edits and one fal-media wording fix. No contract changed (generation-plan 0.15.0, production-package 0.20.0, series-bible 0.5.0, review-page 0.10.0, assembly-manifest 1.5.0 stay). Every new path has tests; the live effect is UNTESTED where a line says so.

### Added

- ffmpeg-render: the `ffkit-reel/1` edit format with `render`, `plan` and `verify` and a phone voice chain with two-pass loudnorm; `ffkit captions` (faster-whisper on the GPU with a CPU int8 fallback, corrections, cards, a check against the voice, `doctor`, `--download-model` as the only model download), mandatory for vertical video with speech; a static font roster (54 faces, 31 families, Latin and Cyrillic, OFL) with `ffkit fonts` and a font guard; text styles by look and safe zones; a transition grammar, `peak_at` beat placement, J and L cuts, four new effects and `ffkit transitions suggest`; an opt-in speech mode for `scan` (`--mode speech`; it did not beat motion ranking on the one clip measured); `ffkit music` (Openverse search, per-use licence policy, licence record, Jamendo `get` for personal use only, `fit`); a speech-led product reel example and a rule against a commercial song without a licence. New optional dependency: `faster-whisper`.

### Changed

- fal-media: `fal-assets` and `fal-run` say to call `submit_job` once per job; the batch tool is refused by design.
- dramaturgy, davinci-resolve, publish and the suite bundle: no change of their own; versions move with the suite.

## [0.20.0] - 2026-11-12

A wave of field gaps from earlier films, a new plugin that renders headless, and new endpoints. Every fix has tests that fail on the old code; the live effect is UNTESTED where a line says so. Three judge wordings were waived for this release: the reworded text has not been run in a calibration round.

### Added

- ffmpeg-render (new plugin, `ffkit`): renders the bound edit manifest with ffmpeg alone, a ProRes master and an H.264 review file, then `verify`; grading (.cube, CDL, looks, shot matching), a catalogue of transitions and effects, HTML/CSS/SVG/canvas graphics laid as alpha overlays through headless Chrome, and a montage chain from long footage (`scan`, `reframe`, `beats`, `beatfit`). New optional Python dependencies, `numpy`, `opencv-contrib-python` and, optionally, Beat This! (`torch`, `beat-this`, `einops`, `soxr`, `rotary-embedding-torch`). The render path needs none. Skills `ff-render` and `ff-montage` are UNTESTED with a model; films of 100 shots or more are UNTESTED.
- fal-media: Kling motion control (v3 and v2.6, pro and std) as video requests, billed by the reference's seconds; prices for nine post endpoints; restage advice after a failed redraw and a note on a chain over the redraw cap; `plan check` notes a request whose `shows` copy another shot's place; `review --keep` on a lone take and `review --step`.
- dramaturgy: `brief.allowances`, `shots[].camera.hold_required`, `narration[].measured_duration_s` with `dramakit package measure-voice`, a producibility class per shot (`dramakit producibility`, SHT-095), CHR-033 (recurring objects without a prop, place or character) and CHR-034 (anchor words over 40); series-bible `format.wordless`, `text_mode`, `youngest_viewer_age`, `inserts` and a world-rule `exception`.
- davinci-resolve: grading of every video track; `dvr-deliver` takes the `ffmpeg-render` master for its review profile.

### Changed

- fal-media: a size pair is asked only where both subjects can be in the picture, and an unverified size answer is a warning; a redraw sheet asks one question per earlier fault and a mid-turn shape question; the take and still writers get a word-cap block; a static shot's drift is critical only where a hold is required; redraw, fix and relip ids skip numbers already used.
- dramaturgy: the export trim never cuts identity facts and an over-budget prompt stays whole, flagged by SHT-089 with a breakdown; static shots without `hold_required` export a slow push-in; face-out shots go image-to-video from a generated first frame; the printed-prop rule fires only for a printed item.
- Contracts: generation-plan 0.15.0, production-package 0.20.0, series-bible 0.5.0, review-page 0.10.0 (see `contracts/README.md`); assembly-manifest stays 1.5.0 and is now also read by ffmpeg-render.

### Fixed

- davinci-resolve: a kept stretch binds whole; QC words from other vocabularies are mapped to one.
- fal-media: the judge backfill names the joints that wait on stale records; a refused judge answer names the questions that differ.

## [0.19.2] - 2026-11-10

Field gaps from a series episode run on 0.18.2 and 0.19.1. Every fix has tests that fail on the old code; none is measured on a live film yet, which stays UNTESTED.

### Fixed

- dramaturgy: an insert states the positions in force at the shot it is cut over (`insert_over`), not those at the end of its scene; inserts are ordered after every master, and their prompts used to place props where a later shot leaves them.
- dramaturgy: a prompt over its word budget that cuts people to their clothes keeps a short body core (kind, the first clause of the build, any clause that names body parts such as heads, horns or a machine body); a two-headed animal had lost its second head from the prompt. A prompt can now stay a little further over its budget, and its note says so.
- dramaturgy: a shot with the face out of frame no longer describes the face, hair, age or expression of the person in it.
- dramaturgy: a view of a place whose spec and light were dropped as sentences of their own leaves one full stop, not two.
- dramaturgy: a review quote shorter than three characters is kept when it is the whole value at the quoted path (such as a fact id); decision keys are unchanged.
- dramaturgy: `dramakit view --out` no longer replaces its own earlier view silently when the content differs; pass `--replace`.
- fal-media: `falkit plan check` and upload accept a voice embedding (`.safetensors`) by its layout instead of sending it to ffprobe; a broken one, or one on a field that takes a sound, picture or video, is still refused.
- fal-media: the colour check of a plate drawn on a plain ground also reads the subject alone and keeps the better reading, so a grey backdrop no longer reads as lost colour (three field plates went from 12-49 % kept to 74-109 %; the same plates drained of colour are still flagged; tolerances UNTESTED beyond three screenshots).
- fal-media: the judge's static-camera question asks for a fixed subject's size and place in the first cell and the last frame and fails a push-in, pull-out or drift; a size question shows the measured and the unverified answer forms side by side, and a refused ratio quotes the replacement. The reworded judge text is UNTESTED against a calibration round (waived 2026-11-10).

### Added

- dramaturgy: `dramakit review decide ... resolve` for a finding the owner's fix cleared without changing the quoted text; it needs a note, is refused while the package is unchanged since the round (findings now carry `judged_sha256`), clears the export gate, and reopens if a later round finds the same thing. production-package goes to 0.19.0 (both fields optional).
- dramaturgy: the canon re-check inside a round is the documented route when a fix after round 2 stales `tail.canon`; the export refusal names it.
- dramaturgy: `dramakit check` (CAN-004) warns of each fact the episode establishes about a subject the series bible lacks, through the check `series close` refuses on; the warning holds no export.
- dramaturgy: a plate of a printed prop (a card, licence, ticket or page in its brief or spec) whose brief forbids text, built on a source photo, is drawn from the brief's words with no photo sent, because an edit of a photo of a printed item copied the item and its lettering. A plate already redrawn from a blanked copy of the photo is changed by a re-export; keeping it means pointing the request at the blanked copy by hand, as no package field marks a file as blanked (UNTESTED beyond one card).
- dramaturgy: CHR-032, a bible-judged rule for a spec that excludes a component yet names a part on it ("no bonnet" with a bonnet ornament); its catch rate is UNTESTED.
- dramaturgy: `tempo.qwen3_tts` is 2.437 words per second, measured on 6 takes of one cloned voice (UNTESTED on others); TIM-015 still skips qwen3_tts.
- fal-media: judge questions `part_placement` (a named part drawn away from its place fails) and `copies_reference` (a picture that copies its reference goes straight to a redraw that drops the `@file` references, never to another edit); catch rates UNTESTED.

## [0.19.1] - 2026-11-10

### Fixed

- dramaturgy: a view of a place that is the only picture of that place no longer loses the place's spec and lighting from its prompt; they are dropped only where a plate of the place is sent as a reference. When they are dropped, the brief is mended so that no colon, double space or dangling "The same" is left.
- dramaturgy: a first frame or take over its word budget keeps the style to the last and cuts it only to its first clause, with the other steps going first; the note names each step.
- fal-media: a user's redo of a picture or take has a path to a new prompt, `falkit judge redraw --by user --sentence TEXT`, the same redraw as a judge's and through the same guard.
- fal-media: a re-export no longer drops the judge's fix chain. `falkit plan adopt NEW --from OLD` writes the old fix requests into the new plan where the plate is unchanged and repoints its dependents, so their calls and verdicts carry over without a new call. A changed plate brief is not carried. Live film UNTESTED. Other plugins move with the suite.

## [0.19.0] - 2026-11-10

### Added

- The film's review page is at `<film>/review.html` (a small forwarding page, written with every section and refused over a file that is not its own) and refreshes itself: `--refresh` on `dramakit review page`, `falkit review-page` and `dvr-review-page` rebuilds a section from the files on disk with no gate, no browser and no approval, an open gate stays on the page until `--close-gate`, and a PostToolUse hook in each plugin runs it when the inputs changed. An open tab reloads its data every four seconds and redraws only when it changed, keeping the scroll and the open folds. review-page contract unchanged (0.9.0); measured 2026-11-10 in headless Chrome over file:// on the contract examples: the root entry forwards, a changed data file redraws within one poll with the scroll and open folds kept, and a dropped gate shows `no gate open`; other browsers, a real Claude Code session running the hooks, macOS and Windows are UNTESTED.
- dramaturgy now ships one hook (the refresh); the spend guard of fal-media and the Resolve guard are untouched.

## [0.18.2] - 2026-11-10

### Added

- fal-media: price rules for `bytedance/seedream/v5/pro/text-to-image` and `/edit`, `fal-ai/hunyuan-3d/v3.1/pro/image-to-3d`, `meshy/t2/image-to-3d`, `meshy/v7.1/multi-image-to-3d`, `fal-ai/meshy/rigging` and `tripo3d/p2/image-to-3d`, read from the model pages of 2026-11-10; the guard no longer denies them as `unknown_endpoint`. Meshy 7.1 `geometry_resolution: 2k` stays a price question; Meshy t2 and rigging use the page figures where fal's pricing API shows more (see the fal-media changelog). A new model kind `mesh` exists in the price data only; a plan cannot request it. No change in the other plugins; they move with the suite.

## [0.18.1] - 2026-11-10

### Fixed

- dramaturgy: `series close` of a second episode was refused because every package numbers its facts from `f1` and close copied those ids into canon. A package fact now enters canon as `e<NN>-<id>`, and the exits, returns and replacing fact of the same delta are written with it; a superseded `fact` keeps its canon id, and ids already in a bible are not renamed. Measured on a copy of a two-episode series: the second episode closes.
- dramaturgy: a close that meets a subject the bible lacks (an exit, a return, a started state or the `subject_id` of an established fact) names the delta entry and the `series edit` step that adds it, naming every missing subject at once before any write; the export notes such a subject and blocks nothing.
- Carried on: the price of `thinking_level: high` on Nano Banana 2.1 (F5) still waits for the six settled arm-E calls and moves to the next release.

## [0.18.0] - 2026-11-10

- Upgrading: dramaturgy, fal-media and davinci-resolve 0.18.0 move together with `publish` 0.18.0. generation-plan goes to 0.14.0 (optional `requests[].keep_out` and `requests[].prompt_source`); `falkit` reads 0.1 to 0.14, and a 0.13 `falkit` refuses a 0.14 plan that carries either field, so update fal-media and dramaturgy together. production-package goes to 0.18.0 (optional `keep_out` on a place, scene and shot, `owner_notes`, `seen_in` on a person in a shot, `plate` on `series_delta.states_started` items); `dramakit` reads 0.1 to 0.18. review-page goes to 0.9.0 (see below); the writers of a section check it with the schema of their own plugin, so update them together. Re-export a package to get state plates, keep-out sentences and `seen_in`; an exported 0.17 plan is not rewritten. A package and a plan that use none of the new fields read and run as before.

### Added

- dramaturgy: `keep_out` on a place, a scene and a shot, written as what is there; the exporter drops any sentence that names a kept-out thing, adds the `instead` sentence and writes `requests[].keep_out`. `dramakit notes add` keeps the owner's words in `owner_notes`; a note that says "no X" adds a `keep_out` entry at once and the next review page lists it so the owner can lift it. CHR-030 (warn) names an object that is only said to be absent or out of frame; drama-bible and drama-review recommend removing X when the owner says "no X", never hiding it.
- dramaturgy: States that change inside an episode: `series_delta.states_started[].plate` names the state plate; SHT-094 (warn) flags a shot whose action changes a subject's look while later shots keep the old look and no state starts there; drama-bible plans the state plate as an edit of the parent look plate worded as what is there now (CHR-031 warns on an absence wording); the exporter sends the state plate from the shot where the state starts (that shot keeps the parent as its start) instead of the old look. `series close` carries a state into the next episode in a `serial` series and reverts it at the end of the episode in a `standalone` series; CAN-017 (warn) flags a bible whose rules say episodes stand alone while `continuity` is serial or unset. The review page names the carried or reverted state.
- dramaturgy: `shows.people[].seen_in` is exported from the package's `seen_in` on a person in a shot, so the mirror question can name the person in front of the glass.
- dramaturgy: The review page shows the author of each prompt (code or writer agent), the kept-out list and QC rows tied to an attempt.
- fal-media: Redraw writer. `falkit write brief PLAN --step ID` prints the whole input of the writer (code draft, hard facts, model profile notes, attempt history, keep_out and owner notes), `write check` refuses a prompt that changes an anchor, a role sentence or the reference order, drops a named thing, names a kept-out thing or runs over the profile cap (exit 3 with reasons), `write freeze` records a checked prompt in the plan with `prompt_source` and, after one failed retry, falls back to the code draft and says so, and `write stats` compares first-retry pass rates of agent and code redraws from the ledger. Two Opus agents, `stills-writer` (Nano Banana) and `takes-writer` (Seedance, H3, H3 Max), write one new prompt from the brief; fal-run dispatches the matching one on a redraw, and the review page shows who wrote each prompt.
- fal-media: First-draft writer and its A/B: `falkit write` can run on every request at export, and `write ab` builds a paired plan (on an endpoint whose seed marks the take, each arm draws two takes per shot with seeds of its own) with `write ab-report` comparing judge pass rates by arm. The first-draft prompt writer (W4) is not the default: its paid A/B on H3 Max (2026-11-09, 20 takes, $14.87 held) was a tie, code prompts 4/10 passed against agent prompts 4/10, so `falkit write ab` and `write ab-report` ship but fal-plan does not dispatch the writer. The redraw writer ships; whether it beats the code redraw is UNTESTED (`falkit write stats` reads the ledger once a film has both). `plan check` names the code arm of an A/B plan as the control.
- fal-media: `falkit` refuses a submit whose prompt names a kept-out thing.
- fal-media: Measured checks on the judge sheet: saturation per frame cell (a frame or one figure gone black and white) and height against a known prop. Scale marks: the judge marks pixel points on the sheet's grid (the prop's top and base, the person's head top or, when the head is out of frame, a named visible body part), code measures the person against the prop's planned size and records a scale finding, and its repair words the person too tall or too short, never the prop. Figure colour: the first-frame sheet asks for a box around each person and code measures the colour inside it against that person's look plate, holding the take when the figure lost its colour. The mirror question covers a person drawn inside the glass (`seen_in`) and a figure planned inside it. A plainer end-state `holds` line. A group in the end state may stand on both sides of the frame.
- fal-media: `@ref:ID#N` names image N of a call that made several, and `falkit measure faces --image N` measures one; the judge sheet code carries the plan id; a plural possessive in fix prompts no longer reads "dancers's"; the review attempt field is a written part of the review-page contract in place of the "step tN:" note prefix.
- davinci-resolve: `dvr-render` with `--range` and `--name` puts the range in the file name; the review page reads the prompt author, kept-out list, carried states and attempt of a QC row.
- publish: No change of its own; moves with the suite.
- Contracts: generation-plan 0.14.0, production-package 0.18.0 and review-page 0.9.0 (`keep_out`, `carried`, `states` on a shot, the `prompt` author of an attempt and the `attempt` of a QC row, all optional); the contracts README lists each.

### Known limits

- UNTESTED or not catching yet: the mirror question for a figure planned inside the glass is answered but does not catch the two known faults; scale marks have never produced a finding in either round (the head-out-of-frame fields `top_part` and `top_point` were not used on the case they were added for); figure colour has not run on colourless references, so how well judges place boxes is unknown; the spread group was never used; state plates, keep_out and owner notes are tested on fixtures only, with no live film.
- Carried to 0.18.1: the price of `thinking_level: high` on Nano Banana 2.1 still asks (`price_unstated`) until the six arm-E calls of the 0.17.0 A/B are settled.

Two calibration rounds (64 slots, two isolated judges per held-out record; recorded in `tests/calibration/motion_round.json` and `a10_round.json`). First round: held-out rejected takes 7/7 caught by both judges, decision agreement 16/19, question agreement 0.954, named-fault catch 4/13. Second round, after three judge wordings: 7/7, 15/19, 0.946, 3/13 (the named catch on one take was lost). A judge pass is not a quality claim, and the rounds are small.

## [0.17.0] - 2026-11-09

- Upgrading: dramaturgy, fal-media and davinci-resolve 0.17.0 move together with `publish` 0.17.0. generation-plan goes to 0.13.0 (`shows.people[].identity`, the identity master); `falkit` reads 0.1 to 0.13, and a 0.12 `falkit` refuses a 0.13 plan that carries the field, so update fal-media and dramaturgy together. A plan without `identity` reads and runs as before, and its face check keeps comparing with `references`. generation-ledger goes to 0.9.0 (cover decision); `dvr-manifest bind` reads 0.1 to 0.9, but `dramakit takes` reads 0.9.0 only, so re-run `falkit ledger export` after the update before `dramakit takes`. Re-export a package to get the new prompt formats; an exported 0.16 plan is not rewritten. The paid A/B check of the new prompting (H3 record against prose, expansion disabled against balanced, Nano Banana views from text against edits, 2.1 against Pro) has its results in this changelog: every claim below that the new prompts pass first time more often is UNTESTED beyond them.

### Added

- dramaturgy: Upgrading: the exporter writes generation-plan 0.13.0 and puts `shows.people[].identity` on every request of a person who has an identity master (see fal-media for the face gate).
- dramaturgy: Per-model prompts: an H3 and H3 Max image-to-video take is written in the vendor's I2VA record (the exact first line, `integrated_multimodal_description:` with an anchor sentence, onset, development and result, `overall_soundscape:` with real ambience and speech only when written, `non_diegetic_music: N/A` unless a cue is planned, one camera sentence, one move, "one continuous shot"; `prompt_expansion_mode: disabled` stays). An H3 Max reference take gets one role sentence per image, the identity image first, a look plate's face named as not used when a master is sent, one continuous static shot for close sizes and both sound fields. Nano Banana plates and frames always carry `aspect_ratio` and layered full sentences, with `thinking_level: high` on 2.1 with several images. UNTESTED against the prose prompts until the A/B.
- dramaturgy: Looks from one identity master: drama-bible names each character's identity master (a signature photo or a faces sheet made from it); a look plate is master plus garment (a crop or words), never an edit of a photo of the person in the outfit and never of another look. CHR-028 warns when a look's source is another photo of the person.
- dramaturgy: Inputs that agree with the shot: close, insert and no-face shots get a close view or a crop of the plate as Image 1 (never the wide plate), a face or upper-body crop of the person (never a turnaround sheet), no screen-position sentence at close sizes, and no descriptors of what lies out of frame; close plates list only what is in frame.
- dramaturgy: SHT-089 (warn): a reference-to-video prompt is held to about 250 words, a first frame to 4 references and 300 words; the exporter trims in a fixed order (out-of-frame detail, repeated style, light detail), first frames keep 4 pictures by priority and trim steps meet the budget. SHT-090 (warn): a take's setting comes from its attached view's own spec, and the colour words of a place and a shot must agree (it reads lining colours too).
- dramaturgy: SHT-091 (warn): dance routines, spins, lifts and couple dances on H3 Max and Seedance; drama-shots and drama-brief suggest small sharp moves, and a brief constraint that puts dance in every shot is warned. SHT-092 (warn): a big vehicle that moves inside a take, or a gangway without a size; a departure is two cuts. CHR-029: a door, window or stair in a place spec is set in a named wall, and the plate prompt names the wall.
- dramaturgy: Text fixes: plates on plain ground drop place words and say "flat empty grey ground, no scenery"; take audio says "no speech, no voices" unless lines are written; "keep exactly as designed" adds no readable text unless the asset names it; grammar fixes ("The his card", plural possessives). Place views are made from text with the base plate as a reference, and `dramakit plates compare` flags a view that did not move the camera from its base.
- dramaturgy: Exporter fixes: no face view for a shot whose face is out of frame; a view brief drops the repeated place spec and light. Open: the four first frames from one film's briefs still run over 300 words and are flagged by SHT-089.
- dramaturgy: Per-view light: a place view may carry `light` (production-package 0.17.0, optional), which replaces the place's lighting in the view's plate and in every take staged from it, so an apron view is not lit by the cabin's lamps; SHT-093 (warn) flags an outdoor view of an indoor-lit place that names no light. Its word lists are English and UNTESTED against a corpus of packages.
- dramaturgy: `shows.medium` is taken from the style line when the brief names no `style_family` (watercolour, anime, stop motion and the like), so the judge's `medium` question is asked; the plan notes the medium it took, and a line that names no medium or two is left as it was.
- dramaturgy: `dramakit rework` and the `drama-rework` skill: one creative change in words is applied across every layer from brief to export in one pass, the checks and exports re-run, and one combined review page lists the diff of each layer; `rework begin`, `diff`, `approve` and `reject` keep the layers beforehand, and a rejection restores every kept file. UNTESTED on a real film.
- dramaturgy: The review page template is redesigned for a quick look (see fal-media); the copy in this plugin is the same file.
- dramaturgy: `dramakit view story` reads a beat table with the `anchor` column, without it, and with only some beats anchored, blanking the rest.
- fal-media: Identity master: `shows.people[].identity` (generation-plan 0.13.0) names the one picture that fixes a person's face, such as a signature photo or a face sheet made from it. `falkit measure faces` and the judge sheet compare a plate or a first frame of that person with it (else with `references`, as before), a result below the floor (0.5, `data/face_identity.json`) is held by a critical `face_unlike` finding, and the sheet shows the master and asks whether it is the same person. The floor was calibrated on one film (scores 0.38 held, 0.59 passed) and is UNTESTED elsewhere.
- fal-media: A take whose request sends a wrong plate is still compared with the master, so a look plate drawn off-model is caught whatever the request carries.
- fal-media: `falkit fetch` keeps the endpoint's `expanded_prompt` in the ledger when the output has one, and `falkit judge sheet` prints it beside the sent prompt.
- fal-media: falkit's own builders (fix, redraw, cover, fill) speak per model: Nano Banana 2.1 gets `aspect_ratio` always and `thinking_level: high` with two or more images; every image is named by position and role ("Image 1 is ..., used only for ..."); "keep exactly as designed" is replaced by the attributes to keep; exclusions are written as what is there; an H3 fill keeps its master's record format and names what stays untouched.
- fal-media: The Nano Banana 2.1 profile (`google/nano-banana-2.1/edit`, about a third of Pro's price and higher on Google's own ranking) is the default for edits; Pro stays selectable. Whether it passes more often than Pro on hard plates is UNTESTED until the A/B.
- fal-media: Redraw hold: one redraw per shot unless the judge's failure tag changes; after a second failure with the same tag `falkit` refuses another word-only redraw and names what to change (refs, Image 1, size or endpoint), and an input the content filter refused is never resent unchanged.
- fal-media: Repairs: a scale fix is worded as a direction plus a body-part anchor ("shorter: the top reaches her hip"), never a ratio or centimetres, and "oversized" is dropped; the scale question allows perspective and says how far off counts. A colour fix is worded by subject kind (people keep skin, hair, eyes and clothes; a prop, a printed thing or a place gets its own wording) and never asks a reference photo's scene back.
- fal-media: Judge tags: `other` is split into `action`, `start_state` and `end_state`, and `style` is added for redos the judge passed (too clean, look); the registry and the journal read old rows as before.
- fal-media: The sheet of every place plate asks whether each door, window and stair stands in a wall, none free-standing in the room; the question passes when none is in view.
- fal-media: `falkit judge sheet` accepts `@ref:ID` in a one-request plan and a plain relative or absolute path, both of which were refused as NOT FOUND in the 0.16.0 live check.
- fal-media: `falkit` names the ledger it reads (path, rows, cap) on every paid or plan command and warns when the HOME of the run differs from the one the hooks write, after a 0.16.0 run read another HOME's ledger and cap. Test hooks that set `FAL_MEDIA_HOME` no longer overwrite the account's hook-home record, which had made every command warn falsely.
- fal-media: `falkit plan cover` takes `--frame FILE` and `--plate FILE` in place of `@frame:` and `@ref:`, for a film whose takes ran elsewhere. `falkit ledger export` keeps `files[].cover.subject_box` and the judge's decision for a cover the judge failed, marked not kept, so a failed cover is never delivered silently and its box is not lost.
- fal-media: `falkit review --no-trim` exports no measure-based `usable`; `--keep` over a redraw chain keeps the newest passed take of the chain and says which; an `unverified` judge answer (part out of frame) is a note at bind, not an open blocker.
- fal-media: Judge questions: scale compares a thing that stands on or against another with it by contact and reads each person by body part, and a reflection question fails a person drawn inside the glass instead of on its face; an overlay question asks whether a hit effect sits flat over the scene or a person or prop vanishes, is replaced or jumps in size at an impact, and wants evidence even for a pass; a stays-clear question reads a part kept out of the frame ("her head and shoulders stay out of the frame"); `colour_holds` asks whether the colour of a take holds from the first cell to the last, in the picture and in each person, reads a figure or frame that turns grey too, and is not asked of a monochrome plan; the reflection premise spares only the figure the prompt places inside the glass, not everyone else.
- fal-media: Judge calibration (`tests/calibration/motion_round.json`, `a10_round.json`; one judge for each record): on the held-out takes none of the reviewer-rejected passes (redraw 3, flag 2); the agent-rejected give redraw 2, the reviewer-accepted redraw 2 and flag 3, the reviewer-clean pass 1 and redraw 1. The a10 named fault is caught in 3 of 13 takes (5 of 13 in the round before, two of them for the wrong reason). Known misses: an oversized person passes the scale question, a frame or figure turned black and white passes `colour_holds`, and a faulty reflection passes once the premise spares the planned figure in the glass. About a third of the verdicts moved between rounds on unchanged wording, so a difference of one or two records is noise. UNTESTED on other films.
- fal-media: `falkit ledger export` writes `files[].cover.decision` (the judge's decision and the tags of its findings as `codes`) for a judged cover, kept or not (generation-ledger 0.9.0, optional and additive).
- fal-media: The review page template is redesigned for a quick look: a one-screen summary, deduplicated one-line events, small plate thumbnails split into global and per-scene, only the latest version of a take with the others on hover, and compact rows for each shot; the data contract is additive. UNTESTED on a large real film beyond the page's own tests.
- davinci-resolve: `dvr-deliver`: the TikTok line says whether a given cover file or the frame at `--cover-at` is used; the tiktok preset gets audio rows (and `av_sync`), so a picture longer than its sound fails there too. `deliver_cli.py` is split along its parts, with no change of options.
- davinci-resolve: A refused shot with no passed take is filled from the longest clean window of a refused take: `dvr-manifest bind` lists each stretch the review marked usable as a `clean_window` QC record and lays the longest, `dvr-conform plan` places it instead of a gap and warns `clean_window_fill`, and the review page shows the same warning. A passed take always wins. UNTESTED on a live run.
- davinci-resolve: `dvr-project open NAME` opens a listed project, backing up the open one first when it holds work (an unsaved Untitled Project with work is refused, since saving it opens a dialog); `dvr-project create` takes over an empty Untitled Project in place of making another and refuses to replace a project that holds work. UNTESTED on a live Resolve.
- davinci-resolve: `dvr-render plan` and `run` take `--range IN-OUT` (frames from the timeline start or timecodes, OUT the first frame left out) to render only that part, reading the queued marks back and refusing other ones; the default name ends in `_r<first>-<end>`, but with `--name` no range suffix is added (open item). Refused beside `--plan` and `--manifest`. UNTESTED on a live Resolve, including sound on a part.
- davinci-resolve: The review page template is redesigned for a quick look (see fal-media); the copy in this plugin is the same file.
- publish: No change of its own; moves with the suite.

A/B of the new prompting (2026-11-09, 33 requests from one film, $12.90 including holds; first attempts scored by the physical judge against the recorded attempts of the same requests under the 0.16 prompts). Take inputs that agree with the shot (close view and face view in place of the wide plate and turnaround, role sentences, 6 takes): 2 pass where both had been redrawn, 2 flag only on questions the frame cannot answer, 2 redraw; none repeats the recorded pull-out or cut faults. H3 I2VA record with expansion disabled (4 takes from the recorded first frames): 1 pass where it had been redrawn, 1 flag as before, 2 redraw, both on a prop drawn too large in the first frame the take starts from; with expansion balanced (3 takes) 2 flag and 1 redraw on the same prop, but the seeds differed from the disabled arm, so the two settings are not cleanly compared. Place plate and views on Nano Banana 2.1 (4): all pass, the door now set in its wall. Nano Banana 2.1 against Pro: four first frames on 2.1 fail no visible check (4 flags on parts out of frame) where the recorded Pro attempts had 6 redraws or fixes, and on the one shared request 2.1 flags where Pro needs a fix; on fix edits Pro passes 1 of 2 and 2.1 fails both on prop size, so falkit's fix endpoint stays Pro and 2.1 stays the default for plates and first frames. Identity master: a look plate drawn from the master scores 0.59 and 0.61 against it (the recorded plate 0.38) and two takes from it 0.72 and 0.65, above the 0.5 floor; one redraw (action), one flag (its view picture showed the outside). Small sharp moves in place of a spin (2 takes): 1 flag, 1 redraw that a second attempt did not cure. Each arm is one to six requests from one film: the rates are UNTESTED beyond them. Known issues found by the run: the fix prompt writes a plural possessive as "dancers's"; `@ref:` to a call that made two images always names the first; `falkit measure faces` cannot pick one image of such a call; two plans can give the same judge sheet code; a judge answer cannot describe a group on both sides of the frame; in an unattended session the guard's price question on `thinking_level: high` reads as a refusal.

## [0.16.1] - 2026-11-09

### Fixed

- fal-media: `falkit plan fill` checks the edited plan from the plan file's own folder, so relative `@file:` and `@slice:` tokens no longer refuse every fill; `plan cutins` runs the same full check.
- fal-media: A fill or a cut-in carries every input field of its master that the target endpoint's schema has (for example `prompt_expansion_mode`), except the fields it sets itself (prompt, the opening picture, duration, sound, seed); a required field nobody provides is still refused.
- fal-media: `--set FIELD=VALUE` (repeatable, JSON when it parses) on `plan fill` and `plan cutins` sets an input field of the new request; the plan check still holds it to the schema.
- fal-media: A continue opens on the take bind would use: a picked take first, and a take that a judge finding holds never wins, so the fill no longer opens on the end of a newer take the judge sent back.
- fal-media: A fill after a redraw, or a cut-back placed after one, gets its own `out` folder, so `falkit fetch --step` finds it and names the take after the request.
- fal-media: Upgrading from 0.15: ledger rows written before 0.16.0 carry no plan id and count for no plan until `falkit plan adopt PLAN --legacy --reason TEXT` links them once.
- davinci-resolve: `dvr-manifest fill MANIFEST --after SHOT --seconds S --out NEW` adds a planned fill shot to a skeleton or a bound manifest (a new file, never over one), with the id `falkit plan fill` gives, so the take binds to it later.
- davinci-resolve: A planned fill with no take yet is laid as black of its length and warned `fill_pending`, so the shots after it keep their places; `fill_needed` no longer fires beside it.
- davinci-resolve: Cuts are placed on the rounded running sum of planned lengths, so no cut is more than half a frame from its planned time; rounding each shot on its own had drifted a 200 s music video by up to 3 frames. Fills run inside their parent's slot.

## [0.16.0] - 2026-11-08

- Upgrading: dramaturgy, fal-media and davinci-resolve 0.16.0 move together with the new `publish` 0.16.0. generation-plan goes to 0.12.0 (`shows.cover`) and generation-ledger to 0.8.0 (`files[].cover`); a 0.15 `falkit` refuses a plan that carries a cover. production-package goes to 0.17.0 (`brief.keywords`) and `upload-listing` starts at 0.1.0, owned by `publish`. Take markers in the ledger now carry the plan id: rows written before 0.16.0 match no plan until `falkit plan adopt --legacy` links them.

### Added

- publish (new, the fifth plugin): the `publish-listing` skill, `pubkit` (listing check, view, targets, facts, sheet, gate), rules LST-001 to LST-015 and the `listing-judge` agent; LST-015 holds every title and caption to what the film has.
- dramaturgy: SHT-088 (craft default, overridable with a reason): a cut-in of a listener over a lip-synced line starts after the line's first word ends and ends before its last word starts, so the speaker's lips stay seen where the speech starts and ends; drama-shots plans such reaction cut-ins and `plan.reaction_window` checks them.
- dramaturgy: `drama-listing`, `dramakit listing` and the LST rules leave dramaturgy for the new `publish` plugin, with no compatibility path. production-package 0.17.0 keeps `brief.keywords`, the search words a listing takes from the brief.
- fal-media: `falkit plan cover PLAN --from REQUEST --at S [--title T] [--add]` writes one priced cover request on `google/nano-banana-2.1/edit` (about $0.044 with one frame and one plate): a frame of the key shot plus the bible plates of who it shows, 9:16, the subject inside the central 3:4 band and room at the top, a title only when asked and quoted exactly (spelling UNTESTED). Covers run on the user's yes per film (fal-run `references/cover-art.md`).
- fal-media: The physical judge's cover sheet adds `cover_band`, `cover_faces` and `cover_title` or `cover_no_text`; `falkit judge record` stores the subject box in pixels and the ledger export (generation-ledger 0.8.0) writes `files[].cover` with `subject_box`, `title` and `kept` on the cover that passed. generation-plan 0.12.0 adds `shows.cover`.
- fal-media: Take markers are scoped by plan: `plan status`, `plan next` and `fetch --step` count only this plan's calls, so a fresh plan that reuses a request id of another plan shows nothing sent (live repro of 2026-11-07). `falkit plan adopt PLAN --legacy --reason TEXT` links old unscoped calls with a ledger `link` note. Step-id room is 109 characters.
- fal-media: `falkit plan cutins` proposes `reaction` cut-ins from the kept master inside the SHT-088 window, priced and not run.
- davinci-resolve: `dvr-deliver --profile platforms` is the default last step: it writes `<film>/delivery/<video-id>/` with one MP4 per platform of the vertical cut (`youtube_shorts`, `instagram_reels`, `tiktok`) and a horizontal cut as `youtube.mp4`, never overwriting. The old plain delivery is `--profile simple`.
- davinci-resolve: `dvr-verify --platform ID` holds each file to its recipe: SAR 1:1, exact size and exact frame rate (1080x1920 at 30 fps; a 29.97 pass is refused).
- davinci-resolve: Each folder gets one `upload.md`: per platform the file, its QC line, the cover and the upload fields read from `listing.json` (`publish`); fields a listing cannot know are DECIDE, and the AI toggles are on by suite rule.
- davinci-resolve: `--cover [PLATFORM=]FILE` puts a 9:16 JPEG beside each MP4; a cover within 1% of 9:16 (the 768x1376 the cover model returns) is trimmed evenly to 9:16 and scaled, and a larger mismatch is refused. `--subject-box [PLATFORM=]X,Y,W,H`, copied in pixels from the kept cover's `files[].cover.subject_box`, checks Instagram's central 1080x1440 grid band; without it the band is reported unchecked. `--cover-at` names TikTok's cover second.
- davinci-resolve: `hold_not_shot` finds a held stretch of any length with ffmpeg `freezedetect` (0.5 s; the threshold was measured on test clips and is UNTESTED on real takes); bind's usable fit is pinned on a trimmed shot.

Measured live on 2026-11-08 ($1.02): the camera-first view prompt did not move the camera on two edits of a wide plate; a placed position passed the judge on a retake; one cover of a real episode was made, judged and delivered in a platform folder. Upload to a platform, a kept cover passing the band and a cover with a title are UNTESTED.

## [0.15.2] - 2026-11-07

### Added

- dramaturgy: TIM-020 (reviewed invariant, waivable with a reason): no stretch of picture plays longer than 4 s without a cut, in every family; shots joined `continuous` are one stretch, and the start and the end of an insert are cuts. The limit is `max_uncut_s` in `data/families.json`, a rule of the suite, 2026-11-07, UNTESTED as a measure of attention. It runs on the planned lengths and in the bound-cut re-check of SHT-077. TIM-012 and the register bands now say that a master runs past 4 s only where inserts break it; the band numbers are unchanged. The two shipped examples carry a user waiver for it.
- davinci-resolve: `dvr-conform plan` warns `uncut_stretch` where V1 and the V2+ inserts leave more than 4 s without a cut, naming the timeline seconds and the shot; the limit and its source are in `data/pacing.json`.
- fal-media: `falkit plan cutins` proposes a `pace` insert at the middle of each kept master stretch longer than 4 s that no insert breaks, priced and not run; pace inserts do not count toward the per-master insert count.
- A suite test keeps the three plugins on the same limit.

## [0.15.1] - 2026-11-07

### Fixed

- dramaturgy: SHT-022 no longer flags shots over a `source photo`, which no shot is sent; it flags the plate the shots get when that plate is drawn from a real photo, whether kept or still to be drawn, once per plate, and a photo of a place ends the chain, since it carries no face.
- dramaturgy: SHT-081 no longer counts a window of another shot's take (`take_from`) as a shot sent the setting plate: a window makes no request, and a take that opens on a first frame sends no plate.

## [0.15.0] - 2026-11-07

### Changed

- Upgrading: the plugins move in lockstep. series-bible 0.4.0, production-package 0.16.0, generation-plan 0.11.0, generation-ledger 0.7.0, song-analysis 0.2.0 and assembly-manifest 1.5.0 carry place views, positions, inserts, trims and gap fills (see `contracts/README.md`); readers read every earlier version, and the 0.14 tools refuse the new ones by their version. Every family's brief now asks `inserts` (none, at key moments, dense; absent reads as key moments), and SHT-084 stops an export under the brief's insert floor until it is met or waived with a reason. `falkit review` keeps the measured window of a take by default. A video request asks for 1 s of handle at each end (UNTESTED as a default). Plan fills get a shot id of their own, `<shot>-fill`.
- The judge sheet marks its size questions; `scale_everyday` takes a result. The calibration replays of the motion and A10 rounds skip under the new wording until a fresh round is recorded: that round was waived for this release (2026-11-07), so the judge's new wording has no calibration check.

### Added

- Views of a place: drama-bible plans a plate for each side, size and angle a scene stages a place from, the exporter sends each shot the view it is seen from and says so in the prompt, and SHT-081 warns when shots of different sizes or angles share one setting plate. Measured on 2026-11-07: of three nano-banana-pro edits of a wide plate, one moved the camera (close, low); a side-b wide came out as the base plate again and a side-a medium as the base mirrored. The view prompt now opens with the camera and the framing, takes only the materials, fittings, colours and light of the base plate, and on side b says that left and right swap (UNTESTED).
- Positions: `positions` on a package shot says where a subject is (in a booth, on a boat) until a later shot clears it. SHT-082 is an error when a shot shows the holder while a subject is held there and does not show the subject; the exporter writes the position into the prompt and `shows.*.placed`; SHT-083 (judged) asks a move into, onto, out of or off something for a position, and fal-media's judge asks a placement question. On one live H3 Max take the judge failed placement: the character read as standing behind a pane, not inside the booth.
- Inserts and coverage for every family: anchors on narration breaks, song hits (`dvr-analyze-music` writes `hits_s`, the strongest bars by onset strength, top quarter by default, UNTESTED), key actions and named props; SHT-084 (insert floor), SHT-085 (an insert on no anchor), SHT-086 (a scene of three or more shots without a far and a close size) and SHT-087 (a cut inside a scene that keeps the size).
- Cut-ins after the first pass: `falkit plan cutins` proposes inserts from the kept takes (an impact, a prop the narration names, a cover over a timed fault), each priced and made only on the user's word; `falkit review --covered-by INSERT` keeps a master whose only fault lies under an insert, and bind holds such a master back until the insert sits over it.
- Trims and gap fills: `falkit measure window` finds a held head, an idle tail and drift; `falkit plan fill` builds a generated fill for a gap that a trim leaves, continuing from the last kept frame or cutting back, priced and on the user's word; drama-audio reports fill needs; `dvr-manifest bind` fits each take's window into its usable stretch; `dvr-conform` warns `fill_needed` and says a hold, slow-down or push-in is no fill; `dvr-probe` warns `hold_not_shot` on a one-frame footage clip. Drift is reported, not cut: a difference from the first frame cannot tell a camera move from a subject's move (a live take where the subject leaned back read as drift at 0.83 s).
- A `source photo` asset is the edit input of the plates that name it and is sent to no shot.
- CAN-016 does not ask an episode of a standalone series (`format.continuity: standalone`) for a look of its own; `series ruling record` checks its quote against the finding word for word.

### Fixed

- `falkit judge pair` reads the kept window of each take, a take the user passed stands over a newer one sent back, `falkit review --keep` files the user's pick, and `falkit plan next` no longer offers a new candidate of a key request whose take the user passed.
- A user photo that was the parent of one look plate no longer reaches every shot of the subject or look (ten pictures on a shot where H3 Max takes nine).
- A size question answered with a ratio and a plain question answered with a result are told apart on the sheet; a refusal of `falkit judge record` names the expected form.

## [0.14.0] - 2026-11-06

### Changed

- Upgrading: the plugins move in lockstep. series-bible 0.3.0, production-package 0.15.0 and assembly-manifest 1.4.0 carry the series library of music, sounds, footage, graphics and voices (see `contracts/README.md`); readers read every earlier version, and the 0.13 tools refuse the new ones by their version. A footage shot whose `audio_content` is `none` is now muted in the conform, where it played its own sound. `dvr-verify --manifest` runs a tenth check, `theme_level`. davinci-resolve has an optional package, `speechbrain>=1.1.1`, for `dvr-voice`, which fetches the ECAPA weights (about 85 MiB) once into the weights cache.

### Added

- A series library beside plates, the look, the intro and the outro: music (a theme, a sting or a bed), sounds, footage, graphics (a logo or a Fusion title template) and voices. `dramakit series library add KIND FILE` measures and records each item, `series check` fails a changed or missing file of any kind, `series cast` copies what an episode uses into its package, and the handbook lists every kind. Three rules hold an episode to the library: SND-017 (a cue or overlay names a library item of its kind and no longer than the file), SND-018 (a music cue made from a request while the library holds a theme) and SHT-080 (a footage clip matches its library item).
- fal-assets makes series assets, a theme or a sting on Eleven Music, a sound on Stable Audio and a voice by Qwen design, clone and keep, each ending in `series library add`; `falkit plan check` stops an episode plan that would make a library music or sound item again, or make one `asset_id` twice.
- Qwen voices in dramaturgy: the `qwen3_tts` voice profile, a character voice held as a speaker embedding and sent as `speaker_voice_embedding_file_url`, and `max_new_tokens` planned from the length of the line, so a long line is not cut at the endpoint's default. The 12.5 tokens a second behind it and the 2.583 words a second of `tempo.qwen3_tts` are UNTESTED. A MiniMax voice is refused as the voice of a cast character or a library voice, since its id expires.
- davinci-resolve lays a library logo (position, size, fade) and a Fusion title template with its text slots filled, measured in Resolve on one logo and one title; the `crop` fit, a template of more than two slots and vendor macro titles are UNTESTED. The series look stays off footage marked `graded` (UNTESTED in Resolve).
- `dvr-voice` compares each scripted voice line, or a lip-sync take's voice, with the character's approved reference lines (SpeechBrain ECAPA-TDNN embeddings) and warns `voice_drift` below a cosine of 0.5; a line under 3 s of speech is reported as low confidence. The bar was measured on synthetic voices only: it caught every voice of another kind and about two thirds of the sound-alike voices of one casting brief, so it finds a changed kind of voice, not a changed take of one design. UNTESTED on real recordings.
- `dvr-verify --manifest` `theme_level` warns when a music stem plays more than 2 LU from its own file's level plus its gain, metered over stretches of 3 s or more that no voice covers; both limits are UNTESTED.

### Fixed

- falkit's consent stop now covers a library voice of a person with no recorded consent, a cloned voice whose character carries no person, and footage that shows a person with no recorded consent: their files are refused by `falkit upload` and `falkit plan check`, as plates are.
- A `wait_for_jobs` reply is filed job by job as `check_job` files one, so a job it returned finished no longer stays in flight: `falkit fetch` sees its result and an identical retake asks as `duplicate_finished` instead of being refused. The `duplicate_in_flight` refusal says so. A speech call priced per character settles at its counted characters instead of keeping its worst case; a figure entered with `falkit settle --usd` still wins, and calls settled before are left as they are.
- `falkit fetch` keeps a voice clone's `.safetensors` speaker embedding, typed as an embedding, and `mcp__fal__search_guidance` is classed free.

## [0.13.2] - 2026-11-06

### Changed

- Upgrading: the plugins move in lockstep and no contract changes. davinci-resolve 0.13.2 names the recipe that platform files are made to `delivery` inside as well as on the command line: the top-level key of its `data/platform-specs.json` is `delivery`, and its row ids and source label read `delivery.…` where 0.13.1 printed `master.…` (in `dvr-deliver` plan lines too); `--platform master` and `--platform delivery` behave as in 0.13.1. A script that matched the `master.` row ids of the recipe needs the new prefix.

### Added

- fal-media prices four voice endpoints, so the guard reserves them instead of refusing an unpriced endpoint: `fal-ai/qwen-3-tts/text-to-speech/1.7b` and `fal-ai/qwen-3-tts/voice-design/1.7b` at $0.09 per 1,000 characters (voice design counts the voice description in `prompt` beside `text`, since whether it is billed is UNTESTED), `fal-ai/qwen-3-tts/clone-voice/1.7b` at $0.0008 per minute of reference audio (5 minutes, the 300 s cap, held when the length is not measured) and `fal-ai/minimax/voice-design` at $3.00 per designed voice plus, as a worst case, $0.03 per 1,000 characters of `preview_text` (up to 500; whether that fee comes on top is UNTESTED). Prices read from the fal pages and the pricing service on 2026-11-06, which agree; no call to any of the four was made. `fal-assets` lists them with the traps of the Qwen route.

### Fixed

- `dramakit series check` stopped with a usage error and printed none of its checks when the package of an open episode was not valid JSON; it now fails the `episodes` check naming the episode and the reason, and runs the others.

## [0.13.1] - 2026-11-06

### Changed

- Upgrading: the plugins move in lockstep. dramaturgy 0.13.1 reads `series-bible` 0.1 and 0.2 and writes 0.2.0: a bible of 0.1.0 is read as it stands, and the first `dramakit series` command that writes it lifts it to 0.2.0 (the file before it stays in `series/history/`), which a dramaturgy and a fal-media older than 0.13.1 then refuse; fal-media 0.13.1 reads a bible of 0.1 and of 0.2 for the consent of a person. dramaturgy 0.13.1 writes a new package as `production-package` 0.14.0 and still reads 0.1 to 0.14, and a dramaturgy older than 0.13.1 refuses a 0.14 package. The plan (`generation-plan` 0.10.0), the manifest (`assembly-manifest` 1.3.0), the ledger (`generation-ledger` 0.6.0) and the review page (0.8.0) keep their versions, so a fal-media and a davinci-resolve of 0.13.0 still read every export, and the take markers of a series plan are those of 0.13.0. `dvr-verify --platform master` now judges a finished ProRes or DNx master, and the recipe that platform files are made to is `--platform delivery`, with no alias: a script that passed `master` for a delivery file now gets the master check, which an H.264 and AAC file fails. A manifest exported before this release reads 768x1366 for an H3 Max take at 768p and 9:16, where the takes measure 768x1344; the export frame now comes from the size recorded in the generator profile, so export again to read 768x1344 (the conform also takes the size of the takes when the manifest differs from them in the long side alone, with the warning `timeline_size_from_takes`).
- Findings of the physical judge are filed as the agent writes them. `falkit judge record` reads the reply from a fenced block or with prose around it, an answer keyed `Q11:anatomy` or by the question's name or text where the numbers shifted, and a stray field or an `observed_ratio` on a question that is no size question, and keeps a failed motion question without `cells` and a prop the plan's `shows` does not list, each with a note; it refuses only an answer it cannot read. A critical or major question, or a size, that the judge left `unverified` is no longer a pass: the record holds it as an open finding of that weight and the decision is a flag, which the user clears.
- `falkit plan status` matches a call to a request under every address the bytes of its local files went up under, not the newest alone, so a second upload of a file no longer offers a paid request again. `falkit fetch --plan PLAN --step ID` fetches every call of the step that has a result (a candidate take too) where it fetched one, and with several calls prints a heading over each and, with `--json`, one document `{"calls": [...]}`. `falkit ledger export --plan` exports the calls that the plans' requests take and those named with `--call`, and says on stderr how many calls of the shared ledger it left out, where it took in every call of the data home.
- A plate on a plain ground, a state that ends, a prop that changes. A character, look or prop plate no longer carries the clauses of the style line that name a place (the place words gained lighthouse, tower, island, coastline and canyon); a state can end (`until`) and replace or drop an identity anchor, a prop has states as a character has, and `dramakit package export` tells each character as of the state in force when the episode starts; CHR-009 and CHR-019 agree on the wording of the plate of a state, CAN-001 and CAN-005 say that an earlier episode counts only once it is closed, and CAN-016 accepts an exit shown by the empty place or a closer shot aboard.
- A shot where a character's face is hidden is sent that character's front view, else the first view the package holds, as the anchor of their look. A manifest takes its frame from the size recorded for the tier and ratio of the brief, 768x1344 for H3 Max at 768p and 9:16 (28 of 28 takes of the three-episode pilot, 2026-11-06); a tier or generator with no recorded size derives it from the ratio as before. `dramakit package export` prints the requests carried over from the earlier revision's plan, and a lip-sync line under 2 s on H3 Max is padded with the sound around it to the 2 s the model takes, which `falkit plan check` says in its refusal. Whether the model keeps its mouth still on the padding is UNTESTED.
- The redraw limit can be set by the run: `falkit judge record`, `fix` and `redraw` take `--max N` (1 or 2), a chain at the limit is flagged with the limit named, and `judge redraw` refuses it.

### Added

- Standing approvals. The user's words for a class of trim, recorded once in the run state with `falkit run allow --class head_trim|tail_trim --max-s SECONDS --words "..."`, let `falkit review --verdict pass --standing CLASS --use FROM-TO` pass the blockers that one cut removes, as the user's pass citing their words, within the limit; every other finding, a redraw, a pick and a relip still stop for the user, and a run with no one to ask stops and reports. Whether users give such words is UNTESTED.
- `dramakit series resync N` writes the current bible sha into an open episode's package and lists what the bible changed since, and `series check` names an open episode whose sha is stale and warns on one that stands behind an earlier episode that is not closed. `dramakit series plates add` records the plate of a state that an open or released episode's `series_delta` starts (series-bible 0.2.0, `pending_episode`), which the close takes off and `series cast` copies. `dramakit series plates swap PACKAGE --old PLATE --new PLATE` points a package, sealed or not, at another plate of the same subject, leaves the identity anchors and seals it anew; the export that follows changes only the requests of the shots that show the subject, and `falkit plan adopt` carries over the work that passed.
- `dvr-verify --platform master` and its master spec: four dated rows (a QuickTime `.mov`, ProRes or DNx, linear PCM sound, the decode) with no GOP, size, rate or loudness row, so the project's size and rate are given with `--expect size=768x1344 --expect fps=24`. A 2 s ProRes 422 HQ file made with ffmpeg (2026-11-06) passed container, video, audio and decode; no master from Resolve was judged, and the rows rest on encyclopedia and library pages of low to medium confidence.
- `dvr-make-look --display` writes the cube for Rec.709 display codes, which the series look of a project without colour management needs: it decodes by gamma 2.4, applies the look as in Intermediate and encodes again. A 33-point cube was written (2026-11-06, no Resolve); how it looks on a series picture is UNTESTED.
- `falkit fetch --plan PLAN --step ID --call CALL` fetches one call of a request, and `falkit ledger export --call CALL` exports a call that no request takes.
- Contracts: series-bible 0.2.0 (`states[].until`, `changes.base_expression`, `changes.build` and `changes.drops`, a prop's `states`, `library[].pending_episode`) and production-package 0.14.0 (the same state fields in `series_delta.states_started`).

### Fixed

- `colour_kept` fired on a state edit that puts a person on a plain ground (48 percent in the pilot); an edit from a face picture is now measured inside the face, as a picture made from several are.
- The conform timeline of a series episode was 768x1366 while the takes are 768x1344, and `dvr-probe` warned on every shot; the size now comes from the takes.
- The `artefact` prevention of a plan with a shot about writing asked to keep written text out; it now says "every text but the written words".
- A repo test keeps any fenced skill example from starting a line with `sleep` or `==`, which the harness refuses or the shell runs as a command.
- The fixture of the series tests lacked voice ids, a hook for the character whose face is hidden, a supported resolution and a shown fact; it has them now.

## [0.13.0] - 2026-11-06

### Changed

- Upgrading: the plugins move in lockstep. dramaturgy 0.13.0 writes production-package 0.13.0, generation-plan 0.10.0 and assembly-manifest 1.3.0, for every package, series or not, which an older dramaturgy, fal-media and davinci-resolve refuse; fal-media 0.13.0 writes generation-ledger 0.6.0, which an older davinci-resolve and an older dramaturgy refuse, and dramaturgy 0.13.0 refuses a 0.3.0, 0.4.0 or 0.5.0 export with both versions named, so the ledger is exported again after the update. Each plugin writes its review-page section as 0.8.0, and the bundled page still reads a 0.7 section. dramaturgy still reads every package from 0.1, fal-media every plan from 0.1 and davinci-resolve every manifest from 0.1 and every ledger from 0.1. A plan with a `series` block now marks its takes with six characters of a hash of its plan id, so the calls that an earlier build of this release made for such a plan no longer match their requests and `plan status` would offer them again at full price; a plan without a `series` block marks as before. Do not resume a series plan whose calls an earlier build made.
- On the package of one 3-minute music film that names no series (a copy, 2026-11-06), the 0.13.0 exports wrote the same 93 requests and the same manifest as 0.12.1: only `contract_version` and the creation stamp differ, no canon rule ran, and `falkit estimate --plan` gave $52.79 expected and $173.85 in the worst case, as under 0.12.1. A plan that names no series is untouched.
- The finishing gain of `dvr-deliver` may reach 24 dB where it stopped at 12, and the finish line notes a gain past 12 dB as lifting the noise floor with the speech. It takes up to 8 passes where it took 4, since two pilot masters (-25.8 and -21.8 LUFS) needed 5 and 8 and 4 stopped 0.3 and 1.1 LU short, and every profile limits at the oversampled rate, since a 48 kHz limiter let a pilot master through at -0.8 dBTP after AAC where 192 kHz held -1.8. A 2 s master at -28.0 LUFS took more than 12 dB, landed within 1 LU of -14 LUFS and held the true peak (real ffmpeg, 2026-11-06), and the pilot masters reach -14.2 LUFS at -2.0 dBTP. A gain past 12 dB on speech is UNTESTED.
- The three launchers run `python3 -I -B`, so a run from a checkout writes no `__pycache__` into it.
- The `SKILL.md` files of `drama-bible`, `drama-story`, `drama-package` and `fal-assets` were condensed, the text moved into references.
- All four plugins carry 0.13.0, the bundle too.

### Added

- A series. The `drama-series` skill and `dramakit series` run a series of episodes from one bible, `series/bible.json`, which holds the static part (premise, world rules, format, style, cast, places and props) and the running canon (facts, loops, secrets, states, status, the window of the next three to five episodes, the library of plates, the look, the intro and the outro). Every write is held to the contract, kept as the file before it in `series/history/`, logged with the date and the user's words, and rendered again into `series/handbook.html`, a page with no script and no network, light and dark, whose episode log is paged. `init`, `show [--as-of DAY]`, `handbook` and `check` start, read and check the bible; `open` makes the film folder of an episode and the brief of its package from the bible and `cast` copies the cast, places, props and the plates current at the episode's story time (a character who has exited or died is left out, unless the episode is set before the exit or returns them); `window` plans the next episodes, `release` and `close` take a released episode's `series_delta` into canon, `adopt` proposes a finished package as an episode and moves it into canon one group at a time, `plates`, `look`, `intro` and `outro` record the library, and `edit`, `retcon` and `ruling` change canon. Each command that changes canon takes `--words`, the user's own words, and refuses without them; whether they are verbatim is the skill's rule, which no code can check. Story time is an integer day with an optional order inside it, so a flashback asks for the canon of its day. On a generated bible of 200 episodes the load took 0.05 s and 1,000 queries as of a day 0.004 s; a bible past 1,000 episodes is UNTESTED. The five skills of a film say what changes inside an episode, and five trigger evals cover `drama-series`. Three episodes of a series were made end to end on 2026-11-05 and 06 from an impersonal fixture: plates once, a state of the second episode edited from its parent plate, 39.3, 43.5 and 35.0 s delivered, released and closed, about $16 of fal. Series of footage and of music are proven by examples and tests only.
- Canon, held before any money is spent. On an episode, `dramakit check` holds the package to the bible by CAN-001 to CAN-011 (a character who has gone, a secret nobody knows, a prop held twice, a plate of the wrong state, a loop closed that is not open, a cast field changed, a flashback that contradicts later canon, a real person without consent, a borrowed character that differs from its owner, a footage count that goes back, a brief that differs from the series), none of which is waived, and the judged pass `canon` (CAN-012 to CAN-016: voice, motive, the rules of the world, tone, and what the series delta misses) rides every round but a cut round, with a numbered sheet that quotes the canon as of the episode. `dramakit package export` refuses an episode while a scripted finding is open, while the canon round is missing or judged another bible or script, or while a judged finding stands that no ruling of the user clears; a waiver clears none. A retcon, proposed by the agent and recorded on the user's words, supersedes facts and re-checks the episodes it reaches. In the pilot a planted break (a character who had left, cast in the third episode) was refused at export before any take of that episode. The judged pass ran once on a planted break: it found a catchphrase given to another character at the planted line (CAN-012, $0.29 of tokens), and on the clean base it raised three warnings (CAN-013, CAN-015, CAN-016), all true leftovers of the synthetic base. Its hit rate beyond that is UNTESTED, and it ships uncalibrated: the rulings are counted for each rule as the data for it.
- fal-media for a series. A plan names its series (`series`), `falkit budget show --series SERIES_ID --plan FILE` sums what the calls of those plans cost, `falkit ledger export` marks each call with its series, and `falkit journal list` and `stats` take `--series DIR`. A file that a series bible lists as a real person's source or plate goes up only once the bible records their consent: `falkit upload` and `falkit plan check` refuse it, by the sha256 of the file alone, so a prepared copy or a person's picture nobody listed is not caught. `media prepare` and `plan next` say how long ago a reused upload went up; there is no window after which one is sent again, since an upload of 2026-11-01 still answered with the same bytes on 2026-11-05 and fal states no lifetime. The review page links the take a repeated one may duplicate by its path.
- davinci-resolve for a series. A manifest with `project.series` is an episode: the conform lays the series intro before and the outro after the main line, moves every stem and cue by the intro's length, puts the series LUT on node 1 of every picture and insert, and refuses a look or a clip whose bytes differ from those planned; a plan with no series is byte-identical to before. A master is judged against `project.loudness_target` (`loudness_off_target`, past 1 LU), and `dvr-verify` takes `--loudness-target` and `--look-reference`, the second a ninth check, `series_look`, from the luma histogram and the mean Lab colour difference against a reference episode. In the sandbox project (2026-11-05) the LUT held through the conform and through a save and reload, a master frame matched ffmpeg's `lut3d` (mean absolute difference 1.74), a graded episode read 0.88 and a colour difference of 0.18 against its reference, an ungraded control warned at 4.12 and 9.18, and a master at -15.3 LUFS passed a -16 target. The warning limits (a luma shift of 3.0, a colour difference of 2.0) and the 1 LU line are UNTESTED beyond that, and `dvr-make-look` writes cubes for DaVinci Wide Gamut and Intermediate, barely visible in an unmanaged Rec.709 project, so a series look there needs a display-referred cube.
- Speech inside a take. `dvr-transcribe --check` also listens to every generated take whose own sound plays as ambience or effects, and records `speech_in_take` for speech nobody scripted and `speech_doubled` for a line the take already speaks while a voice stem says it again, with the seconds, the words heard and the route that draws the voice out with Demucs. On 12 takes of one series, 7 held no voice and 5 held 1.85 to 6.59 s, two of them doubling a stem; the bars (1 s, 2 words, 60 percent of a stem's words) sit between those numbers and are UNTESTED beyond them.
- Contracts: series-bible 0.1.0, new, owned by dramaturgy and read by dramakit and, for consent, by falkit; production-package 0.13.0 (`brief.series`, `assets[].plate_id`, `series_delta`, `tail.canon`); assembly-manifest 1.3.0 (`project.series` with the look, intro and outro, and the series loudness in the existing `project.loudness_target`); review-page 0.8.0 (the drama `canon` list, whose open entries are among the needs); generation-plan 0.10.0 (`series`) and generation-ledger 0.6.0 (`series_id`).

### Fixed

- `dvr-prepare` skipped the series intro and outro, so the conform refused their AAC sound; it prepares them with the shots now.
- Episodes of a series repeat their request ids in one ledger, so their take numbers collided; a series plan marks each take with a hash of its plan id, which keeps the id of a marked request at 109 characters or fewer.
- `dvr-manifest bind` numbered a redraw as attempt 1 beside the shot's own first take and refused two files for it; a redraw now counts after the shot's own tries.
- A request that fixes a picture was held by the findings of that picture, the ones it exists to repair, and is no longer.
- The redraw of a shot about writing, lettering or a sign no longer carries a blanket ban on text, only "no other text".

## [0.12.1] - 2026-11-05

### Changed

- Upgrading: the plugins move in lockstep. dramaturgy 0.12.1 writes production-package 0.12.0, generation-plan 0.9.0 and assembly-manifest 1.2.0, which an older dramaturgy, fal-media and davinci-resolve refuse; fal-media 0.12.1 writes generation-ledger 0.5.0, which an older davinci-resolve and an older dramaturgy refuse, and dramaturgy 0.12.1 refuses a 0.3.0 or 0.4.0 export with its version named, so the ledger is exported again after the update. Each plugin writes its review-page section as 0.7.0, and the bundled page still reads a 0.6 section. dramaturgy still reads every package from 0.1, fal-media every plan from 0.1 and davinci-resolve every manifest from 0.1 and every ledger from 0.1.
- A plan with key shots now asks for two candidates of each key request, so it costs one extra take per key request unless `falkit plan candidates PLAN --n 1`. On a copy of the data home of one 3-minute music film (2026-11-05), the 0.12.1 export of its package changed only the prompts of its seven takes made against the song, a plan with no key request priced exactly as under 0.12.0 ($52.79 expected, $173.85 in the worst case) and adopted the same in a dry run, and the same plan with three key shots priced $2.59 more expected and $2.72 more in the worst case.
- The packages of fal-media's speaker measure (torch, torchaudio, speechbrain 1.1.1) are optional: without them only `falkit measure sound --speaker` stops, and `falkit doctor` warns.
- dramaturgy's exports check the vocal stem: a `brief.song.vocal_stem` whose file is gone or whose bytes no longer match its sha256 refuses both exports (exit 2, the path and both hashes named), since a take made against the song is sent a slice of it and the manifest passes its hash on. davinci-resolve reads `project.vocal_stem` without checking that hash.
- All four plugins carry 0.12.1, the bundle too.

### Added

- Key shots and the register of a piece. A package marks its opening image, its turn and its ending image (`shots[].key`) and may name a register (`brief.register`) whose band bounds how long a shot holds, from a documentary-montage hold table (production-package 0.12.0); SHT-072 warns at runs of shots of one length, SHT-073 at a key shot that does not stand out, and TIM-018 at a hold outside its band. The key travels to the request (generation-plan 0.9.0) and the shot of the manifest (assembly-manifest 1.2.0): fal-media makes two candidate takes of a key request, priced in the estimate; a read-only `take-pick` agent offers a pick between two passed candidates, asked in both orders and held only when both name the same take, which becomes the kept take only on the user's word (review-page 0.7.0); davinci-resolve's bind follows the take the ledger marks kept, and its CDL proposal leads each scene with its key shot. Every value is UNTESTED on a film, and whether the pick agrees with a person is unmeasured.
- Music-video craft. A brief may record the user's lyric file (`brief.song.lyrics_file`), which the review round places against the shots; a take made against the song is sent the slice of the vocal stem, else of the full mix, with a `singing` block in its H3 prompt; SHT-058 lets a wide performance sung from behind or in profile through; SHT-074 and SHT-075 keep story pictures in a music video and its interludes, and SHT-076 has the judge look for a lyric illustrated literally. The manifest marks a take made against the song (`song_sync`, assembly-manifest 1.2.0), and `dvr-transcribe --check` hears only such a shot's lip-sync line as sung. The values and the singing sentences are UNTESTED.
- The cut round. `dramakit review view --cut` reads a bound assembly manifest and writes contact sheets of three frames a shot, scripted checks of the cut and a motion reading, for the `cut` pass of `drama-review` and its six rules (SHT-077, SHT-078, SHT-079, SCR-040, SCR-041, TIM-019). The pass ships uncalibrated: a pilot of two isolated judge runs on one film's cut found its real late hook and showed that the planted boards need a redesign before a calibration round.
- The voice of a speaker, for display: `falkit measure sound --speaker` compares each speaking person's voice in a take with their voice line by ECAPA speaker embeddings (generation-ledger 0.5.0, review-page 0.7.0), with no threshold and no take measured.
- Contracts: production-package 0.12.0 (`shots[].key`, `brief.register`, `brief.song.lyrics_file`), assembly-manifest 1.2.0 (`key`, `song_sync`), generation-plan 0.9.0 (`requests[].key`), generation-ledger 0.5.0 (`files[].metrics.speaker`) and review-page 0.7.0 (an attempt's `pick`, `metrics.speaker`).

## [0.12.0] - 2026-11-05

### Added

- Measures of a fetched still or take, for display. fal-media finds the faces of a still or a take (YuNet) and scores each against the face pictures of the person the request shows (AuraFace), with the colour of the skin and its drift, and hears whether a take's sound follows the audio it was given and how far the voice leads or lags the lips (Face Landmarker, read against ITU-R BT.1359-1). The measures go into generation-ledger 0.4.0 (`metrics`) and onto the review page, with each person's face drift across the film's takes (review-page 0.6.0). Of these, only the relip offer below acts on one; every floor was set on one CC0 photo and synthetic sound, with no take measured (UNTESTED).
- A prefilter in front of the judge: a black, flat or repeated take fails without a judge and holds what takes it until the user passes it. The values come from one film's 139 takes, UNTESTED against takes a person labelled.
- Repairs of a take, each the user's yes: a relip offered when a take's measured lip offset falls outside +90/-185 ms, and an H3 Max insert or extension offered and priced for a flagged take, written into the plan as `repairs` (generation-plan 0.8.0). `falkit judge relip` refuses every relip today, since a lip-sync is priced by the length of an output not yet made, and no repair has run on a billed call.
- Sound at the cut. A location's ambience bed (`audio_cues[].bed`, production-package 0.11.0) plays under every scene of its place; with `source: generate` it is one request of kind `sound` to Stable Audio 2.5 (generation-plan 0.8.0, $0.20 a call, how it sounds UNTESTED). The skeleton (assembly-manifest 1.1.0) gives beds and voice-over lines a lead and a tail, which the Resolve conform places as J and L cuts, while a take's own sound and a lip-sync voice keep to their cut, a limit written down. A shot whose take makes the sound of its event (`sync_sfx` at `event_s`) asks for it in the prompt, and `dramakit takes fit` holds that second against the impact onsets of the kept take.
- Songs measured. `dvr-analyze-music` finds where the voice sings, in a vocal stem the user supplies or in one Demucs separates only behind `--separate`, finds the beats and downbeats with Beat This!, and writes them as song-analysis 0.1.0 (`--out`); `dramakit brief song` prints them for the brief, SHT-071 keeps a singing or lip-sync shot inside one stretch of the voice, and PKG-019 draws the bar lines from the downbeats.
- Checks of the cut, after bind and at the render, each reported and gating nothing: `dvr-transcribe --check` hears each voice line against its script, a sung line from the vocal stem; `dvr-manifest skin` compares the skin of each face across the in-scene cuts; `dvr-render run --plan` finds a cut that slipped by frames, a black or a frozen cut, a colour jump at an in-scene cut, with a CDL proposal toward the scene's longest shot, and a jump of the noise floor at a cut. Their limits rest on one film (UNTESTED beyond it).
- davinci-resolve: `dvr-tracks plan|apply` gives an audio track another channel layout by rebuilding the timeline under a new name and names the level change of each item, run once live on a copy in the sandbox project; a loudness target may raise a gain by up to +12 dB. The same session ran the conform and the render with its cut checks on a live Resolve and found that a DRX applied to the timeline's own graph grades nothing, so the colour skill grades each clip's graph.
- dramaturgy: story facts (`script.facts`, PKG-020) and plot holes (SCR-039, whose finding is withdrawn unless it quotes two places); review labels counted apart from the findings; every review pass judged by the read-only agent `dramaturgy:drama-judge`; `bin/dramakit` on `PATH`; H3 Max sent a sample of each speaker's voice, which takes effect once a probe sets `speech_audio` (UNTESTED).
- fal-media: a failure registry of corrections, priced restagings and prevention sentences per journal tag; H3 Max reference audio priced, and an entry refused that carries no voice of a person the take shows speaking; `journal stats` counts the passes made again and the verdicts the user overturned.
- Contracts: production-package 0.11.0 (`script.facts`, `sync_sfx` with `event_s`, `audio_cues[].bed`, `brief.song.vocal_stem`, `vocal_activity`, `downbeats_s`), generation-plan 0.8.0 (kind `sound`, `shows.people[].speaks` and `voice`, `repairs`), generation-ledger 0.4.0 (`metrics`), review-page 0.6.0 (the measures, the drift, a `relip` decision, a `sound` attempt), assembly-manifest 1.1.0 (`lead_s`, `tail_s`, `bed_for`, `sync_sfx`, `project.vocal_stem`), the first minor after its major, and song-analysis 0.1.0, new.

### Changed

- Upgrading: the plugins move in lockstep. dramaturgy 0.12.0 writes production-package 0.11.0, generation-plan 0.8.0 and assembly-manifest 1.1.0, which an older dramaturgy, fal-media and davinci-resolve refuse; fal-media 0.12.0 writes generation-ledger 0.4.0, which an older davinci-resolve and an older dramaturgy refuse, and dramaturgy 0.12.0 refuses a 0.3.0 export with its version named, so the ledger is exported again after the update. davinci-resolve 0.12.0 still reads every 1.0.x manifest.
- Python packages are now required where a command measures. fal-media's measures need numpy, opencv-contrib-python and mediapipe, while its hooks and its plan, estimate and doctor commands import none. davinci-resolve declares numpy, scipy, soundfile, Pillow, librosa, jsonschema, faster-whisper, torch, beat-this with its four helpers, demucs and opencv-contrib-python in `requirements.txt`; each command imports only what it uses, and a missing package fails that command with the one line that installs it. Model weights are fetched on first use into one cache per user and plugin, `$XDG_CACHE_HOME/mozg-video/<plugin>/weights`, from pinned hosts, and kept only when size and sha256 match: 265 MB for fal-media, up to 1.8 GB for davinci-resolve. dramaturgy still uses the standard library only.
- On a copy of the data home of one 3-minute music film, the 0.12.0 export wrote the same 93 requests with the same inputs as 0.11.0, only `contract_version` changed; `plan adopt --dry-run` kept the same outcome per request (35 adopted, 46 refused, 12 skipped; resolved input sha256 equal for 93 of 93), and `falkit estimate --plan` gave the same total ($52.79 expected, $173.85 in the worst case) with a relip reserve of $0, so 0.12.0 reopens and reprices nothing.
- The `SKILL.md` files of `fal-run`, `drama-audio`, `resolve-assemble-ai-media` and `resolve-colour` were condensed.
- All four plugins carry 0.12.0, the bundle too.

## [0.11.0] - 2026-11-04

### Added

- Takes judged at their joints. The plan export writes each joint between two takes on both requests (`joins`, generation-plan 0.7.0): every cut within a scene, every continuous joint and the cuts into and out of an insert, a reuse through its window of the take it plays. fal-media judges each joint as a pair once both takes passed their own judge (`falkit judge pair`), counts the joints in the coverage and the done check, and draws them on the review page (review-page 0.5.0). A pair fault is a flag for the user: pair redraws stay off until the hits and false flags of the pair judge are measured.
- The takes come back to the package. The ledger export of fal-media (generation-ledger 0.3.0) carries what the judge saw at each out point, the usable stretches and impact onsets of each take and the take each cut keeps; dramaturgy reads it (`dramakit takes observe`, `takes fit`) and proposes a start state, a carried sentence, a retake or a window, each the user's yes or no on the review page. Run on the contract examples only.
- A take may open on the end of the take before it: `first_frame_source: take_end` in the package becomes the media form `@frame:<request>:<seconds>`, which fal-media cuts, refuses near black and mends by drawing the source take again. UNTESTED on fal.
- fal-media: the judge writes a prior before it answers and gains the contact, reflection, clear-frame, end-state, light-on-people, medium and skin-colour questions; the scan of a take finds impact onsets (scan version 2); one probe per premise class goes before the rest of its class, with a warning while a class is untried.
- dramaturgy: production-package 0.10.0 (`first_frame_source`, `premise`, tracked `scope`, `style_family`, a location's `light` and `close_spec`); the light of the place and the close detail in the prompts; rules SHT-066 to SHT-070 and a ninth question for SHT-050; every voice stem sits above the cues in the ducking order.
- davinci-resolve: `dvr-mix` gain targets, suggested fades, the summed mix and `apply`; the residual of a master against the mix the timeline held (`dvr-render run --plan`, reported only); the render returns Resolve to the Edit or Color page it found; traps measured in the sandbox project on 2026-11-04.
- Contracts: production-package 0.10.0, generation-plan 0.7.0 (`joins`, `premise`, `shows.light`, `shows.medium`, `shows.people[].seen_in`, `@frame:`), generation-ledger 0.3.0 (`impacts`, `observed`, `usable`, `kept`), review-page 0.5.0 (judged joints, observed takes); the production-package and assembly-manifest schemas describe the `duck_priority` order, the higher number on top, with no change of shape.

### Changed

- Upgrading: the plugins move in lockstep. dramaturgy 0.11.0 writes production-package 0.10.0 and generation-plan 0.7.0, which an older dramaturgy and an older fal-media refuse; fal-media 0.11.0 writes generation-ledger 0.3.0, which an older davinci-resolve refuses, and an older `falkit` refuses a stored scan with an impact onset and reads the upload record of a frame as a damaged row. Judge records filed before 0.11.0 go stale where today's sheet differs, and `falkit judge backfill` has them judged again.
- On a copy of the data home of one 3-minute music film, the 0.11.0 export wrote the same 93 requests with the same inputs as 0.10.0 except `joins` on the 69 video requests, and `plan adopt --dry-run` kept the same outcome per request (35 adopted, 46 refused, 12 skipped; resolved input sha256 equal for 93 of 93), so 0.11.0 reopens nothing.
- A fresh calibration round of the judge on the takes of one film, one isolated judge per take on the 0.11.0 sheet. Held out, 14 takes: of 5 rejected by the reviewer 4 redrawn and 1 passed; of 2 rejected by the agent 1 redrawn and 1 passed; of 5 passed with a named fault 1 redrawn, 1 flagged and 3 passed; both clean takes passed; the leaked take was flagged and is reported apart. The fault a reviewer named at the review of the cut was caught in 4 of 13 takes (1 of 13 under 0.10.0). One wording fix was made on the tuning half (the prior's example, an empty list where a plan lists no people or props, a take sent no first frame); 11 of 52 answers were refused for their format: the five before the wording fix were judged again on the new sheet, and each later refusal passed on one retry with the refusal message. `light_people` and `medium` were asked of no take, since no plan of that film sets `shows.light` or `shows.medium`: UNTESTED. Hits on other films: UNTESTED.
- The `SKILL.md` files of `fal-run` and `fal-plan` were condensed.
- All four plugins carry 0.11.0, the bundle too.

### Fixed

- fal-media: the 0.9.0 calibration sentence "none of 4 clean ones" was wrong. A review of the cut found faults in four takes of the round: two held-out clean takes are rejected (a broken mirror reflection, a figure inside the mirror), one tuning take gains an anatomy fault and one a swing that breaks the glass with no contact. The halves keep their membership. On the 14 held-out takes the recorded decisions are now: of 7 rejected takes 4 redrawn, 1 flagged and 2 passed; of 5 passed with a named fault 2 redrawn, 2 flagged and 1 passed; both clean takes passed. The leaked take is reported apart (flagged).

## [0.10.0] - 2026-11-03

### Added

- Quality records across the suite. A judge finding becomes a QC record of the file it judged (`blocker`, `issue` or `fyi`, with a category, a disposition and who decided it), carried by generation-ledger 0.2.0 and drawn by review-page 0.4.0 as QC rows by shot. fal-media holds every request that takes a picture with an open blocker or a newest user `redo`, and calls a plan done only when each chosen file has a current judge record or the user accepted it unjudged in writing; davinci-resolve binds no attempt with an open blocker or a newest user `redo`. Only the user clears a blocker or waives an error: an agent's pass needs a written reason and never clears a blocker.
- fal-media: `falkit judge status` and `judge backfill`; a picture that loses most of the colour of the one it was made from is a finding (`shows.palette` exempts a monochrome film); `plan check` refuses a prompt that lost a sentence of `context.prompt_literals`; seed markers tell the takes of one request apart on endpoints without `end_user_id`; `falkit budget allow` records a retake allowance in the user's own words; a request refused twice is held; a ledger checkpoint; a `SessionStart` hook after a compaction or a resume; plain MiniMax H3 pinned and priced.
- dramaturgy: production-package 0.9.0 (`brief.palette`, the decider of a waiver, the insert sound `duck`); the export writes generation-plan 0.6.0 and the manifest skeleton as assembly-manifest 1.0.0; the profile `h3@1`; rules CHR-026, CHR-027, SHT-063, SHT-064 and SHT-065; each gate shows the film's review page and asks Approve or Reject.
- davinci-resolve: `dvr-manifest` reads and writes assembly-manifest 1.0.0 and lifts 0.1 to 0.4 in memory; `bind` weighs the QC records of one or several ledgers and refuses a generated take nobody judged unless the user gives `--accept-unjudged REASON`. The conform gives each audio track the channel layout of its files, sets `project.fit` and `project.take_sound`, mutes the takes that should be silent, places stills, holds, title cards and dissolves, plays the beds `dvr-prepare` bakes with dips under `own` and `duck` inserts, writes report version 3 with an `items` map, and audits fit, length, muted takes and the file each clip plays. New: `dvr-prepare reel`, `dvr-mix plan`, `dvr-project open|create`, `dvr-doctor launch`, `dvr-manifest notes`, `dvr-render review` and the `review` delivery profile, and the master check judges the sound from its samples. The Resolve calls behind these never ran live (UNTESTED).
- Contracts: production-package 0.9.0, generation-plan 0.6.0 (`shows.palette`, `context.prompt_literals`), generation-ledger 0.2.0 (`qc`), review-page 0.4.0 (QC rows, a muted shot), assembly-manifest 1.0.0, the first major of a contract: the fields it removes are refused with a message that names 1.0.0.
- Trigger evals: each plugin ships `evals/` for `claude plugin eval`, 27 cases for fal-media, 77 for davinci-resolve and 43 for dramaturgy, each skill with three requests it must take and near misses a sibling owns.
- `tools/lint_skills.py` enforces 20,000 characters for a `SKILL.md`, the description shape (the capability, then "Use when", then "Not for" naming the sibling in `(use name)`), a generated table of contents in every reference over 100 lines, and no emphasis caps in prose.

### Changed

- Every skill description was rewritten capability first, each body's "When to Use" cut to one scope line and the redirects that agree with its description, and emphasis caps such as NEVER and MUST replaced by rules in lower case with their reasons. Trigger evals before and after, one run each on Sonnet (2026-11-03): fal-media 27 of 27 both times, davinci-resolve 75 of 77 then 71 of 77, dramaturgy 40 of 42 then 40 of 43. Every miss after the rewrite loaded no skill at all, and the six descriptions widened after that run are not measured again.
- Upgrading: the plugins move in lockstep. An older `falkit` reads a verdict row with `disposition` or `codes` as a damaged line, and an older `dvr-manifest` cannot read assembly-manifest 1.0.0, so update every install that shares a data home together. The 0.10.0 export of one 3-minute music film's package writes the same 93 requests with the same inputs as 0.9.0, only the journal `context` and the contract version change; `falkit plan adopt --dry-run` keeps what it kept before, so nothing is reopened and nothing is to be priced again.
- All four plugins carry 0.10.0, the bundle too.

### Removed

- fal-media no longer ships the generation-ledger and review-page schemas, which only its tests read; each install is 34,195 bytes smaller.
- davinci-resolve no longer ships the production-package schema (41,385 bytes smaller), and library code that no command, hook or skill used is gone.

### Fixed

- The Resolve guard blocks with a reason (exit 2) when its own code fails to load or fails outside its error handling; such a fault used to exit 1, which Claude Code does not treat as a block.
- The JSON every plugin reads refuses an integer a float cannot hold and a number of more than 4,300 digits as JSON, and `ffprobe` output with a repeated key (two FLAC comments joined, `ffprobe` 6.1.1) is refused by name instead of read with one value lost.

## [0.9.0] - 2026-11-02

### Added

- fal-media: the physical judge watches a take's motion and draws a failed picture again. `falkit judge scan` decodes every frame once and finds a cut, a flash, black frames, a freeze and a bad start; `falkit judge sheet` shows a take as contact sheets of 12 cells at four frames a second with its last frame large, and asks timed questions that name cells: a person or prop that appears or vanishes, a count that changes, merged limbs, morphing, and from the shot's `shows.motion` whether the action happens, the end state is reached and a locked-off shot holds. The decision gains `redraw`: a take with a critical fault, a still whose two edits are spent and a first or last frame whose framing failed are drawn again by `falkit judge redraw` from the prompt amended with the judge's fix sentences, at most twice per request, inside a redraw reserve that `falkit estimate --plan` keeps; a take is judged against the request its call sent. A calibration round on the takes of one film is kept as a replay fixture: on its held-out half (14 takes) 4 of 5 rejected takes were redrawn and none of 4 clean ones. The scan's thresholds, the hit rate beyond that film and whether a redraw cures the fault are UNTESTED.
- dramaturgy: `dramakit package export` writes generation-plan 0.5.0, whose video requests carry `shows.motion` (start state, action, end state, camera words, `static`) for the motion judge. A first or last frame at a medium close-up or closer sends its people ahead of the place plate with a sentence that keeps the camera close (UNTESTED on fal).
- generation-plan 0.5.0: `shows.motion` on a video request, and `redraws` on a request that draws another again.
- review-page 0.3.0: the decision `redraw`, the seconds of a judge finding and the request a redraw replaced.

### Changed

- The physical judge counts a figure in a mirror or glass as a person unless it copies someone in view, after a calibrated take with two extra figures in a mirrored wall was passed as reflections.
- The replay expectations of the two calibration rounds of 0.8.0 move from `flag` to `redraw` for the takes with a critical fault (4 of the first round, 6 of the second), and the replay helper adds cells to a timed failed answer.
- `falkit plan adopt` carries a passed redraw chain over. The adoption row gains an optional `redraw_step`, which an older `falkit` reads as a damaged line, so update every install that shares a ledger home first.
- All four plugins carry 0.9.0, the bundle too.

### Fixed

- The judge's last frame in 0.8.0 was the frame about one second before the end, so the ending of a take was never judged; it is now the last decoded frame, and every time comes from the decoded frames.

## [0.8.0] - 2026-11-02

### Added

- fal-media: a physical-world judge for every fetched still and take. `falkit judge sheet` builds a numbered question sheet from the plan (anatomy, support, interpenetration, duplicates, a flash of another scene, the people, faces and clothes, sizes measured as ratios, debris, the place, its light and the framing), the agent `physical-judge` (Sonnet, `Read` only) answers it with the picture alone, and `falkit judge record` decides pass, fix or flag. `fal-run` and `fal-assets` run it after each fetch. A still that fails a critical or major question is repaired by `falkit judge fix`, an edit on `nano-banana-pro/edit`, at most twice, inside the worst case that `falkit estimate --plan` now reserves for it; a take is flagged at the gate, and its motion is not judged. Two calibration rounds on one film by hand-started agents are kept as replay fixtures; the judge's hit rate and whether an edit repairs the fault are UNTESTED.
- dramaturgy: production-package 0.8.0 gives a character `height_cm`, a prop `size_cm` with its `size_axis`, and a staged subject a `face` ruling (`out_of_frame` or `hidden`); new rule CHR-025 asks for the sizes where a prop shares a shot. The prompts gain the part `scale`, one size sentence for each sized prop against a person or another prop, and the part `cast`, a short look line for each person in a take that opens on a first frame. Whether either holds on fal is UNTESTED.
- generation-plan 0.4.0: a request carries `shows`, what its picture is to show (the people with their heights, clothes, face rulings and reference pictures, the props with their sizes, the place), and a fix carries `fixes`, the request whose picture it edits. The judge builds its questions from `shows`, so a plan without it gets the general questions only.
- review-page 0.2.0: an attempt shows the judge's decision, the failed questions with the judge's evidence, the minor remarks apart and the picture a fix repaired; a flagged take nobody answered is a need at the gate.

### Changed

- `falkit plan adopt` carries a passed fix chain over to a plan exported again, refuses a picture the judge flagged unless a user passed it, and stops when the generation journal cannot be read. The adoption row gains an optional `fix_step`, which an older `falkit` reads as a damaged line, so update every install that shares a ledger home first.
- All four plugins carry 0.8.0, the bundle too.

## [0.7.1] - 2026-11-01

### Added

- fal-media: `falkit plan adopt NEW --from OLD --reason TEXT [--step ID]... [--dry-run] [--json]`. A package exported again with only the wording of its prompts changed no longer reopens the work already passed: a request of the new plan takes over the verified take of the same request in the old plan when the id, kind and endpoint match, the old take is not judged redo, and the resolved inputs differ in nothing but the prompt. Each adoption is one `adopted` row of the ledger and holds only while the new request's input stays the same; `plan status`, `plan next`, `ledger export` and the review page count the adopted call as the take. An older `falkit` reads the new row as a damaged line, so update every install that shares a ledger home first. Tested offline; UNTESTED against rows a live hook wrote.

### Changed

- All four plugins carry 0.7.1, the bundle too.

## [0.7.0] - 2026-11-01

### Added

- A take can end on a picture. Production-package 0.7.0 adds `shots[].last_frame`, sent as `end_image_url` on H3 Max and Seedance 2.5 image-to-video: an edit of the shot's own first frame, the first frame of the next shot joined by a cut, or a frame drawn from the plates. New rule SHT-062 checks it, and SHT-060 reads the brief of a synced shot's last frame. Whether a take lands on its last frame is UNTESTED on fal.
- A shot that opens on a first frame is prompted by motion alone (start state, action, camera, sound, end state), about half the words, without the cast and setting the picture already shows; a static shot adds that the camera stays locked off and the framing holds. Whether this cures the pull-out of image-to-video close-ups is UNTESTED.
- fal-media: a generation journal, `journal.jsonl` beside the ledger, with the exact input of each call, how it ended, and every verdict with tags from a closed list (`falkit review --by agent|user --tag`); `falkit journal list` and `falkit journal stats` read it. Generation-plan 0.3.0 carries the `context` of each video request into it.

### Changed

- All four plugins carry 0.7.0, the bundle too.

## [0.6.0] - 2026-11-01

### Added

- Faces held from shot to shot. Production-package 0.6.0 adds `turn`, how far a staged face is turned from the lens, and `view`, which view of a face a picture shows. `dramakit faces crop` cuts a kept face sheet into one picture per view, and the export sends each first frame and each shot that takes references the view that fits the facing and turn of its character.
- A first-frame prompt frames a face by the body (waist up, chest up) instead of a shot size, repeats the identity anchors of each character, and lights the face apart from the light of the style.
- Four warnings for a first frame that is the only source of a face: SHT-058 (the face turned away or in profile), SHT-059 (framed wide), SHT-060 (an open mouth in the start state or the brief of the frame) and SHT-061 (the performance shots framed alike).
- fal-media: `falkit recast` offers a take rejected for its face a recast with `minimax/h3-max/recast` from the front view of the face sheet, priced at the takes gate and with consent for the photo; whether the lip-sync and the wardrobe survive is UNTESTED.

### Changed

- `falkit ledger export` takes several plans, and `dvr-manifest bind` counts a call with no attempt number after the earlier ones of its shot, so the newest usable take wins and a failed recast falls back to the take.
- All four plugins carry 0.6.0, the bundle too.

## [0.5.0] - 2026-11-01

### Added

- A film folder, `<project>/<FilmName>/`, named at G1. The package carries `brief.film_folder` (production-package 0.5.0), the plan `film_folder` and an `out` per request (generation-plan 0.2.0), the manifest `film_folder` (assembly-manifest 0.4.0). The drama files go to `drama/`, fetched files to `media/` by kind with every take attempt under `media/takes/<shot>/`, prepared media to `media/prepared/`, Resolve plans and copies to `resolve/`, the delivered film to `delivery/`; `.mz` keeps run state only.
- A review page at every gate (contract `review-page` 0.1.0), `<film>/review/index.html`: `dramakit review page`, `falkit review-page` and `dvr-review-page` each write their section and open it. It shows the whole gate message, what needs a decision, the brief and its beats, a timeline strip, storyboard cards with the shots changed since the last approval marked, the references, an animatic, every take attempt and the montage with its render and QC; the chat keeps a short summary before Approve or Reject.
- `dramakit package export --sketch-plan` plans review-only sketches (nano-banana-2.1 at 1K) of the shots that changed since the last approval; a sketch never reaches an export.

### Changed

- dramaturgy: `drama-brief` asks the resolution at G1 with its price per second of take; a place plate is held empty and new rule CHR-024 warns when the style line names a character, place or prop; a first frame composes its plates into the moment of the brief; song beat edges sit on whole bars; judged rules with nothing to read stay idle; smaller rule fixes are listed in its CHANGELOG.
- All four plugins carry 0.5.0, the bundle too.

### Fixed

- fal-media: a phone JPEG photo is a picture again. ffprobe gave it the length of one frame, so `plan check` and `media prepare` called it a video and refused it for `image_urls`.

## [0.4.2] - 2026-11-01

### Fixed

- fal-media: the preview that fal's MCP server adds beside a finished image is no longer recorded as an output. `falkit fetch` refused it, so the image was never verified and every request waiting on it stalled; a call stored with such a link is verified from the file already fetched, with no new call.

### Changed

- All four plugins carry 0.4.2, the bundle too.

## [0.4.1] - 2026-11-01

### Added

- Silent song sections: `brief.song.sections[].silent` marks a stretch of the song file that holds no bars of the song (silence padded before or after it, a pickup before the first downbeat, the ring-out after the last hit). dramaturgy counts the bar grid from the first section that is not silent (PKG-019) and warns of a take made against the song that follows silent sections alone (SHT-057).
- Contract `production-package` 0.4.0 with that field. dramaturgy reads 0.1 to 0.4 and writes 0.4.0; `assembly-manifest` stays 0.3.0, since it carries no sections.

### Changed

- All four plugins carry 0.4.1, the bundle too.

## [0.4.0] - 2026-10-31

### Added

- Inserts across the suite: a short shot laid over the picture of a longer one (`insert_over`, `at_s`) that adds no time, its sound under, added or its own (`insert_sound`). dramaturgy plans and checks them (SHT-054 to SHT-056), fal-media cuts the sound a synced insert follows (`@part:`), davinci-resolve places them on V2 and up and lays or cuts their sound (see the changelog of each plugin).
- A face that speaks or sings on H3 Max: a shot may open on a drawn first frame (`first_frame`, an asset of kind `first frame`), and its request goes to image-to-video with the voice or the song as target audio. Sung lip-sync was seen once this way; speech is UNTESTED.
- Contracts `production-package` and `assembly-manifest` 0.3.0: `insert_over`, `at_s` and `insert_sound`, and in the package `base_sync` and `first_frame`. Readers take 0.1 to 0.3, writers write 0.3.0. `generation-plan` stays 0.1.0 and gains the string form `@part:<request id>:<from>:<to>`.
- A chain test of a talking piece with three inserts, from the package through the plan, the manifest and bind to the conform plan.

### Changed

- All four plugins carry 0.4.0, the bundle too.
- dramaturgy: recorded review findings and decisions name a list item by its id (`script.beats[b3].summary`), so a beat or a shot added in front no longer breaks PKG-011 or drops a waiver; and every skill that briefs a judge states one rule for `not_applicable`.

## [0.3.0] - 2026-10-31

### Added

- Takes and windows across the suite: a generated shot asks the generator for a take and shows a window of it, a shot may show a window of another shot's take, and a take of a music video can be made against the song. dramaturgy plans and checks them, fal-media cuts the song slice a synced take sends (`@slice:`), davinci-resolve binds and places the windows (see the changelog of each plugin).
- Contracts `production-package` and `assembly-manifest` 0.2.0: `take_s`, `take_from`, `song_sync`, windows on generated shots, part seconds in `planned_s`, and the song's `bpm` and `beats_per_bar`. Readers take 0.1 and 0.2, writers write 0.2.0. `generation-plan` stays 0.1.0 and gains the string form `@slice:<path>:<from>:<to>`.

### Changed

- All four plugins carry 0.3.0, the bundle too; davinci-resolve goes from 0.1.0 to 0.3.0, so the suite has one number.
- Updating the bundle does not update its plugins: each installed plugin is updated on its own (seen 2026-10-31, when the bundle at 0.2.0 kept dramaturgy and fal-media at 0.1.0). The README says to update each plugin.

## [0.2.0] - 2026-10-31

### Added

- README banners for the marketplace and each plugin, generated on fal.ai with nano-banana-pro on 2026-10-31, and Mermaid diagrams: the suite flow in place of the ASCII drawing, the dramaturgy skill chain, the fal-media spend guard and the davinci-resolve assembly path.

### Changed

- fal-media and dramaturgy 0.2.0: H3 Max, fal's model built on MiniMax H3, beside Seedance 2.5, and the user's own user-scope `fal` server with a key header as a second sign-in route (see the changelog of each plugin). davinci-resolve stays at 0.1.0.
- The repository rule on fal keys in `CLAUDE.md`: the user's own user-scope `fal` server may carry a key header that the user set up; the plugin still holds no key, and a key is never read, printed or written to the repository.

## [0.1.0] - 2026-10-31

### Added

- Marketplace `mozg-video` with plugins `davinci-resolve`, `fal-media`, `dramaturgy` and the bundle `mozg-video-suite` (manifests only).
- Root tooling: ruff, mypy strict, pytest, pre-commit, Makefile.
- Commit-message hook: one line, at most 6 words, no AI attribution.
- Suite layout rules (tested): marketplace and manifests agree, bundle dependencies resolve, no plugin imports another.
- Contract schemas 0.1.0 for `generation-plan`, `generation-ledger` and `production-package`, with the contract rules in `contracts/README.md`.
- `tools/sync_contracts.py` copies each schema to its consumers (`contracts/consumers.json`) and reports drift with `--check`; the copies are committed.
- `make check` now also runs the contract drift check and `claude plugin validate --strict` on every plugin.
- Chain tests in `tests/chain/`: the command lines of the three plugins, run as their READMEs show, on generated media and on both production-package examples (`dramakit package export`, `falkit plan check`, `dvr-manifest bind` and `check --strict`, `dvr-conform plan`); skipped on a machine that lacks a program they run or an ffmpeg encoder they need.
- `tools/skill_text_rules.py`: three text rules for skills (a fenced `python3` call carries `-I` or `-P`, a fenced angle-bracket placeholder is listed with its meaning, no run count is quoted), switched on per plugin in `tools/skill_rules.json`; on for `dramaturgy`.

### Changed

- `production-package` 0.1.0, edited in place: `scenes[].transition` is removed (the first shot of a scene carries the joint between two scenes) and `audio_cues[].file` is added for a cue from the user or the library.
- `production-package` 0.1.0, edited in place again: `characters[].looks`, `shots[].looks` and the optional `identity_anchors.build` are added, and `assets[].subject_id` may name a look. The `harbour-morning` examples follow the plate light of `dramaturgy`: the fisherman's plate brief names no light of its own, and the generation plan carries the new light sentences.
