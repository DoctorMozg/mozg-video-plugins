"""The judged half of the listing: the sheet a judge reads and the gate that holds its answer."""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from pubkit.atomic_write import write_text_atomically
from pubkit.errors import PubError
from pubkit.findings import Severity
from pubkit.listing_model import Listing
from pubkit.rules import Rule
from pubkit.strict_json import StrictJsonError, loads_strict
from pubkit.text import clipped, folded

LOG = logging.getLogger(__name__)

LISTING_FILE = "listing.txt"
FILM_FILE = "film.txt"
RULES_FILE = "rules.md"
RESULTS = ("holds", "finding", "not_applicable")
_MAX_ANSWER_BYTES = 1_000_000


def sheet_files(listing: Listing, film: Sequence[str], rules: Sequence[Rule]) -> dict[str, str]:
    """The three files of a round folder: the texts under their paths, the film and the rules.
    Claims, search words and rejected drafts are the writer's log, so they are left out."""
    texts = "".join(f"{each.path}: {each.text}\n" for each in listing.texts())
    statements = "".join(
        f"{rule.id} (a finding is {rule.tier.ceiling.value} at most): {rule.statement}\n"
        for rule in rules
    )
    return {
        LISTING_FILE: texts,
        FILM_FILE: "\n".join([*_series_line(listing), *film]) + "\n",
        RULES_FILE: statements,
    }


def _series_line(listing: Listing) -> list[str]:
    series = listing.series
    if series is None:
        return []
    place = f"episode {series.episode}" + (
        "" if series.episodes is None else f" of {series.episodes}"
    )
    return [f"series (packaging, declared in the listing): {series.title}, {place}"]


def write_sheet(folder: Path, files: Mapping[str, str]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        write_text_atomically(folder / name, text)
    LOG.info("wrote the round folder %s", folder)


@dataclass(frozen=True)
class GateResult:
    accepted: tuple[dict[str, object], ...]
    lines: tuple[str, ...]
    unjudged: tuple[str, ...]
    withdrawn: int

    @property
    def passed(self) -> bool:
        return not (self.withdrawn or self.unjudged)

    def text(self) -> str:
        unjudged = ",".join(self.unjudged) or "none"
        kept = f"{len(self.accepted)} kept, {self.withdrawn} withdrawn, unjudged: {unjudged}"
        return "\n".join([*self.lines, f"gate: {kept}"]) + "\n"


def read_answer(path: Path) -> Mapping[str, object]:
    """The JSON object of a judge's answer, found even when prose or a fence surrounds it."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise PubError(f"cannot read the judge's answer {path}: {error}") from error
    if len(text) > _MAX_ANSWER_BYTES:
        raise PubError(f"the judge's answer {path} is larger than {_MAX_ANSWER_BYTES} bytes")
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise PubError(
            f"the judge's answer {path} holds no object between a first {{ and a last }}"
        )
    try:
        answer = loads_strict(text[start : end + 1])
    except StrictJsonError as error:
        raise PubError(f"the judge's answer {path} is not valid JSON: {error}") from error
    if not isinstance(answer, dict) or not isinstance(answer.get("checked"), list):
        raise PubError(f"the judge's answer {path} needs a checked list and a findings list")
    if not isinstance(answer.get("findings"), list):
        raise PubError(f"the judge's answer {path} needs a checked list and a findings list")
    return answer


def run_gate(listing: Listing, rules: Sequence[Rule], answer: Mapping[str, object]) -> GateResult:
    """Keeps the findings whose rule, place and quote can be confirmed in the listing; reports the
    rest and the rules left unjudged."""
    wanted = {rule.id: rule for rule in rules}
    texts = {each.path: folded(each.text) for each in listing.texts()}
    lines: list[str] = []
    judged = _judged(answer["checked"], wanted, lines)  # type: ignore[arg-type]
    accepted: list[dict[str, object]] = []
    withdrawn = 0
    for item in answer["findings"]:  # type: ignore[attr-defined]
        try:
            accepted.append(_confirm(item, wanted, texts))
        except ValueError as reason:
            withdrawn += 1
            lines.append(f"withdrawn {_label(item)}: {reason}")
        else:
            lines.append(f"kept {_label(item)}")
    kept = {each["rule"] for each in accepted}
    for rule, result in judged.items():
        if result == "finding" and rule not in kept:
            lines.append(f"note: {rule} answered finding and no finding of it survived")
    unjudged = tuple(rule for rule in wanted if rule not in judged)
    LOG.info("gate: %d kept, %d withdrawn, %d unjudged", len(accepted), withdrawn, len(unjudged))
    return GateResult(tuple(accepted), tuple(lines), unjudged, withdrawn)


def _label(item: object) -> str:
    row = item if isinstance(item, Mapping) else {}
    return f"{clipped(str(row.get('rule')), 40)} {clipped(str(row.get('path')), 120)}"


def _judged(
    checked: Sequence[object], wanted: Mapping[str, Rule], lines: list[str]
) -> dict[str, str]:
    judged: dict[str, str] = {}
    for entry in checked:
        row = entry if isinstance(entry, Mapping) else {}
        rule, result, evidence = row.get("rule"), row.get("result"), row.get("evidence")
        if rule not in wanted or rule in judged:
            lines.append(f"problem: checked lists {clipped(str(rule), 40)}, no rule here or twice")
        elif result not in RESULTS or not isinstance(evidence, str) or not evidence.strip():
            lines.append(f"problem: checked entry of {rule} needs a result and a line of evidence")
        else:
            judged[str(rule)] = str(result)
    return judged


def _confirm(
    item: object, wanted: Mapping[str, Rule], texts: Mapping[str, str]
) -> dict[str, object]:
    if not isinstance(item, Mapping):
        raise ValueError("a finding that is not a JSON object")
    rule = wanted.get(str(item.get("rule")))
    if rule is None:
        raise ValueError("its rule is not one of this round")
    try:
        severity = Severity(str(item.get("severity")))
    except ValueError:
        raise ValueError(
            f"severity {clipped(str(item.get('severity')), 20)} is not error, warning or info"
        ) from None
    if severity.rank > rule.tier.ceiling.rank:
        raise ValueError(f"{rule.id} is {rule.tier.ceiling.value} at most, not {severity.value}")
    for field in ("message", "quote", "path"):
        if not isinstance(item.get(field), str) or not str(item[field]).strip():
            raise ValueError(f"{field} is missing")
    place = texts.get(str(item["path"]))
    if place is None:
        raise ValueError(
            f"path {clipped(str(item['path']), 80)} is no title, description or caption"
        )
    quoted = [folded(part) for part in str(item["quote"]).split('"')[1::2] if part.strip()]
    if not quoted or not any(part in place for part in quoted):
        raise ValueError("no double-quoted text of the quote is part of the text at the path")
    return {
        key: item[key]
        for key in ("rule", "severity", "message", "quote", "path")
        + (("suggested_fix",) if isinstance(item.get("suggested_fix"), str) else ())
    }


def accepted_json(result: GateResult) -> str:
    return json.dumps(list(result.accepted), indent=2, ensure_ascii=False) + "\n"
