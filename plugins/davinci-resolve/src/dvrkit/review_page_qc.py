"""The render of a film and its QC table, read from the JSON report of a delivery
(`dvr-deliver --platform ID --json`, `dvr-verify --json`) or of a master (`dvr-render run`,
`dvr-render review --json`)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from dvrkit.conform_inputs import load_json
from dvrkit.errors import ResolveError
from dvrkit.probe_rules import QcFinding
from dvrkit.render_review import review_path
from dvrkit.report import quoted
from dvrkit.review_page_links import FileLinks
from dvrkit.review_page_values import Need, NeedLevel, QcRow, Render, RenderDraft
from dvrkit.verify_model import CheckResult, Finding, Level

LOG = logging.getLogger(__name__)

_VERDICTS = {Level.PASS: True, Level.FAIL: False}
_NEED_LEVELS: dict[Level, NeedLevel] = {Level.FAIL: "error", Level.WARN: "warning"}
_FINDING_NEEDS: dict[str, NeedLevel] = {"fail": "error", "warn": "warning"}
DELIVERY_ROW = "delivery"
MASTER_ROW = "master"
REVIEW_ROW = "review copy"
_ACCEPTED = (
    "give the JSON report of dvr-deliver --platform ID --json, dvr-verify --json, dvr-render run "
    "(<master>.render.json) or dvr-render review --json"
)


class QcReportError(ResolveError):
    """A file given as the QC report is not one that dvr-deliver, dvr-verify or dvr-render wrote."""


@dataclass(frozen=True)
class _Qc:
    """What a report gives the page; `about` names the files it may stand for, empty when unsaid."""

    rows: tuple[QcRow, ...]
    needs: tuple[Need, ...]
    about: tuple[str, ...]


def _check_of(item: object, number: int) -> CheckResult:
    """One entry of the report's `checks`, as the value dvr-verify made it from."""
    where = f"checks[{number}]"
    if not isinstance(item, dict) or not isinstance(item.get("findings"), list):
        raise QcReportError(f"the QC report has {where} that is not a check with findings")
    try:
        findings = tuple(
            Finding(Level(each["level"]), each["code"], each["message"])
            for each in item["findings"]
        )
        return CheckResult(item["id"], findings, tuple(item.get("not_stated", ())))
    except (KeyError, TypeError, ValueError) as error:
        raise QcReportError(f"the QC report has {where} that cannot be read: {error!r}") from error


def _problems_of(document: dict[str, object]) -> list[str] | None:
    """What the delivery's own QC found (`problems`); None when the report has no such list, as
    the report of dvr-verify has not."""
    if "problems" not in document:
        return None
    problems = document["problems"]
    if not isinstance(problems, list) or not all(isinstance(each, str) for each in problems):
        raise QcReportError("the QC report has problems that are not a list of texts")
    return problems


def _named_file(document: dict[str, object]) -> tuple[str, ...]:
    """The file the report says it measured, when it says."""
    named = document.get("file")
    return (Path(named).name,) if isinstance(named, str) else ()


def _delivery_qc(document: dict[str, object]) -> _Qc:
    """A delivery or verify report: a row for each check, and one for the delivery's problems."""
    checks = document["checks"]
    if not isinstance(checks, list):
        raise QcReportError(f"the QC report has checks that are not a list: {_ACCEPTED}")
    results = [_check_of(item, number) for number, item in enumerate(checks)]
    problems = _problems_of(document)
    rows = [QcRow(check.id, check.summary, _VERDICTS.get(check.level)) for check in results]
    needs = [
        Need(_NEED_LEVELS[check.level], f"QC {check.id}: {check.summary}", rule=check.id)
        for check in results
        if check.level in _NEED_LEVELS
    ]
    if problems is not None:
        rows.append(QcRow(DELIVERY_ROW, "; ".join(problems) or "no problems", not problems))
    if problems:
        needs.append(Need("error", f"QC {DELIVERY_ROW}: {'; '.join(problems)}", rule=DELIVERY_ROW))
    return _Qc(tuple(rows), tuple(needs), _named_file(document))


def _finding_of(item: object, number: int) -> QcFinding:
    if not isinstance(item, dict):
        raise QcReportError(f"the QC report has findings[{number}] that is not an object")
    try:
        return QcFinding(item["level"], item["code"], item["message"])
    except (KeyError, TypeError, ValueError) as error:
        raise QcReportError(
            f"the QC report has findings[{number}] that cannot be read: {error!r}"
        ) from error


def _render_subject(document: dict[str, object]) -> tuple[str, tuple[str, ...]]:
    """The row name and file names of a dvr-render report; a master's report also stands for
    the review copy that `dvr-render review` makes of it."""
    review, target = document.get("review"), document.get("target")
    if isinstance(review, str):
        return REVIEW_ROW, (Path(review).name,)
    if isinstance(target, str):
        return MASTER_ROW, (Path(target).name, review_path(Path(target)).name)
    raise QcReportError("the QC report has findings but names no file (target or review)")


def _render_qc(document: dict[str, object]) -> _Qc:
    """A dvr-render report: a row for each finding, then one for the whole check."""
    items = document["findings"]
    if not isinstance(items, list):
        raise QcReportError(f"the QC report has findings that are not a list: {_ACCEPTED}")
    findings = [_finding_of(item, number) for number, item in enumerate(items)]
    name, about = _render_subject(document)
    rows = [
        QcRow(each.code, each.message, False if each.level == "fail" else None) for each in findings
    ]
    fails = sum(each.level == "fail" for each in findings)
    summary = f"{fails} fail, {len(findings) - fails} warn" if findings else "no findings"
    rows.append(QcRow(name, summary, not fails))
    needs = [
        Need(_FINDING_NEEDS[each.level], f"QC {each.code}: {each.message}", rule=each.code)
        for each in findings
    ]
    return _Qc(tuple(rows), tuple(needs), about)


def _qc_of(document: object) -> _Qc:
    if isinstance(document, dict) and "checks" in document:
        return _delivery_qc(document)
    if isinstance(document, dict) and "findings" in document:
        return _render_qc(document)
    raise QcReportError(f"the QC report holds neither checks nor findings: {_ACCEPTED}")


def read_render(render: Path, report: Path, links: FileLinks) -> RenderDraft:
    """The render and the QC rows made from `report`; a render that is not on disk is no render
    for the page, which has nothing to play, and the QC findings still stand as needs.
    """
    if not isinstance(render, Path) or not isinstance(report, Path):
        raise ValueError(f"render and report must be Paths, got {quoted(render)}, {quoted(report)}")
    qc = _qc_of(load_json(report, "the QC report").document)
    needs = list(qc.needs)
    if qc.about and render.name not in qc.about:
        needs.append(Need("warning", f"The QC report is about {qc.about[0]}, not {render.name}."))
    link = links.link(render)
    if link is None:
        text = (
            f"The render {render.name} is missing on disk, so the page has no player and no "
            "QC table."
        )
        return RenderDraft(None, (Need("error", text), *needs))
    LOG.info("render %s with %d QC row(s)", link, len(qc.rows))
    return RenderDraft(Render(link, qc.rows), tuple(needs))
