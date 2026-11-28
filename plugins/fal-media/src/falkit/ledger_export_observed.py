"""What the export adds to a fetched file: impact onsets, end states, usable stretches, measures."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

from falkit.cover_check import cover_in_rows
from falkit.cover_span import COVER_FIELD
from falkit.estimate_render import JsonObject
from falkit.journal_rows import Row
from falkit.judge_cover import SUBJECT_BOX_KEY
from falkit.judge_layout import plan_layout
from falkit.judge_motion_file import motion_path, read_motion
from falkit.judge_record import record_path
from falkit.judge_take_scan import TakeScan
from falkit.ledger_cli_write import Refusal
from falkit.ledger_export_cover import DECISION_FACT, recorded_box, recorded_decision
from falkit.ledger_export_qc import located
from falkit.metrics_file import MetricsFileError, read_metrics
from falkit.strict_json import StrictJsonError, read_json_file
from falkit.trim_window import speaks_from_start, speech_onset, start_by_speech
from falkit.usable_spans import PlacedFault, UsableSpan, chosen_spans, judge_spans, scan_spans
from falkit.validate import is_number

LOG = logging.getLogger(__name__)

# What the ledger contract keeps of an end state; the record also says which frame it came from.
OBSERVATION_FIELDS = ("at_s", "subjects", "props", "light", "time_of_day")
# A finding of these severities keeps its stretch out of the cut until someone accepts it.
SPOILING_SEVERITIES = ("issue", "blocker")
UNDECIDED = ("open", "will_fix")
_DIGITS = 3


def _scan(file: Path, sha256: str) -> TakeScan | None:
    if not motion_path(file).exists():
        return None
    try:
        return read_motion(file, sha256)
    except Refusal as error:
        # The take is exported without what the scan would add; `judge sheet` makes it again.
        LOG.warning("the scan beside %s is not exported: %s", file, error)
        return None


def _metrics(file: Path, sha256: str) -> JsonObject | None:
    try:
        return read_metrics(file, sha256)
    except MetricsFileError as error:
        # Display only: the file is exported without them, and the next measure names the problem.
        LOG.warning("the measures beside %s are not exported: %s", file, error)
        return None


def _record(file: Path, sha256: str) -> Mapping[str, object] | None:
    """The judge record of these bytes; a record the qc cannot take is named there already."""
    path = record_path(file)
    if not path.exists():
        return None
    try:
        document = read_json_file(path, "the record")
    except (StrictJsonError, OSError):
        return None
    if not isinstance(document, Mapping) or document.get("sha256") != sha256:
        return None
    return document


def _observed(record: Mapping[str, object] | None) -> list[JsonObject]:
    found = None if record is None else record.get("observed")
    if not isinstance(found, list):
        return []
    return [
        {key: each[key] for key in OBSERVATION_FIELDS if key in each}
        for each in found
        if isinstance(each, Mapping)
    ]


def _seconds(value: object) -> float | None:
    return float(value) if is_number(value) else None


def _faults(qc: Sequence[JsonObject]) -> list[PlacedFault]:
    return [
        PlacedFault(_seconds(record.get("from_s")), _seconds(record.get("to_s")))
        for record in qc
        if record.get("severity") in SPOILING_SEVERITIES and record.get("disposition") in UNDECIDED
    ]


def _both(measured: Sequence[UsableSpan], judged: Sequence[UsableSpan]) -> tuple[UsableSpan, ...]:
    """The stretches clean by the scan and by the judge, who saw the scan, so it names them."""
    found = []
    for first in measured:
        for second in judged:
            start, end = max(first.from_s, second.from_s), min(first.to_s, second.to_s)
            if end > start:
                found.append(UsableSpan(start, end, "judge"))
    return tuple(found)


def _measured_window(metrics: JsonObject | None) -> tuple[float, float] | None:
    """The window `falkit measure window` proposed for these bytes, if it proposed one."""
    found = None if metrics is None else metrics.get("window")
    span = found.get("window") if isinstance(found, Mapping) else None
    if not isinstance(span, Mapping):
        return None
    start, end = _seconds(span.get("from_s")), _seconds(span.get("to_s"))
    return None if start is None or end is None or end <= start else (start, end)


def _within(spans: Sequence[UsableSpan], window: tuple[float, float]) -> tuple[UsableSpan, ...]:
    """The parts of the clean stretches inside the window; a spoiled window leaves none."""
    found = []
    for span in spans:
        start, end = max(span.from_s, window[0]), min(span.to_s, window[1])
        if end > start:
            found.append(UsableSpan(start, end, "measure"))
    return tuple(found)


class TakeFactsBuilder:
    """Reads what lies beside each exported take: the scan kept for it and its judge record."""

    def __init__(self, rows: Iterable[Row]) -> None:
        self._rows = tuple(rows)

    def facts(
        self,
        path: str,
        sha256: str,
        cwd: str | None,
        qc: Sequence[JsonObject],
        voice_pinned: bool = False,
    ) -> JsonObject:
        """The `impacts`, `observed`, `usable` and `metrics` of the file, each only where found."""
        file = located(path, cwd)
        scan = _scan(file, sha256)
        record = _record(file, sha256)
        found: JsonObject = {}
        # A scan made before impact onsets were looked for proves nothing about them.
        if scan is not None and scan.impact_looked_for:
            found["impacts"] = [
                {"at_s": round(each.from_s, _DIGITS)} for each in scan.events_of("impact")
            ]
        observed = _observed(record)
        if observed:
            found["observed"] = observed
        box = recorded_box(record)
        if box is not None:
            found[SUBJECT_BOX_KEY] = box
        decision = recorded_decision(record)
        if decision is not None:
            found[DECISION_FACT] = decision
        metrics = _metrics(file, sha256)
        speech_from = speech_onset(metrics)
        window = _measured_window(metrics)
        if window is not None:
            # A held head can be cut from a take that speaks from its start; the speech wins.
            window = (start_by_speech(window[0], speech_from), window[1])
        usable = self._usable(
            sha256, scan, record, qc, window, voice_pinned or speaks_from_start(speech_from)
        )
        if usable is not None:
            found["usable"] = [span.as_document() for span in usable]
        if metrics is not None:
            found["metrics"] = metrics
        cover = cover_in_rows(self._rows, sha256)
        if cover is not None:
            found[COVER_FIELD] = cover.as_field()
        return found

    def _usable(
        self,
        sha256: str,
        scan: TakeScan | None,
        record: Mapping[str, object] | None,
        qc: Sequence[JsonObject],
        window: tuple[float, float] | None = None,
        voice_pinned: bool = False,
    ) -> tuple[UsableSpan, ...] | None:
        """The user's choice, else the agent's; then the scan with the judge's findings, or the
        scan alone, cut down to the window the measure found where there is one."""
        chosen = chosen_spans(self._rows, sha256)
        if chosen is not None:
            return chosen
        if scan is None:
            return None if window is None else (UsableSpan(*window, "measure"),)
        measured = scan_spans(scan, voice_pinned)
        if record is not None:
            measured = _both(measured, judge_spans(scan, _faults(qc), plan_layout(scan).step_s))
        return measured if window is None else _within(measured, window)
