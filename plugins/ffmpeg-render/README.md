![ffmpeg-render](../../docs/images/banner-ffmpeg-render.jpg)

# ffmpeg-render

Renders a finished film from the same bound edit manifest that the Resolve route assembles, with ffmpeg alone and no display. It makes the master and a review file in one headless run. The `davinci-resolve` plugin stays the place for hand grading and hand edits. Part of the `mozg-video` marketplace. The package and command line are `ffkit`.

Version 0.48.3. The render, verify, grading, effects, graphics, reframe, beat-fit, scan, captions and viewing tools are built and tested on tiny clips and a few real films, and the two skills have never been run by a model on a real task (UNTESTED). History is in [CHANGELOG.md](CHANGELOG.md).

## Requirements

- Python 3.11 or newer, `ffmpeg` and `ffprobe` on `PATH`. Version 6.1.1 was used. The graph is read with `-filter_complex_script`, which later versions still accept.
- Title cards use DejaVu Sans Bold unless `--font` names another file.
- Chrome or Chromium (`google-chrome`, `chromium`, or the path in `$FFKIT_CHROME`) for `ffkit graphics`. No npm or Playwright.
- Python packages by command, listed in `requirements.txt` with tested floors. A missing package stops only its command, and the message names the interpreter and the pip line.

| Command                                                     | Packages                         |
| ----------------------------------------------------------- | -------------------------------- |
| `plan`, `render`, `verify`, `look`, `match`, `graphics`     | none                             |
| `scan`, `beats`, `beatfit`, `music fit`, `music check-plan` | `numpy`                          |
| `reframe`, `reframe-film`, `transitions`                    | `numpy`, `opencv-contrib-python` |
| `captions`                                                  | `faster-whisper`                 |
| `viewing`                                                   | `faster-whisper`, `jsonschema`   |
| `beats --tracker beat-this` (optional)                      | `torch`, `beat-this`             |

The plugin has no hooks and makes no paid call. Its only network calls are `ffkit music search` and `get` (anonymous Openverse requests, standard library only), `ffkit captions transcribe --download-model`, and `ffkit doctor weights --fetch beat-this-final0` or `yunet-2023mar` (one pinned file each, 81 MB and 0.2 MB, checked by size and SHA-256). The last two run only when the user asks for them.

## Install

```bash
claude plugin marketplace add DoctorMozg/mozg-video-plugins
claude plugin install ffmpeg-render@mozg-video --scope project
```

Scopes, the bundle and updating are in [docs/getting-started.md](../../docs/getting-started.md).

## Skills

| Skill        | What it does                                                                                            | When it loads                                                        |
| ------------ | ------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------- |
| `ff-render`  | Renders a finished film from its bound edit manifest, headless, grades and graphics included            | 'render without Resolve', 'make the master headless', 'ffkit render' |
| `ff-montage` | Cuts a reel from long or phone footage: moments, a 9:16 reframe, a song fit, captions, one talking clip | 'best moments', 'vertical reel', 'cut to the beat', 'subtitle it'    |

## What is measured

| Part                                                                          | State                                                                                                                                                                                                |
| ----------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ffkit plan`, `render`, `verify`                                              | Unit tests on the compiler and end-to-end tests on tiny clips                                                                                                                                        |
| One real film (43.5 s, 1080x1920, 24 fps, 11 shots, 6 inserts, 7 sound parts) | Rendered once: 1044 frames, the count of the Resolve conform plan. 73 s wall time, ProRes master 972 MB, review file 46 MB (one machine, ffmpeg 6.1.1)                                               |
| Films of 100 shots or more                                                    | One synthetic 100-shot 1080p film (100 s, 100 inputs): 285 s and 15.6 GB peak, nearly all in one ffmpeg process, about 150 MB per input (2026-11-19, loaded machine). Real takes and 4K are UNTESTED |
| `look`, `match`, texture, scope checks of `verify`                            | Colour maths unit-tested, one end-to-end test on tiny clips                                                                                                                                          |

## Use

```bash
ffkit plan   MANIFEST                  # the filtergraph on stdout, a summary on stderr; nothing is run
ffkit render MANIFEST --out DIR        # master and review file, then verify both; an episode goes to DIR/<series_id>/
ffkit verify MANIFEST FILE             # check a rendered file against the plan
ffkit render REEL.json --out DIR       # a reel edit (ffkit-reel/1) in place of a manifest; plan and verify take it too
ffkit cuts check|snap REEL.json [--out F]   # spoken cuts against the decay of the voice; snap moves them (new file)
ffkit effects list                     # the effects and transitions on offer
ffkit graphics render PAGE --fps N --size WxH --out FILE.mov   # an HTML page to ProRes 4444 with alpha
ffkit graphics still PAGE --size WxH --at T,T --out DIR   # PNG stills of a page at chosen times
ffkit graphics keepout PAGE --size WxH   # when tagged elements and zones of a page collide (exit 1)
ffkit scan   VIDEO --out DIR           # cuts, action peaks and candidate moments of a long video
ffkit viewing MASTER --out DIR         # the words heard in a finished film and timed picture sheets (film-viewing)
ffkit reframe VIDEO --out PATH.json    # a crop path that keeps the subject in a 9:16 window
ffkit reframe-film MANIFEST --aspect 9:16 --out DIR   # a crop path for every take of a film
ffkit beats  SONG --out SONG.json      # beats, downbeats and hits of a song
ffkit beatfit MANIFEST --beats SONG.json --out NEW.json   # cuts and action peaks fitted to the beats
ffkit fonts list                       # the shipped static fonts by role (data/fonts, 54 faces, OFL)
ffkit fonts check FILE.ass [--render]  # every font an ASS file names must resolve to a shipped face
ffkit music search --mood upbeat --use commercial --out FOUND.json   # licensed background tracks on Openverse
ffkit doctor weights [--fetch NAME]   # the shared model cache; one-time fetch of beat-this-final0 or yunet-2023mar
ffkit music get ID --use commercial | add FILE ... | fit FILE --length S [--drop-at S]   # download, record by hand, check fit
ffkit music check-plan BED... --plan REQUEST.json --bpm N [--beats SONG.json] [--json OUT]   # generated beds against the plan they were made from
```

`plan`, `render` and `verify` share these options: `--grades FILE` (a grade for each shot), `--effects FILE` (effects and transitions), `--take-gain FILE` (dB on the own sound of a take, by shot id), `--cut-fade-ms N` and `--font FILE`. All three take `--graphics graphics.json`. `-v` logs the decisions and `-vv` the commands.

The plan checks the SHA-256 of each take or stem it uses when the manifest supplies one. If the file changed, rebind the manifest before rendering. Inputs without a declared hash still play and count as unchecked in the summary.

`plan` and `render` run the same preflight. It probes media and checks the required FFmpeg capabilities and graphics assets. The plan prints its filtergraph to stdout without launching Chrome or encoding media. HTML graphics join the graph during render. Use `--master` to check the encoder you want and `--preflight-json` for a tagged result on stderr.

`render` writes `NAME_master.mov` (ProRes 422 HQ, PCM 24-bit), `NAME_review.mp4` (H.264 and AAC, faststart), `NAME.graph.txt` and `NAME.receipt.json`. The receipt records the inputs and options along with findings and coverage for each output. Repeat the checks with `ffkit verify MANIFEST FILE --receipt NAME.receipt.json`. Both video files are tagged bt709, limited range.

The graph summary reports its input count. During encoding, stderr reports FFmpeg's current frame count against the planned total, between the render and verify phase messages.

- `--master prores|dnxhr_lb|none` picks the mezzanine. `dnxhr_lb` is lighter (pictures of 256x120 or more). `none` writes the review file alone, which `render` then verifies.
- `--review-crf N` (0 to 51, default 18) sets the x264 quality of the review file. A 320 s film of flat graphics came out at 1.19 Mbps video at CRF 18 (2026-11-21, n = 1), so a lower number gives a sharper review file of such a film.
- A name that is taken gets the next free `-r2`, `-r3`. No file is overwritten and a failed run leaves no partial file.
- Input timing is normalised first: constant frame rate, one time base, the timeline's size with square pixels, bt709 as the explicit matrix of every frame, 48 kHz stereo sound, and silence made for a take without any.
- A source that ffprobe reports as HLG or PQ (phone HDR) is tone-mapped to SDR bt709 in the graph (`zscale` and `tonemap=hable`, geometry first). This needs an ffmpeg with `zscale` (libzimg), and the render stops with the reason when there is none. The roll-off is a generic default, UNTESTED against a person's taste on other footage.

## What the manifest decides

| Manifest field                                                                   | Effect                                                                                                                                                                                                         |
| -------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `project.timeline_fps`, `width`, `height`, `audio_rate`                          | Rate (23.976 is 24000/1001), size and sound rate of the output                                                                                                                                                 |
| `project.fit`                                                                    | `fill` crops, `fit` pads, `crop` keeps the pixels and crops. `fill` when a take is generated, else `fit`                                                                                                       |
| main-line shots, `in_s`/`out_s`, `source_*_frame`, `planned_s`                   | Window of each take, placed back to back. A take shorter than its window holds its last frame                                                                                                                  |
| `status`, `fallback`, `criticality`                                              | A shot without a usable file becomes a held frame, a title card, black or nothing. One that must play stops the run                                                                                            |
| title cues of a title shot                                                       | Text of the title card                                                                                                                                                                                         |
| inserts: `insert_over`, `at_s`, `insert_sound`                                   | Overlay on the main line. `under` silences it, `add` plays its sound beside the sound below, `own` and `duck` play it, `own` also cuts the sound below                                                         |
| `project.take_sound`, `audio_content`                                            | Own sound of a take muted or kept, as the Resolve route decides it                                                                                                                                             |
| stems: `offset_s`, `lead_s`, `tail_s`, `bed_for`, `gain_db`                      | Placement of music and voice, a bed once for each run of its scenes. A stem flagged `lip_sync` is left out, its take carries the voice                                                                         |
| stems: `duck_priority`                                                           | The stem dips 8 dB under any stem of a higher number and under an `own` or `duck` insert (0.15 s attack, 0.35 s release)                                                                                       |
| stems: `target_lufs`, `filter`, `trim_from_s`, `fade_in_s`, `fade_out_s`, `loop` | Stem processing of manifest 1.7: a measured linear gain to an integrated loudness, the `phone` band, a start inside the file, fades, a file repeated to fill the stem (`skills/ff-render/references/stems.md`) |
| `project.series.look` of kind `lut`, `graded`                                    | The `.cube` is laid on every clip that is not already graded                                                                                                                                                   |
| logo and caption cues, `project.brand`, end cards and legal supers               | Logo cues are drawn and caption cues burned. End cards and supers sit inside each placement's safe area (`data/aspect_safe.json`)                                                                              |

Not read: retimes of the manifest (a speed ramp comes from the effects file), series intro and outro, a `drx` look, and `project.loudness_target` (reported by `verify`, applied by delivery).

### Grades

`--grades` names a JSON file keyed by shot id, with `*` for the default of every shot without its own:

```json
{ "*": { "cube": "look.cube" }, "s04": { "cdl": { "slope": 1.25, "offset": -0.05, "power": 1.0, "saturation": 0.0 } } }
```

A shot grade beats `*`, and `*` beats the series look. An entry may hold `cube` as one file or a list applied in order, then `cdl`, then `texture`.

- The grade runs in 16-bit RGB (`gbrp16le`) with explicit bt709 matrices in and out.
- A `.cube` goes through `lut3d` with tetrahedral interpolation.
- An identity cube leaves a smooth picture within rounding (PSNR above 45 dB on a gradient).
- On a sharp-edged test pattern the round trip through 4:2:0 loses chroma detail (PSNR 33 dB, measured), which is not specific to the cube.
- CDL values are the standard slope, offset and power per channel with saturation on Rec. 709 weights. They are UNTESTED against a Resolve CDL read-back.

### Looks

```bash
ffkit look list                       # the six looks and the texture each one suggests
ffkit look write teal-orange OUT.cube # a 33-point .cube; a file that exists is never overwritten
```

The looks are `neutral-cinematic`, `teal-orange`, `bleach-bypass`, `three-strip-1950s`, `kodachrome` and `noir`. Each is a handful of numbers in `looks.py` (ASC CDL, an S-curve, bleach bypass, mono, a split tone) turned into a `.cube` by code. Every value is a heuristic taste setting, not a measurement of a film stock. A look is its `.cube`, so the same file goes to `--grades` here and to `SetLUT` in Resolve. A look file loaded into Resolve with `SetLUT` is UNTESTED.

### Matching shots

```bash
ffkit match MANIFEST --out DIR [--hero SHOT] [--strength 0.6] [--look NAME|FILE.cube]
ffkit render MANIFEST --out OUT --grades DIR/grades.json
```

For each scene (the manifest's `scene_id`) the first ungraded take is the hero, or the one named by `--hero`. Every other take is matched to it.

- Five frames of each take are cut down to 96x54 and compared in CIE Lab with the hero's (Reinhard mean and standard-deviation transfer, pure Python).
- Skin pixels (Lab hue 30 to 70 degrees, chroma 10 to 45) are left out of the statistics, and the transfer is kept to 30 % on skin-coloured colours.
- The spread ratio is clamped to 0.8 to 1.25 and the L\* shift to 6. `--strength` says how much of the move is made. These numbers are heuristics, UNTESTED against a person's eye.
- Each shot gets `DIR/match/SHOT.cube`. `DIR/grades.json` lists it with the match first and the look after (`--look`, else the series look when it is a `.cube`).
- Shots marked `graded` and the hero are left alone.
- The match treats the bt709 gamma as sRGB, which is a shortcut.
- The output reports each shot's mean-colour distance from its hero before and as predicted after.

### Texture

`texture` in a grade, or `--texture` on `plan`, `render` and `verify` for the whole film, is a preset name (`film-print`, `soft-glow`, `scope`) or an object with `halation`, `bloom`, `vignette` (each 0 to 1), `grain` (luma noise, 0 to 30 code values) and `letterbox` (an aspect ratio such as 2.39). The order is cubes and CDL, halation and bloom, vignette, letterbox, back to bt709 limited 4:2:0, then grain last. All strengths are heuristic. A film-wide texture of grain alone stays in 8-bit YUV.

Traps of ffmpeg 6.1.1 that shape the chain: `noise` is wrong above 8 bit, so it runs last. `blend` with an opacity corrupts 16-bit RGB (measured), so the glow's strength is in the glow and the blend is a plain screen. `curves` and `colorbalance` reject float formats, so the chain stays in `gbrp16le`. `signalstats` reads YUV only. A look and its texture are laid in the review file and the master alike, and the grain is baked into the master.

## Effects and transitions

`ffkit effects list` prints the catalogue in `data/effects.json`.

- Transitions (xfade): `dissolve`, `fadeblack`, `fadewhite`, `flash`, wipes, slides, `circleopen`, `circleclose`, `pixelize`, `radial`, `smooth*`, `whip-left`, `whip-right`, and the 1990s DVE moves `card-flip`, `spin-away`, `ripple` and `venetian-blind`.
- Shot effects: `shake`, `punch-in`, `speed-ramp`, `freeze`, `flash-in`, `light-leak`, `vhs`, `chromatic`, `glow`.
- Sounds: `whoosh` and `hit`, made by ffmpeg from seeded noise or a sine, with no file.

Each entry is `{id, kind, duration_s, params, video templates, audio {sfx, lead_s, gain_db}, requires, deterministic}`. `requires` names the ffmpeg filters, and a render stops before it starts if this ffmpeg lacks one.

The manifest's `transition_in: dissolve` is read as the `dissolve` entry. Anything else comes from a side file, `--effects effects.json` on `plan` and `render`, keyed by shot id or by joint (`outgoing>incoming`, two neighbours on the main line):

```json
{ "s03>s04": { "effect": "whip-left", "duration_s": 0.3 }, "s05": ["shake", { "effect": "glow", "params": { "opacity": 0.2 } }] }
```

A side-file joint beats the manifest's dissolve. A shot takes a list of effects, applied in order after its grade. Params can only override the ones the entry declares. An effects file may also state a retime for one use: `{"a": {"effect": "speed-ramp", "retime": [[1.0, 0.9]]}}` is one segment of share 1 at 0.9x, and speeds must lie in 0.25 to 4.

How a transition keeps the film's length: a joint is centred on the cut and adds no time, as `dvr-conform` lays a dissolve in Resolve (half a second, centred on the cut, shortened to the frames the takes hold).

- The outgoing take plays `tail` frames past its window, the incoming one starts `head` frames before it, and the two overlap in an xfade of those frames.
- The sound crossfades over the same span (`acrossfade`, `qsin`).
- The timeline, the shot windows and the frame count stay as planned.
- A joint is cut down to what the takes can lend. It falls back to a cut, with a warning, when a side is a gap, a title, a hold, a retimed shot, or a take that holds under two frames past its window.
- A still can lend any number of frames.

Sound at cuts: the own sound of a take is faded out and in over 15 ms at every hard cut (a heuristic in the 10 to 30 ms range, set with `--cut-fade-ms`, 0 for none). The take sound that an `own` insert silences ramps down and up over the same time. Beds and stems are never faded at a cut. Measured on a tiny render of two tones, the largest step between neighbouring samples at the cut is under 1000 with the fade and over 1500 without. Whether a click is audible on a real take is UNTESTED.

Notes on single effects:

- `speed-ramp` keeps the shot's length and reads more or less source (segments of share and speed in the entry, sound by `atempo`). It takes no joint. `freeze` holds the picture from `at` seconds and lets the sound play on.
- `shake`, `punch-in` and `freeze` use the time since the start of the shot. `shake` is a crop with summed sines and an exponential decay, so two renders give the same frames (checked by `framemd5`). `vhs` seeds its noise for the same reason.
- `light-leak` and `glow` blend a layer with `screen` in 8-bit RGB, because blend works per plane and YUV would shift the colour. The leak's colours and opacity are a starting look, UNTESTED against taste.
- `whip-*` is an xfade slide with a horizontal blur only inside the overlap, and a whoosh that starts 80 ms before it. The whoosh's level (-14 dB) is a guess. It showed 1 dB above the take's sound in a test, with no listening.
- `venetian-blind` cuts the frame into `strips` [8] vertical strips that each turn like a slat until they are edge-on and black on the cut (0.4 s), then open on the next picture; it is written out by the same script. How it looks to a viewer is UNTESTED beyond one contact sheet (2026-11-28).
- `card-flip`, `spin-away` and `ripple` are written-out xfade expressions in perspective, built by `scripts/build_dve.py`, which a test checks the catalogue against. `card-flip` turns the last picture half a turn about its vertical centre line, black behind it and edge-on on the cut, with the next picture on its back (params `lens`, `depth`). `spin-away` shrinks the last picture to nothing while it turns, tilts back and drifts up and right over the next (`lens`, `tilt`, `turns`, `drift`). `ripple` runs rings out from the centre while the last picture melts into the next (`amp`, `wavelength`).
  - They are slow: each frame of the joint costs every pixel a long expression. A 6 s film at 1080x1920 and 24 fps with all three took 137 s to render on one machine (2026-11-28).
  - How they look to a viewer is UNTESTED; one contact sheet of that film was looked at.
- Not offered: Ken Burns by `zoompan`, which jitters on whole-pixel steps (ffmpeg ticket 4298), GLSL transitions, datamosh and interpolated slow motion. A slow push needs a sub-pixel warp (numpy and OpenCV) or `libplacebo`.

`ffkit plan` also prints the shot lengths, their average and spread on stderr, with a note when the lengths are near-uniform. Shot lengths of finished films vary in a 1/f way and their average falls over the decades (Cutting et al.), which is the evidence. The 0.15 cut-off for "near-uniform" is a heuristic.

## Graphics

Graphics are web pages. `ffkit graphics render` opens a page in headless Chrome, steps it frame by frame, and encodes the screenshots as ProRes 4444 with an alpha channel. The CDP client is standard-library Python over `--remote-debugging-pipe`. Chrome runs on a throwaway profile, is killed on any failure, and every call has a time limit. The output is never overwritten and a failed run leaves no file.

```bash
ffkit graphics render template:title --fps 24 --size 1080x1920 --params card.json --out title.mov
ffkit graphics render pages/bug.html  --fps 24 --size 1080x1920 --duration 4 --out bug.mov
```

`--duration` defaults to the page's own `__duration`.

- `ffkit graphics still PAGE --size WxH --at 0,3,6.5 --out DIR [--sheet]` writes PNGs at those seconds (or `--graphics FILE --shot SID` for the entries of a shot), to check a page before the long render.
- `ffkit graphics keepout PAGE --size WxH [--every S]` reports the times at which elements tagged `data-keepout` (with an optional `data-keepout-pad`) touch each other or a zone of `params.keepout`. It exits 1 on a collision. `--manifest FILE` pads the element tagged `logo`, which `end_card` tags, by `project.brand.clear_zone` times its drawn height. Its sample step, opacity cutoff and overlap floor are UNTESTED (`skills/ff-render/references/graphics-pages.md`).
- A page that cannot be rendered fails with a message that names the contract and the page errors Chrome saw.

### Page contract

A page is rendered by calling `window.__seek(t)` for each frame and taking a screenshot once its promise resolves. It must provide `window.__duration` (seconds) and `window.__seek`. The shipped helper provides the second and, from `params.duration`, the first:

```html
<script src="/__ffkit/ffkit-page.js"></script>
<script>
  window.__duration = 3;                 // or params.duration
  window.render = (t) => { /* draw the canvas for time t */ };   // optional
</script>
```

`ffkit-page.js` is the plugin's own code, with no third-party library. `__seek(t)` does this:

- It pauses every `document.getAnimations()` (CSS animations, transitions, Web Animations) and sets its `currentTime`.
- It pauses SMIL in every `<svg>` and calls `setCurrentTime(t)`.
- It calls `window.render(t)` if it exists and resolves after two animation frames.

For repeatable frames:

- The helper seeds `Math.random` (`params.seed`, default fixed) and holds `Date` and `performance.now` to the frame time, so two renders give identical frames.
- Chrome runs with `--disable-threaded-animation`, because with compositor animations two renders of a title differed by one pixel of text position in two runs of three.
- JavaScript that reads the clock or random numbers elsewhere (a library of its own) is not made deterministic by this.

What the page sees:

- `window.__params` is the JSON of `--params`.
- `window.__ready` may be set to a promise (fonts, images) that is awaited before the first frame.
- `ffkit.loadFont()` loads `params.font_file` or uses `params.font_family`. In a graphics file, a custom page's `font_file` (relative to the file's folder) is mounted as for a template, so the font loads without the page carrying a copy of it.
- The page is served from its own folder on `127.0.0.1` and the helper from `/__ffkit/`. Nothing else is reachable and no web font is fetched.

### Templates

`template:NAME` pages take their parameters as JSON, and a misspelled or invalid one fails before Chrome starts. Text goes in through `textContent` or canvas `fillText`, so markup in a title is shown, not run. Colours are `#hex` or a name. `font_file` is a file path served to the page and `font_family` a family installed on the system. Motion is `reveal`, `split`, `ease_in`, `ease_out`, `enter`, `exit`, `stagger` and `delay`, drawn by `data/ffkit-motion.js` (curves and defaults in `skills/ff-render/references/graphics-pages.md`).

| Template          | Parameters (required first, defaults in brackets)                                                                                                                                                                       | Animation                                                                                                               |
| ----------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| `title`           | `text`, `subtitle` [""], `duration` [3], `size` [8], `align` [center], `color`, `background` [none], motion                                                                                                             | Eased: lines masked in on a stagger, out together                                                                       |
| `lower_third`     | `name`, `role` [""], `duration` [4], `position` [left], `color`, `accent`, motion                                                                                                                                       | Eased: bar grows, panel wipes open, name and role masked in, the band wipes out                                         |
| `kinetic_caption` | `words` [{text, start, end}], `duration` [last end + 0.3], `size` [7], `position` [bottom], `color`, `highlight`, `max_words` [4], `gap` [0.6]                                                                          | Web Animations: phrases of timed words pop in, the spoken word is highlighted                                           |
| `prop_card`       | `title`, `lines` \[[]\], `kind` [document or sign], `duration` [4], `paper`, `ink`, `angle` [-2], `stamp` [""], `stamp_at` [1.5]                                                                                        | Canvas: seeded paper grain, slide in, a stamp that lands                                                                |
| `counter`         | `to`, `from` [0], `format` [number, clock or stopwatch], `decimals` [0], `prefix`, `suffix`, `label`, `count` [2], `count_ease` [expo-out], `duration` [4], `size` [16], `color`, `accent`, `background` [none], motion | Eased: the number rises in and counts on its own curve, a rule fills with it                                            |
| `end_card`        | `brand`, `tagline` [""], `logo`, `duration` [4], `size` [9], `color`, `accent`, `background` [#0E0E10], `safe` [5, 5, 5, 5], motion                                                                                     | Eased: the logo builds on a spring, brand words masked in, rule drawn, tagline tracked in                               |
| `legal_super`     | `text`, `x_height` [2.78, % of the short side], `safe` [5, 5, 5, 5: top, right, bottom, left in %], `duration` [4], `fade` [0.2], `color`, `background` [#0E0E10]                                                       | Centred at the foot of the frame, inside the graphics safe area                                                         |
| `slam_banner`     | `text`, `duration` [3], `size` [8], `position` [center, top or bottom], `tilt` [-6, degrees], `color`, `background` [#D7141A], `slam` [0.3, seconds to land], `from_scale` [3], `exit` [0.25]                           | A tilted slogan bar drops in from 3 times its size on a back curve, overshoots a little and lands at `slam`, then holds |
| `logo`            | `logo` (a picture file, SVG included), `position` [top_right, top_left, bottom_left, bottom_right, center], `size` [0.12, frame widths], `duration` [4], `fade_in` [0], `fade_out` [0], `safe` [5, 5, 5, 5]             | A watermark, each fade at most half the page                                                                            |

### Over the film

`ffkit render MANIFEST --out DIR --graphics graphics.json` lays graphics over the finished picture, inserts included and grades before:

```json
{ "overlays": [
  { "page": "template:title", "params": { "text": "Night shift" }, "start": 0.5, "duration": 3 },
  { "page": "template:lower_third", "params": { "name": "Anna" }, "shot": "s04", "offset": 0.4, "size": [1080, 400], "y": 1400 },
  { "file": "bug.mov", "start": 10 } ] }
```

- An entry is a `file` (a clip with alpha) or a `page` (`template:NAME` or an `.html` path, with `params`), placed by a `start` in timeline seconds or a `shot` id (main line or insert) with an `offset`.
- `duration` is how long it shows (default: the page's, or the clip's end). `x` and `y` place its top left corner (default 0, 0). `size` is the page's render size (default: the film's).
- A `file` also takes `w` and `h` (whole pixels, and one alone keeps the clip's aspect) and `fit` for a box of both: `stretch` (default), `contain` or `cover`. Scaling runs in the graphic's own chain and keeps alpha. A page takes `size` and refuses `w`, `h` and `fit`.
- A clip without alpha is laid opaque, so a moving background is a `file` entry with `w` and `h` of the film. List order is z-order, later entries on top. Relative paths are read from the folder of the JSON.
- Pages are rendered first, at the film's frame rate, into `DIR/graphics-cache/`. Templates and custom pages with a `dependencies` list reuse clips when their inputs match. List the files the custom page loads, relative to the page's folder, such as `["ui.css", "assets/logo.svg"]`. Custom pages without a declaration render again on every run. Use `--graphics-cache DIR` to share a cache across renders.
- With `--refresh-graphics s07,s08`, those shots follow normal cache rules. Other entries can reuse their latest clip even when the inputs changed or the dependencies are undeclared. The log names each clip reused this way.

Graphics go on last, after grades, effects, joints, inserts and the whole-film texture, so they are never graded or given grain. Compositing runs in bt709 4:4:4 with `overlay=format=yuv444:alpha=straight`, since a Chrome screenshot is straight alpha. A pixel no graphic touches comes back unchanged, which an end-to-end test checks. `.webm` files are decoded with `libvpx-vp9` so that their alpha survives, and a clip with alpha that `ffkit` did not make is assumed bt709 limited range.

WebGL draws on the graphics card when Chrome finds one and falls back to SwiftShader with a warning. `$FFKIT_GL=gpu` refuses the fallback and `software` forces it. Measured speed:

| What                                                         | Result                                                                                                                                                                                             | Date, population           |
| ------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------- |
| 2D pages at 1080x1920, one tab, RTX 4090 machine, Chrome 155 | 5.6 to 7.5 frames per second (a canvas card with shadows is the slow end). A 4 s title costs about 15 s                                                                                            | one machine                |
| A 3D page at 1080x1920                                       | 0.09 to 0.14 s a frame on the GPU against 1.4 to 1.7 s on SwiftShader                                                                                                                              | 2026-11-22, n = 1          |
| A shader page without a GPU, 640x360, SwiftShader            | 15 frames per second. Forced software GL gave the same frames bit for bit when rendered alone. Under parallel load its antialiasing varied a few edge pixels of a three.js page by up to 17 levels | 2026-11-22                 |
| A 120 s page (480x270, 2880 frames)                          | 160 to 196 s with Chrome steady at 1.5 to 1.9 GB                                                                                                                                                   | 2026-11-19, loaded machine |

`--workers` over several tabs is not built, so keep graphics short. WebGL at 1080x1920 without a GPU, pages over 2 minutes and chrome-headless-shell are UNTESTED.

## Reframe

`ffkit reframe VIDEO --aspect 9:16 --out PATH.json` writes a crop path that keeps the subject of a video in a window of the wanted aspect. Any `W:H` works, and a 1:1 window from a portrait source follows the subject up and down. It never overwrites a file.

| Option                                         | Meaning                                                                                                                    |
| ---------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------- |
| `--start`, `--end`                             | The range to analyse                                                                                                       |
| `--subject auto\|left\|right\|largest\|action` | Which subject to follow                                                                                                    |
| `--box T:X,Y,W,H`                              | A box at source second T, repeatable (below)                                                                               |
| `--max-zoom`                                   | Default 1, no zoom. Above 1 a shot may tighten up to that factor so the head fills about a fifth of the window, never more |
| `--fps`                                        | Samples per second, default 4                                                                                              |
| `--scan FILE`                                  | The `cuts` of an `ffkit-scan/1` file instead of detecting them                                                             |

```bash
python3 -m pip install -r requirements.txt     # numpy (scan, reframe) and opencv-contrib-python (reframe)
ffkit reframe take.mp4 --out take.reframe.json
echo '{ "s01": "take.reframe.json" }' > reframe.json
ffkit render MANIFEST --out DIR --reframe reframe.json
```

`ffkit reframe-film MANIFEST --aspect 9:16 --out DIR [--box SHOT=T:X,Y,W,H]` does the same for every take a film's manifest shows, over the stretch of the take it shows. It writes `DIR/<shot>.json` and the map `DIR/reframe.json` that `render --reframe` reads, which makes the aspect version of an ad from the master's takes with no take generated anew.

- A shot whose `keep_in_frame` holds `product` follows the box given for it. Without one it follows faces or motion and is named in a warning, since nothing detects a product.
- Checked on one synthetic 3 s take (a textured patch moving across a noisy 640x360 frame, 2026-11-15), the 9:16 window followed the patch from x 3 to 400 and kept it centred.
- On 6 generated takes of six films (1080p, 720p and 1080x1920, 2026-11-19) the analysis ran without a fault and the frames looked at kept the subject in the window.
- On one moving synthetic patch and one real coin take (2026-11-19) a product crop without a box followed the subject.
- A product beside a larger mover, and a camera move over a scene with nothing distinct moving, are UNTESTED.

How the analysis works: one ffmpeg decodes the pictures at the sampling rate, already rotated as the render sees them, and scores every frame for a cut in the same pass (select `scene` above 0.35 on small pictures, or the cuts of a scan file). Per sample the subject is a face, else a person, else the motion centre of the shot.

- Faces come from YuNet in the shared weights cache (`~/.cache/mozg-video/davinci-resolve/weights/yunet-2023mar`, checked by size and SHA-256). Without it faces are skipped with a warning, and `ffkit doctor weights --fetch yunet-2023mar` fetches it, only on the user's yes.
- A person comes from OpenCV's HOG detector, which needs no download.
- The motion centre is a sample's difference from both neighbours, or from the shot's median picture.
- Detections are linked into tracks. `auto` follows the most persistent and largest one, and a track must cover 30 percent of a shot's samples or the motion centre is used.

The window keeps the head on the upper third vertically, centres it horizontally with room in front of a moving subject (up to 6 percent of the window), and never leaves the frame.

- Each shot is smoothed on its own and starts on the subject, so a cut never glides.
- The smoothing is a dead zone (5 percent of the window) followed by a critically damped filter run forward and backward in time (time constant 0.12 s per pass), so the two passes cancel the lag.
- On a synthetic landscape clip with a disc that sweeps 260 px in under a second, the disc stayed in the middle third of the 9:16 output in 98 percent of the frames. At 4 samples per second an onset that fast is the limit.
- Zoom is constant within a shot, because `crop` takes its size once.

The path file (`ffkit-reframe/1`) holds the source size and, per shot, `start`, `end`, `w`, `h` and keyframes `{t, x, y}` (the window's top-left corner in source pixels at source seconds `t`), thinned to those a straight line would miss by more than 0.75 px.

- `--reframe FILE` on `plan` and `render` is keyed by shot id (or `*`). A value is a crop path file (relative names are read beside the side file) or a fixed `{x, y, w, h}`.
- The render turns each path into a `crop` whose `x` and `y` are one balanced `if(lt(t,...))` expression of the stream time, then the usual fit to the output size follows.
- Measured on ffmpeg 6.1.1 with a bar test, the crop lands within half a pixel of the path for paths of 8, 300 and 1200 keys (an expression of 62 KB), so a `sendcmd` file was not needed.
- A take that crosses the start of a path shot is cut there and each part cropped by its own shot.
- A path made for another picture size (rotation aside) stops the plan, and stills are not reframed.

Measured on one phone clip (1080x1920 HEVC, 30 s, 1:1 window, 4 samples per second): 12.4 s for the analysis, 9.7 samples per second, 2.4 times real time on 16 cores. 4K sources and a moving camera (the motion centre then reads most of the picture as moving and gives up) are UNTESTED.

### Choosing the subject

`auto` follows the most persistent, largest head, which on a bench-press clip was the standing bystander, because a person lying down is rarely found by the face or the person detector. Two options need no new weights.

- `--subject action` takes the face tracks and the moving blobs of the shot as candidates (a still camera is assumed) and follows the one with the most change in and around it over the shot. A head track is read in a box three heads wide, from one head above to five below.
- `--box T:X,Y,W,H` (source pixels at source second T, repeatable) seeds an OpenCV tracker (CSRT, or KCF where CSRT is missing) on that box and follows it forward to the next box or the end of the shot. The first box also runs backward to the shot's start. A shot with no box falls back to `--subject`. A face or blob found inside the tracked box pulls the point halfway toward it. A lost tracker is logged, the last good box stands, and it is tried again on the next picture.

On the same phone clip both kept the lifter, lying on the bench, in the window through the lift and the sit-up, `action` in 10.7 s and a box on the lifter in 24.8 s. The tracker works on the sampled pictures, so a move of more than a box between two samples (0.25 s) loses the box. On a synthetic 80 px patch the tracker held at 1.1 boxes a sample and lost it at 1.9, after which it locks onto the background (2026-11-19). The run then warns that the box was not found again, with the times. Draw another box after the loss or raise `--fps`.

## Fitting a cut to a song

```bash
ffkit beats SONG --out SONG.json                 # beats, downbeats and hits of the song
ffkit beatfit MANIFEST --beats SONG.json [--scan SCAN.json ...] --out NEW.json [--effects-out FX.json]
ffkit render NEW.json --out DIR [--effects FX.json]
```

`beats` writes the song-analysis shape (contract `song-analysis` 0.2.0: `beats_s`, `downbeats_s`, `hits_s`, `hits_share`, and `method.beats` naming the tool, its version and, for a model, the weights hash). `dvr-analyze-music --beats FILE --out` of the davinci-resolve plugin reads that file and writes it again beside a map of the voice. `beatfit` reads either file. Given several `--beats` files it uses the first and says which. Without a beats file it refuses and prints the command that makes one. Nothing is overwritten and the input manifest is never touched.

Trackers: `--tracker auto` (the default) runs Beat This! when torch, beat-this and its helpers import and its checkpoint is in the shared weights cache. `--tracker beat-this|numpy` forces one.

- The cache is `$XDG_CACHE_HOME/mozg-video/davinci-resolve/weights/beat-this-final0`. `ffkit doctor weights` lists what it holds and `--fetch beat-this-final0` fetches the checkpoint. The pin and the check are the vendored `weights.py` and `data/weights.json`, copied from `contracts/weights/`.
- The fetch ran against the real host on 2026-11-19: 81,058,141 bytes in 21 s on one machine, sha256 equal to the pin.
- The davinci-resolve plugin uses the same pin and folder with `dvr-doctor weights --fetch beat-this-final0`, so whichever plugin fetches first fills it for both.
- Without the model, `beats` says so on stderr and uses a numpy tracker. The file names which one made it.

The numpy tracker works in these steps:

- It decodes to mono 22.05 kHz.
- Onset strength is the spectral flux of a log-magnitude STFT.
- The tempo is the autocorrelation peak under a log-Gaussian prior around 120 bpm. A half-time peak almost as strong as the beat's counts as the beat, a rule set on one song.
- The beats come from dynamic programming (Ellis 2007).
- The downbeat is the bar phase (4/4, `--meter` to change) whose beats carry the most energy under 200 Hz.
- The hits are the bars whose downbeat jumps loudest, those over 1.5 times the median bar.
- A 10 ms constant, found on synthetic clicks, is added to numpy beat times.

The prior, the half-time rule and the hit cut-off are heuristics.

Measured against Beat This! on four 26 s generated songs of one 136 bpm track family (the reference is the other tracker, not ground truth), beats within 70 ms: F-measure 0.96, 0.97, 0.97 and 0.86. Downbeats within 70 ms: 0.96, 0.97, 0.89 and 0.93. The median offset of a numpy beat from the nearest Beat This! beat was 6 to 13 ms. On synthetic click tracks at 100 and 128 bpm with accented downbeats the numpy beats land within 1 frame at 24 fps and the downbeat phase is right for all four accent positions. Where the numpy tracker is weaker:

- It keeps a beat going through quiet passages where Beat This! finds none (the worst song: 57 beats against 43) and trims the last beat or two.
- It assumes a steady tempo and a fixed meter. On 8 synthetic drum tracks with known beats (2026-11-19), a 3/4 bar keeps beats within 70 ms at F 0.98 to 0.99 but the downbeat is right only with `--meter 3` (F 0.95 against 0.32). An abrupt change from 100 to 140 bpm drops the beats to F 0.69 where Beat This! keeps 0.99. A linear ramp gives 0.77 against 0.62. A song that changes meter gets downbeats at F 0.6.
- The downbeat rule needs a bass accent, and a song without one gets a guessed phase.
- Real songs of other styles are UNTESTED, because the synthetic kit is one style.

`beatfit` works in whole frames of the manifest's rate and re-times only what the takes hold:

1. **Snap.** Each cut moves to a beat within `--within` frames (8), by lending frames. The outgoing shot reads on or the incoming one starts earlier, so the film keeps its length and what each shot shows at a given timeline frame is unchanged. A downbeat or hit is preferred at a scene change and before a long shot (bonus 0.25 and 0.15 of the radius, heuristic). A cut that cannot move is reported with the reason: no beat in reach, a handle too short, a source cut that the lent frames would cross (needs a scan), or a neighbour with no frames to lend (title, hold, gap, still).
1. **Land action.** With `--scan` files, the strongest peak inside a shot's window is slid onto a beat inside the shot by moving the window within the take's handles and never across a source cut it did not already hold.
   - A peak within 0.4 s of the shot start is treated as a cut on action. The window opens 2 frames before the action's onset so the cut hides in the action (Smith and Henderson 2008, the 0.4 s and the 2 frames are heuristics).
   - A peak farther than `--land-within` frames (12) from every beat is left.
   - When the handles forbid the slide, a constant speed within 0.8x and 1.25x (heuristic bounds) that lands the peak is written to `--effects-out` as a `speed-ramp` with its own `retime`.
   - If even that fails the peak is reported as not landed.
1. **Pace.** With the song's audio (the file the analysis names, or `--song`) each bar gets a loudness from 0 to 1 (10th to 90th percentile). The length the music asks of a shot runs from 1.5 times the median shot in the quietest bars to 0.6 times in the loudest, times a seeded 1/f-like variation (sigma 0.2 in log). The choice among the beats in reach also weighs how close the new shot length is to that length. That curve and the variation are heuristics. No shot is invented. A shot far longer than the music asks is listed as a place that wants more cuts, with a count. `--no-pace` skips this.

The song's second 0 is placed from the manifest's one music stem that belongs to no shot (`offset_s` minus `lead_s`), else 0, and `--offset` overrides. The new manifest gets the id with `-beatfit`, a new `created_at`, and `media_root` and `film_folder` restated when it lies in another folder. Only the windows (`in_s`, `out_s`, `source_in_frame`, `source_out_frame`, `planned_s`) of changed shots differ.

The scan files are `ffkit-scan/1` (`source`, `cuts`, `peaks` with `t`, `onset_t` and `strength`). Measured:

- One generated song with eight windows of a 41 s gym clip and audio-loudness peaks standing in for a scan: 7 of 7 cuts snapped with Beat This! (moves of -5 to +2 frames at 30 fps) and 6 of 7 with the numpy tracker. 5 peaks slid or opened on (1 to 7 frames, most 1 to 3) and one was left because no beat was near.
- Picture-based peaks from a real scan (one 120 s phone clip, 142 peaks), 2026-11-19: 7 cuts moved -7 to +5 frames, 8 windows slid up to 7 frames, and both manifests rendered.
- Whether the result looks better than the unfitted cut is UNTESTED.

### Footage recaps

A footage recap is rendered from the manifest that `dramakit package export --assembly-manifest` writes for a footage package, bound with `dvr-manifest bind --skeleton S --folder CLIPS` (it adds `file`, `sha256`, `status ok` and the source frames), then `ffkit render`. This was run on the synthetic `footage` dataset of `dvr-testmedia` (four clips, six shots). One shot refused by the bind and one still planned stood in as black with a warning, as designed.

`source_in_frame` and `source_out_frame` count frames of the clip at its own rate, and the planner reads them as seconds at the rate `ffprobe` gives the file (a clip that states none keeps the timeline's). Not read for footage: `clip_id` without a `file` (an unbound shot is a gap). For a clip of variable frame rate, seconds ranges (`in_s`, `out_s`) hit the right picture to within one frame, while the frame ranges are turned into seconds at the average rate, which put a window 0.07 s late at frame 180 of a synthetic clip with dropped-frame bursts (2026-11-19). Write seconds for variable-rate footage.

### Music beds

`ffkit music check-plan BED... --plan REQUEST.json --bpm N` measures generated music beds against the composition plan that `dvr-music-plan` of the davinci-resolve plugin wrote, with numpy and ffmpeg only.

- It checks tempo against `--bpm`, how steady the beat is, the level of every section, the strongest onset at each section start and the loudness.
- It uses the numpy tracker of `beats` with the asked tempo as its prior.
- A bed that is silent, shorter than the plan or without a steady beat is reported and skipped.
- On the synthetic click beds of the tests it agreed with the old librosa check on tempo within 0.1 % and on levels and loudness to 0.01 dB. Hit heights are on another scale.
- On 6 real tracks (4 song excerpts and 2 generated 45 s beds, 2026-11-19) tempo agreed with Beat This! within 0.5 bpm, section levels with librosa within 0.03 dB and loudness with `ffmpeg ebur128` to 0.1 LU.
- Beat positions agreed with Beat This! (F 0.96 to 1.00 within 70 ms) on 3 of 6 tracks. A sung 115 bpm track and one bed came out a fraction of a beat off (F 0.0 to 0.3), so read the jitter before trusting a bar start.

Details are in `skills/ff-montage/references/finding-music.md`.

## Verify

`ffkit verify` checks a file against the plan of its manifest:

- picture size, frame rate, colour tags, sound rate and channels
- duration within one frame of the plan (AAC sound may run up to four AAC frames, about 85 ms, past the picture because of encoder padding), and the frame count when the container states it
- integrated loudness and true peak (`ebur128`). A reel render warns when the level is more than 0.5 LU off its target or the peak is above it.
- black or frozen stretches (`blackdetect`, `freezedetect`) that no gap, hold, card or still of the plan accounts for. The check includes freezes that run through the last video frame. Planned holds and end cards account for freezes within their own spans. The frozen stretches of one shot roll up into one `unplanned_freeze` finding with their count and total seconds.

An error fails the verdict, and unplanned black or freeze is a warning. The thresholds (black below 0.10, still for 0.5 s) are heuristic. Black stops at about 4 to 7 percent grey, a still with 2 grey levels of noise is not frozen, and an exact still shorter than 0.55 s is not flagged (synthetic clips, ffmpeg 6.1.1, 2026-11-19). They are UNTESTED against a person's eye. A ProRes file cannot state its range, so an unstated range passes for it.

Scope checks run on the picture of each shot that is a take or a still (three frames each): the share of pixels clipped high and low, the share outside broadcast range (`signalstats`), and for neighbouring shots of one scene the ratio of mean saturation and the distance (CIE76) of the mean non-skin Lab colour.

| Check                          | Threshold          | Result      |
| ------------------------------ | ------------------ | ----------- |
| Clipped highs                  | above 0.5 %        | warning     |
| Crushed lows                   | above 1 %          | warning     |
| Out-of-range pixels            | above 0.1 %        | warning     |
| Saturation ratio of neighbours | outside 0.9 to 1.1 | warning     |
| Colour distance of neighbours  | above 6            | warning     |
| Colour distance of neighbours  | 3 to 6             | information |

- None of these fails a render. The thresholds are heuristics from the research notes, UNTESTED against a person's eye, and a noir look trips the lows warning on purpose.
- Clipping is read from the decoded RGB of a 96x54 frame, so it is approximate.
- `ffkit verify --json` prints every finding with its numbers, and the `scopes` finding holds the figures of each shot.

## View a finished film

`ffkit viewing MASTER --out DIR [--language L] [--model M] [--download-model]` makes what a blind viewer may read of a finished film. It writes `DIR/viewing.json` (contract `film-viewing` 1.0.0) and `DIR/sheets/sheet-NN.jpg`, and overwrites neither.

- The words are transcribed from the master's own soundtrack, the mix, so speech that music covers is lost as a viewer would lose it. The model is the one of `ffkit captions transcribe` (large-v3 on a GPU, small on the CPU, fetched only with `--download-model`).
- The picture comes as contact sheets of 4x3 frames, one frame per second at whole seconds from 0, each cell at most 384 px on its longer side. The document records the time of every cell, and the sheets together span the film.
- Before anything is written the document is checked against the bundled schema copy and against what the schema cannot say: words and sheets rise in time and lie inside the film, no word ends before it starts, and a sheet holds at most columns times rows frames. A word that ends up to 0.5 s past the film is cut to its end and a larger overshoot is an error. A zero-length word is kept as whisper gives it.
- A film with no sound is refused. The command prints a summary and a `next:` line naming `dramakit viewer view`, which reads the document.

## Scan a long video

`ffkit scan VIDEO [--out DIR] [--step S] [--top N] [--transcript FILE]` reads a long source and writes `NAME.scan.json` (schema `ffkit-scan/1`) and `NAME.sheets/`, one contact sheet of six frames per candidate. A taken name gets `-r2`, `-r3`. The video is only read, and the sheets carry no metadata of the source.

| Field of the file     | Content                                                                                                                                                                                                                                                                                                                               |
| --------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `cuts`, `cut_scores`  | Shot cuts from ffmpeg `scdet` on every frame of a 160 px grey copy. Cuts closer than `--min-shot` (0.5 s) to each other or to an end are dropped, the higher score staying                                                                                                                                                            |
| `samples.motion`      | One value per step (default 0.1 s): mean absolute change between consecutive sampled frames, minus the shot's quiet level (its 20th percentile), in units of 10 grey levels. The sample that spans a cut is zeroed. `samples.motion_raw` and `samples.spread` (share of the frame that changed by more than 12 levels) ride beside it |
| `samples.loudness_db` | Mean power of 10 ms frames per step, in dB re full scale. It is not LUFS                                                                                                                                                                                                                                                              |
| `silences`            | `silencedetect` at `--silence-db` (-40) for at least 0.4 s. Empty when the file has no sound                                                                                                                                                                                                                                          |
| `peaks`               | `t` where an action tops out, `onset_t` where it begins to rise, `strength` 0 to 1, `kind` `motion` or `sound` (a sound transient: 24 dB over the quiet before it is full strength), `kinds` both when a motion and a sound peak within 0.15 s were merged                                                                            |
| `candidates`          | Windows of 1 to 6 s around the peaks, never across a cut, best first, with `score`, `reasons` and `sheet`                                                                                                                                                                                                                             |

Sample `i` belongs to the time `i * step_s`: the change that arrives with the frame at that time, and for sound the step that ends there. Every threshold is a heuristic (`ScanFile` carries `settings`).

The score weights are in `scansignal.rank_candidates`:

- peak strength .55, motion variance .25, sustained motion .10, a whole spoken phrase .10
- less up to .30 when much of the frame changes at once (something near the lens, or a shaking camera)
- less .30 when the window cuts a phrase

With `--transcript` (SRT, WebVTT, or the segment list `dvr-transcribe` writes) a window edge that falls inside a phrase moves to the phrase edge when the length and the shot allow, and is penalised when not.

Speed:

- 583 s of 1080x1920 HEVC 10-bit (a 72.9 s phone clip joined eight times) scanned in 139 s, 4.2 times faster than real time, using 318 s of CPU and 386 MB at the peak, on a machine whose load average was above 30 on 16 cores. The seven joins came back as cuts within 0.01 s.
- Nearly all of it is decoding, which is why the profiles run on a 160 px copy at 10 samples a second.
- Six synthetic 60 s 1080x1920 clips (HEVC 10-bit, H.264 4:2:0 and 4:4:4, VP9, AV1, ProRes 422) all scanned at 10 to 18 times real time on a machine at load 25 (2026-11-19, low-entropy pictures, so not comparable to the phone clip).
- An idle machine and real footage in these formats are UNTESTED.

Motion is the plain frame difference, not optical flow. Measured on 729 frames of a phone clip, Farneback flow on a 160 px grey copy correlated 0.92 with the difference and took 4.4 s against 0.03 s, which would be about six minutes for ten minutes of video. The flow did not rank any moment differently enough to pay for that, so `scan` does not use OpenCV.

The ranking measures how much happens, not what. On a static phone clip of a bench-press set the five strongest candidates were a camera swing, a person walking past the lens and plates being carried, and the three reps of the set ranked 11th to 16th. Read the contact sheets, give `--transcript` where there is speech, and treat the list as a shortlist. A person or pose detector is the next step and UNTESTED here.

## Captions

`ffkit captions` makes the burned-in subtitles of a vertical short-form video with speech. Steps and measurements are in `skills/ff-montage/references/captions.md`.

| Command                                                                                   | What it does                                                                                                                                                                                                                                                      |
| ----------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `transcribe MEDIA --out WORDS.json [--language] [--model] [--download-model]`             | Word timestamps with faster-whisper, voice filter on, schema `ffkit-words/1`. GPU first, CPU int8 when the CUDA 12 cuBLAS library is missing, with one warning line that says why                                                                                 |
| `cards WORDS.json --out CAPTIONS.ass [--windows] [--corrections] [--style] [--highlight]` | Applies a `wrong -> right` file, cuts cards of 2 to 4 words and at most 14 characters that never cross a cut, writes ASS with a moving highlight and a first-word pop                                                                                             |
| `check CAPTIONS.ass --audio VOICE [--windows] [--corrections]`                            | Transcribes the voice before the mix again and flags cards with a word it does not hear, with times. Exit 1 on flags                                                                                                                                              |
| `doctor`                                                                                  | Whether faster-whisper imports and which device works. With a GPU that cannot load cuBLAS 12 it searches the home, `/opt/resolve/libs` and the CUDA folders for a copy that loads and prints the `LD_LIBRARY_PATH` line (installs nothing, search bounded to 5 s) |

- Styles live in `data/text_styles.json` (named, fonts by family name, PlayRes 1080x1920). `ffkit fonts list` shows the shipped faces.
- The burn step is an ffmpeg `ass=filename=FILE:fontsdir=DIR:shaping=complex` filter, with complex shaping and no letter spacing for Arabic and Indic scripts. The fonts folder is the caller's.
- Language is detected unless `--language` is given. `--model auto` picks large-v3 on a GPU and small on the CPU.
- The card limits are options (`--max-words`, `--max-chars`, `--pause`) whose defaults were measured on one reel.
- A manifest's caption cues are burned by `render`. `--caption-places` reports where they sit and warns of captions over faces and of unreadable logos.

## Delivery

Delivery stays with `dvr-deliver` of the `davinci-resolve` plugin: platform files, the two-pass loudness finish to -14 LUFS with a limiter, covers and the platform checks. `ffkit` has no second delivery chain. `dvr-deliver` burns captions on its own platform files. Measured:

- On the 43.5 s film above, `dvr-deliver --profile review MASTER OUT` accepts the ffkit master and delivers -14.2 LUFS, true peak -1.6 dBTP, QC clean.
- The default platform profile refuses a 24 fps master, because that recipe delivers 1080x1920 at 30 fps only. A 24 fps master from Resolve is refused the same way.
- A 30 fps master from `ffkit` (a manifest with `timeline_fps` 30, 1080x1920) is accepted. `dvr-deliver --platform` for tiktok, instagram_reels and youtube_shorts each returned `ok` with no failed check (3-shot synthetic film, 2026-11-19).

## Sharing with the other plugins

Plugins never import each other, so `ffkit` carries its own ports of what it needs and shares only files in `contracts/`.

- The `assembly-manifest` schema, copied into `data/contracts/` by `tools/sync_contracts.py`. `test_contract_copy.py` fails when the contract's major version moves past the one the reader was written for.
- The weights fetcher and its pins (`contracts/weights/`, listed under "weights users" in `contracts/consumers.json`) and the page renderer (`contracts/pagerender/`, shared with animation).
- Ports from `dvrkit` of `davinci-resolve`, trimmed to what a render uses: the frame arithmetic of `timecode`, the reading of the manifest (`conform_manifest`), `planned_layout` and `stem_span`, the own-insert sound rule of `conform_sound`, holds and title cards, the dip of `prepare_ffmpeg.duck_filter`, and the per-piece chain of `prepare_reel`. The `ffprobe` and `ffmpeg` runners are a fifth copy beside `dvrkit.commands`, `falkit.fetch_process`, `dramakit.media_facts` and `pubkit.media_probe`.

Back to the [root README](../../README.md) and the [docs](../../docs/README.md).
