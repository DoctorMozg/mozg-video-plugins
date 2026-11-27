"""The `fal` section of a film's review page, made from the plan, the ledger and the files on disk.

falkit has no JSON Schema validator, so the document is built from typed code and the tests check
every document they write against the review-page schema in the repository's contracts/.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from falkit.errors import FalError
from falkit.estimate_core import PRECISION
from falkit.estimate_render import JsonObject
from falkit.estimate_render import Totals as PriceTotals
from falkit.fetch_attempt import rank_of
from falkit.fetch_frame import FRAME_EXTENSION, frame_stem
from falkit.file_review import Review
from falkit.journal_rows import Row
from falkit.journal_store import Journal, JournalFactory
from falkit.ledger_entry import Adoption, Entry
from falkit.ledger_export_qc import located
from falkit.ledger_money import charge_of
from falkit.moments import ledger_time
from falkit.plan_model import id_problem
from falkit.plan_status import PlanStatus, StepStatus, best_take
from falkit.qc_record import QcRecord, file_qc, journal_rows
from falkit.review_page_io import (
    CONTRACT_VERSION,
    Gate,
    QcAttempt,
    QcRow,
    ReviewFolder,
    with_qc,
)
from falkit.review_page_judge import FLAG, read_judge
from falkit.review_page_metrics import attempt_metrics, drift_of
from falkit.review_page_pairs import StandingTake, judged_pairs
from falkit.text import clipped, quoted
from falkit.validate import is_sha256, require_text

LOG = logging.getLogger(__name__)

SECTION = "fal"
# The order the page lists what needs a look in: the most serious first.
_LEVELS = ("error", "warning", "note")
_NO_REMARK = "No remark."
_REASON_CHARS = 120
# These calls keep the provider's message; every other end carries a reason of falkit's own.
_PROVIDER_SAID = ("refused", "failed")
# A QC note is one short line on the page; the whole evidence stays in the judge record.
_QC_NOTE_CHARS = 300


class SectionError(FalError):
    """The section cannot be made; every problem names the request it is about."""

    def __init__(self, problems: Sequence[str]) -> None:
        first = problems[0] if problems else "no reason was given"
        super().__init__(f"the fal section cannot be made, {len(problems)} problem(s): {first}")
        self.problems = tuple(problems)


@dataclass(frozen=True)
class FalSection:
    """The document, and what a report tells of it."""

    document: JsonObject
    attempts: int
    steps: int
    chosen: int
    needs: tuple[JsonObject, ...]


@dataclass(frozen=True)
class _Look:
    """A call of a request, with the first file it fetched and the verdict on that file."""

    item: StepStatus
    entry: Entry
    n: int
    record: Mapping[str, object] | None
    review: Review | None
    # Set where the call was made for another plan file and stands for the request by adoption.
    adopted: Adoption | None = None

    @property
    def label(self) -> str:
        return f"{self.item.step.id} t{self.n}"

    @property
    def sent_back(self) -> bool:
        return self.review is not None and self.review.verdict == "redo"


@dataclass
class _Notes:
    """What a build found: problems that stop the document, and things the person should see."""

    problems: list[str] = field(default_factory=list)
    needs: list[JsonObject] = field(default_factory=list)

    def need(self, level: str, text: str, shot: str | None = None) -> None:
        found: JsonObject = {"level": level, "text": text}
        if shot is not None:
            found["shot"] = shot
        self.needs.append(found)

    def ordered_needs(self) -> list[JsonObject]:
        return sorted(self.needs, key=lambda found: _LEVELS.index(str(found["level"])))


def _first_file(entry: Entry) -> Mapping[str, object] | None:
    return next(
        (each for each in entry.files if isinstance(each.get("path"), str) and each["path"]),
        None,
    )


def _review_of(entry: Entry, record: Mapping[str, object] | None) -> Review | None:
    digest = None if record is None else record.get("sha256")
    return entry.review_of(digest) if is_sha256(digest) else None


def _looks(status: PlanStatus) -> list[_Look]:
    """Every call of every request, in the order the calls were made."""
    found: list[_Look] = []
    for item in status.steps:
        entries = item.entries
        adopted = {take.entry.tool_use_id: take.adopted for take in item.takes if take.adopted}
        for entry in entries:
            record = _first_file(entry)
            found.append(
                _Look(
                    item,
                    entry,
                    rank_of(entry, entries),
                    record,
                    _review_of(entry, record),
                    adopted.get(entry.tool_use_id),
                )
            )
    return sorted(found, key=lambda look: (look.entry.started_at, look.entry.tool_use_id))


def _standing(status: PlanStatus, looks: Sequence[_Look]) -> frozenset[str]:
    """The call each request stands on: the take a pick the user applied names, else its best take
    that made something and was not sent back."""
    # falkit's own standing rule still counts a take judged `redo`, but the cut must not use one.
    by_call = {look.entry.tool_use_id: look for look in looks}
    chosen: set[str] = set()
    for item in status.steps:
        usable = [
            take
            for take in item.takes
            if take.entry.has_result and not by_call[take.entry.tool_use_id].sent_back
        ]
        pick = status.picks.get(item.step.id)
        applied = None if pick is None or not pick.applied else (pick.take, pick.sha256)
        picked = [take for take in usable if _named_by(by_call[take.entry.tool_use_id]) == applied]
        best = picked[0] if picked else best_take(usable)
        if best is not None:
            chosen.add(best.entry.tool_use_id)
    return frozenset(chosen)


def _named_by(look: _Look) -> tuple[str, object]:
    """The call and the hash of its file, as a pick names a take."""
    return look.entry.tool_use_id, None if look.record is None else look.record.get("sha256")


def _name_picks(status: PlanStatus, looks: Sequence[_Look], attempts: Sequence[JsonObject]) -> None:
    """Puts each request's latest pick on the attempt it names, with its other takes by their n."""
    n_of = {look.entry.tool_use_id: look.n for look in looks}
    for look, attempt in zip(looks, attempts, strict=True):
        pick = status.picks.get(look.item.step.id)
        if pick is None or pick.take != look.entry.tool_use_id:
            continue
        over = sorted(n_of[call] for call in pick.over if call in n_of)
        if over or pick.applied:
            attempt["pick"] = {
                "over": over,
                "both_orders": pick.both_orders,
                "applied": pick.applied,
                "why": pick.why,
            }


def _reason(entry: Entry) -> str | None:
    said = entry.error_message if entry.state in _PROVIDER_SAID else entry.reason
    return said if said and said.strip() else None


def _adoption_note(look: _Look, adoption: Adoption) -> str:
    """Said beside the take, because its prompt is not the one the plan holds now."""
    return (
        f"{look.label} stands by adoption from {adoption.origin} "
        f"({clipped(adoption.reason, _REASON_CHARS)}); the plan's prompt may read otherwise."
    )


def _verdict(review: Review) -> JsonObject:
    return {"ok": review.verdict == "pass", "text": review.reason or _NO_REMARK}


def _qc_note(look: _Look, record: QcRecord) -> str:
    said = look.label if record.evidence is None else f"{look.label}: {record.evidence}"
    return clipped(said, _QC_NOTE_CHARS)


def _qc_rows(look: _Look, attempt: JsonObject, rows: Sequence[Row]) -> list[QcRow]:
    """The findings on the fetched file of a call, under its shot, else its asset or request."""
    record = look.record
    digest = None if record is None else record.get("sha256")
    if record is None or not is_sha256(digest):
        return []
    # A plate has no shot, and its blocker must show all the same.
    key = str(attempt.get("shot") or attempt.get("asset") or look.item.step.id)
    found = file_qc(located(str(record["path"]), look.entry.cwd), str(digest), rows)
    return [
        QcRow(
            key,
            each.code,
            each.severity,
            each.source,
            each.disposition,
            each.decided_by,
            _qc_note(look, each),
            QcAttempt(look.item.step.id, look.n),
        )
        for each in found.records
    ]


class FalSectionBuilder:
    """Makes the section for one film: its links are counted from the film's review folder."""

    def __init__(
        self,
        folder: ReviewFolder,
        plan_file: Path,
        writer: str,
        gate: Gate | None = None,
        journal: JournalFactory = Journal.at_default_home,
    ) -> None:
        if not isinstance(folder, ReviewFolder):
            raise ValueError(f"folder must be a ReviewFolder, got {quoted(folder)}")
        if not isinstance(plan_file, Path) or not plan_file.is_absolute():
            raise ValueError(f"plan_file must be an absolute Path, got {quoted(plan_file)}")
        self._folder = folder
        self._plan_file = plan_file
        self._writer = require_text(writer, "writer")
        if gate is not None and not isinstance(gate, Gate):
            raise ValueError(f"gate must be a Gate or None, got {quoted(gate)}")
        self._gate = gate
        self._journal = journal

    def build(self, status: PlanStatus, price: PriceTotals, written_at: float) -> FalSection:
        """The section for the plan against the ledger; a problem in the data is a SectionError."""
        if not isinstance(status, PlanStatus):
            raise ValueError(f"status must be a PlanStatus, got {quoted(status)}")
        if not isinstance(price, PriceTotals):
            raise ValueError(f"price must be Totals of an estimate, got {quoted(price)}")
        notes = _Notes()
        looks = _looks(status)
        standing = _standing(status, looks)
        attempts = [
            self._attempt(look, look.entry.tool_use_id in standing, notes) for look in looks
        ]
        _name_chains(looks, attempts)
        _name_writers(looks, attempts)
        _link_repeats(looks, attempts, notes)
        _name_picks(status, looks, attempts)
        pairs = judged_pairs(status.plan, _standing_takes(looks, attempts))
        if pairs is not None:
            for problem in pairs.problems:
                notes.need("warning", f"{problem[0].upper()}{problem[1:]}.")
        qc = self._qc(looks, attempts, notes)
        plan = self._plan(status, price, notes)
        self._doubts(status, price, notes)
        if notes.problems:
            LOG.warning(
                "the fal section of %s has %d problem(s)", status.plan.plan_id, len(notes.problems)
            )
            raise SectionError(notes.problems)
        needs = notes.ordered_needs()
        document: JsonObject = {
            "contract_version": CONTRACT_VERSION,
            "section": SECTION,
            "written_at": ledger_time(written_at),
            "writer": self._writer,
        }
        if self._gate is not None:
            document["gate"] = self._gate.as_dict()
        document.update(needs=needs, plan=plan, attempts=attempts)
        if pairs is not None:
            document["pairs"] = list(pairs.pairs)
        drift = drift_of(status.plan, attempts)
        if drift:
            document["drift"] = drift
        document = with_qc(document, qc)
        steps = len({look.item.step.id for look in looks})
        LOG.info(
            "fal section of %s: %d attempt(s) of %d request(s), %d chosen, %d need(s)",
            status.plan.plan_id,
            len(attempts),
            steps,
            len(standing),
            len(needs),
        )
        return FalSection(document, len(attempts), steps, len(standing), tuple(needs))

    def _qc(
        self, looks: Sequence[_Look], attempts: Sequence[JsonObject], notes: _Notes
    ) -> list[QcRow]:
        """The QC rows of the files the cut stands on, in the order the calls were made."""
        rows, unread = journal_rows(self._journal)
        if unread is not None:
            notes.need("warning", f"{unread[0].upper()}{unread[1:]}.")
        # A replaced take is history: its open finding would read as one on the shot.
        return [
            row
            for look, attempt in zip(looks, attempts, strict=True)
            if attempt["chosen"] is True
            for row in _qc_rows(look, attempt, rows)
        ]

    def _plan(self, status: PlanStatus, price: PriceTotals, notes: _Notes) -> JsonObject:
        plan_id = status.plan.plan_id
        problem = id_problem(plan_id)
        if problem is not None:
            notes.problems.append(f"the plan id {problem}, got {quoted(plan_id)}")
        section: JsonObject = {"plan_id": plan_id, "file": self._folder.link(self._plan_file)}
        # A partial total would make the page warn of overspending that is only missing prices.
        if not price.unpriced:
            section["estimate_usd"] = price.expected_usd
        section["spent_usd"] = status.money.usd
        return section

    def _doubts(self, status: PlanStatus, price: PriceTotals, notes: _Notes) -> None:
        if price.unpriced:
            notes.need(
                "note",
                f"The estimate is left out: {price.unpriced} of {price.requests} request(s) "
                "cannot be priced.",
            )
        damage = [
            text
            for text in (
                f"{status.damaged_lines} damaged line(s)" if status.damaged_lines else "",
                "a cut-off last row" if status.cut_off_row else "",
            )
            if text
        ]
        if damage:
            notes.need(
                "error",
                f"The ledger has {' and '.join(damage)}, so attempts and spent money may be "
                "incomplete.",
            )

    def _attempt(self, look: _Look, chosen: bool, notes: _Notes) -> JsonObject:
        entry, step = look.entry, look.item.step
        shot = _checked_id(look, "shot", step.links.shot_id, notes)
        asset = _checked_id(look, "asset", step.links.asset_id, notes)
        attempt: JsonObject = {
            "step": step.id,
            "n": look.n,
            "kind": step.kind,
            "state": entry.state,
            "chosen": chosen,
        }
        if shot is not None:
            attempt["shot"] = shot
        if asset is not None:
            attempt["asset"] = asset
        attempt["usd"] = round(charge_of(entry), PRECISION)
        reason = _reason(entry)
        if reason is not None:
            attempt["reason"] = reason
        attempt.update(self._files(look, chosen, shot, notes))
        if look.adopted is not None:
            notes.need("note", _adoption_note(look, look.adopted), shot)
        if look.review is not None:
            attempt["verdict"] = _verdict(look.review)
        judge = self._judge(look, "file" in attempt, chosen, shot, notes)
        if judge is not None:
            attempt["judge"] = judge
        metrics = self._metrics(look, "file" in attempt, shot, notes)
        if metrics is not None:
            attempt["metrics"] = metrics
        attempt["endpoint"] = entry.endpoint
        attempt["at"] = ledger_time(entry.started_at)
        return attempt

    def _files(self, look: _Look, chosen: bool, shot: str | None, notes: _Notes) -> JsonObject:
        """The fetched file and the last frame beside it, linked only where they are on disk."""
        record = look.record
        if record is None:
            return {}
        if len(look.entry.files) > 1:
            notes.need(
                "note",
                f"{look.label} fetched {len(look.entry.files)} files; the page shows the first.",
                shot,
            )
        recorded = Path(str(record["path"]))
        link = self._link(recorded)
        # Only the take the cut stands on is a loss when its file is gone.
        level = "error" if chosen else "note"
        if link is None:
            notes.need(
                level,
                f"{look.label}: the recorded path {quoted(str(recorded))} cannot be linked.",
                shot,
            )
            return {}
        if not recorded.is_file():
            notes.need(level, f"{look.label}: the fetched file {link} is not on disk.", shot)
            return {}
        found: JsonObject = {"file": link}
        frame = recorded.with_name(frame_stem(recorded) + FRAME_EXTENSION)
        if frame.is_file():
            found["last_frame"] = self._folder.link(frame)
        return found

    def _judge(
        self, look: _Look, fetched: bool, chosen: bool, shot: str | None, notes: _Notes
    ) -> JsonObject | None:
        """The judge's record beside the fetched file; a flag no person has answered is a need."""
        if not fetched or look.record is None:
            return None
        read = read_judge(Path(str(look.record["path"])), look.record.get("sha256"))
        if read.problem is not None:
            notes.need("warning", f"{look.label}: {read.problem}.", shot)
            return None
        if read.word is None:
            return None
        # A person's verdict outranks the judge's, and a take the cut no longer stands on is moot.
        if read.word.decision == FLAG and chosen and look.review is None:
            LOG.info("%s is flagged by the physical judge", look.label)
            notes.need(
                "warning",
                f"{look.label} is flagged by the physical judge: {read.word.faults}",
                shot,
            )
        return read.word.block

    def _metrics(
        self, look: _Look, fetched: bool, shot: str | None, notes: _Notes
    ) -> JsonObject | None:
        """What the measures kept beside the fetched file for its very bytes."""
        digest = None if look.record is None else look.record.get("sha256")
        if not fetched or look.record is None or not is_sha256(digest):
            return None
        found, problem = attempt_metrics(Path(str(look.record["path"])), str(digest))
        if problem is not None:
            notes.need("warning", f"{look.label}: {problem}.", shot)
        return found

    def _link(self, file: Path) -> str | None:
        """The file as the page links it; None where a path of the contract cannot say it."""
        if not file.is_absolute():
            return None
        link = self._folder.link(file)
        return None if "\\" in link else link


def _name_chains(looks: Sequence[_Look], attempts: Sequence[JsonObject]) -> None:
    """Tell each fix and each redraw which request it works on, and link that file if fetched."""
    fetched = {
        look.item.step.id: str(attempt["file"])
        for look, attempt in zip(looks, attempts, strict=True)
        if "file" in attempt
    }
    for look, attempt in zip(looks, attempts, strict=True):
        step = look.item.step
        # The plan refuses a request with both, so at most one of the two is written.
        for key, target in (("repairs", step.fixes), ("redraws", step.redraws)):
            if target is None:
                continue
            link: JsonObject = {"step": target}
            if target in fetched:
                link["file"] = fetched[target]
            attempt[key] = link


def _name_writers(looks: Sequence[_Look], attempts: Sequence[JsonObject]) -> None:
    """Say on each attempt who wrote the prompt of its request, where the plan says."""
    for look, attempt in zip(looks, attempts, strict=True):
        source = look.item.step.prompt_source
        if source is not None:
            who: JsonObject = {"by": source.by}
            if source.agent is not None:
                who["agent"] = source.agent
            attempt["prompt"] = who


def _link_repeats(looks: Sequence[_Look], attempts: Sequence[JsonObject], notes: _Notes) -> None:
    """Put the page's link of the take the prefilter found repeated where the metrics file keeps
    its sha256, which the ledger contract wants and the page cannot open."""
    linked = {
        str(look.record["sha256"]): attempt["file"]
        for look, attempt in zip(looks, attempts, strict=True)
        if look.record is not None and is_sha256(look.record.get("sha256")) and "file" in attempt
    }
    for look, attempt in zip(looks, attempts, strict=True):
        metrics = attempt.get("metrics")
        prefilter = metrics.get("prefilter") if isinstance(metrics, dict) else None
        if not isinstance(prefilter, dict) or "duplicate_of" not in prefilter:
            continue
        repeated = linked.get(str(prefilter["duplicate_of"]))
        if repeated is not None:
            prefilter["duplicate_of"] = repeated
            continue
        del prefilter["duplicate_of"]
        shot = attempt.get("shot")
        notes.need(
            "note",
            f"{look.label} may repeat a take whose file the page cannot link.",
            shot if isinstance(shot, str) else None,
        )


def _standing_takes(
    looks: Sequence[_Look], attempts: Sequence[JsonObject]
) -> dict[str, StandingTake]:
    """The fetched take each request stands on, by request id, for the joints between them."""
    found: dict[str, StandingTake] = {}
    for look, attempt in zip(looks, attempts, strict=True):
        record = look.record
        digest = None if record is None else record.get("sha256")
        if attempt["chosen"] is not True or record is None or not is_sha256(digest):
            continue
        link, shot = attempt.get("file"), attempt.get("shot")
        found[look.item.step.id] = StandingTake(
            look.item.step.id,
            located(str(record["path"]), look.entry.cwd),
            str(digest),
            link if isinstance(link, str) else None,
            shot if isinstance(shot, str) else None,
        )
    return found


def _checked_id(look: _Look, name: str, value: str | None, notes: _Notes) -> str | None:
    """A shot or asset id of the plan, if the page can use it as a key; else a problem is noted."""
    if value is None:
        return None
    problem = id_problem(value)
    if problem is not None:
        notes.problems.append(f"{look.label}: the {name} id {problem}, got {quoted(value)}")
        return None
    return value
