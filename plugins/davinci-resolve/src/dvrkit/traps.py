"""The traps ledger: what Resolve does that an agent would not expect, one record per trap."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, NoReturn, cast, get_args

from dvrkit.cli_io import read_capped_text
from dvrkit.guard_types import Rule
from dvrkit.paths import DATA_DIR, PLUGIN_ROOT
from dvrkit.reference_contents import with_contents
from dvrkit.report import clipped
from dvrkit.strict_json import loads_strict

Domain = Literal[
    "python",
    "media-pool",
    "timeline",
    "interchange",
    "colour",
    "fusion",
    "audio",
    "captions",
    "render",
    "deliver",
    "verify",
    "assemble-ai-media",
]
Severity = Literal["crash", "hang", "destructive", "silent", "quirk"]
Status = Literal["SOLVED", "WORKAROUND", "UNTESTED", "UI-ONLY", "QUIRK"]
Verdict = Literal["confirmed", "gone"]

DOMAINS: tuple[str, ...] = get_args(Domain)
SEVERITIES: tuple[str, ...] = get_args(Severity)
STATUSES: tuple[str, ...] = get_args(Status)
VERDICTS: tuple[str, ...] = get_args(Verdict)
RULES: tuple[str, ...] = get_args(Rule)

DEFAULT_LEDGER = DATA_DIR / "traps.json"
SKILLS_DIR = PLUGIN_ROOT / "skills"

FIELDS = (
    "id",
    "domain",
    "symbol",
    "reality",
    "recommendation",
    "severity",
    "status",
    "evidence",
    "builds",
    "hook",
)
MAX_ID = 48
MAX_SYMBOL = 80
MAX_REALITY = 400
MAX_RECOMMENDATION = 300
MAX_EVIDENCE = 240
MAX_VERSION = 20

_SLUG = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
_VERSION = re.compile(r"\d+(\.\d+){1,3}", re.ASCII)
# These statuses claim a verification, so they must name the build that was checked.
_VERIFIED_STATUSES = frozenset({"SOLVED", "WORKAROUND", "QUIRK"})


def is_build_number(text: str) -> bool:
    """True for a dotted Resolve build such as `21.1.1.10`, the form the ledger names builds in."""
    return len(text) <= MAX_VERSION and _VERSION.fullmatch(text) is not None


class LedgerError(ValueError):
    """The ledger file, or an entry in it, breaks the schema."""


@dataclass(frozen=True)
class BuildNote:
    version: str
    verdict: Verdict


@dataclass(frozen=True)
class Trap:
    id: str
    domain: Domain
    symbol: str
    reality: str
    recommendation: str
    severity: Severity
    status: Status
    evidence: tuple[str, ...]
    builds: tuple[BuildNote, ...]
    hook: Rule | None


def _fail(where: str, message: str) -> NoReturn:
    raise LedgerError(f"{where}: {message}")


def _line(value: object, label: str, where: str, limit: int) -> str:
    if not isinstance(value, str):
        _fail(where, f"{label} must be a string")
    if not value.strip():
        _fail(where, f"{label} is empty")
    if value != value.strip() or "\n" in value or "\r" in value:
        _fail(where, f"{label} must be one trimmed line")
    # The JSON formatter in pre-commit escapes non-ASCII, which would make the file unreadable.
    if not value.isascii():
        _fail(where, f"{label} must be ASCII")
    if len(value) > limit:
        _fail(where, f"{label} is {len(value)} characters, the limit is {limit}")
    return value


def _choice(value: object, allowed: tuple[str, ...], label: str, where: str) -> str:
    if not isinstance(value, str) or value not in allowed:
        _fail(where, f"{label} {value!r} is not one of {', '.join(allowed)}")
    return value


def _evidence(value: object, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        _fail(where, "evidence must be a non-empty list")
    return tuple(_line(item, f"evidence[{i}]", where, MAX_EVIDENCE) for i, item in enumerate(value))


def _build_note(item: object, label: str, where: str) -> BuildNote:
    if not isinstance(item, dict) or set(item) != {"version", "verdict"}:
        _fail(where, f"{label} needs exactly version and verdict")
    version = _line(item["version"], f"{label}.version", where, MAX_VERSION)
    if not is_build_number(version):
        _fail(where, f"{label}.version {version!r} is not a dotted build number")
    verdict = _choice(item["verdict"], VERDICTS, f"{label}.verdict", where)
    return BuildNote(version, cast(Verdict, verdict))


def _builds(value: object, where: str) -> tuple[BuildNote, ...]:
    if not isinstance(value, list):
        _fail(where, "builds must be a list")
    notes = tuple(_build_note(item, f"builds[{i}]", where) for i, item in enumerate(value))
    if len({note.version for note in notes}) != len(notes):
        _fail(where, "builds names a version twice")
    return notes


def _hook(value: object, where: str) -> Rule | None:
    if value is None:
        return None
    return cast(Rule, _choice(value, RULES, "hook", where))


def _check_consistency(status: str, builds: tuple[BuildNote, ...], where: str) -> None:
    if status == "UNTESTED" and builds:
        _fail(where, "UNTESTED means no build was checked, but builds is not empty")
    if status in _VERIFIED_STATUSES and not builds:
        _fail(where, f"{status} claims a check, so builds must name the build")


def _entry(raw: object, index: int) -> Trap:
    where = f"traps[{index}]"
    if not isinstance(raw, dict):
        _fail(where, "must be an object")
    if set(raw) != set(FIELDS):
        missing, extra = sorted(set(FIELDS) - set(raw)), sorted(set(raw) - set(FIELDS))
        _fail(where, f"keys differ from the schema: missing {missing}, unexpected {extra}")
    identifier = _line(raw["id"], "id", where, MAX_ID)
    if not _SLUG.fullmatch(identifier):
        _fail(where, f"id {identifier!r} is not a kebab-case slug")
    where = identifier
    status = _choice(raw["status"], STATUSES, "status", where)
    builds = _builds(raw["builds"], where)
    _check_consistency(status, builds, where)
    return Trap(
        id=identifier,
        domain=cast(Domain, _choice(raw["domain"], DOMAINS, "domain", where)),
        symbol=_line(raw["symbol"], "symbol", where, MAX_SYMBOL),
        reality=_line(raw["reality"], "reality", where, MAX_REALITY),
        recommendation=_line(raw["recommendation"], "recommendation", where, MAX_RECOMMENDATION),
        severity=cast(Severity, _choice(raw["severity"], SEVERITIES, "severity", where)),
        status=cast(Status, status),
        evidence=_evidence(raw["evidence"], where),
        builds=builds,
        hook=_hook(raw["hook"], where),
    )


def parse_traps(text: str) -> tuple[Trap, ...]:
    """Read the ledger text; the first schema break stops the load with the entry named."""
    try:
        data = loads_strict(text)
    except ValueError as error:
        raise LedgerError(f"the ledger is not valid JSON: {clipped(str(error))}") from error
    if not isinstance(data, list):
        raise LedgerError("the ledger must be a JSON list of entries")
    traps = tuple(_entry(raw, index) for index, raw in enumerate(data))
    seen: set[str] = set()
    for trap in traps:
        if trap.id in seen:
            raise LedgerError(f"{trap.id}: the id is used twice")
        seen.add(trap.id)
    return traps


def load_traps(path: Path = DEFAULT_LEDGER) -> tuple[Trap, ...]:
    try:
        return parse_traps(read_capped_text(path))
    except (OSError, UnicodeDecodeError) as error:
        raise LedgerError(f"cannot read the ledger {path}: {error}") from error


def _order(trap: Trap) -> tuple[int, int, str]:
    return DOMAINS.index(trap.domain), SEVERITIES.index(trap.severity), trap.id


def _as_object(trap: Trap) -> dict[str, object]:
    return {
        "id": trap.id,
        "domain": trap.domain,
        "symbol": trap.symbol,
        "reality": trap.reality,
        "recommendation": trap.recommendation,
        "severity": trap.severity,
        "status": trap.status,
        "evidence": list(trap.evidence),
        "builds": [{"version": b.version, "verdict": b.verdict} for b in trap.builds],
        "hook": trap.hook,
    }


def dump_traps(traps: Sequence[Trap]) -> str:
    """The canonical file text: sorted, and laid out as the JSON formatter in pre-commit does."""
    return json.dumps([_as_object(trap) for trap in sorted(traps, key=_order)], indent=2) + "\n"


def _meta(trap: Trap) -> str:
    parts = [f"Severity: {trap.severity}.", f"Status: {trap.status}."]
    if trap.builds:
        checked = ", ".join(f"{note.version} {note.verdict}" for note in trap.builds)
        parts.append(f"Builds: {checked}.")
    if trap.hook:
        parts.append(f"Guard: {trap.hook}.")
    return " ".join(parts)


def render_domain(domain: str, traps: Sequence[Trap]) -> str | None:
    """The references file of one skill, or None when the ledger holds nothing for it."""
    if domain not in DOMAINS:
        raise ValueError(f"{domain!r} is not one of {', '.join(DOMAINS)}")
    entries = sorted((trap for trap in traps if trap.domain == domain), key=_order)
    if not entries:
        return None
    lines = [
        f"# Traps: {domain}",
        "",
        "Generated from `data/traps.json` by `scripts/render_traps.py`.",
        "Edit the ledger, not this file.",
        f"Order: {', '.join(SEVERITIES)}. UNTESTED means no Resolve build was checked.",
    ]
    for trap in entries:
        lines += ["", f"## {trap.id}: {trap.symbol}", "", _meta(trap)]
        lines += [f"Happens: {trap.reality}", f"Do: {trap.recommendation}"]
        lines.append(f"Evidence: {'; '.join(trap.evidence)}")
    return "\n".join(with_contents(lines)) + "\n"


def skill_folder(domain: str, skills_dir: Path = SKILLS_DIR) -> Path:
    return skills_dir / f"resolve-{domain}"


@dataclass(frozen=True)
class RenderPlan:
    """Files to compare or write, domains whose skill is not written yet, and stale files."""

    files: Mapping[Path, str]
    pending: tuple[str, ...]
    stale: tuple[Path, ...]


def plan_render(traps: Sequence[Trap], skills_dir: Path = SKILLS_DIR) -> RenderPlan:
    files: dict[Path, str] = {}
    pending: list[str] = []
    stale: list[Path] = []
    for domain in DOMAINS:
        folder = skill_folder(domain, skills_dir)
        rendered = render_domain(domain, traps)
        target = folder / "references" / "traps.md"
        if not (folder / "SKILL.md").is_file():
            if rendered:
                pending.append(domain)
        elif rendered:
            files[target] = rendered
        elif target.is_file():
            stale.append(target)
    return RenderPlan(files, tuple(pending), tuple(stale))


def outdated(plan: RenderPlan) -> list[Path]:
    """Planned files that are missing or differ from what the ledger renders."""
    return sorted(path for path, text in plan.files.items() if _read(path) != text)


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _parse(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Write the traps reference file of every skill.")
    parser.add_argument("--ledger", type=Path, default=DEFAULT_LEDGER)
    parser.add_argument("--skills-dir", type=Path, default=SKILLS_DIR)
    parser.add_argument("--check", action="store_true", help="compare only, write nothing")
    return parser.parse_args(argv)


def _check(plan: RenderPlan) -> int:
    changed = outdated(plan)
    for path in changed:
        print(f"traps drift: {path}", file=sys.stderr)
    for path in plan.stale:
        print(f"traps drift: {path} has no entries in the ledger; remove it", file=sys.stderr)
    return 1 if changed or plan.stale else 0


def _write(plan: RenderPlan) -> int:
    # Deleting is left to the user, so a stale file stops the run before anything is written.
    for path in plan.stale:
        print(f"render_traps: {path} has no entries in the ledger; remove it", file=sys.stderr)
    if plan.stale:
        return 1
    changed = outdated(plan)
    for path in changed:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(plan.files[path], encoding="utf-8")
    waiting = f"; no skill yet for {', '.join(plan.pending)}" if plan.pending else ""
    print(f"wrote {len(changed)} of {len(plan.files)} files{waiting}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse(sys.argv[1:] if argv is None else argv)
    try:
        plan = plan_render(load_traps(args.ledger), args.skills_dir)
        return _check(plan) if args.check else _write(plan)
    except (OSError, ValueError) as error:
        print(f"render_traps: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
