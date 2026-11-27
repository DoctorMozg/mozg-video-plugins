"""A rig for the dvr-manifest bind tests: a binder over stand-in files, fakes and a fixed clock,
and the command line over the same tree.
"""

from __future__ import annotations

import io
import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NamedTuple, cast

from bind_docs import FakeProber, stand_in
from dvrkit.manifest import ManifestChecker
from dvrkit.manifest_bind import Binder, BindRequest, BindResult, BindTools
from dvrkit.manifest_bind_cli import execute_bind
from dvrkit.manifest_bind_inputs import DocumentChecker
from dvrkit.manifest_bind_io import StreamingHasher
from dvrkit.manifest_bind_project import ProjectOptions
from dvrkit.manifest_cli import PROG, build_parser
from ledger_docs import Doc

NOON = datetime(2026, 10, 21, 12, 0, tzinfo=UTC)
STAND_INS = "stand-in takes of a test"
# The options a bare folder needs on the command line, and the consent its stand-ins need.
SIZE = ("--size", "1920x1080", "--fps", "24")
UNJUDGED = ("--accept-unjudged", STAND_INS)


class Rig:
    """A binder over stand-in files, a fake prober and a fixed clock, in a temporary tree."""

    def __init__(self, root: Path, checker: DocumentChecker | None = None) -> None:
        self.inputs = root / "inputs"
        self.out_dir = root / "out"
        self.clips = self.out_dir / "clips"
        self.out_dir.mkdir()
        self.inputs.mkdir()
        self.prober = FakeProber()
        self.tools = BindTools(
            self.prober, StreamingHasher(), checker or ManifestChecker.bundled(), lambda: NOON
        )

    @property
    def out(self) -> Path:
        return self.out_dir / "manifest.json"

    def clip(self, name: str, data: bytes | None = None) -> Path:
        return stand_in(self.clips, name, data)

    def add(self, *names: str) -> None:
        for name in names:
            self.clip(name)

    def save(self, document: Doc, name: str) -> Path:
        path = self.inputs / name
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def request(
        self,
        skeleton: Doc | None = None,
        ledger: Doc | list[Doc] | None = None,
        folder: bool = True,
        **project: object,
    ) -> BindRequest:
        """A request for this tree; without a skeleton the project has a size and 24 fps.
        A list of ledgers is read in its order.
        """
        # The rig's takes are stand-ins nobody judged; a test of the refusal passes None.
        base = ProjectOptions(accept_unjudged=STAND_INS)
        base = replace(base, size=(1920, 1080), fps=24) if skeleton is None else base
        return BindRequest(
            self.out,
            None if skeleton is None else self.save(skeleton, "skeleton.json"),
            self.clips if folder and self.clips.exists() else None,
            self._ledgers(ledger),
            replace(base, **cast("dict[str, Any]", project)),
        )

    def _ledgers(self, ledger: Doc | list[Doc] | None) -> tuple[Path, ...]:
        """The ledgers saved as files; the first keeps the name a single one always had."""
        documents = [] if ledger is None else ledger if isinstance(ledger, list) else [ledger]
        return tuple(
            self.save(document, "ledger.json" if number == 1 else f"ledger_{number}.json")
            for number, document in enumerate(documents, start=1)
        )

    def bind(
        self,
        skeleton: Doc | None = None,
        ledger: Doc | list[Doc] | None = None,
        folder: bool = True,
        **project: object,
    ) -> BindResult:
        return Binder(self.tools).bind(self.request(skeleton, ledger, folder, **project))

    def manifest(self) -> Doc:
        return cast("Doc", json.loads(self.out.read_text(encoding="utf-8")))

    def shots(self) -> dict[str, Doc]:
        return {str(item["shot_id"]): item for item in cast("list[Doc]", self.manifest()["shots"])}

    def stems(self) -> dict[str, Doc]:
        found = cast("list[Doc]", self.manifest().get("stems", []))
        return {str(item["stem_id"]): item for item in found}

    def check_written(self) -> list[str]:
        """The codes of the failures that the checker finds in the written file, files included."""
        text = self.out.read_text(encoding="utf-8")
        report = ManifestChecker.bundled().check_text(text, base=self.out_dir, verify_files=True)
        return [finding.code for finding in report.findings if finding.level == "fail"]


class Run(NamedTuple):
    """The exit status of a command line run, and the text it wrote to each stream."""

    status: int
    out: str
    err: str


class Cli:
    """Runs `bind` through the real parser over the stand-in tree of a rig."""

    def __init__(self, rig: Rig) -> None:
        self.rig = rig

    @property
    def folder(self) -> str:
        return str(self.rig.clips)

    def run(self, *argv: str) -> Run:
        args = build_parser().parse_args(["bind", "--out", str(self.rig.out), *argv])
        out, err = io.StringIO(), io.StringIO()
        status = execute_bind(args, out, err, PROG, self.rig.tools)
        return Run(status, out.getvalue(), err.getvalue())

    def files(self, *extra: str) -> Run:
        """A run over the clips folder with a size and a rate given."""
        return self.run("--folder", self.folder, *SIZE, *UNJUDGED, *extra)

    def saved(self, document: Doc, name: str) -> str:
        return str(self.rig.save(document, name))
