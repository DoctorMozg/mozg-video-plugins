# Changelog

## Unreleased

## 0.49.1 - 2026-12-19

### Fixes

- Report encoder stalls during the final flush. ([#19](https://github.com/DoctorMozg/mozg-video-plugins/pull/19))
- Preserve integer frame rates at 1 fps. ([#19](https://github.com/DoctorMozg/mozg-video-plugins/pull/19))

## 0.49.0 - 2026-12-03

- `plan` and `render` share preflight checks for inputs, audio and FFmpeg capabilities. Bound media hashes are checked before encoding.
- `render` writes a receipt that `verify --receipt` can replay with the original inputs and options.
- Verification detects unexpected frozen tails, and changes to declared graphics dependencies invalidate the cache.
- Long renders report frame progress. Montage scan results explain why each moment was shortlisted.

## 0.48.3 - 2026-11-30

- No change of its own.

## 0.48.2 - 2026-11-28

- No change of its own.

## 0.48.1 - 2026-11-28

- No change of its own.

## 0.48.0 - 2026-11-28

- `--take-gain FILE` on `plan`, `render` and `verify`: a JSON of shot id to dB that sets the level of a take's own sound, a lip-synced voice included; a shot the manifest lacks is refused. Gain only, no loudness target; the manifest is unchanged.

## 0.47.0 - 2026-11-28

- A custom graphics page (not a template) gets its `params.font_file` mounted and a `font_url`, as a template does; a relative path is read from the page's folder. `ffkit graphics render` on a custom page does not mount it yet.

## 0.46.0 - 2026-11-28

- `venetian-blind`: a 1990s DVE transition of `strips` vertical slats that turn to black on the cut and open on the next picture (0.4 s), built by `scripts/build_dve.py` like the other three.
- `template:slam_banner`: a tilted slogan bar that scales in from big with a small overshoot, lands at `slam` seconds (0.3) and holds.
- A shot of origin `title` with the manifest's `end_card` cue and no title cue plans as black under the card; it was refused.
- The end card of a portrait film grows by the frame's height over its width (size 16 at 9:16, from 9); landscape and square are unchanged. `verify` counts black under a `template:end_card` as planned.

## 0.45.0 - 2026-11-28

- Three 1990s DVE transitions for `ffkit render`: `card-flip`, `spin-away` and `ripple`, written-out xfade expressions in perspective built by `scripts/build_dve.py`. A 6 s film at 1080x1920 with all three rendered in 137 s on one machine (2026-11-28).

## 0.44.2 - 2026-11-27

- No change of its own.

## 0.44.1 - 2026-11-27

- No change of its own.

## 0.44.0 - 2026-11-27

- No change of its own.

## 0.43.3 - 2026-11-27

- No change of its own.

## 0.43.2 - 2026-11-27

- A caption keeps the sign of its number at an edge: `100%.` burns `100%` and `$5` keeps its `$`, in manifest captions and word cards alike; before, the sign was cut as edge punctuation.

## 0.43.1 - 2026-11-27

- No change of its own.

## 0.43.0 - 2026-11-25

- No change of its own.

## 0.42.6 - 2026-11-25

- No change of its own.

## 0.42.5 - 2026-11-24

- No change of its own.

## 0.42.4 - 2026-11-24

- No change of its own.

## 0.42.3 - 2026-11-24

- A `lip_sync` voice stem whose shot file has no sound is mixed, with a warning, instead of being left out of the film.

## 0.42.2 - 2026-11-24

- Burned caption lines keep a quote or bracket whose partner stays in the line, instead of cutting it with the edge punctuation.

## 0.42.1 - 2026-11-24

- No change of its own.

## 0.42.0 - 2026-11-24

- No change of its own.

## 0.41.2 - 2026-11-23

- No change of its own.

## 0.41.1 - 2026-11-23

- `--caption-places FILE` on `plan`, `render` and `verify` moves the manifest's caption cues by shot or by cue: `position` top or bottom and an optional `margin_v`. A top caption without a margin sits at the `title_top_third` margin.
- `ffkit verify` on a bound manifest warns `caption_over_face` when YuNet finds a face in the frame at a caption's middle second inside the caption's estimated band, and says `caption_faces_unchecked` when opencv or the weights are missing. The band is estimated from the text length and the style (UNTESTED on a real film).
- `ffkit plan` and `ffkit verify` warn `logo_small` when a logo cue is drawn narrower than 0.15 of the frame's short side (one wordmark judged by eye, n=1, UNTESTED beyond it). The size is not changed.

## 0.41.0 - 2026-11-23

- `ffkit render` draws a manifest's `logo` cues itself, with the new `logo` template: the cue's picture (SVG included) in its corner, at its width in frame widths, with its fades, inside the strictest safe area, for the cue's range. Before, a logo cue was dropped without a word.
- `ffkit render` burns a manifest's `caption` cues in the `caption` style with libass, each for its own seconds (from its shot's start where it names one), uppercase and without edge punctuation as reel captions are. The script is written once to the graphics cache as `captions-<hash>.ass`. `ffkit plan` says how many caption cues the render burns. The hard rule on captions for a vertical short with speech now names this route.
- Templates without words take no font; `resolve_template` no longer needs `font_file` in every spec.

## 0.40.0 - 2026-11-23

- No change of its own.

## 0.39.0 - 2026-11-23

- No change of its own.

## 0.38.1 - 2026-11-23

- No change of its own.

## 0.38.0 - 2026-11-22

- No change of its own.

## 0.37.1 - 2026-11-22

- No change of behaviour. The README no longer says forced software GL repeats its frames under any load: rendered alone it did, but under parallel load SwiftShader's antialiasing varied a few edge pixels of a three.js page (2026-11-22).

## 0.37.0 - 2026-11-22

- WebGL in a graphics page draws on the graphics card (ANGLE on the desktop GL driver) when Chrome finds one, and on SwiftShader otherwise with a warning; `$FFKIT_GL` set to `gpu` refuses the fallback and `software` forces SwiftShader. On one RTX 4090 a 3D page at 1080x1920 took 0.09 to 0.14 s a frame against 1.4 to 1.7 s on SwiftShader (2026-11-22, n=1).
- A graphics render stops only when no frame reaches ffmpeg for four seek limits; before, it was killed after 60 s plus 2 s a frame, however steadily a slow page kept drawing.
- GPU WebGL is not bit-exact between renders under parallel load; tests that compare frames force SwiftShader.

## 0.36.2 - 2026-11-21

- No change of its own.

## 0.36.1 - 2026-11-21

- No change of its own.

## 0.36.0 - 2026-11-21

- `ffkit render --review-crf N` (0 to 51, default 18) sets the review file's quality; a 320 s flat-graphics film came out at 1.19 Mbps at CRF 18.
- The planner counts `short_stems` and `music_tail`; verify warns `stem_short` (a stem without `loop` asks more than its file holds) and informs `music_ends_early` (a gap over one frame), both naming `loop: true` (a hard repeat, no crossfade). verify prints one information line for the freezes that graphics overlays excuse.
- `GraphicsRenderer.sample` (shared page renderer) and `ffkit graphics still`: PNG stills and a tiled sheet of a page at chosen times, or of the page entries of a shot in a graphics file.
- `ffkit graphics keepout`: samples a page and reports when `data-keepout` elements and `params.keepout` zones collide, with times and depth; exit 1 on a collision. The 0.25 s step and the 0.05 opacity cutoff are UNTESTED.
- The graphics cache hashes the files beside a page by content, not mtime: a touched shared stylesheet no longer re-renders every page (15 pages, about 17.5 min, of which 13 came out identical in the r7 production). `ffkit render --refresh-graphics SHOTS` is the opt-in that renders only the named shots and reuses the newest clip of the rest, printing how many were reused despite changes.
- verify warns `poster_solid` when frame 0 is one flat tone (luma range of 8 or less; UNTESTED beyond synthetic fixtures). `ffkit viewing` takes its sheet frames at whole seconds from 0 in place of 0.5, 1.5, so the blind viewer sees frame 0; film-viewing is unchanged, and its example document still shows mid-second times.
- assembly-manifest 1.8.0 (minor): optional `project.brand.clear_zone`, the padding kept clear around the logo as a fraction of its drawn height. `ffkit graphics keepout --manifest FILE` pads the element tagged `data-keepout="logo"` by it; the `end_card` template tags its logo. Nothing in a render depends on it.

## 0.35.0 - 2026-11-21

- `ffkit viewing MASTER --out DIR` writes a film-viewing 1.0.0 document for a blind viewer: the words faster-whisper hears in the final mix, with their times, and contact sheets at 1 fps (4 by 3 cells), validated before anything is written. It never overwrites.
- New contract `film-viewing` 1.0.0, owned by this plugin and read by dramaturgy.
- `jsonschema` joins the optional requirements, for that validation; a missing package names its pip command.

## 0.34.0 - 2026-11-20

From a sweep of 2026-11-20 (n = 9 productions); assembly-manifest is now owned by this plugin.

- Stems take `target_lufs` (a measured linear gain after trim and filter), `filter: phone` (the 300 to 3400 Hz telephone band, with a 1.8 kHz lift), `trim_from_s`, `fade_in_s`, `fade_out_s` and `loop` (contract minor 1.7.0). Five productions had mixed these by hand. Measured on tones only: a stem alone lands within 1 LU of its target; speech and music are UNTESTED.
- `ffkit render --graphics-cache DIR` shares rendered pages across renders and prints `graphics: N rendered, M reused`; the cache had been one per output folder (12 copies of the same clips in one production).
- A `file` overlay takes `w`, `h` and `fit` (`stretch`, `contain`, `cover`); an opaque clip works as an overlay, and the list order is the z-order.
- `verify` rolls `unplanned_freeze` up to one warning per shot, counts a hold under a graphics overlay as planned (`ffkit verify --graphics`), and warns `frozen_without_voice` where the picture holds 1.5 s or more with no voice stem sounding. A 4:22 motion-graphics film had given 204 freeze lines.
- `verify` fails `voice_cut`, a voice stem that runs past the film's end; only bind had failed it (bug 3 of 2026-11-14). A voice stem that starts after the end is still caught by bind alone.
- `ffkit render` prints a line as each pass starts and ends (graphics, loudness, render, each verify), and its `next:` line names `ffkit verify` and `pubkit listing` in place of the frozen `dvr-deliver`.

## 0.33.0 - 2026-11-20

- `ffkit render` writes an episode of a series (a manifest with `project.series`) into a folder named for its `series_id` under `--out`, unless a folder of that name is already in the path. The episodes of three series had been written loose into one render folder (34 files, seen 2026-11-20).

## 0.32.0 - 2026-11-20

- No change of its own; moves with the suite.

## 0.31.0 - 2026-11-20

- From the late results of the UNTESTED pass (2026-11-19): the ff-render skill says how to get a bound manifest, which steps a plain render skips, why `verify` runs again and what ffprobe shows on a master; no change of behaviour.

## 0.30.0 - 2026-11-19

From a pass over the suite's UNTESTED claims (2026-11-19): measured numbers in the docs, and the fixes below.

- `fadeblack`, `fadewhite`, `dip-black`, `dip-white`, `flash` and `zoom-punch` play the last picture into the cut and the next one out of it. Their expressions read xfade's progress as running 0 to 1 when it runs 1 to 0, so between two different shots the next picture showed first, dipped, the last one came back, and then a hard cut to the next (seen 2026-11-19 on a red-to-blue join). Two grey shots, which the tests used, could not show the order; a red-to-blue test now does.
- Captions and titles are burned with the `ass` filter and complex shaping in place of `subtitles`, whose simple shaping never formed Devanagari conjuncts (seen 2026-11-19 with Noto Sans Devanagari). Latin text now gets the font's kerning: a three-word Montserrat Black caption moved by a few pixels, the same by eye.
- `ffkit reframe --box` warns when the tracker lost the box and did not find it again: tried again on the last good box, it locks onto the background there and reports success, so the window held still for the rest of the shot with one early "lost" line (an 80 px patch at 150 px a sample, 2026-11-19). The warning gives the time of the loss and how long the box stayed put.
- Caption cards and reel titles on a style with letter spacing (`caption`, `caption_heavy_caps`, `caption_comic`, `accent_line` and the ad-safe one) write Arabic and Indic text with no spacing: libass in ffmpeg 6.1.1 drew spaced Arabic as isolated letters in reverse order, and spaced Devanagari, under complex shaping, as signs on dotted circles (2026-11-19). The caption preset's limits are now measured on 10 languages (see the captions reference of `ff-montage`).

## 0.29.0 - 2026-11-18

- No change of its own; moves with the suite.

## 0.28.1 - 2026-11-18

- `ffkit graphics` serves a page's files through symlinked folders, where it answered 404, and fails the render when the page asked for a file that is not there or a script threw, where it exited 0 with blank frames. `..` still cannot leave the page's folder or a mount.

## 0.28.0 - 2026-11-18

- The Chrome page renderer (`cdp.py`, `graphics.py`) is a synced copy of `contracts/pagerender/`, which animation shares; it also encodes an opaque H.264 clip, which only animkit uses so far; ffkit still renders its overlays as ProRes 4444.

## 0.27.0 - 2026-11-15

- End cards and legal supers drawn from a manifest sit inside the safe area of the frame's aspect, the widest margin of every placement in the new `data/aspect_safe.json`: at 9:16, YouTube's vertical safe zone (288, 672, 48 and 192 px of 1080x1920) and Meta's Reels advice (14 % top, 35 % bottom, 6 % sides), both read 2026-11-15, and TikTok's In-Feed template as measured by a third party (UNTESTED); at 16:9 the 5 % of EBU R95. Both templates take `safe` (top, right, bottom, left in %), which replaces the legal super's `margin`.
- `ffkit reframe-film MANIFEST --aspect RATIO --out DIR [--box SHOT=T:X,Y,W,H]` writes a crop path for every take a manifest shows and the `reframe.json` map that `render --reframe` reads, so an aspect version reuses the master's takes. The reader takes `keep_in_frame`; a product shot without a box is warned of, as no detector finds a product.
- Assembly-manifest 1.6.0 for ads: `ffkit render` draws each `end_card` cue from the manifest itself with the `end_card` template, in the name, first colour, logo and font of `project.brand` (the call to action alone leads when the manifest has no brand), at the cue's shot and seconds; no graphics file is needed for it. Each `legal` cue is drawn the same way with the new `legal_super` template: the brief's line, light on a dark block, centred at the foot of the frame inside the 5 % graphics safe area of EBU R95, its x-height 30 of 1080 lines of the short side as BCAP's superimposed-text guidance prefers (read 2026-11-15), in the brand's font when there is one; a 9:16 frame keeps the same pixel size. `ffkit plan` no longer counts a legal cue as undrawn.
- The `end_card` template takes a `link`, shown under the tagline in the accent colour.

## 0.26.0 - 2026-11-15

- Templates move with eased motion: `title`, `lower_third` and the new `counter` (a number, a clock or a stopwatch that counts on its own curve) and `end_card` (brand, rule, tracked tagline and a `logo` that builds on a spring) take `reveal` (fade, rise, wipe, mask, blur, track), `split` (line or word stagger), `ease_in`/`ease_out` (cubic and expo in, out and in-out, back-out, spring), `enter`, `exit`, `stagger` and `delay`. The curves live in `data/ffkit-motion.js`, tested by `node --test` under `make js`; default timing shrinks to fit a short page, and an entrance the caller set that ends after the exit starts is refused. The graphics cache now keys on the motion script and a template's logo, and a logo without a font file no longer looks up a missing `font_url`.
- `ffkit plan` and `render` note how many `title` and `on_screen_text` cues of the manifest are not drawn when no `--graphics` file is given, where they were dropped without a word, and `ffkit plan --graphics FILE` checks the file before any render.
- `ffkit plan` and `render` warn about a voice stem that runs past the end of the pictures and say how many seconds of it are cut, where the cut was silent before.

## 0.25.0 - 2026-11-14

- No change of its own; moves with the suite.

## 0.24.0 - 2026-11-14

- `ffkit cuts check` marks `tight-out` (the next word under 60 ms after the out point) and `tight-in` (a word starting under 60 ms after the in point; `onset_after_ms` in the rows) on cuts that clip nothing yet, with a warning under the table; `--guard-ms` sets the margin. Field report: one in point 20 ms before its word and out points 10 to 47 ms before the next. Tested on a synthetic voice; the margin is UNTESTED beyond one phone clip.
- `ffkit captions cards --words-time output` drops each word whose middle lies outside every voiced shot and warns with the word and its time. Field report: a transcriber heard "to be continued" over a silent end shot.

## 0.23.0 - 2026-11-14

- No change of its own; moves with the suite.

## 0.22.1 - 2026-11-13

- `ffkit doctor weights [--fetch beat-this-final0|yunet-2023mar]` lists and fetches the model files over the pins and cache that davinci-resolve shares (`contracts/weights`). Tested on fakes only; a real download is UNTESTED. It supersedes the 0.22.0 line saying the Beat This! weights come from `dvr-doctor weights --fetch`; that route still fills the same cache. The reframe step reads the shared cache path.
- `ffkit music check-plan` checks generated beds against a composition plan with numpy and ffmpeg, in place of the retired `dvr-analyze-music --plan`; tested on synthetic beds only.
- The media probe and the runner's `stderr_tail` are the shared, tested modules.

## 0.22.0 - 2026-11-12

Finishing for reels: cut points, loudness, legal range, music sections and verify. Every new path has tests; the live effect is UNTESTED where a line says so.

- Clean break: `ffkit reel snap` is removed; use `ffkit cuts check` (reports tail decay, no-room and overlap cases) and `ffkit cuts snap` (moves a cut onto the frame grid). A 40 ms fade closes a phrase end. Speech islands (`ffkit-islands/1`) and a voice cut feed the snap; captions follow the voice across J and L cuts.
- Clean break: `loudnorm` is replaced by trial AAC encodes that fit gain and limiter ceiling on the delivered file. Measured on two reels: -15.2 LUFS and -0.6 dBTP became -14.2 and -1.8; -14.5 and -1.7 became -14.0 and -2.4. A clamp after the caption and title burns keeps pixels in legal range (out-of-range share 0.12 to 0.33 percent down to 0.027 percent or less on two reels). `verify` warns on off-target loudness and true peak and on a voice cut that is too short, and tolerates up to four AAC frames of padding; it skips colour jumps between shots of one source.
- Music: a sections list (level and centroid steps, snapped to downbeats), `fit --length` and `--drop-at` for a bed plan, `provider_id` in the licence record, a mood split into per-word queries, a warning under 128 kbps. Five of eight hand-measured changes landed within one beat (UNTESTED beyond that source).
- Transitions: `transitions suggest` takes a reel or a bound manifest, places beat offsets from the bed section under each cut and proposes a flash or a dip at a colour jump of dE 6 or more (UNTESTED threshold). Dips, fades, flash and zoom punch are written-out expressions with peaks on the cut; directional texts follow the measured entry side; HLG and PQ are tone-mapped or refused.
- Reel `titles[]` and `labels[]` burn as a second ASS after the captions; `render --master prores|dnxhr_lb|none`; cards run without a caption file and have per-language no-end words (en, ru); match cubes limit range softly (knee 0.9, heuristic); `captions doctor` finds a CUDA library shipped by another application.
- Light commands import no numpy or opencv; the heavy imports sit inside the handlers, and the missing-package error names the command that asked.
- Beat tracking: `ffkit beats` is the only beat analyser of the suite. Beat This! weights are fetched by `dvr-doctor weights --fetch beat-this-final0`; without them the numpy tracker runs.
- One shared ffmpeg runner replaces the plugin's own; a missing program reads "is not on the PATH of this run".
- 12 trigger evals (3 positive, 3 near-miss per skill): 12 of 12 passed, one run, sonnet, no ablation.

## 0.21.0 - 2026-11-12

Short vertical edits from the user's own clips: a reel format, captions, fonts, transitions, a speech mode for `scan` and a music finder. Every new path has tests; the live effect is UNTESTED where a line says so. New optional Python dependency: `faster-whisper` (only `ffkit captions` and the speech mode of `scan` import it); the render path still needs none.

- `ffkit-reel/1`: an edit format for a reel without a manifest. `ffkit render`, `plan` and `verify` read it, with a phone voice chain and a two-pass `loudnorm` for reels, J and L cuts, and `peak_at` to land a beat on an action peak.
- `ffkit captions`: `transcribe` (faster-whisper on the GPU, a CPU int8 fallback; `--download-model` is the only command that fetches a model), word corrections, caption `cards`, `check` against the voice, and `doctor`. Captions are mandatory for a vertical video with speech: `verify` reports an error when they are missing. Caption text styles come by look, kept inside platform safe zones.
- Fonts: a static roster of 54 faces in 31 families, Latin and Cyrillic, all under the OFL, built by `scripts/build_fonts.py` pinned to one commit of google/fonts; `ffkit fonts list` and `check`; the burn runs under a font guard that isolates the user's own fonts.
- Transitions: a grammar reference, four new effects (`zoom-punch`, `dip-black`, `dip-white`, `glitch`) and `ffkit transitions suggest` for a reel. The suggestions are a heuristic, UNTESTED on a live reel.
- `ffkit scan --mode speech` (and `auto`, which picks it when a transcript covers 40% of the video): an opt-in mode that lifts motion candidates after named words from per-language word lists (`data/speech_words/`; `--keywords` adds more). It did not beat the motion ranking on the one clip measured, so motion stays the default; other clips and languages are UNTESTED.
- `ffkit music`: `search` and `get` (Openverse anonymous search; Jamendo `get` for personal use only), a licence policy per use, a licence record (`add`, `used`) for claim clearance, and `fit` to check a track against the edit. Epidemic Sound is reached through its own MCP, described in skill text. A commercial song without a licence is refused by rule.
- Skills: a speech-led product reel as an optional reference example (not a default flow), and `ff-montage` shortened. The new skill text is UNTESTED with a model.

## 0.20.0 - 2026-11-12

First release of the plugin: the `ffkit` command and the skills `ff-render` and `ff-montage`.

- `ffkit plan`, `render` and `verify` render the bound edit manifest (assembly-manifest 1.5) with ffmpeg alone: a ProRes 422 HQ master and an H.264 review file in one pass, never over an existing file, then a check of streams, black and freeze, and loudness. One real film (43.5 s, 1080x1920) rendered in 73 s; films of 100 shots or more are UNTESTED.
- Grading: `.cube` and CDL in 16-bit planar RGB, six coded looks (heuristic), `ffkit look`, `ffkit match` (per-scene Lab match to a hero shot; on real AI takes UNTESTED), texture presets, and scope checks in `verify` (clips, out-of-range, saturation, same-scene colour distance).
- Effects: a catalogue of 21 transitions, 8 shot effects and 2 generated sounds in `data/effects.json`, an `--effects` side file, manifest dissolves compiled with xfade and acrossfade, 15 ms take-sound fades at hard cuts. Whoosh level and clicks on real takes are UNTESTED.
- Graphics: HTML, CSS, SVG and canvas pages rendered frame by frame in headless Chrome over the DevTools protocol (no third-party JavaScript), four templates, ProRes 4444 alpha overlays laid last and never graded, cached by hash. About 6-7 fps on one tab; `--workers` is not built.
- Montage: `ffkit scan` (cuts, motion, loudness, silences, peaks, ranked candidates, contact sheets; a ranking on one gym clip put camera swings and walkers first, so it is a shortlist), `ffkit reframe` (subject-following crop path with OpenCV; the face model is read from the davinci-resolve weights cache and never fetched), `ffkit beats` and `ffkit beatfit` (cuts snapped to beats inside handles, action peaks landed by window shifts and bounded speed ramps; on one reel Beat This! snapped 7 of 7 cuts and the numpy fallback 6 of 7).
- Python dependencies, approved on 2026-11-12: `numpy` and `opencv-contrib-python` (scan, reframe, beats), and optionally Beat This! with `torch`, `einops`, `soxr` and `rotary-embedding-torch`. The render path (`plan`, `render`, `verify`) needs none of them.
- Skills `ff-render` and `ff-montage` are lint-checked only and never run by a model on a real task: UNTESTED.
