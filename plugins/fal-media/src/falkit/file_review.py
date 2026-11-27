"""The verdict on a fetched file: it passes, or it is made again and the reason says why."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, get_args

from falkit.text import quoted
from falkit.validate import is_sha256

Verdict = Literal["pass", "redo"]
VERDICTS: tuple[Verdict, ...] = get_args(Verdict)


def check_verdict(verdict: object, reason: object) -> None:
    """A verdict the ledger can hold: pass or redo, and a redo says what is wrong."""
    if verdict not in VERDICTS:
        raise ValueError(f"verdict must be one of {', '.join(VERDICTS)}, got {quoted(verdict)}")
    if reason is None:
        if verdict == "redo":
            raise ValueError("a redo needs a reason: say what is wrong with the picture")
    elif not isinstance(reason, str) or not reason.strip():
        raise ValueError(f"reason must be a non-empty text, got {quoted(reason)}")


@dataclass(frozen=True)
class Review:
    """What was decided about one file, which is named by the hash of its bytes."""

    sha256: str
    verdict: str
    reason: str | None = None

    def __post_init__(self) -> None:
        if not is_sha256(self.sha256):
            raise ValueError(f"sha256 must be 64 lowercase hex digits, got {quoted(self.sha256)}")
        check_verdict(self.verdict, self.reason)

    def as_record(self) -> dict[str, str]:
        """The `review` object of a file in the generation-ledger document."""
        record = {"verdict": self.verdict}
        if self.reason is not None:
            record["reason"] = self.reason
        return record
