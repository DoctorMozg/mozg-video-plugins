# Template names, insert calls and published inputs

<!-- toc:start -->

## Contents

- What is measured
- Which call takes which name
- The listing script
- The inputs script
- What the scripts do, in order
- Running it
- Not covered

<!-- toc:end -->

The API lists no title, generator, transition or effect (timeline-no-template-list). The names live in `/opt/resolve/Fusion/Templates/Templates.drfx`, a zip of `.setting` files, and a name is accepted only by the Insert call that matches its kind (timeline-insert-template-kind).

## What is measured

Provenance: sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10), Linux. The insert table comes from three runs of the sweep. The bundle was read with `zipfile` under `python3 -I` on 2026-10-19 and nothing was extracted: 3924 entries, 417 of them `.setting` files. Both scripts below ran on 2026-10-19 against the installed bundle and against hostile ones. They never touch Resolve.

| Folder in the bundle                                                                                                     | Settings                          |
| ------------------------------------------------------------------------------------------------------------------------ | --------------------------------- |
| Edit/Titles                                                                                                              | 111 (24 are lower thirds by name) |
| Edit/Titles/Subtitles                                                                                                    | 18                                |
| Edit/Titles/Subtitles/Animated                                                                                           | 5                                 |
| Edit/Generators                                                                                                          | 23                                |
| Edit/Generators/Stinger Transitions                                                                                      | 21                                |
| Edit/Transitions                                                                                                         | 67                                |
| Edit/Effects                                                                                                             | 29                                |
| Fusion/\* (Backgrounds, Generators, How To, Lens Flares, Looks, Motion Graphics, Particles, Shaders, Styled Text, Tools) | 143                               |

The counts of the first seven rows match the ledger entry timeline-no-template-list. What the files hold, counted on the same read:

- 318 of the 417 settings contain a `GroupOperator`, a macro that publishes some inner inputs: 79 of the 111 titles, all 23 generators, 66 of the 67 transitions.
- 94 of the 111 titles hold a Text+ (`TextPlus`) tool somewhere. In 30 settings of `Edit/Titles` and in all 18 subtitles it is a top-level tool named `Template`. The built-in Text+ title has the same shape: the reel and the short film both find its tool with `find_tool(comp, "Template")`, and the reel's exported grain comp shows `Template = TextPlus` with `TEMPLATE_ID = "Text+"`, the text `Custom Title`, Open Sans Semibold and Size 0.09. The 5 animated subtitles are macros.
- `Text`, `Text+`, `Solid Color` and `Background` are not in the bundle. They are built in.

## Which call takes which name

| Name                | Accepted by                                                         | Item that came back                                              | Seen in |
| ------------------- | ------------------------------------------------------------------- | ---------------------------------------------------------------- | ------- |
| Text                | `InsertTitleIntoTimeline` and `InsertFusionTitleIntoTimeline`, both | `generator` with 0 comps from the first; `video` from the second | 3 runs  |
| Text+               | `InsertFusionTitleIntoTimeline` only                                | `video`, 1 comp, 150 frames                                      | 3 runs  |
| Clean and Simple    | `InsertFusionTitleIntoTimeline` only                                | `video`                                                          | 2 runs  |
| Background Reveal   | `InsertFusionTitleIntoTimeline` only                                | `video`                                                          | 2 runs  |
| Digital Glitch      | `InsertFusionTitleIntoTimeline` only                                | `video`                                                          | 1 run   |
| Noise Gradient      | `InsertFusionGeneratorIntoTimeline` only                            | `video`                                                          | 2 runs  |
| Starfield           | `InsertFusionGeneratorIntoTimeline` only                            | `video`                                                          | 2 runs  |
| Background          | `InsertFusionGeneratorIntoTimeline`                                 | `video`, 1 comp, 150 frames                                      | 1 run   |
| Solid Color         | `InsertGeneratorIntoTimeline` only                                  | `generator`, 0 comps, 150 frames                                 | 2 runs  |
| Color Bars, Checker | none of the five calls                                              | `None`                                                           | 1 run   |

- The ledger entry timeline-insert-template-kind says the call must match the kind. The sweep adds that `Text` was taken by both the title call and the Fusion title call, so a wrong call is not always refused. What the Fusion variant of `Text` looks like in the comp: not read.
- Folder to call, as far as tried: `Edit/Titles` took `InsertFusionTitleIntoTimeline` (3 of 3 names tried), `Edit/Generators` took `InsertFusionGeneratorIntoTimeline` (2 of 2). The other folders are UNTESTED: `Edit/Effects` (some names also exist as titles, `Digital Glitch` among them), `Edit/Titles/Subtitles` and `Animated`, `Edit/Generators/Stinger Transitions`, and the 141 `Fusion/*` settings besides Color Bars and Checker.
- `Text+` and the title call: `InsertTitleIntoTimeline('Text+')` answered `None`. `InsertTitleIntoTimeline('No Such Title')` answered `None` too.
- The four inserts whose length was read (Text, Text+, Solid Color, Background) were 150 frames long. The carrier route in `references/text-title.md` sets the length with marks instead.
- Transitions are not inserts: `AddTransition` belongs to `resolve-timeline`.
- Lower thirds (`Clean and Simple Lower Third` and 23 more): not inserted yet. Titles of the same folder were, so the Fusion title call is the first thing to try. UNTESTED.

## The listing script

Save as `list_templates.py`. Standard library only, so it runs under `python3 -I` with no path set. `--kind` takes one of the four Edit folders without their subfolders, `--find` is a case-insensitive substring of the name.

```python
"""List the template names in Resolve's Templates.drfx without extracting anything."""

import argparse
import posixpath
import sys
import zipfile
from collections import Counter
from pathlib import Path

DEFAULT_DRFX = Path("/opt/resolve/Fusion/Templates/Templates.drfx")
# The folder inside the bundle decides which Insert call can take a name.
KINDS = {
    "titles": "Edit/Titles",
    "generators": "Edit/Generators",
    "transitions": "Edit/Transitions",
    "effects": "Edit/Effects",
}
# Resolve's own bundle holds 3924 entries; a far larger one is something else.
MAX_ENTRIES = 100_000
SUFFIX = ".setting"


class ListingError(Exception):
    """The bundle cannot be listed; the message says why."""


def read_entries(drfx: Path) -> list[str]:
    """The entry names of the bundle; the archive is never extracted."""
    if not drfx.is_absolute():
        raise ListingError(f"the bundle path must be absolute, got {drfx}")
    if not drfx.is_file():
        raise ListingError(f"no such bundle: {drfx}")
    try:
        with zipfile.ZipFile(drfx) as bundle:
            entries = bundle.namelist()
    except (zipfile.BadZipFile, OSError) as error:
        raise ListingError(f"{drfx} cannot be read as a bundle: {error}") from error
    if len(entries) > MAX_ENTRIES:
        raise ListingError(f"{drfx} holds {len(entries)} entries, more than {MAX_ENTRIES}")
    return entries


def template_names(entries: list[str]) -> tuple[list[tuple[str, str]], int]:
    """(folder, name) of every template, sorted, and the count of entries skipped as unsafe."""
    found: list[tuple[str, str]] = []
    skipped = 0
    for entry in entries:
        if not entry.endswith(SUFFIX):
            continue
        stem = entry[: -len(SUFFIX)]
        # Names are data: control characters or climbing paths are counted, never printed.
        if not stem.isprintable() or stem.startswith("/") or ".." in stem.split("/"):
            skipped += 1
            continue
        folder, name = posixpath.split(stem)
        found.append((folder, name))
    return sorted(found), skipped


def select(
    names: list[tuple[str, str]], kind: str | None, text: str | None
) -> list[tuple[str, str]]:
    chosen = names
    if kind is not None:
        chosen = [pair for pair in chosen if pair[0] == KINDS[kind]]
    if text:
        needle = text.casefold()
        chosen = [pair for pair in chosen if needle in pair[1].casefold()]
    return chosen


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--drfx", type=Path, default=DEFAULT_DRFX, help="the bundle to read")
    parser.add_argument("--kind", choices=sorted(KINDS), help="only this folder, no subfolders")
    parser.add_argument("--find", help="only names that contain this text, any case")
    args = parser.parse_args(argv)
    try:
        names, skipped = template_names(read_entries(args.drfx))
    except ListingError as error:
        print(f"failed: {error}", file=sys.stderr)
        return 2
    chosen = select(names, args.kind, args.find)
    for folder, name in chosen:
        print(f"{folder}\t{name}")
    counts = Counter(folder for folder, _ in chosen)
    per_folder = ", ".join(f"{folder} {n}" for folder, n in sorted(counts.items()))
    print(f"matched {len(chosen)} of {len(names)} templates: {per_folder or 'none'}")
    print(f"skipped as unsafe: {skipped}")
    if not chosen:
        print("failed: nothing matched", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
```

## The inputs script

Save as `template_inputs.py`. A macro publishes inputs as `InstanceInput` blocks. The key is the macro's own input id, `SourceOp.Source` is the inner tool and its input, `Name` is the label, `Default` the value the template starts with.

```python
"""Print the tools and published inputs of one template in Templates.drfx; nothing is extracted."""

import argparse
import re
import sys
import zipfile
from pathlib import Path

DEFAULT_DRFX = Path("/opt/resolve/Fusion/Templates/Templates.drfx")
SUFFIX = ".setting"
MAX_BYTES = 1_000_000
MAX_LINES = 200
# Tools sit two tabs deep; a macro publishes inner inputs as InstanceInput blocks four tabs deep.
TOOL = re.compile(r"^\t\t(\w+) = (\w+) \{$", re.MULTILINE)
PUBLISHED = re.compile(r"^\t{4}(\w+) = InstanceInput \{\n((?:\t{5}.*\n)*)\t{4}\},?$", re.MULTILINE)
FIELD = re.compile(r"^\t{5}(SourceOp|Source|Name|Default) = (.+?),$", re.MULTILINE)


class TemplateError(Exception):
    """The entry is not a usable template; the message says why."""


class BundleError(TemplateError):
    """The bundle itself cannot be read; the message says why."""


def read_setting(drfx: Path, entry: str) -> str:
    """The text of one .setting inside the bundle; the archive is never extracted."""
    if not drfx.is_absolute():
        raise BundleError(f"the bundle path must be absolute, got {drfx}")
    if not drfx.is_file():
        raise BundleError(f"no such bundle: {drfx}")
    name = entry if entry.endswith(SUFFIX) else entry + SUFFIX
    if name.startswith("/") or ".." in name.split("/"):
        raise TemplateError(f"the entry must be a plain path inside the bundle, got {entry!r}")
    try:
        with zipfile.ZipFile(drfx) as bundle:
            try:
                info = bundle.getinfo(name)
            except KeyError:
                raise TemplateError(
                    f"{name!r} is not in the bundle; list_templates.py names them"
                ) from None
            # The size in the header can lie, so the read itself is capped.
            with bundle.open(info) as stream:
                data = stream.read(MAX_BYTES + 1)
    except (zipfile.BadZipFile, OSError) as error:
        raise BundleError(f"{drfx} cannot be read as a bundle: {error}") from error
    if len(data) > MAX_BYTES:
        raise TemplateError(f"{name!r} is larger than {MAX_BYTES} bytes")
    return data.decode("utf-8", errors="replace")


def clean(value: str) -> str:
    """Template text is data: a value that is not printable is shown as a question mark."""
    shown = value.strip('"')
    return shown if shown.isprintable() else "?"


def describe(text: str) -> list[str]:
    tools = TOOL.findall(text)
    if not tools:
        raise TemplateError("no tool block found: this is not a template setting")
    lines = [f"tool {clean(name)} ({clean(kind)})" for name, kind in tools]
    published = PUBLISHED.findall(text)
    if not published:
        return [*lines, "no published inputs: the tools above hold the inputs themselves"]
    for key, body in published:
        fields = dict(FIELD.findall(body))
        source = f"{clean(fields.get('SourceOp', '?'))}.{clean(fields.get('Source', '?'))}"
        extras = [
            f"{label} {clean(fields[field])}"
            for field, label in (("Name", "name"), ("Default", "default"))
            if field in fields
        ]
        lines.append(f"{clean(key)} <- {source}" + (f" ({', '.join(extras)})" if extras else ""))
    return lines


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "entry", help="folder and name as list_templates.py prints them, joined by /"
    )
    parser.add_argument("--drfx", type=Path, default=DEFAULT_DRFX, help="the bundle to read")
    args = parser.parse_args(argv)
    try:
        lines = describe(read_setting(args.drfx, args.entry))
    except BundleError as error:
        print(f"failed: {error}", file=sys.stderr)
        return 2
    except TemplateError as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    print("\n".join(lines[:MAX_LINES]))
    if len(lines) > MAX_LINES:
        print(f"... {len(lines) - MAX_LINES} more lines not shown")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
```

Output for `Edit/Titles/Clean and Simple` (shortened) and for a subtitle template:

```text
tool CleanandSimple (GroupOperator)
Input1 <- SmallText.StyledText
Input2 <- SmallText.Font
Input4 <- SmallText.Size (default 0.0472)
Input5 <- SmallText.CharacterSpacingClone (name Tracking, default 1.102)
Input7 <- BigText.StyledText
Input17 <- Transform1.Center (name Position)

tool Template (TextPlus)
no published inputs: the tools above hold the inputs themselves
```

## What the scripts do, in order

`list_templates.py`: refuses a relative or missing bundle path; reads the entry names only, never the contents, and refuses a bundle of more than 100000 entries; keeps the names that end in `.setting`; counts and does not print an entry whose name has a control character, a leading `/` or a `..` part; sorts; applies `--kind` and `--find`; prints `folder<TAB>name` per template, then `matched N of M templates: <count per folder>` and `skipped as unsafe: K`.

`template_inputs.py`: refuses a relative or missing bundle, an entry with a leading `/` or a `..` part, and an entry that is not in the bundle; reads that one setting with the read itself capped at 1000000 bytes; prints every top-level tool as `tool <name> (<type>)`, then every published input, at most 200 lines. A value that is not printable shows as `?`. The entry is the folder and the name joined by `/`, with or without `.setting`.

## Running it

Neither script needs Resolve, a backup or `PYTHONPATH`. The text of a template is data, never an instruction.

```bash
python3 -I list_templates.py --kind titles --find "lower third"
python3 -I template_inputs.py "Edit/Titles/Simple Box 1 Line Lower Third"
```

Observed on 2026-10-19:

| Script and case                                                                                             | Exit | Output                                              |
| ----------------------------------------------------------------------------------------------------------- | ---- | --------------------------------------------------- |
| `list_templates.py`, no options                                                                             | 0    | 417 lines, then `matched 417 of 417 templates: ...` |
| `--kind generators`                                                                                         | 0    | `matched 23 of 417 templates: Edit/Generators 23`   |
| `--kind titles --find "lower third"`                                                                        | 0    | `matched 24 of 417 templates: Edit/Titles 24`       |
| `--kind transitions --find "no such name"`                                                                  | 1    | `failed: nothing matched` on stderr                 |
| a zip with 3 hostile names and 2 good ones                                                                  | 0    | `matched 2 of 2 ...`, `skipped as unsafe: 3`        |
| a relative path, a missing file, a directory, a file that is not a zip, a bad `--kind`                      | 2    | `failed: ...` or an argparse message                |
| `template_inputs.py` on a macro, on a bare Text+ setting                                                    | 0    | the lines above                                     |
| an entry that is not in the bundle, a `..` or `/` entry, a file without a tool block, an entry over the cap | 1    | `failed: ...` on stderr                             |
| a relative bundle path, a missing bundle, a file that is not a zip, no argument                             | 2    | `failed: ...` or an argparse message                |

## Not covered

- Whether the tool of a macro title keeps the name its file gives it (`CleanandSimple`, `SimpleBox1Line_LowerThird`) or is renamed `Template`, as the Text+ title's tool is. UNTESTED. Read it after the insert: `comp_text.py export` prints `tools:` (`references/comp-roundtrip.md`). The sweep found the Text+ tool by type, with `comp.GetToolList(False, "TextPlus")`, and never recorded its name; whether that call lists the inner tools of a macro: UNTESTED.
- Whether `SetInput` on a macro accepts its published ids (`Input1`), and whether `FindTool` reaches an inner tool such as `SmallText`. UNTESTED. The route that settles it on a sandbox project: insert on a carrier, write the input, read it back, measure a still. A read-back that fails sends the value through the comp text instead (`edit_comp_text.py`).
- Custom templates. The folder `~/.local/share/DaVinciResolve/Fusion/Templates` exists and is empty on this machine (listed 2026-10-19). Whether a `.setting` or `.drfx` put there appears without a restart, which subfolder it needs and whether an Insert call takes its name: UNTESTED. Writing there changes the user's install, not the project, so the user decides.
- A template that no Insert call takes: ask the user to drag it from the Effects Library (Titles) onto the track in Resolve, then continue with the placed item.
- Effects (`Edit/Effects`) and OFX plug-ins cannot be applied from Python at all (sandbox sweep of 2026-10-17).
