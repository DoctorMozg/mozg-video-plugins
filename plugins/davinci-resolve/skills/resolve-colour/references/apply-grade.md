# Applying a grade

<!-- toc:start -->

## Contents

- The apply script
- Running it
- Reading the report
- When a run fails
- Not covered

<!-- toc:end -->

Provenance: sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10). "Reel" and "short film" are two real builds of the author (a phone-footage reel and a short film), cited as such.

## The apply script

`apply_grade.py` and how it was checked are in `apply-grade-script.md`; save it in a scratch folder. `PROJECT` names the one project it may change; the sandbox is `SandboxProject`, and another project only when the user names it. In order: the arguments are checked before Resolve is touched (clips are `all`, meaning every clip on every video track, or numbers such as `1,3` for V1 clips and labels such as `V2:1` for the first clip of V2; `--version` is a new name of 1 to 40 letters, digits, spaces and `. - _`; `--drx` stands alone, otherwise at least one of `--lut`, `--slope`, `--offset`, `--power`, `--saturation`, `--stops`; a negative slope or saturation, a power of 0 or less, and `--stops` with `--offset` are refused). The script connects, refuses the free edition, opens the Edit page and reads the CDL of every V1 clip from an EDL export (the export holds V1 only). It refuses `--stops` outside DaVinci Intermediate and a version name already in use. An absolute `.cube` is installed as `/opt/resolve/LUT/claude_looks/<stem>_<digest>.cube` (the same text is left alone, another text under the name is refused); a relative name must be a `.cube` or `.dctl` inside the library. On the Color page it refreshes the LUT list and waits 1 s, refuses a chosen clip, on any video track, with more than one node, and then per clip runs `AddVersion(name, 0)`, a fresh `GetNodeGraph()` (polled up to 6 times), `SetLUT(1, name)`, `ApplyGradeFromDRX(path, 0)` and `SetCDL`, as asked. It reads versions and LUTs of every clip again, returns to the Edit page, reads the CDLs from a second EDL export, and fails with all lines when a chosen clip lacks the version, LUT or CDL asked or any other clip changed. Above V1 there is no CDL read-back: `SetCDL` has no getter and the EDL carries V1 only, so a V2 or V3 clip is judged by its version name and node 1's LUT, and its report lines say `CDL not read back`; measure its stills. A DRX has no expected CDL, so only its version is judged. The project is saved on success only.

## Running it

Each line is its own Bash call. The backup comes first because the script text names write calls (G7). Placing the clips first is `resolve-timeline`. `<plugin>` is the plugin root as `SKILL.md` expands it in Core Process step 1; `grade` is the timeline name. The first run slopes clips 1 and 3 of V1 (`1,3,V2:1` would add the first clip of V2). The second puts a cube and minus 0.3 stop on every clip: `--stops` becomes an offset of `stops x 0.07329248` on all three channels (`Cdl.shifted_by`), kept beside `--slope` and refused beside `--offset`. The third applies a DRX to clip 2 (`drx-grades.md`). Exit status 0 done, 1 with a `failed:` line, 2 usage, 86 dialog watchdog, 124 timeout.

```bash
dvr-doctor status
dvr-backup --label grade
PYTHONPATH="<plugin>/src:/opt/resolve/Developer/Scripting/Modules" timeout 300 python3 -B apply_grade.py grade 1,3 --version warm1 --slope 1.05 1.0 0.95
PYTHONPATH="<plugin>/src:/opt/resolve/Developer/Scripting/Modules" timeout 300 python3 -B apply_grade.py grade all --version look1 --lut /abs/lut/look_di.cube --stops -0.3
PYTHONPATH="<plugin>/src:/opt/resolve/Developer/Scripting/Modules" timeout 300 python3 -B apply_grade.py grade 2 --version drx1 --drx /abs/grades/warm_patched.drx
dvr-doctor status
```

## Reading the report

Per chosen clip the report prints `clip V1:N 'name'` (`V2:N` and so on above V1), then a `before:` and an `after:` line, each reading `version '<name>', LUT '<name>', slope R G B, offset R G B, power R G B, saturation S`. The `before:` line records what the clip held. Its version is still there, untouched, and `item.LoadVersionByName(<that name>, 0)` brings it back (one run loaded `Version 1` again and the frame was the ungraded one; `choose-method.md`, "Versions"); the graph is fetched again afterwards. An empty name in the `before:` line is the unnamed default version: two runs listed only the added name under the local type after the first `AddVersion`, so no unnamed default version was listed there, and loading an unnamed version by name was never tried (UNTESTED), so the way back there is the backup from `dvr-backup`. A run that prints these lines and exits 0 has shown that Resolve stored the version, the LUT name and the CDL values. It has not shown the picture: take the stills (`grab-stills.md`) and measure them (`measure-stills.md`). After a DRX, the `after:` line shows only what the EDL reports; the stills decide. The proof on the delivered render is `resolve-verify`.

## When a run fails

| `failed:` text                                                                                                                                                   | Cause and next step                                                                                                                                                                                                                       |
| ---------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `version 'x' already exists on clip(s) [..]`                                                                                                                     | A version name is never reused. Pick a new one                                                                                                                                                                                            |
| `has N nodes: a script cannot build or edit a node tree`                                                                                                         | The clip holds the user's own node tree. Nothing was changed. The user grades it (`groups-and-limits.md`)                                                                                                                                 |
| `--stops is exposure only in DaVinci WG/Intermediate`                                                                                                            | The timeline is not in that space. Use `--slope`, `--offset` or `--power`, or ask for the colour setup (`colour-management.md`)                                                                                                           |
| `GetNodeGraph answered None 6 times`                                                                                                                             | Resolve was not ready, or a dialog is open. Do not loop: ask the user, then run again (`colour-getnodegraph-none-after-openpage`, UNTESTED)                                                                                               |
| `Resolve refused to add the version`, `... set the LUT`, `... set the CDL`, `... apply the DRX`                                                                  | The call answered `False`. Run `dvr-doctor status` for a dialog; do not retry in a loop. `clips already graded: [..]` names the clips that carry the new version; the others are untouched, and the changes made stay in the open project |
| `read-back differs: ...`                                                                                                                                         | A setter answered `True` and Resolve holds something else (`python-setter-return-values-lie`), or the grade reached an unchosen clip. Never report the grade as applied                                                                   |
| `is not a file inside /opt/resolve/LUT`, `must end in`, `--drx takes the absolute path`, `holds no gallery still`, `the EDL lists N decisions for M clips on V1` | An argument or a setup refusal; nothing was changed. The EDL line means transitions or gaps on V1 shift the events, so the script stops instead of pairing the wrong clips                                                                |

## Not covered

UNTESTED, not measured in the sweep or in a live run:

- What a new version starts from, a copy of the current grade or an empty one. One run added its version after `ResetAllGrades`, so the question did not arise. The `after:` line shows what the new version holds; a LUT or CDL that was not asked for and still shows was carried over.
- Whether these calls need the Color page. One run made them there, the third-party report in `colour-page-bound-calls-return-false` says `AddVersion` and `ApplyGradeFromDRX` answer False on the Edit page, and the reel's and the short film's grade code sets the LUT and the CDL without opening a page and never calls `AddVersion` or `ApplyGradeFromDRX`. The script opens the Color page as the measured way.
- The node-graph, `AddVersion` and `SetLUT` calls on a clip above V1 (the plugin's fake takes them; Resolve was not asked), `SetLUT` and `ApplyGradeFromDRX` on a stale handle (measured for `ResetAllGrades` only), a run without the 1 s pause after `RefreshLUTList`, remote versions, several node stack layers, compound clips, and wheels or curves the user set (the EDL read-back covers CDL values only).
