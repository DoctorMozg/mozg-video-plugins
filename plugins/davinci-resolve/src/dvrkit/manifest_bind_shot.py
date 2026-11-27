"""dvr-manifest bind, one shot: the manifest entry that a plan and a verdict add up to."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import cast

from dvrkit.conform_manifest import CLEAN_WINDOW
from dvrkit.manifest_bind_io import ID_RULE, BindRefused, PathBook, is_valid_id
from dvrkit.manifest_bind_judge import Outcome, ShotJudge, ShotSpec, Timeline, Verdict
from dvrkit.manifest_bind_ledger import LedgerEntry
from dvrkit.manifest_lift import probe_record
from dvrkit.probe import MediaFacts
from dvrkit.probe_rules import STILL_ORIGINS
from dvrkit.report import clipped, quoted
from dvrkit.validate import require_text, require_whole

LOG = logging.getLogger(__name__)

STILL_SECONDS = 3.0
PLACEHOLDER_SECONDS = 1.0
# The note is read in a list of shots, so what bind adds to it stays short.
NOTE_LIMIT = 800
STALE_REASON = "the skeleton marks it stale, and bind keeps that"
FOOTAGE = "footage"
GENERATED = "generated"
# What bind decides from what it found; whatever a skeleton wrote for these was only a plan.
OWNED = frozenset(
    {"status", "file", "sha256", "attempt", "qc", "source_in_frame", "source_out_frame"}
)
SHOT_KEYS = (
    "shot_id",
    "scene_id",
    "order",
    "origin",
    "status",
    "planned_s",
    "attempt",
    "file",
    "sha256",
    "source_in_frame",
    "source_out_frame",
    "clip_id",
    "graded",
    "in_s",
    "out_s",
    "take_from",
    "insert_over",
    "at_s",
    "insert_sound",
    "fills",
    "transition_in",
    "audio_content",
    "song_sync",
    "generation",
    "continuity_from",
    "key",
    "criticality",
    "fallback",
    "qc",
    "note",
    "keep_in_frame",
)
GENERATION_KEYS = (
    "provider",
    "model",
    "seed",
    "prompt",
    "reference_ids",
    "request_id",
    "ledger_tool_use_id",
)


@dataclass(frozen=True)
class BuiltShot:
    """A manifest shot, and what the summary and the manifest id need to know of it."""

    document: Mapping[str, object]
    status: str
    reason: str | None = None
    sha256: str | None = None

    @property
    def shot_id(self) -> str:
        return str(self.document["shot_id"])


@dataclass(frozen=True)
class Length:
    """The planned_s of a shot that has no plan, and whether a clip measured it."""

    seconds: float
    measured: bool
    note: str | None = None


def in_schema_order(fields: Mapping[str, object], order: Sequence[str]) -> dict[str, object]:
    """The fields in the order the schema lists them; any it does not list stay last."""
    rank = {key: place for place, key in enumerate(order)}
    return dict(sorted(fields.items(), key=lambda item: rank.get(item[0], len(rank))))


def length_of(facts: MediaFacts | None, origin: str) -> Length:
    """What a shot with no plan runs for: what its clip measures, else a stated default."""
    if origin in STILL_ORIGINS:
        return Length(
            STILL_SECONDS, False, f"planned_s is {STILL_SECONDS:g} s, the default for a still."
        )
    seconds = _measured(facts)
    if seconds is not None:
        return Length(seconds, True)
    return Length(
        PLACEHOLDER_SECONDS,
        False,
        f"planned_s is a {PLACEHOLDER_SECONDS:g} s placeholder: no clip says how long it runs.",
    )


def _measured(facts: MediaFacts | None) -> float | None:
    if facts is None or facts.kind != "video" or facts.video is None:
        return None
    video = facts.video
    if video.frames and video.r_frame_rate is not None:
        seconds = round(video.frames / video.r_frame_rate.value, 3)
    elif facts.duration_s:
        seconds = round(facts.duration_s, 3)
    else:
        return None
    return seconds if seconds > 0 else None


def status_of(verdict: Verdict, planned: Mapping[str, object] | None) -> str:
    """The status a verdict gives a shot or stem, which stays stale when its plan says stale."""
    # Whether a file is out of date is the plan's knowledge, so a stale shot stays stale.
    if verdict.usable and planned is not None and planned.get("status") == "stale":
        return "stale"
    return verdict.status


def attention_of(status: str, verdict: Verdict) -> str | None:
    """Why a shot or stem is not in order, or None when it is."""
    if status == "stale":
        return STALE_REASON
    if status == "refused" and verdict.clean and verdict.window is not None:
        return f"{verdict.reason}; {_clean_sentence(verdict).lower()}"
    return verdict.reason if status in ("refused", "missing") else None


def _generation(planned: object, producer: LedgerEntry | None) -> dict[str, object]:
    """The plan's generation block, with what the ledger knows of the request laid over it."""
    merged = dict(planned) if isinstance(planned, Mapping) else {}
    if producer is not None:
        merged["provider"] = producer.provider
        merged["model"] = producer.endpoint
        if producer.request_id is not None:
            merged["request_id"] = producer.request_id
        merged["ledger_tool_use_id"] = producer.tool_use_id
    return in_schema_order(merged, GENERATION_KEYS)


def _ledger_qc(verdict: Verdict) -> list[dict[str, object]]:
    """The QC records the ledger keeps for the bytes bound, as it wrote them."""
    file = verdict.record
    marks = () if file is None else file.qc
    return [dict(mark.record) for mark in marks if mark.record is not None]


def _runs_backwards(spec: ShotSpec) -> bool:
    return spec.clip_range is not None and spec.clip_range[1] <= spec.clip_range[0]


# Two lengths this close are the same one, as the manifest writes them to the microsecond.
_SAME_LENGTH_S = 1e-3


def _moved_note(spec: ShotSpec, window: tuple[float, float], user_kept: bool) -> str:
    start, end = window
    held = f"{start:g} to {end:g} s of the take"
    if user_kept:
        return f"The window is {held}, the stretch the user kept, not the planned one."
    if spec.planned_s is None or end - start >= spec.planned_s - _SAME_LENGTH_S:
        return f"The window is {held}, the stretch the ledger marks usable."
    return (
        f"The window is {held}, all the stretch the ledger marks usable, "
        f"{spec.planned_s - (end - start):.2f} s short of the {spec.planned_s:g} s planned."
    )


def _kept_by_user(verdict: Verdict) -> bool:
    spans = () if verdict.record is None else verdict.record.usable or ()
    return any(span.user for span in spans)


def _clean_sentence(verdict: Verdict) -> str:
    start, end = cast("tuple[float, float]", verdict.window)
    return (
        f"No take passed its review, and the clean window {start:g} to {end:g} s of refused "
        f"attempt {verdict.attempt} fills the place"
    )


def _clean_records(verdict: Verdict) -> list[dict[str, object]]:
    """One QC record for each clean stretch of the refused takes: what conform may fill from."""
    return [
        {
            "code": CLEAN_WINDOW,
            "category": "technical",
            "severity": "fyi",
            "disposition": "best_possible",
            "from_s": each.span.from_s,
            "to_s": each.span.to_s,
            "evidence": f"attempt {each.attempt} is refused; its review marks this stretch clean",
            "source": "check",
            "decided_by": "agent",
        }
        for each in verdict.clean
    ]


def _note(planned: object, outcome: Outcome, extra: Sequence[str]) -> str | None:
    """The plan's note first, then bind's sentences, cut so that a list of shots stays short."""
    bind = " ".join((*outcome.sentences, *extra))
    parts = [planned if isinstance(planned, str) and planned else None]
    parts.append(clipped(bind, NOTE_LIMIT) if bind else None)
    return " ".join(part for part in parts if part) or None


@dataclass(frozen=True)
class Unjudged:
    """No ledger was read; `reason` is the user's word for binding generated takes anyway."""

    reason: str | None = None

    def __post_init__(self) -> None:
        if self.reason is not None:
            require_text(self.reason, "reason")


def unjudged_record(reason: str) -> dict[str, object]:
    """The QC record of a take bound without anybody's verdict, on the user's word."""
    return {
        "code": "qc_unknown",
        "category": "technical",
        "severity": "issue",
        "disposition": "best_possible",
        "evidence": f"bound without a ledger, so no judge or review verdict was read: {reason}",
        "source": "check",
        "decided_by": "user",
    }


class ShotWriter:
    """Turns the verdict on a shot, and the plan for it if there is one, into a manifest shot."""

    def __init__(
        self,
        judge: ShotJudge,
        timeline: Timeline,
        book: PathBook,
        scene_id: str,
        unjudged: Unjudged | None = None,
    ) -> None:
        """`unjudged` is set when no ledger was read: a generated take then binds only with the
        user's reason, and carries a qc_unknown record."""
        if not isinstance(judge, ShotJudge):
            raise ValueError(f"judge must be a ShotJudge, got {quoted(judge)}")
        if not isinstance(timeline, Timeline):
            raise ValueError(f"timeline must be a Timeline, got {quoted(timeline)}")
        if not isinstance(book, PathBook):
            raise ValueError(f"book must be a PathBook, got {quoted(book)}")
        self._judge = judge
        self._timeline = timeline
        if not is_valid_id(scene_id):
            raise ValueError(f"scene_id must be {ID_RULE}, got {quoted(scene_id)}")
        if unjudged is not None and not isinstance(unjudged, Unjudged):
            raise ValueError(f"unjudged must be Unjudged or None, got {quoted(unjudged)}")
        self._book = book
        self._scene_id = scene_id
        self._unjudged = unjudged

    def write(
        self,
        order: int,
        spec: ShotSpec,
        outcome: Outcome | None,
        planned: Mapping[str, object] | None = None,
    ) -> BuiltShot:
        """The shot as found; `planned` is the skeleton's entry for it, None for a shot of files."""
        require_whole(order, "order", least=1)
        if not isinstance(spec, ShotSpec):
            raise ValueError(f"spec must be a ShotSpec, got {quoted(spec)}")
        if outcome is not None and not isinstance(outcome, Outcome):
            raise ValueError(f"outcome must be an Outcome or None, got {quoted(outcome)}")
        if planned is not None and not isinstance(planned, Mapping):
            raise ValueError(f"planned must be an object or None, got {quoted(planned)}")
        if outcome is None:
            if planned is None:
                raise ValueError(f"shot {quoted(spec.shot_id)} has neither a plan nor an outcome")
            return self._kept(planned)
        return self._found(order, spec, outcome, planned)

    @staticmethod
    def _kept(planned: Mapping[str, object]) -> BuiltShot:
        """A planned shot that nothing was found for stays as its plan has it."""
        status = str(planned.get("status"))
        sha256 = planned.get("sha256")
        reason = None
        if status not in ("planned", "ok"):
            reason = f"the skeleton says {status}, and nothing was found to change that"
        return BuiltShot(dict(planned), status, reason, sha256 if isinstance(sha256, str) else None)

    def _found(
        self, order: int, spec: ShotSpec, outcome: Outcome, planned: Mapping[str, object] | None
    ) -> BuiltShot:
        verdict = outcome.chosen
        judged, extra = spec, []
        if planned is None:
            length = length_of(verdict.facts, spec.origin)
            fields = self._fresh(order, spec, length)
            # A placeholder or a default is no promise, so the probe must not hold the clip to it.
            judged = replace(spec, planned_s=length.seconds if length.measured else None)
            extra = [] if length.note is None else [length.note]
        else:
            fields = {key: value for key, value in planned.items() if key not in OWNED}
        status = status_of(verdict, planned)
        fields["status"] = status
        fields.update(self._evidence(spec, verdict))
        if verdict.window is not None:
            fields["in_s"], fields["out_s"] = verdict.window
            extra.append(
                _clean_sentence(verdict) + "."
                if verdict.clean
                else _moved_note(spec, verdict.window, _kept_by_user(verdict))
            )
        if _runs_backwards(spec):
            # The checker fails a backwards range in any shot, so the numbers stay in the note.
            fields.pop("in_s", None)
            fields.pop("out_s", None)
        generation = _generation(fields.get("generation"), verdict.producer)
        if generation:
            fields["generation"] = generation
        findings = self._judge.qc(judged, verdict, self._timeline)
        checked = (probe_record(found.level, found.code, found.message) for found in findings)
        records = [
            *self._unknown(spec, verdict),
            *_ledger_qc(verdict),
            *_clean_records(verdict),
            *checked,
        ]
        if records:
            fields["qc"] = records
        note = _note(fields.pop("note", None), outcome, extra)
        if note is not None:
            fields["note"] = note
        return BuiltShot(
            in_schema_order(fields, SHOT_KEYS),
            status,
            attention_of(status, verdict),
            verdict.sha256,
        )

    def _unknown(self, spec: ShotSpec, verdict: Verdict) -> list[dict[str, object]]:
        """The qc_unknown record of a generated take bound without a ledger; refused unaccepted."""
        if self._unjudged is None or not verdict.usable or spec.origin != GENERATED:
            return []
        reason = self._unjudged.reason
        if reason is None:
            raise BindRefused(
                f"shot {quoted(spec.shot_id)} binds a generated take from files alone, and "
                "without a ledger no judge or review verdict on it is known: give --ledger, or "
                "--accept-unjudged REASON to bind such takes unjudged"
            )
        return [unjudged_record(reason)]

    def _fresh(self, order: int, spec: ShotSpec, length: Length) -> dict[str, object]:
        if length.note is not None:
            LOG.info("shot %s: %s", quoted(spec.shot_id), length.note)
        return {
            "shot_id": spec.shot_id,
            "scene_id": self._scene_id,
            "order": order,
            "origin": spec.origin,
            "planned_s": length.seconds,
        }

    def _evidence(self, spec: ShotSpec, verdict: Verdict) -> dict[str, object]:
        """The fields that come from what was found: the take, the file and the source frames."""
        fields: dict[str, object] = {}
        # Footage is one clip, cut in and out, and has no takes to number.
        if spec.origin != FOOTAGE:
            fields["attempt"] = verdict.attempt
        if verdict.claim is not None and verdict.sha256 is not None:
            fields["file"] = self._book.file_text(verdict.claim.path)
            fields["sha256"] = verdict.sha256
        if verdict.frames is not None:
            fields["source_in_frame"], fields["source_out_frame"] = verdict.frames
        return fields
