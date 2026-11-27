"""Which passes of the review run for a package, and which rules each one judges."""

from __future__ import annotations

import logging
from collections.abc import Collection, Mapping
from dataclasses import dataclass

from dramakit.list_words import and_list
from dramakit.review_data import ReviewData
from dramakit.rules import REVIEWER, Mode, Rule, RuleQuery, RuleRegistry
from dramakit.stages import STAGES, member_at
from dramakit.text import counted
from dramakit.validate import is_number

LOG = logging.getLogger(__name__)

# drama-audio asks the cost question; the review only reads the status it records.
AUDITION_LINE = (
    "audition: dialogue scenes, paid; drama-audio asks the cost question once and records "
    "Audition: <not run | planned | done>, which this review only reads"
)
# Why a stage round leaves the rules of the cut pass to a later round.
NO_CUT = "no bound cut"
CUT_LINE = "round: the bound cut, read by the cut pass alone"


@dataclass(frozen=True)
class ReviewPass:
    """One judge run: the pass and the rules it reads, in registry order."""

    name: str
    rules: tuple[str, ...]


@dataclass(frozen=True)
class IdleRule:
    """A rule whose parts the package holds empty, so its row is not_applicable with no judge."""

    rule: str
    evaluator: str
    reason: str

    def text(self) -> str:
        return (
            f"idle {self.rule} ({self.evaluator}): {self.reason}, so not_applicable with no judge"
        )


@dataclass(frozen=True)
class ReviewPlan:
    """The class of the piece, its runtime, the passes that run for it and the rules that idle."""

    class_s: int
    runtime_s: float
    passes: tuple[ReviewPass, ...]
    audition: bool
    idle: tuple[IdleRule, ...] = ()
    # True for a round on a bound cut, which runs the cut pass and nothing else.
    cut: bool = False

    @property
    def all_rules(self) -> tuple[str, ...]:
        """Every rule of the plan, idle ones too: `review record` clears what each one held.
        A rule left to the cut round is not on it, so a round on the package keeps what it found."""
        judged = tuple(rule for each in self.passes for rule in each.rules)
        return judged + tuple(each.rule for each in self.idle if each.reason != NO_CUT)

    @property
    def judge_runs(self) -> int:
        return len(self.passes)

    def text(self) -> str:
        lines = [f"class {self.class_s} s (brief.runtime_s {self.runtime_s:g})"]
        if self.cut:
            lines.append(CUT_LINE)
        for each in self.passes:
            lines.append(
                f"pass {each.name}: {counted(len(each.rules), 'rule')}: {','.join(each.rules)}"
            )
        lines.extend(each.text() for each in self.idle)
        lines.append(f"all rules: {','.join(self.all_rules)}")
        lines.append(f"judge runs: {self.judge_runs}")
        if self.audition:
            lines.append(AUDITION_LINE)
        return "\n".join(lines) + "\n"

    def as_dict(self) -> dict[str, object]:
        return {
            "class_s": self.class_s,
            "runtime_s": int(self.runtime_s) if self.runtime_s.is_integer() else self.runtime_s,
            "passes": [{"name": each.name, "rules": list(each.rules)} for each in self.passes],
            "idle": [
                {"rule": each.rule, "pass": each.evaluator, "reason": each.reason}
                for each in self.idle
            ],
            "all_rules": list(self.all_rules),
            "judge_runs": self.judge_runs,
            "audition": self.audition,
            "cut": self.cut,
        }


@dataclass(frozen=True)
class BriefScope:
    """The facts of the brief that decide how deep the review goes and which rules it reads."""

    runtime_s: float
    family: str
    mode: Mode
    # True when the brief names a series, so the piece is an episode its canon is read against.
    series: bool = False


def brief_scope(document: Mapping[str, object]) -> BriefScope:
    """Reads the runtime, the family and the mode from the brief of a package file; the package
    may be one that stops at an early stage, so nothing else of it is asked for.
    """
    brief = document.get("brief")
    if not isinstance(brief, Mapping):
        raise ValueError(
            "the package has no brief, so the review cannot tell how long the piece is"
        )
    runtime = brief.get("runtime_s")
    if not is_number(runtime) or runtime <= 0:
        raise ValueError("brief.runtime_s must be a positive number of seconds")
    family = brief.get("family")
    if not isinstance(family, str) or not family.strip():
        raise ValueError("brief.family must name the content family of the piece")
    modes = {each.value: each for each in Mode}
    mode = brief.get("mode")
    if not isinstance(mode, str) or mode not in modes:
        raise ValueError(f"brief.mode must be one of {', '.join(modes)}; got {mode!r}")
    series = brief.get("series")
    if series is not None and not isinstance(series, Mapping):
        raise ValueError(f"brief.series must be an object naming the series; got {series!r}")
    return BriefScope(float(runtime), family, modes[mode], series is not None)


def empty_parts(document: Mapping[str, object]) -> frozenset[str]:
    """The parts of the package that are written and hold nothing: an empty list."""
    return frozenset(
        part.path
        for stage in STAGES
        for part in stage.parts
        if member_at(document, part.path) == []
    )


def plan_review(
    registry: RuleRegistry,
    review: ReviewData,
    scope: BriefScope,
    skill: str | None = None,
    empty: Collection[str] = frozenset(),
    *,
    cut: bool = False,
) -> ReviewPlan:
    """The passes for a piece of this length. A rule goes to the pass its evaluator names, and to
    the fallback pass where that one does not run at this length or the rule names none. A rule
    whose parts are all in `empty` idles, and a pass left with no rule makes no judge run.
    With `cut` the round reads a bound cut and runs the cut pass alone, at any length; without,
    the rules of the cut pass idle, since no stage of the package holds a cut.
    Any other round of an episode adds the canon pass; a piece that is no episode never reads it.
    """
    if cut and review.cut is None:
        raise ValueError("the review data names no cut pass, so a bound cut has no judge")
    level = review.runtime_class(scope.runtime_s)
    canon = review.canon if scope.series and not cut else None
    if cut and review.cut is not None:
        running: tuple[str, ...] = (review.cut,)
    else:
        running = review.passes_at(level) + ((canon,) if canon is not None else ())
    buckets: dict[str, list[str]] = {name: [] for name in running}
    idle: list[IdleRule] = []
    query = RuleQuery(family=scope.family, mode=scope.mode, skill=skill, series=scope.series)
    for rule in registry.select(query):
        if rule.check != REVIEWER:
            continue
        on_cut = review.cut is not None and rule.evaluator == review.cut
        if on_cut != cut:
            if on_cut:
                idle.append(IdleRule(rule.id, rule.evaluator or review.fallback, NO_CUT))
            continue
        if review.canon is not None and rule.evaluator == review.canon and canon is None:
            continue
        name = rule.evaluator or review.fallback
        if name not in buckets:
            LOG.debug(
                "%s falls to the %s pass: %s does not run at %d s",
                rule.id,
                review.fallback,
                name,
                level.seconds,
            )
            name = review.fallback
        reason = _idle_reason(rule, empty)
        if reason is None:
            buckets[name].append(rule.id)
        else:
            idle.append(IdleRule(rule.id, name, reason))
    passes = tuple(ReviewPass(name, tuple(ids)) for name, ids in buckets.items() if ids)
    LOG.info(
        "%d judge runs for %g s, class %d s%s; %d rules idle",
        len(passes),
        scope.runtime_s,
        level.seconds,
        ", on the bound cut" if cut else "",
        len(idle),
    )
    audition = level.audition and not cut
    return ReviewPlan(level.seconds, scope.runtime_s, passes, audition, tuple(idle), cut)


def _idle_reason(rule: Rule, empty: Collection[str]) -> str | None:
    parts = rule.idle_when_empty
    if not parts or not all(part in empty for part in parts):
        return None
    return f"{and_list(parts)} {'is' if len(parts) == 1 else 'are'} []"
