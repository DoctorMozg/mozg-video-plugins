"""dvr-manifest bind, the inputs: the skeleton, and what the folder and ledger say of each shot."""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from dvrkit.manifest import CheckReport
from dvrkit.manifest_bind_folder import FOOTAGE, FolderScan, Ignored, NameBook
from dvrkit.manifest_bind_io import (
    ID_RULE,
    BindRefused,
    is_valid_id,
    natural_key,
    read_json_object,
    safe_resolve,
)
from dvrkit.manifest_bind_judge import Evidence, FileClaim, Source
from dvrkit.manifest_bind_ledger import Ledger, LedgerEntry
from dvrkit.manifest_bind_stems import StemJoin
from dvrkit.report import and_more, quoted
from dvrkit.validate import is_whole

LOG = logging.getLogger(__name__)

# A backwards footage range is repaired shot by shot, so it does not make a skeleton unfit.
REPAIRED_BY_BIND = ("footage_range_inverted",)


class DocumentChecker(Protocol):
    """Checks a manifest document; `ManifestChecker` is one."""

    def lifted(self, document: Mapping[str, object]) -> Mapping[str, object]: ...

    def check_document(
        self, document: object, base: Path | None = None, verify_files: bool = False
    ) -> CheckReport: ...


def _objects(value: object) -> tuple[Mapping[str, object], ...]:
    items = value if isinstance(value, list) else []
    return tuple(item for item in items if isinstance(item, Mapping))


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


@dataclass(frozen=True)
class Skeleton:
    """A manifest of planned shots from the dramaturgy plugin; the checker has passed it."""

    path: Path
    document: Mapping[str, object]

    def __post_init__(self) -> None:
        if not isinstance(self.path, Path):
            raise ValueError(f"path must be a Path, got {quoted(self.path)}")
        if not isinstance(self.document, Mapping):
            raise ValueError(f"document must be an object, got {quoted(self.document)}")
        if not isinstance(self.document.get("project"), Mapping) or not self.shots:
            raise ValueError("a skeleton needs a project and at least one shot")

    @property
    def shots(self) -> tuple[Mapping[str, object], ...]:
        return _objects(self.document.get("shots"))

    @property
    def project(self) -> Mapping[str, object]:
        project = self.document.get("project")
        return project if isinstance(project, Mapping) else {}

    @property
    def sources(self) -> Mapping[str, object]:
        sources = self.document.get("sources")
        return sources if isinstance(sources, Mapping) else {}

    @property
    def film_folder(self) -> str | None:
        """The folder of the film as the skeleton wrote it, relative to the skeleton's folder."""
        return _text(self.document.get("film_folder"))

    @property
    def stems(self) -> tuple[Mapping[str, object], ...]:
        return _objects(self.document.get("stems"))

    @property
    def cues(self) -> tuple[Mapping[str, object], ...]:
        return _objects(self.document.get("cues"))

    @property
    def base(self) -> Path:
        """Where its relative file paths start: its media_root, else the folder it lies in."""
        folder = safe_resolve(self.path).parent
        root = _text(self.project.get("media_root"))
        if root is None:
            return folder
        return safe_resolve(Path(root) if Path(root).is_absolute() else folder / root)

    def names(self) -> NameBook:
        """Which stems name a shot: ids for most shots, clip ids for footage, none for a reuse."""
        others: dict[str, str] = {}
        footage: dict[str, str | None] = {}
        reuse: dict[str, str] = {}
        for shot in self.shots:
            shot_id, origin = str(shot.get("shot_id")), str(shot.get("origin"))
            take = _text(shot.get("take_from"))
            if origin == FOOTAGE:
                footage[shot_id] = _text(shot.get("clip_id"))
            elif take is not None:
                reuse[shot_id] = take
            else:
                others[shot_id] = origin
        return NameBook.closed(others, footage, reuse)


def load_skeleton(path: Path, checker: DocumentChecker) -> Skeleton:
    """Reads a skeleton and checks it without files, which a plan does not have yet."""
    if not isinstance(path, Path):
        raise ValueError(f"path must be a Path, got {quoted(path)}")
    document = checker.lifted(read_json_object(path, "skeleton"))
    report = checker.check_document(document)
    fails = [
        finding
        for finding in report.findings
        if finding.level == "fail" and finding.code not in REPAIRED_BY_BIND
    ]
    if fails:
        first = fails[0]
        raise BindRefused(
            f"the skeleton {path} fails the manifest checker: {first.code} at "
            f"{first.path or '/'}: {first.message}{and_more(len(fails), 1)}",
            fails,
        )
    skeleton = Skeleton(path, document)
    LOG.info("skeleton %s: %d shot(s)", path, len(skeleton.shots))
    return skeleton


@dataclass(frozen=True)
class Inventory:
    """What is known of each shot and stem, in the order of the skeleton, and what was left over."""

    evidence: Mapping[str, Evidence]
    ignored: tuple[Ignored, ...]
    stems: Mapping[str, Evidence] = field(default_factory=dict)


def _ledger_claims(entry: LedgerEntry) -> list[FileClaim]:
    """The files a delivered entry lists, as claims; any other entry has no file to claim."""
    if not entry.delivered:
        return []
    return [
        FileClaim(file.path, file.path.name, entry.attempt, Source.LEDGER, entry, file.sha256)
        for file in entry.files
    ]


class _Pile:
    def __init__(self) -> None:
        self.claims: dict[str, list[FileClaim]] = defaultdict(list)
        self.entries: dict[str, list[LedgerEntry]] = defaultdict(list)
        self.stem_claims: dict[str, list[FileClaim]] = defaultdict(list)
        self.stem_entries: dict[str, list[LedgerEntry]] = defaultdict(list)
        self.ignored: list[Ignored] = []


class InventoryBuilder:
    """Sorts the files and ledger entries into evidence for each shot and stem of a skeleton."""

    def __init__(self, skeleton: Skeleton | None = None) -> None:
        if skeleton is not None and not isinstance(skeleton, Skeleton):
            raise ValueError(f"skeleton must be a Skeleton or None, got {quoted(skeleton)}")
        self._skeleton = skeleton
        self._join = StemJoin.of(() if skeleton is None else skeleton.stems)
        self._stem_ids = (
            [] if skeleton is None else [str(item["stem_id"]) for item in skeleton.stems]
        )
        self._shot_ids: list[str] = []
        self._known: set[str] = set()
        self._footage: set[str] = set()
        self._reuse: dict[str, str] = {}
        self._clip_shots: dict[str, list[str]] = defaultdict(list)
        for shot in () if skeleton is None else skeleton.shots:
            shot_id = str(shot.get("shot_id"))
            self._shot_ids.append(shot_id)
            self._known.add(shot_id)
            take = _text(shot.get("take_from"))
            if take is not None:
                self._reuse[shot_id] = take
            clip = _text(shot.get("clip_id"))
            if shot.get("origin") == FOOTAGE:
                self._footage.add(shot_id)
                if clip is not None:
                    self._clip_shots[clip].append(shot_id)

    def build(self, scan: FolderScan | None = None, ledger: Ledger | None = None) -> Inventory:
        if scan is not None and not isinstance(scan, FolderScan):
            raise ValueError(f"scan must be a FolderScan or None, got {quoted(scan)}")
        if ledger is not None and not isinstance(ledger, Ledger):
            raise ValueError(f"ledger must be a Ledger or None, got {quoted(ledger)}")
        pile = _Pile()
        if scan is not None:
            pile.ignored.extend(scan.ignored)
            self._add_folder(pile, scan)
        if self._skeleton is not None:
            self._add_skeleton(pile, self._skeleton)
        if ledger is not None:
            pile.ignored.extend(ledger.unreadable)
            self._add_ledger(pile, ledger)
        keys = self._shot_ids or sorted(
            {*pile.claims, *pile.entries}, key=lambda key: (natural_key(key), key)
        )
        evidence = {
            key: Evidence(tuple(pile.claims.get(key, ())), tuple(pile.entries.get(key, ())))
            for key in keys
        }
        stems = {
            key: Evidence(
                tuple(pile.stem_claims.get(key, ())), tuple(pile.stem_entries.get(key, ()))
            )
            for key in self._stem_ids
        }
        LOG.info(
            "inventory: %d shot(s), %d with evidence, %d stem(s), %d with evidence, %d left over",
            len(evidence),
            sum(1 for found in evidence.values() if found.claims or found.entries),
            len(stems),
            sum(1 for found in stems.values() if found.claims or found.entries),
            len(pile.ignored),
        )
        return Inventory(evidence, tuple(pile.ignored), stems)

    def _shots_of(self, key: str, clip: bool) -> list[str]:
        return self._clip_shots.get(key, []) if clip else [key]

    def _add_folder(self, pile: _Pile, scan: FolderScan) -> None:
        for scanned in scan.files:
            path = safe_resolve(scanned.path)
            for claim in scanned.claims:
                for shot_id in self._shots_of(claim.key, claim.clip):
                    file = FileClaim(path, scanned.path.name, claim.attempt, Source.FOLDER)
                    pile.claims[shot_id].append(file)

    @staticmethod
    def _add_skeleton(pile: _Pile, skeleton: Skeleton) -> None:
        base = skeleton.base
        for shot in skeleton.shots:
            listed = _text(shot.get("file"))
            if listed is None:
                continue
            path = Path(listed)
            attempt, number, kept = shot.get("attempt"), 1, False
            # Footage has no takes, so whatever attempt a skeleton wrote for it, there is one.
            if shot.get("origin") != FOOTAGE and is_whole(attempt) and attempt >= 1:
                number, kept = attempt, True
            resolved = safe_resolve(path if path.is_absolute() else base / path)
            pile.claims[str(shot.get("shot_id"))].append(
                FileClaim(resolved, listed, number, Source.SKELETON, kept=kept)
            )

    def _add_ledger(self, pile: _Pile, ledger: Ledger) -> None:
        for entry in ledger.entries:
            # A request for sound is no take of a picture, whatever else its links say.
            if entry.names_sound:
                self._add_sound(pile, entry)
                continue
            reason = self._why_unusable(entry)
            if reason is not None:
                LOG.debug("ledger entry %s %s", entry.label, reason)
                pile.ignored.append(Ignored("ledger", entry.label, reason))
                continue
            shot_id = str(entry.shot_id)
            pile.entries[shot_id].append(entry)
            pile.claims[shot_id].extend(_ledger_claims(entry))

    def _add_sound(self, pile: _Pile, entry: LedgerEntry) -> None:
        stem_ids = self._join.stems_of(entry)
        if not stem_ids:
            reason = self._why_no_stem(entry)
            LOG.debug("ledger entry %s %s", entry.label, reason)
            pile.ignored.append(Ignored("ledger", entry.label, reason))
            return
        for stem_id in stem_ids:
            pile.stem_entries[stem_id].append(entry)
            pile.stem_claims[stem_id].extend(_ledger_claims(entry))

    def _why_no_stem(self, entry: LedgerEntry) -> str:
        """Why an entry that names a narration line or a cue belongs to no stem."""
        if self._skeleton is None:
            return "names a narration line or a cue, and only a skeleton has stems to give it to"
        return self._join.why_none(entry)

    def _why_unusable(self, entry: LedgerEntry) -> str | None:
        """Why an entry belongs to no shot, or None when it does."""
        shot_id = entry.shot_id
        if shot_id is None:
            return "has no links.shot_id, so it belongs to no shot"
        if self._skeleton is None:
            if is_valid_id(shot_id):
                return None
            return f"names {quoted(shot_id)}, which is not a valid shot id: {ID_RULE}"
        if shot_id in self._footage:
            return f"is for the footage shot {quoted(shot_id)}, which is found by its clip"
        if shot_id in self._reuse:
            return (
                f"is for shot {quoted(shot_id)}, which plays a window of the take of shot "
                f"{quoted(self._reuse[shot_id])} and makes no request of its own"
            )
        if shot_id not in self._known:
            return f"names shot {quoted(shot_id)}, which the skeleton does not have"
        return None
