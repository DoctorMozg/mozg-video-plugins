"""dvr-manifest bind: a folder of clips, a generation ledger and a skeleton, bound to a manifest."""

from __future__ import annotations

import logging
import os
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from dvrkit.manifest import ManifestChecker
from dvrkit.manifest_bind_cover import InsertOver
from dvrkit.manifest_bind_document import DocumentParts, assemble, render
from dvrkit.manifest_bind_folder import Ignored, NameBook, scan_folder
from dvrkit.manifest_bind_inputs import (
    DocumentChecker,
    InventoryBuilder,
    Skeleton,
    load_skeleton,
)
from dvrkit.manifest_bind_io import (
    BindInputError,
    CachedHasher,
    FileHasher,
    StreamingHasher,
    derive_manifest_id,
    write_new_file,
)
from dvrkit.manifest_bind_judge import (
    CachedProber,
    ClipProber,
    Evidence,
    JudgeTools,
    Outcome,
    ShotJudge,
    ShotSpec,
)
from dvrkit.manifest_bind_ledger import Ledger, join_ledgers, read_ledger
from dvrkit.manifest_bind_project import ClipRate, ProjectOptions, ProjectSettler, clip_rate
from dvrkit.manifest_bind_shot import BuiltShot, ShotWriter, Unjudged
from dvrkit.manifest_bind_stems import BuiltStem, StemWriter
from dvrkit.manifest_checks import Finding
from dvrkit.probe import MediaProber
from dvrkit.probe_hold import FreezeReader
from dvrkit.probe_rules import Origin, ProbeRules
from dvrkit.report import and_more, quoted
from dvrkit.validate import is_number

LOG = logging.getLogger(__name__)

STATUSES = ("planned", "ok", "missing", "refused", "stale")


@dataclass(frozen=True)
class BindTools:
    """The collaborators of a run, so that a test can put fakes in the place of the real ones."""

    prober: ClipProber
    hasher: FileHasher
    checker: DocumentChecker
    clock: Callable[[], datetime]
    rules: ProbeRules = field(default_factory=ProbeRules)

    @classmethod
    def standard(cls) -> BindTools:
        """ffprobe, SHA-256 read from disk, the bundled manifest checker and the UTC clock."""
        prober = MediaProber(holds=FreezeReader())
        return cls(prober, StreamingHasher(), ManifestChecker.bundled(), _utc_now)


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class BindRequest:
    """What one run is asked to do."""

    out: Path
    skeleton: Path | None = None
    folder: Path | None = None
    # Joined by when their calls started, so the order given breaks only a tie.
    ledgers: tuple[Path, ...] = ()
    project: ProjectOptions = field(default_factory=ProjectOptions)

    def __post_init__(self) -> None:
        for label, value in (
            ("out", self.out),
            ("skeleton", self.skeleton),
            ("folder", self.folder),
        ):
            if value is None and label != "out":
                continue
            if not isinstance(value, Path):
                raise ValueError(f"{label} must be a Path, got {quoted(value)}")
        if not isinstance(self.ledgers, tuple) or not all(
            isinstance(path, Path) for path in self.ledgers
        ):
            raise ValueError(f"ledgers must be a tuple of paths, got {quoted(self.ledgers)}")
        if not isinstance(self.project, ProjectOptions):
            raise ValueError(f"project must be ProjectOptions, got {quoted(self.project)}")
        if self.skeleton is None and self.folder is None and not self.ledgers:
            raise BindInputError("give at least one of --skeleton, --folder and --ledger")


@dataclass(frozen=True)
class Attention:
    """A shot that is not in order, and why."""

    shot_id: str
    status: str
    reason: str


@dataclass(frozen=True)
class StemAttention:
    """A stem that is not in order, and why."""

    stem_id: str
    status: str
    reason: str


@dataclass(frozen=True)
class BindResult:
    """What a run did: the manifest if one was written, and what the person should look at."""

    out: Path
    written: bool
    manifest_id: str | None
    counts: Mapping[str, int]
    attention: tuple[Attention, ...]
    ignored: tuple[Ignored, ...]
    findings: tuple[Finding, ...]
    reason: str | None = None
    stem_counts: Mapping[str, int] = field(default_factory=lambda: _counts(()))
    stem_attention: tuple[StemAttention, ...] = ()


def _counts(statuses: Iterable[str]) -> dict[str, int]:
    found = Counter(statuses)
    return {status: found.get(status, 0) for status in STATUSES}


def _checker_reason(fails: list[Finding]) -> str:
    first = fails[0]
    return (
        f"the manifest would fail the checker, so nothing was written: {first.code} at "
        f"{first.path or '/'}: {first.message}{and_more(len(fails), 1)}"
    )


class Binder:
    """Reads the three sources, weighs every shot and writes the manifest only if it checks."""

    def __init__(self, tools: BindTools) -> None:
        if not isinstance(tools, BindTools):
            raise ValueError(f"tools must be BindTools, got {quoted(tools)}")
        self._tools = tools

    def bind(self, request: BindRequest) -> BindResult:
        """Binds the sources of `request` to a manifest at `request.out`."""
        if not isinstance(request, BindRequest):
            raise ValueError(f"request must be a BindRequest, got {quoted(request)}")
        _require_free(request.out)
        options = request.project
        LOG.info(
            "binding to %s: skeleton=%s folder=%s ledgers=%s",
            request.out,
            request.skeleton,
            request.folder,
            [str(path) for path in request.ledgers],
        )
        skeleton = (
            load_skeleton(request.skeleton, self._tools.checker) if request.skeleton else None
        )
        settler = ProjectSettler(skeleton, options, request.out.parent)
        ledger = _read_ledgers(request.ledgers, options.media_root)
        names = NameBook.open(options.origin) if skeleton is None else skeleton.names()
        scan = scan_folder(request.folder, names) if request.folder else None
        inventory = InventoryBuilder(skeleton).build(scan, ledger)
        if not inventory.evidence:
            reason = "nothing binds to a shot: no file and no ledger entry names one"
            LOG.warning(reason)
            return _unwritten(request.out, reason, inventory.ignored)
        # Both caches live for one run: a file may have changed since the last one.
        judge = ShotJudge(
            JudgeTools(
                CachedProber(self._tools.prober),
                CachedHasher(self._tools.hasher),
                self._tools.rules,
            )
        )
        plan = _plan(skeleton, inventory.evidence, options.origin)
        outcomes = judge.judge_all([(spec, inventory.evidence[spec.shot_id]) for spec, _ in plan])
        settled = settler.settle(_rates(outcomes))
        unjudged = None if ledger is not None else Unjudged(options.accept_unjudged)
        writer = ShotWriter(judge, settled.timeline, settled.book, options.scene_id, unjudged)
        shots = [
            writer.write(order, spec, outcome, planned)
            for order, ((spec, planned), outcome) in enumerate(
                zip(plan, outcomes, strict=True), start=1
            )
        ]
        stems = _stems(skeleton, inventory.stems, StemWriter(judge, settled.book))
        when = self._tools.clock()
        manifest_id = options.manifest_id or derive_manifest_id(_hashed(shots, stems), when)
        ledger_ids = () if ledger is None else ledger.ledger_ids
        parts = DocumentParts(settled, shots, skeleton, ledger_ids, manifest_id, stems)
        return self._publish(request.out, parts, when, inventory.ignored)

    def _publish(
        self, out: Path, parts: DocumentParts, when: datetime, ignored: tuple[Ignored, ...]
    ) -> BindResult:
        """Checks the finished manifest, files included, and writes it only if nothing fails."""
        document = assemble(parts, when)
        report = self._tools.checker.check_document(
            document, base=parts.settled.book.folder, verify_files=True
        )
        LOG.info("the checker found %d problem(s) in the manifest", len(report.findings))
        fails = [finding for finding in report.findings if finding.level == "fail"]
        if fails:
            reason = _checker_reason(fails)
            LOG.warning("%s", reason)
            return _unwritten(out, reason, ignored, parts, report.findings)
        write_new_file(out, render(document))
        return BindResult(
            out=out,
            written=True,
            manifest_id=parts.manifest_id,
            counts=_counts(built.status for built in parts.shots),
            attention=_attention(parts.shots),
            ignored=ignored,
            findings=report.findings,
            stem_counts=_counts(built.status for built in parts.stems),
            stem_attention=_stem_attention(parts.stems),
        )


def _read_ledgers(paths: tuple[Path, ...], media_root: Path | None) -> Ledger | None:
    """The ledgers as one, or None when the run has none."""
    if not paths:
        return None
    return join_ledgers([read_ledger(path, media_root) for path in paths])


def _plan(
    skeleton: Skeleton | None, evidence: Mapping[str, Evidence], origin: Origin
) -> list[tuple[ShotSpec, Mapping[str, object] | None]]:
    """Each shot with its plan: the skeleton's entry, or none for a shot that files made up."""
    planned_of = {} if skeleton is None else {str(item["shot_id"]): item for item in skeleton.shots}
    laid = _inserts_by_shot(skeleton)
    plan: list[tuple[ShotSpec, Mapping[str, object] | None]] = []
    for shot_id in evidence:
        planned = planned_of.get(shot_id)
        spec = (
            ShotSpec(shot_id, origin)
            if planned is None
            else ShotSpec.from_shot(planned, laid.get(shot_id, ()))
        )
        plan.append((spec, planned))
    return plan


def _inserts_by_shot(skeleton: Skeleton | None) -> dict[str, tuple[InsertOver, ...]]:
    """The inserts the skeleton lays over each shot, by the shot they cover."""
    found: dict[str, list[InsertOver]] = {}
    for item in () if skeleton is None else skeleton.shots:
        over, start, length = item.get("insert_over"), item.get("at_s"), item.get("planned_s")
        if isinstance(over, str) and is_number(start) and is_number(length) and length > 0:
            found.setdefault(over, []).append(InsertOver(str(item["shot_id"]), start, length))
    return {shot: tuple(each) for shot, each in found.items()}


def _stems(
    skeleton: Skeleton | None, evidence: Mapping[str, Evidence], writer: StemWriter
) -> list[BuiltStem]:
    """Each stem of the skeleton as found; files alone have no stems."""
    if skeleton is None:
        return []
    return [writer.write(stem, evidence[str(stem["stem_id"])]) for stem in skeleton.stems]


def _hashed(shots: Sequence[BuiltShot], stems: Sequence[BuiltStem]) -> list[tuple[str, str | None]]:
    """The files the manifest was bound from; a stem id cannot be a shot id, which has no colon."""
    found = [(f"stem:{built.stem_id}", _sha_of(built)) for built in stems]
    return [*((built.shot_id, built.sha256) for built in shots), *found]


def _sha_of(built: BuiltStem) -> str | None:
    sha = None if built.found is None else built.found.get("sha256")
    return sha if isinstance(sha, str) else None


def _rates(outcomes: Sequence[Outcome | None]) -> list[ClipRate]:
    found = (clip_rate(outcome.chosen) for outcome in outcomes if outcome is not None)
    return [rate for rate in found if rate is not None]


def _unwritten(
    out: Path,
    reason: str,
    ignored: tuple[Ignored, ...],
    parts: DocumentParts | None = None,
    findings: tuple[Finding, ...] = (),
) -> BindResult:
    shots: Sequence[BuiltShot] = () if parts is None else parts.shots
    stems: Sequence[BuiltStem] = () if parts is None else parts.stems
    return BindResult(
        out=out,
        written=False,
        manifest_id=None,
        counts=_counts(built.status for built in shots),
        attention=_attention(shots),
        ignored=ignored,
        findings=findings,
        reason=reason,
        stem_counts=_counts(built.status for built in stems),
        stem_attention=_stem_attention(stems),
    )


def _attention(shots: Sequence[BuiltShot]) -> tuple[Attention, ...]:
    return tuple(
        Attention(built.shot_id, built.status, built.reason)
        for built in shots
        if built.reason is not None
    )


def _stem_attention(stems: Sequence[BuiltStem]) -> tuple[StemAttention, ...]:
    return tuple(
        StemAttention(built.stem_id, built.status, built.reason)
        for built in stems
        if built.reason is not None
    )


def _require_free(out: Path) -> None:
    """Refuses a name that is taken, and a folder that is not there, before any work is done."""
    if os.path.lexists(out):
        raise BindInputError(f"{out} already exists; bind never overwrites a file")
    if not out.parent.is_dir():
        raise BindInputError(f"the folder for the manifest does not exist: {out.parent}")
