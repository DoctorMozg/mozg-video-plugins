"""Health checks of what the plugin ships: the data files load and their facts are not too old."""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Callable, Sequence
from collections.abc import Set as AbstractSet
from datetime import date
from typing import TypeVar

from dramakit.check_names import counts_by_group
from dramakit.errors import DramaError
from dramakit.evidence import Evidence
from dramakit.families import Families
from dramakit.families_loader import FamiliesSource
from dramakit.freshness import Freshness
from dramakit.gates_loader import GatesSource
from dramakit.names import NameSet
from dramakit.names_loader import NamesSource
from dramakit.profiles import Profiles
from dramakit.profiles_loader import ProfilesSource
from dramakit.rates import RatePack
from dramakit.rates_loader import RatePackSource
from dramakit.references import DataIndex, DataRows, reference_problems
from dramakit.report import Check, Level, Report
from dramakit.review_data import ReviewData
from dramakit.review_loader import ReviewSource
from dramakit.rules import REFERENCE_KINDS, RuleRegistry
from dramakit.rules_loader import RegistrySource
from dramakit.sources import Sources
from dramakit.text import counted

LOG = logging.getLogger(__name__)

TITLE = "dramakit health"
_IN_FAMILIES = "the sources of a row are in data/families.json"
_IN_PROFILES = "the sources of a row are in data/profiles/"
_IN_NAMES = "the sources of a row are in data/names.json"
_IN_REVIEW = "the sources of a row are in data/review.json"
_IN_GATES = "the sources of a gate are in data/gates.json"
_LISTED_IDS = 8
_LISTED_PROBLEMS = 3

T = TypeVar("T")

# Each entry comes with the id of the rule, rate or row that owns it.
Owned = Sequence[tuple[str, Evidence]]


def run(sources: Sources, today: date, implemented: AbstractSet[str]) -> Report:
    """Runs every check; a file that does not load fails its own checks and no others.
    `implemented` names the checks the code can run, which are held against the rules.
    """
    registry, checks = _rules_checks(sources.registry, today, implemented)
    pack, found = _rates_checks(sources.rates, today)
    checks.extend(found)
    families, found = _families_checks(sources.families, pack, today)
    checks.extend(found)
    profiles, found = _profiles_checks(sources.profiles, pack, today)
    checks.extend(found)
    names, found = _names_checks(sources.names, today)
    checks.extend(found)
    review, found = _review_checks(sources.review, today)
    checks.extend(found)
    checks.extend(_gates_checks(sources.gates, review, today))
    loaded: dict[str, DataRows] = {
        kind: data
        for kind, data in (
            ("rate", pack),
            ("family", families),
            ("profile", profiles),
            ("names", names),
        )
        if data is not None
    }
    if registry is not None and loaded.keys() == set(REFERENCE_KINDS):
        checks.append(_references_check(registry, DataIndex.of(loaded)))
    return Report.of(TITLE, checks)


def _loaded(label: str, restore: str, load: Callable[[], T]) -> T | Check:
    """The data, or the failed check that names the file to restore."""
    try:
        return load()
    except DramaError as error:
        LOG.warning("the %s did not load: %s", label, error)
        fix = f"reinstall the plugin, or restore {restore} from its release"
        return Check(label, Level.FAIL, str(error), fix)


def _not_read(label: str, takes: str = "numbers", source: str = "rates") -> Check:
    # The cause is a failure of its own, so this one only says what could not be vouched for.
    return Check(
        label,
        Level.WARN,
        f"not read: it takes {takes} from the {source} file, which did not load",
        f"fix the {source} file first",
    )


def _owned(kind: str, data: DataRows) -> Owned:
    return [(f"{kind}:{row_id}", entry) for row_id, entries in data.rows() for entry in entries]


def _rules_checks(
    load: RegistrySource, today: date, implemented: AbstractSet[str]
) -> tuple[RuleRegistry | None, list[Check]]:
    registry = _loaded("rules file", "data/rules.json", load)
    if isinstance(registry, Check):
        return None, [registry]
    owned = [(rule.id, entry) for rule, entry in registry.evidence_entries()]
    return registry, [
        _rules_check(registry),
        _evidence_check("rules", owned, today, _shown_by("rules")),
        _script_checks(registry, implemented),
    ]


def _rates_checks(load: RatePackSource, today: date) -> tuple[RatePack | None, list[Check]]:
    pack = _loaded("rates file", "data/rates/en.json", load)
    if isinstance(pack, Check):
        return None, [pack]
    owned = [(rate.id, entry) for rate, entry in pack.evidence_entries()]
    return pack, [_rates_check(pack), _evidence_check("rates", owned, today, _shown_by("rates"))]


def _families_checks(
    load: FamiliesSource, pack: RatePack | None, today: date
) -> tuple[Families | None, list[Check]]:
    if pack is None:
        return None, [_not_read("families file")]
    families = _loaded("families file", "data/families.json", lambda: load(pack))
    if isinstance(families, Check):
        return None, [families]
    detail = (
        f"{counted(len(families.names), 'family', 'families')}, "
        f"{counted(len(families.templates), 'template')}, "
        f"{counted(len(families.facts.facts), 'fact')}"
    )
    return families, [
        Check("families file", Level.OK, detail),
        _evidence_check("families", _owned("family", families), today, _IN_FAMILIES),
    ]


def _profiles_checks(
    load: ProfilesSource, pack: RatePack | None, today: date
) -> tuple[Profiles | None, list[Check]]:
    if pack is None:
        return None, [_not_read("profiles file")]
    profiles = _loaded("profiles file", "data/profiles/", lambda: load(pack))
    if isinstance(profiles, Check):
        return None, [profiles]
    kinds = (
        ("generator", profiles.generators),
        ("voice", profiles.voices),
        ("image", profiles.images),
        ("music", profiles.musics),
        ("sound", profiles.sounds),
    )
    detail = ", ".join(counted(len(found), f"{kind} profile") for kind, found in kinds)
    return profiles, [
        Check("profiles file", Level.OK, detail),
        _evidence_check("profiles", _owned("profile", profiles), today, _IN_PROFILES),
    ]


def _names_checks(load: NamesSource, today: date) -> tuple[NameSet | None, list[Check]]:
    names = _loaded("names file", "data/names.json", load)
    if isinstance(names, Check):
        return None, [names]
    detail = f"{counted(len(names.lists), 'name list')}, language {names.language}"
    return names, [
        Check("names file", Level.OK, detail),
        _evidence_check("names", _owned("names", names), today, _IN_NAMES),
    ]


def _review_checks(load: ReviewSource, today: date) -> tuple[ReviewData | None, list[Check]]:
    review = _loaded("review file", "data/review.json", load)
    if isinstance(review, Check):
        return None, [review]
    detail = (
        f"{counted(len(review.classes), 'runtime class', 'runtime classes')}, "
        f"{counted(len(review.evaluators), 'pass', 'passes')}"
    )
    return review, [
        Check("review file", Level.OK, detail),
        _evidence_check("review", _owned("review", review), today, _IN_REVIEW),
    ]


def _gates_checks(load: GatesSource, review: ReviewData | None, today: date) -> list[Check]:
    # The rows of the gate table are the runtime classes of the review file.
    if review is None:
        return [_not_read("gates file", "its rows", "review")]
    plan = _loaded("gates file", "data/gates.json", lambda: load(review))
    if isinstance(plan, Check):
        return [plan]
    owned = [
        (f"gate:{gate_id}", entry) for gate_id, entries in plan.evidence_rows() for entry in entries
    ]
    detail = f"{counted(len(plan.gates), 'gate')}, {counted(len(plan.rows), 'row')}"
    return [
        Check("gates file", Level.OK, detail),
        _evidence_check("gates", owned, today, _IN_GATES),
    ]


def _rules_check(registry: RuleRegistry) -> Check:
    detail = (
        f"{len(registry.rules)} rules, {len(registry.skills)} skills, "
        f"{len(registry.families)} families, {len(registry.scripted_checks())} scripted checks"
    )
    return Check("rules file", Level.OK, detail)


def _rates_check(pack: RatePack) -> Check:
    groups = {rate.group for rate in pack.rates}
    return Check(
        "rates file",
        Level.OK,
        f"{len(pack.rates)} rates, {len(groups)} groups, language {pack.language}",
    )


def _script_checks(registry: RuleRegistry, implemented: AbstractSet[str]) -> Check:
    """Holds the checks the rules name against the checks the code has."""
    declared = registry.scripted_checks()
    unnamed = sorted(implemented - declared)
    if unnamed:
        LOG.warning("the code has checks that no rule names: %s", ", ".join(unnamed))
        return Check(
            "script checks",
            Level.FAIL,
            f"the code has {counted(len(unnamed), 'check')} that no rule names: {_ids(unnamed)}",
            "name each in the check field of a rule in data/rules.json, or remove it from the code",
        )
    waiting = declared - implemented
    if waiting:
        groups = counts_by_group(waiting)
        LOG.info("%d of %d scripted checks are not built: %s", len(waiting), len(declared), groups)
        return Check(
            "script checks",
            Level.WARN,
            f"{len(declared & implemented)} of {len(declared)} scripted checks are built; "
            f"not built yet: {groups}",
            "a rule whose check is not built is not run, so read those rules by hand until it is",
        )
    return Check(
        "script checks", Level.OK, f"{counted(len(declared), 'scripted check')}, all built"
    )


def _references_check(registry: RuleRegistry, index: DataIndex) -> Check:
    """Holds the rules against the data rows they name, and against copies of a row's evidence."""
    problems = reference_problems(registry, index)
    if not problems:
        named = sum(len(rule.rests_on) for rule in registry.rules)
        return Check(
            "rule references",
            Level.OK,
            f"{counted(named, 'reference')} in the rules, all found; no evidence copied from a row",
        )
    unlisted = len(problems) - _LISTED_PROBLEMS
    detail = f"{counted(len(problems), 'problem')}: " + "; ".join(problems[:_LISTED_PROBLEMS])
    return Check(
        "rule references",
        Level.FAIL,
        detail + (f"; and {unlisted} more" if unlisted > 0 else ""),
        "name the row in rests_on and drop the copied entry in data/rules.json, "
        "or add the row it names to its data file",
    )


def _shown_by(command: str) -> str:
    return f"`{command} show ID` lists the sources"


def _evidence_check(label: str, owned: Owned, today: date, where: str) -> Check:
    """`label` names the data file; `where` tells how to see the sources of an owner."""
    counts: Counter[Freshness] = Counter()
    owners: dict[Freshness, list[str]] = {Freshness.STALE: [], Freshness.FUTURE: []}
    for owner, entry in owned:
        state = entry.freshness(today)
        counts[state] += 1
        if state in owners and owner not in owners[state]:
            owners[state].append(owner)
    detail = (
        f"{sum(counts.values())} entries: {counts[Freshness.FRESH]} fresh, "
        f"{counts[Freshness.STALE]} stale, {counts[Freshness.UNTESTED]} UNTESTED, "
        f"{counts[Freshness.FUTURE]} future"
    )
    fixes: list[str] = []
    if owners[Freshness.FUTURE]:
        fixes.append(
            "a check dated after today is a typo or a wrong clock, so correct verified_on in "
            + _ids(owners[Freshness.FUTURE])
        )
    if owners[Freshness.STALE]:
        fixes.append(
            "look the sources up again and update verified_on in "
            + _ids(owners[Freshness.STALE])
            + f"; {where}"
        )
    level = Level.OK
    if owners[Freshness.STALE]:
        level = Level.WARN
    if owners[Freshness.FUTURE]:
        level = Level.FAIL
    return Check(f"{label} evidence", level, detail, "; ".join(fixes) or None)


def _ids(ids: Sequence[str]) -> str:
    shown = ", ".join(ids[:_LISTED_IDS])
    return shown if len(ids) <= _LISTED_IDS else f"{shown} and {len(ids) - _LISTED_IDS} more"
