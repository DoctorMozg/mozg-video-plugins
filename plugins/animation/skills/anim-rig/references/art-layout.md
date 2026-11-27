# Art layout for `animkit import`

How to lay out a character so that one import gives a working rig. The import writes a new scene with no tracks; parts keep the page's coordinates, so a part placed at its own pivot sits where it was drawn. That is why `position` equals `pivot` on every imported part: move both together, or the art shifts.

## SVG (drawn here, or in Inkscape or Illustrator)

- Each group with an `id` or an Inkscape label is a part. Its id becomes the part id: lower case, letters, digits, `_` and `-`, at most 64 characters, starting with a letter.
- Nested groups are child parts. Shapes loose at the top level become one part called `base`.
- A group named `NAME_swaps` holds the drawings of part `NAME`. Each child group is one drawing, named `A`, `open` or `NAME_A` (the prefix is dropped).
- A shape whose id or label is `pivot`, or ends in `-pivot`, `_pivot` or ` pivot`, sets its part's pivot at its centre and is not drawn. `data-pivot="x,y"` on the group does the same.
- `<defs>` (gradients, clips) are kept once, on the first part.
- Refused: a group with a `transform` (apply it to the shapes first), a `viewBox` that does not start at 0,0, a page with neither a `viewBox` nor a width and height in units.

```xml
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 240">
  <g id="body" data-pivot="160,200">
    <rect x="130" y="120" width="60" height="80" fill="#4f5d75"/>
    <g id="head">
      <circle cx="160" cy="95" r="30" fill="#f4efe6"/>
      <circle id="head-pivot" cx="160" cy="120" r="2"/>
      <g id="mouth_swaps">
        <g id="A"><path d="M150,105 L170,105" stroke="#2d3142"/></g>
        <g id="D"><ellipse cx="160" cy="106" rx="8" ry="6" fill="#2d3142"/></g>
      </g>
    </g>
  </g>
</svg>
```

It imports as `body`, `head` and `mouth`, and `animkit rig check` lists `mouth` for lacking B, C, E and F: the example draws two mouths to stay short, and a real rig draws all six.

## PSD (Photoshop, Krita, Affinity)

- Each group is a part, and nested groups are its children. A pixel layer at the top level is a part of its own.
- A leading `+`, which Character Animator uses for independent groups, is dropped from the name.
- A group named `NAME_swaps` holds the drawings of `NAME`, one layer or group each.
- A layer named `pivot` inside a group sets that part's pivot at the centre of its pixels.
- Hidden layers are skipped. Text, shape and smart-object layers have no pixels until rasterized.
- Pixels at least half opaque (alpha 128 and up) count as the part; softer edges are cut, so paint edges hard. vtracer traces them to flat-colour paths, which gives a cel look; gradients become bands.

## PNG (a file, or a folder of files)

- One file is one part. A folder gives one part per file, named after the file with a leading number (`01_`, `02-`) dropped, painted in file-name order.
- A sub-folder `NAME_swaps/` gives part `NAME` one drawing per file.
- Every file must be the same page size, with each part painted where it sits on that page.
- Files carry no hierarchy: name each joint with `--parent CHILD=PARENT`. A name that is no part is refused with the list of the parts.

## Pivots without a marker

A child with no marker pivots at the centre of the pixels it shares with its parent, counting only the band within 40 px of the child's art outside the parent, so draw each joint overlapping (the top of the arm over the shoulder) and a sheet that reaches deeper still pivots at the joint. With no overlap the pivot falls on the centre of the part's own art, which is right for a head on a neck only by luck: add a marker. `animkit rig check` lists a pivot that falls outside its part's art (2 px of slack).

## Art from an image model

An image model draws a flat picture, not layers. Keyed part sheets turn one into a rig (`fal-assets` makes the pictures; the guard prices each call):

1. The master: the character on a flat key colour, `#00FF00` unless the character is green, flat colours, a thick outline, limbs held clear of the body, no shading. Square 1K on `google/nano-banana-2.1`.
1. One edit per part, with the master as the image: "keep only the X exactly as drawn, same position, size and colours; repaint everything else as solid flat pure green #00FF00; extend X at the joint about 40 pixels into where its parent was". The extension is the overlap the pivot rule needs. Every sheet must come back the size of the master.
1. Or cut the sheets from the master with no paid edit, when its outline is dark and closed: `animkit cut SPEC --out SHEETS`. The JSON spec names the `master`, the `root` part that keeps whatever no other part claims, each part's `seeds` (points on its flat fills), and `paint_order`. A part grows `overlap_px` (6) over the shared outline. `split` cuts an arm at an elbow line into a forearm with a stub round `pivot_fore` (its `upper_stub_r` keeps the upper sleeve round the pin, so a bent elbow opens no notch), and `cap_r` leaves a disc of the part on the root under its `pivot`, so a turned limb opens no hole. `add_box` hands dark fills that read as ink (hair) to a part, `cuts` close an open stroke, `ink_luma` (110) lowers for dark clothes, `pad_x` widens the page so a raised arm stays on it, and `keep_largest` keeps only each part's largest region, dropping stray specks of ink from every sheet. A seed on ink stops the cut with the seed named. On two characters of one cutout series (2026-11-25) the sheets matched a hand-tuned script's pixel for pixel.
1. Name the sheets in paint order (`01_tail.png`, `02_body.png`, ...) in one folder and import: `animkit import SHEETS --key '#00ff00' --palette '#fa741f,#f9e3c2,...' --parent head=body ...`. The key clears colours within 60 levels of it and a one-pixel rim, and takes its tint out of the outline; a sheet whose border (the ground) drifted off the key widens that tolerance to cover the measured ground and its noise, and one whose ground is over 100 levels from the key stops the import with the measured colour, so pass that colour as `--key` or redraw the sheet. The palette gives each pixel the colour it looks nearest to (CIELAB distance, so pinkish shading goes to the paper, not to a red), then traces each colour on its own at twice the size, the largest as the whole silhouette and the rest on top. On one ink drawing with cross-hatching (1536x2752, three colours, 2026-11-19) the take kept 93% of the drawn edges against 64% with a single colour trace, stray red fell from 8,689 pixels to 235, and the import took 42 s.
1. Tuck each child behind its parent (`z: -1`): the joint ends drawn in front read as a collar across the chest.
1. Split a one-piece arm at the elbow into `arm_*` and `forearm_*` when the shot raises a hand: on one 60 s cutout film (2026-11-18) the split took a judge's majors from 8 to 2. A forearm that must cross the chest takes `draw_in` set to the torso and `z: 1`.
1. Replace a bad off-hand limb with its mirror: `--mirror leg_l=leg_r` draws `leg_l` as `leg_r` flipped about the middle of its parent's art, pivot included. The off-hand limbs are the weak spot of part sheets: on four front-view characters of one 60 s cutout film (2026-11-18), the left leg came back as a whole suit, a whole body or 160 px off on three, and one arm sheet carried a ghost outline of the head; `leg_r` mirrored about the art's middle matched the master at IoU 0.99. It suits a symmetric front view only.

Measured on one fox, six calls, $0.25, on 2026-11-18: parts stayed in place, pivots fell on the neck, shoulders and hip with no marker, and `rig check` found nothing. Without `--palette` the traced parts keep 49 to 227 colours where the drawing has about six; with six colours read off the sheets, each part keeps 5 or 6, has 3.5 times fewer paths, the same pivots, and passes `rig check --palette` (with the single colour trace of 0.28.0; the fox was not imported again). Six more characters, three styles (a flat vector robot, an ink-style cat, a paper-cutout dinosaur) in front and side view, one seed each, 30 calls, $1.20, 2026-11-19: all 24 sheets came back the master's size and 22 sat on the master's pixels; 2 limb sheets did not (a front leg drawn as one distorted limb, a front arm with a torso fragment), 2 side sheets kept the wrong parts (a tail sheet that held a leg), a master with a ground about 40 levels off #00ff00 left speckle after the key, and pivots landed inside the torso on 4 of 6 front joints. `rig check` found nothing wrong with the sheets themselves. Look at every sheet before import and redraw any that fail; other models and poses are UNTESTED. Cutting a flat picture into layers by hand in an editor and importing the PSD remains the route for art with no model behind it.
