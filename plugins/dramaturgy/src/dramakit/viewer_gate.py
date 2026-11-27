"""The gate of a viewer round: grades and evidence become a verdict for each meaning of the key."""

from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dramakit.errors import DramaError
from dramakit.text import one_line
from dramakit.viewer_grade import (
    FOUND,
    Key,
    RoundReader,
    Transcript,
    ViewerAnswer,
    read_json_object,
)
from dramakit.viewer_key import content_words

LOG = logging.getLogger(__name__)

GRADES = ("correct", "partial", "wrong", "abstain")
CARRIED = "carried"
BY_DESIGN = "picture_only_by_design"
MISSED_BY_NARRATION = "missed_by_narration"
MISSED_EVERYWHERE = "missed_everywhere"
UNCERTAIN = "UNCERTAIN"
PASSING = (CARRIED, BY_DESIGN)
OUTCOME_ID = "O2"
STATED = "stated"
NOT_STATED = "not_stated"
NOT_GRADED = "not_graded"


@dataclass(frozen=True)
class GradeEntry:
    grade: str
    evidence_supports: bool
    covers: tuple[str, ...]
    states_outcome: bool | None = None


@dataclass(frozen=True)
class RunScore:
    run: int
    score: float
    memory: bool


@dataclass(frozen=True)
class ArmResult:
    runs: list[RunScore]
    verdict: str
    flip_rate: float

    @property
    def score(self) -> float:
        return sum(each.score for each in self.runs) / len(self.runs)


@dataclass
class ProbeResult:
    id: str
    kind: str
    question: str
    carried_by: str | None
    narration: ArmResult
    full: ArmResult
    guessable: bool | None
    verdict: str
    nearest_line: str | None = None
    memory: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class OpenCoverage:
    arm: str
    run: int
    id: str
    covers: tuple[str, ...]


@dataclass(frozen=True)
class OutcomeResult:
    arm: str
    stated_runs: int
    runs: int

    @property
    def verdict(self) -> str:
        if self.runs == 0:
            return NOT_GRADED
        if self.stated_runs * 2 == self.runs:
            return UNCERTAIN
        return STATED if self.stated_runs * 2 > self.runs else NOT_STATED


@dataclass
class GateReport:
    package_id: str
    probes: list[ProbeResult]
    open_coverage: list[OpenCoverage]
    open_graded: bool
    withdrawn: list[str]
    outcome: str | None = None
    outcomes: list[OutcomeResult] = field(default_factory=list)

    @property
    def narration_outcome(self) -> str | None:
        return next((each.verdict for each in self.outcomes if each.arm == "narration"), None)

    @property
    def passed(self) -> bool:
        return all(each.verdict in PASSING for each in self.probes) and (
            self.narration_outcome in (None, STATED, NOT_GRADED)
        )

    def count(self, verdict: str) -> int:
        return sum(1 for each in self.probes if each.verdict == verdict)

    @property
    def summary(self) -> str:
        parts = [f"narration carries {self.count(CARRIED)} of {len(self.probes)} meanings"]
        extras = [
            (self.count(BY_DESIGN), "picture only by design"),
            (
                self.count(MISSED_BY_NARRATION) + (self.narration_outcome == NOT_STATED),
                "missed by the narration",
            ),
            (self.count(MISSED_EVERYWHERE), "missed everywhere"),
            (sum(1 for each in self.probes if each.guessable), "guessable"),
            (self.count(UNCERTAIN) + (self.narration_outcome == UNCERTAIN), "uncertain"),
        ]
        return "; ".join(parts + [f"{number} {text}" for number, text in extras if number])


def read_grades(path: Path) -> dict[tuple[str, str, int], GradeEntry]:
    entries = read_json_object(path).get("grades")
    if not isinstance(entries, list):
        raise DramaError(f"{path}: expected a grades list")
    grades: dict[tuple[str, str, int], GradeEntry] = {}
    for each in entries:
        slot = (each.get("id"), each.get("arm"), each.get("run"))
        is_open = str(slot[0]).startswith("O")
        if not is_open and each.get("grade") not in GRADES:
            raise DramaError(f"{path}: grade of {slot} must be one of {', '.join(GRADES)}")
        if slot in grades:
            raise DramaError(f"{path}: two grades for {slot[0]} of {slot[1]} run {slot[2]}")
        covers = tuple(each.get("covers") or ())
        states = each.get("states_outcome")
        if states is not None and not isinstance(states, bool):
            raise DramaError(f"{path}: states_outcome of {slot} must be true or false")
        grades[slot] = GradeEntry(
            str(each.get("grade", "")), bool(each.get("evidence_supports", is_open)), covers, states
        )
    return grades


def run_gate(key: Key, folder: Path, grades_path: Path) -> GateReport:
    answers = RoundReader(folder, key).answers()
    grades = read_grades(grades_path)
    _require_cover(answers, grades, grades_path)
    _require_outcome(key, answers, grades, grades_path)
    probe_answers = [each for each in answers if each.part == "probes"]
    if not any(each.arm == "narration" for each in probe_answers):
        raise DramaError(f"{folder}: no narration probe answers to gate")
    if not any(each.arm == "full" for each in probe_answers):
        raise DramaError(f"{folder}: no full-arm probe answers to gate")
    control = {(each.id, each.run) for each in probe_answers if each.arm == "control"}
    guessed = {
        each.id
        for each in probe_answers
        if each.arm == "control" and grades[each.slot].grade == "correct"
    }
    results = []
    for probe in key.probes.values():
        arms = {
            arm: _arm_result(
                [each for each in probe_answers if each.id == probe.id and each.arm == arm], grades
            )
            for arm in ("narration", "full")
        }
        result = ProbeResult(
            probe.id,
            probe.kind,
            probe.question,
            probe.carried_by,
            arms["narration"],
            arms["full"],
            probe.id in guessed if control else None,
            _verdict(arms["narration"], arms["full"], probe.carried_by),
        )
        result.memory = _memory(probe_answers, probe.id, grades)
        if result.verdict in (MISSED_BY_NARRATION, MISSED_EVERYWHERE, UNCERTAIN):
            result.nearest_line = _nearest_line(folder, probe.answer)
        results.append(result)
    report = GateReport(
        key.package_id,
        results,
        _coverage(answers, grades, key),
        False,
        [
            f"{a.id} / {a.arm} / run {a.run}: {a.evidence.detail}"
            for a in answers
            if a.evidence.status == "not_found"
        ],
        key.outcome,
        _outcomes(answers, grades) if key.outcome is not None else [],
    )
    report.open_graded = bool(report.open_coverage)
    LOG.info("gate: %s", report.summary)
    return report


def _require_cover(
    answers: list[ViewerAnswer], grades: dict[tuple[str, str, int], GradeEntry], path: Path
) -> None:
    needed = {each.slot for each in answers if each.part == "probes"}
    missing = sorted(needed - grades.keys())
    if missing:
        shown = ", ".join(f"{i}/{a}/run {r}" for i, a, r in missing[:5])
        raise DramaError(f"{path}: no grade for {len(missing)} answers, first: {shown}")
    unknown = sorted(grades.keys() - {each.slot for each in answers}, key=str)
    if unknown:
        raise DramaError(f"{path}: grades for answers that do not exist: {unknown[:5]}")


def _require_outcome(
    key: Key,
    answers: list[ViewerAnswer],
    grades: dict[tuple[str, str, int], GradeEntry],
    path: Path,
) -> None:
    if key.outcome is None:
        return
    for each in answers:
        if each.id != OUTCOME_ID or each.arm == "control":
            continue
        entry = grades.get(each.slot)
        if entry is None or entry.states_outcome is None:
            raise DramaError(
                f"{path}: the key has an outcome, so {each.id} of {each.arm} run {each.run} "
                "needs states_outcome true or false"
            )


def _outcomes(
    answers: list[ViewerAnswer], grades: dict[tuple[str, str, int], GradeEntry]
) -> list[OutcomeResult]:
    results = []
    for arm in ("narration", "full"):
        runs = [each for each in answers if each.id == OUTCOME_ID and each.arm == arm]
        stated = sum(1 for each in runs if _states_outcome(each, grades[each.slot]))
        results.append(OutcomeResult(arm, stated, len(runs)))
    return results


def _states_outcome(answer: ViewerAnswer, entry: GradeEntry) -> bool:
    return (
        bool(entry.states_outcome) and answer.evidence.status == FOUND and entry.evidence_supports
    )


def _score(answer: ViewerAnswer, entry: GradeEntry) -> tuple[float, bool]:
    """Credit of one answer and whether a right answer lacks supported evidence (memory)."""
    if entry.grade not in ("correct", "partial"):
        return 0.0, False
    if answer.evidence.status == FOUND and entry.evidence_supports:
        return (1.0 if entry.grade == "correct" else 0.5), False
    return 0.0, True


def _arm_result(
    answers: list[ViewerAnswer], grades: dict[tuple[str, str, int], GradeEntry]
) -> ArmResult:
    runs = [RunScore(a.run, *_score(a, grades[a.slot])) for a in answers]
    if not runs:
        return ArmResult([RunScore(0, 0.0, False)], "none", 0.0)
    mean = sum(each.score for each in runs) / len(runs)
    verdict = "credit" if mean > 0.5 else "none" if mean < 0.5 else "uncertain"
    full = sum(1 for each in runs if each.score == 1.0)
    zero = sum(1 for each in runs if each.score == 0.0)
    # An even split has no majority, so the more common vote is the one the others flip from.
    reference = 1.0 if verdict == "credit" or (verdict == "uncertain" and full >= zero) else 0.0
    flips = sum(1 for each in runs if each.score != reference)
    return ArmResult(runs, verdict, flips / len(runs))


def _verdict(narration: ArmResult, full: ArmResult, carried_by: str | None) -> str:
    if narration.verdict == "uncertain":
        return UNCERTAIN
    if narration.verdict == "credit":
        return CARRIED
    if carried_by == "visual":
        return BY_DESIGN
    return MISSED_BY_NARRATION if full.score >= 0.5 else MISSED_EVERYWHERE


def _memory(
    answers: list[ViewerAnswer], probe_id: str, grades: dict[tuple[str, str, int], GradeEntry]
) -> list[str]:
    return [
        f"{each.arm} run {each.run}"
        for each in answers
        if each.id == probe_id and each.arm != "control" and _score(each, grades[each.slot])[1]
    ]


def _coverage(
    answers: list[ViewerAnswer], grades: dict[tuple[str, str, int], GradeEntry], key: Key
) -> list[OpenCoverage]:
    found: list[OpenCoverage] = []
    for each in answers:
        entry = grades.get(each.slot)
        if each.part != "open" or entry is None:
            continue
        unknown = [pid for pid in entry.covers if pid not in key.probes]
        if unknown:
            raise DramaError(f"open answer {each.id} of {each.arm} run {each.run} covers {unknown}")
        usable = each.evidence.status == FOUND and entry.evidence_supports and each.arm != "control"
        found.append(OpenCoverage(each.arm, each.run, each.id, entry.covers if usable else ()))
    return found


def _nearest_line(folder: Path, key_answer: str) -> str:
    """The narration line sharing the most content words with the key answer."""
    wanted = content_words(key_answer)
    best: tuple[int, float, str] | None = None
    for at, text in Transcript(folder / "narration" / "transcript.txt").lines:
        overlap = len(wanted & content_words(text))
        if best is None or overlap > best[0]:
            best = (overlap, at, text)
    if best is None or best[0] == 0:
        return "no transcript line shares a word with the key answer"
    minutes, seconds = divmod(best[1], 60)
    return f"[{int(minutes):02d}:{seconds:04.1f}] {best[2]} ({best[0]} shared words)"


def report_json(report: GateReport) -> dict[str, Any]:
    return {
        "package_id": report.package_id,
        "passed": report.passed,
        "summary": report.summary,
        "probes": [
            {
                "id": p.id,
                "kind": p.kind,
                "question": p.question,
                "carried_by": p.carried_by,
                "narration": _arm_json(p.narration),
                "full": _arm_json(p.full),
                "guessable": p.guessable,
                "memory": p.memory,
                "verdict": p.verdict,
                "nearest_line": p.nearest_line,
            }
            for p in report.probes
        ],
        "open_recall": {
            "graded": report.open_graded,
            "answers": [
                {"arm": c.arm, "run": c.run, "id": c.id, "covers": list(c.covers)}
                for c in report.open_coverage
            ],
            "covered_by_arm": _covered_by_arm(report),
        },
        "outcome": {
            "brief": report.outcome,
            "arms": {
                each.arm: {
                    "verdict": each.verdict,
                    "stated_runs": each.stated_runs,
                    "runs": each.runs,
                }
                for each in report.outcomes
            },
        },
        "withdrawn_evidence": report.withdrawn,
    }


def _arm_json(result: ArmResult) -> dict[str, Any]:
    return {
        "verdict": result.verdict,
        "credit": result.score * len(result.runs),
        "runs": len(result.runs),
        "flip_rate": round(result.flip_rate, 3),
    }


def _covered_by_arm(report: GateReport) -> dict[str, list[str]]:
    # A run covers what any of its O answers cover; the arm covers what most of its runs cover,
    # the same majority the outcome line takes.
    per_run: dict[str, dict[int, set[str]]] = {}
    for each in report.open_coverage:
        per_run.setdefault(each.arm, {}).setdefault(each.run, set()).update(each.covers)
    covered = {}
    for arm, runs in per_run.items():
        votes = Counter(pid for ids in runs.values() for pid in ids)
        covered[arm] = sorted(pid for pid, number in votes.items() if number * 2 > len(runs))
    return covered


def report_markdown(report: GateReport) -> str:
    lines = [f"# Viewer report: {report.package_id}", "", report.summary, ""]
    lines.append(f"Result: {'pass' if report.passed else 'fail'}")
    for each in report.probes:
        narration, full = each.narration, each.full
        lines += [
            "",
            f"## {each.id} ({each.kind}): {each.verdict}",
            f"- question: {one_line(each.question)}",
            f"- carried by: {each.carried_by or 'not set'}",
            f"- narration: {_credit(narration)}, flip rate {narration.flip_rate:.2f}",
            f"- full: {_credit(full)}",
        ]
        if each.guessable is not None:
            control = "guessable, answered without the film" if each.guessable else "not guessable"
            lines.append(f"- control: {control}")
        if each.memory:
            lines.append(f"- memory (right, evidence not supporting): {', '.join(each.memory)}")
        if each.nearest_line:
            lines.append(f"- nearest narration line: {each.nearest_line}")
    lines += ["", "## Open recall"]
    if not report.open_graded:
        lines.append("Not graded: the grades hold no open entries.")
    for arm, ids in _covered_by_arm(report).items():
        lines.append(f"- {arm}: covers {len(ids)} probes ({', '.join(ids) or 'none'})")
    lines += ["", "## Outcome"]
    if report.outcome is None:
        lines.append("The brief names no outcome, so none is graded.")
    for result in report.outcomes:
        lines.append(
            f"- {result.arm}: {result.verdict.replace('_', ' ')}, "
            f"stated in {result.stated_runs} of {result.runs} open runs"
        )
    if report.withdrawn:
        lines += ["", "## Withdrawn evidence", *[f"- {each}" for each in report.withdrawn]]
    return "\n".join(lines) + "\n"


def _credit(result: ArmResult) -> str:
    credit = result.score * len(result.runs)
    return f"{credit:g} of {len(result.runs)} runs credited ({result.verdict})"
