# A logo and a title template from a manifest

<!-- toc:start -->

## Contents

- What the plan holds
- The logo
- The title template

<!-- toc:end -->

`dvr-conform` places the two graphics an assembly manifest can ask for: a `logo` cue (a PNG with alpha at a corner or the centre, with a size and a fade) and a cue with a `template` (a Fusion `.setting` title macro whose text slots are filled from the cue). This page is what the plan and the build do, the numbers behind them and what stays UNTESTED. The hand route for a plain Text+ title is `text-title.md`.

Provenance: sandbox probe of 2026-11-06 in a sandbox project (Resolve Studio 21.1.1.10, Linux), one 640 by 320 PNG, one template with two text slots and one base clip, each result read back from rendered frames. Anything beyond that is marked UNTESTED.

## What the plan holds

| Part                 | Where it goes                                                                                                                  |
| -------------------- | ------------------------------------------------------------------------------------------------------------------------------ |
| `logos` (plan key)   | One entry per logo cue: file, SHA-256, pixel size, track, start and length in frames, position, size, fades in frames          |
| `titles` (plan key)  | One entry per template cue: file, SHA-256, the cue text, the other slot texts, track, start and length in frames               |
| Tracks               | From the track above the last insert up; a graphic that overlaps another takes the next track, a later one reuses a free track |
| Markers and captions | None: a logo or template cue makes neither                                                                                     |

The two keys are written only when the manifest has such cues, so every other plan keeps its bytes. A cue that cannot be shown (the file changed or is missing, the shot was skipped, no frame of the pictures lies under it) is left out with a warning; a template with a field that can run code, one without a macro, one without a text slot or a slot name it does not have blocks the plan (`template_unusable`).

## The logo

1. Import the PNG. Resolve types it `Still` (media-pool-png-type-still).
1. Mark the pool item `SetMarkInOut(0, frames - 1, "video")`, append it with `mediaType` 1, the track and `recordFrame`, then `ClearMarkInOut("all")`. A still ignores `startFrame` and `endFrame` (timeline-still-ignores-in-out).
1. Set `Pan`, `Tilt`, `ZoomX` and `ZoomY` with `SetProperties` and read them back. They count pixels at the size the picture is fitted to the frame (timeline-item-pan-tilt-fitted-pixels): fitted whole under `fit`, covering the frame under `fill`, as it is under `crop`. The gap to the edges is 4.5 percent of the frame height, and the size is the share of the frame's width.
1. Fade with two `AddTransition` calls on the item, a Cross Dissolve at its start (`position` start, `alignment` right) and at its end (end, left), each as long as the plan says (two frames at least).

Measured under `fill` (the default for a manifest with a generated take): a logo planned top right at 15 percent landed within 2 px of the planned corner, and the pixels sampled across the fade rose and fell steadily. UNTESTED: the `crop` fit (the plan warns `logo_fit_unmeasured`), a logo whose picture is taller than the frame, and a manifest whose project has no fit.

## The title template

1. Read the template text and refuse it when any field can run code (`SCRIPT_FIELD` in `dvrkit.graphics`). The guard rule for imported comps does not cover this call, and vendor settings carry script fields (`comps-as-text.md`).
1. Make a carrier timeline per title, with the plan's timeline settings, as long as the title: marks, the playhead at its start, `InsertFusionTitleIntoTimeline("Text+")`, `ClearMarkInOut`, read the duration back.
1. Wrap the template's `Tools` in `Composition { ... }` with a Saver that names the tool the macro's `MainOutput1` comes from (fusion-importfusioncomp-needs-wrapper, fusion-saver-names-inner-tool), write it to a temporary file and `ImportFusionComp` it on the carrier item.
1. Find the macro tool by its name and write each slot by its published id (`Input1`, `Input2`); `dvrkit.fusion.put` reads each back. The first slot takes the cue text and the others take the cue's fields by their label.
1. Append the carrier's media pool item to the cut as a picture alone on the title's track and read back start and duration.

The carriers stay in the project beside the cut, named `<bin> title 1` and on, and are not deleted (`Delete*` is the user's job).

UNTESTED: a template with more than two slots, vendor macro titles (Clean and Simple and the other bundled ones), a title longer than the template's own animation and a title on a project at another size than the one probed.
