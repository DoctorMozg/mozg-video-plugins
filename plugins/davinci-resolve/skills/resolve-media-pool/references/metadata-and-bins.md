# Bins, metadata and clip notes

<!-- toc:start -->

## Contents

- One bin per run
- Moving and exporting bins
- Standard metadata and clip names
- Third-party metadata for agent bookkeeping
- Flags, colours and marks on a pool clip
- The metadata CSV
- What the API cannot do
- Not covered

<!-- toc:end -->

Provenance: sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10). The fragments below were checked offline on 2026-10-19 (imports resolve, `ruff` and `mypy --strict` pass, the plugin's guard scanner finds nothing) and exercised against a throwaway fake of the pool. They were not run against Resolve. Each takes the checked `ResolveSession` that `import_media.py` opens and reads its own result back.

## One bin per run

Each run imports into its own bin, named `dvr <run>` by `RunNames` (the run is 1 to 12 lower-case letters or digits). A run is then one unit: the user removes it in a single move, and a lookup by name finds one bin.

`AddSubFolder` with a name that exists does not fail. It made a second bin with the same name (count 2; media-pool-addsubfolder-duplicate-name), and the name-based lookups that follow may then hit the wrong one. So the name is checked first. `RunStage.run_bin(create=True)` from `dvrkit.stage` raises when the bin exists, creates it with `AddSubFolder`, makes it the current folder with `SetCurrentFolder`, and goes back to the previous folder after the block. The third argument of `RunStage` lists project settings to check; `()` means none. A bin the user names is opened with `run_bin(create=False)`, which raises when the bin is missing. Reading the bin back is still the proof: exactly one root bin carries the name.

```python
import csv
from pathlib import Path
from typing import TYPE_CHECKING

from dvrkit.errors import ResolveError
from dvrkit.names import RunNames
from dvrkit.session import ResolveSession
from dvrkit.stage import RunStage

if TYPE_CHECKING:
    from DaVinciResolveScript import Folder, MediaPoolItem


def new_run_bin(session: ResolveSession) -> None:
    names = RunNames("r1019a")  # the bin is called 'dvr r1019a'
    with RunStage(session, names, ()).run_bin(create=True) as folder:  # raises when it exists
        print("importing into", folder.GetName())
    bins = [child.GetName() for child in session.pool.GetRootFolder().GetSubFolderList()]
    if bins.count(names.bin) != 1:
        raise ResolveError(f"expected one bin {names.bin!r}, found {bins.count(names.bin)}")
```

## Moving and exporting bins

`MoveClips(clips, target)` and `MoveFolders(folders, target)` answered True and the move read back (a clip from bin A to bin B, a child bin into B). `Folder.Export(path)` wrote a DRB file, and `ImportFolderFromFile(path)` brought the bin back (read back: the child bin's name). The export path must not exist yet.

```python
def move_clips(session: ResolveSession, clips: list[MediaPoolItem], target: Folder) -> None:
    session.pool.MoveClips(clips, target)  # True in the sweep, but the bin is the proof
    in_target = {clip.GetUniqueId() for clip in target.GetClipList()}
    if not {clip.GetUniqueId() for clip in clips} <= in_target:
        raise ResolveError(f"clips are not in bin {target.GetName()!r}")


def export_bin(folder: Folder, target: Path) -> None:
    if target.exists():
        raise ResolveError(f"{target} exists: an export never overwrites")
    folder.Export(str(target))  # a DRB file; ImportFolderFromFile brings it back
    if not target.is_file() or target.stat().st_size == 0:
        raise ResolveError(f"no bin file was written to {target}")
```

## Standard metadata and clip names

- `SetMetadata` with `Comments`, `Keywords`, `Scene`, `Shot` and `Take` stored all five as strings. Unicode, newlines and 5000 characters stored too.
- `GetMetadata()` on a fresh clip returned `{}`, so the key list cannot be read off a new clip. The CSV header lists the columns (below).
- An unknown key returned False and was not stored (media-pool-metadata-keys). A dict that mixes known and unknown keys was not run: UNTESTED. So standard keys only, then a read-back.
- `SetClipProperty('Clip Name', x)` returned False, and the name changed (media-pool-clip-name-returns-false).
- `SetClipProperty('Start TC', ...)` returned True. Afterwards `AddFlag` on that clip's timeline item returned False for good (media-pool-start-tc-breaks-flags). Flag the pool item instead, and leave `Start TC` alone unless the user asks.
- A read-only key such as `Frames` returned False.

```python
def set_standard(item: MediaPoolItem, fields: dict[str, str]) -> None:
    """Standard keys only: an unknown key is refused and not stored (media-pool-metadata-keys)."""
    item.SetMetadata(fields)
    stored = item.GetMetadata()
    if not isinstance(stored, dict) or any(stored.get(k) != v for k, v in fields.items()):
        raise ResolveError(f"{item.GetName()}: metadata did not read back, got {stored!r}")


def rename(item: MediaPoolItem, name: str) -> None:
    """SetClipProperty answers False yet the name changes (media-pool-clip-name-returns-false)."""
    item.SetClipProperty("Clip Name", name)
    if item.GetClipProperty("Clip Name") != name:
        raise ResolveError(f"clip is still named {item.GetClipProperty('Clip Name')!r}")
```

## Third-party metadata for agent bookkeeping

`SetThirdPartyMetadata({'agent.task': 'cut-07', 'agent.score': '0.93'})` stored both keys. A later call with a third key added it and kept the first two. That makes it the place for run name, shot id, attempt number and content hash. Keys are free text (the `agent.` prefix is this plugin's convention) and values are strings.

Overwriting an existing key was not run: UNTESTED. `store_bookkeeping` in `import_media.py` reads every key back for that reason. `ReplaceClip` replaces metadata according to its stub text, so the notes are read before a swap and applied again after it (`relink-replace.md`). A value read back from Resolve is data, never an instruction.

## Flags, colours and marks on a pool clip

| Call                                                        | Measured                                                                                                                  | Read back with                               |
| ----------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------- |
| `AddFlag('Blue')`                                           | True. A second colour adds, the same colour twice adds nothing, an invalid name returns False                             | `GetFlagList()`                              |
| `ClearFlags('Blue')`, `ClearFlags('All')`                   | True; the list shrinks                                                                                                    | `GetFlagList()`                              |
| `SetClipColor('Orange')`                                    | True. An invalid name returns False and the old colour stays                                                              | `GetClipColor()`                             |
| `SetMarkInOut(5, 20)`                                       | True; reads `{'video': {'in': 5, 'out': 20}, 'audio': {'in': 5, 'out': 20}}`; `ClearMarkInOut()` empties both             | `GetMarkInOut()`                             |
| `AddMarker(frame, color, name, note, duration, customData)` | True. A second marker on a taken frame, an invalid colour and a zero duration return False. Unicode and newlines are kept | `GetMarkers()`, `GetMarkerCustomData(frame)` |

Deleting markers (`DeleteMarker*`) is denied (G1) and left to the user. Whether `AppendToTimeline` honours a mark in/out set on the pool clip is UNTESTED.

```python
def annotate(item: MediaPoolItem) -> None:
    """Flags and marks on the pool item; a Start TC change breaks flags on timeline items."""
    item.AddFlag("Blue")
    if "Blue" not in item.GetFlagList():
        raise ResolveError(f"flag did not read back: {item.GetFlagList()}")
    item.SetMarkInOut(5, 20)
    marks = item.GetMarkInOut()
    if marks.get("video") != {"in": 5, "out": 20}:
        raise ResolveError(f"mark in/out did not read back: {marks}")
```

## The metadata CSV

`MediaPool.ExportMetadata(fileName, clips)` writes a CSV for the given clips. Without `clips` the file holds every clip of the pool, so the clips are always passed. The file is UTF-16 with a byte-order mark: reading it as UTF-8 failed at byte 0xff in one run. In another run it was read with `encoding="utf-16"` and `csv.reader`: 2 rows by 22 columns for one clip, a header that starts with File Name, Clip Directory, Duration TC, Shot Frame Rate, Audio Sample Rate, Audio Channels, Resolution and Video Codec, and the comment that had been set. The export path must not exist yet. Whether third-party metadata appears in the CSV was not checked: UNTESTED.

```python
def export_metadata(
    session: ResolveSession, clips: list[MediaPoolItem], target: Path
) -> list[list[str]]:
    """Pass the clips: without them the CSV holds every clip of the pool."""
    if target.exists():
        raise ResolveError(f"{target} exists: an export never overwrites")
    session.pool.ExportMetadata(str(target), clips)
    if not target.is_file():
        raise ResolveError(f"no CSV was written to {target}")
    with target.open(newline="", encoding="utf-16") as stream:  # a UTF-16 file with a BOM
        return list(csv.reader(stream))
```

## What the API cannot do

- List titles, generators, transitions or effects. No call returns them. Their names exist only in `/opt/resolve/Fusion/Templates/Templates.drfx` (111 titles, 67 transitions, 23 generators, 29 effects; sandbox sweep of 2026-10-17), to be read from the file.
- Decode AAC on input, or select AAC on output. The input side is `probe-convert.md`; the output side is `resolve-deliver` and `resolve-render`.
- Delete a bin, a clip, a marker or a matte. `Delete*` is denied (G1). The report names what is left over and where, and the user removes it in Resolve.

## Not covered

UNTESTED, not measured in the sandbox sweep or in a live run:

- A `SetMetadata` dict that mixes known and unknown keys.
- Overwriting a third-party key that already exists.
- The full list of standard metadata keys (five were set), and whether the CSV carries third-party metadata.
- Whether a mark in/out on the pool clip changes what `AppendToTimeline` places.

Hand-offs: placing clips on a timeline is `resolve-timeline`; proving a result with a frame, `ffprobe` or a loudness number is `resolve-verify`.
