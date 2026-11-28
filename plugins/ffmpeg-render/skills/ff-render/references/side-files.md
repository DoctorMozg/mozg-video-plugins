# Side files

The files that carry a choice the manifest has no field for. The manifest is read, never written; the `assembly-manifest` contract is unchanged and no field is added to it for a grade, an effect, a graphic or a crop. A side file travels beside the manifest and is named on the command line. The other route (Resolve) reads the same manifest and ignores them.

## Which command takes which file

| Option                      | `plan`, `render`, `verify`         | Other                                    |
| --------------------------- | ---------------------------------- | ---------------------------------------- |
| `--grades FILE`             | yes                                | `ffkit match` writes one                 |
| `--effects FILE`            | yes                                | `ffkit beatfit --effects-out` writes one |
| `--texture NAME_OR_JSON`    | yes                                |                                          |
| `--reframe FILE`            | yes                                | `ffkit reframe` writes a crop path       |
| `--take-gain FILE`          | yes                                | see `stems.md`, level of a take's sound  |
| `--cut-fade-ms N`, `--font` | yes                                |                                          |
| `--graphics FILE`           | `plan` checks it, `render` lays it |                                          |
| `--caption-places FILE`     | `plan` checks it, `render` uses it |                                          |

Pass the same options to `verify` as to `render`: the verify plans the film again from them.

## Grades

A JSON object keyed by shot id, `*` for every shot without its own. A shot's grade beats `*`, and `*` beats the series look of the manifest.

```json
{ "*": { "cube": "look.cube" }, "s04": { "cdl": { "slope": 1.25, "offset": -0.05, "power": 1.0, "saturation": 0.0 } } }
```

- `cube` is one file or a list applied in order, then `cdl`, then `texture`. A relative cube name is read from the folder of the grades file.
- A look is written by `ffkit look write NAME OUT.cube`; `ffkit look list` names the six looks and the texture each suggests. All values are heuristic taste settings. Loading the same cube in Resolve with `SetLUT` is UNTESTED.
- `cdl` is slope, offset and power per channel with saturation on Rec. 709 weights; it was not compared with a Resolve CDL read-back (UNTESTED).
- `ffkit match MANIFEST --out DIR` writes `DIR/match/SHOT.cube` and `DIR/grades.json`; options `--hero SHOT`, `--strength` (0 to 1, default 0.6) and `--look NAME_OR_CUBE`. Shots marked `graded` are left alone and the hero is never moved.

## Texture

`--texture` over the whole film, or `"texture"` inside one grade: a preset name (`film-print`, `soft-glow`, `scope`) or an object with `halation`, `bloom`, `vignette` (each 0 to 1), `grain` (0 to 30 code values) and `letterbox` (an aspect ratio such as 2.39). Grain goes last and is baked into the master. A noir look trips the crushed-lows warning of `verify` on purpose.

## Effects and transitions

A JSON object keyed by shot id or by joint (`outgoing>incoming`, two neighbours on the main line). A shot takes one entry or a list, applied in order after its grade.

```json
{ "s03>s04": { "effect": "whip-left", "duration_s": 0.3 }, "s05": ["shake", { "effect": "glow", "params": { "opacity": 0.2 } }] }
```

- Ids come from `ffkit effects list`; params can only override the ones the entry declares. A side-file joint beats the manifest's `dissolve`. Anything but a dissolve comes from this file.
- `speed-ramp` keeps the shot's length and takes no joint. A `retime` of one use is `{ "effect": "speed-ramp", "retime": [[1.0, 0.9]] }`, speeds from 0.25 to 4.
- A render stops before it starts when this ffmpeg lacks a filter that an effect needs.

## Graphics list

`ffkit render --graphics FILE` takes an object with a non-empty `overlays` list (a bare list is refused); `ffkit plan --graphics FILE` reads and counts it before any render:

```json
{"overlays": [{"page": "template:lower_third", "shot": "s03", "offset": 0.5, "duration": 2.5, "params": {"name": "Night shift"}}]}
```

The entries are of `file` (a clip with alpha) or `page` (`template:NAME` or an `.html` path, with `params`), placed by `start` in timeline seconds or by `shot` and `offset`, with optional `duration`, `x`, `y` and `size`. A `file` takes `w` and `h` (one alone follows the clip's aspect) and, with both, `fit`: `stretch` (default), `contain` (transparent padding) or `cover` (cropped at the centre); a page refuses all three. An opaque clip works as a `file` too (a moving background: `w` and `h` of the film), and the list order is the z-order, later entries on top. Relative paths are read from the folder of the JSON. Pages are rendered into `graphics-cache/` of the output folder under a hash and reused; `--graphics-cache DIR` names one folder that several renders share, so a new round renders only the pages that changed, and `render` prints `graphics: N rendered, M reused`. The hash covers the files beside a page by content, so a stylesheet that was only touched renders nothing again, while a changed shared `ui.css` or script re-renders every page that sits beside it. `--refresh-graphics s07,s08` is the opt-in for a late edit: the named shots render when their hash is new and every other page reuses the newest clip made for the same entry (page, shot and offset or start, size, rate), recorded in a `KEY.json` beside each clip; `render` then prints `, K reused despite changes (--refresh-graphics)`, the count of clips taken although their page or params changed. Look at those pages before delivery. Page rules: `references/graphics-pages.md`. ffkit shows a `title` cue of the manifest only as the card of a shot without a picture; every other `title` and `on_screen_text` cue is laid by this file, and `plan` and `render` print `note: N text cue(s) of the manifest are not drawn` when none is given.

## Reframe

`--reframe FILE` is keyed by shot id (or `*`); a value is a crop path file written by `ffkit reframe` (relative names are read beside the side file) or a fixed `{ "x": 0, "y": 0, "w": 1080, "h": 1920 }` in source pixels. A path made for another picture size stops the plan, and stills are not reframed.

## Caption places

`--caption-places FILE` moves the manifest's `caption` cues off a face or off the graphic a shot exists for, since the `caption` style always sits at the bottom. It holds `shots` and `cues`, each keyed by id, each value `{"position": "top"|"bottom", "margin_v": N}`; `margin_v` is optional pixels on the 1080x1920 script. A cue's own entry wins over its shot's; a cue without `shot_id` belongs to the shot on screen when it starts. At the top without `margin_v` a caption sits at the `title_top_third` margin (270). An id the manifest lacks, a field other than these two, or a margin off the frame is refused. `ffkit verify` on a bound manifest looks for a face (YuNet, as `reframe` does) in the frame at each caption's middle second and warns `caption_over_face` with the cue and shot to move; it says `caption_faces_unchecked` when opencv or the YuNet weights are missing. The caption's band is estimated from its length and the style, so a face just beside it can be flagged or missed (UNTESTED on a real film), and a caption over a graphic is not looked for: watch the review for those.

```json
{"shots": {"s04": {"position": "top"}}, "cues": {"cap_narrator_7_1": {"position": "top", "margin_v": 330}}}
```
