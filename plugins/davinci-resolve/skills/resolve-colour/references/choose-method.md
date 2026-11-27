# Choosing the method

<!-- toc:start -->

## Contents

- The choice in one table
- CDL
- Copying a grade
- Versions
- Graph handles
- What a graph can be asked
- Not covered

<!-- toc:end -->

Provenance: sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10). "Stub" is `DaVinciResolveScript.pyi` of 21.1.1.10, read 2026-10-19; "stub only" marks a call that the stub declares and no run recorded. "Reel" and "short film" are two real builds of the author (a phone-footage reel and a short film), cited as such; what they say is not a sweep run.

## The choice in one table

| The job                                                                     | Method                                                       | Limit                                                                                           | Read                           |
| --------------------------------------------------------------------------- | ------------------------------------------------------------ | ----------------------------------------------------------------------------------------------- | ------------------------------ |
| An HLG or log source looks flat or clipped on an SDR timeline               | Colour management settings, changed by the user              | They decide how the signal is read and shown (the reel's setup, `colour-management.md`)         | `colour-management.md`         |
| Exposure, warmth, saturation or contrast on chosen clips                    | CDL: `SetCDL` into a new version                             | Exact in pixels; one node; no getter                                                            | `apply-grade.md`               |
| One look on every clip                                                      | A `.cube` through `SetLUT`, plus a CDL for per-clip steps    | The cube lies in the LUT library and is made for the project's space (a mismatch was not tried) | `luts.md`                      |
| A grade the user made, or a slope edited as data                            | A DRX from a gallery still, `ApplyGradeFromDRX`              | Fresh graph handle; judged by pixels; only the slope ids are identified                         | `drx-grades.md`, `drx-edit.md` |
| The same grade on more clips                                                | The same CDL and LUT applied per clip                        | `CopyGrades` may overwrite the target and make no version (third-party report, UNTESTED)        | below                          |
| Clips that are graded together                                              | A colour group (`group_clips.py`); the user builds its nodes | The group calls exist, a group node cannot be built                                             | `groups-and-limits.md`         |
| Nodes, windows, masks, qualifiers, curves, ResolveFX, Magic Mask, Studio AI | The user, in the Color page                                  | No call builds them (`colour-no-node-building`, `colour-magic-mask-false`)                      | `groups-and-limits.md`         |

A job that needs two rows is worked in this order: settings (the user), then the cube, then the CDL. That is the order of the work, not the order Resolve processes the picture in: the reel's graph ran the CDL, then the cube, then the output transform.

## CDL

`item.SetCDL({'NodeIndex': 1, 'Slope': '1.3 1.0 0.7', 'Offset': '0 0 0', 'Power': '1 1 1', 'Saturation': 1.0})`. The three vectors are strings of three numbers (stub), and the call acts on the clip's current version.

- **Slope is exact in pixels.** The slope `1.3 1.0 0.7` turned a white (255, 255, 255) into (255, 255, 178) within the probe's tolerance of 12, and it scaled the mean RGB of an HLG phone clip's frame in an unmanaged sandbox by the three ratios.
- **Offset and power.** The reel used the offset live: one stop is 0.07329248 on all three channels in DaVinci Intermediate (`dvrkit.make_look.DI_C`), except in the toe of the curve (measured in the phone-footage reel build). The sweep measured the slope only. Power and saturation were not measured (stub only), and `apply_grade.py` writes and reads them back like the rest.
- **What the node shows afterwards**: the tools `Primary Balance` and `Saturation, Hue & Lum Mix`.
- **No getter** (`colour-setcdl-no-readback`). A value is read back through the EDL export (`apply-grade.md`), through `ExportLUT` (`luts.md`) or through stills (`measure-stills.md`).
- **Comparison tools**: `graph.SetNodeEnabled(1, False)` removed the tint exactly, and `graph.ResetAllGrades()` returned the frame to its baseline. `SetNodeEnabled(1, True)` answered True, and no frame was taken after it. Use a fresh graph handle, see below.

## Copying a grade

`item.CopyGrades([targets])` copies the current node stack layer grade to the same layer of each target (stub).

- Onto a clip without a grade, it answered True and the target's mean RGB went from (110.0, 103.6, 90.4) to (76.9, 103.6, 117.5): the cool grade of the source.
- Onto a clip that holds a grade, it was never run (UNTESTED). A third-party project reports on 21.1.0.14 that the target's grade is replaced wholesale and no version is made (`colour-copygrades-overwrites-grade`).
- Rule: `CopyGrades` only on a clip without a grade, after the backup, and with a still of the target afterwards. For several clips, apply the same CDL and LUT to each (`apply-grade.md`): every clip then gets a version and a read-back.
- A copy of a whole timeline carries the grades along: `DuplicateTimeline` kept the LUT and CDL (`timeline-duplicate-carries-grade`, `resolve-timeline`).

## Versions

Calls: `AddVersion(name, type)`, `LoadVersionByName(name, type)`, `RenameVersionByName(old, new, type)`, `GetVersionNameList(type)` and `GetCurrentVersion()`, which answers `{'versionName': ..., 'versionType': ...}`. The type is 0 for a local and 1 for a remote version; the stub declares it required, and every sweep call passed it.

- `AddVersion` makes the new version current and leaves the old grade where it was. `LoadVersionByName('Version 1', 0)` gave the ungraded frame back, mean RGB (109.9, 103.5, 89.7), and loading the new version gave the warm frame (142.8, 103.5, 62.7) again.
- **The default version has no fixed name.** In two runs (a clip with a LUT and a CDL; a clip graded and reset before) `Version 1` was the current local version. In two other runs, on fresh clips of a generated file, the local type listed only the added names and the remote type listed `Version 1`. The cause was not isolated: a script reads the list and the current version first and never assumes a name.
- Rename worked for both types. `DeleteVersionByName` removed a version that was not current and answered False for the current one, but `Delete*` is denied (G1): the user deletes versions in the Color page.
- What a new version starts from, a copy of the current grade or an empty one, was not measured (UNTESTED). Loading an unnamed default version by name was not tried either.
- A version name is never reused: `apply_grade.py` refuses a name that exists on a chosen clip.
- `colorUseLocalVersionsAsDefault` is a project setting (stub only, never read or set).

## Graph handles

A graph handle belongs to the version it was fetched under (`colour-graph-handle-per-version`). Fetch `item.GetNodeGraph()` again after `AddVersion` and after `LoadVersionByName`, and right before the graph call.

- In one run, with a handle fetched before `LoadVersionByName`, `ResetAllGrades` answered True and the frame stayed (76.8, 103.5, 116.7); with a fresh handle the same call brought (109.9, 103.5, 89.7). In another run the stale reset left the clip graded, and the `ApplyGradeFromDRX` that followed gave the frame of the grade the DRX holds, so the effect of that call through the stale handle is not known.
- `SetCDL` is a method of the clip, not of the graph. After `AddVersion` it took the CDL in the new version without a graph call.
- `SetLUT` on a stale handle was not measured (UNTESTED); the scripts here always fetch a fresh graph first.
- `GetNodeGraph()` is reported to return None right after `OpenPage('color')`, with Resolve crashes around it (third-party report, `colour-getnodegraph-none-after-openpage`, UNTESTED here). `apply_grade.py` polls six times and then stops with a message; never loop on it without a bound.

## What a graph can be asked

| Call                                                            | Recorded                                                                                                                                                                                                      |
| --------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GetNumNodes()`, `GetNodeLabel(i)`, `GetToolsInNode(i)`         | One node with an empty label. Tools: `Primary Balance`, `Saturation, Hue & Lum Mix` after a CDL; with a LUT also `LUT: <name>`                                                                                |
| `GetLUT(i)`, `SetLUT(i, name)`                                  | `luts.md`                                                                                                                                                                                                     |
| `SetNodeEnabled(i, flag)`                                       | `False` removed the tint exactly; `True` answered True, no frame was taken after it                                                                                                                           |
| `GetNodeCacheMode(i)`, `SetNodeCacheMode(i, mode)`              | -1 auto, 0 off, 1 on, exact read-back. The item-level `SetColorOutputCache` and `SetFusionOutputCache` answered False with `perfRenderCacheMode` at `none` and at `user` (`colour-output-cache-setters-dead`) |
| `ResetAllGrades()`                                              | Back to the baseline on a fresh handle                                                                                                                                                                        |
| `ApplyGradeFromDRX(path, mode)`                                 | `drx-grades.md`, `drx-edit.md`                                                                                                                                                                                |
| `ApplyArriCdlLut()`; `item.ResetAllNodeColors()` is a clip call | Both answered True on a clip that is not ARRI; the effect was not measured                                                                                                                                    |

## Not covered

UNTESTED, not measured in the sweep or in a live run:

- The content a new version starts from, loading an unnamed version by name, and remote versions (`versionType` 1) as a grading target.
- A CDL on a node other than 1, and a clip with several node stack layers (`GetNodeGraph(layerIdx)`; the project key `nodeStackLayers` read `'1'`).
- `SetCDL` on a clip that already holds the user's wheels or curves: the EDL shows the CDL values only.
- Whether any of these calls needs the Color page. One run made them there; the third-party report in `colour-page-bound-calls-return-false` says `AddVersion` and `ApplyGradeFromDRX` answer False on the Edit page (UNTESTED). The scripts open the Color page.

Hand-offs: placing and cutting clips is `resolve-timeline`; proving a delivered file is `resolve-verify`; the render settings are `resolve-render`, the colour tags of the platform file `resolve-deliver`.
