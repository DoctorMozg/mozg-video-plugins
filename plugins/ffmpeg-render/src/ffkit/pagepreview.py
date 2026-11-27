"""`ffkit graphics still`: stills of a graphics page at chosen times, so a page is seen before the
long render. Standard library only; the browser work is GraphicsRenderer.sample."""

from __future__ import annotations

import argparse
import json
import logging
import shutil
import subprocess
from collections.abc import Callable, Mapping, Sequence
from fractions import Fraction
from pathlib import Path
from typing import Any, TextIO

from ffkit.compose import load_spec
from ffkit.errors import GraphicsError
from ffkit.graphics import GraphicsRenderer, PageJob, PageSample
from ffkit.templates import resolve_template, template_name

LOG = logging.getLogger(__name__)

# The rate only matters to a render; a still is taken at seconds.
STILL_RATE = Fraction(25)
SHEET_COLUMNS = 4
SHEET_CELL_WIDTH = 480
# A transparent page is laid on this grey in the sheet so white type stays visible.
SHEET_BACKDROP = "0x303030"
SHEET_TIMEOUT_S = 120.0


def parse_moments(text: str) -> list[float]:
    """Seconds from a comma list such as `0,3,6.5`."""
    found = []
    for part in text.split(","):
        try:
            moment = float(part)
        except ValueError:
            raise GraphicsError(f"--at takes seconds separated by commas, got {part!r}") from None
        if not moment >= 0:
            raise GraphicsError(f"--at times must be 0 or more, got {part!r}")
        found.append(moment)
    if not found:
        raise GraphicsError("--at needs at least one time")
    return found


def read_params(path: Path | None) -> dict[str, Any]:
    if path is None:
        return {}
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise GraphicsError(f"{path} cannot be read as JSON: {error}") from error
    if not isinstance(loaded, dict):
        raise GraphicsError(f"{path} must hold a JSON object, got {type(loaded).__name__}")
    return loaded


def page_job(
    page: str, size: tuple[int, int], params: Mapping[str, Any], base: Path | None = None
) -> tuple[PageJob, str]:
    """The job for an .html path (relative to `base`) or `template:NAME`, and a name for files."""
    name = template_name(page)
    if name is not None:
        made = resolve_template(name, dict(params))
        return PageJob(made.page, size, STILL_RATE, None, made.params, made.mounts), name
    path = Path(page).expanduser()
    if base is not None and not path.is_absolute():
        path = base / path
    return PageJob(path.resolve(), size, STILL_RATE, None, dict(params)), path.stem


def entries_for_shot(entries: Sequence[Mapping[str, Any]], shot: str) -> list[Mapping[str, Any]]:
    """The page entries of a graphics file that are placed on `shot`."""
    found = [each for each in entries if each.get("shot") == shot and "page" in each]
    if not found:
        have = sorted({str(each["shot"]) for each in entries if "shot" in each})
        raise GraphicsError(
            f"the graphics file has no page entry on shot {shot!r} (shots with entries: "
            f"{', '.join(have) or 'none'})"
        )
    return found


def entry_job(entry: Mapping[str, Any], size: tuple[int, int]) -> tuple[PageJob, str]:
    return page_job(entry["page"], size, entry.get("params") or {}, Path(entry["_base"]))


def sheet_argv(ffmpeg: str, count: int, size: tuple[int, int], out: Path) -> list[str]:
    columns = min(count, SHEET_COLUMNS)
    rows = -(-count // columns)
    width = SHEET_CELL_WIDTH
    height = max(2, round(size[1] * width / size[0] / 2) * 2)
    graph = (
        f"[1:v]format=rgba[p];[0:v][p]overlay=shortest=1,scale={width}:{height},"
        f"tile={columns}x{rows}:padding=4:color=black"
    )
    return [
        ffmpeg, "-nostdin", "-hide_banner", "-v", "error", "-y",
        "-f", "lavfi", "-i", f"color=c={SHEET_BACKDROP}:s={size[0]}x{size[1]}:r=1",
        "-f", "image2pipe", "-framerate", "1", "-c:v", "png", "-i", "-",
        "-filter_complex", graph, "-frames:v", "1", "-q:v", "3", str(out),
    ]  # fmt: skip


def write_stills(samples: Sequence[PageSample], folder: Path, name: str) -> list[Path]:
    """PNGs named `NAME_t003.000.png`; an existing file is refused before any is written."""
    targets = [folder / f"{name}_t{each.moment:07.3f}.png" for each in samples]
    taken = [path for path in targets if path.exists()]
    if taken:
        raise GraphicsError(f"{taken[0]} already exists; ffkit never overwrites a file")
    folder.mkdir(parents=True, exist_ok=True)
    for path, each in zip(targets, samples, strict=True):
        assert each.png is not None
        path.write_bytes(each.png)
    return targets


def write_sheet(
    samples: Sequence[PageSample], size: tuple[int, int], out: Path, ffmpeg: str | None = None
) -> None:
    program = ffmpeg or shutil.which("ffmpeg")
    if program is None:
        raise GraphicsError("ffmpeg is not on the PATH of this run")
    if out.exists():
        raise GraphicsError(f"{out} already exists; ffkit never overwrites a file")
    pngs = b"".join(each.png or b"" for each in samples)
    done = subprocess.run(
        sheet_argv(program, len(samples), size, out),
        input=pngs,
        capture_output=True,
        timeout=SHEET_TIMEOUT_S,
        check=False,
    )
    if done.returncode != 0:
        tail = done.stderr.decode(errors="replace").strip()[-1500:]
        raise GraphicsError(f"ffmpeg could not tile the sheet: {tail}")


def add_still_parser(
    commands: argparse._SubParsersAction[argparse.ArgumentParser],
    size_type: Callable[[str], tuple[int, int]],
) -> None:
    still = commands.add_parser("still", help="PNG stills of a page at chosen times")
    still.add_argument("page", nargs="?", help="an .html file, or template:NAME")
    still.add_argument("--graphics", type=Path, help="a graphics file; with --shot, its page")
    still.add_argument("--shot", help="the shot id of the graphics entry to show")
    still.add_argument("--size", type=size_type, required=True, help="WIDTHxHEIGHT")
    still.add_argument("--at", default="0", help="seconds into the page, e.g. 0,3,6.5 (default: 0)")
    still.add_argument("--params", type=Path, help="JSON file read by the page as window.__params")
    still.add_argument("--out", type=Path, required=True, help="folder for the new PNG files")
    still.add_argument("--sheet", action="store_true", help="also write one tiled JPEG")


def run_still(
    args: argparse.Namespace, out: TextIO, renderer: GraphicsRenderer | None = None
) -> int:
    moments = parse_moments(args.at)
    if (args.page is None) == (args.graphics is None):
        raise GraphicsError("give a PAGE, or --graphics FILE with --shot SID")
    if args.graphics is not None:
        if args.shot is None:
            raise GraphicsError("--graphics needs --shot SID")
        if args.params is not None:
            raise GraphicsError("--params does not go with --graphics: the entry has its own")
        jobs = [
            entry_job(each, args.size)
            for each in entries_for_shot(load_spec(args.graphics), args.shot)
        ]
    else:
        jobs = [page_job(args.page, args.size, read_params(args.params))]
    renderer = renderer or GraphicsRenderer()
    for index, (job, name) in enumerate(jobs, 1):
        label = name if len(jobs) == 1 else f"{name}-{index}"
        samples = renderer.sample(job, moments)
        for path in write_stills(samples, args.out, label):
            out.write(f"{path}\n")
        if args.sheet:
            sheet = args.out / f"{label}_sheet.jpg"
            write_sheet(samples, args.size, sheet)
            out.write(f"{sheet}\n")
    return 0
