# Reading and editing a DRX offline

<!-- toc:start -->

## Contents

- When to edit a DRX
- How a body is built
- The script
- Running it
- Why the frame header matters
- Not covered

<!-- toc:end -->

Provenance: sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10). The figures below were re-read from the DRX files of two sweep runs on 2026-10-19.

## When to edit a DRX

`SetCDL` sets slope, offset, power and saturation in one call and is the route for those values (`choose-method.md`). Editing a DRX is documented because the sweep proved it, not because it is the first choice: of the 14 float parameters in the grade of a CDL clip only the three slope ids are identified, so the one edit with a known meaning changes what `SetCDL` changes already. The script has two real uses.

- **Reading a grade**: `show` lists every float parameter in a DRX the user exported. A parameter that is not identified can be found by the user changing one control in the Color page, exporting a DRX before and after (`drx-grades.md`) and comparing the two `show` listings; the id whose value moved belongs to that control. No id beyond the slope was found this way yet.
- **Authoring a number** for an identified id, once there is one that `SetCDL` cannot reach.

A grade edited offline reaches Resolve only through `apply_grade.py --drx` (`apply-grade.md`), and the picture decides whether Resolve took it.

## How a body is built

The sweep's DRX of a one-node clip with the CDL slope `1.3 1.0 0.7` (offset `0 0 0`, power `1 1 1`, saturation `1.0`) held two `<Body>` blobs, `<VerType>` 0 and 1 (re-read 2026-10-19):

| Part                   | Measured                                                                                                                            |
| ---------------------- | ----------------------------------------------------------------------------------------------------------------------------------- |
| Blob                   | Hex text: the byte `0x81`, then a zstd frame (magic `28 b5 2f fd`) that holds a protobuf message                                    |
| Parameter              | Field 3 of the message holds `{1: id, 2: {1: fixed32}}`; the fixed32 is a little-endian float                                       |
| Body of VerType 0      | 14 float parameters, 266 bytes with the `0x81` byte. Frame header descriptor `0x60`                                                 |
| Body of VerType 1      | No float parameter, 130 bytes. Frame header descriptor `0x20`                                                                       |
| Slope red, green, blue | The ids 100663325, 100663326, 100663327 hold 1.3, 1.0, 0.7. Found by exporting a known CDL on 2026-10-17                            |
| The other 11 ids       | 100663301 (1.0), 100663320 to 100663322 (0), 100663330 to 100663332 (0), 100663421 to 100663423 (0), 2248146955 (0): not identified |

Which id holds what is not known beyond the slope; the script prints the number and names only the slope.

## The script

Checked offline on 2026-10-19: `ruff check`, `ruff format --check` and `mypy --strict` pass, and the plugin's guard scanner finds nothing, because the script names no Resolve call. It never touches Resolve, so it needs no connection and no backup. It needs the `zstd` command line tool (installed here; without it the script stops with "the zstd tool is not installed", observed with an empty `PATH`) and nothing but the standard library, so `python3 -B` runs it with no `PYTHONPATH`.

It ran for real on the DRX that Resolve wrote in the sweep. `show` listed 14 float parameters in body 1 with the three slope ids named, and none in body 2. `set ... 100663325=0.5 100663327=0.8` wrote a new file; `show` of it read 0.5, 1 and 0.8, and the frame header descriptors of both bodies were `0x60` and `0x20` again. Observed exit statuses on 2026-10-19: no arguments, an unknown command, `show` without a file, and `set` without OUT or without a pair 2; a relative path 1; a missing file 1; a PNG instead of a DRX 1 ("is not text"); a text file 1 ("has no `<Body>` blob"); a relative target 1; an unknown id 1 (the message lists the ids the body has); a pair that is not `ID=VALUE` 1; `nan` and `inf` 1; `1e39` 1 ("does not fit a 32-bit float"); a target that exists 1; the happy `set` 0; `show` with `zstd` missing from `PATH` 1.

```python
"""Reads and edits the float parameters of a DRX grade file: XML around zstd-packed protobuf."""

from __future__ import annotations

import math
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

# The tempered dot keeps a version without a body from borrowing the next version's blob.
BODY_PATTERN = re.compile(
    r"<VerType>(\d+)</VerType>(?:(?!<VerType>).)*?<Body>([0-9a-f]+)</Body>", re.DOTALL
)
# Found by exporting a known CDL (slope 1.3 1.0 0.7) on 2026-10-17; the other ids are unidentified.
SLOPE_IDS = {100663325: "slope red", 100663326: "slope green", 100663327: "slope blue"}
ZSTD_TIMEOUT_S = 30
USAGE = """usage:
  drx_params.py show FILE.drx
  drx_params.py set FILE.drx OUT.drx ID=VALUE [ID=VALUE ...]"""


@dataclass
class Field:
    """One protobuf field; a length-delimited value is a message only when it parses as one."""

    number: int
    wire: int
    value: int | bytes | list[Field]


def read_varint(data: bytes, position: int) -> tuple[int, int]:
    value, shift = 0, 0
    while True:
        byte = data[position]
        position += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, position
        shift += 7


def write_varint(value: int) -> bytes:
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        out.append(byte | (0x80 if value else 0))
        if not value:
            return bytes(out)


def parse_message(data: bytes) -> list[Field] | None:
    """None when the bytes are not a well-formed message."""
    fields: list[Field] = []
    position = 0
    try:
        while position < len(data):
            key, position = read_varint(data, position)
            number, wire = key >> 3, key & 7
            if number == 0:
                return None
            if wire == 0:
                value, position = read_varint(data, position)
                fields.append(Field(number, wire, value))
            elif wire in (1, 5):
                size = 8 if wire == 1 else 4
                if position + size > len(data):
                    return None
                fields.append(Field(number, wire, data[position : position + size]))
                position += size
            elif wire == 2:
                length, position = read_varint(data, position)
                if position + length > len(data):
                    return None
                chunk = data[position : position + length]
                position += length
                inner = parse_message(chunk) if chunk else None
                fields.append(Field(number, wire, chunk if inner is None else inner))
            else:
                return None
    except IndexError:
        return None
    return fields


def serialize(fields: list[Field]) -> bytes:
    out = bytearray()
    for field in fields:
        out += write_varint(field.number << 3 | field.wire)
        value = field.value
        if isinstance(value, int):
            out += write_varint(value)
        elif isinstance(value, bytes):
            out += value if field.wire in (1, 5) else write_varint(len(value)) + value
        else:
            chunk = serialize(value)
            out += write_varint(len(chunk)) + chunk
    return bytes(out)


def float_fields(fields: list[Field]) -> dict[int, Field]:
    """Each parameter id with its fixed32 field: field 3 holding {1: id, 2: {1: fixed32}}."""
    found: dict[int, Field] = {}
    for field in fields:
        inner = field.value
        if field.wire != 2 or not isinstance(inner, list):
            continue
        if field.number == 3 and len(inner) == 2 and (inner[0].number, inner[1].number) == (1, 2):
            identifier, payload = inner[0].value, inner[1].value
            is_float = isinstance(payload, list) and payload and payload[0].wire == 5
            if isinstance(identifier, int) and isinstance(payload, list) and is_float:
                found[identifier] = payload[0]
        found.update(float_fields(inner))
    return found


def float_value(field: Field) -> float:
    if not isinstance(field.value, bytes) or len(field.value) != 4:
        raise ValueError("a float parameter must hold four bytes")
    return float(struct.unpack("<f", field.value)[0])


def float_params(fields: list[Field]) -> dict[int, float]:
    return {identifier: float_value(field) for identifier, field in float_fields(fields).items()}


def patch_floats(fields: list[Field], changes: dict[int, float]) -> None:
    """Overwrites the float of each id in place; an id the body lacks is an error, not a no-op."""
    found = float_fields(fields)
    missing = sorted(set(changes) - set(found))
    if missing:
        raise ValueError(f"the body has no float parameter {missing}; it has {sorted(found)}")
    for identifier, value in changes.items():
        try:
            found[identifier].value = struct.pack("<f", value)
        except OverflowError as error:
            raise ValueError(f"{value} does not fit a 32-bit float") from error


def run_zstd(command: Sequence[str], data: bytes) -> bytes:
    try:
        done = subprocess.run(
            command, input=data, capture_output=True, check=True, timeout=ZSTD_TIMEOUT_S
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        raise ValueError(f"zstd failed: {error}") from error
    return done.stdout


def decode_body(hex_body: str) -> tuple[bytes, list[Field]]:
    raw = bytes.fromhex(hex_body)
    packed = run_zstd(["zstd", "-d", "-c"], raw[1:])
    fields = parse_message(packed)
    if fields is None or serialize(fields) != packed:
        raise ValueError("the body does not survive a parse and serialize round trip")
    return raw[:1], fields


def encode_body(prefix: bytes, fields: list[Field]) -> str:
    """Level 1, no checksum, to a file: a pipe changes the frame header and the edit is ignored."""
    with tempfile.TemporaryDirectory() as directory:
        source, packed = Path(directory) / "body.bin", Path(directory) / "body.zst"
        source.write_bytes(serialize(fields))
        command = ["zstd", "-1", "-q", "-f", "--no-check", str(source), "-o", str(packed)]
        run_zstd(command, b"")
        return (prefix + packed.read_bytes()).hex()


def frame_descriptor(hex_body: str) -> int:
    """The zstd frame header descriptor byte: it flags a content size and a checksum."""
    return bytes.fromhex(hex_body)[5]


def read_drx(path: Path) -> tuple[str, list[re.Match[str]]]:
    if not path.is_absolute():
        raise ValueError(f"{path} is not an absolute path")
    if not path.is_file():
        raise ValueError(f"{path} is not a file")
    if shutil.which("zstd") is None:
        raise ValueError("the zstd tool is not installed")
    try:
        text = path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as error:
        raise ValueError(f"{path.name} is not text; it is not a DRX written by Resolve") from error
    bodies = list(BODY_PATTERN.finditer(text))
    if not bodies:
        raise ValueError(f"{path.name} has no <Body> blob; it is not a DRX written by Resolve")
    return text, bodies


def show(path: Path) -> str:
    _, bodies = read_drx(path)
    lines = []
    for index, match in enumerate(bodies, start=1):
        params = float_params(decode_body(match.group(2))[1])
        lines.append(f"body {index} (VerType {match.group(1)}): {len(params)} float parameters")
        lines += [
            f"  {identifier} = {value:.6g}  {SLOPE_IDS.get(identifier, '')}".rstrip()
            for identifier, value in sorted(params.items())
        ]
    return "\n".join(lines)


def parse_changes(pairs: Sequence[str]) -> dict[int, float]:
    changes: dict[int, float] = {}
    for pair in pairs:
        identifier, _, value = pair.partition("=")
        if not identifier.isdigit() or not value:
            raise ValueError(f"{pair!r} is not ID=VALUE")
        number = float(value)
        if not math.isfinite(number):
            raise ValueError(f"{pair!r} is not a finite number")
        changes[int(identifier)] = number
    return changes


def patch_drx(source: Path, target: Path, changes: dict[int, float]) -> str:
    """Rewrites the first body only, as the live probe did; the XML around it stays as it was."""
    if not target.is_absolute():
        raise ValueError(f"{target} is not an absolute path")
    if target.exists():
        raise ValueError(
            f"{target} exists; pick a new name, an existing grade is never overwritten"
        )
    text, bodies = read_drx(source)
    first = bodies[0]
    prefix, fields = decode_body(first.group(2))
    before = float_params(fields)
    patch_floats(fields, changes)
    encoded = encode_body(prefix, fields)
    # One sweep run wrote a header with a checksum and no size, and Resolve ignored the edit.
    if frame_descriptor(encoded) != frame_descriptor(first.group(2)):
        raise ValueError("the re-encoded zstd frame header differs from Resolve's own")
    start, end = first.span(2)
    patched = text[:start] + encoded + text[end:]
    target.write_bytes(patched.encode("utf-8"))
    done = ", ".join(f"{i}: {before[i]:.6g} -> {changes[i]:.6g}" for i in sorted(changes))
    return f"wrote {target.name} (body 1 only, VerType {first.group(1)}): {done}"


def main(argv: Sequence[str]) -> int:
    command, *args = argv or [""]
    if command == "show" and len(args) == 1:
        print(show(Path(args[0])))
    elif command == "set" and len(args) >= 3:
        print(patch_drx(Path(args[0]), Path(args[1]), parse_changes(args[2:])))
    else:
        print(USAGE, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (ValueError, OSError) as error:
        print(f"failed: {error}", file=sys.stderr)
        sys.exit(1)
```

What it does, in order:

1. `show FILE` reads every `<Body>`, decodes each with `zstd -d`, parses the protobuf and checks that serialising it again gives back the same bytes, then prints the float parameters of each body.
1. `set FILE OUT ID=VALUE ...` does the same for the first body only, overwrites the floats of the given ids (an id that the body lacks is an error, never a no-op), packs the message again with `zstd -1 -q -f --no-check` through a file, refuses a frame whose header descriptor differs from the original's, and writes OUT with the XML around the body unchanged.
1. OUT must be a new absolute path: an existing file is never overwritten.

## Running it

```bash
python3 -B drx_params.py show /abs/volume/colour-drx/mine1_1.1.1.drx
python3 -B drx_params.py set /abs/volume/colour-drx/mine1_1.1.1.drx /abs/volume/colour-drx/mine1_edit1.drx 100663325=0.5 100663327=0.8
```

The edited file is then applied with `apply_grade.py --drx` (`apply-grade.md`). A value is stored as a 32-bit float: `1.3` is `1.29999995` in the file and `show` prints it as `1.3`. One run applied the edited file to a clip and white came out (128, 255, 205) where `255 x (0.5, 1.0, 0.8)` gives (128, 255, 204); `SetCDL` with the same numbers gave the same picture within the probe's 12 levels (5 of 5 read-backs passed). The DRX files of two runs lay under the Media Storage volume. Another run applied a file from a folder beside the sweep scripts that no longer exists, so whether `ApplyGradeFromDRX` reads a file outside the volume cannot be checked: keep the edited copy beside the original.

## Why the frame header matters

One run applied an edited DRX and Resolve answered True and ignored it: white stayed (255, 255, 255). Another run applied an edit of the same numbers and the picture followed. The edit code had changed between the two runs. The first packed the message through a pipe: a frame with a checksum and no content size, header descriptor `0x04` (re-read from the file on disk). The second packed through a file with `--no-check`: the header descriptor `0x60`, the same as Resolve's own frame. Checked on 2026-10-19 with zstd 1.5.5 on the exports of both runs: decoding each of the two bodies and encoding the plain message again with `zstd -1 -q -f --no-check` from a file gave the original frame byte for byte (265 and 129 bytes). The same call without `--no-check` gave frames four bytes longer (descriptors `0x64` and `0x24`), and a pipe (`zstd -1 -q -c`) gave frames with the descriptor `0x04` that differ (265 or 266 bytes, and 136). The header is therefore the suspected cause, not an isolated one: each run patched its own export, and no run applied both packings of the same message.

`drx_params.py set` encodes through a file and stops with "the re-encoded zstd frame header differs from Resolve's own" when the descriptor differs. Never swap the packing for a pipe or a library call without that check, and never trust the answer `True` of `ApplyGradeFromDRX`: the answer was `True` for the ignored file too.

## Not covered

UNTESTED, not measured in the sweep or in a live run:

- Any id besides the three slope ids, and what the 11 unidentified ids of a CDL grade do.
- A DRX of a clip with a LUT, with several nodes, or with windows, qualifiers or curves; a DRX with more than two bodies; the second body (VerType 1) as a place to edit.
- Adding a parameter that the file lacks, and the DRX of a clip that holds no CDL at all.
- A DRX from another Resolve build, and a DRX file outside the Media Storage volume as the input of `ApplyGradeFromDRX`.
- Applying an edited DRX to a clip other than the one it was exported from.
- A file written by `drx_params.py set` going through `ApplyGradeFromDRX` in Resolve. The sweep applied an edit made by its own probe; this script reproduced that frame header and the parameter values offline, but its files never went into Resolve.

Hand-offs: exporting the DRX is `drx-grades.md`; applying it is `apply-grade.md`; the proof by stills is `measure-stills.md`.
