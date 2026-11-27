# Matching a stage to its reference

One round changes the stage, measures it against the reference and lets a judge choose between it and the best stage so far. Read from `animkit/stage_compare.py` and `animkit/stage_judge.py` on 2026-11-22; the figures name their population.

## Contents

- Before the first round
- One round
- What compare measures
- The judge
- Keeping or reverting
- What has not been measured

## Before the first round

- The camera is pinned from the reference (`animkit stage camera`), every set piece faces the shot, and `animkit stage probe` reports no fault.
- The first stage that passes the probe is the best one so far. Keep each round's stage as a new file (`stage-r1.json`, `stage-r2.json`), never as an edit of the best one, so a revert is a file name.

## One round

1. Pick one family to change: camera (lens, height, angle), layout (which objects, where, how big), light (sun side and height, intensity, environment), colour (ground, primitives, set-piece textures), look (the preset, the background).
1. Write the new stage and run `animkit stage check` and `animkit stage probe` on it.
1. `animkit stage compare REF stage-rN.json --at T --out compare/rN.png --json` draws the sheet (reference, scene, onion skin, edges) and prints the metrics. Read the sheet: the numbers say where the frames part, the panels say why.
1. `animkit stage judge sheet REF --a stage-rN.json --b BEST.json --at T --out judge/rN` writes `plate-1.png`, `plate-2.png`, `sheet.json` and `sheet.md`. A and B can also be rendered pictures.
1. Dispatch the Agent tool with `subagent_type` `animation:stage-judge` and the path of `judge/rN/sheet.md` as the whole prompt. Save its reply as `judge/rN/answer.json`.
1. `animkit stage judge record judge/rN --answer judge/rN/answer.json` checks the reply, maps sides back to candidates and prints `sheet SJ-…: winner a|b|tie`, one line per question and the judge's summary. It writes `answer.json` and `verdict.json` beside the sheet.
1. Keep or revert, as below, and note the round: the family, the change, the metrics, the verdict.

Pick T where the reference's moment is: the start for a still reference, the matching second for a frame of a moving shot.

## What compare measures

| Metric           | What it sees                                                   | Moves when                                                 |
| ---------------- | -------------------------------------------------------------- | ---------------------------------------------------------- |
| SSIM per region  | Structure in a 3 x 3 grid (7 x 7 window), and the mean         | an object is missing or moved, the horizon shifts          |
| Palette distance | Earth mover's distance between 6-colour palettes, in CIEDE2000 | hues, values or saturation change (a 10 dE shift is plain) |
| Edge density     | The share of edge pixels per region, scene against reference   | detail, outlines, texture busyness                         |
| Tone             | The distance between grey histograms, and the mean grey        | exposure and contrast                                      |

- The reference is centre-cropped to the stage's aspect before measuring.
- Planted tests (2026-11-22): an identical pair scores perfect; a palette shift moves the palette past 10 dE while SSIM stays above 0.85; a missing object drops its region; a moved horizon drops the middle row.
- The metrics barely see a set piece's yaw: SSIM moved by less than 0.004 over four quarter turns of each of three props. Orientation is picked by eye.
- A stage is not the reference's renderer: SSIM near 0.8 between a good stage and a product render was usual in the bake-off of 2026-11-22. Use the metrics to compare rounds, not as a pass mark.

## The judge

- Each plate shows the reference and two candidates; plate P2 swaps the sides. Six questions: S1 layout, S2 camera, S3 light, S4 colour, S5 look, S6 faults (whatever the reference).
- A pick that follows the side across the two plates counts as a tie and is listed as flipped. The winner is the candidate with more question wins; equal wins are a tie.
- The judge runs on the session's model with Read alone, and the project's instructions stay out of its context.
- Calibration (2026-11-22, session model): 4 planted pairs on a test stage (an object removed, the camera moved, the light turned, the palette shifted) gave recall 4 of 4, 5 of 5 non-tie answers to the good candidate and no flips, at $0.24 for the four. In a bake-off of three meshes of one prop, judged by general-purpose agents briefed with the judge's definition, the three pairs ranked them in one consistent order with no flips. Subtle pairs (a few degrees of lens, a slight hue) are UNTESTED.
- Frame edge and distance (2026-11-22, two planted pairs of one realistic stage, claude-opus-5-5): before S6 named it, the judge tied a frame that cut a book stack in two against one with every prop whole, calling the crop framing; with "a prop cut by the frame's edge" in S6 it picked the whole frame. A camera 35% further back lost S2 both before and after S2 named the objects' size in the frame. A stage whose camera crops a prop now loses S6 even when the reference crops its own, so frame the props whole.
- Two of those three replies were invalid JSON, one brace short. `record` refuses such a reply (`the answer is not JSON: …`), as it refuses a missing plate, question or reason (`the answer is refused: …`); send the refusal back once and record the corrected whole reply.

## Keeping or reverting

- **a wins**: `stage-rN.json` becomes the best.
- **b wins or a tie**: the best stays; the next round starts from it, not from `stage-rN.json`.
- When a round loses on the family it changed but wins elsewhere, the change did not do what was meant; try that family again in another way before moving on.
- Stop after 6 rounds, or after 2 rounds in a row with no win. Then render the best.
- Change the camera first: a camera change moves every other comparison. The order of the other families is a heuristic, UNTESTED.

## What has not been measured

- How many rounds a typical reference needs, and whether 6 is enough: the loop had not run end to end on a real style frame as of 2026-11-22.
- Whether the judge's colour and look answers hold for the realistic and toon looks.
- Whether a GPU render and a software render of one stage ever change a verdict; their frames differ only in a few shadow edges.
