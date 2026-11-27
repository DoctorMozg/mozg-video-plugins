"""A bench for the dvr-manifest bind tests of one shot: a writer over stand-in files."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from pathlib import Path
from typing import cast

from bind_docs import FakeProber, stand_in
from dvrkit.manifest import ManifestChecker
from dvrkit.manifest_bind_io import PathBook, StreamingHasher
from dvrkit.manifest_bind_judge import (
    Evidence,
    FileClaim,
    JudgeTools,
    Outcome,
    ShotJudge,
    ShotSpec,
    Timeline,
)
from dvrkit.manifest_bind_ledger import LedgerEntry
from dvrkit.manifest_bind_shot import BuiltShot, ShotWriter
from dvrkit.probe import MediaFacts
from ledger_docs import Doc
from manifest_docs import manifest
from probe_docs import healthy_media

TIMELINE = Timeline(24, (1920, 1080))
PLACEHOLDER_NOTE = "planned_s is a 1 s placeholder: no clip says how long it runs."


def qc_codes(built: BuiltShot) -> list[str]:
    """The codes of the qc findings of a shot, in order."""
    return [str(item["code"]) for item in cast("list[Doc]", built.document.get("qc", []))]


def check_record(code: str, severity: str, evidence: str) -> Doc:
    """The QC record that bind writes for a finding of its own file check."""
    return {
        "code": code,
        "category": "technical",
        "severity": severity,
        "disposition": "open",
        "evidence": evidence,
        "source": "check",
        "decided_by": "none",
    }


def sha_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def picture_only(**changes: object) -> MediaFacts:
    return healthy_media(audio=None, audio_streams=0, **changes)


def spec_of(planned: Doc) -> ShotSpec:
    return ShotSpec.from_shot(planned)


class Bench:
    """A writer over real stand-in files and a prober that answers from a table."""

    def __init__(
        self, folder: Path, media_root: Path | None = None, scene_id: str = "main"
    ) -> None:
        self.folder = folder
        self.prober = FakeProber()
        self.judge = ShotJudge(JudgeTools(self.prober, StreamingHasher()))
        self.writer = ShotWriter(self.judge, TIMELINE, PathBook(folder, media_root), scene_id)

    def clip(self, name: str) -> Path:
        return stand_in(self.folder / "clips", name)

    def outcome(
        self, spec: ShotSpec, claims: Sequence[FileClaim] = (), entries: Sequence[LedgerEntry] = ()
    ) -> Outcome | None:
        return self.judge.judge(spec, Evidence(tuple(claims), tuple(entries)))

    def write(
        self,
        spec: ShotSpec,
        claims: Sequence[FileClaim] = (),
        entries: Sequence[LedgerEntry] = (),
        planned: Doc | None = None,
        order: int = 1,
    ) -> BuiltShot:
        return self.writer.write(order, spec, self.outcome(spec, claims, entries), planned)

    def write_plan(
        self, planned: Doc, claims: Sequence[FileClaim] = (), entries: Sequence[LedgerEntry] = ()
    ) -> BuiltShot:
        return self.write(spec_of(planned), claims, entries, planned)

    def passes(self, built: BuiltShot) -> bool:
        """True when the checker, looking at the files too, finds nothing wrong with the shot."""
        document = manifest([dict(built.document)])
        report = ManifestChecker.bundled().check_document(
            document, base=self.folder, verify_files=True
        )
        return not report.failed
