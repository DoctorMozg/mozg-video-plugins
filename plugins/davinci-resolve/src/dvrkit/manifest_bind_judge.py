"""dvr-manifest bind, the judge: which take of a shot counts, and what is wrong with the others."""

from __future__ import annotations

import logging
import math
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import IntEnum, StrEnum
from fractions import Fraction
from pathlib import Path
from typing import Protocol, cast

from dvrkit.manifest_bind_cover import InsertOver, uncovered
from dvrkit.manifest_bind_io import FileHasher, natural_key, present
from dvrkit.manifest_bind_ledger import (
    DELIVERED_STATES,
    REFUSED,
    WAITING_STATES,
    LedgerEntry,
    LedgerFile,
)
from dvrkit.manifest_bind_window import (
    CleanWindow,
    UsableSpan,
    longest_clean,
    placed_window,
    usable_window,
)
from dvrkit.probe import FfprobeUnavailableError, MediaFacts, ProbeError, Rate
from dvrkit.probe_rules import (
    AUDIO_CONTENTS,
    ORIGINS,
    AudioContent,
    Expectation,
    Origin,
    ProbeRules,
    QcFinding,
)
from dvrkit.report import and_list, and_more, capped, clipped, quoted
from dvrkit.validate import (
    is_number,
    require_non_negative,
    require_positive,
    require_size,
    require_text,
    require_whole,
)

LOG = logging.getLogger(__name__)

# A reason is a clause of a note and of a finding, so it is cut to what a line holds.
REASON_LIMIT = 200
PROBE_MESSAGE_LIMIT = 120
HASH_SHOWN = 12
UNREADABLE_CODE = "unreadable"
NO_USABLE = "no_usable_stretch"
# The origins whose file is longer than the shot and which show a window of it.
WINDOWED_ORIGINS = ("footage", "generated")


class Source(IntEnum):
    """Who names a file, in rising weight: when two claim one file, the heavier says the attempt."""

    FOLDER = 0
    SKELETON = 1
    LEDGER = 2


class VerdictKind(StrEnum):
    USABLE = "usable"
    PROBE_FAILED = "probe_failed"
    UNREADABLE = "unreadable"
    RANGE_INVALID = "range_invalid"
    AMBIGUOUS = "ambiguous"
    PROVIDER_REFUSED = "provider_refused"
    NOT_FOUND = "not_found"
    ENDED = "ended"
    NOT_FETCHED = "not_fetched"
    REDO = "redo"
    BLOCKED = "blocked"


_REFUSED_KINDS = (
    VerdictKind.REDO,
    VerdictKind.BLOCKED,
    VerdictKind.PROBE_FAILED,
    VerdictKind.UNREADABLE,
    VerdictKind.RANGE_INVALID,
    VerdictKind.AMBIGUOUS,
    VerdictKind.PROVIDER_REFUSED,
)


class ClipProber(Protocol):
    """Probes one file; `MediaProber` is one."""

    def probe(self, path: Path) -> MediaFacts: ...


def _require_member(value: object, allowed: Sequence[str], name: str) -> None:
    if not isinstance(value, str) or value not in allowed:
        raise ValueError(f"{name} must be one of {', '.join(allowed)}, got {value!r}")


@dataclass(frozen=True)
class ShotSpec:
    """What a shot is meant to be: the plan and origin that its file is judged against.

    `clip_range` is the window of the file the shot shows, in seconds; `take_from` names the
    shot whose take that file is, for a shot that makes no take of its own.
    """

    shot_id: str
    origin: Origin
    audio_content: AudioContent = "none"
    planned_s: float | None = None
    clip_range: tuple[float, float] | None = None
    take_from: str | None = None
    # The inserts the skeleton lays over this shot.
    inserts: tuple[InsertOver, ...] = ()

    def __post_init__(self) -> None:
        require_text(self.shot_id, "shot_id")
        _require_member(self.origin, ORIGINS, "origin")
        _require_member(self.audio_content, AUDIO_CONTENTS, "audio_content")
        if self.planned_s is not None:
            require_positive(self.planned_s, "planned_s")
        if self.take_from is not None:
            self._require_reuse()
        if self.clip_range is None:
            return
        if self.origin not in WINDOWED_ORIGINS:
            raise ValueError(
                f"clip_range belongs to footage and generated shots, and this one is "
                f"{self.origin!r}"
            )
        if not isinstance(self.clip_range, tuple) or len(self.clip_range) != 2:
            raise ValueError(f"clip_range must be (in_s, out_s), got {self.clip_range!r}")
        require_non_negative(self.clip_range[0], "in_s")
        require_positive(self.clip_range[1], "out_s")

    def _require_reuse(self) -> None:
        require_text(self.take_from, "take_from")
        if self.origin != "generated":
            raise ValueError(
                f"take_from belongs to generated shots, and this one is {self.origin!r}"
            )
        if self.take_from == self.shot_id:
            raise ValueError(f"shot {self.shot_id!r} cannot take its window from itself")
        if self.clip_range is None:
            raise ValueError(f"shot {self.shot_id!r} takes from another and needs its window")

    @classmethod
    def from_shot(
        cls, shot: Mapping[str, object], inserts: tuple[InsertOver, ...] = ()
    ) -> ShotSpec:
        """The spec of a manifest shot; a footage or generated shot brings its window, and
        `inserts` are those the skeleton lays over it."""
        if not isinstance(shot, Mapping):
            raise ValueError(f"shot must be an object, got {quoted(shot)}")
        origin, content = shot.get("origin"), shot.get("audio_content", "none")
        _require_member(origin, ORIGINS, "origin")
        _require_member(content, AUDIO_CONTENTS, "audio_content")
        planned, start, end = shot.get("planned_s"), shot.get("in_s"), shot.get("out_s")
        clip_range = None
        if origin in WINDOWED_ORIGINS and is_number(start) and is_number(end):
            clip_range = (float(start), float(end))
        take = shot.get("take_from")
        return cls(
            shot_id=cast("str", shot.get("shot_id")),
            origin=cast("Origin", origin),
            audio_content=cast("AudioContent", content),
            planned_s=float(planned) if is_number(planned) else None,
            clip_range=clip_range,
            take_from=take if isinstance(take, str) and take else None,
            inserts=inserts,
        )

    @property
    def label(self) -> str:
        return f"shot {quoted(self.shot_id)}"

    @property
    def expected_s(self) -> float | None:
        """The length the file is held to; a shot with a window shows part of a longer file."""
        return None if self.clip_range is not None else self.planned_s

    def first_fail(self, rules: ProbeRules, facts: MediaFacts) -> QcFinding | None:
        """The first rule the file fails; only the plan, origin and sound count, not the project."""
        expectation = Expectation(
            planned_s=self.expected_s, audio_content=self.audio_content, origin=self.origin
        )
        found = rules.findings_for(facts, expectation)
        return next((finding for finding in found if finding.level == "fail"), None)


@dataclass(frozen=True)
class StemSpec:
    """A stem of sound: its file counts when it holds a sound; the picture rules do not apply."""

    stem_id: str

    def __post_init__(self) -> None:
        require_text(self.stem_id, "stem_id")

    @property
    def label(self) -> str:
        return f"stem {quoted(self.stem_id)}"

    @property
    def clip_range(self) -> None:
        return None

    def first_fail(self, rules: ProbeRules, facts: MediaFacts) -> QcFinding | None:
        if facts.audio is not None:
            return None
        return QcFinding("fail", "audio_missing", "the file has no sound stream")


Spec = ShotSpec | StemSpec


@dataclass(frozen=True)
class Timeline:
    """What the project asks of every clip once the shots are known."""

    fps: float
    size: tuple[int, int]

    def __post_init__(self) -> None:
        require_positive(self.fps, "fps")
        require_size(self.size)


@dataclass(frozen=True)
class FileClaim:
    """A file that a source puts in an attempt of a shot; `name` is how the source calls it."""

    path: Path
    name: str
    attempt: int
    source: Source
    entry: LedgerEntry | None = None
    ledger_sha256: str | None = None
    # The skeleton's file of the attempt it keeps: only a newer take whose review passed beats it.
    kept: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.path, Path):
            raise ValueError(f"path must be a Path, got {self.path!r}")
        # A file may be called " ", so the name is only required to be there.
        if not isinstance(self.name, str) or not self.name:
            raise ValueError(f"name must be a non-empty text, got {self.name!r}")
        require_whole(self.attempt, "attempt", least=1)
        if (self.source is Source.LEDGER) != (self.entry is not None):
            raise ValueError("a claim is the ledger's exactly when it carries a ledger entry")
        if self.ledger_sha256 is not None and self.entry is None:
            raise ValueError("only a claim of the ledger has a hash the ledger recorded")
        if not isinstance(self.kept, bool) or (self.kept and self.source is not Source.SKELETON):
            raise ValueError("only a claim of the skeleton keeps an attempt")

    @property
    def rank(self) -> tuple[int, int, int, int]:
        """What decides between two claims on one file: source, attempt, then ledger state."""
        entry = self.entry
        trust = DELIVERED_STATES.index(entry.state) if entry and entry.delivered else -1
        return int(self.source), self.attempt, trust, -1 if entry is None else entry.index


@dataclass(frozen=True)
class Evidence:
    """Everything the sources say about one shot."""

    claims: tuple[FileClaim, ...] = ()
    entries: tuple[LedgerEntry, ...] = ()


@dataclass(frozen=True)
class Verdict:
    """What one attempt of a shot comes to; `findings` are bind's own, the probe's join in `qc`."""

    attempt: int
    kind: VerdictKind
    reason: str
    claim: FileClaim | None = None
    sha256: str | None = None
    facts: MediaFacts | None = None
    findings: tuple[QcFinding, ...] = ()
    producer: LedgerEntry | None = None
    frames: tuple[int, int] | None = None
    # The window moved into the stretch the ledger marks usable; None where the plan's stands.
    window: tuple[float, float] | None = None
    # The ledger's record of these bytes, and whether its review said pass.
    record: LedgerFile | None = None
    passed: bool = False
    # The clean stretches of the refused takes of the shot, set on the one whose window fills it.
    clean: tuple[CleanWindow, ...] = ()

    @property
    def usable(self) -> bool:
        return self.kind is VerdictKind.USABLE

    @property
    def status(self) -> str:
        if self.usable:
            return "ok"
        return "refused" if self.kind in _REFUSED_KINDS else "missing"


@dataclass(frozen=True)
class Outcome:
    """The verdict a shot is built from, and the attempts above it that it was chosen over."""

    chosen: Verdict
    passed_over: tuple[Verdict, ...] = ()

    @property
    def sentences(self) -> tuple[str, ...]:
        """The sentences a note needs: what is wrong with the shot, and which attempts lost."""
        found = [] if self.chosen.usable else [_sentence(self.chosen.reason)]
        found.extend(
            f"Attempt {verdict.attempt} was passed over: {verdict.reason}."
            for verdict in self.passed_over
        )
        return tuple(found)


@dataclass(frozen=True)
class JudgeTools:
    prober: ClipProber
    hasher: FileHasher
    rules: ProbeRules = field(default_factory=ProbeRules)


@dataclass(frozen=True)
class _Group:
    attempt: int
    claims: tuple[FileClaim, ...]
    entries: tuple[LedgerEntry, ...]


def _sentence(reason: str) -> str:
    return f"{reason[:1].upper()}{reason[1:]}."


def _reason(text: str) -> str:
    return clipped(text, REASON_LIMIT)


def merge_claims(claims: Iterable[FileClaim]) -> list[FileClaim]:
    """One claim for each file, the heaviest; a file named twice must not look like two files."""
    best: dict[Path, FileClaim] = {}
    for claim in claims:
        kept = best.get(claim.path)
        if kept is None or claim.rank > kept.rank:
            best[claim.path] = claim
    return list(best.values())


def _groups(evidence: Evidence) -> dict[int, _Group]:
    claims: dict[int, list[FileClaim]] = defaultdict(list)
    entries: dict[int, list[LedgerEntry]] = defaultdict(list)
    for claim in merge_claims(evidence.claims):
        claims[claim.attempt].append(claim)
    for entry in evidence.entries:
        entries[entry.attempt].append(entry)
    return {
        attempt: _Group(attempt, tuple(claims[attempt]), tuple(entries[attempt]))
        for attempt in {*claims, *entries}
    }


def _best_delivered(entries: Iterable[LedgerEntry]) -> LedgerEntry | None:
    delivered = [entry for entry in entries if entry.delivered]
    return max(
        delivered,
        key=lambda entry: (DELIVERED_STATES.index(entry.state), entry.index),
        default=None,
    )


def _undelivered_state(group: _Group) -> str | None:
    """What the ledger says last about an attempt, when that is not a delivery."""
    latest = max(group.entries, key=lambda entry: entry.index, default=None)
    return None if latest is None or latest.delivered else latest.state


def _clause(state: str | None) -> str:
    return "" if state is None else f"; the ledger says {state}"


def _ledger_findings(
    claim: FileClaim, producer: LedgerEntry | None, sha256: str
) -> tuple[QcFinding, ...]:
    found = []
    if producer is not None and producer.state == "fetched":
        found.append(
            QcFinding(
                "warn",
                "not_verified_upstream",
                "the ledger says fetched, not verified: the generator's own check has not run",
            )
        )
    if claim.ledger_sha256 is not None and claim.ledger_sha256 != sha256:
        found.append(
            QcFinding(
                "warn",
                "ledger_hash_mismatch",
                f"the ledger records {claim.ledger_sha256[:HASH_SHOWN]}… and the file hashes to "
                f"{sha256[:HASH_SHOWN]}…; the hash written here is the file's",
            )
        )
    return tuple(found)


def _into_usable(spec: ShotSpec, verdict: Verdict) -> tuple[Verdict, tuple[float, float]]:
    """The verdict and window of a shot whose take has stretches marked usable: the window moves
    into one, and a take with none says so. Without marked stretches the plan's window stands."""
    window = cast("tuple[float, float]", spec.clip_range)
    spans = None if verdict.record is None else verdict.record.usable
    if spans is None:
        return verdict, window
    if not spans:
        reason = "the ledger marks no stretch of this take as usable"
        LOG.warning("%s: %s", spec.label, reason)
        return replace(
            verdict, findings=(*verdict.findings, QcFinding("warn", NO_USABLE, reason))
        ), window
    moved = placed_window(window, spans)
    if any(span.user for span in spans):
        LOG.info("%s: the user's window %s is taken, not the planned %s", spec.label, moved, window)
    if moved == window:
        return verdict, window
    LOG.info("%s: the window %s moves into the usable stretch: %s", spec.label, window, moved)
    return replace(verdict, window=moved), moved


def _frame_at(seconds: float, rate: Rate) -> int:
    """The frame a time falls on: halves up, from the decimal as written, as the conform counts."""
    exact = Fraction(repr(float(seconds))) * rate.num / rate.den
    return math.floor(exact + Fraction(1, 2))


def _place_range(
    clip_range: tuple[float, float], facts: MediaFacts
) -> tuple[tuple[int, int] | None, str | None]:
    """The source frames of a window of a clip at the clip's own rate, or why it has none."""
    start_s, end_s = clip_range
    video = facts.video
    if video is None or video.r_frame_rate is None or video.frames is None:
        return None, "the clip states no frame rate or frame count, so the range cannot be placed"
    rate = video.r_frame_rate.value
    first, last = _frame_at(start_s, video.r_frame_rate), _frame_at(end_s, video.r_frame_rate)
    if last <= first:
        return None, f"{start_s:g} to {end_s:g} s holds no whole frame at {rate:g} fps"
    if last > video.frames:
        return None, f"the range ends at frame {last} and the clip has {video.frames} frames"
    return (first, last), None


class CachedProber:
    """Probes a path once, so a clip that several footage shots cut from is read once."""

    def __init__(self, prober: ClipProber) -> None:
        self._prober = prober
        self._results: dict[Path, MediaFacts | str] = {}

    def probe(self, path: Path) -> MediaFacts:
        if path not in self._results:
            try:
                self._results[path] = self._prober.probe(path)
            except FfprobeUnavailableError:
                raise
            except ProbeError as error:
                self._results[path] = str(error)
        result = self._results[path]
        if isinstance(result, str):
            raise ProbeError(result)
        return result


class ShotJudge:
    """Weighs the takes of a shot, or of a stem, against each other, the newest attempt first."""

    def __init__(self, tools: JudgeTools) -> None:
        self._tools = tools

    def judge(self, spec: Spec, evidence: Evidence) -> Outcome | None:
        """The outcome for a shot or stem, or None when nothing at all points to it."""
        _require_spec(spec)
        _require_evidence(evidence)
        backwards = _backwards_outcome(spec)
        if backwards is not None:
            return backwards
        taken = self.take(spec, evidence)
        if taken is None or not isinstance(spec, ShotSpec):
            return taken
        return self.window(spec, taken)

    def judge_all(self, shots: Sequence[tuple[ShotSpec, Evidence]]) -> list[Outcome | None]:
        """The outcome of every shot in order; a shot that takes from another follows its take."""
        owners = {spec.take_from for spec, _ in shots if spec.take_from is not None}
        takes: dict[str, Outcome | None] = {}
        found: dict[str, Outcome | None] = {}
        for spec, evidence in shots:
            if spec.take_from is not None:
                continue
            if spec.shot_id not in owners:
                found[spec.shot_id] = self.judge(spec, evidence)
                continue
            # The take is kept whole: a window that does not fit one shot must not move the others.
            takes[spec.shot_id] = taken = self.take(spec, evidence)
            found[spec.shot_id] = (
                _backwards_outcome(spec) if taken is None else self.window(spec, taken)
            )
        for spec, _ in shots:
            if spec.take_from is not None:
                found[spec.shot_id] = self.reuse(spec, takes.get(spec.take_from))
        return [found[spec.shot_id] for spec, _ in shots]

    def take(self, spec: Spec, evidence: Evidence) -> Outcome | None:
        """The attempts weighed as whole files: of the takes whose review passed, the one the
        ledger keeps, else the newest; with none passed, the newest that plays. No window is
        placed yet."""
        _require_spec(spec)
        _require_evidence(evidence)
        groups = _groups(evidence)
        if not groups:
            return None
        kept = _kept_attempt(evidence)
        if kept is not None:
            return self._kept(spec, groups, kept)
        picked = _ledger_kept(groups)
        seen: list[Verdict] = []
        newest: Verdict | None = None
        for attempt in sorted(groups, reverse=True):
            verdict = self._verdict(spec, groups[attempt])
            seen.append(verdict)
            # An unclear newest attempt is the shot's problem, and an older take must not hide it.
            if len(seen) == 1 and verdict.kind is VerdictKind.AMBIGUOUS:
                break
            # A passed take ends the search, unless the ledger keeps an older one that passed.
            if verdict.usable and verdict.passed and (picked is None or attempt <= picked):
                break
            newest = newest or (verdict if verdict.usable else None)
            # Recency decides among unreviewed takes, unless an older one passed its review.
            if newest is not None and not _any_passed(groups, below=attempt):
                break
        good = [verdict for verdict in seen if verdict.usable and verdict.passed]
        chosen = next((v for v in good if _ledger_keeps(v)), None) or next(iter(good), newest)
        chosen = chosen or seen[0]
        beaten = [v.attempt for v in good if v.attempt > chosen.attempt]
        if beaten and _ledger_keeps(chosen):
            # A keep from an earlier round silently outranked newer passes in one film run.
            LOG.warning(
                "%s: attempt %d counts because the ledger keeps it (falkit review --keep), over "
                "the newer passed attempt(s) %s; a --keep on one of them moves the shot to it",
                spec.label,
                chosen.attempt,
                beaten,
            )
        # A take that plays lists the newer attempts it beat; one that does not, every other.
        passed = tuple(
            _lost_to(verdict, chosen) if verdict.usable else verdict
            for verdict in seen
            if verdict is not chosen and (verdict.attempt > chosen.attempt or not chosen.usable)
        )
        if passed:
            LOG.info(
                "%s: attempt %d counts, over %s",
                spec.label,
                chosen.attempt,
                [verdict.attempt for verdict in passed],
            )
        return Outcome(chosen, passed)

    def _kept(self, spec: Spec, groups: Mapping[int, _Group], kept: int) -> Outcome:
        """The attempt the skeleton keeps, unless a newer take passed its review; a kept attempt
        that no longer plays is refused with its reason and never swapped for another."""
        newer: list[Verdict] = []
        for attempt in sorted((number for number in groups if number > kept), reverse=True):
            verdict = self._verdict(spec, groups[attempt])
            if verdict.usable and verdict.passed:
                LOG.info(
                    "%s: attempt %d passed its review and replaces the kept attempt %d",
                    spec.label,
                    attempt,
                    kept,
                )
                lost = (_unreviewed(other, verdict) if other.usable else other for other in newer)
                return Outcome(verdict, tuple(lost))
            newer.append(verdict)
        chosen = self._verdict(spec, groups[kept])
        passed = tuple(
            _held_by_the_skeleton(other, kept) if other.usable else other for other in newer
        )
        if not chosen.usable:
            reason = _reason(
                f"attempt {kept}, which the skeleton keeps, is no use: {chosen.reason}"
            )
            LOG.warning("%s: %s", spec.label, reason)
            return Outcome(replace(chosen, reason=reason), passed)
        if passed:
            LOG.info(
                "%s: the kept attempt %d counts, over %s",
                spec.label,
                kept,
                [verdict.attempt for verdict in passed],
            )
        return Outcome(chosen, passed)

    def window(self, spec: ShotSpec, outcome: Outcome) -> Outcome:
        """The window of the shot laid on the attempt that counts; a refused attempt stays so."""
        if not isinstance(spec, ShotSpec):
            raise ValueError(f"spec must be a ShotSpec, got {quoted(spec)}")
        if not isinstance(outcome, Outcome):
            raise ValueError(f"outcome must be an Outcome, got {quoted(outcome)}")
        if spec.clip_range is None:
            return outcome
        backwards = _backwards_outcome(spec)
        if backwards is not None:
            return backwards
        chosen = outcome.chosen
        facts = chosen.facts
        if not chosen.usable:
            return self._clean_fill(spec, outcome)
        if facts is None:
            return outcome
        window = spec.clip_range
        if spec.take_from is None:
            chosen, window = _into_usable(spec, chosen)
        return replace(outcome, chosen=_ranged(spec.label, window, chosen, facts))

    def _clean_fill(self, spec: ShotSpec, outcome: Outcome) -> Outcome:
        """A shot with no take that plays gets the longest clean stretch of a take its review sent
        back, laid at the window the plan wants; the shot stays refused and says so."""
        wanted = spec.clip_range or ((0.0, spec.planned_s) if spec.planned_s else None)
        if spec.origin != "generated" or spec.take_from is not None or wanted is None:
            return outcome
        refused = [v for v in (outcome.chosen, *outcome.passed_over) if _redone(v)]
        found = tuple(CleanWindow(v.attempt, span) for v in refused for span in _stretches(v))
        best = longest_clean(found)
        if best is None:
            return outcome
        verdict = next(v for v in refused if v.attempt == best.attempt)
        window = usable_window(wanted, (best.span,))
        try:
            facts = self._tools.prober.probe(cast("FileClaim", verdict.claim).path)
        except ProbeError as error:
            LOG.warning(
                "%s: the clean window of attempt %d is not used: %s",
                spec.label,
                best.attempt,
                error,
            )
            return outcome
        placed = _ranged(spec.label, window, replace(verdict, facts=facts, window=window), facts)
        if placed.kind is not verdict.kind:
            return outcome
        LOG.info(
            "%s: no take passed; attempt %d fills it from %s", spec.label, best.attempt, window
        )
        rest = tuple(v for v in (outcome.chosen, *outcome.passed_over) if v is not verdict)
        return Outcome(replace(placed, clean=found), rest)

    def reuse(self, spec: ShotSpec, take: Outcome | None) -> Outcome | None:
        """The outcome of a shot that plays a window of a take, from the outcome of that take."""
        if not isinstance(spec, ShotSpec) or spec.take_from is None:
            raise ValueError(f"spec must be a ShotSpec that takes from a shot, got {quoted(spec)}")
        if take is not None and not isinstance(take, Outcome):
            raise ValueError(f"take must be an Outcome or None, got {quoted(take)}")
        if take is None:
            return None
        chosen = take.chosen
        if chosen.usable:
            return self.window(spec, Outcome(chosen))
        reason = _reason(f"the take of shot {quoted(spec.take_from)} is no use: {chosen.reason}")
        LOG.warning("%s: %s", spec.label, reason)
        return Outcome(replace(chosen, reason=reason))

    def qc(self, spec: ShotSpec, verdict: Verdict, timeline: Timeline) -> tuple[QcFinding, ...]:
        """Bind's findings and the probe's, fails first, judged at the project's rate and size."""
        if not isinstance(spec, ShotSpec):
            raise ValueError(f"spec must be a ShotSpec, got {quoted(spec)}")
        if not isinstance(verdict, Verdict):
            raise ValueError(f"verdict must be a Verdict, got {quoted(verdict)}")
        if not isinstance(timeline, Timeline):
            raise ValueError(f"timeline must be a Timeline, got {quoted(timeline)}")
        probed: tuple[QcFinding, ...] = ()
        if verdict.facts is not None:
            expectation = Expectation(
                planned_s=spec.expected_s,
                fps=timeline.fps,
                size=timeline.size,
                audio_content=spec.audio_content,
                origin=spec.origin,
            )
            probed = self._tools.rules.findings_for(verdict.facts, expectation)
        # False sorts before True and the sort is stable, so the fails lead in their own order.
        return tuple(sorted((*verdict.findings, *probed), key=lambda found: found.level != "fail"))

    def _verdict(self, spec: Spec, group: _Group) -> Verdict:
        there = [claim for claim in group.claims if present(claim.path)]
        if len(there) > 1:
            return _ambiguous(spec, group.attempt, there)
        if there:
            return self._from_file(spec, group, there[0])
        if group.claims:
            return _missing_file(group)
        return _from_entries(group)

    def _from_file(self, spec: Spec, group: _Group, claim: FileClaim) -> Verdict:
        producer = claim.entry or _best_delivered(group.entries)
        base = Verdict(group.attempt, VerdictKind.USABLE, "", producer=producer)
        state = _undelivered_state(group)
        try:
            sha256 = self._tools.hasher.digest(claim.path)
        except OSError as error:
            why = f"{quoted(claim.name)} cannot be read: {error.strerror or error}"
            return _unreadable(spec, base, why + _clause(state))
        record = _record_of(producer, claim.path, sha256)
        base = replace(base, claim=claim, sha256=sha256, record=record)
        held = _held_back(spec, base, record)
        if held is not None:
            return held
        review = None if record is None else record.review
        base = replace(base, passed=review is not None and review.verdict == "pass")
        try:
            facts = self._tools.prober.probe(claim.path)
        except FfprobeUnavailableError:
            raise
        except ProbeError as error:
            return _unreadable(spec, base, str(error) + _clause(state))
        base = replace(base, facts=facts, findings=_ledger_findings(claim, producer, sha256))
        failing = spec.first_fail(self._tools.rules, facts)
        if failing is not None:
            message = clipped(failing.message, PROBE_MESSAGE_LIMIT)
            reason = f"the probe fails the file ({failing.code}): {message}{_clause(state)}"
            LOG.warning("%s: %s", spec.label, _reason(reason))
            return replace(base, kind=VerdictKind.PROBE_FAILED, reason=_reason(reason))
        if state is not None:
            LOG.info(
                "%s attempt %d: the file counts although the ledger says %s",
                spec.label,
                group.attempt,
                state,
            )
        return base


def _record_of(producer: LedgerEntry | None, path: Path, sha256: str) -> LedgerFile | None:
    """The ledger's record of these bytes: by hash where it kept one, else by path."""
    files = () if producer is None else producer.files
    return next(
        (f for f in files if (f.sha256 == sha256 if f.sha256 is not None else f.path == path)),
        None,
    )


def _any_passed(groups: Mapping[int, _Group], below: int) -> bool:
    """Whether the ledger holds a passed review of a file of an attempt older than `below`."""
    return any(
        file.review is not None and file.review.verdict == "pass"
        for attempt, group in groups.items()
        if attempt < below
        for entry in group.entries
        for file in entry.files
    )


def _ledger_kept(groups: Mapping[int, _Group]) -> int | None:
    """The attempt of the file the ledger keeps, when its review passed; a shot has one kept file,
    and of two from joined ledgers the newer attempt counts. None when the ledger keeps none."""
    return max(
        (
            attempt
            for attempt, group in groups.items()
            for entry in group.entries
            for file in entry.files
            if file.kept_and_passed
        ),
        default=None,
    )


def _ledger_keeps(verdict: Verdict) -> bool:
    """Whether the bytes of a passed take are the ones the ledger keeps."""
    return verdict.record is not None and verdict.record.kept_and_passed


def _kept_attempt(evidence: Evidence) -> int | None:
    """The attempt of the file the skeleton keeps, as the heaviest claim on it numbers the file, so
    a ledger that counts its attempts again still finds it; None when the skeleton keeps none."""
    kept = {claim.path for claim in evidence.claims if claim.kept}
    merged = merge_claims(evidence.claims)
    return next((claim.attempt for claim in merged if claim.path in kept), None)


def _held_by_the_skeleton(verdict: Verdict, kept: int) -> Verdict:
    """A usable newer take that lost to the attempt the skeleton keeps, with the reason it lost."""
    reason = f"nobody passed its review, and the skeleton keeps attempt {kept}"
    return replace(verdict, reason=reason)


def _unreviewed(verdict: Verdict, chosen: Verdict) -> Verdict:
    """A usable take that lost to an older one its review passed, with the reason it lost."""
    reason = f"nobody reviewed it, and attempt {chosen.attempt} passed its review"
    return replace(verdict, reason=reason)


def _lost_to(verdict: Verdict, chosen: Verdict) -> Verdict:
    """A usable newer take with the reason it lost: a passed one lost only to the ledger's keep."""
    if not verdict.passed:
        return _unreviewed(verdict, chosen)
    reason = f"its review passed too, and the ledger keeps attempt {chosen.attempt}"
    return replace(verdict, reason=reason)


def _stretches(verdict: Verdict) -> tuple[UsableSpan, ...]:
    return () if verdict.record is None else verdict.record.usable or ()


def _redone(verdict: Verdict) -> bool:
    """Whether the review sent the take back and the ledger marks stretches of it clean."""
    sent_back = verdict.kind is VerdictKind.REDO and verdict.claim is not None
    return sent_back and bool(_stretches(verdict))


def _held_back(spec: Spec, base: Verdict, record: LedgerFile | None) -> Verdict | None:
    """The verdict of a file its review sends back or a QC blocker holds; None for any other."""
    if record is None:
        return None
    review = record.review
    blockers = [f"{mark.code} ({mark.disposition})" for mark in record.qc if mark.blocks]
    if review is not None and review.verdict == "redo":
        kind, code = VerdictKind.REDO, "review_redo"
        reason = _reason("the review says redo" + (f": {review.reason}" if review.reason else ""))
    elif blockers:
        kind, code = VerdictKind.BLOCKED, "qc_blocker"
        reason = _reason(f"QC holds the take back with a blocker: {capped(blockers, 3)}")
    elif (bare := _bare_fault(spec, record)) is not None:
        kind, code, reason = VerdictKind.BLOCKED, "uncovered_fault", _reason(bare)
    else:
        return None
    LOG.warning("%s attempt %d: %s", spec.label, base.attempt, reason)
    return replace(base, kind=kind, reason=reason, findings=(QcFinding("fail", code, reason),))


def _bare_fault(spec: Spec, record: LedgerFile) -> str | None:
    """Why a take its review passed under an insert would still play with its fault bare."""
    under = record.under_insert
    if under is None:
        return None
    if not isinstance(spec, ShotSpec):
        return (
            f"the review keeps a stem under the insert {quoted(under.insert)}, which it cannot have"
        )
    window = spec.clip_range
    if window is not None and record.usable:
        # The insert is judged against the window bind lays, the one fitted to the usable stretch.
        window = placed_window(window, record.usable)
    start = 0.0 if window is None else window[0]
    return uncovered(under, spec.inserts, start, spec.shot_id)


def _ambiguous(spec: Spec, attempt: int, there: Sequence[FileClaim]) -> Verdict:
    names = sorted((claim.name for claim in there), key=lambda name: (natural_key(name), name))
    quoted_names = [quoted(name) for name in names]
    shown = and_list(quoted_names) if len(names) == 2 else capped(quoted_names, 2)
    count = "two" if len(names) == 2 else str(len(names))
    reason = _reason(f"{count} files bind to attempt {attempt}: {shown}")
    LOG.warning("%s: %s", spec.label, reason)
    finding = QcFinding("fail", "ambiguous_files", reason)
    return Verdict(attempt, VerdictKind.AMBIGUOUS, reason, findings=(finding,))


def _unreadable(spec: Spec, base: Verdict, why: str) -> Verdict:
    reason = _reason(why)
    LOG.warning("%s: %s", spec.label, reason)
    finding = QcFinding("fail", UNREADABLE_CODE, reason)
    return replace(base, kind=VerdictKind.UNREADABLE, reason=reason, findings=(finding,))


def _require_spec(spec: object) -> None:
    if not isinstance(spec, ShotSpec | StemSpec):
        raise ValueError(f"spec must be a ShotSpec or a StemSpec, got {quoted(spec)}")


def _require_evidence(evidence: object) -> None:
    if not isinstance(evidence, Evidence):
        raise ValueError(f"evidence must be an Evidence, got {quoted(evidence)}")


def _backwards_outcome(spec: Spec) -> Outcome | None:
    """The outcome of a window that ends before it starts, or None for one that does not."""
    window = spec.clip_range
    if window is None or window[1] > window[0]:
        return None
    return Outcome(_backwards(spec.label, window))


def _backwards(label: str, clip_range: tuple[float, float]) -> Verdict:
    """A range that ends before it starts is wrong whatever the clip is, so no file is read."""
    start_s, end_s = clip_range
    reason = f"the range runs backwards: out_s {end_s:g} is not after in_s {start_s:g}"
    LOG.warning("%s: %s", label, reason)
    finding = QcFinding("fail", "source_range_invalid", reason)
    return Verdict(1, VerdictKind.RANGE_INVALID, reason, findings=(finding,))


def _ranged(
    label: str, clip_range: tuple[float, float], base: Verdict, facts: MediaFacts
) -> Verdict:
    frames, problem = _place_range(clip_range, facts)
    if problem is None:
        return replace(base, frames=frames)
    LOG.warning("%s: %s", label, problem)
    finding = QcFinding("fail", "source_range_invalid", problem)
    return replace(
        base,
        kind=VerdictKind.RANGE_INVALID,
        reason=problem,
        findings=(*base.findings, finding),
    )


def _missing_file(group: _Group) -> Verdict:
    names = sorted(
        (claim.name for claim in group.claims), key=lambda name: (natural_key(name), name)
    )
    first = quoted(names[0])
    shown = f"{first}{and_more(len(names), 1)} are" if len(names) > 1 else f"{first} is"
    reason = _reason(f"{shown} listed but not there{_clause(_undelivered_state(group))}")
    finding = QcFinding("fail", "file_not_found", reason)
    return Verdict(group.attempt, VerdictKind.NOT_FOUND, reason, findings=(finding,))


def _from_entries(group: _Group) -> Verdict:
    """The verdict of an attempt that no file stands for: only the ledger has a say."""
    latest = max(group.entries, key=lambda entry: entry.index)
    attempt = group.attempt
    if latest.delivered:
        reason = f"the ledger says {latest.state} but lists no file"
        finding = QcFinding("fail", "file_not_found", reason)
        return Verdict(attempt, VerdictKind.NOT_FOUND, reason, findings=(finding,), producer=latest)
    if latest.state == REFUSED:
        kind = f"error kind {quoted(latest.error_kind)}" if latest.error_kind else "no error kind"
        reason = _reason(f"the provider refused the request, with {kind} in the ledger")
        finding = QcFinding("fail", "provider_refused", reason)
        return Verdict(attempt, VerdictKind.PROVIDER_REFUSED, reason, findings=(finding,))
    if latest.state in WAITING_STATES:
        reason = f"the ledger says {latest.state}, not fetched yet"
        return Verdict(attempt, VerdictKind.NOT_FETCHED, reason)
    return Verdict(attempt, VerdictKind.ENDED, f"the ledger says {latest.state}")
