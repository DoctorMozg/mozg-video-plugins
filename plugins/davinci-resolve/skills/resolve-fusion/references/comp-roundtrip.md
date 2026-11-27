# Comp round trip: export, edit, import

<!-- toc:start -->

## Contents

- Comp calls and what they returned
- The round trip script
- What the script does, in order
- Running it
- Not covered

<!-- toc:end -->

Provenance: sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10), Linux. One sweep run added a comp with `AddFusionComp`, two tools with `AddTool`, three connections with `ConnectInput` (all True), exported it with `ExportFusionComp(path, 1)`, changed one value in the text, imported the file with `ImportFusionComp`, and listed the same four tools afterwards. The two files of that run differ in one line, `TopLeftRed` 1 to 0. The sweep's summary adds that a rendered frame changed the way the graph said it would; the frames were not kept, so that summary is the only source for the picture. The reel exported comps the same way and never imported one.

`comp_text.py` was checked offline on 2026-10-19 and not run on Resolve: 39 tests against the plugin's in-memory fakes pass (the tests are not shipped), each of six injected defects failed at least one test, and `ruff`, `ruff format --check` and `mypy --strict` pass on a scratch copy. The plugin's guard scanner finds no rule violation and lists two write calls, `ExportFusionComp` and `ImportFusionComp`; the guard engine denied the run command with G7 while the backup folder was empty and let it through with a fresh `.drp` in it.

## Comp calls and what they returned

| Call                                                  | Returned                                                                                                                                           | Seen in |
| ----------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------- | ------- |
| `AddFusionComp` on a media item                       | a comp with the tools `MediaIn1` and `MediaOut1`                                                                                                   | 1 run   |
| `AddFusionComp`, twice on one item                    | two comps, `Composition 1` and `Composition 2`                                                                                                     | 2 runs  |
| `GetFusionCompByName`                                 | the comp; `None` for a name that does not exist                                                                                                    | 1 run   |
| `GetFusionCompByIndex(1)` on a Text+ title            | the comp with the Text+ tool                                                                                                                       | 1 run   |
| `GetFusionCompCount`                                  | 1 for Text+, for the Fusion generator `Background` and for `InsertFusionCompositionIntoTimeline`; 0 for the `Text` generator and for `Solid Color` | 1 run   |
| `RenameFusionCompByName`                              | True, and the name list changed                                                                                                                    | 2 runs  |
| `LoadFusionCompByName`                                | the comp                                                                                                                                           | 1 run   |
| `DeleteFusionCompByName` on the loaded comp           | False, the list unchanged                                                                                                                          | 1 run   |
| `DeleteFusionCompByName` on a comp that is not loaded | True, the comp left the list                                                                                                                       | 1 run   |
| `comp.GetAttrs()`                                     | a dict: `COMPB_Locked` False, `COMPN_RenderStart` 0.0, `COMPN_RenderEnd` 59.0 on an item appended for 60 frames                                    | 1 run   |
| `comp.AddTool('Background')`, `AddTool('Merge')`      | tool objects                                                                                                                                       | 1 run   |
| `tool.ConnectInput(name, source)`                     | True, three times                                                                                                                                  | 1 run   |
| `tool.SetInput(name, value)`                          | `None`, every time, taken or not                                                                                                                   | 1 run   |
| `ExportFusionComp(path, 1)`                           | True, and a file of 3866 characters                                                                                                                | 1 run   |
| `ImportFusionComp(path)`                              | a comp holding the four tools of the file; the item then listed `['Composition 1']`                                                                | 1 run   |

- The stub gives the index range of `GetFusionCompByIndex` as 1 to `GetFusionCompCount()`. Only index 1 was tried. Stub only.
- Contradiction: the stub says `ImportFusionComp` works "by creating and adding a new composition for the item", yet the sweep's item listed one name after the import, the one `AddFusionComp` had made. Which comp renders afterwards is therefore open. `comp_text.py import` prints the names before and after and the new ones, and the still decides (`references/prove-overlay.md`).
- The comp reports a name in `GetAttrs()['COMPS_Name']` that is not the item's: `Composition4` in one run and `Composition6` in another run, while the item's list read `Composition 1` and `Composition 2` both times. Identify a comp by the item's name list, not by that attribute.
- `SetInput` answered `None` for a value that took (`StyledText` read back the text that was set) and for one that was never read back (fusion-setinput-returns-none). `dvrkit.fusion.put` writes, reads back and retries; early writes to a freshly enabled Text+ element can vanish, which is the reason for the retries (noted in the code of the reel and the short film; no sweep run, UNTESTED as a rule).
- The 543 registered tool types (sandbox sweep of 2026-10-17) were counted by a call of `Fusion()` before the guard existed. The guard now denies that object (G2, python-fusion-object). A tool id is learned from an exported comp, a template setting, or the answer of `comp.AddTool`: `None` for an id Resolve does not know.
- Adding, removing and locking comps, and the rule for comps that did not come from this project: `references/limits.md`.

## The round trip script

Save as `comp_text.py`. It targets the item that starts at a frame of a named timeline, so for a title built by `add_title.py` the timeline is the carrier (`dvr <run> title card`), the track is 1 and the frame is 0. `export` needs a new file name. `import` stops at script fields (`--allow-scripts` is for a file of known origin, see 'Untrusted comps' in `references/limits.md`), prints what the item holds afterwards and checks each `--expect Tool.Input=value` against the loaded comp. The project it connects to is `SandboxProject`.

```python
"""Export a timeline item's Fusion comp as text, or import an edited comp and read it back."""

from __future__ import annotations

import argparse
import logging
import math
import os
import re
import sys
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, cast

from dvrkit import fusion
from dvrkit.dialogs import dialog_watchdog
from dvrkit.errors import ResolveError, require
from dvrkit.session import ResolveSession
from dvrkit.track_items import clip_at

if TYPE_CHECKING:
    from DaVinciResolveScript import TimelineItem

logger = logging.getLogger("comp_text")

PROJECT = "SandboxProject"  # the only project this run may change; another needs the user's word
FIRST_COMP = 1  # the sweep exported index 1 of an item that held one comp
MAX_BYTES = 5_000_000
VALUE_TOLERANCE = 1e-4
# Tools sit two tabs deep in an exported comp; a template macro keeps its inner tools deeper.
TOOL_LINE = re.compile(r"^\t\t([A-Za-z_]\w*) = [A-Za-z]\w* \{$", re.MULTILINE)
EXPECTATION = re.compile(r"([A-Za-z_]\w*)\.([A-Za-z_]\w*)=(.+)")
# Fields that hold Lua. Vendor templates carry some (Checker has three), so a comp that has them
# needs an explicit --allow-scripts, and the G8 guard rule does not cover an imported .comp.
SCRIPT_FIELD = re.compile(r"^\s*(\w*Script\w*)\s*=", re.MULTILINE)

Expected = tuple[str, str, float | str]


def whole(low: int) -> Callable[[str], int]:
    def parse(text: str) -> int:
        try:
            value = int(text)
        except ValueError:
            raise argparse.ArgumentTypeError(f"a whole number is expected, got {text!r}") from None
        if value < low:
            raise argparse.ArgumentTypeError(f"{value} is below {low}")
        return value

    return parse


def comp_path(text: str) -> Path:
    path = Path(text)
    if not path.is_absolute() or path.suffix != ".comp":
        raise argparse.ArgumentTypeError(f"expected an absolute path ending in .comp, got {text!r}")
    return path


def expectation(text: str) -> Expected:
    found = EXPECTATION.fullmatch(text)
    if found is None:
        raise argparse.ArgumentTypeError(f"expected Tool.Input=value, got {text!r}")
    tool, name, raw = found.groups()
    try:
        number = float(raw)
    except ValueError:
        return tool, name, raw
    if not math.isfinite(number):
        raise argparse.ArgumentTypeError(f"a value must be finite, got {raw!r}")
    return tool, name, number


def comp_tools(path: Path) -> list[str]:
    """Names of the tools in a comp file; a file that is not an exported comp is refused."""
    if not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ResolveError(f"{path} is not a file of at most {MAX_BYTES} bytes")
    text = path.read_text(encoding="utf-8")
    names = TOOL_LINE.findall(text) if text.startswith("Composition {") else []
    if not names:
        raise ResolveError(f"{path.name} holds no tool block of an exported comp")
    return names


def script_fields(path: Path) -> list[str]:
    """The script-bearing fields of a comp file, each with its count."""
    counts = Counter(SCRIPT_FIELD.findall(path.read_text(encoding="utf-8")))
    return [f"{name} x{count}" for name, count in sorted(counts.items())]


def same(found: object, wanted: float | str) -> bool:
    if isinstance(wanted, str):
        return found == wanted
    if isinstance(found, bool) or not isinstance(found, (int, float)):
        return False
    return abs(found - wanted) <= VALUE_TOLERANCE


def export_comp(item: TimelineItem, target: Path) -> list[str]:
    if item.GetFusionCompCount() < FIRST_COMP:
        raise ResolveError(f"{item.GetName()!r} has no Fusion composition to export")
    if os.path.lexists(target) or not target.parent.is_dir():
        raise ResolveError(f"{target} exists, or its folder does not; a file is never overwritten")
    require(
        item.ExportFusionComp(str(target), FIRST_COMP), f"export the comp of {item.GetName()!r}"
    )
    names = comp_tools(target)
    logger.info("exported %s with %d tools", target, len(names))
    return [f"exported {target} ({target.stat().st_size} bytes)", f"tools: {', '.join(names)}"]


def import_comp(
    item: TimelineItem, source: Path, expected: list[Expected], allow_scripts: bool = False
) -> list[str]:
    names = comp_tools(source)
    scripts = script_fields(source)
    if scripts and not allow_scripts:
        raise ResolveError(
            f"{source.name} holds script fields ({', '.join(scripts)}); a comp of unknown origin "
            "is never imported, and --allow-scripts is for a comp whose origin is known"
        )
    before = list(item.GetFusionCompNameList())
    comp = item.ImportFusionComp(str(source))
    require(comp, f"import {source.name} into {item.GetName()!r}")
    loaded = cast("fusion.FusionComp", comp)
    after = list(item.GetFusionCompNameList())
    added = ", ".join(name for name in after if name not in before) or "none"
    report = [f"comps before {before}, after {after}, new: {added}"]
    report.append(f"script fields in the file: {', '.join(scripts) or 'none'}")
    present = [name for name in names if loaded.FindTool(name) is not None]
    if not present:
        raise ResolveError(f"the imported comp holds none of the tools of {source.name}: {names}")
    report.append(f"{len(present)} of {len(names)} tools of the file found by name")
    # A spline is listed in the file like a tool; whether FindTool answers for it is not measured.
    if len(present) < len(names):
        report.append(f"not found by name: {', '.join(n for n in names if n not in present)}")
    for tool, name, wanted in expected:
        found = fusion.find_tool(loaded, tool).GetInput(name)
        if not same(found, wanted):
            raise ResolveError(f"{tool}.{name} reads {found!r}, wanted {wanted!r}")
        report.append(f"{tool}.{name} reads {found!r}")
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    for mode, summary in (("export", "write the comp to a new file"), ("import", "load a file")):
        sub = modes.add_parser(mode, help=summary)
        sub.add_argument("timeline", help="name of the timeline that holds the item")
        sub.add_argument("track", type=whole(1), help="video track of the item")
        sub.add_argument("frame", type=whole(0), help="start of the item from the timeline start")
        sub.add_argument("file", type=comp_path, help="the .comp file; export needs a new name")
        if mode == "import":
            sub.add_argument("--expect", action="append", default=[], type=expectation)
            sub.add_argument("--allow-scripts", action="store_true", help="import script fields")
    return parser


def main(argv: list[str]) -> int:
    args = build_parser().parse_args(argv)
    session = ResolveSession.connect(PROJECT)
    with dialog_watchdog(session.dialogs):
        item = clip_at(session.require_timeline(args.timeline), "video", args.track, args.frame)
        if args.mode == "export":
            report = export_comp(item, args.file)
        else:
            report = import_comp(item, args.file, args.expect, args.allow_scripts)
            session.save()
    print("\n".join(report))
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        sys.exit(main(sys.argv[1:]))
    except ValueError as error:
        print(f"failed: {error}", file=sys.stderr)
        sys.exit(2)
    except ResolveError as error:
        print(f"failed: {error}", file=sys.stderr)
        sys.exit(1)
```

## What the script does, in order

1. `export`: finds the item, refuses an item without a comp, an existing target and a missing folder, calls `ExportFusionComp(path, 1)`, and refuses a result that is not a comp text. Prints the path, the size and the tool names, splines included.
1. `import`: checks that the file is a comp, lists its script fields and refuses them without `--allow-scripts`, imports with `ImportFusionComp`, prints the comp names before and after, the new ones and the script fields, says how many tools of the file `FindTool` finds by name, and reads every `--expect` back. A tool that is listed but not found by name is named and does not fail the run. The project is saved at the end.

## Running it

Each line is its own Bash call. `comp_text.py` names `ExportFusionComp` and `ImportFusionComp`, which the guard counts as writes, so both modes need the backup first (G7). `<plugin>` is the plugin root as `SKILL.md` expands it in Core Process step 1.

```bash
dvr-doctor status
dvr-backup --label fusion-comp
PYTHONPATH="<plugin>/src:/opt/resolve/Developer/Scripting/Modules" timeout 300 python3 -B comp_text.py export "dvr r1019a title card" 1 0 /abs/new/title_a.comp
python3 -I edit_comp_text.py /abs/new/title_a.comp /abs/new/title_b.comp TitleText Size 0.07 0.09
PYTHONPATH="<plugin>/src:/opt/resolve/Developer/Scripting/Modules" timeout 300 python3 -B comp_text.py import "dvr r1019a title card" 1 0 /abs/new/title_b.comp --expect TitleText.Size=0.09
dvr-doctor status
```

Exit status 0 done, 1 with a `failed:` line, 2 for a bad argument (raised before Resolve is contacted), 86 dialog watchdog, 124 timeout. Observed on 2026-10-19 without Resolve: `--help` exits 0, and a relative `.comp` path, a path that does not end in `.comp`, a track of 0, a malformed `--expect` and a missing mode exit 2 with an argparse message.

## Not covered

- `ImportFusionComp` into a Text+ title item. The sweep imported into a media clip item, and the reel exported the comps of its title items and never imported one. UNTESTED: the first round trip on a carrier title is a trial, so back up first and prove the picture afterwards.
- Whether the picture follows an imported comp (the sweep's summary only: a rendered frame changed as the graph said; the frames were not kept), and which comp renders when the import adds a name. `LoadFusionCompByName(name)` loads a comp as the active one (stub; it returned the comp in one run). The two together are UNTESTED.
- `CreateFusionClip` and `InsertFusionCompositionIntoTimeline` as ways to get a comp. The second returned a `video` item named `Fusion Composition` holding 1 comp. In the first, a comp-count row read 0 in another run, and its layout row in that run is spoiled by the compound clip made just before it. UNTESTED.
- A comp whose item starts in the middle of its source, and a text value outside ASCII. UNTESTED.
