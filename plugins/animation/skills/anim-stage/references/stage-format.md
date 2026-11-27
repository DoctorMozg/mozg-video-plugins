# The stage file

Read from `animkit/stage_model.py` and the stage page `data/animkit-stage3d.js` on 2026-11-23. `animkit stage check` refuses every rule below with the place and the value.

<!-- toc:start -->

## Contents

- Nodes
- The frame of reference
- Top level
- Objects
- Camera
- Lights
- Looks
- A stage that checks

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

## The frame of reference

three.js axes: metres, y up, the ground at y = 0, the camera looking along -z unless turned. An object's own frame is its box: the origin at its base centre, the axes turning, tilting and scaling with it, its front at +z. `left` and `right` in a relation are -x and +x of the parent's frame, `back` and `front` are -z and +z; they do not follow the camera.

## Top level

| Field           | Value                                                                                                                                              |
| --------------- | -------------------------------------------------------------------------------------------------------------------------------------------------- |
| `stage_version` | `2`                                                                                                                                                |
| `size`          | `[width, height]`, even, 16 to 7680                                                                                                                |
| `fps`           | 24, 25, 30, or text such as `"24000/1001"`; at most 60                                                                                             |
| `duration_s`    | above 0, at most 600                                                                                                                               |
| `look`          | `miniature`, `realistic` or `toon`                                                                                                                 |
| `background`    | `#rrggbb` (a `.mp4` take), `"environment"` (needs an `hdri`), or left out (a `.mov` with alpha)                                                    |
| `environment`   | `{"kind": "room"}` by default, or `{"kind": "hdri", "file": "sky.hdr"}`; `intensity` 0 to 4 (0.5 for a room, 1 for an HDRI), `rotation` in degrees |
| `ground`        | `colour` (left out: a shadow catcher that shows only shadows) and `size` `[width, depth]`, 20 by 20 m by default                                   |
| `camera`        | below                                                                                                                                              |
| `lights`        | up to 8; none gives the look's own sun                                                                                                             |
| `objects`       | 1 to 64                                                                                                                                            |

A colour background is painted behind the canvas, outside the tone map, so it lands exactly as written.

## Objects

Every object has an `id` (lower case, digits, `-` and `_`, starting with a letter, used once), a `kind`, an optional placement and `position`, an optional turn (`rotate`, `pivot`, `faces`) and an optional start for `scale` (above 0 to 10) and `opacity` (0 to 1), both 1 by default.

| Kind                        | Fields                                                                                           |
| --------------------------- | ------------------------------------------------------------------------------------------------ |
| `mesh`                      | `file` (a `.glb` beside the stage, at most 128 MB), `height` in metres                           |
| `card`                      | `image` (a cut-out PNG) or `frames` (a folder of 1 to 2000 PNGs of one size), `height` in metres |
| `box`, `cylinder`, `sphere` | `size` `[x, y, z]` in metres, `colour` (`#d8d2c4` by default)                                    |

- Sizes run from 0.005 to 500 m. A mesh is scaled to its `height`; its other two sides follow the model's proportions.
- A mesh needs every buffer inside the GLB and no required extension the loader lacks. It reads `EXT_texture_webp`, `KHR_mesh_quantization`, `KHR_texture_transform` and the material extensions clearcoat, emissive strength, ior, sheen, specular, transmission and unlit. Draco, meshopt and basisu are refused.
- A material with no metal-rough factor or map would be metal 1.0 in glTF and render black; the stage draws it as metal 0 with roughness 0.85. A mesh with no material at all is white and clips under the room light: give it a colour in its source or a texture.
- A card needs alpha (RGBA, LA, PA or a transparent colour); a picture without it would print as a rectangle. Its drawings play one a frame and loop unless `play` says otherwise (below), so a folder of an animkit take's frames walks in place. Its feet stand on its placement. `animkit stage cards TAKE --out FOLDER --feet X Y` makes that folder from a take with alpha: scaled (0.25 by default), cropped to what any frame draws, with `meta.json` giving the card's size and the feet in its pixels; `--centre-feet` crops evenly about the feet so the card's middle column stands on its placement, `--mirror` then flips it about them, and `--edge N` adds an N-pixel paper ring as a cut-out has. Feet that fall off the card are warned of.

### Placement

An object is a node (above). It takes at most one of:

- `parent: ID`: hangs from another object; `position` is its pivot in that object's frame.
- `on: ID`: rests on top of another object, centred, as its child; `position` moves it from there.
- `against: ID` with `side` (`left`, `right`, `back`, `front`): beside another object, touching it, as its child; `position` moves it from where the two touch, in the parent's axes, so a gap off a left side is a negative x.

With none of them, `position` `[x, y, z]` is the pivot in the world. It is `[0, 0, 0]` by default, and its y raises an object off what holds it. A parent cannot be a card. The page measures each object's box after loading and solves where `on` and `against` touch on every frame, the pivot's own offset included so the base touches. A crate `against` a house moves when the house's mesh is swapped.

### Turn

`rotate` `[pitch, yaw, roll]` in degrees turns an object about its pivot: yaw about y (0: front to +z), then pitch about x (a positive pitch tips its top towards its front), then roll about z (a positive roll tips its top towards -x). Pitch and roll run from -90 to 90. `pivot` is `[x, y, z]` as fractions 0 to 1 of the object's box, `[0.5, 0, 0.5]` (the base centre) by default, so a lever with its hub at the bottom keeps the default and one with its hub a tenth of the way up takes `[0.5, 0.1, 0.5]`.

`faces` is `"camera"` (a card's default) or the `id` of an object. The object turns towards it on every frame in place of its yaw, in the world whatever its parent does, so a card never shows its edge to a moving camera. An object with `faces` takes no yaw in `rotate` or in its keys; give a card `faces: null` to keep the yaw it is given.

- Turning a set piece turns what rests on it too: a crate `against` a house's left side stays at the house's left when the house is yawed to face the shot. Turn each set piece first, then place its children in its frame.
- `on` and `against` measure the untilted box, so a hinged part stays on its mount while it turns: a lever `against` a machine keeps its hub at the machine's side.
- The probe checks a tilted object's box against its own parent too, so a lever tipped into its machine is an overlap warning. It skips the floats and sinks checks for a tilted object and its children, since a tilted box's corners leave the ground about a hinge, and for an object that hangs from a `parent`.
- `animkit stage probe --json` gives each object's world box, after its turn and its parents', at every moment it checks, under `boxes`: `{"t": 0.3, "objects": {"lever": [min x, y, z, max x, y, z]}, "crossing": [["lever", "machine"]]}`. `crossing` names the pairs of solids whose triangles cross there; faces that only touch count, so an object and its parent usually appear. A `card_cross` fault names the solid, the card, how many of the moments it passes through the drawing and the first card pixel (column, row) it meets, with the frame the card shows at that moment.

### Motion

`keys` moves an object over the take: up to 32 keys, each with `t` (rising, after 0, within the take), `ease` (the camera's eases, `cubic-in-out` by default) and any of these channels:

| Channel         | Value                                                       |
| --------------- | ----------------------------------------------------------- |
| `x`, `y`, `z`   | the pivot's position in metres, in the parent's frame       |
| `pitch`, `roll` | degrees, -90 to 90, about the pivot                         |
| `yaw`           | degrees, for an object without `faces`                      |
| `scale`         | above 0 to 10, times its height or size, and its children's |
| `opacity`       | 0 to 1; at 0 the object is hidden                           |

- A key sets only the channels it names. Each channel eases from where the last key that set it left it, from its start at 0, and holds after its last key.
- Keys start after 0, so an object that appears later sets its start on the object: `"scale": 0.03` or `"opacity": 0`, then keys 1. To hold it until 1 s and grow it by 2 s, key the start value again at 1 s.
- A child moves, turns and scales with its parent on every frame: a cup on a tray that slides or turns, a parcel on a cart.
- An entrance starts off frame: put the start `position` outside the camera's view and key `x` and `z` to the mark. A card that walks keeps facing the camera; to turn it, give it `faces: null` and key `yaw`.
- The sun's shadow covers every place a key puts an object.
- A lever pulled down that springs back: `pitch` 55 at 0.3 s with `cubic-out`, -6 at 0.45 s and 0 at 0.55 s with `cubic-in-out`.

### Card playback

`play` sets how a card's drawings run: `from` (seconds, 0 by default; the first drawing shows before it), `rate` (drawings a second, up to 60; one a frame of the take when left out) and `mode`: `loop` (the default), `once` (stops on the last drawing) or `hold` (keeps the first). A walk cycle drawn on twos plays at `rate` 12 from the `t` its move starts.

## Camera

| Field      | Value                                                                                                                          |
| ---------- | ------------------------------------------------------------------------------------------------------------------------------ |
| `intent`   | `establishing`, `wide`, `medium`, `close` or `insert`                                                                          |
| `fov_y`    | vertical, 8 to 120 degrees                                                                                                     |
| `position` | `[x, y, z]` with y above 0                                                                                                     |
| `target`   | an object's `id` or `[x, y, z]`                                                                                                |
| `roll`     | -45 to 45 degrees, 0 by default                                                                                                |
| `keys`     | up to 32 keys, each with `t` (rising, after 0, within the take) and any of `position`, `target`, `fov_y`, `focus`, plus `ease` |
| `focus`    | depth of field, below; `false` turns it off                                                                                    |

Eases: `linear`, `cubic-in`, `cubic-out`, `cubic-in-out` (the default), `expo-in`, `expo-out`, `expo-in-out`, `back-out`, `spring`. `animkit stage camera REF` prints a block of these fields.

### Focus

`focus` is `{on | distance, f_stop, tilt}`, every field optional: `on` an object's `id` or `distance` in metres (0.05 or more) to focus at, the camera target when neither is given; `f_stop` from 0.7 to 32; `tilt` from -45 to 45 degrees. Without `focus`, the look decides: realistic focuses on the target at f/4, miniature at f/0.7 with a -45 degree tilt, toon stays sharp.

- The lens is a thin lens behind a 24 mm high frame, its focal length taken from `fov_y`, so blur follows the scene's real scale: a set 2 m away blurs little, and a closer camera blurs more.
- `tilt` turns the plane of focus about the camera's horizontal axis. A positive tilt lays it along the floor, as a tilt lens does for a sharp tabletop; a negative one stands it across the floor, which leaves a narrow sharp band at the target's rows and blurs what stands in front of or behind it, even in the same rows. Miniature's tilt-shift is that negative tilt.
- A set built life size blurs like a room. `animkit stage scale STAGE --by 0.2 --out NEW` writes the same stage at tabletop size: every length and focus distance, keyed ones too, times the factor, point and spot lights dimmed by its square, angles and the lens unchanged; a length below 0.005 m is held there and named. NEW goes beside STAGE, where its GLBs and cards are.
- A camera key's `focus` pulls the focus distance and the f-stop, eased as the key says; it takes no `tilt`.
- The blur is one pass over the frame's depth, with no history between frames: a card blurs by its figure, not its rectangle, and a sharp subject takes no halo from a blurred background. A blurred foreground spreads over a sharp background by how much of each pixel it covers.
- Miniature's f/0.7 and -45 degrees were set by eye on one stage with the camera 1.9 m from a 30 cm house (2026-11-22); the strength on other stages is UNTESTED.

## Lights

| Kind    | Fields                                                                      |
| ------- | --------------------------------------------------------------------------- |
| `sun`   | `azimuth` (0: from the camera's side, +z; 90: from +x), `elevation` 2 to 90 |
| `point` | `at` `[x, y, z]` above the ground                                           |
| `spot`  | `at`, optional `target`, `angle` 1 to 89 (30 by default)                    |

Every light has an `id`, `intensity` (0 or more), `colour` (white by default) and `shadow` (true for a sun, false otherwise).

The room is the fill and the sun the key, so their ratio decides whether a shadow shows. Measured on two stages (miniature and realistic, 2026-11-22): at room 1.0 the sun changed under 2% of the pixels by more than 10 grey levels and cast no shadow a viewer would see; at the 0.5 default the shadow reads, and the frame is about 15% darker. Lower the room further for a harder shadow (0.35 kept a miniature's shadow and dropped its mean grey from 190 to 137); a stronger sun adds little light where it grazes the set. The toon look ignores the room: its sun is the whole light.

## Looks

| Look      | Tone map | Exposure | Surfaces                        | Ambient occlusion      | Other                                             | Own sun (colour, intensity, azimuth, elevation) |
| --------- | -------- | -------- | ------------------------------- | ---------------------- | ------------------------------------------------- | ----------------------------------------------- |
| miniature | Neutral  | 0.95     | metal 0, roughness at least 0.8 | radius 0.35, scale 1.2 | focus f/0.7 tilted -45 degrees, grain 0.035       | `#fff1dc`, 2.2, 35, 50                          |
| realistic | AgX      | 1.0      | as authored                     | radius 0.25, blend 0.8 | focus f/4 on the target, grain 0.015              | `#fff4e6`, 3.0, 40, 35                          |
| toon      | Neutral  | 1.0      | as authored                     | none                   | shade steps 90, 170, 255; outline 0.025 m at most | `#ffffff`, 2.5, 30, 55                          |

- Grain is seeded by the frame number, so each frame differs from the next and matches itself on every render.
- A look's focus is a default; the stage's `focus` replaces it (see Focus).
- The toon outline is a static inverted hull; the shading steps replace the materials' own shading. Its width is 8% of the object's smallest side before its yaw, at most 0.025 m: a fixed 0.025 m line read as a black hole around 9 cm cups (2026-11-22).
- These values were set by eye on the builder stage and the S5 test stills (2026-11-21); the exposure of each look on other stages is UNTESTED.

## A stage that checks

```json
{
  "stage_version": 2,
  "size": [1080, 1920],
  "fps": 24,
  "duration_s": 4,
  "look": "miniature",
  "background": "#f4efe6",
  "ground": {"colour": "#e6dccb"},
  "camera": {
    "intent": "medium", "fov_y": 38, "position": [0, 1.6, 6], "target": "house",
    "keys": [{"t": 4, "position": [0.3, 1.4, 5], "ease": "cubic-in-out"}]
  },
  "lights": [{"id": "key", "kind": "sun", "azimuth": 35, "elevation": 40, "intensity": 3}],
  "objects": [
    {"id": "house", "kind": "mesh", "file": "house.glb", "height": 2.4, "rotate": [0, 80, 0]},
    {"id": "crate", "kind": "box", "size": [0.5, 0.5, 0.5], "against": "house", "side": "left"},
    {"id": "lamp", "kind": "cylinder", "size": [0.1, 0.4, 0.1], "on": "crate"},
    {"id": "fox", "kind": "card", "frames": "fox-walk", "height": 1.1, "position": [0.5, 0, 1.2]}
  ]
}
```

`house.glb` and the folder `fox-walk/` sit beside the stage file.
