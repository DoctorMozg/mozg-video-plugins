"""What `judge record` writes: the `.judge.json` beside the take, and the journal row."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from falkit.estimate_relip import relip_price, voice_input
from falkit.journal_store import JournalFactory
from falkit.judge_answer import Answer
from falkit.judge_cover import SUBJECT_BOX_KEY, PixelBox
from falkit.judge_decision import RelipOffer, Verdict, relip_offer
from falkit.judge_figures import FIGURES_KEY
from falkit.judge_files import JudgedFile
from falkit.judge_held import HELD_KEY
from falkit.judge_held_window import WINDOW_KEY
from falkit.judge_marks import MARKS_KEY
from falkit.judge_render import NOT_JUDGED, question_document
from falkit.judge_sheet import SheetQuestion
from falkit.judge_supersede import Supersede, plan_supersede, replace_record
from falkit.ledger_cli_write import Refusal
from falkit.ledger_export_file import write_new
from falkit.lip_offset import CANNOT_TELL, LipOffset, LipSyncRules
from falkit.metrics_file import MetricsFileError, read_metrics
from falkit.models import Models, UnpricedError
from falkit.plan_model import Step
from falkit.report_json import to_json
from falkit.review_journal import Judgement, journal_verdict
from falkit.strict_json import StrictJsonError, read_json_file
from falkit.text import clipped, quoted
from falkit.validate import is_number, is_whole

LOG = logging.getLogger(__name__)

SCHEMA_VERSION = 1
SUFFIX = ".judge.json"
_REASON_CHARS = 900
# Why a take synced to a voice had its lips read by nothing; the gate shows it as an open issue.
LIP_UNCHECKED_KEY = "lip_unchecked"
# The journal tag of a relip: the lips are the fault, though no judge question found it.
RELIP_TAG = "lips"


@dataclass(frozen=True)
class OfferedRelip:
    """A relip offered for the take, with the worst case of one, or why that is not known."""

    offer: RelipOffer
    worst_case_usd: float | None
    price_problem: str | None = None

    def as_document(self, accepted: bool) -> dict[str, object]:
        offer = self.offer
        return {
            "ms": offer.ms,
            "peak": offer.peak,
            "person": offer.person,
            "band": offer.band.name,
            "lead_ms": offer.band.lead_ms,
            "lag_ms": offer.band.lag_ms,
            "worst_case_usd": self.worst_case_usd,
            "accepted": accepted,
        }


def lip_reading(file: Path, sha256: str) -> tuple[LipOffset | None, str | None]:
    """The lip offset `measure sound` kept beside the take for these bytes; None, and why when a
    reading is there but cannot be used, where there is none."""
    try:
        measures = read_metrics(file, sha256)
    except MetricsFileError as error:
        LOG.warning("the lip offset of %s cannot be read: %s", file.name, error)
        return None, f"the lip offset cannot be read: {error}"
    found = None if measures is None else measures.get("lip_offset")
    if found is None:
        return None, None
    if not isinstance(found, dict) or not isinstance(found.get("readable"), bool):
        return None, f"the lip offset kept beside {file.name} is no reading: {quoted(found)}"
    person = found.get("person")
    named = person if isinstance(person, str) else None
    if found.get("follows") is False:
        peak = found.get("peak")
        if not is_number(peak):
            return None, f"the lip offset kept beside {file.name} does not follow but has no peak"
        return LipOffset(False, peak=float(peak), person=named, follows=False), None
    if not found["readable"]:
        return LipOffset(False, person=named), None
    ms, peak = found.get("ms"), found.get("peak")
    if not is_whole(ms) or not is_number(peak):
        return None, f"the lip offset kept beside {file.name} has no milliseconds or peak"
    return LipOffset(True, int(ms), float(peak), named), None


@dataclass(frozen=True)
class LipCheck:
    """What the lip measure gives a take's record: a relip offered, notes, and why the lips of a
    take synced to a voice went unread, which the gate shows as an open issue."""

    offered: OfferedRelip | None = None
    notes: tuple[str, ...] = ()
    unchecked: str | None = None


def lip_check(
    judged: JudgedFile, verdict: Verdict, step: Step, models: Models, rules: LipSyncRules
) -> LipCheck:
    """The relip offered for a take, priced, with what the agent is told besides."""
    if judged.kind != "video":
        return LipCheck()
    reading, problem = lip_reading(judged.path, judged.sha256)
    notes = () if problem is None else (problem,)
    voiced = voice_input(step) is not None
    offer = relip_offer(verdict, judged.kind, reading, rules)
    if offer is None:
        return LipCheck(None, notes, _unchecked(reading, rules) if voiced else None)
    if not voiced:
        LOG.info("no relip for %s: its speech is the take's own sound", step.id)
        return LipCheck(
            None,
            (
                *notes,
                f"{offer.describe()}, but the speech of {step.id} is the take's own sound and "
                "no voice input, so no relip can be offered; a retake is the way",
            ),
        )
    try:
        return LipCheck(OfferedRelip(offer, relip_price(models)), notes)
    except UnpricedError as error:
        LOG.warning("the relip offered for %s cannot be priced: %s", step.id, error)
        return LipCheck(OfferedRelip(offer, None, str(error)), notes)


def _unchecked(reading: LipOffset | None, rules: LipSyncRules) -> str | None:
    """Why the lips of a take synced to a voice are not checked; None when they were read."""
    if reading is None:
        why = "no lip offset is kept beside it (`falkit measure sound` keeps one)"
    elif rules.reading(reading) == CANNOT_TELL:
        why = "its lip offset cannot tell"
    else:
        return None
    LOG.info("the lip sync of a voiced take is unchecked: %s", why)
    return f"the lip sync is unchecked: {why}; look at the lips before keeping the take"


@dataclass(frozen=True)
class Written:
    """Where the record went: the file beside the take, and whether the journal took the row."""

    path: Path
    journaled: bool
    journal_fault: str | None = None
    # Where the earlier record went, for a record that superseded one.
    kept: Path | None = None


def record_path(file: Path) -> Path:
    """`plate-t1.png` is judged in `plate-t1.png.judge.json`, beside it."""
    return file.with_name(file.name + SUFFIX)


@dataclass(frozen=True)
class FiledRecord:
    """What a record beside a file says of how it was judged: the sheet answered, the scan, and
    the decision filed."""

    sheet: str | None
    scanned: bool
    decision: str | None = None


def filed_record(file: Path, sha256: str) -> FiledRecord | None:
    """The record beside the file for these bytes; None where there is none, refused where it
    cannot be read or the file changed after it was judged."""
    path = record_path(file)
    if not path.exists():
        return None
    try:
        document = read_json_file(path, "the record")
    except StrictJsonError as error:
        raise Refusal(
            f"{path.name} cannot be read, so the answer cannot be tied to the file: {error}"
        ) from error
    filed = document.get("sha256") if isinstance(document, dict) else None
    if not isinstance(document, dict) or filed != sha256:
        shown = filed[:12] if isinstance(filed, str) else "none"
        raise Refusal(
            f"{path.name} was filed for other bytes (sha256 begins {shown}, the file's begins "
            f"{sha256[:12]}): {file.name} changed after it was judged, so ask for "
            "the sheet again and record it with --supersede REASON"
        )
    sheet, decision = document.get("sheet"), document.get("decision")
    return FiledRecord(
        sheet if isinstance(sheet, str) else None,
        "scan" in document,
        decision if isinstance(decision, str) else None,
    )


def filed_questions(file: Path, sha256: str) -> tuple[tuple[str, str, str], ...]:
    """The (id, key, ask) of each question the record beside this very file answered.

    Empty where no readable record of these bytes exists: those cases are refused where the
    record is read for itself, and a comparison of questions needs nothing more than this.
    """
    path = record_path(file)
    if not path.exists():
        return ()
    try:
        document = read_json_file(path, "the record")
    except StrictJsonError:
        return ()
    if not isinstance(document, dict) or document.get("sha256") != sha256:
        return ()
    listed = document.get("questions")
    if not isinstance(listed, list):
        return ()
    texts = ("id", "key", "ask")
    return tuple(
        tuple(each[name] for name in texts)
        for each in listed
        if isinstance(each, dict) and all(isinstance(each.get(name), str) for name in texts)
    )


def require_matching_record(judged: JudgedFile) -> None:
    """A record beside the file is for these bytes, or the file changed after it was judged."""
    filed_record(judged.path, judged.sha256)


def reason_of(answer: Answer, judged: JudgedFile, earlier: Supersede | None = None) -> str | None:
    """The faults in a line each, the heavy ones first; a take also says that motion went unseen."""
    parts: list[str] = []
    # First, so that the clip below cuts a long list of faults and never the reason for a redo.
    if earlier is not None:
        parts.append(f"supersedes {earlier.kept.name}: {earlier.reason}")
    if answer.acting:
        parts.append("; ".join(entry.brief() for entry in answer.acting))
    if answer.minor:
        parts.append("minor: " + "; ".join(entry.brief() for entry in answer.minor))
    if answer.unverified:
        parts.append("unverified: " + ", ".join(entry.question.id for entry in answer.unverified))
    if judged.kind == "video":
        parts.append(NOT_JUDGED)
    return clipped(" | ".join(parts), _REASON_CHARS) if parts else None


def journal_tags(answer: Answer, verdict: Verdict) -> tuple[str, ...]:
    """The tags of the faults; a relip adds the lips, which the measure found and no question."""
    found = answer.tags()
    if verdict.decision == "relip":
        return tuple(dict.fromkeys((*found, RELIP_TAG)))
    return found


def _reason(
    answer: Answer, judged: JudgedFile, verdict: Verdict, earlier: Supersede | None
) -> str | None:
    """A relip says why first, as the clip of a long reason keeps the start."""
    found = reason_of(answer, judged, earlier)
    if verdict.decision != "relip":
        return found
    return clipped(" | ".join(each for each in (verdict.why, found) if each), _REASON_CHARS)


def _added(answer: Answer) -> list[SheetQuestion]:
    """The questions of faults the sheet did not ask: marked points, held props seen to pop."""
    asked = {each.id for each in (*answer.sheet.questions, *answer.sheet.presets)}
    return [each.question for each in answer.entries if each.question.id not in asked]


def document_of(
    answer: Answer,
    judged: JudgedFile,
    verdict: Verdict,
    earlier: Supersede | None = None,
    lip: LipCheck | None = None,
    subject_box: PixelBox | None = None,
) -> dict[str, object]:
    sheet = answer.sheet
    document: dict[str, object] = {
        "schema_version": SCHEMA_VERSION,
        "request": sheet.step.id,
        "kind": judged.kind,
        "file": judged.path.name,
        "sha256": judged.sha256,
        "attempt": judged.attempt,
        "sheet": sheet.fingerprint,
        "decision": verdict.decision,
        "why": verdict.why,
        "tags": list(answer.tags()),
        "summary": answer.summary,
        "notes": list(sheet.notes),
        "questions": [
            question_document(each) for each in (*sheet.questions, *sheet.presets, *_added(answer))
        ],
        "answers": answer.as_document(),
    }
    if judged.kind == "video":
        document["not_judged"] = NOT_JUDGED
    if sheet.take is not None:
        document["scan"] = sheet.take.scan.as_document(with_times=False)
    if answer.prior is not None:
        document["prior"] = answer.prior.as_document()
    if answer.observed:
        document["observed"] = [each.as_document() for each in answer.observed]
    if subject_box is not None:
        document[SUBJECT_BOX_KEY] = subject_box.as_document()
    if answer.marks is not None:
        document[MARKS_KEY] = answer.marks.as_document()
    if answer.held:
        document[HELD_KEY] = [each.as_document() for each in answer.held]
    if answer.held_window:
        document[WINDOW_KEY] = dict(answer.held_window)
    if answer.figures:
        document[FIGURES_KEY] = {each.person: each.as_document() for each in answer.figures}
    if answer.notes:
        document["answer_notes"] = list(answer.notes)
    if answer.unmeasured:
        document["warnings"] = [f"size not measured, {each.brief()}" for each in answer.unmeasured]
    if earlier is not None:
        # The journal holds the reason too, but a file outside the ledger has no journal row.
        document["supersedes"] = {"record": earlier.kept.name, "reason": earlier.reason}
    if lip is not None and lip.offered is not None:
        document["relip_offer"] = lip.offered.as_document(verdict.decision == "relip")
    if lip is not None and lip.unchecked is not None:
        document[LIP_UNCHECKED_KEY] = lip.unchecked
    return document


def write_record(
    answer: Answer,
    judged: JudgedFile,
    verdict: Verdict,
    journal: JournalFactory,
    supersede: str | None = None,
    lip: LipCheck | None = None,
    subject_box: PixelBox | None = None,
) -> Written:
    """The record file first, so a second record of the same file is refused before the journal."""
    path = record_path(judged.path)
    earlier = plan_supersede(judged.path, path, supersede)
    text = to_json(document_of(answer, judged, verdict, earlier, lip, subject_box))
    if earlier is None:
        write_new(path, text)
    else:
        replace_record(path, text, earlier)
    kept = None if earlier is None else earlier.kept
    LOG.info("wrote %s: %s", path.name, verdict.decision)
    if judged.entry is None:
        return Written(path, journaled=False, kept=kept)
    judgement = Judgement(
        judged.entry,
        "pass" if verdict.decision == "pass" else "redo",
        judged.sha256,
        judged.path.name,
        "judge",
        _reason(answer, judged, verdict, earlier),
        journal_tags(answer, verdict),
    )
    fault = journal_verdict(journal, judgement)
    return Written(path, journaled=fault is None, journal_fault=fault, kept=kept)
