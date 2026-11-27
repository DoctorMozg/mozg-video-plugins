# Colour continuity at cuts

<!-- toc:start -->

## Contents

- Two readings, two moments
- Skin across cuts, before the conform
- The cut rows of a render
- Applying a proposed CDL
- The grain pass

<!-- toc:end -->

Provenance: both readings are committed in the plugin (`src/dvrkit/cut_skin.py`, `cut_frames.py`, `cut_colour.py`, `cdl_propose.py`) and were checked on synthetic pictures and the plugin's fakes. The cut rows of a render and the CDL proposal were then read on one film's masters rendered by Resolve (2026-11-05): a clean master, one with two known casts, and one with a proposal applied; their limits are measured there, UNTESTED beyond that film. The face detector (YuNet 2023mar through OpenCV) ran once on a CC0 photo of two people: both faces found, and a hue shift of -20 made with ffmpeg read as a skin turn of about -28 degrees. `dvr-manifest skin` then ran on the 46 bound takes of one generated film (2026-11-05): its three skin limits below are measured there, UNTESTED beyond that film; the other limits on this page are starting values, UNTESTED on real takes.

## Two readings, two moments

| When                         | Command                                | Reads                                                     | Gives                                                            |
| ---------------------------- | -------------------------------------- | --------------------------------------------------------- | ---------------------------------------------------------------- |
| After bind, before the cut   | `dvr-manifest skin BOUND [--out FILE]` | The bound takes, at each shot's window                    | One row per joint: skin hue and chroma of each face              |
| After the render of a master | `dvr-render run TIMELINE --plan PLAN`  | The master at the plan's cuts, and the takes it came from | Warnings: slips, black, held frames, colour jumps, CDL proposals |

Both are report only: nothing is changed, and no row fails a run. The joints are the same in both: each cut between two V1 shots of one scene, and each `continuity_from` joint of the manifest. Inserts are not joints of their own; in a render they cover what is under them.

## Skin across cuts, before the conform

`dvr-manifest skin` reads a bound manifest that passes its checks. For each joint it reads 5 frames spread over the last 0.5 s of the first shot's window and the first 0.5 s of the next, in the take each shot plays (a `take_from` shot is read in its source take), at 1280 px on the long side. Faces come from YuNet; the weights are fetched into the per-user cache on first use (`dvr-doctor weights`). The skin of a face is the median Lab a\* and b\* of the band between the eyes and the mouth corners, averaged over the frames that show the most common number of faces.

```bash
dvr-manifest skin /abs/film/bound.json --out /abs/film/skin_rows.json
```

```text
cut s1 to s2: face 1 hue 43.5 to 43.5 (-0.0°), chroma 23.8 to 23.8; face 2 hue 45.9 to 45.9 (+0.0°), chroma 21.7 to 21.7: ok
cut s2 to s3: face 1 hue 43.5 to 15.7 (-27.7°), chroma 23.8 to 23.6; face 2 hue 45.9 to 17.5 (-28.4°), chroma 21.7 to 21.2: skin hue turns over 8°
2 joint(s): 1 turn, 0 chroma, 0 cannot tell
```

Faces are paired left to right. A turn of the hue angle over 8 degrees is a `turn`, judged only where both sides have a chroma of 8 or more and the face is at least 50 px wide on both. A skin that crosses chroma 8 is a `chroma` change at any width, with its hue not judged: the hue of a nearly grey skin is noise. On that film every steady skin turned 7.4 degrees or less at chroma 10 or more, the four real changes were all skin going grey or colouring up (chroma 24 to 5, 20 to 2, 0 to 22, 0 to 12), and five false turns came on faces 49 px wide or less. `cannot tell` names why: no face on a side, another count of faces on each side, a face under 50 px wide without a chroma change, a shot without a bound take, or a take that cannot be probed or read. On that film 37 of 45 joints could not tell, most of them for want of a face or for a small one, so a quiet row is no proof of matching skin. A `turn` is a question for the takes, not for the grade: a regenerated take, or a CDL after the conform, are both answers. `--out` writes the rows as JSON to a new file (an existing one is never replaced: exit 1, the rows still printed). Exit 2 means it could not run: a manifest that fails its checks, numpy or opencv-contrib-python missing.

## The cut rows of a render

With `--plan`, `dvr-render run` reads the master at the plan's cuts after the render. The codes, levels and limits are in `resolve-render`'s `references/dvr-render.md` ('The cut checks'). What each asks of this skill:

| Code                                                        | What to do                                                                                                                                                |
| ----------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `cut_off_by_frames`, `cut_black`, `cut_frozen`              | Not a grade: the timeline differs from the plan. `resolve-timeline` fixes the source range, the gap or the hold                                           |
| `cut_colour_changed`                                        | Only with `--no-grade`: a grade or a transform reached a timeline that should carry none. Read the clip's nodes                                           |
| `cut_colour_jump`                                           | The grade changes across the joint, against each side's own take. Read the named clips' nodes; a `cut_colour_cdl` row of the same scene may be the answer |
| `cut_colour_cdl`                                            | A slope for node 1 of the named V1 clip, toward the scene's key shot, else its longest shot (next section)                                                |
| `cut_colour_no_cdl`                                         | No slope fits: the shots differ by what they show, a channel is too dark, or the shot they are matched to is covered. The user grades it                  |
| `cut_not_judged`, `cut_colour_not_judged`, `cuts_unchecked` | Nothing was judged there. Quote the reason; never report the joint as fine                                                                                |

The scene's key shot leads: the shot the manifest marks `key` (opening, turn or ending), which the conform plan carries to each segment and insert; of several key shots the longest leads. A scene without one leads with its longest shot, because a longer shot is seen longer, and so does every plan written before keys; of shots as long, the first leads. The row names the role: `the key shot (turn) of scene sc1`, or `the longest shot of scene sc1`. The key-shot rule ran on the plugin's tests only, UNTESTED on a film. A shot whose colour runs on with it gets no proposal: ΔE2000 5 or less between the means of the two shots and their median luma 5 code values or less apart, 12 frames each. Nor does a shot whose slope comes out within 2 % of 1 in every channel: the proposal itself misses an exact undo by about 1 %, so a smaller slope is noise. Unlike `cut_colour_jump`, which reads each side against its own take, the proposal compares what the two shots show, so two takes made in different light get one even where no grade changed.

## Applying a proposed CDL

The row names the clip as a number on V1 (shots only, gaps not counted) and gives three slopes:

```text
[warn] cut_colour_cdl: shot s02 (V1 clip 2): SetCDL slope 0.8334 1.0000 1.1765 on node 1 brings it toward s01, the longest shot of scene sc1 (ΔE2000 10.2 and luma P50 111 to 107); measured on one film, UNTESTED beyond it
```

1. Back up, then read the clip's nodes with `check_colour_setup.py` (Core Process steps 1 and 2). A clip with more than one node is the user's.
1. Read the CDL the clip holds now from an EDL export (`resolve-interchange`; `apply_grade.py` prints the same read-back as its `before:` line). A slope other than 1 1 1 is multiplied, channel by channel, with the proposed one: the proposal is measured on the picture the clip already makes. On one film (2026-11-05) a clip holding 1.25 1.0 0.8 was proposed 0.7616 0.9303 1.1519, within 1.1 % of the exact undo; the product 0.9520 0.9303 0.9215, applied once, took it from ΔE2000 6.9 to 0.6 off the scene's longest shot, and its next proposal was within 2 % of 1, so none was printed. An offset, a power or a cube on the clip leaves the product UNTESTED.
1. Apply it into a new version: `apply_grade.py grade 2 --version match1 --slope 0.8334 1.0 1.1765` (`apply-grade.md`).
1. Render a new master and run `dvr-render run --plan` again; the `cut_colour_cdl` row of that shot should be gone (one application was enough on the film above), and the stills of `measure_stills.py compare` should move the way the slope says. A `cut_colour_jump` row at the clip may stay or appear: the clip's grade now differs from its neighbours' on purpose.

A slope undoes a gain exactly where node 1 works on display-referred code values: an unmanaged Rec.709 timeline with nothing before the CDL. On a DaVinci Intermediate timeline, or after a cube, a slope is not a gain on the picture, and the result has to be read from the stills (UNTESTED).

## The grain pass

One grain over the whole timeline makes takes from different generators share one texture. No call adds a node or a ResolveFX (`colour-no-node-building`), so the user adds it, last, after every clip grade:

1. In the Color page, the user switches the node editor from Clip to Timeline, adds one serial node and drops ResolveFX Film Grain on it, at a preset the user picks.
1. The script can neither read it back nor apply it there: `Timeline.GetNodeGraph()` read 0 nodes on the Edit and Color pages, and `ApplyGradeFromDRX` on it answered True and graded nothing in the render (`colour-timeline-graph-drx-does-nothing`, 2026-11-05; a timeline graph a person has already graded was not tried). The scripted route is per clip: a DRX grabbed from one clip that holds only the grain node, applied to each clip's own graph in a new version (`drx-grades.md`). A DRX on a clip's graph graded the render in the same check; no grain DRX has been made, so the route is UNTESTED.
1. Stills before and after the grain show it; `measure_stills.py compare` shows the mean barely moving and the noise rising.

Run the cut checks on a master rendered before the grain pass: grain changes every frame, so a held frame no longer reads as held, and with `--no-grade` every side reads as changed (reasoning, UNTESTED).
