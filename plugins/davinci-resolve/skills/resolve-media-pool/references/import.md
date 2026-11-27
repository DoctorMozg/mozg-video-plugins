# Import into the media pool

<!-- toc:start -->

## Contents

- The import forms
- The import script
- Running it
- Reading the result
- When a run fails
- Sub-range import
- Folders and sequences
- Not covered

<!-- toc:end -->

Provenance: sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10).

## The import forms

| Call                                                                                 | Measured                                                                                     | Use                                                               |
| ------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------- | ----------------------------------------------------------------- |
| `ImportMedia(["/abs/a.mov"])`                                                        | A list with one item per file                                                                | The form to use                                                   |
| `ImportMedia([{"FilePath": p}])`, the README form                                    | `None` for a plain file, also with `StartIndex` and `EndIndex`                               | Never for a plain file (media-pool-import-dict-form-none)         |
| One dict and one string in the same list                                             | `None` for the whole call; whether the string file landed in the pool anyway was not checked | Never                                                             |
| A relative path, a missing file, a non-media file                                    | `[]` and no message                                                                          | Absolute paths; compare the length (media-pool-import-empty-list) |
| `MediaStorage.AddItemListToMediaPool([path])`                                        | A list with one item                                                                         | Works; the form that takes a frame range (below)                  |
| A pattern dict `{"FilePath": ".../frame_%03d.png", "StartIndex": 1, "EndIndex": 10}` | One sequence clip                                                                            | The one place the dict form works (below)                         |
| `MediaStorage.GetFileList(folder)` for a folder outside the mounted volumes          | `[]`, although `ImportMedia` of its files worked                                             | Not a file check; use `Path.is_file()`                            |
| The same file imported twice                                                         | The second answer carries the same media id                                                  | List a file once                                                  |

Unicode and spaces in names are fine. Files land in the current folder of the pool, and the script below reads the bin back.

## The import script

Checked offline on 2026-10-19: the imports resolve, `ruff` and `mypy --strict` pass, and the plugin's guard scanner finds nothing and reports the write calls `ImportMedia` and `SetThirdPartyMetadata`. The real `GuardEngine` denied the run command with G7 while the backup folder was empty and let it pass once a fresh `.drp` existed. The script ran against a throwaway fake of the media pool in ten scenarios (converted and plain files, an AAC file, an AC3 file, a wrong `Type`, a wrong `FPS`, an existing bin, a relative path, a wrong project, a file listed twice, a bad run name). It was not run against Resolve.

The pattern ran live on 2026-10-19 in the final run of the short film: probe, a bin per run, plain-string import, matching by `File Path`, asserts on `Type`, `Frames`, `Resolution`, `Sample Rate`, `Audio Ch` and `FPS`.

Save it next to `probe_media.py`, because it imports from it. `PROJECT` names the one project the script may change: set it to the name the user gave. Left blank, the script exits 1 with `failed: a session needs the name of the project it is allowed to change`.

```python
"""Import probed files into a new bin and read every result back (run dvr-backup first)."""

from __future__ import annotations

import hashlib
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, cast

from dvrkit.dialogs import dialog_watchdog
from dvrkit.errors import ResolveError
from dvrkit.names import RunNames
from dvrkit.session import ResolveSession
from dvrkit.stage import RunStage

from probe_media import MediaFacts, Picture, probe

if TYPE_CHECKING:
    from DaVinciResolveScript import ImportClipInfo, MediaPool, MediaPoolItem

PROJECT = ""  # the project the user named; a blank name stops the run
FPS_TOLERANCE = 0.01
REPORTED = ("Type", "Resolution", "FPS", "Frames", "Audio Codec")
# Audio Codec names Resolve printed for files that rendered as sound (AC3 rendered 25 dB too loud).
RENDERS_AS_SOUND = ("Linear PCM", "FLAC", "MP3")


def clip_property(item: MediaPoolItem, key: str) -> str:
    """One property as text; an empty string is a real answer, e.g. the codec of a silent file."""
    value = item.GetClipProperty(key)
    if isinstance(value, dict) or value is None:
        raise ResolveError(f"Resolve gave no {key!r} for {item.GetName()}")
    return str(value)


def clip_number(item: MediaPoolItem, key: str) -> float:
    text = clip_property(item, key)
    try:
        return float(text)
    except ValueError as error:
        raise ResolveError(f"{key!r} of {item.GetName()} is {text!r}, not a number") from error


def import_files(pool: MediaPool, paths: Sequence[Path]) -> dict[Path, MediaPoolItem]:
    """Plain path strings: the README dict form answers None (media-pool-import-dict-form-none)."""
    imported = pool.ImportMedia(cast("list[ImportClipInfo]", [str(path) for path in paths]))
    if not imported or len(imported) != len(paths):
        raise ResolveError(f"Resolve imported {len(imported or [])} of {len(paths)} files")
    # Resolve answers in its own order, so each item is matched to its file by File Path.
    by_path = {Path(clip_property(item, "File Path")): item for item in imported}
    absent = [path.name for path in paths if path not in by_path]
    if absent:
        raise ResolveError(f"Resolve returned other files than {', '.join(absent)}")
    return {path: by_path[path] for path in paths}


def expected_type(facts: MediaFacts) -> str:
    """The Type Resolve reads for a file it decodes completely."""
    if facts.picture is None:
        return "Audio"
    return "Video + Audio" if facts.sound else "Video"


def rate_matches(rate: float, picture: Picture) -> bool:
    """A variable-rate file reads as its average, so either rate it claims may be the answer."""
    claimed = (float(picture.nominal_rate), float(picture.average_rate))
    return any(abs(rate - value) < FPS_TOLERANCE for value in claimed)


def import_problems(item: MediaPoolItem, facts: MediaFacts) -> list[str]:
    """What the clip reads differently from the probe; Type 'Audio' on a picture file: undecoded."""
    problems: list[str] = []
    wanted = expected_type(facts)
    kind = clip_property(item, "Type")
    if kind != wanted:
        problems.append(f"Type is {kind!r}, the probe says {wanted!r}")
    codec = clip_property(item, "Audio Codec")
    if codec == "AAC":
        problems.append("Audio Codec is AAC and renders as silence (media-pool-aac-input-silent)")
    elif facts.sound is not None and codec not in RENDERS_AS_SOUND:
        measured = ", ".join(RENDERS_AS_SOUND)
        problems.append(f"Audio Codec is {codec!r}; only {measured} were measured as sound")
    if facts.picture is not None:
        rate = clip_number(item, "FPS")
        if not rate_matches(rate, facts.picture):
            nominal, average = float(facts.picture.nominal_rate), float(facts.picture.average_rate)
            problems.append(f"FPS is {rate}, the file claims {nominal:.3f} or {average:.3f}")
    return problems


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def third_party(item: MediaPoolItem) -> dict[str, str]:
    stored = item.GetThirdPartyMetadata()
    if not isinstance(stored, dict):
        raise ResolveError(f"{item.GetName()}: third-party metadata read back as {stored!r}")
    return {str(key): str(value) for key, value in stored.items()}


def store_bookkeeping(item: MediaPoolItem, notes: dict[str, str]) -> None:
    """Third-party metadata adds keys without replacing others; the read-back is the proof."""
    item.SetThirdPartyMetadata(notes)
    stored = third_party(item)
    wrong = sorted(key for key, value in notes.items() if stored.get(key) != value)
    if wrong:
        raise ResolveError(f"{item.GetName()}: {wrong} did not read back")


def run_import(session: ResolveSession, run: str, paths: Sequence[Path]) -> list[str]:
    """Imports into the bin of `run`; returns one line per file with the numbers Resolve reads."""
    if len(set(paths)) != len(paths):
        raise ValueError("a file is listed twice; the second import returns the same media id")
    # Probed before the bin exists, so a bad file leaves nothing behind.
    facts = {path: probe(path) for path in paths}
    report: list[str] = []
    problems: list[str] = []
    names = RunNames(run)
    with RunStage(session, names, ()).run_bin(create=True) as folder:
        roots = [child.GetName() for child in session.pool.GetRootFolder().GetSubFolderList()]
        if roots.count(names.bin) != 1:
            raise ResolveError(f"bin {names.bin!r} is in the media pool {roots.count(names.bin)}x")
        items = import_files(session.pool, paths)
        in_bin = {Path(clip_property(clip, "File Path")) for clip in folder.GetClipList()}
        if not set(paths) <= in_bin:
            raise ResolveError(f"bin {folder.GetName()!r} lacks {sorted(set(paths) - in_bin)}")
        for path, item in items.items():
            found = import_problems(item, facts[path])
            problems += [f"{path.name}: {text}" for text in found]
            if not found:
                store_bookkeeping(item, {"agent.run": run, "agent.sha256": sha256_of(path)})
                reads = {key: clip_property(item, key) for key in REPORTED}
                report.append(
                    f"{path.name}: " + ", ".join(f"{k} {v}" for k, v in reads.items() if v)
                )
    if problems:
        raise ResolveError(f"bin {names.bin!r} holds clips that read wrong: " + "; ".join(problems))
    session.save()
    return report


def main(argv: Sequence[str]) -> int:
    if len(argv) < 2:
        print("usage: import_media.py RUN FILE [FILE ...]", file=sys.stderr)
        return 2
    run, *files = argv
    session = ResolveSession.connect(PROJECT)
    if not session.resolve.IsStudio():
        raise ResolveError("this plugin needs Resolve Studio")
    with dialog_watchdog(session.dialogs):
        print("\n".join(run_import(session, run, [Path(file) for file in files])))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (ResolveError, ValueError) as error:
        print(f"failed: {error}", file=sys.stderr)
        sys.exit(1)
```

What it does, in order:

1. Refuses a path listed twice.
1. Probes every file before any bin exists, so a bad file leaves nothing behind.
1. Makes the bin `dvr <run>` (a name that exists is refused) and reads back that exactly one root bin carries it.
1. Imports the plain path strings in one call, refuses a short answer, and matches the items to the files by `File Path`.
1. Reads back that the bin lists every path.
1. Compares each item with its probe: `Type`, then `Audio Codec` (`AAC` is named; anything outside Linear PCM, FLAC and MP3 fails for a file with sound), then `FPS` against either of the two rates the file claims.
1. Stores `agent.run` and `agent.sha256` as third-party metadata on each clean clip and reads them back.
1. Prints one report line per clean clip, raises one error that lists every clip that reads wrong, and saves the project.

## Running it

Each line is its own Bash call. The backup comes first because the script names write calls (G7).

```bash
dvr-doctor status
dvr-backup --label media-import
PYTHONPATH="<plugin>/src:/opt/resolve/Developer/Scripting/Modules" timeout 300 python3 -B import_media.py r1019a /abs/prepared/take1.pcm.mov /abs/prepared/music.wav
dvr-doctor status
```

`<plugin>` is the plugin root as `SKILL.md` expands it in Core Process step 1. The run name is 1 to 12 lower-case letters or digits and becomes the bin `dvr r1019a`. A report line reads `<name>: Type <..>, Resolution <..>, FPS <..>, Frames <..>, Audio Codec <..>`. Exit status 0 done, 1 with a `failed:` line, 2 usage, 86 dialog watchdog, 124 timeout.

## Reading the result

| Property                                               | Measured values                                                                                                                              | Reads as                                                                                                                                      |
| ------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------- |
| `Type`                                                 | `Video + Audio`, `Video`, `Audio`, `Matte`; `Subtitle` and `Timeline` appear in an earlier Lua-bridge measurement (2026-10-15, free edition) | `Audio` for a picture file: not decoded. `Video` for a file with sound: the sound was dropped (WebM with Opus)                                |
| `Audio Codec`                                          | `AAC`, `AC3`, `Linear PCM`, `FLAC`, `MP3`, empty                                                                                             | `AAC` renders silence; `AC3` renders about 25 dB too loud; empty with sound in the file: dropped                                              |
| `FPS`                                                  | A number such as 24.0                                                                                                                        | The rate Resolve uses. A variable-rate file reads as its average (29.97 for the 30/1 phone clip). A numbered image set reads the project rate |
| `Frames`                                               | A string such as `'31'`                                                                                                                      | The count for placement; for a sub-range import, the length of the range                                                                      |
| `Resolution`, `Video Codec`, `Audio Ch`, `Sample Rate` | Strings                                                                                                                                      | Compare with the probe                                                                                                                        |
| `File Path`                                            | The absolute path                                                                                                                            | The match key between the files asked and the items returned: Resolve answers in its own order                                                |
| `Online Status`, `Proxy`, `Proxy Media Path`           | `Online` or `Offline`; `None` or `540x960`; a path                                                                                           | See `relink-replace.md`                                                                                                                       |
| `Usage`                                                | Never read in the sweep                                                                                                                      | UNTESTED                                                                                                                                      |

`GetClipProperty(name)` without a name returns every property as a dict, which is long; ask for the keys needed.

## When a run fails

A failed check leaves the bin and its clips in the media pool, and the run ends with status 1. The `failed:` line names every file and its problem. Nothing is deleted by the script: the bin is named in the report and the user removes it in Resolve (media pool, right-click, Delete). The next attempt uses a new run name.

A path that is already in the pool may come back as the old item from the old bin, because the second import answered with the same media id. Whether such a clip also appears in the new bin was not measured: UNTESTED. The bin read-back then stops the run with a `lacks` message. Import a converted copy under a new path, or ask the user to remove the old bin first.

## Sub-range import

`MediaStorage.AddItemListToMediaPool` takes a frame range. Measured on 2026-10-17 with `startFrame` 10 and `endFrame` 40: one clip, `Frames` `'31'`, `Start` `'10'`, `End` `'40'`. So `endFrame` is inclusive here, while `AppendToTimeline` treats `endFrame` as exclusive (media-pool-subrange-endframe-inclusive). A range moved from one call to the other changes by one frame.

```python
from pathlib import Path
from typing import TYPE_CHECKING

from dvrkit.errors import ResolveError
from dvrkit.session import ResolveSession

from import_media import clip_property

if TYPE_CHECKING:
    from DaVinciResolveScript import MediaPoolItem


def import_range(session: ResolveSession, path: Path, first: int, last: int) -> MediaPoolItem:
    """Frames first..last as one pool clip; last is inclusive here, unlike in AppendToTimeline."""
    storage = session.resolve.GetMediaStorage()
    made = storage.AddItemListToMediaPool(
        [{"media": str(path), "startFrame": first, "endFrame": last}]
    )
    if len(made) != 1:
        raise ResolveError(f"Resolve made {len(made)} clips from {path.name}, expected 1")
    got = tuple(clip_property(made[0], key) for key in ("Start", "End", "Frames"))
    if got != (str(first), str(last), str(last - first + 1)):
        raise ResolveError(f"{path.name} read back Start, End, Frames as {got}")
    return made[0]
```

Run it inside the `run_bin` block of `import_media.py` so the clip lands in the run's bin. The other pool-side range is `SetMarkInOut(in, out)` on the item (`metadata-and-bins.md`). Whether `AppendToTimeline` honours a mark in/out set on the pool clip is UNTESTED. The ranges handed to `AppendToTimeline` belong to `resolve-timeline`.

## Folders and sequences

- A folder path imports its files flat, without bins. The per-file probe is skipped then, so the files are listed one by one instead.
- A numbered image set imports as one clip, from the folder path or from the pattern dict. The clip is named `frame_[001-010].png`, `Type` `Video`, `Frames` `'10'`, `FPS` 24.0: the project rate, not a property of the images.

```python
def import_sequence(session: ResolveSession, pattern: Path, first: int, last: int) -> MediaPoolItem:
    """Numbered images as one clip; the dict form works for a %0Nd pattern, not for a plain file."""
    for number in (first, last):
        if not Path(str(pattern) % number).is_file():
            raise ResolveError(f"{pattern} has no image number {number}")
    made = session.pool.ImportMedia(
        [{"FilePath": str(pattern), "StartIndex": first, "EndIndex": last}]
    )
    if not made or len(made) != 1:
        raise ResolveError(f"Resolve made {len(made or [])} clips from {pattern.name}, expected 1")
    frames = clip_property(made[0], "Frames")
    if frames != str(last - first + 1):
        raise ResolveError(f"{pattern.name} reads {frames} frames, expected {last - first + 1}")
    return made[0]
```

Both fragments share the imports of the first one and take the checked `ResolveSession` that `import_media.py` opens. Exercised against a throwaway fake of the pool and storage on 2026-10-19; not run against Resolve.

## Not covered

UNTESTED, not measured in the sandbox sweep or in a live run:

- A clip whose frame rate differs from the project's, and a project rate set before the import.
- Whether a path imported earlier also appears in the bin of a later run (see "When a run fails").
- `Usage`, and any `GetClipProperty` key not listed above.
- Picture codecs other than the ones the sweep and the short film used (h264, hevc, dnxhd, the PNG sequence).

Hand-offs: building a timeline from the imported clips is `resolve-timeline`; proving the import (a render, `ffprobe` of the output, loudness) is `resolve-verify`.
