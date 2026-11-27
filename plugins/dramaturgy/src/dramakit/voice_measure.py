"""measured_duration_s of each narration line, read from the voiced files in a folder."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from dramakit.errors import DramaError, PackageError
from dramakit.media_probe import DurationProbe, ProbeUnavailable, UnreadableMedia, ffprobe_duration
from dramakit.package_edit import read_package_file, with_members, write_package_file
from dramakit.text import counted

LOG = logging.getLogger(__name__)

# A line's file is named by its id, so a raw take saved as `<id>-raw.mp3` is never picked up.
SPEECH_SUFFIXES = (".wav", ".mp3", ".flac", ".m4a", ".ogg", ".opus", ".aac")
_ROUNDING_DIGITS = 3


@dataclass(frozen=True)
class MeasureReport:
    """What a run did: the seconds written for each line, and the lines that had no file."""

    package: str
    measured: Mapping[str, float]
    missing: tuple[str, ...]

    def as_dict(self) -> dict[str, object]:
        return {"package": self.package, "measured": dict(self.measured), "missing": self.missing}

    def text(self) -> str:
        lines = [f"{self.package}: measured {counted(len(self.measured), 'narration line')}"]
        lines += [f"  {ident}: {seconds:g} s" for ident, seconds in self.measured.items()]
        if self.missing:
            lines.append(f"no voiced file in the folder for: {', '.join(self.missing)}")
        return "\n".join(lines)


def measure_voices(
    package_path: Path, folder: Path, probe: DurationProbe = ffprobe_duration
) -> MeasureReport:
    """Writes measured_duration_s into every narration line that has a file `<id>.<audio>` in
    `folder`; a line with no file keeps what it has and is listed. A file the probe cannot read
    refuses the run before anything is written.
    """
    if not folder.is_dir():
        raise DramaError(f"the voice folder {folder} is not a directory")
    package = read_package_file(package_path)
    lines = package.document.get("narration")
    if not isinstance(lines, list) or not lines:
        raise PackageError(f"{package_path} has no narration line to measure")
    measured: dict[str, float] = {}
    missing: list[str] = []
    updated: list[object] = []
    for entry in lines:
        ident = str(entry["id"]) if isinstance(entry, dict) and "id" in entry else None
        if ident is None:
            raise PackageError(f"a narration line of {package_path} has no id")
        file = _voice_file(folder, ident)
        if file is None:
            missing.append(ident)
            updated.append(entry)
            continue
        measured[ident] = _length(probe, file)
        updated.append({**entry, "measured_duration_s": measured[ident]})
    if measured:
        write_package_file(package, with_members(package.document, {"narration": updated}))
        LOG.info("measured %d of %d narration lines in %s", len(measured), len(lines), folder)
    if missing:
        LOG.warning("no voiced file in %s for %s", folder, ", ".join(missing))
    return MeasureReport(package_path.name, measured, tuple(missing))


def _voice_file(folder: Path, ident: str) -> Path | None:
    found = [folder / f"{ident}{suffix}" for suffix in SPEECH_SUFFIXES]
    found = [path for path in found if path.is_file()]
    if len(found) > 1:
        names = ", ".join(path.name for path in found)
        raise DramaError(f"the line {ident} has more than one voiced file in {folder}: {names}")
    return found[0] if found else None


def _length(probe: DurationProbe, file: Path) -> float:
    try:
        seconds = probe(file)
    except (UnreadableMedia, ProbeUnavailable) as error:
        raise DramaError(f"the voiced file {file} has no length to record: {error}") from error
    rounded = round(seconds, _ROUNDING_DIGITS)
    if rounded <= 0:
        raise DramaError(f"the voiced file {file} measures {seconds:g} s, so it holds no speech")
    return rounded
