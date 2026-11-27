"""How a fetch is shown: a few lines for each file and for the charge, or one JSON document."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from falkit.config import SHA_SHOWN
from falkit.estimate_core import plain, usd
from falkit.estimate_render import JsonObject
from falkit.fetch import Failed, Fetched, Outcome, Rejected
from falkit.fetch_embedding import FORMAT_NAME
from falkit.fetch_probe import Probe
from falkit.settle import Settlement
from falkit.text import one_line

# The longest label plus a blank, so the lines of one file stand under its first word.
LABEL_WIDTH = 10


@dataclass(frozen=True)
class Report:
    """What one run did. `call` is None when the links were given by hand and no ledger was used."""

    call: str | None
    directory: Path
    outcomes: tuple[Outcome, ...]
    earlier: int = 0
    missing: int = 0
    settlement: Settlement | None = None
    # What the speech check of an H3 take read, as `falkit measure speech` prints it.
    speech: str | None = None


def probe_text(probe: Probe) -> str:
    if probe.format_name == FORMAT_NAME:
        return "voice embedding"
    parts: list[str] = []
    if probe.duration_s is not None:
        parts.append(f"{probe.duration_s:.2f} s")
    if probe.width is not None and probe.height is not None:
        parts.append(f"{probe.width}x{probe.height}")
    if probe.fps is not None:
        parts.append(f"{plain(probe.fps)} fps")
    parts.append("with sound" if probe.has_audio else "no sound")
    return ", ".join(parts)


def report_text(report: Report) -> str:
    lines: list[str] = []
    if report.earlier:
        lines.append(f"{_files(report.earlier)} fetched by an earlier run")
    for outcome in report.outcomes:
        lines.extend(_outcome_lines(outcome))
    lines.extend(_closing_lines(report))
    text = "".join(f"{line}\n" for line in lines)
    return text if report.speech is None else text + report.speech


def report_document(report: Report) -> JsonObject:
    settlement = report.settlement
    document: JsonObject = {
        "call": report.call,
        "directory": str(report.directory),
        "files": [_outcome_document(outcome) for outcome in report.outcomes],
        "earlier": report.earlier,
        "missing": report.missing,
        "settlement": None
        if settlement is None
        else {"usd": settlement.usd, "explanation": settlement.explanation},
    }
    if report.speech is not None:
        document["speech"] = report.speech
    return document


def _files(count: int) -> str:
    return f"{count} file" if count == 1 else f"{count} files"


def labelled(label: str, text: str) -> str:
    """The first line of a block: a label, then the text folded to one line."""
    return f"{label:<{LABEL_WIDTH}}{one_line(text)}"


def more(text: str) -> str:
    """A further line of the block, standing under the text of the first."""
    return f"{'':<{LABEL_WIDTH}}{one_line(text)}"


def _outcome_lines(outcome: Outcome) -> list[str]:
    if isinstance(outcome, Fetched):
        return _fetched_lines(outcome)
    if isinstance(outcome, Rejected):
        return _rejected_lines(outcome)
    return _failed_lines(outcome)


def _fetched_lines(outcome: Fetched) -> list[str]:
    lines = [
        labelled("fetched", str(outcome.path)),
        more(
            f"{probe_text(outcome.probe)}, {outcome.size} bytes, "
            f"sha256 {outcome.sha256[:SHA_SHOWN]}"
        ),
    ]
    if outcome.frame is not None:
        lines.append(more(f"last frame {outcome.frame}"))
    if outcome.frame_problem is not None:
        lines.append(more(f"no last frame: {outcome.frame_problem}"))
    lines += [more(f"note: {note}") for note in outcome.notes]
    return lines


def _rejected_lines(outcome: Rejected) -> list[str]:
    return [
        labelled("rejected", outcome.url),
        more(f"kept as {outcome.path} ({outcome.size} bytes, sha256 {outcome.sha256[:SHA_SHOWN]})"),
        *(more(problem) for problem in outcome.problems),
    ]


def _failed_lines(outcome: Failed) -> list[str]:
    lines = [labelled("failed", outcome.url), more(outcome.problem)]
    if outcome.kept is not None:
        lines.append(more(f"the file stays as {outcome.kept}"))
    return lines


def _closing_lines(report: Report) -> list[str]:
    settlement = report.settlement
    if settlement is None:
        if report.call is not None and report.missing:
            return [f"not verified: {_files(report.missing)} still without a good file"]
        return []
    if settlement.usd is None:
        return [f"verified; {one_line(settlement.explanation)}"]
    return [f"verified; the charge is {usd(settlement.usd)} ({one_line(settlement.explanation)})"]


def _outcome_document(outcome: Outcome) -> JsonObject:
    if isinstance(outcome, Fetched):
        return {
            "status": "fetched",
            "url": outcome.url,
            "path": str(outcome.path),
            "bytes": outcome.size,
            "sha256": outcome.sha256,
            "content_type": outcome.content_type,
            "probe": outcome.probe.as_record(),
            "last_frame": None if outcome.frame is None else str(outcome.frame),
            "last_frame_problem": outcome.frame_problem,
            "notes": list(outcome.notes),
        }
    if isinstance(outcome, Rejected):
        return {
            "status": "rejected",
            "url": outcome.url,
            "path": str(outcome.path),
            "bytes": outcome.size,
            "sha256": outcome.sha256,
            "content_type": outcome.content_type,
            "problems": list(outcome.problems),
            "probe": None if outcome.probe is None else outcome.probe.as_record(),
        }
    return {
        "status": "failed",
        "url": outcome.url,
        "problem": outcome.problem,
        "refused": outcome.refused,
        "kept": None if outcome.kept is None else str(outcome.kept),
    }
