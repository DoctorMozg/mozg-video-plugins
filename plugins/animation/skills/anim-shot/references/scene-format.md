# The scene file

A scene is one JSON file that `animkit scene check` reads and `animkit render` draws. Every field below is checked; an unknown field or a value out of range is refused with its place and value. `scene_version` is 2; `animkit migrate FILE` rewrites a version 1 scene.

<!-- toc:start -->

## Contents

- Nodes
- Top level
- Parts
- Properties a track keys
- Effects
- Tracks and keys
- Actions
- A small scene

<!-- toc:end -->

## Nodes

<!-- shared:nodes:start -->

A 2D scene and a 3D stage place things by one rule, as a 3D editor does. Each part or object is a node with an optional parent; it moves, turns and scales with that parent, and so does everything under it. A body, an arm, a hand and the paper it holds are four nodes, each the child of the one before.

- `position` puts the node's `pivot` in its parent's frame, or in the scene's or the world's frame for a node with no parent. `rotate` turns the node about its pivot and `scale` sizes it about the pivot.
- A key holds the channel's own value at its time, as an editor's curve does: a key of `x` at 120 puts the pivot at 120, not 120 from where it rests.
- A parent is another node of the same file, never the node itself, and parents never form a loop.
- A scene is in pixels with y down and `rotate` clockwise; a stage is in metres with y up and `rotate` `[pitch, yaw, roll]`. Seen from the front, a stage's (x, y) is a scene's (x, -y), and its roll is minus a scene's rotate.
- `animkit migrate FILE` rewrites a version 1 scene or stage to this rule, with the same poses frame for frame, and keeps the old text beside it as `FILE.v1.json`.

<!-- shared:nodes:end -->

## Top level

| Field        | Holds                                                                                  |
| ------------ | -------------------------------------------------------------------------------------- |
| `size`       | `[width, height]` in pixels, even sides up to 7680 (H.264 takes even sides only)       |
| `fps`        | frames per second, up to 60                                                            |
| `duration_s` | seconds, up to 600; the take has `round(duration_s * fps)` frames                      |
| `stepping`   | `ones`, `twos` or `threes`: how many frames each drawn pose holds, unless a track says |
| `background` | a colour such as `#f4efe6`; without it the take keeps alpha and renders as ProRes 4444 |
| `parts`      | the parts, in paint order unless `z` says otherwise                                    |
| `tracks`     | keyed properties of parts and of the camera                                            |
| `actions`    | presets that compile to tracks before the render (below); the stage never sees one     |
| `effects`    | `shake`, `haze` and `grain` over the whole picture (below)                             |

## Parts

| Field      | Holds                                                                                                                                                                                                                                         |
| ---------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `id`       | the part's name: a lower-case letter, then lower-case letters, digits, `_`, `-`                                                                                                                                                               |
| `parent`   | the part it hangs on; it moves, turns and scales with it                                                                                                                                                                                      |
| `pivot`    | the point of the art it turns and scales about, in the art's coordinates                                                                                                                                                                      |
| `position` | where the pivot sits, in the parent's coordinates (the page's for a top-level part), `[0, 0]` by default; an imported part has `position` equal to `pivot`, so moving one moves the other                                                     |
| `z`        | paint order among siblings, or among `draw_in`'s children; higher is in front                                                                                                                                                                 |
| `art`      | SVG markup drawn in the part's coordinates; a part with no art, image, swaps, text or morph is a group, a transform node that carries only its children                                                                                       |
| `image`    | a painted layer: a PNG, JPEG or WebP file in the scene's folder (a name such as `layers/sky.png`, never outside it, at most 64 MB and 7680 px a side), drawn at (0, 0) at its pixel size under the part's `art`; its clear pixels stay clear  |
| `swaps`    | named drawings, one shown at a time by the `swap` property; `swap_default` names the first                                                                                                                                                    |
| `depth`    | for a top-level part: its distance in a multiplane scene, 1 the focal plane, up to 100                                                                                                                                                        |
| `path`     | 2 to 64 `[x, y]` points the part travels along by `along`; `orient: true` turns it with the path                                                                                                                                              |
| `morph`    | `shapes` (2 to 16 SVG path `d` strings), `fill`, `stroke`, `stroke_width`; `shape` picks between them                                                                                                                                         |
| `text`     | one line of type: `content`, `size` (4 to 400), `weight` (300 to 900), `fill`, `family` (`sans-serif`, `serif`, `monospace`), `anchor` (`start`, `middle`, `end`), `by` (`letter`, `word`), `mode` (`rise`, `fade`, `type`), `span` (1 to 20) |
| `boil`     | line boil: `amount` (pixels, above 0 to 20, default 1.5), `drawings` (3), `frames` (2), `seed`, `grain`                                                                                                                                       |
| `scale`    | the part's size at rest about its pivot, above 0 to 100 (default 1); a key of `scale` replaces it, and a keyed `scale_x` or `scale_y` multiplies it                                                                                           |
| `rotate`   | the part's turn at rest about its pivot, in degrees clockwise (default 0); a key of `rotate` replaces it                                                                                                                                      |
| `opacity`  | the part's opacity at rest, 0 to 1 (default 1); a key of `opacity` replaces it                                                                                                                                                                |
| `draw_in`  | an ancestor among whose children the part and its own children paint, by `z`, while it still moves with its parent: a forearm with `draw_in: torso` and `z: 1` crosses in front of a torso its upper arm hides behind                         |

## Properties a track keys

| Property             | Starts at  | Meaning                                                               |
| -------------------- | ---------- | --------------------------------------------------------------------- |
| `x`, `y`             | `position` | the position of the pivot in the parent's coordinates                 |
| `rotate`             | `rotate`   | degrees, clockwise                                                    |
| `scale`              | `scale`    | both axes about the pivot; `scale_x` and `scale_y` multiply it        |
| `scale_x`, `scale_y` | 1          | one axis about the pivot                                              |
| `squash`             | 1          | scales y by s and x by 1/s, so the area stays the same                |
| `opacity`            | `opacity`  | 0 to 1                                                                |
| `along`              | 0          | share of the `path` travelled, 0 to 1                                 |
| `draw`               | 1          | share of each stroke of the art drawn on, 0 to 1                      |
| `shape`              | 0          | which morph shape shows; 1.5 is half way from the second to the third |
| `reveal`             | 1          | share of a text part's letters or words shown                         |
| `swap`               | —          | the name of the drawing shown; keys hold, they do not blend           |

The camera is the part id `camera`, with `x`, `y` (pan), `z` (dolly), `zoom`, `focus`, `aperture` (depth blur) and `shake` (0 to 40 pixels, see Effects). It moves only top-level parts that have a `depth`, farther ones less, and needs at least one.

## Effects

Each is a pure function of the time and a seed, so every render and every seek order draws the same frames. A visibility mask takes none of them.

| Effect  | Fields                                                     | What it does                                                                                                                                                |
| ------- | ---------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `shake` | `speed` (Hz, above 0 to 20, default 6), `seed` (default 1) | moves the whole picture, parts without a `depth` too, by up to the camera's keyed `shake` in pixels; the picture is enlarged just enough that no edge shows |
| `haze`  | `color` (`#rrggbb`), `amount` (above 0 to 1)               | mixes each layer with a `depth` toward the colour by `amount · (1 − 1/(depth − z))`: nothing on the focal plane, more the farther behind it                 |
| `grain` | `amount` (above 0 to 0.5), `seed` (default 1)              | a new noise each frame, blended as overlay over the whole picture; an opaque scene only, since a layer to composite gets its grain in the edit              |

A camera `shake` track alone takes the default speed and seed. Measured on one 1376x768 split panel of four layers, 120 frames, on 2026-11-20 under a load average of about 24: 159 ms a frame without effects, the shake adds nothing measurable, the haze and the grain about 22 ms each.

## Tracks and keys

```json
{"part": "arm", "prop": "rotate", "stepping": "twos", "loop": false,
 "keys": [{"t": 0, "v": 0}, {"t": 0.5, "v": -40, "ease": "back-out"}, {"t": 1.2, "v": -40, "hold": true}]}
```

- A key's `ease` shapes the move into it: `linear`, `cubic-in`, `cubic-out`, `cubic-in-out` (the default), `expo-in`, `expo-out`, `expo-in-out`, `back-out`, `spring`. No other name is accepted.
- `hold: true` keeps the key's value until the next key. A held key shows on its own frame even on twos or threes, so an ease into it lands on time; a key without `hold` shows on the step it falls in.
- A key holds the property's own value, as in a 3D editor: a `move` of `x` from 120 to 400 puts the pivot at 120, then at 400. A property with no track stays at the part's rest value, or the default.
- A track has keys or a `follow`, never both. `follow` repeats another part's change from rest of the same property `lag_s` later (above 0 to 2 s), times `gain`: added to the part's own rest for `x`, `y` and `rotate`, multiplied into it for `scale`; any other property takes the driver's value times `gain`: overlapping action for a tail, an antenna, a hand. A part never follows itself, and follows never form a loop.

## Actions

| `do`           | Fields                                                                                                                                                                   | Compiles to                                                                                                                                       |
| -------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------- |
| `move`         | `part` (or `camera`), `prop`, `to`, `start`, `end`, `from`, `anticipation` (0 to 1), `lead_s`, `settle` (an ease), `hold_drift`, `hold_s`                                | a wind-up the other way, the move, the settle, a moving hold                                                                                      |
| `squash`       | `part`, `t`, `amount` (above 0, below 1, default 0.3), `stretch`, `frames` (1 to 12)                                                                                     | a squash peaking on the impact frame, a stretch before it                                                                                         |
| `blink`        | `part`, `from`, `to`, `seed`, `mean_s` (2.5), `spread_s` (2.0), `drawings`                                                                                               | blinks at random gaps on `open`, `half`, `closed` swaps                                                                                           |
| `walk`         | `parts` by role (`hip`, `thigh_l`, `shin_l`, `thigh_r`, `shin_r` or one-piece `leg_l`, `leg_r`, then `arm_l`, `arm_r`), `period_s`, `facing`, `swing`, `bob`, `stepping` | a looping eight-pose walk cycle (design values, UNTESTED against a reference walk); one-piece legs swing to 13 degrees with no knee, as a shuffle |
| `idle`         | `part`, `period_s` (0.5 to 20), `amount` (up to 0.2)                                                                                                                     | a looping breath on `scale_y`                                                                                                                     |
| `lipsync`      | `part`, `at`, `lead_frames` (1), `cues`                                                                                                                                  | mouth swaps on ones, each a frame ahead of the sound                                                                                              |
| `show`, `hide` | `part`, `at`                                                                                                                                                             | opacity held at 1 or 0 from the frame of `at`; before the first one the part has the opposite state                                               |
| `exposure`     | `part`, `sheet` (`[drawing, frames]` rows, 1 to 240 frames), `start`, `end`, `loop`                                                                                      | a swap track that holds each drawing its frames                                                                                                   |

Several `move` actions on one part and property chain in time order and must not overlap; one may start at the very second the one before ends; the first one names `from`, and each later one starts where the one before it rests. `animkit lipsync` writes the whole `lipsync` action, cues included; paste it into `actions` as printed.

## A small scene

```json
{
  "scene_version": 2, "size": [640, 360], "fps": 24, "duration_s": 3,
  "stepping": "twos", "background": "#f4efe6",
  "parts": [
    {"id": "ball", "position": [120, 300], "pivot": [0, 20], "art": "<circle cy=\"0\" r=\"20\" fill=\"#e07a5f\"/>"}
  ],
  "tracks": [],
  "actions": [
    {"do": "move", "part": "ball", "prop": "x", "from": 120, "to": 400, "start": 0.4, "end": 1.4, "anticipation": 0.15, "settle": "back-out"},
    {"do": "squash", "part": "ball", "t": 1.4, "amount": 0.3}
  ]
}
```
