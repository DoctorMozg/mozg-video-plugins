# Relink, replace, proxies, mattes and clone

<!-- toc:start -->

## Contents

- What each call does, and how to read it back
- Relink after media moved
- Replacing a regenerated shot
- Proxies and mattes
- Clone to a verified copy
- Calls that write next to the media
- Leftovers
- Not covered

<!-- toc:end -->

Provenance: sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10). The scripts and fragments below were checked offline on 2026-10-19 (imports resolve, `ruff` and `mypy --strict` pass, the plugin's guard scanner finds nothing, and the real `GuardEngine` denied the `replace_clip.py` run command with G7 until a fresh `.drp` existed) and exercised against throwaway fakes. They were not run against Resolve. Each takes the checked `ResolveSession` that `import_media.py` opens and reads its own result back.

## What each call does, and how to read it back

| Job                                | Call                                                           | Measured                                                                                                                                                             | Read back with                              |
| ---------------------------------- | -------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------- |
| Take a clip offline                | `UnlinkClips([item])`                                          | True; `File Path` reads `OFFLINE - <path>`, `Online Status` `Offline`                                                                                                | `File Path`, `Online Status`                |
| Point a clip at another folder     | `RelinkClips([item], folder)`                                  | True; `File Path` is `<folder>/<same file name>`, `Clip Directory` changes, `Online Status` returns to `Online`                                                      | The same two                                |
| Swap the file behind a clip        | `ReplaceClip(path)`                                            | True; `File Path` equals the new path; the timeline showed the new picture; the item's source range stayed 0 to 60 for a file of the same frame count, size and rate | `File Path`, `Frames`, `FPS`, `Audio Codec` |
| The same, keeping sub-clip extents | `ReplaceClipPreserveSubClip(path)`                             | True; the path read back; the effect on sub-clip extents was not checked: UNTESTED                                                                                   | `File Path`                                 |
| Link a proxy                       | `LinkProxyMedia(path)`                                         | True; `Proxy` `None` became `540x960`, `Proxy Media Path` took the path                                                                                              | `Proxy`, `Proxy Media Path`                 |
| Unlink the proxy                   | `UnlinkProxyMedia()`                                           | True; `Proxy` back to `None`, the path empty                                                                                                                         | `Proxy`                                     |
| Link full resolution media         | `LinkFullResolutionMedia(path)`                                | Never run: UNTESTED                                                                                                                                                  |                                             |
| Attach a matte to a clip           | `MediaStorage.AddClipMattesToMediaPool(item, [paths])`         | True; the list shows the path; a missing file returns False                                                                                                          | `MediaPool.GetClipMatteList(item)`          |
| Timeline mattes                    | `AddTimelineMattesToMediaPool`, `GetTimelineMatteList(folder)` | Returned items of `Type` `Matte`                                                                                                                                     | The names in the list                       |
| Copy a folder with checksums       | `StartCloneMedia(source, [targets])`                           | True inside the mounted volumes only; media, an `.mhl` file and `md5sums.txt` written; sha256 identical                                                              | The files in the target and their hashes    |

## Relink after media moved

`RelinkClips` looks for the same file name in the new folder. A different name is a job for `ReplaceClip`. The sweep unlinked first and then relinked (the order measured); a relink without the unlink was not run: UNTESTED. The name is read before the unlink, because `File Path` then starts with `OFFLINE - `.

```python
from pathlib import Path
from typing import TYPE_CHECKING

from dvrkit.errors import ResolveError
from dvrkit.session import ResolveSession

from import_media import clip_property, sha256_of

if TYPE_CHECKING:
    from DaVinciResolveScript import MediaPoolItem


def relink(session: ResolveSession, item: MediaPoolItem, folder: Path) -> None:
    """Unlink, then relink to the same file name in another folder (the order that was measured)."""
    wanted = folder / Path(clip_property(item, "File Path")).name
    if not wanted.is_file():
        raise ResolveError(f"{wanted} does not exist: RelinkClips looks for the same file name")
    session.pool.UnlinkClips([item])  # File Path now reads 'OFFLINE - <path>'
    session.pool.RelinkClips([item], str(folder))
    if Path(clip_property(item, "File Path")) != wanted:
        raise ResolveError(f"{item.GetName()} points at {clip_property(item, 'File Path')}")
    if clip_property(item, "Online Status") != "Online":
        raise ResolveError(f"{item.GetName()} is {clip_property(item, 'Online Status')}")
```

## Replacing a regenerated shot

The flow: a generator makes a new take of a shot that is already in the media pool and on a timeline, and the pool clip is pointed at the new file. The stub says `ReplaceClip` replaces the asset and the metadata of the pool item.

Measured: a file with the same frame count, size and rate (both h264, 1080x1920, 30/1, 90 frames, PCM sound) was swapped in, the timeline showed the new picture (the luma moved), and the source range of the timeline item stayed 0 to 60. UNTESTED (media-pool-replaceclip-regenerated-shot): a file with another frame count, size or rate; the grade, retime and Super Scale of timeline items after a swap; and, from the research of 2026-10-18, reconforming does not bring back remote grades or manually edited metadata.

So the script attempts only the measured case. It refuses a take that differs in `Type`, `Frames`, `Resolution` or `FPS` before the swap, and applies the third-party notes again afterwards with the new hash. A take that changes length is not swapped: the timeline is rebuilt from its shot list (`resolve-timeline`).

```python
"""Replace the file behind one pool clip with a regenerated take of the same length."""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from dvrkit.dialogs import dialog_watchdog
from dvrkit.errors import ResolveError
from dvrkit.session import ResolveSession

from import_media import (
    PROJECT,
    clip_property,
    expected_type,
    import_problems,
    rate_matches,
    sha256_of,
    store_bookkeeping,
    third_party,
)
from probe_media import MediaFacts, needs_pcm, probe

if TYPE_CHECKING:
    from DaVinciResolveScript import MediaPoolItem

WATCHED = ("Type", "Resolution", "FPS", "Frames", "Audio Codec")


def find_clip(session: ResolveSession, bin_name: str, linked: Path) -> MediaPoolItem:
    bins = [b for b in session.pool.GetRootFolder().GetSubFolderList() if b.GetName() == bin_name]
    if len(bins) != 1:
        raise ResolveError(f"expected one bin named {bin_name!r}, found {len(bins)}")
    for clip in bins[0].GetClipList():
        if Path(clip_property(clip, "File Path")) == linked:
            return clip
    raise ResolveError(f"{linked.name} is not in bin {bin_name!r}")


def differences(before: dict[str, str], take: MediaFacts) -> list[str]:
    """Where the take differs from the clip in the pool; only an equal take was measured."""
    picture = take.picture
    if picture is None:
        return ["the take has no picture, and only picture clips were measured"]
    size = f"{picture.size[0]}x{picture.size[1]}"
    wanted = {"Type": expected_type(take), "Frames": str(picture.frames), "Resolution": size}
    found = [f"{key} {before[key]} -> {now}" for key, now in wanted.items() if before[key] != now]
    if not rate_matches(float(before["FPS"] or 0), picture):
        found.append(f"FPS {before['FPS']} -> {float(picture.average_rate):.3f}")
    return found


def replace_clip(
    session: ResolveSession, bin_name: str, linked: Path, new: Path
) -> dict[str, tuple[str, str]]:
    """Returns the watched properties that changed; the clip keeps its bin and its bookkeeping."""
    facts = probe(new)
    if facts.sound is not None and needs_pcm(facts.sound):
        raise ResolveError(f"{new.name} has {facts.sound.codec} sound: run probe_media.py first")
    item = find_clip(session, bin_name, linked)
    before = {key: clip_property(item, key) for key in WATCHED}
    # Any other take is UNTESTED (media-pool-replaceclip-regenerated-shot), so none is swapped.
    differing = differences(before, facts)
    if differing:
        raise ResolveError(f"{new.name} differs from the clip: " + "; ".join(differing))
    notes = third_party(item)
    item.ReplaceClip(str(new))  # the return value proves nothing; File Path is read below
    if Path(clip_property(item, "File Path")) != new:
        raise ResolveError(f"{item.GetName()} still points at {clip_property(item, 'File Path')}")
    problems = import_problems(item, facts)
    if problems:
        raise ResolveError(f"{new.name} reads wrong after the swap: " + "; ".join(problems))
    # ReplaceClip also replaces metadata (stub text): re-apply the notes, with the new hash.
    store_bookkeeping(item, {**notes, "agent.sha256": sha256_of(new)})
    session.save()
    after = {key: clip_property(item, key) for key in WATCHED}
    return {key: (before[key], after[key]) for key in WATCHED if before[key] != after[key]}


def main(argv: Sequence[str]) -> int:
    if len(argv) != 3:
        print("usage: replace_clip.py BIN LINKED_FILE NEW_FILE", file=sys.stderr)
        return 2
    bin_name, linked, new = argv[0], Path(argv[1]), Path(argv[2])
    session = ResolveSession.connect(PROJECT)
    with dialog_watchdog(session.dialogs):
        changed = replace_clip(session, bin_name, linked, new)
    print(f"replaced; changed properties: {changed or 'none'}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (ResolveError, ValueError) as error:
        print(f"failed: {error}", file=sys.stderr)
        sys.exit(1)
```

What it does, in order: probes the new file and refuses sound that is not on the measured list (`probe_media.py` converts it first); finds exactly one bin with the given name and the clip in it by `File Path`; snapshots the watched properties and the third-party notes; refuses a take that differs in `Type`, `Frames`, `Resolution` or `FPS`; swaps; reads back `File Path`; compares the clip with the new probe; applies the notes again; saves the project; prints the properties that changed. `replaced; changed properties: none` is the normal answer for a take of the same format.

Save it next to `import_media.py` and `probe_media.py`, because it imports from both. Each line is its own Bash call:

```bash
dvr-doctor status
dvr-backup --label media-replace
PYTHONPATH="<plugin>/src:/opt/resolve/Developer/Scripting/Modules" timeout 300 python3 -B replace_clip.py "dvr r1019a" /abs/prepared/take1.pcm.mov /abs/prepared/take1_v2.pcm.mov
dvr-doctor status
```

`<plugin>` is the plugin root as `SKILL.md` expands it in Core Process step 1. Exit status 0 done, 1 with a `failed:` line, 2 usage, 86 dialog watchdog, 124 timeout. After the swap, the picture on the timeline is checked by a rendered frame (`resolve-verify`).

## Proxies and mattes

Proxy calls and matte calls changed the pool item and read back as in the table. `link_matte` below uses the storage object for the add and the pool for the list. `DeleteClipMattes` ran in the sweep (it emptied the list), but every `Delete*` is denied here (G1), so removing a matte is the user's job.

```python
def link_matte(session: ResolveSession, item: MediaPoolItem, matte: Path) -> None:
    storage = session.resolve.GetMediaStorage()
    storage.AddClipMattesToMediaPool(item, [str(matte)])  # False for a missing file
    if str(matte) not in session.pool.GetClipMatteList(item):
        raise ResolveError(f"{matte.name} is not a matte of {item.GetName()}")
```

## Clone to a verified copy

The clone tool copies a folder and writes checksums. It works only between folders under a path from `GetMountedVolumeList()`. Outside the mounted volumes `StartCloneMedia` returned False and wrote nothing, and `GetCloneStatus()` still read `Complete` at 100 percent (media-pool-clone-status-complete-after-refusal). The stub explains it: `Complete` is also the status when no job was ever started. Inside the volume the call returned True, the target held the media, `clone_dst_<stamp>.mhl` and `md5sums.txt`, and the sha256 of every media file matched.

So the status is never the proof. The files are: the fragment waits for `Complete` and for the copies to exist, then compares hashes. The sweep created source and target in advance; whether the tool creates a missing target was not run, and neither was the refusal of a source inside the volume with a target outside it (which of the two decides): UNTESTED. The stub lists the statuses `Complete`, `Cloning`, `Cancelled` and `Failed` (with an `Error` text); only `Complete` was seen.

```python
def clone_folder(session: ResolveSession, source: Path, target: Path) -> None:
    """The clone tool refuses folders outside mounted volumes yet its status says Complete."""
    resolve = session.resolve
    storage = resolve.GetMediaStorage()
    volumes = [Path(volume) for volume in storage.GetMountedVolumeList()]
    for folder in (source, target):
        if not folder.is_dir():
            raise ResolveError(f"{folder} is not an existing folder")
        if not any(folder.is_relative_to(volume) for volume in volumes):
            raise ResolveError(f"{folder} is not under a mounted volume: {volumes}")
    if any(target.iterdir()):
        raise ResolveError(f"{target} is not empty: a clone never overwrites")
    storage.SetCloneToolSettings(
        {"PreserveFolderName": False, "ChecksumType": resolve.CLONE_CHECKSUM_TYPE_MD5}
    )
    if not storage.StartCloneMedia(str(source), [str(target)]):
        raise ResolveError("StartCloneMedia refused to start; nothing was copied")
    names = [path.name for path in source.iterdir() if path.is_file()]

    def finished() -> bool:
        complete = storage.GetCloneStatus().get("JobStatus") == "Complete"
        return complete and all((target / name).is_file() for name in names)

    # 'Complete' also stands for 'no job started', so the copies must exist as well.
    session.wait_until(finished, 600.0, "the clone to end")
    for name in names:
        if sha256_of(target / name) != sha256_of(source / name):
            raise ResolveError(f"{name} was not copied bit for bit")
```

## Calls that write next to the media

- `RemoveMotionBlur` took 20 to 29 s for a 1 s clip and returned a new pool item. The output landed in `<media location>/<Project>/Renders/`, and the API has no option to change that (media-pool-remove-motion-blur-output). The time is budgeted per second of footage, and the extra files are named in the report.
- `ExportMetadata`, `Folder.Export` and the clone tool write files that must not exist yet. A new name each time.

## Leftovers

A run can leave a bin (the failed run of `import_media.py`), imported duplicates, matte items, a proxy link, a cloned folder or motion-blur output. The scripts never remove them. The report lists each one with its place (bin name, folder path), and the user removes it: a bin or clip in the media pool by right-click and Delete, a file on disk by hand. `Delete*` is denied (G1), and one bin per run makes the removal a single move.

## Not covered

UNTESTED, not measured in the sandbox sweep or in a live run:

- The effect of `ReplaceClip` on grade, retime and Super Scale of timeline items, and a replacement with another frame count, size or rate.
- `ReplaceClipPreserveSubClip` on a clip with sub-clip extents, and `LinkFullResolutionMedia`.
- `RelinkClips` without a prior `UnlinkClips`.
- Which of source and target decides a clone refusal, a missing target folder, and the statuses `Cloning`, `Failed` and `Cancelled`.
- The `Usage` property: whether it tells which timelines use a clip before a swap. It was never read.

Hand-offs: the timeline side of a swap or a rebuild is `resolve-timeline`; proving the result with a frame or a loudness number is `resolve-verify`.
