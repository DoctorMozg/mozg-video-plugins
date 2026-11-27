"""A finding as a judge writes it: what makes it worth keeping, and the entry it becomes."""

from __future__ import annotations

import logging
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from types import MappingProxyType

from dramakit.allowance import Allowance, allowed
from dramakit.findings import Finding, FixKind, Severity
from dramakit.package_artifact import Artifact
from dramakit.package_quotes import quote_gap, repeats_message
from dramakit.quoted_text import excerpts
from dramakit.review_tail import Entry, entry_of
from dramakit.rules import Rule

LOG = logging.getLogger(__name__)

REQUIRED = ("rule", "severity", "message", "quote", "path")
NOTE_FIELDS = ("message", "quote", "path")
# A rule the review data does not name needs the one excerpt that every quote must hold.
ONE_EACH: Mapping[str, int] = MappingProxyType({})


class Withdrawn(Exception):
    """A finding or note that cannot be kept; the message is the reason the gate prints."""


@dataclass(frozen=True)
class Note:
    """A defect no rule names: what is wrong, the text that shows it and the place it is at."""

    message: str
    quote: str
    path: str


@dataclass(frozen=True)
class Draft:
    """A finding with every field a judge has to give; its fix, kind and references are optional."""

    rule: str
    severity: Severity
    message: str
    quote: str
    path: str
    fix_kind: FixKind = FixKind.CREATIVE
    suggested_fix: str | None = None
    refs: tuple[str, ...] = ()

    def finding(self, rule: Rule, allowances: Sequence[Allowance] = ()) -> Finding:
        """The finding in the shape the package stores. The tier of the rule caps the severity,
        and the tier, the owning skill and the status come from the registry, not from the judge.
        A thing the brief allows for this rule makes it an info note that names the allowance.
        """
        if rule.id != self.rule:
            raise ValueError(f"a finding of {self.rule} cannot be made from the rule {rule.id}")
        severity = min(self.severity, rule.tier.ceiling, key=lambda each: each.rank)
        found = allowed(allowances, rule.id, text=f"{self.quote} {self.path}")
        if found is not None:
            return replace(
                rule.finding(f"{self.message} ({found.note})", self.quote, Severity.INFO),
                path=self.path,
                refs=self.refs,
            )
        return replace(
            rule.finding(self.message, self.quote, severity),
            path=self.path,
            fix_kind=self.fix_kind,
            suggested_fix=self.suggested_fix,
            refs=self.refs,
        )


def read_note(item: object, artifact: Artifact) -> Note:
    """A note with its quote confirmed in the artifact; raises `Withdrawn` with the reason."""
    _, (message, quote, path) = _fields(item, NOTE_FIELDS)
    _confirm(quote, message, path, artifact)
    return Note(message, quote, path)


def read_draft(
    item: object,
    wanted: Collection[str],
    artifact: Artifact,
    least: Mapping[str, int] = ONE_EACH,
) -> Draft:
    """A finding of a rule in `wanted`, with its quote confirmed in the artifact and holding the
    excerpts `least` asks of its rule; raises `Withdrawn` with the reason where it is not one.
    """
    body, (rule, severity, message, quote, path) = _fields(item, REQUIRED)
    if rule not in wanted:
        raise Withdrawn(f"{rule} is not a rule of this pass")
    if severity not in {each.value for each in Severity}:
        raise Withdrawn(f"severity {severity!r} is not info, warning or error")
    _confirm(quote, message, path, artifact)
    _require_excerpts(rule, quote, least.get(rule, 1))
    return Draft(
        rule,
        Severity(severity),
        message,
        quote,
        path,
        FixKind.MECHANICAL if body.get("fix_kind") == "mechanical" else FixKind.CREATIVE,
        _fix_of(body.get("suggested_fix")),
        _refs_of(body.get("refs")),
    )


def _fields(item: object, names: Sequence[str]) -> tuple[Mapping[str, object], list[str]]:
    """The item and the texts of its required members; `Withdrawn` unless all are non-blank."""
    values = [item.get(key) for key in names] if isinstance(item, Mapping) else []
    if (
        not isinstance(item, Mapping)
        or len(values) != len(names)
        or not all(isinstance(each, str) and each.strip() for each in values)
    ):
        raise Withdrawn(f"needs {', '.join(names)} as non-empty text")
    return item, [str(each) for each in values]


def unconfirmed(quote: str, path: str, artifact: Artifact) -> str | None:
    """Why the text a quote holds cannot be confirmed in the artifact under `path`, or None when
    it can be: the reason a finding is withdrawn and a recorded decision is out of date.
    """
    gap = quote_gap(quote, path, artifact)
    if gap is not None:
        return gap.reason
    if artifact.under(path) is None:
        return f"path {path!r} names no place of the artifact"
    return None


def out_of_date(entry: Mapping[str, object], artifact: Artifact) -> bool:
    """Whether the text a recorded entry quotes is gone from the artifact. A script that is not
    read cannot tell, so nothing is called out of date then.
    """
    quote, path = entry.get("quote"), entry.get("path")
    if not (isinstance(quote, str) and isinstance(path, str)):
        return False
    if not artifact.script_read:
        LOG.warning(
            "the script is not read, so the quote of %s at %s is not tested",
            entry.get("rule"),
            path,
        )
        return False
    return unconfirmed(quote, path, artifact) is not None


def canonical_entry(entry: Entry, artifact: Artifact) -> Entry:
    """The entry with its path in the canonical form, by the ids of the items, so that an item
    added before it cannot move it. A stale entry, whose quote is not under its path, stays as
    written: an id would pin it to whatever item lies there now.
    """
    quote, path = entry.get("quote"), entry.get("path")
    if not (isinstance(quote, str) and isinstance(path, str)):
        return entry
    if unconfirmed(quote, path, artifact) is not None:
        LOG.debug("%s at %s is not current, so its path stays as written", entry.get("rule"), path)
        return entry
    canonical = artifact.canonical(path)
    if canonical == path:
        return entry
    LOG.debug("%s at %s is stored as %s", entry.get("rule"), path, canonical)
    return {**entry, "path": canonical}


def canonical_item(item: object, artifact: Artifact) -> object:
    """An item of the tail findings, made canonical when it is an entry."""
    entry = entry_of(item)
    return item if entry is None else canonical_entry(entry, artifact)


def _confirm(quote: str, message: str, path: str, artifact: Artifact) -> None:
    if repeats_message(quote, message):
        raise Withdrawn("the quote repeats the message")
    problem = unconfirmed(quote, path, artifact)
    if problem is not None:
        raise Withdrawn(problem)


def _require_excerpts(rule: str, quote: str, least: int) -> None:
    found = set(excerpts(quote))
    # An excerpt inside another quotes the same words again, so it shows no second line.
    apart = [each for each in found if not any(each != other and each in other for other in found)]
    if len(apart) < least:
        raise Withdrawn(
            f"{rule} needs {least} quoted excerpts, none part of another, one for each line it "
            f"sets against the other; the quote holds {len(apart)}"
        )


def _fix_of(value: object) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def _refs_of(value: object) -> tuple[str, ...]:
    if (
        isinstance(value, list)
        and value
        and all(isinstance(ref, str) and ref.strip() for ref in value)
    ):
        return tuple(value)
    return ()
