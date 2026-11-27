"""Builders of journal rows and files for the tests of the journal, its hooks and its commands."""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path

from fal_ledger_docs import ENDPOINT, SHA, FakeClock
from falkit.journal_rows import Head, Row
from falkit.journal_store import Journal

CALL = "toolu_1"
PROMPT = "a quiet street at dawn, the camera holds on the door"
FILM = "/films/harbour"
GARBAGE = b"this is not a row\n"
# A cut-off last row, as a crash in the middle of a write leaves it.
CUT_OFF = b'{"v":1,"kind":"sen'


class DiaryLock:
    """A lock that writes when it is taken and given back into a diary shared with another."""

    def __init__(self, name: str, diary: list[str]) -> None:
        self._name = name
        self._diary = diary

    @contextmanager
    def hold(self) -> Iterator[None]:
        self._diary.append(f"{self._name} taken")
        try:
            yield
        finally:
            self._diary.append(f"{self._name} given back")


class JournalRig:
    """Writes rows of the three kinds into a journal on a clock that moves one second a row."""

    def __init__(self, journal: Journal, clock: FakeClock) -> None:
        self.journal = journal
        self._clock = clock

    def _add(self, kind: str, head: Head, fields: Mapping[str, object]) -> Row:
        self._clock.now += 1
        return self.journal.add(kind, head, fields)

    def sent(
        self,
        call: str = CALL,
        *,
        endpoint: str = ENDPOINT,
        prompt: str = PROMPT,
        asked: bool = False,
        extra: Mapping[str, object] | None = None,
    ) -> Row:
        fields: dict[str, object] = {
            "tool": "submit_job",
            "input": {"prompt": prompt, **(extra or {})},
            "input_sha256": SHA,
        }
        if asked:
            fields["asked"] = True
        return self._add("sent", Head(call, endpoint), fields)

    def outcome(
        self,
        call: str = CALL,
        result: str = "verified",
        *,
        endpoint: str = ENDPOINT,
        film: str | None = None,
        plan_id: str | None = None,
        step_id: str | None = None,
        context: Mapping[str, object] | None = None,
        error: Mapping[str, object] | None = None,
        files: Sequence[Mapping[str, object]] | None = None,
    ) -> Row:
        fields: dict[str, object] = {"result": result}
        for name, value in (("context", context), ("error", error), ("files", files)):
            if value is not None:
                fields[name] = value if name != "files" else list(value)
        head = Head(call, endpoint, film=film, plan_id=plan_id, step_id=step_id)
        return self._add("outcome", head, fields)

    def verdict(
        self,
        call: str = CALL,
        verdict: str = "pass",
        *,
        by: str = "agent",
        tags: Sequence[str] = (),
        reason: str | None = None,
        sha: str = SHA,
        endpoint: str = ENDPOINT,
    ) -> Row:
        fields: dict[str, object] = {"by": by, "verdict": verdict, "file_sha256": sha}
        if tags:
            fields["tags"] = list(tags)
        if reason is not None:
            fields["reason"] = reason
        return self._add("verdict", Head(call, endpoint), fields)


def journal_text(journal: Journal) -> str:
    """The journal file as it lies on disk; empty where there is none yet."""
    path: Path = journal.path
    return path.read_text(encoding="utf-8") if path.exists() else ""


def put_raw(journal: Journal, data: bytes) -> None:
    """Writes the bytes as the whole journal file, as a crash or a hand edit would leave it."""
    journal.path.parent.mkdir(parents=True, exist_ok=True)
    journal.path.write_bytes(data)
