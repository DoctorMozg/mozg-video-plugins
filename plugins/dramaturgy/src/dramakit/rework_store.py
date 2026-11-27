"""A rework in progress: the files of every layer kept before the change, so that rejecting puts
each one back. The record lives beside the package, in rework/<id>/."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from dramakit.atomic_write import write_text_atomically
from dramakit.errors import DramaError
from dramakit.package_folder import path_below
from dramakit.strict_json import read_json_file

LOG = logging.getLogger(__name__)

REWORK = "rework"
EXPORT = "export"
META = "meta.json"
OPEN, APPROVED, REJECTED = "open", "approved", "rejected"
_ID = re.compile(r"r(\d+)")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _script_name(package_file: Path) -> str | None:
    """The script file the package names, as the package gives it; None when it names none."""
    try:
        text = package_file.read_text(encoding="utf-8")
        script = json.loads(text).get("script")
    except (OSError, ValueError) as error:
        raise DramaError(f"cannot read the package {package_file}: {error}") from error
    name = script.get("file") if isinstance(script, dict) else None
    return name if isinstance(name, str) else None


def _layer_files(package_file: Path, script: str | None) -> list[Path]:
    """The files a rework may change: what lies beside the package file, and the script."""
    folder = package_file.parent
    found = {each for each in folder.iterdir() if each.is_file() and not each.name.startswith(".")}
    if script is not None:
        named = path_below(package_file, script, "script.file")
        if named.is_file():
            found.add(named)
    return sorted(found)


def _exports(folder: Path) -> list[str]:
    where = folder / EXPORT
    return sorted(each.name for each in where.iterdir() if each.is_dir()) if where.is_dir() else []


@dataclass(frozen=True)
class Rework:
    """One rework, read from its record."""

    package_file: Path
    id: str
    meta: dict[str, object]

    @property
    def folder(self) -> Path:
        return self.package_file.parent / REWORK / self.id

    @property
    def status(self) -> str:
        return str(self.meta["status"])

    def kept(self, relative: str) -> Path:
        return self.folder / "before" / relative

    def new_exports(self) -> list[str]:
        before = self.meta["exports_before"]
        assert isinstance(before, list)
        return [name for name in _exports(self.package_file.parent) if name not in before]

    def save(self) -> None:
        write_text_atomically(self.folder / META, json.dumps(self.meta, indent=2) + "\n")


def _read(package_file: Path, rework_id: str) -> Rework:
    meta = read_json_file(package_file.parent / REWORK / rework_id / META, "the rework record")
    if not isinstance(meta, dict) or meta.get("status") not in (OPEN, APPROVED, REJECTED):
        raise DramaError(f"the record of rework {rework_id} is not one this tool wrote")
    return Rework(package_file, rework_id, meta)


def all_reworks(package_file: Path) -> list[Rework]:
    where = package_file.parent / REWORK
    names = (
        [each.name for each in where.iterdir() if _ID.fullmatch(each.name)]
        if where.is_dir()
        else []
    )
    return [_read(package_file, name) for name in sorted(names, key=lambda n: int(n[1:]))]


def open_rework(package_file: Path) -> Rework:
    """The rework still awaiting its decision; none open is refused."""
    found = [each for each in all_reworks(package_file) if each.status == OPEN]
    if not found:
        raise DramaError(f"no rework is open for {package_file}; start one with `rework begin`")
    return found[0]


def begin(package_file: Path, change: str, started_at: str) -> Rework:
    """Keeps every layer file as it is and opens the rework; one is open at a time."""
    if not change.strip():
        raise ValueError("a rework needs the change in words, got blank text")
    package_file = package_file.resolve()
    open_now = [each.id for each in all_reworks(package_file) if each.status == OPEN]
    if open_now:
        raise DramaError(f"rework {open_now[0]} is still open: approve or reject it first")
    number = max((int(each.id[1:]) for each in all_reworks(package_file)), default=0) + 1
    script = _script_name(package_file)
    files = _layer_files(package_file, script)
    folder = package_file.parent
    meta: dict[str, object] = {
        "id": f"r{number}",
        "change": change.strip(),
        "status": OPEN,
        "started_at": started_at,
        "script": script,
        "files": {each.relative_to(folder).as_posix(): _sha(each) for each in files},
        "exports_before": _exports(folder),
    }
    rework = Rework(package_file, f"r{number}", meta)
    for each in files:
        target = rework.kept(each.relative_to(folder).as_posix())
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(each, target)
    rework.save()
    LOG.info("rework %s opened: %d files kept", rework.id, len(files))
    return rework


def approve(rework: Rework, decided_at: str) -> None:
    _decide(rework, APPROVED, decided_at)


def reject(rework: Rework, decided_at: str) -> list[str]:
    """Puts every kept file back and moves aside what the rework added; returns what was moved."""
    folder = rework.package_file.parent
    files = rework.meta["files"]
    assert isinstance(files, dict)
    aside = rework.folder / "rejected"
    moved: list[str] = []
    named = _script_name(rework.package_file)
    now = {each.relative_to(folder).as_posix() for each in _layer_files(rework.package_file, named)}
    for relative in sorted(now - set(files)):
        _move(folder / relative, aside / relative)
        moved.append(relative)
    for name in rework.new_exports():
        _move(folder / EXPORT / name, aside / EXPORT / name)
        moved.append(f"{EXPORT}/{name}")
    for relative, digest in files.items():
        target = folder / relative
        shutil.copy2(rework.kept(relative), target)
        if _sha(target) != digest:
            raise DramaError(f"{target} does not match its kept copy after the restore")
    _decide(rework, REJECTED, decided_at)
    LOG.info("rework %s rejected: %d restored, %d moved", rework.id, len(files), len(moved))
    return moved


def _move(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(source), str(target))


def _decide(rework: Rework, status: str, decided_at: str) -> None:
    rework.meta["status"] = status
    rework.meta["decided_at"] = decided_at
    rework.save()
