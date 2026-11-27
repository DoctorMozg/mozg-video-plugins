# Panel depth: a flat panel as a multiplane shot

A painted panel or an AI still becomes a `multiplane` scene in three steps: clean plates on fal, `animkit panel split`, then the camera and the balloons by hand. Tried on four panels made for the trial (painted comic, anime, ink, flat cartoon; no people) on 2026-11-20. Every threshold is a design value from those panels, and how other styles split is UNTESTED.

## 1. Crop the panel

Crop it inside its drawn border and gutter first. An edit model redraws a border a pixel off, so the border lands in the nearest layer and doubles when the camera moves. The panel's even pixel size becomes the scene's `size`; render it at the film's size by scaling in the edit, or crop the panel to the film's aspect first.

## 2. Make the plates

Each plate is the picture before it with the nearest remaining object removed: plate 1 from the panel, plate 2 from plate 1, up to 4. Make them with `fal-assets` on the nano banana edit model, one edit per plate, the previous picture as the only reference. A prompt that worked on the four trial panels:

> Remove the fox and the log completely. Fill the area with what would be behind them, in the same style, colours and line weight. Keep everything else exactly as it is, the same framing and the same size.

- One object, or one group that stands together (a cat on a crate with its sign), per plate. Two groups at different distances need two plates, nearest first.
- The plate must keep the panel's pixel size; `panel split` refuses one that does not.
- The edit redraws the whole picture a little (2.5 to 9.3 levels of 255 on the trial panels, the most on ink hatching), so `panel split` takes plate pixels only inside the holes. A plate that moved or rescaled the picture cannot be used: draw it again.
- Look at each plate before the next edit. A ghost of the object left in the hole shows on every frame of the shot.

## 3. Split

```bash
animkit panel split panel.png --plate plate1.png --plate plate2.png --out shots/s04_panel
animkit scene check shots/s04_panel/scene.json
```

It writes `layers/layer1.png` (nearest) and onward, the background cut into `--planes` bands (default 2) by its own depth, and `scene.json`: every layer at a `depth` measured from the panel, nearest at 1, with a slow push in over `--duration` seconds. Without onnxruntime or the model it says so, the mattes are differences only, and the background is one plane; `animkit doctor` gives both install lines.

Read the printed shares. A layer of under 1% of the frame, or one that holds most of the frame, means a plate removed the wrong thing. Look at each layer over a bright colour before writing the camera: where an object and its fill share both colour and depth (a dark sign on a dark wall), part of it stays in the plate, and a pan shows it twice.

## 4. Camera

The layers are the panel's size, so the camera can show an edge. For the stage's `layerTransform`, no layer shows an edge while, at every moment,

- `z` is 0 or more (a push in), and
- the pan is within `|x| ≤ (1 − (1 − z) / zoom) · W / 2`, and `|y|` likewise with `H`: at `zoom` 1, `z · W / 2`.

That bound is the same for every depth. At the default push of 0.15 on a 1376-pixel panel it allows a pan of 103 pixels, reached only at the end of the push; a pan that starts at the first frame needs the push or a `zoom` above 1 there already. A pull back (`z` below 0) shows the edges of every layer at once. Depth blur (`focus`, `aperture`) on the far bands hides their soft seams.

How far the layers can travel before the cut-out look shows is a matter of taste; on the trial clips a push of 0.15 to 0.3 over 4 to 6 s read as depth, and pans past that were not tried.

## 5. Balloons and captions

A speech balloon moves with its speaker: make it a part with `parent` set to the speaker's layer (`layer1`), drawn as `art` or `text`, so it travels at that layer's depth. A caption box or a narration panel that belongs to the page has its own top-level part with no `depth`, so the camera does not move it. A balloon drawn into the panel stays in whichever layer took it; edit it out with the plates and draw it again as a part when it must read.

## Checks

- `animkit scene check` prints the panel's size and `renders as h264`.
- A render (`anim-render`) of the first and last frames shows no edge, no ghost of a removed object and no doubled border.
