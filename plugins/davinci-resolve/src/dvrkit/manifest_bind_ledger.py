"""dvr-manifest bind, the ledger: what the generator's submissions say, taken with care."""

from __future__ import annotations

import logging
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from dvrkit.manifest_bind_folder import Ignored
from dvrkit.manifest_bind_io import BindInputError, pinned_version, read_json_object, safe_resolve
from dvrkit.manifest_bind_window import UsableSpan
from dvrkit.paths import DATA_DIR
from dvrkit.report import and_list, quoted
from dvrkit.validate import is_number, is_whole

LOG = logging.getLogger(__name__)

SCHEMA_PATH = DATA_DIR / "contracts" / "generation-ledger.schema.json"
# In rising order of trust: a file the generator fetched, then one its own check passed.
DELIVERED_STATES = ("fetched", "verified")
ENDED_STATES = ("failed", "cancelled", "orphaned", "released")
WAITING_STATES = ("reserved", "pending", "completed")
REFUSED = "refused"
REPEAT = "is in another ledger too and is read from there"
STATES = (*DELIVERED_STATES, *ENDED_STATES, *WAITING_STATES, REFUSED)
PROVIDERS = ("fal", "animation")
REVIEW_VERDICTS = ("pass", "redo")
# A blocker keeps a take out until a disposition accepts the take as it is; will_fix does not.
ACCEPTING_DISPOSITIONS = ("best_possible", "creative_intent")
# The manifest's severities are fyi, issue and blocker. These are what other tools call them (the
# review page's levels, the file checks' warn and fail); they are mapped as a record enters.
SEVERITY_WORDS = {
    "fyi": "fyi",
    "issue": "issue",
    "blocker": "blocker",
    "info": "fyi",
    "note": "fyi",
    "warn": "issue",
    "warning": "issue",
    "error": "blocker",
    "fail": "blocker",
}
QC_REQUIRED = ("code", "category", "severity", "disposition", "source", "decided_by")
QC_OPTIONAL = ("from_s", "to_s", "evidence", "decided_at")

# A crop or a scale keeps the take's time, so it plays in the take's place; a trim or retime moves
# the seconds that the review, the spans and the plan's window are about.
IN_PLACE_HOWS = ("crop", "scale")
# A sound stem's length is its own, so trimming dead air off a voice line keeps it the same line.
SOUND_IN_PLACE_HOWS = (*IN_PLACE_HOWS, "trim")
_SHA256 = re.compile(r"[0-9a-f]{64}")
# At most nine digits a number, so a hostile text never reaches int() as a huge one.
_VERSION = re.compile(r"(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})")
# 0.1.0 was the first ledger export; before 1.0 the minor plays the part of the major.
_FIRST_SERIES = (0, 1)
# Where an export gives no time, it sorts first; joined, its entries keep their places behind it.
_NO_TIME = datetime.min.replace(tzinfo=UTC)


@dataclass(frozen=True)
class FileReview:
    """The verdict on a file after it was opened: pass, or redo with what is wrong with it."""

    verdict: str
    reason: str | None = None


@dataclass(frozen=True)
class QcMark:
    """One QC record of a file, as far as bind weighs it."""

    code: str
    severity: str
    disposition: str
    # The record as the ledger wrote it, for the manifest; None when it lacks a required member.
    record: Mapping[str, object] | None = field(default=None, compare=False)

    @property
    def blocks(self) -> bool:
        return self.severity == "blocker" and self.disposition not in ACCEPTING_DISPOSITIONS


@dataclass(frozen=True)
class UnderInsert:
    """The review kept this file because an insert plays over its fault: the shot of the insert and
    the span of the file, in seconds from its first frame, that it covers."""

    insert: str
    from_s: float
    to_s: float


@dataclass(frozen=True)
class DerivedFrom:
    """The take a file was made from on the generator's machine, and what was done to it."""

    sha256: str
    how: str


@dataclass(frozen=True)
class LedgerFile:
    """A delivered file; `review` and `qc` are about the bytes of `sha256`, and `kept` marks the
    file the user kept for its shot."""

    path: Path
    sha256: str | None
    review: FileReview | None = None
    qc: tuple[QcMark, ...] = ()
    kept: bool = False
    under_insert: UnderInsert | None = None
    # None when nobody set the stretches; an empty tuple says that no stretch is usable.
    usable: tuple[UsableSpan, ...] | None = None
    # Set on a crop or scale that plays in place of its take and carries the take's verdicts.
    derived_from: DerivedFrom | None = None

    @property
    def kept_and_passed(self) -> bool:
        """Whether the user kept this file and its review passed: only then does bind follow it."""
        return self.kept and self.review is not None and self.review.verdict == "pass"


@dataclass(frozen=True)
class LedgerEntry:
    """One submission of the generator, as far as bind uses it."""

    index: int
    tool_use_id: str
    endpoint: str
    state: str
    attempt: int
    request_id: str | None
    shot_id: str | None
    files: tuple[LedgerFile, ...]
    error_kind: str | None
    narration_id: str | None = None
    cue_id: str | None = None
    # False when the export gave no attempt and bind counted the call in ledger order.
    attempt_given: bool = True
    # None when the export gave no time with a zone; joined, it follows the entry before it.
    started_at: datetime | None = None
    # The request of the plan the call was made for; a redraw is a request of its own.
    step_id: str | None = None
    # What made the files; exports before generation-ledger 0.13 had only fal.
    provider: str = "fal"

    @property
    def delivered(self) -> bool:
        return self.state in DELIVERED_STATES

    @property
    def names_sound(self) -> bool:
        """Whether the entry is the speech of a narration line or the sound of a cue."""
        return self.narration_id is not None or self.cue_id is not None

    @property
    def label(self) -> str:
        return f"{self.tool_use_id} ({self.endpoint})"


@dataclass(frozen=True)
class Ledger:
    """What bind read from one ledger export, or from several joined by when their calls started."""

    ledger_ids: tuple[str, ...]
    entries: tuple[LedgerEntry, ...]
    unreadable: tuple[Ignored, ...]
    # When the export was made; of two copies of one call, the newer export's is read.
    created_at: datetime | None = None


def contract_version() -> str:
    """The version of the generation-ledger contract that this plugin ships."""
    return pinned_version(SCHEMA_PATH)


def _series_of(version: object) -> tuple[int, int] | None:
    """The major and the minor of a contract_version of three numbers; None for anything else."""
    match = _VERSION.fullmatch(version) if isinstance(version, str) else None
    return None if match is None else (int(match[1]), int(match[2]))


def _readable_series(bundled: str) -> tuple[tuple[int, int], ...]:
    """The bundled series and every earlier minor of its major: later minors only add fields."""
    newest = _series_of(bundled)
    if newest is None:
        raise ValueError(f"the ledger schema pins {quoted(bundled)}, which is not three numbers")
    major, last = newest
    first = _FIRST_SERIES[1] if major == _FIRST_SERIES[0] else 0
    return tuple((major, minor) for minor in range(first, last + 1))


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _moment(value: object) -> datetime | None:
    """A timestamp of the export; None for anything else, and for a time without a zone, which no
    other time can be ordered against."""
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else None


def _link(links: object, name: str) -> str | None:
    return _text(links.get(name)) if isinstance(links, Mapping) else None


def _review(raw: object, name: str) -> FileReview | None:
    if raw is None:
        return None
    verdict = raw.get("verdict") if isinstance(raw, Mapping) else None
    if verdict not in REVIEW_VERDICTS:
        LOG.warning("%s: the review %s is neither pass nor redo; not weighed", name, quoted(raw))
        return None
    return FileReview(str(verdict), _text(cast("Mapping[str, object]", raw).get("reason")))


def _qc(raw: object, name: str) -> tuple[QcMark, ...]:
    """The records of a file; one without a decision counts as open, one without a severity not."""
    if raw is None:
        return ()
    found = []
    for position, record in enumerate(raw if isinstance(raw, list) else [raw]):
        word = _text(record.get("severity")) if isinstance(record, Mapping) else None
        severity = SEVERITY_WORDS.get(word) if word is not None else None
        if not isinstance(record, Mapping) or severity is None:
            LOG.warning(
                "%s: QC record %d has no known severity (%s); it is not weighed",
                name,
                position,
                quoted(word),
            )
            continue
        if severity != word:
            LOG.info("%s: QC record %d severity %s is read as %s", name, position, word, severity)
        code = _text(record.get("code")) or "(no code)"
        kept = {key: record[key] for key in (*QC_REQUIRED, *QC_OPTIONAL) if key in record}
        kept["severity"] = severity
        whole = all(_text(record.get(key)) for key in QC_REQUIRED)
        if not whole:
            LOG.warning(
                "%s: QC record %d lacks a required member; it is not carried", name, position
            )
        disposition = _text(record.get("disposition")) or "open"
        found.append(QcMark(code, severity, disposition, kept if whole else None))
    return tuple(found)


def _under_insert(raw: object, name: str) -> UnderInsert | None:
    """The cover a file's review rests on; one that is no span is not weighed, and says so."""
    if raw is None:
        return None
    if isinstance(raw, Mapping):
        shot, start, end = raw.get("insert"), raw.get("from_s"), raw.get("to_s")
        if _text(shot) and is_number(start) and is_number(end) and 0 <= start < end:
            return UnderInsert(str(shot), float(start), float(end))
    LOG.warning("%s: under_insert %s is no insert and span; not weighed", name, quoted(raw))
    return None


def _usable(raw: object, name: str) -> tuple[UsableSpan, ...] | None:
    """The stretches of a file that may be cut in; one that is no span is not weighed."""
    if raw is None:
        return None
    if not isinstance(raw, list):
        LOG.warning("%s: usable %s is no list; not weighed", name, quoted(raw))
        return None
    found = []
    for position, item in enumerate(raw):
        start = item.get("from_s") if isinstance(item, Mapping) else None
        end = item.get("to_s") if isinstance(item, Mapping) else None
        if is_number(start) and is_number(end) and 0 <= start < end:
            found.append(UsableSpan(float(start), float(end), item.get("source") == "user"))
        else:
            LOG.warning("%s: usable stretch %d is no span; not weighed", name, position)
    # A list of nothing but bad entries says nothing, where an empty list says none is usable.
    return tuple(found) if found or not raw else None


def _file(item: object, base: Path) -> LedgerFile | None:
    if not isinstance(item, Mapping):
        return None
    name = _text(item.get("path"))
    if name is None:
        return None
    path = Path(name)
    sha256 = item.get("sha256")
    recorded = sha256 if isinstance(sha256, str) and _SHA256.fullmatch(sha256) else None
    return LedgerFile(
        safe_resolve(path if path.is_absolute() else base / path),
        recorded,
        _review(item.get("review"), name),
        _qc(item.get("qc"), name),
        item.get("kept") is True,
        _under_insert(item.get("under_insert"), name),
        _usable(item.get("usable"), name),
    )


def _files(
    raw: object, base: Path, label: str, hows: tuple[str, ...] = IN_PLACE_HOWS
) -> tuple[LedgerFile, ...]:
    if not isinstance(raw, list):
        return ()
    found: list[LedgerFile] = []
    derived: list[tuple[int, Mapping[str, object]]] = []
    for position, item in enumerate(raw):
        if isinstance(item, Mapping) and "derived_from" in item:
            derived.append((position, item))
            continue
        file = _file(item, base)
        if file is None:
            LOG.warning("%s: file %d has no usable path; it is not looked for", label, position)
        else:
            found.append(file)
    for position, item in derived:
        _put_in_place(found, item, base, hows, f"{label}: file {position}")
    return tuple(found)


def _put_in_place(
    found: list[LedgerFile],
    item: Mapping[str, object],
    base: Path,
    hows: tuple[str, ...],
    where: str,
) -> None:
    """Puts a derived file of one of `hows` in the place of the take it was made from, with the
    take's review, keep and stretches; any other derived file is not bound."""
    source = item.get("derived_from")
    sha256 = source.get("sha256") if isinstance(source, Mapping) else None
    how = source.get("how") if isinstance(source, Mapping) else None
    if how not in hows:
        LOG.info("%s is a %s of a take, which moves its seconds; it is not bound", where, how)
        return
    at = next((n for n, each in enumerate(found) if _source_of(each) == sha256), None)
    made = _file(item, base)
    if at is None or made is None or not isinstance(sha256, str):
        LOG.warning("%s is derived from no file the entry lists, or has no path; not bound", where)
        return
    take = found[at]
    if take.derived_from is not None:
        LOG.warning("%s replaces an earlier file derived from the same take", where)
    found[at] = replace(
        take,
        path=made.path,
        sha256=made.sha256,
        review=made.review or take.review,
        derived_from=DerivedFrom(sha256, how),
    )
    LOG.info("%s, a %s of %s, plays in the take's place", where, how, take.path.name)


def _source_of(file: LedgerFile) -> str | None:
    """The hash of the take a file stands for: its own, or that of the take it was made from."""
    return file.sha256 if file.derived_from is None else file.derived_from.sha256


def _entry(index: int, raw: object, base: Path) -> LedgerEntry | Ignored:
    where = f"entry {index}"
    if not isinstance(raw, Mapping):
        return Ignored("ledger", where, f"is {quoted(raw)} and not an object")
    tool_use_id, endpoint = _text(raw.get("tool_use_id")), _text(raw.get("endpoint"))
    if tool_use_id is None or endpoint is None:
        return Ignored("ledger", where, "lacks a tool_use_id or an endpoint")
    label = f"{tool_use_id} ({endpoint})"
    state, attempt = raw.get("state"), raw.get("attempt", 1)
    attempt_given = "attempt" in raw
    if state not in STATES:
        return Ignored("ledger", label, f"has the state {quoted(state)}, which the contract lacks")
    if not is_whole(attempt) or attempt < 1:
        return Ignored("ledger", label, f"has the attempt {quoted(attempt)}, not a count from 1")
    provider = raw.get("provider", "fal")
    if provider not in PROVIDERS:
        return Ignored(
            "ledger", label, f"has the provider {quoted(provider)}, which the contract lacks"
        )
    links, error = raw.get("links"), raw.get("error")
    shot_id = _link(links, "shot_id")
    narration_id, cue_id = _link(links, "narration_id"), _link(links, "cue_id")
    sound = shot_id is None and (narration_id is not None or cue_id is not None)
    started_at = _moment(raw.get("started_at"))
    if started_at is None:
        LOG.warning("%s: no started_at with a zone; it keeps its place in the ledger", label)
    return LedgerEntry(
        index=index,
        tool_use_id=tool_use_id,
        endpoint=endpoint,
        state=str(state),
        attempt=int(attempt),
        request_id=_text(raw.get("request_id")),
        shot_id=shot_id,
        files=_files(
            raw.get("files"), base, label, SOUND_IN_PLACE_HOWS if sound else IN_PLACE_HOWS
        ),
        error_kind=_text(error.get("kind")) if isinstance(error, Mapping) else None,
        narration_id=narration_id,
        cue_id=cue_id,
        attempt_given=attempt_given,
        started_at=started_at,
        step_id=_text(raw.get("step_id")),
        provider=str(provider),
    )


class _ShotCounter:
    """Counts the calls of each shot in ledger order, for those the export gave no attempt, and
    for the redraws of a shot, whose tries the export counts from 1 beside the shot's own."""

    def __init__(self) -> None:
        self._last: dict[str, int] = defaultdict(int)
        self._counted: dict[str, set[int]] = defaultdict(set)
        self._first_step: dict[str, str | None] = {}
        self._moved: dict[tuple[str, str, int], int] = {}

    def number(self, shot_id: str, given: int | None, step_id: str | None = None) -> int:
        first = self._first_step.setdefault(shot_id, step_id)
        if given is not None and step_id is not None and first not in (None, step_id):
            return self._after_the_shot(shot_id, step_id, given)
        # A given number another call already holds by counting is passed over for the next one.
        if given is not None and given not in self._counted[shot_id]:
            number = given
        else:
            number = self._last[shot_id] + 1
            self._counted[shot_id].add(number)
        self._last[shot_id] = max(self._last[shot_id], number)
        return number

    def _after_the_shot(self, shot_id: str, step_id: str, given: int) -> int:
        """A try of another request of the shot comes after the tries counted so far; the calls
        of one try of that request stay one attempt."""
        key = (shot_id, step_id, given)
        if key not in self._moved:
            number = given if given > self._last[shot_id] else self._last[shot_id] + 1
            LOG.info("shot %r: try %d of %r counts as attempt %d", shot_id, given, step_id, number)
            self._moved[key] = number
            self._counted[shot_id].add(number)
            self._last[shot_id] = max(self._last[shot_id], number)
        return self._moved[key]


def _counted(entries: Iterable[LedgerEntry]) -> tuple[LedgerEntry, ...]:
    """The entries with a number of attempt for each call of a shot, the newest call the highest.

    A call the export gave no attempt (a recast, an H3 take) comes after the calls before it, so the
    newest delivery counts instead of every unnumbered file claiming attempt 1.
    """
    shots = _ShotCounter()
    found = []
    for entry in entries:
        if entry.shot_id is None or entry.names_sound:
            found.append(entry)
            continue
        given = entry.attempt if entry.attempt_given else None
        number = shots.number(entry.shot_id, given, entry.step_id)
        if number != entry.attempt:
            LOG.info("%s: counted as attempt %d of shot %r", entry.label, number, entry.shot_id)
            entry = replace(entry, attempt=number)
        found.append(entry)
    return tuple(found)


def read_ledger(path: Path, media_root: Path | None = None) -> Ledger:
    """Reads a ledger export; relative file paths start at `media_root`, else its folder."""
    document = read_json_object(path, "ledger")
    found = document.get("contract_version")
    bundled = contract_version()
    readable = _readable_series(bundled)
    if _series_of(found) not in readable:
        series = and_list([f"{major}.{minor}.x" for major, minor in readable])
        raise BindInputError(
            f"the ledger {path} says contract_version {quoted(found)}; bind reads {series}"
        )
    if _series_of(found) != _series_of(bundled):
        LOG.info("ledger %s is of the earlier series %s; read as it says", path, found)
    raw_entries = document.get("entries")
    if not isinstance(raw_entries, list):
        raise BindInputError(f"the ledger {path} has no list of entries, got {quoted(raw_entries)}")
    base = safe_resolve(path).parent if media_root is None else media_root
    entries, unreadable = [], []
    for index, raw in enumerate(raw_entries):
        read = _entry(index, raw, base)
        if isinstance(read, Ignored):
            LOG.warning("ledger %s: %s %s", path, read.name, read.reason)
            unreadable.append(read)
        else:
            entries.append(read)
    entries = list(_counted(entries))
    ledger_id = _text(document.get("ledger_id"))
    LOG.info(
        "ledger %s (%s): %d entries, %d unreadable",
        path,
        quoted(ledger_id),
        len(entries),
        len(unreadable),
    )
    ids = () if ledger_id is None else (ledger_id,)
    return Ledger(ids, tuple(entries), tuple(unreadable), _moment(document.get("created_at")))


def _take_of(entry: LedgerEntry) -> str | None:
    """What the entry is an attempt at, as its links say; sound before picture, as bind reads."""
    if entry.narration_id is not None:
        return f"narration line {entry.narration_id!r}"
    if entry.cue_id is not None:
        return f"cue {entry.cue_id!r}"
    return None if entry.shot_id is None else f"shot {entry.shot_id!r}"


@dataclass(frozen=True)
class _Placed:
    """An entry of a joined ledger and where it sorts: its time, then its ledger, then its place."""

    moment: datetime
    ledger: int
    place: int
    entry: LedgerEntry

    @property
    def group(self) -> tuple[int, int]:
        """The attempt as its own ledger counts it; calls one ledger numbered alike stay alike."""
        return self.ledger, self.entry.attempt


def _in_time(ledgers: Sequence[Ledger]) -> list[_Placed]:
    """Every entry in the order the calls started; the order of the ledgers breaks a tie."""
    placed = []
    for position, ledger in enumerate(ledgers):
        moment = _NO_TIME
        for place, entry in enumerate(ledger.entries):
            # The latest time so far, so an entry without one, or an earlier one, keeps its place.
            moment = max(moment, entry.started_at or moment)
            placed.append(_Placed(moment, position, place, entry))
    return sorted(placed, key=lambda item: (item.moment, item.ledger, item.place))


def _readers(ledgers: Sequence[Ledger]) -> dict[str, int]:
    """The ledger each call is read from: the newest export that holds it, as it folded the most of
    the call's events; on a tie the one given first."""
    readers: dict[str, int] = {}
    for position, ledger in enumerate(ledgers):
        made = ledger.created_at or _NO_TIME
        for entry in ledger.entries:
            current = readers.get(entry.tool_use_id)
            if current is None or made > (ledgers[current].created_at or _NO_TIME):
                readers[entry.tool_use_id] = position
    return readers


def _collides(items: Sequence[_Placed]) -> bool:
    """Whether an attempt fails to rise above one that another ledger gave before it."""
    highest: dict[int, int] = {}
    for item in items:
        before = [number for ledger, number in highest.items() if ledger != item.ledger]
        if before and item.entry.attempt <= max(before):
            return True
        highest[item.ledger] = max(highest.get(item.ledger, 0), item.entry.attempt)
    return False


def _counted_in_time(items: Sequence[_Placed]) -> dict[tuple[int, int], int]:
    """The attempts of a take counted again in the order they started; a number moves only as far
    as it must to come after the one before it."""
    numbers: dict[tuple[int, int], int] = {}
    last = 0
    for item in items:
        if item.group not in numbers:
            numbers[item.group] = last = max(item.entry.attempt, last + 1)
    return numbers


def _renumbered(placed: Sequence[_Placed]) -> dict[tuple[str, int, int], int]:
    """The new attempt of each (take, ledger, attempt) whose take collides across ledgers."""
    takes: dict[str, list[_Placed]] = defaultdict(list)
    for item in placed:
        take = _take_of(item.entry)
        if take is not None:
            takes[take].append(item)
    found: dict[tuple[str, int, int], int] = {}
    for take, items in takes.items():
        if not _collides(items):
            continue
        LOG.info(
            "the attempts at %s collide across the ledgers and count in the order they started",
            take,
        )
        for (ledger, attempt), number in _counted_in_time(items).items():
            found[take, ledger, attempt] = number
    return found


def join_ledgers(ledgers: Sequence[Ledger]) -> Ledger:
    """Several ledgers as one, in the order their calls started, so the order they are given in
    breaks only a tie: a call two of them hold is read from the newer export, and the attempts at a
    take that collide across them count again in time."""
    if not ledgers or not all(isinstance(ledger, Ledger) for ledger in ledgers):
        raise ValueError(f"ledgers must be one Ledger or more, got {quoted(ledgers)}")
    readers = _readers(ledgers)
    placed, repeats = [], []
    for item in _in_time(ledgers):
        # Only another ledger makes a call a repeat; within one, each entry stays as read.
        if readers[item.entry.tool_use_id] == item.ledger:
            placed.append(item)
        else:
            LOG.info("%s %s", item.entry.label, REPEAT)
            repeats.append(Ignored("ledger", item.entry.label, REPEAT))
    numbers = _renumbered(placed)
    entries = []
    for item in placed:
        take, entry = _take_of(item.entry), item.entry
        number = entry.attempt if take is None else numbers.get((take, *item.group), entry.attempt)
        entries.append(entry if number == entry.attempt else replace(entry, attempt=number))
    by_age = sorted(
        range(len(ledgers)), key=lambda position: ledgers[position].created_at or _NO_TIME
    )
    ids = tuple(dict.fromkeys(i for position in by_age for i in ledgers[position].ledger_ids))
    ignored = (*(item for ledger in ledgers for item in ledger.unreadable), *repeats)
    made = [ledger.created_at for ledger in ledgers if ledger.created_at is not None]
    LOG.info(
        "%d ledger(s) joined: %d entries, %d left out", len(ledgers), len(entries), len(ignored)
    )
    return Ledger(ids, tuple(entries), ignored, max(made, default=None))
