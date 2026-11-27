"""The script fields of a package, filled from the Fountain file it names, and its anchors."""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from dramakit.budget_beats import beats_covered
from dramakit.catalog import Catalog
from dramakit.check_cli import read_script_file
from dramakit.findings import Issue
from dramakit.package_edit import (
    object_member,
    read_package_file,
    with_members,
    write_package_file,
)
from dramakit.package_loader import read_package
from dramakit.stages import SCRIPT_PART, Needs, require_parts
from dramakit.subject import Subject
from dramakit.text import counted, one_line

LOG = logging.getLogger(__name__)

# The fields are filled for a package whose beats are written and whose script file is named.
FILL_NEEDS: Needs = require_parts("brief", "script.beats", SCRIPT_PART)

# How much of the hash a line of text spells out; the JSON has all of it.
_SHOWN = 12


@dataclass(frozen=True)
class Fill:
    package_id: str
    script_file: str
    sha256: str
    words: int
    # The fields (`sha256`, `words`) whose value was not already the one the file gives.
    changed: tuple[str, ...]
    beats: int
    anchor_issues: tuple[Issue, ...]
    # False where the file had a layout that json cannot write again, so it is now the usual one.
    layout_kept: bool = True

    def text(self) -> str:
        package_id, script = one_line(self.package_id), one_line(self.script_file)
        if self.changed:
            fields = " and ".join(f"script.{name}" for name in self.changed)
            recorded = f"sha256 {self.sha256[:_SHOWN]}..., {self.words} words"
            lines = [f"{package_id}: filled {fields} ({recorded})"]
        else:
            lines = [f"{package_id}: script.sha256 and script.words already match the script"]
        if not self.layout_kept:
            lines.append(
                "note: the package file is now in the usual layout; json cannot write its old one"
            )
        beats = counted(self.beats, "beat")
        if self.anchor_issues:
            count = counted(len(self.anchor_issues), "anchor")
            lines.append(f"{count} of {beats} do not fit {script}:")
            lines += [f"  {issue.path}: {one_line(issue.message)}" for issue in self.anchor_issues]
        elif self.beats == 0:
            lines.append("anchors: the package lists no beats")
        else:
            lines.append(f"anchors: all {beats} are found in {script}, in order")
        return "\n".join(lines)

    def as_dict(self) -> dict[str, object]:
        return {
            "package_id": self.package_id,
            "script_file": self.script_file,
            "sha256": self.sha256,
            "words": self.words,
            "changed": list(self.changed),
            "layout_kept": self.layout_kept,
            "beats": self.beats,
            "anchor_problems": [
                {"path": issue.path, "message": issue.message} for issue in self.anchor_issues
            ],
        }


def fill_script(path: Path, catalog: Callable[[], Catalog]) -> Fill:
    """Sets `script.sha256` and `script.words` from the script file, changing nothing else in the
    package file, and checks the anchors; the fields are written whether or not the anchors fit.
    """
    file = read_package_file(path)
    package = read_package(file.document, str(path), needs=FILL_NEEDS)
    script, data = read_script_file(path, package)
    sha256, words = hashlib.sha256(data).hexdigest(), script.words
    held = object_member(file.document, "script")
    changed = tuple(
        name for name, value in (("sha256", sha256), ("words", words)) if held.get(name) != value
    )
    kept = True
    if changed:
        filled = with_members(held, {"sha256": sha256}, after="file")
        filled = with_members(filled, {"words": words}, after="sha256")
        kept = write_package_file(file, with_members(file.document, {"script": filled}))
    LOG.info("%s: filled %s", path, ", ".join(changed) or "nothing, the fields were right")
    issues = beats_covered(Subject(package, script, catalog())) if package.script.beats else []
    return Fill(
        package_id=package.package_id,
        script_file=package.script.file,
        sha256=sha256,
        words=words,
        changed=changed,
        beats=len(package.script.beats),
        anchor_issues=tuple(issues),
        layout_kept=kept,
    )
