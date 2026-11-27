# Fusion comps as text

<!-- toc:start -->

## Contents

- What the exported text looks like
- Keyframes in the text
- The value editor
- Running it
- Not covered

<!-- toc:end -->

A Fusion comp exports as a plain text file. That is the one way to read a whole comp in a single look, to diff two runs, and to change a value without a live tool handle. Moving the file in and out of Resolve is in `references/comp-roundtrip.md`.

Provenance: sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10), Linux. The sweep exported a comp it had built, 3866 characters. The reel exported the comp of every carrier title (2026-10-18) and kept them. `edit_comp_text.py` needs no Resolve and ran for real on 2026-10-19, on the sweep's comp and on the reel's.

## What the exported text looks like

The sweep's comp, every line shown as written; `...` marks lines left out:

```text
Composition {
	CurrentTime = 0,
	RenderRange = { 0, 88 },
	GlobalRange = { 0, 2183 },
	...
	Tools = {
		MediaIn1 = Loader {
			...
		},
		Background1 = Background {
			Inputs = {
				GlobalOut = Input { Value = 2183, },
				Width = Input { Value = 1080, },
				Height = Input { Value = 1920, },
				UseFrameFormatSettings = Input { Value = 1, },
				["Gamut.SLogVersion"] = Input { Value = FuID { "SLog2" }, },
				TopLeftRed = Input { Value = 1, }
			},
		},
		Merge1 = Merge {
			Inputs = {
				Blend = Input { Value = 0.5, },
				Background = Input {
					SourceOp = "MediaIn1",
					Source = "Output",
				},
				Foreground = Input {
					SourceOp = "Background1",
					Source = "Output",
				},
				PerformDepthMerge = Input { Value = 0, }
			},
		},
		MediaOut1 = Saver {
			Inputs = {
				Index = Input { Value = "0", },
				Input = Input {
					SourceOp = "Merge1",
					Source = "Output",
				}
			},
		}
	},
```

- Class names differ from the registry ids that `GetAttrs()['TOOLS_RegID']` gives (`MediaIn1` is `MediaIn`, `MediaOut1` is `MediaOut`): the text calls them `Loader` and `Saver`. The tool names (`MediaIn1`, `Background1`) are the same on both sides.
- Tools sit two tabs deep under `Tools = {`. A macro keeps its inner tools deeper. Splines are listed at the same depth as tools.
- A plain value is `Name = Input { Value = x, }` on one line. The last input of a block has no comma after it. A name with a dot is written `["Gamut.SLogVersion"]`, and the editor below does not take such a name. A connection is a block with `SourceOp` (the tool) and `Source` (its output, normally `Output`). A point is `Value = { 0.5, 0.74 }`, as in the reel's title `Center`.
- The file holds machine paths: `MEDIA_PATH` and `Filename` of the clip, and a cache folder under `Prefs`. A comp that is shared, committed or pasted into a message shares them.
- A tool lists only some of its inputs: the `Merge1` above holds four. Which ones is not established (two comps read: this one and the reel's title comp, where `Enabled2` and `Enabled3` are listed and `Enabled1`, on by default, is not). An input that is absent cannot be changed by the editor below. Setting it live and exporting again should write it; UNTESTED.

## Keyframes in the text

An animated input has no `Value`. It points at a separate spline block (lines left out are marked `...`):

```text
Size = Input {
	SourceOp = "TitleSize",
	Source = "Value",
},
...
TitleSize = BezierSpline {
	...
	KeyFrames = {
		[0] = { 0.563865546218487, RH = { 3, 0.563865546218487 }, Flags = { Linear = true } },
		[9] = { 0.563865546218487, LH = { 6, 0.563865546218487 }, RH = { 10, 0.520728291316527 }, Flags = { Linear = true } },
		...
```

This is from the reel's overlay comp, where 31 splines drive 17 `Blend` and 14 `Size` inputs. The spline is named after the tool and the input (`TitleSize`, `TitleMergeBlend`). The number in `[ ]` is comp time, where frame 0 is the first frame of the item (`COMPN_RenderStart` read 0.0, `COMPN_RenderEnd` 59.0 on an item appended for 60 frames). Keys are written live with `fusion.animate` in `<plugin>/src/dvrkit/fusion.py`, which reads every key back (`<plugin>` is the plugin root as `SKILL.md` expands it in Core Process step 1). Numbers are written with up to 15 significant digits, so an old value for the editor is always copied from the file. Editing a key in the text is not offered by the editor below. UNTESTED.

## The value editor

Save as `edit_comp_text.py`. It never touches Resolve: it reads one exported comp, changes `name = Input { Value = old, }` inside exactly one tool block and writes a new file. The old value is part of the match, so a stale picture of the file fails instead of editing the wrong thing. A value is a number, a plain string without backslashes or quotes inside, or a list of numbers; anything else, such as `0, } os.execute`, is refused.

```python
"""Change one input of one tool in an exported Fusion .comp file and write a new file."""

import argparse
import re
import sys
from pathlib import Path

MAX_BYTES = 5_000_000
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
NUMBER = r"-?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
# A number, a plain string, or a list of numbers: no Lua can ride along in a value.
LITERAL = re.compile(rf'{NUMBER}|"[^"\\\x00-\x1f]*"|\{{ ?{NUMBER}(?:, ?{NUMBER})* ?\}}')


class EditError(Exception):
    """The edit is refused and nothing is written; the message says why."""


class UsageError(Exception):
    """A file cannot be read or written; the message says which and why."""


def literal(value: str, what: str) -> str:
    if LITERAL.fullmatch(value) is None:
        raise EditError(f"{what} {value!r} is not a number, a plain string or a list of numbers")
    return value


def closing_brace(text: str, open_at: int) -> int:
    """Offset of the brace that closes the one at open_at; braces inside strings are skipped."""
    depth, quoted, index = 0, False, open_at
    while index < len(text):
        char = text[index]
        if quoted:
            if char == "\\":
                index += 1
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return index
        index += 1
    raise EditError("the braces of the tool never close; the file is not a plain exported comp")


def edit_input(text: str, tool: str, name: str, old: str, new: str) -> str:
    """The text with `name = Input { Value = old, }` inside the one tool block changed to new."""
    for word, what in ((tool, "tool"), (name, "input")):
        if NAME.fullmatch(word) is None:
            raise EditError(f"the {what} name {word!r} is not a plain identifier")
    old, new = literal(old, "the old value"), literal(new, "the new value")
    heads = list(re.finditer(rf"^[ \t]*{tool} = [A-Za-z0-9_]+ \{{[ \t]*$", text, re.MULTILINE))
    if len(heads) != 1:
        raise EditError(f"{len(heads)} tools are named {tool!r}; exactly one is needed")
    start = heads[0].start() + heads[0].group(0).rindex("{")
    end = closing_brace(text, start) + 1
    wanted = f"{name} = Input {{ Value = {old}, }}"
    found = text[start:end].count(wanted)
    if found != 1:
        raise EditError(f"{found} copies of `{wanted}` inside {tool}; exactly one is needed")
    block = text[start:end].replace(wanted, f"{name} = Input {{ Value = {new}, }}")
    return text[:start] + block + text[end:]


def absolute_path(text: str) -> Path:
    path = Path(text)
    if not path.is_absolute():
        raise argparse.ArgumentTypeError(f"a path must be absolute, got {text!r}")
    return path


def read_source(path: Path) -> str:
    if not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise UsageError(f"{path} is not a file of at most {MAX_BYTES} bytes")
    return path.read_bytes().decode("utf-8")


def write_new(path: Path, text: str) -> None:
    """Creates the file or fails: an existing file is never touched."""
    try:
        with path.open("x", encoding="utf-8", newline="") as out:
            out.write(text)
    except OSError as error:
        raise UsageError(f"cannot create {path}: {error}") from error


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=absolute_path, help="the exported .comp")
    parser.add_argument("target", type=absolute_path, help="the new file; it must not exist")
    for word in ("tool", "input", "old", "new"):
        parser.add_argument(word)
    args = parser.parse_args(argv)
    try:
        text = read_source(args.source)
        edited = edit_input(text, args.tool, args.input, args.old, args.new)
        write_new(args.target, edited)
    except EditError as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    except (UsageError, OSError, UnicodeDecodeError) as error:
        print(f"failed: {error}", file=sys.stderr)
        return 2
    print(f"{args.tool}.{args.input}: {args.old} -> {args.new}, wrote {args.target}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
```

What it does, in order: refuses a relative path, an unreadable or non-UTF-8 file and a file over 5000000 bytes; refuses a tool name that is not an identifier, a name that matches no tool or several, and a value that is not a number, plain string or number list; refuses a pair that is not found exactly once inside the tool; writes the target with exclusive creation, so an existing file stays untouched.

## Running it

Neither a backup nor Resolve is needed, and the script uses the standard library only.

```bash
grep -n "Size = Input" /abs/new/title_a.comp
python3 -I edit_comp_text.py /abs/new/title_a.comp /abs/new/title_b.comp TitleText Size 0.07 0.09
```

The old value must equal the text of the file character for character, so it is read from the grep line first.

Exit status 0 done, 1 an edit refused, 2 a bad path or argument. Observed on 2026-10-19:

| Case                                                                                  | Exit | Output                                                                                                                       |
| ------------------------------------------------------------------------------------- | ---- | ---------------------------------------------------------------------------------------------------------------------------- |
| `Background1 TopLeftRed 1 0` on the sweep's comp                                      | 0    | the written file equals the sweep's edited comp byte for byte                                                                |
| `Template StyledText "Custom Title" "Next Title"` on the reel's grain comp            | 0    | `diff` shows that one line                                                                                                   |
| `Template Size 0.09 0.12` on the same comp                                            | 0    | one value changed                                                                                                            |
| a target that exists, a missing folder, a missing source, a source that is not UTF-8  | 2    | `failed: cannot create ...`, `failed: ... is not a file of at most 5000000 bytes`, `failed: 'utf-8' codec can't decode ...`  |
| a relative path, too few arguments                                                    | 2    | an argparse message                                                                                                          |
| a tool that does not exist, a name with a space, an old value that is not in the file | 1    | `failed: 0 tools are named ...`, `failed: the tool name ... is not a plain identifier`, `failed: 0 copies of ... inside ...` |
| `0, } os.execute` as the new value                                                    | 1    | `failed: the new value ... is not a number, a plain string or a list of numbers`                                             |
| `Size 0.5 0.6` on the title of the reel's overlay, where `Size` is animated           | 1    | `failed: 0 copies of ...`: an animated input has no `Value`                                                                  |
| the two-line text `"I'M GOING\nTO BE HERE."` as the old value                         | 1    | `failed: the old value ... is not a number, a plain string ...`                                                              |

A string value changes type without a word: `TopLeftRed 1 "red"` wrote a string where a number stood (exit 0). What Resolve does with such a file is UNTESTED.

## Not covered

- Strings with a backslash or a quote inside, such as a two-line `StyledText`: refused. Any edit of a key in a spline: not offered.
- Whether the picture follows an edited comp, and what Resolve does with a file whose types are wrong (`references/comp-roundtrip.md`).
- A comp that is not an export of this project (`references/limits.md`, 'Untrusted comps').
