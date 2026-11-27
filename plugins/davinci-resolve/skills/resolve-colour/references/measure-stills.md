# Measuring stills

<!-- toc:start -->

## Contents

- The measuring script
- Running it
- The numbers
- Judging a grade
- The prediction check for a LUT
- Not covered

<!-- toc:end -->

Provenance: sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10). "Reel" and "short film" are two real builds of the author (a phone-footage reel and a short film), cited as such.

## The measuring script

Checked offline on 2026-10-19: `ruff check`, `ruff format --check` and `mypy --strict` pass, and the plugin's guard scanner finds nothing; the script never touches Resolve, so it needs no connection and no backup. It needs `numpy`, `Pillow` and `scipy` besides `dvrkit`. It ran on pictures made with `ffmpeg`: on a colour-bars picture and a gradients picture (1080x1920), run through the 17-point cube that `generate_lut` wrote in one sweep run, the prediction was 0.21 and 0.32 levels from the picture of ffmpeg's `lut3d` filter (tetrahedral by default; the script interpolates trilinearly), against 9.23 and 12.51 levels from the unfiltered picture. The same cube written again with blue varying fastest failed at 39.34 and 65.86 levels. A cube with the red channel multiplied by 1.5 came out 0.07 levels from the prediction, because the prediction is clipped to 0 to 255 like the 8-bit still. The error paths ran too: no arguments, `stats` without a file, `compare` with one file, `predict` with two, a relative path, a missing file, an unreadable image, two stills of different sizes, a 1D cube, a cube with too few rows, a `DOMAIN_MAX` of 2 (three spellings), a non-numeric row, a row with `nan`, `inf` or `1e999`, a flat black still and an identity cube (the cube moves nothing, so nothing can be shown), and a graded still that equals the ungraded one (the LUT was not applied: 9.20 levels from the prediction, 0.00 from the ungraded still). It also ran on files that Resolve wrote in the sweep, read from disk: four 1080x1920 stills of one run (ungraded, warm CDL, offline-edited DRX, and SetCDL with the same numbers) and the first frames of two H.264 renders of the run that wrote the cube, decoded with `ffmpeg` (a grey clip, and the same clip through the cube). `compare` of the ungraded and the warm-CDL still read a mean RGB shift of (+0.0, +0.0, -36.0); `compare` of the offline-edited DRX still and the SetCDL still read 0.00 levels, the verdict the sweep recorded; `predict` on the grey frame, the cube and the LUT-graded frame read 1.00 level from the prediction and 13.00 from the ungraded frame. It was not run against a live Resolve.

```python
"""Numbers from rendered stills: the stats of one, the change between two, a cube's prediction."""

from __future__ import annotations

import math
import sys
from collections.abc import Sequence
from pathlib import Path

import numpy as np
from dvrkit.ink import Pixels, load_rgb
from dvrkit.picture_metrics import measure
from numpy.typing import NDArray
from PIL import Image
from scipy.ndimage import map_coordinates

# The look check of the short film used these limits.
# They belong to that film, not to Resolve: move them with the footage.
PREDICT_MAX_LEVELS = 6.0
PREDICT_MAX_SHARE = 0.5
# A cube that moves the ungraded still less than this cannot show whether it was applied.
MIN_MOVE_LEVELS = 2.0
DOMAINS = {"DOMAIN_MIN": [0.0, 0.0, 0.0], "DOMAIN_MAX": [1.0, 1.0, 1.0]}
USAGE = """usage:
  measure_stills.py stats FILE [FILE ...]
  measure_stills.py compare BEFORE AFTER
  measure_stills.py predict BEFORE CUBE AFTER"""


def require_file(path: Path) -> Path:
    if not path.is_absolute():
        raise ValueError(f"{path} is not an absolute path")
    if not path.is_file():
        raise ValueError(f"{path} is not a file")
    return path


def read_still(path: Path) -> Pixels:
    require_file(path)
    try:
        with Image.open(path) as image:
            size = image.size
    except (OSError, Image.DecompressionBombError) as error:
        raise ValueError(f"cannot read the still {path}: {error}") from error
    return load_rgb(path, size)


def channel_means(pixels: Pixels) -> NDArray[np.float64]:
    return np.asarray(pixels.reshape(-1, 3).mean(axis=0), dtype=np.float64)


def mean_difference(first: NDArray[np.float64], second: NDArray[np.float64]) -> float:
    """Mean absolute difference per channel value, in levels of the 0 to 255 scale."""
    return float(np.abs(first - second).mean())


def require_same_size(first: Pixels, second: Pixels) -> None:
    if first.shape != second.shape:
        raise ValueError(
            f"the stills differ in size: {first.shape[1::-1]} and {second.shape[1::-1]}"
        )


def describe(name: str, pixels: Pixels) -> str:
    stats = measure(pixels)
    red, green, blue = channel_means(pixels)
    height, width = pixels.shape[:2]
    return (
        f"{name}: {width}x{height}, mean luma {stats.mean_luma:.1f}, "
        f"clipped {stats.clipped_percent:.2f} %, shadow chroma {stats.shadow_chroma:.1f}, "
        f"specks {stats.specks}, mean RGB ({red:.1f}, {green:.1f}, {blue:.1f}), "
        f"warmth R-B {red - blue:.1f}"
    )


def compare(before: Pixels, after: Pixels) -> str:
    require_same_size(before, after)
    shift = channel_means(after) - channel_means(before)
    first, second = measure(before), measure(after)
    moved = mean_difference(before.astype(np.float64), after.astype(np.float64))
    return (
        f"mean absolute difference {moved:.2f} levels; "
        f"mean luma {first.mean_luma:.1f} -> {second.mean_luma:.1f}; "
        f"mean RGB shift ({shift[0]:+.1f}, {shift[1]:+.1f}, {shift[2]:+.1f}); "
        f"clipped {first.clipped_percent:.2f} -> {second.clipped_percent:.2f} %"
    )


def cube_row(tokens: Sequence[str], where: str) -> list[float]:
    try:
        row = [float(token) for token in tokens]
    except ValueError as error:
        raise ValueError(f"{where}: {error}") from error
    if len(row) != 3:
        raise ValueError(f"{where}: expected three numbers, got {len(row)}")
    # nan and inf parse as floats and would turn every distance into nan, which passes the check.
    if not all(math.isfinite(value) for value in row):
        raise ValueError(f"{where}: {' '.join(tokens)!r} is not three finite numbers")
    return row


def read_cube(path: Path) -> NDArray[np.float64]:
    """A 3D .cube on the domain 0 to 1 as an array indexed [blue][green][red]; red runs fastest."""
    require_file(path)
    try:
        lines = path.read_text(encoding="ascii").splitlines()
    except UnicodeDecodeError as error:
        raise ValueError(f"{path.name} is not ASCII text: {error}") from error
    size = 0
    rows: list[list[float]] = []
    for number, raw in enumerate(lines, start=1):
        tokens = raw.split("#", 1)[0].split()
        where = f"{path.name} line {number}"
        if not tokens or tokens[0] == "TITLE":
            continue
        if not tokens[0][0].isalpha():
            rows.append(cube_row(tokens, where))
        elif tokens[0] == "LUT_3D_SIZE" and len(tokens) == 2 and tokens[1].isdigit():
            size = int(tokens[1])
        elif tokens[0] in DOMAINS and cube_row(tokens[1:], where) == DOMAINS[tokens[0]]:
            continue
        else:
            raise ValueError(f"{where}: cannot use {raw.strip()!r}; only 3D cubes on 0 to 1 work")
    if size < 2 or len(rows) != size**3:
        raise ValueError(f"{path.name} holds {len(rows)} rows for LUT_3D_SIZE {size}")
    return np.asarray(rows, dtype=np.float64).reshape(size, size, size, 3)


def apply_cube(pixels: Pixels, lattice: NDArray[np.float64]) -> NDArray[np.float64]:
    """The picture through the cube with trilinear interpolation, on the 0 to 255 scale."""
    top = lattice.shape[0] - 1
    scaled = pixels.astype(np.float64) / 255.0 * top
    # The lattice is indexed [blue][green][red], so the coordinates are given in that order.
    coordinates = np.stack([scaled[..., 2], scaled[..., 1], scaled[..., 0]]).reshape(3, -1)
    channels = [
        np.asarray(map_coordinates(lattice[..., c], coordinates, order=1, mode="nearest"))
        for c in range(3)
    ]
    # The graded still is 8 bit, so a cube value above 1 or below 0 clips there as well.
    return np.clip(np.stack(channels, axis=-1).reshape(pixels.shape) * 255.0, 0.0, 255.0)


def predict(
    before: Pixels, lattice: NDArray[np.float64], after: Pixels
) -> tuple[float, float, float]:
    """How far the cube moves the ungraded still; the graded one from the prediction and from it."""
    require_same_size(before, after)
    ungraded = before.astype(np.float64)
    predicted = apply_cube(before, lattice)
    graded = after.astype(np.float64)
    return (
        mean_difference(ungraded, predicted),
        mean_difference(predicted, graded),
        mean_difference(ungraded, graded),
    )


def run_predict(before_path: Path, cube_path: Path, after_path: Path) -> str:
    moved, error, plain = predict(
        read_still(before_path), read_cube(cube_path), read_still(after_path)
    )
    if moved < MIN_MOVE_LEVELS:
        raise ValueError(
            f"the cube moves this frame by only {moved:.2f} levels: it cannot show "
            "whether the LUT was applied, so grab a frame with more range"
        )
    line = f"{error:.2f} levels from the cube's prediction, {plain:.2f} from the ungraded still"
    if error > min(PREDICT_MAX_LEVELS, PREDICT_MAX_SHARE * plain):
        raise ValueError(f"{line}: the graded still is not what the cube makes")
    return line


def main(argv: Sequence[str]) -> int:
    command, *args = argv or [""]
    if command == "stats" and args:
        for name in args:
            print(describe(Path(name).name, read_still(Path(name))))
    elif command == "compare" and len(args) == 2:
        first, second = (Path(name) for name in args)
        print(f"{first.name} -> {second.name}: {compare(read_still(first), read_still(second))}")
    elif command == "predict" and len(args) == 3:
        print(run_predict(*(Path(name) for name in args)))
    else:
        print(USAGE, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (ValueError, OSError) as error:
        print(f"failed: {error}", file=sys.stderr)
        sys.exit(1)
```

What it does, in order:

1. `stats FILE...` loads each still as 8-bit RGB (alpha dropped, wider samples refused) and prints its size and the numbers below.
1. `compare BEFORE AFTER` refuses two stills of different sizes, then prints the mean absolute difference, the mean luma before and after, the shift of the mean RGB and the clipped share before and after.
1. `predict BEFORE CUBE AFTER` reads the cube, passes the `BEFORE` still through it, and prints how far the `AFTER` still is from that prediction and from the ungraded still. It fails in two cases. First, when the cube itself moves the `BEFORE` still by less than 2 levels (a flat frame, or a cube that is close to identity): such a pair could not show whether the LUT was applied, so a frame with more range is needed. Second, when the `AFTER` still is further from the prediction than `min(6, 0.5 x the distance from the ungraded still)` levels: a graded still equal to the ungraded one (the LUT was not applied) fails here, with a distance of 0.00 from the ungraded still. A cube row that is not three finite numbers is refused, and the prediction is clipped to 0 to 255 like the 8-bit stills.

## Running it

```bash
PYTHONPATH="<plugin>/src" python3 -B measure_stills.py stats /abs/scratch/stills/before_0045.png /abs/scratch/stills/before_0135.png
PYTHONPATH="<plugin>/src" python3 -B measure_stills.py compare /abs/scratch/stills/before_0045.png /abs/scratch/stills/after_0045.png
PYTHONPATH="<plugin>/src" python3 -B measure_stills.py predict /abs/scratch/stills/before_0045.png /abs/lut/look.cube /abs/scratch/stills/after_0045.png
```

`<plugin>` is the plugin root as `SKILL.md` expands it in Core Process step 1. Run it with `python3 -B`, not `-I`: the isolated mode ignores `PYTHONPATH`, and `dvrkit` is not found. All paths are absolute. Exit status 0 done, 1 with a `failed:` line, 2 usage.

## The numbers

| Number        | Meaning                                                                                                                                            |
| ------------- | -------------------------------------------------------------------------------------------------------------------------------------------------- |
| mean luma     | Rec. 709 weights on the encoded values of the file, 0 to 255                                                                                       |
| clipped       | Share of pixels with a channel at 250 or more. The share to watch on an HLG source: the reel gave about 19 percent without its DRT                 |
| shadow chroma | The spread between the strongest and the weakest channel, averaged over the darkest quarter of the pixels; near 0 for neutral shadows              |
| specks        | Pixels more than 90 levels brighter than the median of their 5x5 neighbourhood while that neighbourhood is under 60 (noise, black mapped to white) |
| mean RGB      | The mean of each channel                                                                                                                           |
| warmth R-B    | Mean red minus mean blue; positive is warm, negative is cool                                                                                       |
| moved         | Mean absolute difference per channel value between two stills of the same frame, in levels                                                         |

## Judging a grade

- **The same frame, twice.** Frames repeat: six frames of one run (the ungraded take, the take with the node switched off, after `ResetAllGrades`, before the LUT, before the version was added, and the first version loaded again) all read the mean RGB (109.9, 103.5, 89.7). A change of more than a level or two between a before and an after of one frame is a change of the picture.
- **Direction first.** A warmer grade must raise warmth R-B, a brighter one the mean luma, a lower clipped share is what a tone-mapping fix does. One run measured: the CDL slope `1.3 1.0 0.7` moved warmth from 20.2 to 80.1 (mean RGB shift +32.9, 0.0, -27.0); the library cube `Film Looks/Rec709 Kodak 2383 D55.cube` moved the mean RGB to (111.2, 98.5, 76.0), warmth 35.2. The probe counted a tint as visible from 8 levels of warmth.
- **No change means not applied.** A difference near 0 after a setter that answered `True` is the signature of the silent failures: a stale graph handle (`ResetAllGrades` answered `True` and changed nothing), the wrong timeline, a LUT name Resolve did not find. Read the state back (`apply-grade.md`) before grading again.
- **A grade for one clip is measured on that clip, and the others are measured too.** A look that leaked onto the other clips is a failure of the run (`apply_grade.py` checks the CDL and LUT of every clip; the stills confirm it).
- **Limits of a look check.** The reel's check on its final stills passed luma 40 to 150, clipped at most 0.5 percent, a shadow cast (the `shadow chroma` here) of at most 5 levels and at most 150 specks; its real run read luma 66 to 112, clipping 0 to 0.06 percent and a shadow cast of 0.6 to 3.6. These sit between what that footage read graded and ungraded. They are starting points for gym footage shot on a phone, not rules: set the limits from the ungraded take of the footage at hand.

## The prediction check for a LUT

`SetLUT` followed by `GetLUT` proves that Resolve stored a name. It does not prove that the file was read as the author meant, or that the picture follows it. For a cube the script can say what the picture must be: it passes the ungraded still through the cube and compares the result with the graded still. The short film's finish check did the same on its real cut, with the same limits (6 levels, and half the distance from the ungraded take): the graded cut was 1.16 levels from the formula's picture and 5.13 from the ungraded take.

The check is valid only when:

- the project is unmanaged (`davinciYRGB`) and the cube is display-referred, so the cube takes the values the still shows; in a colour-managed timeline the cube sees DaVinci Intermediate values and the still holds values after the output transform, so the prediction cannot hold (reasoning from the reel's setup; not measured);
- the cube is the only grade on the clip: a CDL in the same node moves the picture too (the reel's graph ran the CDL before the LUT), and so do a vignette, grain and titles;
- the cube is a 3D `.cube` on the domain 0 to 1, red varying fastest, and the two stills are the same frame of the same timeline.

A graded still that misses the prediction with all three true points at a LUT that was not applied, the wrong file, or a stale handle. Resolve's own interpolation of a LUT was not established; the one point measured agrees with the formula: grey (128, 128, 128) rendered through the 17-point cube of the sweep came out (146, 127, 108) where the formula gives (147, 128, 109), on an H.264 render.

## Not covered

UNTESTED, not measured in the sweep or in a live run:

- Stills of Resolve through `predict`: the check ran on `ffmpeg` pictures only.
- 1D cubes, `.3dl`, `.dctl` and cubes with another domain: the script refuses the ones it cannot read.
- Stills with samples wider than 8 bits and HDR stills.
- A prediction for a grade made of a CDL alone. The sweep measured the slope part on the mean RGB; no script for it was written.

Hand-offs: how a still is taken is `grab-stills.md`; the proof of a delivered file is `resolve-verify`.
