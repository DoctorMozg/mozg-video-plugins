![animation](../../docs/images/banner-animation.jpg)

# animation

2D animation and 3D stage takes for the shots of a film, made without generative video: rigged cutout characters with mouth-chart lip-sync, motion graphics, multiplane parallax, frame-by-frame drawing, and three.js stages of GLB set pieces, cutout cards and primitives matched to a reference frame. A shot that `dramaturgy` marks as animated is drawn here from a scene or stage file, rendered in headless Chrome one frame at a time, and handed to the assemblers as a take, beside the takes `fal-media` makes. Part of the `mozg-video` marketplace. The package and command line are `animkit`.

Version 0.48.3. The 2D scene model, the 3D stage and the pipeline into the edit are built. The lip-sync heard against its words, the joints of AI-art parts at full size and the 3D stage match loop are weak or UNTESTED, as the tables below say. History is in [CHANGELOG.md](CHANGELOG.md).

## Requirements

- Python 3.11 or newer, ffmpeg, and Chrome or Chromium.
- Lip-sync needs Rhubarb Lip Sync 1.14.0 on the `PATH`.
- Optional packages and models, each for named commands: `vtracer` and `psd-tools` for `import` of PNG and PSD, `onnxruntime` for `depth`, `panel split` depth and `stage camera`.
- `animkit doctor` lists each program, package and model, where it was found, and the install line of each one that is missing. It exits 1 when Chrome or ffmpeg is missing.
- `animkit doctor --fetch NAME` fetches one pinned model into the weights cache shared with the other plugins, kept only when its size and SHA-256 match.

| Model                     | Needed for                     | Size    | Licence    |
| ------------------------- | ------------------------------ | ------- | ---------- |
| `depth-anything-v2-small` | `animkit depth`, `panel split` | 99 MB   | Apache-2.0 |
| `moge-2-vitl-normal`      | `animkit stage camera`         | 1324 MB | MIT        |

Without MoGe-2, `stage camera --intrinsics FILE` reads the answer of fal moge-3 instead. The plugin makes no paid call itself.

## Install

```bash
claude plugin marketplace add DoctorMozg/mozg-video-plugins
claude plugin install animation@mozg-video --scope project
```

Scopes, the bundle and updating are in [docs/getting-started.md](../../docs/getting-started.md).

## Skills

| Skill         | What it does                                                                                                                                                                                                                                          | When it loads                                                                   |
| ------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------- |
| `anim-rig`    | Builds, imports and checks a 2D cutout character from SVG, PSD or PNG art, with parts, pivots, mouths and eyes. Cuts part sheets from a flat master (`animkit cut`) and checks the rig (`animkit rig check`)                                          | 'rig this character', 'import my layered art', 'check the puppet'               |
| `anim-shot`   | Writes one animated shot as a scene: poses on twos, `move`, `squash`, `blink`, `walk`, `idle`, `lipsync`, the multiplane camera, kinetic type, morphs and exposure sheets                                                                             | 'animate this shot', 'make a little cartoon', 'explainer animation'             |
| `anim-stage`  | Builds a 3D stage take from GLB set pieces, cutout cards and primitives, matched to a reference frame: camera, `stage cards`, `stage scale`, `stage check`, `stage probe`, rounds of `stage compare` and the `stage-judge` agent, then `stage render` | 'make this frame in 3D', 'stage the props'                                      |
| `anim-render` | Renders scenes to takes, checks them by frames and `ffprobe`, runs the `anim-judge` agent on a judge sheet, and hands the takes to the edit beside fal's ledger (`takes export`) or alone (`takes manifest`)                                          | 'render the animation', 'export the animated takes', 'cut in the cartoon shots' |

2D and 3D shots share one node rule (parents, absolute keys, `animkit migrate` for version 1 files). Two agents answer judge sheets: `anim-judge` for a take and `stage-judge` for two stage frames against a reference.

## Commands

Give new takes and sheets new output names. `stage round` updates its own checkpoint when it resumes or records a verdict. `-v` logs decisions and `--version` prints the plugin version. Scene and stage renders write a `TAKE.receipt.json` beside the video with the source, asset and take hashes, frame count and exact rate.

| Command                                                                 | What it does                                                                                                                                                                                                                                                                                                                       |
| ----------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `doctor [--fetch NAME]`                                                 | Lists programs, packages and models, or fetches one pinned model                                                                                                                                                                                                                                                                   |
| `scene check SCENE`                                                     | Refuses a scene file with the field and value at fault. An opaque scene (with a background) renders as H.264 `.mp4`, one without keeps alpha and renders as ProRes 4444 `.mov`                                                                                                                                                     |
| `scene visibility SCENE [--part P] [--step S]`                          | Renders each part as a mask, alone and in the scene, and prints the share of its own drawing that shows. Lists a part that moves while under 30 % visible, one that flickers and one that never shows. Exit 1 on any. Name the parts that act on a long scene, since each part is one render                                       |
| `migrate FILE [--dry-run]`                                              | Rewrites a version 1 scene or stage to version 2 with the same poses frame for frame. The old text stays beside it as `FILE.v1.json`                                                                                                                                                                                               |
| `import SOURCE --out SCENE`                                             | Makes a scene of parts from an SVG, a PSD, a PNG or a folder of PNG files (below)                                                                                                                                                                                                                                                  |
| `cut SPEC --out DIR`                                                    | Cuts a flat ink master on green into same-size part sheets `NN_part.png` in paint order, for `import --key`. The spec holds `master`, `root`, `parts`, `paint_order` and optional `cuts`, `overlap_px` (6), `ink_luma` (110) and `pad_x` (0)                                                                                       |
| `rig check SCENE [--palette COLOURS]`                                   | Lists each pivot off its part's art, each child hung off its parent's art, each mouth set without A to F, each open eye without a closed one, and with `--palette` each colour outside it. Exit 1 when anything is listed                                                                                                          |
| `lipsync AUDIO --scene S --part P [--text F] [--at S] [--phonetic]`     | Runs Rhubarb on a voice line and prints a `lipsync` action for the scene. Mouth swaps are named A to F, plus G, H and X where drawn. Rhubarb recognises English. `--phonetic` is for other languages, quality UNTESTED                                                                                                             |
| `inbetween SCENE --part P --from A --to B [--count N] [--spacing ...]`  | Interpolates two swap drawings that share their elements and attributes (numbers and hex colours only) and prints the new drawings as JSON. A first pass, correct arcs and overlaps by hand                                                                                                                                        |
| `depth IMAGE --out MAP.png`                                             | Relative depth of a picture (Depth Anything V2 Small, onnxruntime) as a 16-bit grey PNG, white the nearest. No distances                                                                                                                                                                                                           |
| `panel split PANEL --plate P1 [--plate P2 ...] --out DIR`               | Turns a flat panel into a multiplane scene. Each plate is the panel with one more object edited out, nearest first (1 to 4). `--planes` (1 to 4) cuts the background by depth, `--duration` sets the push in, `--flat` skips depth. Writes `layers/*.png` and `scene.json` (steps in `skills/anim-shot/references/panel-depth.md`) |
| `render SCENE --out TAKE`                                               | Renders every frame in headless Chrome and encodes the take, `.mp4` for an opaque scene and `.mov` for one with alpha                                                                                                                                                                                                              |
| `judge sheet TAKE --out DIR [--scene S] [--package P] [--claims F] ...` | Writes unique sampled frames with their source indices and timestamps, a grid of zooms (each top-level part, hands and shoulders at 3x), `sheet.json` and `sheet.md` with the questions Q1 to Q8 that the `anim-judge` agent answers                                                                                               |
| `judge record SHEET --answer FILE`                                      | Checks the answer against the sheet and writes `verdict.json`. Exit 1 on a blocker or a major finding, or on a refused answer                                                                                                                                                                                                      |
| `takes export --take SHOT SCENE TAKE ... --ledger-id ID --out F`        | Checks the render receipt and compares size, rate and frame count to the scene and writes a generation-ledger export with provider `animation`, state `verified` and no cost, for `dvr-manifest bind` and `dramakit takes`. `--film FILM` also writes the film's review-page section                                               |
| `takes manifest --take SHOT SCENE TAKE ... --manifest-id ID --out F`    | For a film of takes alone, with no production package: writes a bound assembly manifest that `ffkit render` reads as is. Takes play in the order given. `--stem KIND FILE [AT_S]` or `--stems FILE` add sound, `--series` and `--episode` file the episode. A folder for `TAKE` prefers the newest take with a matching receipt    |

### Import

`animkit import SOURCE --out SCENE` reads layered art and writes a scene with no tracks. `--fps` (24), `--duration` (4) and `--background` set the frame.

- In SVG, each group with an id or Inkscape label is a part. In PSD, each group and each top-level layer.
- Nested groups are child parts. A group or folder named `NAME_swaps` holds the drawings of part `NAME`.
- A layer or shape named `pivot` sets the pivot (in SVG also `data-pivot="x,y"`). Without one a child pivots where its pixels overlap its parent, else on its centre.
- PSD and PNG are traced to flat-colour paths with vtracer.
- For PNG part sheets: `--parent CHILD=PARENT` hangs one part on another, `--key COLOUR` clears a flat ground, `--palette COLOURS` snaps colours, `--mirror TARGET=SOURCE` makes a mirrored part and `--rest PART=DEGREES` lowers a raised arm.

Art layout and the measured behaviour of AI part sheets are in `skills/anim-rig/references/art-layout.md`.

### Stage

`animkit stage` works on a stage file: objects in metres placed by relations, a camera with its intent, light, environment and look (`miniature`, `realistic` or `toon`). GLBs, card PNGs and an HDRI are read from beside the stage file. Format in `skills/anim-stage/references/stage-format.md`, the match loop in `skills/anim-stage/references/match-loop.md`.

| Command                                                                               | What it does                                                                                                                                                                                                                                                                                   |
| ------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `stage check STAGE`                                                                   | Refuses a stage file with the field and value at fault                                                                                                                                                                                                                                         |
| `stage camera REFERENCE [--intent ...] [--intrinsics FILE]`                           | Prints a camera block (lens, height, pitch, roll) and the estimate behind it, from MoGe-2 run locally. Intent is `establishing`, `wide`, `medium`, `close` or `insert`. Pin the camera before any likeness check                                                                               |
| `stage compare REFERENCE STAGE --out SHEET.png [--at S]`                              | Writes a sheet (reference, stage, onion skin, edges) and prints SSIM per cell of a 3x3 grid, palette distance in CIEDE2000, edge density and tone                                                                                                                                              |
| `stage judge sheet\|record`                                                           | Writes the two plates and questions of one A/B judgement for the `stage-judge` agent, then checks its answer and writes `verdict.json`                                                                                                                                                         |
| `stage round prepare\|resume\|record`                                                 | Keeps reference and candidate hashes, stills and the judge verdict in one resumable round. A tie keeps the incumbent.                                                                                                                                                                          |
| `stage orientations STAGE PROP --out SHEET.png [--at S]`                              | Shows the named prop at four local yaw angles on one sheet.                                                                                                                                                                                                                                    |
| `stage probe STAGE [--at S] [--every-frame] [--json]`                                 | Checks visibility, camera, card crossings, layout and exposure at the first, middle and last frames and around stage keys. An object absent from all samples is a warning unless the samples cover every frame. `--every-frame` checks card crossings across the whole take. Exit 1 on a fault |
| `stage cards TAKE --out DIR --feet X Y [--scale] [--edge] [--centre-feet] [--mirror]` | Turns a take with alpha into the PNG frames of a stage card (`f001.png` on, and `meta.json`)                                                                                                                                                                                                   |
| `stage scale STAGE --by F --out NEW`                                                  | Multiplies every length of a version 2 stage by F so depth of field blurs it like a model set. Angles, times, the lens and the frame stay                                                                                                                                                      |
| `stage render STAGE --out TAKE`                                                       | Renders every frame with three.js in headless Chrome and encodes the take. `$FFKIT_GL` picks the GL: `auto`, `gpu` or `software`                                                                                                                                                               |

Stage objects move by keys with relations solved on every frame, tilt about a pivot with `pitch` and `roll`, and the camera supports depth of field with focus pulls and a tilted plane of focus (the `miniature` look's tilt-shift).

## Measured

| What                                                                                   | Result                                                                                                                                                                                                                                          | Source, date               |
| -------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------- |
| Trigger evals of `anim-rig`, `anim-shot`, `anim-render`                                | 15 cases, 14 met (44 of 45 trials)                                                                                                                                                                                                              | 2026-11-18                 |
| Trigger evals of `anim-stage`                                                          | 3 cases, 9 of 9 trials                                                                                                                                                                                                                          | 2026-11-22                 |
| AI part sheets beyond one fox                                                          | Six characters (3 styles, front and side view, one seed each): 2 of 6 rigs unusable as drawn. Other models are UNTESTED                                                                                                                         | 2026-11-19                 |
| `stage camera` lens                                                                    | Off by a median of 4.7 degrees and up to 10 to 12 on its test set. The height reads a tabletop as a room                                                                                                                                        | changelog 0.37.0           |
| Stage match loop, one Nano Banana 2.1 reference per look, 6 rounds each, 17 judge runs | Miniature 4 wins, realistic 4 wins, toon 3 wins. None of the three stages read as its reference. SSIM moved by at most 0.04 over every round, so the compare metrics compare colour and tone, not layout. Fixes since then have not been re-run | 2026-11-22, n = 1 per look |
| `anim-judge` on a test scene                                                           | Found 5 of 5 planted faults. Calibrated on one film, precision spot-checked only                                                                                                                                                                | changelog 0.30.0, 0.29.0   |

The stage renders with three.js r187 on a GPU or SwiftShader. The probe's check of a solid through a card's drawing is UNTESTED on stages with parents, `on` or a card facing another object, and `stage cards` and `cut` are UNTESTED on art beyond one series. Nobody has yet watched the test films, so the lip-sync heard against its words and the joints of AI-art parts at full size are UNTESTED.

## Sharing with the other plugins

Plugins never import each other. The frame renderer (`cdp.py`, `graphics.py` and the page scripts) is the same code `ffmpeg-render` uses, from `contracts/pagerender/`. three.js r187 and the addons the stage imports come from `contracts/three/`, shared with dramaturgy's blockout. three-mesh-bvh 0.9.18, which the probe uses to test whether two set pieces' triangles cross, comes from `contracts/three-mesh-bvh/`. `tools/sync_contracts.py` keeps each copy identical.

Back to the [root README](../../README.md) and the [docs](../../docs/README.md).
