# LUTs and look cubes

<!-- toc:start -->

## Contents

- The library
- A cube is data in a space
- Writing a look
- Installing and setting a cube
- The look of a series
- A hand-registered server's LUT tools
- DCTL
- Exporting a grade as a cube
- Not covered

<!-- toc:end -->

Provenance: sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10). "Stub" is `DaVinciResolveScript.pyi` of 21.1.1.10, read 2026-10-19. "Reel" and "short film" are two real builds of the author (a phone-footage reel and a short film), cited as such; what they say is not a sweep run. `<plugin>` is the plugin root as `SKILL.md` expands it in Core Process step 1.

## The library

`SetLUT` and `GetLUT` are methods of the node graph (`item.GetNodeGraph()`), `RefreshLUTList()` belongs to the project. A LUT must lie inside Resolve's library, `/opt/resolve/LUT` on this install, and is named relative to it (`colour-lut-must-be-in-library`). The folder is user-writable (mode 775, listing of 2026-10-19). It holds the vendor folders (`ACES`, `Arri`, `Blackmagic Design`, `Film Looks`, `HDR Hybrid Log-Gamma` and more), `.ilut`, `.olut` and `.xml` files, and the user's own folders, `cap-mcp` among them. `claude_looks` did not exist yet; `apply_grade.py` creates it for its cubes.

What one run measured: `RefreshLUTList()` answered True, a pause of 1 s followed, `SetLUT(1, 'Film Looks/Rec709 Kodak 2383 D55.cube')` answered True and `GetLUT(1)` returned the same name. The frame moved from mean RGB (109.9, 103.5, 89.7) to (111.2, 98.5, 76.0). `SetLUT(1, '')` answered True and `GetLUT(1)` then returned an empty string. A run without the 1 s pause was never tried.

The vendor README says a path "can be an absolute path, or a relative path (based off custom LUT paths or the master LUT path)". The sweep contradicts it for the one absolute path tried, a file outside the library: False. An absolute spelling of a path inside the library was not tried (UNTESTED); the scripts here pass the relative name only.

## A cube is data in a space

A `.cube` names no space. A cube made for DaVinci Wide Gamut / Intermediate (`dvr-make-look`, the reel's look) belongs in a project whose timeline works in that space; a display-referred cube (`dvr-make-look --display`, or the short film's 33-point `storybook` cube) belongs in an unmanaged project, where the cube meets Rec.709 pictures as they are shown. An Intermediate cube put into such a project reads the picture's codes as Intermediate ones, so its look comes out wrong, and the series look of a project without colour management needs the display cube. `SetLUT` takes a name and the file carries no space tag, so no call can check the match; what the other kind of project makes of the same file was not measured (UNTESTED). Put the space into the file name (`warm_di.cube`) and read the project settings first (`colour-management.md`).

## Writing a look

`dvr-make-look OUT.cube` writes a parametric look as a 3D cube for DaVinci Wide Gamut / Intermediate, or with `--display` for Rec.709 display codes. The display cube decodes the picture by gamma 2.4 (Resolve's name for the Rec.709 display curve; the series' own pictures are not known to follow it exactly, UNTESTED), applies the same look as in Intermediate and encodes again, so the same options mean the same look in both. It needs no Resolve and no backup, never overwrites, and exits 0 when the file was written and 2 when nothing was.

```bash
dvr-make-look /abs/scratch/warm_di.cube --warmth 0.05 --contrast 1.1
dvr-make-look /abs/scratch/warm_display.cube --warmth 0.05 --contrast 1.1 --display
```

Options, all defaulting to the value that changes nothing: `--display` (a flag, off by default), `--title`, `--size` (2 to 256 points per side, default 33), `--contrast` (0.5 to 2), `--shadow-extra` (0 to 0.6), `--saturation` (0 to 1.5), `--warmth` (-0.2 to 0.2, red up and blue down in linear light), `--shadow-desat` (0 to 1), `--shadow-cool` (0 to 0.05) and the roll-off trio `--shoulder-knee`, `--shoulder-ceiling`, `--shoulder-hold`. `dvr-make-look --help` lists the ranges. The time limit is 900 s (`DVR_MAKE_LOOK_TIMEOUT`); a 256-point cube is the slow case.

Run on 2026-10-19 in a scratch folder, not against Resolve: the line above wrote a 33-point cube (4 header lines and 35,937 rows, exit 0); the same path again exited 2 with "already exists and was not touched"; `--contrast 9` exited 2 with "contrast must be within 0.5..2". On 2026-11-06 the same way, `--display --contrast 1.2 --warmth 0.05` wrote a 33-point cube of the same layout (exit 0); no Resolve was involved, so how the cube looks on a series picture is UNTESTED.

## Installing and setting a cube

`apply_grade.py --lut /abs/warm_di.cube` (`apply-grade.md`) does the whole sequence: the cube is copied to `/opt/resolve/LUT/claude_looks/<stem>_<digest>.cube` by `dvrkit.lut_library.LutLibrary` (the digest is of the text; the same text is left alone and a different text under the same name is refused), then `RefreshLUTList()`, a pause of 1 s, `SetLUT(1, name)` per chosen clip in its new version, and `GetLUT(1)` read back. By hand, the same steps: copy without overwriting into an own folder of the library, refresh, pause, `SetLUT`, `GetLUT`.

The cube is proven by a still and `measure_stills.py predict` (`measure-stills.md`), not by `GetLUT`: the name read back shows that Resolve stored a name, not that the picture follows the file.

## The look of a series

A series has one look, made once and kept beside its bible: `dvr-make-look` writes the cube into the series' `library/look/` (a new name per version, it never overwrites), and `dramakit series look add FILE --kind lut` records it in the bible with its sha256. Every episode's manifest then carries the same file and hash in `project.series.look`, and the conform puts it on the pictures with the sequence above, from `dvrkit.conform_build`: copied into `claude_looks/` under the file's stem made safe and its digest, `RefreshLUTList()`, a pause of 1 s on the Color page, `SetLUT(1, name)` on every picture and insert, `GetLUT(1)` read back, then back to the page it was on. Intro and outro are finished clips and keep their own grade. The plan refuses a cube whose bytes no longer match the record (`look_changed`), so a changed look is a new `look add`, not an edit in place. A DRX look is recorded but not applied by the conform (`look_not_applied`); apply it by hand with `apply_grade.py --drx` (`apply-grade.md`, `drx-grades.md`). The sequence is the measured one of this page; its run through the conform is offline-tested only (UNTESTED on Resolve), and a rendered frame proves it, not `GetLUT`. `dvr-verify --look-reference` compares a finished episode with an earlier one (`resolve-deliver`).

## A hand-registered server's LUT tools

The plugin writes cubes with `dvr-make-look` and ships no MCP server. This section is for the case where the user registered the vendor's Resolve MCP server by hand and names `generate_lut` or `update_dctl`. Both write into `~/.local/share/DaVinciResolve/LUT/MCP/`, where `SetLUT` finds nothing (`colour-mcp-lut-tools-wrong-folder`). In one sweep run:

- `generate_lut` wrote a 17-point cube of 4,913 rows. Every point matched the requested transform (largest deviation 1.1e-16 for red varying fastest; 1.0 if blue varied first). `update_dctl` wrote the 240 bytes it was given, byte for byte, and its compile check passed. `list_luts` listed the cube as `MCP/cap_warm.cube` and `list_dctls` the DCTL as `MCP/cap_gain.dctl`, so a listing by the tools does not mean that `SetLUT` can use the file.
- `SetLUT(1, 'MCP/cap_warm.cube')` and `SetLUT` with the absolute path both answered False after `RefreshLUTList()`. The same held for the `.dctl`, and `GetLUT(1)` read back an empty string after both. That folder did not exist when Resolve started; whether a restart changes this was not tried.
- After the files were copied into `/opt/resolve/LUT/cap-mcp/`, `RefreshLUTList()` and `SetLUT(1, 'cap-mcp/cap_warm.cube')` answered True and `GetLUT(1)` returned the name. An H.264 render of a grey clip came out (146, 127, 108) through the cube where the formula gives (147, 128, 109), and (152, 126, 101) through the DCTL where it gives (154, 128, 102).

Rules:

- A file made by either tool is copied into `/opt/resolve/LUT/<own folder>/` first, like any cube (above). Prefer `dvr-make-look`: it evaluates no Python text, needs no server and writes the cube to any path.
- `generate_lut` evaluates its `transform` argument as Python on the server, so the guard asks (G9) and the text is shown to the user before the call (`python-generate-lut-runs-python`, ledger status UNTESTED).
- `update_dctl` writes or overwrites a file in that folder after compiling it, and the guard asks (G9). A new file name every call (`python-update-dctl-overwrites`, ledger status UNTESTED).
- `delete_lut` and `delete_dctl` are denied (G13). The user removes files from the library and from that folder.

## DCTL

A `.dctl` inside the library is set with `SetLUT` like a cube, and the render matched its transform (the run above). `ValidateDCTL` checks only that a main transform exists (`colour-validate-dctl-shallow`): it answered None for a valid source, for an undefined identifier and for a missing semicolon alike, and "DCTL Error: cannot find main DCTL function." for an empty string and for plain prose. Judge a DCTL by a rendered frame, never by that answer. A DCTL is code that Resolve compiles: install none that the user has not seen.

## Exporting a grade as a cube

`item.ExportLUT(resolve.EXPORT_LUT_33PTCUBE, '/abs/new/path.cube')` wrote a 33-point cube of 35,937 rows for a clip whose CDL was the slope `0.7 1.0 1.3`; the row of mid grey (0.5, 0.5, 0.5) read 0.349996 0.499992 0.649989 (on the Color page). The node's grade comes out as numbers, so this reads a CDL back without a still. The row sits at index `16 + 33 * (16 + 33 * 16)` of the table, red varying fastest. The types are `EXPORT_LUT_17PTCUBE`, `EXPORT_LUT_33PTCUBE`, `EXPORT_LUT_65PTCUBE` and `EXPORT_LUT_PANASONICVLUT` (stub). The target path must not exist, and the call counts as a write for the guard.

## Not covered

UNTESTED, not measured in the sweep or in a live run:

- The library's HLG cubes (`HDR Hybrid Log-Gamma/HLG to Gamma 2.4.cube` and the siblings for 1.0, 2.2 and 2.6): never applied.
- The `.ilut`, `.olut` and `.xml` files of the library, 1D LUTs, and `SetLUT` on a node above 1.
- `ExportLUT` of a clip with a LUT in its node or with several nodes, and of a grade made of wheels or curves.
- Cubes above 65 points through `SetLUT` (the reel used 65; the sweep used 17 and 33).
- The clip property `Input LUT` and any project-level LUT setting (stub only).

Hand-offs: placing clips is `resolve-timeline`; proof on a delivered file is `resolve-verify`; the render settings are `resolve-render`, the colour tags of the platform file `resolve-deliver`.
