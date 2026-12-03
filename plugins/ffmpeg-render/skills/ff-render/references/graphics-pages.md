# Graphics pages

A graphic is a web page rendered frame by frame in headless Chrome and encoded as ProRes 4444 with alpha. It needs Chrome or Chromium (`google-chrome`, `chromium` or the path in `$FFKIT_CHROME`) and no download; a failed run leaves no file and an existing output is never overwritten.

```bash
ffkit graphics render template:title --fps 24 --size 1080x1920 --params card.json --out title.mov
ffkit graphics render pages/bug.html --fps 24 --size 1080x1920 --duration 4 --out bug.mov
```

`--fps` and `--size` are required; use the film's rate and size. `--duration` defaults to the page's `__duration`.

WebGL draws on the graphics card when Chrome finds one (ANGLE on the desktop GL driver) and on SwiftShader otherwise, with a warning; `$FFKIT_GL` set to `gpu` refuses the fallback, and `software` forces SwiftShader. The log names the GL that drew. On one RTX 4090 machine a 3D page at 1080x1920 took 0.09 to 0.14 s a frame on the card against 1.4 to 1.7 s on SwiftShader (2026-11-22, Chrome stable, n=1).

## Page contract

The renderer calls `window.__seek(t)` for each frame and takes a screenshot when its promise resolves. A page provides `window.__duration` in seconds; the shipped helper provides `__seek`.

```html
<script src="/__ffkit/ffkit-page.js"></script>
<script>
  window.__duration = 3;
  window.render = (t) => { /* draw the canvas for time t */ };
</script>
```

- `__seek(t)` pauses every CSS animation, transition and Web Animations entry and sets its time, sets SMIL time in each `<svg>`, calls `window.render(t)` if it exists, and resolves after two animation frames.
- `Math.random` is seeded (`params.seed`), and `Date` and `performance.now` are held to the frame time, so two renders of a page give the same frames. A library that reads the clock or random numbers on its own is not made deterministic.
- The page reads `window.__params` (the JSON of `--params`), may set `window.__ready` to a promise (fonts, images) awaited before frame one, and may call `ffkit.loadFont()`, which loads `params.font_file` or uses `params.font_family`. In a graphics file the render mounts a custom page's `params.font_file` (relative to the file's folder) as it does a template's; `ffkit graphics render` does not, so there the page loads its own font.
- The page is served from its own folder on `127.0.0.1` and the helper from `/__ffkit/`; nothing else is reachable and no web font is fetched. Keep every file the page needs in its folder.
- A page that cannot be rendered fails with a message naming the contract and the page errors Chrome saw.

## Declaring dependencies for a film render

Add `dependencies` to a custom page entry in the graphics side file. The `page` path starts at the side file's folder. Each dependency starts at the page's folder.

```json
{
  "overlays": [
    {
      "page": "pages/bug.html",
      "shot": "s04",
      "dependencies": ["ui.css", "assets/logo.svg"]
    }
  ]
}
```

List every local file the page loads, including assets loaded by its stylesheets or scripts. The cache already includes the page, the shipped helpers and a font mounted through `params.font_file`. Use `[]` for a self-contained page. Each declaration must name a file inside the page's folder. The cache uses file contents, so editing a declared asset triggers a render and touching it leaves the cached clip reusable.

When the entry omits `dependencies`, a normal film render renders that page again. With `--refresh-graphics`, an entry outside the selected shots can explicitly reuse a previous clip. The render log names that clip and reports when its dependencies were undeclared.

## Templates

`template:NAME` takes JSON parameters; a misspelled or invalid one fails before Chrome starts. Text goes in through `textContent` or `fillText`, so markup in a title is shown, not run. Colours are `#hex` or a name.

| Template          | Parameters (required first; defaults in brackets)                                                                                                                                                                                                         |
| ----------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `title`           | `text`, `subtitle` [""], `duration` [3], `size` [8], `align` [center], `color`, `background` [none]; motion [mask, line]                                                                                                                                  |
| `lower_third`     | `name`, `role` [""], `duration` [4], `position` [left], `color`, `accent`; motion [mask, none]; the bar grows, the panel wipes open                                                                                                                       |
| `kinetic_caption` | `words` [{text, start, end}], `duration`, `size` [7], `position` [bottom], `color`, `highlight`, `max_words` [4], `gap` [0.6]                                                                                                                             |
| `prop_card`       | `title`, `lines`, `kind` [document or sign], `duration` [4], `paper`, `ink`, `angle` [-2], `stamp` [""], `stamp_at` [1.5]                                                                                                                                 |
| `counter`         | `to`, `from` [0], `format` [number, clock or stopwatch], `decimals` [0], `prefix`, `suffix`, `label` [""], `count` [2 s], `count_ease` [expo-out], `duration` [4], `size` [16], `color`, `accent`, `background` [none]; motion [rise, none]               |
| `end_card`        | `brand`, `tagline` [""], `logo` [none], `duration` [4], `size` [9], `color`, `accent`, `background` [#0E0E10], `safe` [5, 5, 5, 5]; motion [mask, word]; the logo builds on a spring                                                                      |
| `legal_super`     | `text`, `x_height` [2.78, % of the short side], `safe` [5, 5, 5, 5: top, right, bottom, left in %], `duration` [4], `fade` [0.2], `color`, `background` [#0E0E10]; centred at the foot of the frame, inside the graphics safe area                        |
| `slam_banner`     | `text`, `duration` [3], `size` [8], `position` [center, top or bottom], `tilt` [-6, degrees], `color`, `background` [#D7141A], `slam` [0.3, seconds to land], `from_scale` [3], `exit` [0.25]; drops in on a back curve and lands at `slam`               |
| `logo`            | `logo` (a picture file, SVG included), `position` [top_right; top_left, bottom_left, bottom_right, center], `size` [0.12, frame widths], `duration` [4], `fade_in` [0], `fade_out` [0], `safe` [5, 5, 5, 5]; a watermark, each fade at most half the page |

Motion, on `title`, `lower_third`, `counter` and `end_card` (defaults per template in brackets above): `reveal` (fade, rise, wipe, mask, blur or track), `split` (none, line or word: the units that come in one after another), `ease_in` [expo-out] and `ease_out` [cubic-in] (linear, cubic-in, cubic-out, cubic-in-out, expo-in, expo-out, expo-in-out, back-out, spring), `enter` [0.8 s], `exit` [0.5 s; 0 holds to the end], `stagger` [0.08 s between units] and `delay` [0 s]. An entrance that ends after the exit starts is refused. A counter's `clock` is minutes of the day shown as HH:MM (1607 is 02:47 the next day); `stopwatch` is seconds as m:ss. `logo` is a file path, served to the page like `font_file`. The curves live in `data/ffkit-motion.js`, which a page of its own can load from `/__ffkit/ffkit-motion.js`.

## Seeing a page before the render

`ffkit graphics still PAGE|template:NAME --size WxH --at 0,3,6.5 [--params P] --out DIR [--sheet]` seeks the page to each time and writes `DIR/NAME_t003.000.png` (it never overwrites); `--sheet` adds one tiled JPEG on a grey backdrop. `--graphics FILE --shot SID` takes the page entries of a graphics file placed on that shot, with their own params; `--at` is then seconds into the page. A time outside 0 to the page's duration is refused. Check each page here before the long render.

## Keeping things apart

`ffkit graphics keepout PAGE|template:NAME --size WxH [--params P] [--every S] [--at T,...] [--json]` (or `--graphics FILE [--shot SID]` for the page entries of a graphics file) finds when two things touch. A thing is an element tagged `data-keepout="name"`, its box padded by `data-keepout-pad` pixels, or a zone of `params.keepout`, a list of `{name, x, y, w, h}` in page pixels (a builder writes the logo's zone there). Boxes come from `getBoundingClientRect` in the browser at each sample, so transforms count; tagged elements are checked against each other (never against one inside them) and against the zones, zones never against each other. Output, one line per pair and stretch, times in seconds into the page: `card-2 x arrow-1, shot s07, 3.25 to 4.00 s, deepest 18x40 px`. Exit 1 when anything collides. An element tagged `data-keepout="logo"` is the logo (the `end_card` template tags its own); with `--manifest FILE`, the manifest's `project.brand.clear_zone` (assembly-manifest 1.8.0) pads the logo's box on every side by that fraction of its drawn height, or by its `data-keepout-pad` when that is larger.

UNTESTED: the sample step of 0.25 s (a collision shorter than a step can be missed, and a stretch ends at its last sampled time), the opacity cutoff of 0.05 (an element whose own opacity times its ancestors' is at or below it counts as off screen) and the 0.5 px floor under which a shared area is not a collision. None was measured against a rendered film.

## Cost and limits

About 5.6 to 7.5 frames per second at 1080x1920 on one machine (one tab), so a 4 s title costs about 15 s: keep graphics short. `--workers` over several tabs is not built. WebGL works on the software GL of headless Chrome (15 frames per second at 640x360); a 2-minute page rendered with flat memory (2026-11-19). WebGL at 1080x1920, pages over 2 minutes and chrome-headless-shell are UNTESTED.
