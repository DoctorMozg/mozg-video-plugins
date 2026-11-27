"""Makes the plan of a run: looks at every selected file, decides, and checks room and names."""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path

from dvrkit.cli_io import part_path
from dvrkit.prepare_beds import bed_items
from dvrkit.prepare_estimate import describe_size, estimate_bytes
from dvrkit.prepare_io import (
    Hasher,
    PrepareInputError,
    Prober,
    free_bytes,
    read_bounded,
)
from dvrkit.prepare_model import (
    PREPARE_VERSION,
    REPORT_NAME,
    SILENCES,
    TOOL,
    Conflict,
    DiskCheck,
    Plan,
    PlanItem,
    Silence,
    Skipped,
    Source,
    fingerprint_of,
    require_member,
    shown,
)
from dvrkit.prepare_rules import Job, Judgement, PrepareRules
from dvrkit.prepare_select import Candidate, Selection
from dvrkit.probe import FfprobeUnavailableError, MediaFacts, ProbeError
from dvrkit.report import clipped, quoted
from dvrkit.sizes import GIB
from dvrkit.stamps import utc_stamp_at
from dvrkit.strict_json import loads_strict
from dvrkit.validate import require_non_negative

LOG = logging.getLogger(__name__)

UNREADABLE = "unreadable"
MAX_DIFFERENCES = 10
HEADER_FIELDS = ("out", "silence", "audio_rate", "manifest")
ITEM_FIELDS = ("source", "outcome", "actions", "recipe", "target", "shares", "reason_code")


@dataclass(frozen=True)
class PlanSettings:
    """What a run is asked for besides its files: where to write, silence and the room to keep."""

    out: Path
    silence: Silence = "add"
    min_free_gib: float = 2.0

    def __post_init__(self) -> None:
        if not isinstance(self.out, Path) or not self.out.is_absolute():
            raise ValueError(f"the target folder must be an absolute path, got {self.out!r}")
        require_member(self.silence, SILENCES, "silence")
        require_non_negative(self.min_free_gib, "min_free_gib")

    @property
    def min_free_bytes(self) -> int:
        return int(self.min_free_gib * GIB)


def _refused(candidate: Candidate, code: str, reason: str) -> PlanItem:
    LOG.warning("%s %s refused (%s): %s", candidate.kind, shown(candidate.key), code, reason)
    return PlanItem(
        key=candidate.key,
        kind=candidate.kind,
        source=Source(candidate.path),
        outcome="refused",
        reason=reason,
        reason_code=code,
    )


def _item(
    candidate: Candidate, source: Source, judgement: Judgement, facts: MediaFacts | None, out: Path
) -> PlanItem:
    recipe = judgement.recipe
    return PlanItem(
        key=candidate.key,
        kind=candidate.kind,
        source=source,
        outcome=judgement.outcome,
        actions=judgement.actions,
        recipe=recipe,
        target=None if recipe is None else out / f"{candidate.key}.{recipe.container}",
        estimated_bytes=0 if recipe is None else estimate_bytes(facts, recipe),
        reason=judgement.reason,
        reason_code=judgement.reason_code,
        facts=facts,
        findings=judgement.findings,
    )


def share_files(items: list[PlanItem]) -> list[PlanItem]:
    """Lets items that cut one source the same way (footage shots) share one prepared file."""
    owners: dict[tuple[str, Path], PlanItem] = {}
    shared: list[PlanItem] = []
    for item in items:
        owner = owners.setdefault((item.kind, item.source.path), item) if item.writes else item
        if owner is item or owner.recipe != item.recipe:
            shared.append(item)
            continue
        LOG.info("%s %s shares the file of %s", item.kind, shown(item.key), shown(owner.key))
        shared.append(replace(item, shares=owner.key, target=owner.target, estimated_bytes=0))
    return shared


def _conflicts(items: list[PlanItem], out: Path) -> tuple[Conflict, ...]:
    found: list[Conflict] = []
    for item in items:
        if not item.writes or item.target is None:
            continue
        part = part_path(item.target)
        if os.path.lexists(item.target):
            found.append(Conflict(item.target, "target_exists", item.key))
        if os.path.lexists(part):
            found.append(Conflict(part, "part_leftover", item.key))
    if os.path.lexists(out / REPORT_NAME):
        found.append(Conflict(out / REPORT_NAME, "report_exists"))
    for conflict in found:
        LOG.warning("%s", conflict.message)
    return tuple(found)


class Planner:
    """Looks at every selected file once and decides; it writes nothing."""

    def __init__(
        self,
        prober: Prober,
        hasher: Hasher,
        free: Callable[[Path], int | None] = free_bytes,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._prober = prober
        self._hasher = hasher
        self._free = free
        self._clock = clock
        self._rules = PrepareRules()

    def plan(self, selection: Selection, settings: PlanSettings) -> Plan:
        """The plan for these files; nothing is opened for writing, and nothing is run."""
        if not isinstance(selection, Selection):
            raise ValueError(f"selection must be a Selection, got {type(selection).__name__}")
        if not isinstance(settings, PlanSettings):
            raise ValueError(f"settings must be PlanSettings, got {type(settings).__name__}")
        stopped = any(found.level == "fail" for found in selection.manifest_findings)
        candidates = () if stopped else selection.candidates
        looked = [self._look(candidate, selection, settings) for candidate in candidates]
        items = share_files([entry for entry in looked if isinstance(entry, PlanItem)])
        if selection.view is not None and not stopped:
            items += bed_items(items, selection.view, settings.out, selection.audio_rate)
        skipped = (*selection.skipped, *(entry for entry in looked if isinstance(entry, Skipped)))
        needed = sum(item.estimated_bytes for item in items)
        disk = DiskCheck(self._free(settings.out), needed, settings.min_free_bytes)
        plan = Plan(
            created_at=utc_stamp_at(self._clock()),
            out=settings.out,
            silence=settings.silence,
            audio_rate=selection.audio_rate,
            items=tuple(items),
            skipped=skipped,
            disk=disk,
            conflicts=_conflicts(items, settings.out),
            manifest=selection.manifest,
            manifest_findings=selection.manifest_findings,
        )
        self._log(plan)
        return plan

    def _look(
        self, candidate: Candidate, selection: Selection, settings: PlanSettings
    ) -> PlanItem | Skipped:
        if candidate.refusal is not None:
            return _refused(candidate, candidate.refusal.code, candidate.refusal.reason)
        if candidate.made is not None and candidate.made.kind == "title":
            return self._card(candidate, selection, settings)
        try:
            facts = self._prober.probe(candidate.path)
            sha256 = self._hasher.hash_file(candidate.path)
        except FfprobeUnavailableError:
            raise
        except ProbeError as error:
            return _refused(candidate, UNREADABLE, clipped(str(error)))
        except OSError as error:
            return _refused(candidate, UNREADABLE, f"cannot be read ({error.strerror or error})")
        if candidate.kind == "file" and facts.kind == "image":
            LOG.info("%s is a still image: not prepared", shown(candidate.key))
            return Skipped(candidate.key, "a still image is not prepared")
        job = Job(
            candidate.kind,
            selection.audio_rate,
            candidate.audio_content,
            candidate.origin,
            settings.silence,
            candidate.made,
            None if candidate.made is None else selection.fps,
        )
        judgement = self._rules.judge(facts, job)
        source = Source(candidate.path, facts.size_bytes, sha256)
        return _item(candidate, source, judgement, facts, settings.out)

    def _card(self, candidate: Candidate, selection: Selection, settings: PlanSettings) -> PlanItem:
        """A title card is drawn from the manifest's text, so the manifest is its source: hashed,
        and never probed."""
        try:
            sha256 = self._hasher.hash_file(candidate.path)
            size = candidate.path.stat().st_size
        except OSError as error:
            return _refused(candidate, UNREADABLE, f"cannot be read ({error.strerror or error})")
        job = Job(
            candidate.kind,
            selection.audio_rate,
            origin=candidate.origin,
            silence=settings.silence,
            made=candidate.made,
            fps=selection.fps,
        )
        source = Source(candidate.path, size, sha256)
        return _item(candidate, source, self._rules.card(job), None, settings.out)

    @staticmethod
    def _log(plan: Plan) -> None:
        LOG.info(
            "plan: %s; %s needed, %s free",
            ", ".join(f"{count} {name}" for name, count in plan.counts().items()),
            describe_size(plan.disk.needed_bytes),
            "unknown" if plan.disk.free_bytes is None else describe_size(plan.disk.free_bytes),
        )
        if not plan.disk.ok:
            LOG.warning("not enough room in %s: the run is refused", shown(plan.out))


def blockers(plan: Plan) -> list[str]:
    """Why a run cannot start, as messages for people; empty when nothing stands in the way."""
    found = [
        f"the manifest fails a check: {each.message}"
        for each in plan.manifest_findings
        if each.level == "fail"
    ]
    found += [conflict.message for conflict in plan.conflicts]
    if not plan.disk.ok:
        free = "unknown" if plan.disk.free_bytes is None else describe_size(plan.disk.free_bytes)
        found.append(
            f"not enough room in {shown(plan.out)}: {describe_size(plan.disk.needed_bytes)} "
            f"needed, {free} free, {describe_size(plan.disk.min_free_bytes)} to be left free"
        )
    return found


def load_saved_plan(path: Path) -> Mapping[str, object]:
    """Reads a plan saved with `plan --json`; anything else is an input error."""
    data = read_bounded(path, "the saved plan")
    named = f"the saved plan {shown(path)}"
    try:
        document = loads_strict(data.decode("utf-8"))
    except UnicodeDecodeError as error:
        raise PrepareInputError(f"{named} is not UTF-8 text: {error.reason}") from error
    except ValueError as error:
        raise PrepareInputError(f"{named} is not JSON: {clipped(str(error))}") from error
    if not isinstance(document, dict) or (document.get("tool"), document.get("mode")) != (
        TOOL,
        "plan",
    ):
        raise PrepareInputError(f"{named} was not made by '{TOOL} plan --json'")
    if document.get("prepare_version") != PREPARE_VERSION:
        found = quoted(document.get("prepare_version"))
        raise PrepareInputError(
            f"{named} is version {found}; this tool reads version {PREPARE_VERSION}"
        )
    return document


def _value(value: object) -> str:
    """A value of a saved plan as a message shows it; a file is named with its hash."""
    if isinstance(value, Mapping):
        return f"{_value(value.get('path'))} (SHA-256 {str(value.get('sha256'))[:12]})"
    return shown(value) if isinstance(value, str) else quoted(value)


def _source_difference(was: object, now: object) -> str:
    if not isinstance(was, Mapping) or not isinstance(now, Mapping):
        return "the file differs"
    if was.get("path") != now.get("path"):
        return f"the file is another one: {_value(was.get('path'))}, now {_value(now.get('path'))}"
    if was.get("size") != now.get("size"):
        return (
            f"the file changed since the plan: {was.get('size')} bytes then, {now.get('size')} now"
        )
    return "the file changed since the plan: its SHA-256 differs"


def _index(items: object) -> dict[tuple[str, str], Mapping[str, object]]:
    """The printed items by (kind, key); a ValueError when the list is not one of items."""
    if not isinstance(items, list):
        raise ValueError("items must be a list")
    found: dict[tuple[str, str], Mapping[str, object]] = {}
    for entry in items:
        kind = entry.get("kind") if isinstance(entry, Mapping) else None
        key = entry.get("key") if isinstance(entry, Mapping) else None
        if not isinstance(kind, str) or not isinstance(key, str):
            raise ValueError("an item needs a kind and a key")
        found[(kind, key)] = entry
    return found


def _item_differences(was: object, now: object) -> list[str]:
    try:
        saved = _index(was)
    except ValueError as error:
        LOG.warning("the items of the saved plan cannot be compared: %s", error)
        return ["the items of the saved plan are not in a form this tool knows"]
    current = _index(now)
    found: list[str] = []
    for identity in [*saved, *(name for name in current if name not in saved)]:
        name = f"{identity[0]} {quoted(identity[1])}"
        if identity not in current:
            found.append(f"{name} is in the saved plan but not in this run")
        elif identity not in saved:
            found.append(f"{name} is in this run but not in the saved plan")
        else:
            for field in ITEM_FIELDS:
                before, after = saved[identity].get(field), current[identity].get(field)
                if before != after:
                    detail = (
                        _source_difference(before, after)
                        if field == "source"
                        else f"{field} changed"
                    )
                    found.append(f"{name}: {detail}")
    return found


def plan_differences(saved: Mapping[str, object], current: Plan) -> list[str]:
    """What differs between a saved plan and this run's, named; empty when they agree."""
    was, now = fingerprint_of(saved), current.fingerprint()
    found = [
        f"{name} differs: {_value(was[name])} in the saved plan, {_value(now[name])} now"
        for name in HEADER_FIELDS
        if was[name] != now[name]
    ]
    found += _item_differences(was["items"], now["items"])
    if was["skipped"] != now["skipped"]:
        found.append("the entries left out of the plan differ")
    if len(found) > MAX_DIFFERENCES:
        return [*found[:MAX_DIFFERENCES], f"and {len(found) - MAX_DIFFERENCES} more differences"]
    return found
