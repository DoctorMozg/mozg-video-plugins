"""A bench for the dvr-manifest bind tests of one stem: a writer over stand-in sound files."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from bind_docs import FakeProber, entry_of, ledger_claim, sound_only, stand_in
from dvrkit.manifest_bind_io import PathBook, StreamingHasher, safe_resolve
from dvrkit.manifest_bind_judge import Evidence, FileClaim, JudgeTools, ShotJudge
from dvrkit.manifest_bind_ledger import LedgerEntry, LedgerFile
from dvrkit.manifest_bind_stems import BuiltStem, StemWriter
from dvrkit.probe import MediaFacts
from ledger_docs import Doc


@dataclass(frozen=True)
class Take:
    """One entry of the ledger for a stem: its state, its attempt and the sound file it has."""

    name: str | None = "voice.wav"
    state: str = "verified"
    attempt: int = 1
    facts: MediaFacts = field(default_factory=sound_only)
    error_kind: str | None = None


class StemBench:
    """A stem writer over real stand-in files and a prober that answers from a table."""

    def __init__(self, folder: Path, media_root: Path | None = None) -> None:
        self.folder = folder
        self.prober = FakeProber()
        self.judge = ShotJudge(JudgeTools(self.prober, StreamingHasher()))
        self.book = PathBook(folder, media_root)
        self.writer = StemWriter(self.judge, self.book)

    def evidence(self, *takes: Take) -> Evidence:
        """What the ledger says of a stem that has these takes, as the inventory would pile it."""
        claims: list[FileClaim] = []
        entries: list[LedgerEntry] = []
        for index, take in enumerate(takes):
            files: list[LedgerFile] = []
            if take.name is not None:
                path = stand_in(self.folder, take.name)
                self.prober.answer(take.name, take.facts)
                files.append(LedgerFile(safe_resolve(path), None))
            entry = entry_of(
                take.state,
                attempt=take.attempt,
                index=index,
                shot_id=None,
                files=files,
                error_kind=take.error_kind,
            )
            entries.append(entry)
            if entry.delivered:
                claims.extend(ledger_claim(file.path, entry) for file in files)
        return Evidence(tuple(claims), tuple(entries))

    def write(self, stem: Doc, *takes: Take) -> BuiltStem:
        return self.writer.write(stem, self.evidence(*takes))

    def written(self, stem: Doc, *takes: Take) -> Doc:
        """The stem document that results, which is what the manifest will say of it."""
        return self.write(stem, *takes).over(stem)
