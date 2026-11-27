"""The scan file `ffkit-scan/1`, one per source video, and the names `ffkit scan` gives its files.

Readers of the file are `ffkit reframe` and `ffkit beatfit`: fields may be added, never renamed.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ffkit.errors import FfkitError

SCHEMA = "ffkit-scan/1"
SCAN_SUFFIX = ".scan.json"
SHEETS_SUFFIX = ".sheets"


class ScanError(FfkitError):
    """A scan cannot be made or a scan file cannot be read; the message says why."""


@dataclass(frozen=True)
class ScanFile:
    source: str
    duration_s: float
    fps: float
    cuts: list[float]
    step_s: float
    motion: list[float]
    loudness_db: list[float]
    silences: list[dict[str, float]]
    peaks: list[dict[str, Any]]
    candidates: list[dict[str, Any]]
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        samples = {"step_s": self.step_s, "motion": self.motion, "loudness_db": self.loudness_db}
        samples |= self.extra.get("samples", {})
        top = {k: v for k, v in self.extra.items() if k != "samples"}
        return {
            "schema": SCHEMA,
            "source": self.source,
            "duration_s": self.duration_s,
            "fps": self.fps,
            "cuts": self.cuts,
            "samples": samples,
            "silences": self.silences,
            "peaks": self.peaks,
            "candidates": self.candidates,
            **top,
        }

    @classmethod
    def from_dict(cls, document: object) -> ScanFile:
        if not isinstance(document, dict):
            raise ScanError(f"a scan file is a JSON object, got {type(document).__name__}")
        if document.get("schema") != SCHEMA:
            raise ScanError(f"not a {SCHEMA} file: schema is {document.get('schema')!r}")
        try:
            samples = document["samples"]
            known = {"step_s", "motion", "loudness_db"}
            return cls(
                source=str(document["source"]),
                duration_s=float(document["duration_s"]),
                fps=float(document["fps"]),
                cuts=[float(t) for t in document["cuts"]],
                step_s=float(samples["step_s"]),
                motion=[float(x) for x in samples["motion"]],
                loudness_db=[float(x) for x in samples["loudness_db"]],
                silences=[dict(s) for s in document["silences"]],
                peaks=[dict(p) for p in document["peaks"]],
                candidates=[dict(c) for c in document["candidates"]],
                extra={
                    "samples": {k: v for k, v in samples.items() if k not in known},
                    **{
                        k: v
                        for k, v in document.items()
                        if k
                        not in {
                            "schema",
                            "source",
                            "duration_s",
                            "fps",
                            "cuts",
                            "samples",
                            "silences",
                            "peaks",
                            "candidates",
                        }
                    },
                },
            )
        except (KeyError, TypeError, ValueError) as error:
            raise ScanError(f"the scan file lacks or garbles a field: {error!r}") from error

    def write_new(self, path: Path) -> None:
        """Writes the file under `path`, which must not exist."""
        try:
            with path.open("x", encoding="utf-8") as handle:
                json.dump(self.to_dict(), handle, separators=(",", ":"))
                handle.write("\n")
        except FileExistsError as error:
            raise ScanError(f"{path} exists and is not overwritten") from error

    @classmethod
    def read(cls, path: Path) -> ScanFile:
        try:
            return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except OSError as error:
            raise ScanError(f"cannot read {path}: {error}") from error
        except ValueError as error:
            raise ScanError(f"{path} is not JSON: {error}") from error


@dataclass(frozen=True)
class ScanPaths:
    scan: Path
    sheets: Path


def choose_paths(folder: Path, name: str) -> ScanPaths:
    """The first of `name`, `name-r2`... of which neither the scan file nor the sheets exist."""
    if not name or "/" in name:
        raise ValueError(f"name must be a plain file name, got {name!r}")
    revision = 1
    while True:
        stem = name if revision == 1 else f"{name}-r{revision}"
        found = ScanPaths(folder / f"{stem}{SCAN_SUFFIX}", folder / f"{stem}{SHEETS_SUFFIX}")
        if not (os.path.lexists(found.scan) or os.path.lexists(found.sheets)):
            return found
        revision += 1
