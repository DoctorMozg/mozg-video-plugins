"""The seal: `tail.provenance` made from the files on disk and the tools in use."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from dramakit.check_cli import package_script_path
from dramakit.footage_files import Unhashable, digest_of
from dramakit.package import Package
from dramakit.package_chain import SCRIPT_INPUT
from dramakit.package_edit import PackageFile, read_package_file, with_members, write_package_file
from dramakit.package_files import named_files
from dramakit.package_loader import read_package
from dramakit.stages import Needs, member_at, needs_through, stage_named
from dramakit.text import counted, one_line
from dramakit.toolchain import Toolchain

LOG = logging.getLogger(__name__)

# The seal is the last thing written: the package is whole but for the provenance when it is made.
SEAL_NEEDS: Needs = needs_through(stage_named("audio"))

# How much of the doctrine hash a line of text spells out; the JSON has all of it.
_SHOWN = 12


class Outcome(Enum):
    SEALED = "sealed"
    UNCHANGED = "unchanged"
    REFUSED = "refused"


@dataclass(frozen=True)
class Seal:
    """The four members of the provenance, and the files that stop them from being made."""

    doctrine_hash: str
    profile_revs: dict[str, str]
    tool_versions: dict[str, str]
    input_hashes: dict[str, str]
    problems: tuple[str, ...] = ()

    @property
    def provenance(self) -> dict[str, object]:
        return {
            "doctrine_hash": self.doctrine_hash,
            "profile_revs": self.profile_revs,
            "tool_versions": self.tool_versions,
            "input_hashes": self.input_hashes,
        }


@dataclass(frozen=True)
class SealReport:
    package_id: str
    file: str
    seal: Seal
    outcome: Outcome
    # False where the file had a layout that json cannot write again, so it is now in the usual one.
    layout_kept: bool = True

    def text(self) -> str:
        seal = self.seal
        package_id = one_line(self.package_id)
        if self.outcome is Outcome.REFUSED:
            count = counted(len(seal.problems), "file")
            lines = [f"{package_id}: cannot seal, {count} cannot be hashed:"]
            lines += [f"  {one_line(problem)}" for problem in seal.problems]
            return "\n".join([*lines, "nothing is written"])
        recorded = (
            f"{counted(len(seal.input_hashes), 'input hash', 'input hashes')}, "
            f"{counted(len(seal.profile_revs), 'profile revision')}, "
            f"doctrine {seal.doctrine_hash[:_SHOWN]}..."
        )
        if self.outcome is Outcome.UNCHANGED:
            return f"{package_id}: the provenance already holds this seal ({recorded})"
        text = f"{package_id}: sealed tail.provenance ({recorded})"
        if self.layout_kept:
            return text
        note = (
            f"note: {one_line(self.file)} is now in the usual layout; json cannot write its old one"
        )
        return f"{text}\n{note}"

    def as_dict(self) -> dict[str, object]:
        return {
            "package_id": self.package_id,
            "outcome": self.outcome.value,
            "provenance": self.seal.provenance,
            "problems": list(self.seal.problems),
            "layout_kept": self.layout_kept,
        }


def seal_package(path: Path, toolchain: Toolchain) -> SealReport:
    """Writes `tail.provenance` of the package file at `path`; nothing else in the file changes."""
    file = read_package_file(path)
    package = read_package(file.document, str(path), needs=SEAL_NEEDS)
    seal = make_seal(package, path, toolchain)
    if seal.problems:
        LOG.warning(
            "%s: %d files cannot be hashed, so no seal is written", path, len(seal.problems)
        )
        return SealReport(package.package_id, path.name, seal, Outcome.REFUSED)
    if _recorded(file) == seal.provenance:
        LOG.info("%s: the provenance already holds this seal", path)
        return SealReport(package.package_id, path.name, seal, Outcome.UNCHANGED)
    kept = write_package_file(file, sealed_document(file.document, seal.provenance))
    LOG.info("%s: sealed with %d input hashes", path, len(seal.input_hashes))
    return SealReport(package.package_id, path.name, seal, Outcome.SEALED, kept)


def make_seal(package: Package, package_file: Path, toolchain: Toolchain) -> Seal:
    """Hashes the script and every file the package names; a name used twice is hashed once."""
    inputs = [(SCRIPT_INPUT, "script.file", package_script_path(package_file, package))]
    inputs += [
        (each.name, each.where, package_file.parent / each.name) for each in named_files(package)
    ]
    hashes: dict[str, str] = {}
    problems: list[str] = []
    seen: set[str] = set()
    for name, where, path in inputs:
        if name in seen:
            continue
        seen.add(name)
        try:
            hashes[name] = digest_of(path)
        except Unhashable as error:
            problems.append(f"{where}: {name} {error}")
    brief = package.brief
    named = {
        "structure_template": brief.structure_template,
        "generator_profile": brief.generator_profile,
        "voice_profile": brief.voice_profile,
        "image_profile": brief.image_profile,
        "music_profile": brief.music_profile,
    }
    return Seal(
        doctrine_hash=toolchain.doctrine_hash,
        profile_revs={key: ref for key, ref in named.items() if ref is not None},
        tool_versions=dict(toolchain.versions),
        input_hashes=hashes,
        problems=tuple(problems),
    )


def is_sealed(document: Mapping[str, object]) -> bool:
    """Whether the package holds a provenance; an empty one, made beside the findings, is none."""
    return bool(member_at(document, "tail.provenance"))


def _recorded(file: PackageFile) -> object:
    tail = file.document.get("tail")
    return tail.get("provenance") if isinstance(tail, dict) else None


def sealed_document(
    document: Mapping[str, object], provenance: dict[str, object]
) -> dict[str, object]:
    """The document with the provenance set; a file with no tail gets one without findings."""
    tail = document.get("tail")
    held = tail if isinstance(tail, dict) else {"findings": []}
    return with_members(document, {"tail": with_members(held, {"provenance": provenance})})
