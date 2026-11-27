"""The rows of the journal joined by call, with the verdict that stands and the tags named."""

from __future__ import annotations

import os
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from falkit.journal_fields import SOURCES
from falkit.journal_rows import Row
from falkit.journal_tags import FILTER_TAG
from falkit.plan_model import id_problem
from falkit.text import quoted

VERDICT_FILTERS = ("pass", "redo", "unjudged")
FAILED_RESULTS = frozenset({"failed", "filtered", "unplayable"})


def step_problem(step: object) -> str | None:
    """Why `step` names no request of a plan, or None when it can name one."""
    problem = "must be a text" if not isinstance(step, str) else id_problem(step)
    return None if problem is None else f"{problem}, got {quoted(step)}"


def _first(values: Iterable[str | None]) -> str | None:
    return next((value for value in values if value is not None), None)


@dataclass(frozen=True)
class JournalCall:
    """Every row of one call, oldest first: what was sent, how it ended, who judged it."""

    call: str
    endpoint: str
    rows: tuple[Row, ...]

    @property
    def sent(self) -> Row | None:
        return next((row for row in self.rows if row.kind == "sent"), None)

    @property
    def outcomes(self) -> tuple[Row, ...]:
        return tuple(row for row in self.rows if row.kind == "outcome")

    @property
    def verdicts(self) -> tuple[Row, ...]:
        return tuple(row for row in self.rows if row.kind == "verdict")

    @property
    def started(self) -> float:
        return self.rows[0].t

    @property
    def request_id(self) -> str | None:
        return _first(row.head.request_id for row in self.rows)

    @property
    def film(self) -> str | None:
        return _first(row.head.film for row in self.rows)

    @property
    def plan_id(self) -> str | None:
        return _first(row.head.plan_id for row in self.rows)

    @property
    def step_id(self) -> str | None:
        return _first(row.head.step_id for row in self.rows)

    @property
    def prompt(self) -> str | None:
        sent = self.sent
        found = None if sent is None else (sent.mapping("input") or {}).get("prompt")
        return found if isinstance(found, str) else None

    @property
    def result(self) -> str | None:
        """How the latest outcome ended; None while no fetch has filed one."""
        outcomes = self.outcomes
        return outcomes[-1].text("result") if outcomes else None

    @property
    def context(self) -> Mapping[str, object]:
        """What the plan said the shot asked for, from the latest outcome that carries it."""
        for row in reversed(self.outcomes):
            found = row.mapping("context")
            if found is not None:
                return found
        return {}

    @property
    def failed(self) -> bool:
        return self.result in FAILED_RESULTS

    def _judged_by(self, by: str | None) -> tuple[Row, ...]:
        return tuple(row for row in self.verdicts if by is None or row.text("by") == by)

    def tags(self, by: str | None = None) -> tuple[str, ...]:
        """Each tag once in the order named; a call a content filter refused also has `filter`."""
        named: list[str] = []
        for row in self._judged_by(by):
            tags = row.fields.get("tags")
            if isinstance(tags, list):
                named.extend(tag for tag in tags if isinstance(tag, str))
        if any(row.text("result") == "filtered" for row in self.outcomes):
            named.append(FILTER_TAG)
        return tuple(dict.fromkeys(named))

    def standing(self, by: str | None = None) -> str | None:
        """pass or redo, or None where nobody judged. Each file keeps its latest verdict, the
        user's outranks the agent's and the agent's the judge's; one file to redo makes the call
        a redo.
        """
        latest: dict[object, Row] = {}
        for row in self._judged_by(by):
            held = latest.get(row.fields["file_sha256"])
            if held is None or _outranks(row, held):
                latest[row.fields["file_sha256"]] = row
        verdicts = {row.text("verdict") for row in latest.values()}
        if "redo" in verdicts:
            return "redo"
        return "pass" if verdicts else None

    def judged_by(self, by: str) -> bool:
        return bool(self._judged_by(by))


# A later verdict wins unless it comes from a lower rank: the judge never overwrites the agent,
# and neither overwrites the user.
_RANK = {"judge": 0, "agent": 1, "user": 2}


def _rank(row: Row) -> int:
    return _RANK.get(row.text("by") or "", 0)


def _outranks(row: Row, held: Row) -> bool:
    return _rank(row) >= _rank(held)


def join(rows: Sequence[Row]) -> tuple[JournalCall, ...]:
    """Groups rows by call, keeping the order in which the calls first appear."""
    grouped: dict[str, list[Row]] = {}
    for row in rows:
        grouped.setdefault(row.head.call, []).append(row)
    return tuple(
        JournalCall(call, found[0].head.endpoint, tuple(found)) for call, found in grouped.items()
    )


@dataclass(frozen=True)
class CallFilter:
    """Which calls to keep; each given condition must hold, and none given keeps every call."""

    film: str | None = None
    endpoint: str | None = None
    verdict: str | None = None
    tags: tuple[str, ...] = ()
    by: str | None = None
    # The id of a plan request; the same id in two films is two requests, so --film narrows it.
    step: str | None = None
    # A series folder: only calls of films inside it, which only a fetch with --plan names.
    series: str | None = None

    def __post_init__(self) -> None:
        if self.verdict is not None and self.verdict not in VERDICT_FILTERS:
            raise ValueError(
                f"verdict must be one of {', '.join(VERDICT_FILTERS)}, got {quoted(self.verdict)}"
            )
        if self.by is not None and self.by not in SOURCES:
            raise ValueError(f"by must be one of {', '.join(SOURCES)}, got {quoted(self.by)}")
        problem = None if self.step is None else step_problem(self.step)
        if problem is not None:
            raise ValueError(f"step is no request id: it {problem}")

    def keeps(self, call: JournalCall) -> bool:
        return (
            self._film_matches(call.film)
            and self._series_matches(call.film)
            and (self.endpoint is None or call.endpoint == self.endpoint)
            and (self.step is None or call.step_id == self.step)
            and (self.by is None or call.judged_by(self.by))
            and self._verdict_matches(call)
            and all(tag in call.tags(self.by) for tag in self.tags)
        )

    def apply(self, calls: Iterable[JournalCall]) -> tuple[JournalCall, ...]:
        return tuple(call for call in calls if self.keeps(call))

    def _film_matches(self, film: str | None) -> bool:
        if self.film is None:
            return True
        if film is None:
            return False
        wanted = self.film
        if os.sep in wanted:
            return Path(film) == Path(os.path.abspath(wanted))
        return Path(film).name == wanted

    def _series_matches(self, film: str | None) -> bool:
        if self.series is None:
            return True
        return film is not None and Path(film).is_relative_to(os.path.abspath(self.series))

    def _verdict_matches(self, call: JournalCall) -> bool:
        if self.verdict is None:
            return True
        standing = call.standing(self.by)
        return standing is None if self.verdict == "unjudged" else standing == self.verdict
