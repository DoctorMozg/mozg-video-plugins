"""dvr-manifest bind, the stems: the sound a ledger delivered, joined to the stems of a skeleton."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from dvrkit.manifest_bind_io import PathBook
from dvrkit.manifest_bind_judge import Evidence, ShotJudge, StemSpec, Verdict
from dvrkit.manifest_bind_ledger import LedgerEntry
from dvrkit.manifest_bind_shot import attention_of, in_schema_order, status_of
from dvrkit.prepare_facts import sound_seconds
from dvrkit.report import quoted
from dvrkit.validate import is_number, require_text

LOG = logging.getLogger(__name__)

VOICE = "voice"
# A native stem is the sound of its own picture, so no request makes one.
CUED_KINDS = ("music", "sfx", "ambience")
# What bind decides from what it found; whatever a skeleton wrote for these was only a plan.
STEM_OWNED = frozenset({"status", "file", "sha256"})
STEM_KEYS = (
    "stem_id",
    "kind",
    "status",
    "file",
    "sha256",
    "shot_id",
    "bed_for",
    "offset_s",
    "duration_s",
    "lead_s",
    "tail_s",
    "gain_db",
    "target_lufs",
    "filter",
    "trim_from_s",
    "fade_in_s",
    "fade_out_s",
    "loop",
    "duck_priority",
    "lip_sync",
    "voice",
    "note",
)


@dataclass(frozen=True)
class StemJoin:
    """Which stem a ledger entry gives its sound to, by the narration line or cue it names."""

    voices: frozenset[str]
    cued: frozenset[str]

    @classmethod
    def of(cls, stems: Iterable[Mapping[str, object]]) -> StemJoin:
        """The ids of the voice stems, and of the music, sfx and ambience stems, of a skeleton."""
        voices: set[str] = set()
        cued: set[str] = set()
        for stem in stems:
            kind, stem_id = stem.get("kind"), str(stem.get("stem_id"))
            if kind == VOICE:
                voices.add(stem_id)
            elif kind in CUED_KINDS:
                cued.add(stem_id)
        return cls(frozenset(voices), frozenset(cued))

    def stems_of(self, entry: LedgerEntry) -> tuple[str, ...]:
        """The stems an entry belongs to: the voice of its narration line, the sound of its cue."""
        found = []
        if entry.narration_id is not None and entry.narration_id in self.voices:
            found.append(entry.narration_id)
        if entry.cue_id is not None and entry.cue_id in self.cued:
            found.append(entry.cue_id)
        return tuple(found)

    @staticmethod
    def why_none(entry: LedgerEntry) -> str:
        """Why an entry that names a narration line or a cue belongs to no stem of the skeleton."""
        clauses = []
        if entry.narration_id is not None:
            clauses.append(
                f"names narration {quoted(entry.narration_id)}, "
                "which the skeleton has no voice stem for"
            )
        if entry.cue_id is not None:
            clauses.append(
                f"names cue {quoted(entry.cue_id)}, "
                "which the skeleton has no music, sfx or ambience stem for"
            )
        return "; ".join(clauses)


@dataclass(frozen=True)
class BuiltStem:
    """What bind made of a stem: what it found, and why the stem is not in order."""

    stem_id: str
    status: str
    # None when nothing was found for the stem, which then stays as the skeleton has it.
    found: Mapping[str, object] | None = None
    reason: str | None = None

    def __post_init__(self) -> None:
        require_text(self.stem_id, "stem_id")
        require_text(self.status, "status")

    def over(self, stem: Mapping[str, object]) -> dict[str, object]:
        """The stem of the skeleton with what bind found laid over it."""
        if self.found is None:
            return dict(stem)
        kept = {key: value for key, value in stem.items() if key not in STEM_OWNED}
        return in_schema_order({**kept, **self.found}, STEM_KEYS)


def _length(stem: Mapping[str, object], verdict: Verdict) -> float | None:
    """The length bind writes for a stem, or None to leave the plan's."""
    if not verdict.usable or verdict.facts is None:
        return None
    seconds = sound_seconds(verdict.facts)
    if seconds is None or seconds <= 0:
        return None
    # The planned length of a voice is a guess from its text; a cue's is where the edit wants it.
    if stem.get("kind") != VOICE and is_number(stem.get("duration_s")):
        return None
    return round(seconds, 3)


class StemWriter:
    """Weighs what the ledger delivered for each stem, and builds what the manifest will say."""

    def __init__(self, judge: ShotJudge, book: PathBook) -> None:
        if not isinstance(judge, ShotJudge):
            raise ValueError(f"judge must be a ShotJudge, got {quoted(judge)}")
        if not isinstance(book, PathBook):
            raise ValueError(f"book must be a PathBook, got {quoted(book)}")
        self._judge = judge
        self._book = book

    def write(self, stem: Mapping[str, object], evidence: Evidence) -> BuiltStem:
        """The stem as found; a stem with no entry stays as its skeleton has it."""
        if not isinstance(stem, Mapping):
            raise ValueError(f"stem must be an object, got {quoted(stem)}")
        stem_id = require_text(stem.get("stem_id"), "stem_id")
        if not isinstance(evidence, Evidence):
            raise ValueError(f"evidence must be an Evidence, got {quoted(evidence)}")
        outcome = self._judge.judge(StemSpec(stem_id), evidence)
        if outcome is None:
            return self._kept(stem_id, stem)
        verdict = outcome.chosen
        status = status_of(verdict, stem)
        found: dict[str, object] = {"status": status}
        if verdict.claim is not None and verdict.sha256 is not None:
            found["file"] = self._book.file_text(verdict.claim.path)
            found["sha256"] = verdict.sha256
        length = _length(stem, verdict)
        if length is not None:
            found["duration_s"] = length
        for finding in verdict.findings:
            if finding.level == "warn":
                LOG.warning("stem %s: %s", quoted(stem_id), finding.message)
        LOG.info("stem %s: %s, attempt %d", quoted(stem_id), status, verdict.attempt)
        return BuiltStem(stem_id, status, found, attention_of(status, verdict))

    @staticmethod
    def _kept(stem_id: str, stem: Mapping[str, object]) -> BuiltStem:
        """A stem that no entry names stays as its plan has it."""
        status = str(stem.get("status"))
        reason = None
        if status not in ("planned", "ok"):
            reason = f"the skeleton says {status}, and nothing was found to change that"
        return BuiltStem(stem_id, status, None, reason)
