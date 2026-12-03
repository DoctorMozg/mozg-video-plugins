# Put a transparent take over a film

Leave `background` out of the scene or stage JSON. Render to a `.mov` so animkit keeps transparency in a ProRes 4444 take.

```sh
animkit render badge.scene.json --out badge.mov
# For a 3D stage, use animkit stage render badge.stage.json --out badge.mov
```

Keep the shot under it in the bound assembly manifest. Add the take as a `file` overlay in a graphics side file beside `badge.mov`.

```json
{
  "overlays": [
    { "file": "badge.mov", "shot": "s04", "offset": 0.5 }
  ]
}
```

The layer starts half a second into `s04` and ends with the clip. Add `duration` to limit its window. Render at the film's frame rate for frame-accurate placement.

```sh
ffkit plan FILM.manifest.json --graphics graphics.json
ffkit render FILM.manifest.json --graphics graphics.json --out out
```

Watch the frame before the overlay starts, the first frame it covers, and the first frame after it ends. The underlying picture should stay visible through the transparent areas.
