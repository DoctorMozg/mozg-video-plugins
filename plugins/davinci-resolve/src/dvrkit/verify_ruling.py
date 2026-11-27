"""What every check is built from: a collector of findings and the comparisons the rules share."""

from __future__ import annotations

import logging
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, TypeVar

from dvrkit.platform_specs import PlatformPreset
from dvrkit.probe import MediaFacts, VideoFacts
from dvrkit.spec_fields import Range
from dvrkit.verify_model import (
    CheckResult,
    Finding,
    Level,
    MeasureError,
    Measures,
    Value,
    show,
)

LOG = logging.getLogger(__name__)

_T = TypeVar("_T")

# Any: a rule's formatter is show() for text and numbers alike, or a number-only writer.
Formatter = Callable[[Any], str]


@dataclass(frozen=True)
class Rule:
    """What names one rule: the code of its findings, its words in a message, its preset field."""

    code: str
    label: str
    field_name: str = ""
    unit: str = ""
    fmt: Formatter = show

    def variant(self, suffix: str) -> Rule:
        """The same rule under the code of a finding of another kind: `_unknown`, `_silent`."""
        return replace(self, code=f"{self.code}_{suffix}")


@dataclass(frozen=True)
class Slack:
    """How far outside a range a measurement may land and still count: a number or a fraction."""

    amount: float = 0.0
    relative: bool = False


NO_SLACK = Slack()


def range_text(allowed: Range, unit: str = "", fmt: Formatter = show) -> str:
    """A range in words: "30 to 60", "10 to under 30", "up to 180", "exactly 30"."""
    low, high = allowed.low, allowed.high
    if low is None:
        if high is None:
            return "any"
        return f"{'under' if allowed.high_open else 'up to'} {fmt(high)}{unit}"
    if high is None:
        return f"{'over' if allowed.low_open else 'at least'} {fmt(low)}{unit}"
    if low == high:
        return f"exactly {fmt(low)}{unit}"
    start = f"over {fmt(low)}" if allowed.low_open else fmt(low)
    end = f"under {fmt(high)}" if allowed.high_open else fmt(high)
    return f"{start} to {end}{unit}"


def widened(allowed: Range, slack: Slack) -> Range:
    """The range with its closed bounds moved outward by the slack; an open bound stays put."""
    low, high = allowed.low, allowed.high
    if low is not None and not allowed.low_open:
        low -= abs(low) * slack.amount if slack.relative else slack.amount
    if high is not None and not allowed.high_open:
        high += abs(high) * slack.amount if slack.relative else slack.amount
    return Range(low, high, allowed.low_open, allowed.high_open)


def bytes_text(count: float) -> str:
    """A size in bytes the way platform pages write it: decimal units, 12.5 MB."""
    for unit, scale in (("GB", 1e9), ("MB", 1e6), ("KB", 1e3)):
        if count >= scale:
            return f"{show(round(count / scale, 3))} {unit}"
    return f"{show(count)} B"


def frame_rate_of(video: VideoFacts) -> float | None:
    """The rate the file plays at: the average, or the base rate when there is no average."""
    rate = video.avg_frame_rate or video.r_frame_rate
    return None if rate is None else rate.value


NO_VIDEO = Rule("no_video", "video")


@dataclass(frozen=True)
class Subject:
    """What a check looks at: one platform's preset, the gate's field lists and one file."""

    platform: str
    preset: PlatformPreset
    gate: Mapping[str, tuple[str, ...]]
    measures: Measures
    # The caller's loudness target, judged in place of the preset's.
    loudness_target: float | None = None


@dataclass
class Ruling:
    """The findings of one check, collected rule by rule; a failed measurement becomes a finding."""

    subject: Subject
    check_id: str
    findings: list[Finding] = field(default_factory=list)

    @property
    def preset(self) -> PlatformPreset:
        return self.subject.preset

    @property
    def measures(self) -> Measures:
        return self.subject.measures

    def add(
        self,
        level: Level,
        rule: Rule,
        message: str,
        measured: Value = None,
        wanted: Value = None,
    ) -> None:
        """A finding; the ids of the pages behind the rule's preset field go with it."""
        rows = self.preset.readings(rule.field_name) if rule.field_name else ()
        sources = tuple(dict.fromkeys(row.source_id for row in rows))
        self.findings.append(Finding(level, rule.code, message, measured, wanted, sources))

    def passed(
        self, rule: Rule, message: str, measured: Value = None, wanted: Value = None
    ) -> None:
        self.add(Level.PASS, rule, message, measured, wanted)

    def warned(
        self, rule: Rule, message: str, measured: Value = None, wanted: Value = None
    ) -> None:
        self.add(Level.WARN, rule, message, measured, wanted)

    def failed(
        self, rule: Rule, message: str, measured: Value = None, wanted: Value = None
    ) -> None:
        self.add(Level.FAIL, rule, message, measured, wanted)

    def measure(self, call: Callable[[], _T], what: str) -> _T | None:
        """The measurement, or None after a failing finding that carries the reason."""
        try:
            return call()
        except MeasureError as error:
            LOG.warning("%s: %s could not be measured: %s", self.check_id, what, error)
            self.failed(Rule(f"{what}_unmeasurable", what), str(error))
            return None

    def facts(self) -> MediaFacts | None:
        return self.measure(self.measures.facts, "facts")

    def picture(self) -> VideoFacts | None:
        """The video stream, or None after a finding that says why there is none."""
        facts = self.facts()
        if facts is None:
            return None
        if facts.video is None:
            self.failed(NO_VIDEO, "no video stream")
        return facts.video

    def result(self, not_stated: Sequence[str] = ()) -> CheckResult:
        return CheckResult(self.check_id, tuple(self.findings), tuple(not_stated))

    def unknown(self, rule: Rule, wanted: str, level: Level = Level.WARN) -> None:
        """The rule is stated but the file does not say what it needs: not proven, so a warning."""
        message = f"{rule.label} is not reported, wanted {wanted}"
        self.add(level, rule.variant("unknown"), message, None, wanted)

    def compare(self, rule: Rule, holds: bool, measured: Value, wanted: str) -> None:
        """Pass or fail as "<label> <measured>", adding ", wanted <wanted>" to a failure."""
        shown = f"{rule.label} {rule.fmt(measured)}{rule.unit}"
        if holds:
            self.passed(rule, shown, measured, wanted)
        else:
            self.failed(rule, f"{shown}, wanted {wanted}", measured, wanted)

    def text_rule(
        self, rule: Rule, measured: str | None, wanted: str, missing: Level = Level.WARN
    ) -> None:
        """The measured text equals the stated one, ignoring case."""
        if measured is None:
            self.unknown(rule, wanted, missing)
        else:
            self.compare(rule, measured.lower() == wanted.lower(), measured, wanted)

    def one_of_rule(
        self, rule: Rule, measured: str | int | None, allowed: Sequence[str | int]
    ) -> None:
        """The measured value is one of the stated ones, ignoring case."""
        wanted = " or ".join(str(item) for item in allowed)
        if measured is None:
            self.unknown(rule, wanted)
        else:
            stated = {str(item).lower() for item in allowed}
            self.compare(rule, str(measured).lower() in stated, measured, wanted)

    def range_rule(
        self, rule: Rule, measured: float | None, allowed: Range, slack: Slack = NO_SLACK
    ) -> None:
        """The measured number lies in the stated range, give or take the slack at closed bounds."""
        wanted = range_text(allowed, rule.unit, rule.fmt)
        if measured is None or not math.isfinite(measured):
            self.unknown(rule, wanted)
            return
        self.compare(rule, widened(allowed, slack).contains(measured), measured, wanted)


def soften_warn_only(
    ruling: Ruling, rules: Callable[[Ruling], None], fields: Sequence[str]
) -> None:
    """A failure that only warn-only rows ask for becomes a warning; the rules run again without
    those rows to find out which failures that is."""
    warn_ids = ruling.preset.warn_only_sources(fields)
    doubtful = [
        index
        for index, finding in enumerate(ruling.findings)
        if finding.level is Level.FAIL and set(warn_ids) & set(finding.sources)
    ]
    if not doubtful:
        return
    trusted = ruling.preset.without_warn_only()
    again = Ruling(replace(ruling.subject, preset=trusted), ruling.check_id)
    rules(again)
    stands = {finding.code for finding in again.findings if finding.level is Level.FAIL}
    for index in doubtful:
        finding = ruling.findings[index]
        if finding.code in stands:
            continue
        shared = ", ".join(source for source in warn_ids if source in finding.sources)
        LOG.info("%s: %s fails only on warn-only rows (%s)", ruling.check_id, finding.code, shared)
        message = f"{finding.message}; only warn-only rows ({shared}) ask for it"
        ruling.findings[index] = replace(finding, level=Level.WARN, message=message)
