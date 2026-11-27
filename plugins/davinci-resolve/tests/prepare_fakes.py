"""Stand-ins for the probe, the hasher and ffmpeg, which answer from tables and keep their calls."""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path

from dvrkit.prepare_apply import Applier
from dvrkit.prepare_ffmpeg import Conversion
from dvrkit.prepare_model import Plan, shown
from dvrkit.prepare_plan import Planner, PlanSettings
from dvrkit.prepare_report import PrepareReport, ReportItem
from dvrkit.prepare_select import Candidate, Selection
from dvrkit.probe import MediaFacts, ProbeError
from prepare_docs import CLIPS, made_copy, provider_clip


class FakeProber:
    """Answers a probe from a table of facts by path; a path it does not know does not exist."""

    def __init__(self, facts: Mapping[Path, MediaFacts | Exception] | None = None) -> None:
        self.facts: dict[Path, MediaFacts | Exception] = dict(facts or {})
        self.calls: list[Path] = []

    def probe(self, path: Path) -> MediaFacts:
        self.calls.append(path)
        found = self.facts.get(path)
        if isinstance(found, Exception):
            raise found
        if found is None:
            raise ProbeError(f"{shown(path.name)} does not exist")
        return found


class FakeHasher:
    """Hashes a file that exists, else the path; a path can be told to change or to fail."""

    def __init__(self, errors: Mapping[Path, Exception] | None = None) -> None:
        self.errors = dict(errors or {})
        self.calls: list[Path] = []
        self.changed: dict[Path, str] = {}

    def hash_file(self, path: Path) -> str:
        self.calls.append(path)
        if path in self.errors:
            raise self.errors[path]
        if path in self.changed:
            return self.changed[path]
        data = path.read_bytes() if path.is_file() else path.as_posix().encode()
        return hashlib.sha256(data).hexdigest()


class FakeConverter:
    """Fills the `.part` of each conversion, or raises what it was told to for a source name."""

    def __init__(self, root: Path, content: bytes = b"prepared") -> None:
        self.root = root
        self.content = content
        self.calls: list[Conversion] = []
        self.errors: dict[str, BaseException] = {}
        self.before: dict[str, Callable[[Conversion], None]] = {}

    def convert(self, conversion: Conversion) -> None:
        assert conversion.part.is_absolute()
        assert self.root in conversion.part.parents
        self.calls.append(conversion)
        name = conversion.source.stem
        if name in self.before:
            self.before[name](conversion)
        if name in self.errors:
            raise self.errors[name]
        conversion.part.write_bytes(self.content)


NOW = 1_700_000_000.0
ROOM = 10**12


def clip_at(key: str, name: str | None = None) -> Path:
    return CLIPS / (name or f"{key}.mp4")


def shot_of(key: str, name: str | None = None, **fields: object) -> Candidate:
    return Candidate(key, "shot", clip_at(key, name), **fields)  # type: ignore[arg-type]


class Rig:
    """A planner on fakes, with the facts of every path it is told about."""

    def __init__(self, out: Path, free: int | None = ROOM) -> None:
        self.out = out
        self.prober = FakeProber()
        self.hasher = FakeHasher()
        self.free: int | None = free
        self.asked: list[Path] = []
        self.planner = Planner(self.prober, self.hasher, self._room, lambda: NOW)

    def _room(self, folder: Path) -> int | None:
        self.asked.append(folder)
        return self.free

    def add(self, path: Path, facts: MediaFacts | Exception) -> None:
        self.prober.facts[path] = facts

    def plan(self, *candidates: Candidate, **changes: object) -> Plan:
        selection = Selection(candidates=candidates, **changes)  # type: ignore[arg-type]
        return self.planner.plan(selection, PlanSettings(self.out))


LATER = NOW + 90


class Run:
    """A planner and an applier on fakes; the files they make are real, in a temp folder."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.out = root / "out"
        self.prober = FakeProber()
        self.hasher = FakeHasher()
        self.converter = FakeConverter(root)
        self.planner = Planner(self.prober, self.hasher, lambda _: ROOM, lambda: NOW)
        self.applier = Applier(self.prober, self.hasher, self.converter, lambda: LATER)

    def shot(self, key: str, facts: MediaFacts | None = None, name: str | None = None) -> Candidate:
        """A shot read as `facts` (AAC sound unless told); its conversion reads as a good copy."""
        path = CLIPS / (name or f"{key}.mp4")
        self.prober.facts[path] = facts or provider_clip(path=path)
        self.leaves(key, made_copy())
        return Candidate(key, "shot", path)

    def leaves(self, key: str, facts: MediaFacts | Exception) -> None:
        part = self.out / f"{key}.mov.part"
        self.prober.facts[part] = (
            facts if isinstance(facts, Exception) else replace(facts, path=part)
        )

    def plan(self, *candidates: Candidate) -> Plan:
        return self.planner.plan(Selection(candidates=candidates), PlanSettings(self.out))

    def apply(self, *candidates: Candidate) -> PrepareReport:
        return self.applier.apply(self.plan(*candidates))

    def names(self) -> list[str]:
        return sorted(each.name for each in self.out.iterdir())


def entry(report: PrepareReport, key: str) -> ReportItem:
    return next(each for each in report.items if each.key == key)


def codes(found: ReportItem) -> list[str]:
    return [finding.code for finding in found.findings]
