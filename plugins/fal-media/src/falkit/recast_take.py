"""The take of a plan that a recast starts from: which try, which file, and how long it lasts."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from falkit.config import UPLOAD_MAX_BYTES
from falkit.fetch_attempt import attempt_of
from falkit.fetch_process import ProcessRunner
from falkit.ledger_cli_write import Refusal
from falkit.ledger_entry import Entry
from falkit.media_forms import seconds_text
from falkit.media_kinds import VIDEO
from falkit.media_look import look_at, named
from falkit.models import Models
from falkit.plan_model import Step
from falkit.plan_status import PlanStatus, StepStatus
from falkit.text import clipped, quoted
from falkit.validate import require_text, require_whole

LOG = logging.getLogger(__name__)

RECAST_ENDPOINT = "minimax/h3-max/recast"
_IDS_SHOWN = 8
_ID_CHARS = 40


@dataclass(frozen=True)
class SourceTake:
    """A fetched, verified try at a request: the video a recast replaces the face in."""

    step: Step
    attempt: int
    file: Path
    seconds: float


class TakeFinder:
    """Picks the try of a request that a recast works from, and looks at its file."""

    def __init__(self, models: Models, runner: ProcessRunner) -> None:
        recast = models.model_for(RECAST_ENDPOINT)
        self._shortest = recast.fact("source_min_seconds").number()
        self._longest = recast.fact("source_max_seconds").number()
        self._runner = runner

    def find(self, status: PlanStatus, request: str, attempt: int | None = None) -> SourceTake:
        """The newest verified try of the request, or the one numbered `attempt`; else a Refusal."""
        if not isinstance(status, PlanStatus):
            raise ValueError(f"status must be a PlanStatus, got {quoted(status)}")
        require_text(request, "request")
        if attempt is not None:
            require_whole(attempt, "attempt", 1)
        item = self._request(status, request)
        number, entry = self._try(item, attempt)
        file, seconds = self._video(request, number, entry)
        self._require_length(file, seconds)
        LOG.info("recast works from try %d of %s: %s, %s s", number, request, file, seconds)
        return SourceTake(item.step, number, file, seconds)

    @staticmethod
    def _request(status: PlanStatus, request: str) -> StepStatus:
        item = status.status_of(request)
        if item is None:
            steps = status.plan.steps
            ids = ", ".join(clipped(step.id, _ID_CHARS) for step in steps[:_IDS_SHOWN])
            more = ", ..." if len(steps) > _IDS_SHOWN else ""
            raise Refusal(
                f"the plan has no request {quoted(request)}; its requests are {ids}{more}"
            )
        if item.step.kind != "video":
            raise Refusal(f"{request} makes {item.step.kind}, and a recast works on a video")
        return item

    @staticmethod
    def _try(item: StepStatus, attempt: int | None) -> tuple[int, Entry]:
        tries = sorted(
            (
                (attempt_of(item.step.id, take.entry, item.entries), take.entry)
                for take in item.takes
            ),
            key=lambda each: (each[1].started_at, each[1].tool_use_id),
        )
        verified = [each for each in tries if each[1].state == "verified"]
        if attempt is None:
            if not verified:
                raise Refusal(
                    f"{item.step.id} has no verified take: fetch the result of a call with "
                    f"`falkit fetch` first (it has {len(tries)} call(s), none verified)"
                )
            return verified[-1]
        named_try = [each for each in tries if each[0] == attempt]
        if not named_try:
            held = ", ".join(str(number) for number, _ in verified) or "none"
            raise Refusal(f"{item.step.id} has no try {attempt}; the verified tries are {held}")
        number, entry = named_try[-1]
        if entry.state != "verified":
            raise Refusal(
                f"try {number} of {item.step.id} is {entry.state}, "
                "and a recast needs a verified take"
            )
        return number, entry

    def _video(self, request: str, number: int, entry: Entry) -> tuple[Path, float]:
        faults: list[str] = []
        for record in entry.files:
            recorded = record.get("path")
            if not isinstance(recorded, str) or not recorded.strip():
                continue
            path = Path(recorded)
            look = look_at(path, UPLOAD_MAX_BYTES, self._runner)
            if look.found is None:
                faults.append(look.problem or f"{named(path)} could not be looked at")
                continue
            seconds = look.found.probe.duration_s
            # A file with no length reads as a picture, so a missing length is no video either.
            if look.kind != VIDEO or seconds is None:
                faults.append(f"{named(path)} is a {look.kind}, not a video")
                continue
            return path, seconds
        reason = "; ".join(faults) if faults else "the ledger records no file for it"
        LOG.warning("try %d of %s has no usable video: %s", number, request, reason)
        raise Refusal(f"try {number} of {request} has no video file to work from: {reason}")

    def _require_length(self, file: Path, seconds: float) -> None:
        if self._shortest <= seconds <= self._longest:
            return
        LOG.warning("%s lasts %s s, outside the window of a recast", file.name, seconds)
        raise Refusal(
            f"{named(file)} lasts {seconds_text(seconds)} s, and a recast takes a source of "
            f"{seconds_text(self._shortest)} to {seconds_text(self._longest)} s"
        )
