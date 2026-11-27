"""The budget checks as the runner meets them: the baseline of those not built, the levels."""

from __future__ import annotations

from collections.abc import Callable, Mapping

import pytest
from budget_docs import (
    MakeSubject,
    a_to_b_to_a,
    beats_numbered,
    beats_of,
    lines_made,
    lip_sync,
    of_rule,
    shots_made,
    shots_planned,
)
from check_docs import not_built_in
from dramakit.check_budget import EVALUATORS
from dramakit.check_run import Checker, CheckInputs, CheckRun
from dramakit.findings import Severity
from dramakit.rules import RuleRegistry
from package_docs import music_video, song_of

Checked = Callable[..., CheckRun]

# A name leaves this set in the commit that ships its check; an empty set means the group is done.
NOT_BUILT: frozenset[str] = frozenset()


class TestTheBaseline:
    def test_the_checks_the_rules_name_and_the_code_lacks_are_those_listed_here(
        self, shipped_registry: RuleRegistry
    ) -> None:
        assert not_built_in(shipped_registry, "budget") == NOT_BUILT


TWO_BEATS = ["he coils the rope", "he turns to the boat"]
LONG_VOICE = {"narration": lines_made(lip_sync("s02", 6.4))}
SHORT_VOICE = {"narration": lines_made(lip_sync("s02", 1.2))}
SPLIT_ARC = shots_made(
    {"planned_s": 6, "characters": ["fisherman"]},
    {"planned_s": 8, "transition": "continuous", "characters": ["fisherman"]},
)
LATE_HOOK = beats_of(("development", 0, 4), ("hook", 4, 8), ("ending", 8, 16))
LATE_CATALYST = beats_of(("hook", 0, 5), ("catalyst", 5, 9), ("ending", 9, 16))
SONG_OFF_THE_BEATS = music_video(
    song_of(16, [{"name": "intro", "start_s": 0}, {"name": "verse", "start_s": 5}])
)

# The rule, the level its tier gives, where it points and an edit to the example that breaks it.
FAULTS = [
    ("SCR-005", Severity.ERROR, "script.beats[1].anchor", {"script.beats[1].anchor": "no such"}),
    ("TIM-002", Severity.ERROR, "script.beats[1].start_s", {"script.beats[1].start_s": 9}),
    ("TIM-003", Severity.WARNING, "script.beats", {"script.beats": beats_numbered(4)}),
    ("TIM-004", Severity.WARNING, "brief.runtime_s", {"brief.runtime_s": 8}),
    ("SCR-015", Severity.WARNING, "scenes", {"scenes": a_to_b_to_a(2)}),
    ("SCR-011", Severity.WARNING, "script.beats[1].start_s", {"script.beats": LATE_HOOK}),
    ("SCR-012", Severity.WARNING, "script.beats[1].start_s", {"script.beats": LATE_CATALYST}),
    ("SCR-014", Severity.WARNING, "script.beats[1].start_s", {"script.beats": LATE_CATALYST}),
    ("TIM-001", Severity.ERROR, "scenes[0].duration_s", {"shots[1].planned_s": 5}),
    ("TIM-005", Severity.WARNING, "scenes[0]", {"shots": shots_planned(30, 31)}),
    ("SHT-001", Severity.ERROR, "shots[1].planned_s", {"shots[1].planned_s": 31}),
    ("SHT-002", Severity.WARNING, "shots[1].causal_beats", {"shots[1].causal_beats": TWO_BEATS}),
    ("SHT-003", Severity.WARNING, "shots[1].transition", {"shots": SPLIT_ARC}),
    ("TIM-006", Severity.WARNING, "shots[1].planned_s", LONG_VOICE),
    ("TIM-016", Severity.ERROR, "narration[0].est_duration_s", SHORT_VOICE),
    ("TIM-009", Severity.WARNING, "script.words", {"brief.runtime_s": 60}),
    ("TIM-017", Severity.WARNING, "brief.song.sections[1].start_s", SONG_OFF_THE_BEATS),
]


@pytest.fixture
def checked(make_subject: MakeSubject, shipped_registry: RuleRegistry) -> Checked:
    """The budget group run over the example package with the shipped rules."""

    def run(edits: Mapping[str, object] | None = None, *, base: str = "harbour") -> CheckRun:
        subject = make_subject(edits, base=base)
        checker = Checker(shipped_registry, subject.catalog, EVALUATORS)
        return checker.run(subject.package, CheckInputs(script=subject.script, groups={"budget"}))

    return run


class TestTheBuiltChecksAsTheRunnerMeetsThem:
    @pytest.mark.parametrize(
        ("rule", "severity", "path", "edits"), FAULTS, ids=[fault[0] for fault in FAULTS]
    )
    def test_a_fault_is_a_finding_of_its_rule_at_the_level_of_its_tier(
        self,
        checked: Checked,
        rule: str,
        severity: Severity,
        path: str,
        edits: Mapping[str, object],
    ) -> None:
        found = of_rule(checked(edits), rule)

        assert [(finding.severity, finding.path) for finding in found] == [(severity, path)]

    # The harbour script, 81 words in 16 s, runs denser than the screenplay band; the contract
    # keeps its example as it is, so the finding stands.
    @pytest.mark.parametrize(("base", "standing"), [("harbour", ["TIM-009"]), ("kitchen", [])])
    def test_the_examples_carry_only_the_findings_listed_here_before_any_edit(
        self, checked: Checked, base: str, standing: list[str]
    ) -> None:
        assert [finding.rule for finding in checked(base=base).findings] == standing


H3 = {"brief.generator_profile": "h3-max@1"}
BOUND_TO_SEEDANCE = {"SHT-003", "TIM-006"}


class TestTheRunOnAnH3MaxPackage:
    def test_the_clip_window_is_the_one_of_the_profile_the_brief_names(
        self, checked: Checked
    ) -> None:
        # 16 s is a clip for Seedance 2.5 and too long for H3 Max; 3 s is the other way round.
        long = of_rule(checked({**H3, "shots[1].planned_s": 16}), "SHT-001")
        short = of_rule(checked({**H3, "shots[1].planned_s": 3}), "SHT-001")
        other = of_rule(checked({"shots[1].planned_s": 3}), "SHT-001")

        assert [finding.path for finding in long] == ["shots[1].planned_s"]
        assert short == []
        assert [finding.path for finding in other] == ["shots[1].planned_s"]

    @pytest.mark.parametrize(("beat_count", "paths"), [(1, []), (2, ["shots[1].causal_beats"])])
    def test_a_take_shorter_than_the_beat_price_holds_one_beat_and_no_more(
        self, checked: Checked, beat_count: int, paths: list[str]
    ) -> None:
        edits = {**H3, "shots[1].planned_s": 3, "shots[1].causal_beats": ["beat"] * beat_count}

        found = of_rule(checked(edits), "SHT-002")

        assert [finding.path for finding in found] == paths

    def test_the_limits_measured_on_seedance_are_left_out_and_said_so(
        self, checked: Checked
    ) -> None:
        reasons = {item.rule: item.reason for item in checked(H3).skipped}

        for rule in BOUND_TO_SEEDANCE:
            assert reasons[rule] == (
                "bound to the generator profile seedance-2.5; the brief uses h3-max"
            )

    def test_no_rule_is_left_out_for_its_generator_on_a_seedance_package(
        self, checked: Checked
    ) -> None:
        reasons = [item.reason for item in checked().skipped]

        assert [reason for reason in reasons if "generator profile" in reason] == []
