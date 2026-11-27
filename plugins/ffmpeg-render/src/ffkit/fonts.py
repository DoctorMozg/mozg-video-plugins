"""The shipped font roster and the check that every font an ASS file names is one libass will find.

libass (no fontconfig fallback wanted) matches a requested name case-insensitively against the
family (name ID 1), full (ID 4) and PostScript (ID 6) names of the faces in the fonts folder, and
falls back to a system font without a word when nothing matches. This module makes that loud."""

from __future__ import annotations

import json
import logging
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from ffkit.errors import FfkitError, RenderError
from ffkit.fontfile import FontFace, font_files, read_faces
from ffkit.mediarun import ToolError, run_tool

LOG = logging.getLogger(__name__)

DATA = Path(__file__).resolve().parents[2] / "data"
FONTS_DIR = DATA / "fonts"
ROSTER_FILE = DATA / "font_roster.json"
# The baseline of the shipped roster: Cyrillic with yo, Latin, digits and guillemets.
REQUIRED_TEXT = (
    "".join(chr(code) for code in range(0x410, 0x450))
    + "Ёё"
    + "".join(chr(code) for code in range(0x41, 0x5B))
    + "".join(chr(code) for code in range(0x61, 0x7B))
    + "0123456789«»"
)
RENDER_TIMEOUT_S = 120
_FONTSELECT = re.compile(r"fontselect: \((?P<asked>.*), \d+, \d+\) -> (?P<path>.*), -?\d+, ")
_OVERRIDE = re.compile(r"\\fn([^\\}]*)")
SAMPLE_RATE = 10


class FontError(FfkitError):
    """A font name in an ASS file resolves to no font of the folder, or libass fell back."""


@dataclass(frozen=True)
class RosterFace:
    family: str
    weight: int
    fontname: str
    file: str
    roles: tuple[str, ...]
    rfn: bool
    modified: bool


@dataclass(frozen=True)
class Roster:
    faces: tuple[RosterFace, ...]
    commit: str

    def by_role(self) -> dict[str, list[RosterFace]]:
        grouped: dict[str, list[RosterFace]] = {}
        for face in self.faces:
            for role in face.roles:
                grouped.setdefault(role, []).append(face)
        return grouped


def load_roster(path: Path = ROSTER_FILE) -> Roster:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        faces = tuple(
            RosterFace(
                family=row["family"],
                weight=row["weight"],
                fontname=row["fontname"],
                file=row["file"],
                roles=tuple(row["roles"]),
                rfn=row["rfn"],
                modified=row["modified"]["instanced"] or row["modified"]["subset"],
            )
            for row in raw["faces"]
        )
        return Roster(faces, raw["source"]["commit"])
    except (OSError, ValueError, KeyError) as error:
        raise FontError(f"cannot read the font roster {path}: {error!r}") from error


def missing_codepoints(face: FontFace, text: str = REQUIRED_TEXT) -> list[str]:
    return [char for char in dict.fromkeys(text) if ord(char) not in face.codepoints]


def ass_font_names(ass_text: str) -> dict[str, list[str]]:
    """Each font name an ASS file asks for, with where it is asked: style names and line numbers."""
    names: dict[str, list[str]] = {}
    columns: list[str] = []
    for number, line in enumerate(ass_text.splitlines(), start=1):
        key, _, rest = line.partition(":")
        key = key.strip().lower()
        if key == "format" and "fontname" in rest.lower():
            columns = [column.strip().lower() for column in rest.split(",")]
        elif key == "style" and columns:
            cells = [cell.strip() for cell in rest.split(",", len(columns) - 1)]
            if len(cells) == len(columns):
                name = cells[columns.index("fontname")]
                names.setdefault(name, []).append(f"style {cells[columns.index('name')]}")
        elif key == "dialogue":
            for override in _OVERRIDE.findall(rest):
                if override.strip():
                    names.setdefault(override.strip(), []).append(f"line {number}")
    return names


class FontFolder:
    """The faces of a fonts folder, found by the names libass matches on."""

    def __init__(self, folder: Path) -> None:
        if not folder.is_dir():
            raise FontError(f"fonts folder not found: {folder}")
        self.folder = folder
        self._by_name: dict[str, list[Path]] = {}
        for path in font_files(folder):
            for face in read_faces(path):
                for name in face.names:
                    self._by_name.setdefault(name.lower(), []).append(path)

    def resolve(self, name: str) -> Path | None:
        found = self._by_name.get(name.lstrip("@").lower())
        return found[0] if found else None

    def check(self, ass_text: str) -> list[str]:
        """One message for every requested font that no face of the folder answers to."""
        problems = []
        for name, where in ass_font_names(ass_text).items():
            if self.resolve(name) is None:
                problems.append(f"font {name!r} ({', '.join(where[:3])}) is not in {self.folder}")
        return problems


def isolated_env(home: Path) -> dict[str, str]:
    """An environment for ffmpeg that hides the user's installed fonts from libass.

    A user font of the same family (a variable Montserrat, say) is chosen over the shipped static
    one and renders at its default weight; the guard reports exactly that."""
    return {"PATH": os.environ.get("PATH", ""), "HOME": str(home), "XDG_DATA_HOME": str(home)}


class FontGuard:
    """Renders an ASS file once, small, and reads which font file libass picked for each request."""

    def __init__(self, ffmpeg: str = "ffmpeg", env: Mapping[str, str] | None = None) -> None:
        self._ffmpeg = ffmpeg
        self._env = env

    def faces_used(self, ass: Path, fonts_dir: Path, seconds: float) -> dict[str, Path]:
        graph = f"ass={_escape(ass)}:fontsdir={_escape(fonts_dir)}"
        command = [self._ffmpeg, "-nostdin", "-v", "verbose", "-f", "lavfi", "-i"]
        command += [f"color=c=black:s=108x192:d={seconds:.2f}:r={SAMPLE_RATE}", "-vf", graph]
        command += ["-f", "null", "-"]
        try:
            report = run_tool(command, RENDER_TIMEOUT_S, env=self._env).stderr_text
        except ToolError as error:
            reason = error.stderr[-400:] if error.kind == "exit" else str(error)
            raise RenderError(f"font guard: ffmpeg failed on {ass}: {reason}") from error
        used = {}
        for found in _FONTSELECT.finditer(report):
            used[found["asked"]] = Path(found["path"])
        if not used:
            raise RenderError(
                "font guard: ffmpeg printed no fontselect line; this libass cannot be checked "
                "at render time, use the static check"
            )
        return used

    def problems(self, ass: Path, fonts_dir: Path, seconds: float) -> list[str]:
        root = fonts_dir.resolve()
        outside = []
        for asked, path in self.faces_used(ass, fonts_dir, seconds).items():
            # libass names a face it loaded from the fonts folder by PostScript name, with no
            # directory; a face from the system comes back as a file path.
            if path.parent != Path(".") and root not in path.resolve().parents:
                outside.append(f"font {asked!r} fell back to {path}, outside {fonts_dir}")
        return outside


def _escape(path: Path) -> str:
    return str(path).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def last_event_end_s(ass_text: str) -> float:
    ends = [
        _seconds(line.split(",", 3)[2])
        for line in ass_text.splitlines()
        if line.lower().startswith("dialogue:") and line.count(",") >= 9
    ]
    return max(ends, default=0.0) + 0.2


def _seconds(stamp: str) -> float:
    try:
        hours, minutes, seconds = stamp.strip().split(":")
        return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    except ValueError as error:
        raise FontError(f"not an ASS time: {stamp!r}") from error
