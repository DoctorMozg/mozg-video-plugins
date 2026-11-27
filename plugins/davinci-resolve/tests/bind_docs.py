"""Ledgers, probe facts, claims and fakes for the dvr-manifest bind tests."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from dvrkit.manifest_bind_io import safe_resolve
from dvrkit.manifest_bind_judge import (
    Evidence,
    FileClaim,
    Outcome,
    ShotJudge,
    ShotSpec,
    Source,
    Spec,
)
from dvrkit.manifest_bind_ledger import LedgerEntry, LedgerFile
from dvrkit.probe import MediaFacts, Rate
from dvrkit.probe_rules import QcFinding
from ledger_docs import ENDPOINT
from probe_docs import healthy_media, healthy_video

GENERATED = ShotSpec("s1", "generated")
# A healthy stand-in clip has 5.041667 s of sound, which a stem states to the millisecond.
MEASURED_S = 5.042


def entry_of(
    state: str = "verified",
    *,
    attempt: int = 1,
    index: int = 0,
    shot_id: str | None = "s1",
    files: Sequence[LedgerFile] = (),
    error_kind: str | None = None,
    narration_id: str | None = None,
    cue_id: str | None = None,
) -> LedgerEntry:
    """A ledger entry as the reader hands it over, for tests that skip the ledger file."""
    return LedgerEntry(
        index=index,
        tool_use_id=f"toolu_{index}",
        endpoint=ENDPOINT,
        state=state,
        attempt=attempt,
        request_id=f"req-{index}",
        shot_id=shot_id,
        files=tuple(files),
        error_kind=error_kind,
        narration_id=narration_id,
        cue_id=cue_id,
    )


def sound_only(**changes: Any) -> MediaFacts:  # noqa: ANN401
    """What a generated voice or bed probes as: a sound and no picture."""
    return healthy_media(kind="audio", video=None, video_streams=0, **changes)


def thirty_fps() -> MediaFacts:
    """A healthy clip that runs at 30 fps, as the healthy 24 fps one runs at 24."""
    return healthy_media(
        video=healthy_video(
            r_frame_rate=Rate(30, 1), avg_frame_rate=Rate(30, 1), frames=151, frames_claimed=151
        )
    )


def take_facts(frames: int, fps: int = 24) -> MediaFacts:
    """A healthy clip of this many frames at this whole rate: a take of a known length."""
    video = healthy_video(
        frames=frames, frames_claimed=frames, r_frame_rate=Rate(fps, 1), avg_frame_rate=Rate(fps, 1)
    )
    return healthy_media(video=video)


def stand_in(folder: Path, name: str, data: bytes | None = None) -> Path:
    """A file that only has to exist: a fake prober answers for it, and its bytes tell it apart."""
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(name.encode() if data is None else data)
    return path


def folder_claim(path: Path, attempt: int = 1) -> FileClaim:
    return FileClaim(safe_resolve(path), path.name, attempt, Source.FOLDER)


def skeleton_claim(path: Path, attempt: int = 1) -> FileClaim:
    return FileClaim(safe_resolve(path), path.name, attempt, Source.SKELETON)


def ledger_claim(path: Path, entry: LedgerEntry, sha256: str | None = None) -> FileClaim:
    return FileClaim(safe_resolve(path), path.name, entry.attempt, Source.LEDGER, entry, sha256)


class FakeProber:
    """Answers from a table of file names, with a healthy 5 s clip for any other; counts calls."""

    def __init__(self, answers: Mapping[str, MediaFacts | Exception] | None = None) -> None:
        self._answers = dict(answers or {})
        self.calls: list[Path] = []

    @property
    def names(self) -> list[str]:
        return [path.name for path in self.calls]

    def answer(self, name: str, answer: MediaFacts | Exception) -> None:
        self._answers[name] = answer

    def probe(self, path: Path) -> MediaFacts:
        self.calls.append(path)
        answer = self._answers.get(path.name, healthy_media())
        if isinstance(answer, Exception):
            raise answer
        return replace(answer, path=path)


def outcome_of(
    judge: ShotJudge,
    spec: Spec = GENERATED,
    claims: tuple[FileClaim, ...] = (),
    entries: tuple[LedgerEntry, ...] = (),
) -> Outcome:
    """What the judge says of a shot or stem that has evidence; none is a test mistake."""
    outcome = judge.judge(spec, Evidence(claims, entries))
    assert outcome is not None
    return outcome


def codes(findings: tuple[QcFinding, ...]) -> list[tuple[str, str]]:
    return [(finding.level, finding.code) for finding in findings]
