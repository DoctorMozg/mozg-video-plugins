"""The `health` command: whether the shipped data loads and how old the facts behind it are."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from datetime import date, timedelta

import pytest
from dramakit.cli import EXIT_FAILED, EXIT_OK
from dramakit.errors import DataFileError, DramaError
from dramakit.evidence import Evidence
from dramakit.gates import GatePlan, Question
from dramakit.health import run
from dramakit.rates import Rate, RatePack, Unit
from dramakit.rates_loader import RatePackSource
from dramakit.review_data import ReviewData
from dramakit.rules import Rule, RuleRegistry, Tier
from dramakit.rules_loader import RegistrySource
from dramakit.sources import Sources
from fixtures_review import MakeClass, MakeReview
from fixtures_review import make_class as make_class  # the fixture
from fixtures_review import make_review as make_review  # the fixture
from fixtures_review import make_rubric as make_rubric  # the fixture
from gates_docs import gate, row
from health_docs import block

Run = Callable[..., tuple[int, str, str]]
MakeEvidence = Callable[..., Evidence]
MakeRule = Callable[..., Rule]
MakeRegistry = Callable[..., RuleRegistry]
MakeRate = Callable[..., Rate]
MakePack = Callable[..., RatePack]
MakeSources = Callable[..., Sources]

RULES_LINE = "[ok  ] rules file: 2 rules, 2 skills, 2 families, 1 scripted checks"
SCRIPT_LINE = "[ok  ] script checks: 1 scripted check, all built"
RATES_LINE = "[ok  ] rates file: 2 rates, 2 groups, language en"
NOT_READ_LINES = [
    "[warn] families file: not read: it takes numbers from the rates file, which did not load",
    "       fix: fix the rates file first",
    "[warn] profiles file: not read: it takes numbers from the rates file, which did not load",
    "       fix: fix the rates file first",
]
FAMILIES_LINES = [
    "[ok  ] families file: 2 families, 2 templates, 15 facts",
    "[ok  ] families evidence: 15 entries: 15 fresh, 0 stale, 0 UNTESTED, 0 future",
]
PROFILES_LINES = [
    "[ok  ] profiles file: 1 generator profile, 1 voice profile, 1 image profile, 1 music profile, "
    "0 sound profiles",
    "[ok  ] profiles evidence: 43 entries: 43 fresh, 0 stale, 0 UNTESTED, 0 future",
]
NAMES_LINES = [
    "[ok  ] names file: 2 name lists, language en",
    "[ok  ] names evidence: 2 entries: 2 fresh, 0 stale, 0 UNTESTED, 0 future",
]
REVIEW_LINES = [
    "[ok  ] review file: 3 runtime classes, 4 passes",
    "[ok  ] review evidence: 7 entries: 7 fresh, 0 stale, 0 UNTESTED, 0 future",
]
GATES_LINES = [
    "[ok  ] gates file: 1 gate, 3 rows",
    "[ok  ] gates evidence: 1 entries: 1 fresh, 0 stale, 0 UNTESTED, 0 future",
]
DATA_LINES = [*FAMILIES_LINES, *PROFILES_LINES, *NAMES_LINES, *REVIEW_LINES, *GATES_LINES]
REFERENCES_LINE = (
    "[ok  ] rule references: 0 references in the rules, all found; no evidence copied from a row"
)
FRESH_EVIDENCE = "2 entries: 1 fresh, 0 stale, 1 UNTESTED, 0 future"
FIX_STALE = "look the sources up again and update verified_on in "
FIX_FUTURE = "a check dated after today is a typo or a wrong clock, so correct verified_on in "
FIRST_EIGHT = ", ".join(f"SCR-{number:03d}" for number in range(1, 9))
FIRST_EIGHT_RATES = ", ".join(f"tempo.v{number}" for number in range(1, 9))
FIRST_EIGHT_CHECKS = ", ".join(f"fountain.a{number}" for number in range(1, 9))
FIX_NOT_BUILT = (
    "a rule whose check is not built is not run, so read those rules by hand until it is"
)
FIX_UNNAMED = (
    "name each in the check field of a rule in data/rules.json, or remove it from the code"
)
FIX_REFERENCES = (
    "name the row in rests_on and drop the copied entry in data/rules.json, "
    "or add the row it names to its data file"
)


def show_hint(command: str) -> str:
    return f"; `{command} show ID` lists the sources"


def _asking(*gates: str) -> tuple[Question, ...]:
    return (Question(gates),)


def serve(registry: RuleRegistry) -> RegistrySource:
    return lambda: registry


def serve_pack(pack: RatePack) -> RatePackSource:
    return lambda: pack


@pytest.fixture
def ageless_pack(make_pack: MakePack, make_rate: MakeRate, make_evidence: MakeEvidence) -> RatePack:
    # Nothing in it was ever checked, so no day of the run changes what the pack reports.
    return make_pack(rates=(make_rate(evidence=(make_evidence(verified_on=None),)),))


class TestHealthy:
    def test_fresh_data_passes_and_counts_what_was_never_checked(self, run_dramakit: Run) -> None:
        assert run_dramakit("health") == (
            EXIT_OK,
            f"{RULES_LINE}\n"
            f"[ok  ] rules evidence: {FRESH_EVIDENCE}\n"
            f"{SCRIPT_LINE}\n"
            f"{RATES_LINE}\n"
            f"[ok  ] rates evidence: {FRESH_EVIDENCE}\n"
            + "".join(f"{line}\n" for line in DATA_LINES)
            + f"{REFERENCES_LINE}\n"
            "dramakit health: 16 ok, 0 warn, 0 fail\n",
            "",
        )

    def test_the_json_report_has_the_shape_a_skill_can_read(self, run_dramakit: Run) -> None:
        status, out, _ = run_dramakit("health", "--json")

        assert status == EXIT_OK
        assert json.loads(out) == {
            "title": "dramakit health",
            "ok": True,
            "checks": [
                {
                    "name": "rules file",
                    "level": "ok",
                    "detail": "2 rules, 2 skills, 2 families, 1 scripted checks",
                    "fix": None,
                },
                {"name": "rules evidence", "level": "ok", "detail": FRESH_EVIDENCE, "fix": None},
                {
                    "name": "script checks",
                    "level": "ok",
                    "detail": "1 scripted check, all built",
                    "fix": None,
                },
                {
                    "name": "rates file",
                    "level": "ok",
                    "detail": "2 rates, 2 groups, language en",
                    "fix": None,
                },
                {"name": "rates evidence", "level": "ok", "detail": FRESH_EVIDENCE, "fix": None},
                *(
                    {
                        "name": line[7:].partition(": ")[0],
                        "level": "ok",
                        "detail": line.partition(": ")[2],
                        "fix": None,
                    }
                    for line in DATA_LINES
                ),
                {
                    "name": "rule references",
                    "level": "ok",
                    "detail": "0 references in the rules, all found; no evidence copied from a row",
                    "fix": None,
                },
            ],
        }


class TestRulesCheck:
    def test_every_count_comes_from_its_own_part_of_the_registry(
        self,
        run_dramakit: Run,
        make_registry: MakeRegistry,
        make_rule: MakeRule,
    ) -> None:
        registry = make_registry(
            families=("narrative", "social", "ad", "explainer", "music-video"),
            skills=("drama-shots", "drama-story", "drama-audio"),
            rules=(
                make_rule(id="SCR-001", tier=Tier.CRAFT),
                make_rule(id="SCR-002", tier=Tier.CRAFT),
                make_rule(id="TIM-001", check="budget.scene_sum"),
                make_rule(id="TIM-002", check="budget.window"),
            ),
        )

        _, out, _ = run_dramakit("health", load=serve(registry))

        assert out.startswith(
            "[ok  ] rules file: 4 rules, 3 skills, 5 families, 2 scripted checks\n"
        )


class TestScriptChecks:
    def test_the_checks_of_the_rules_all_built_are_counted(
        self, run_dramakit: Run, make_registry: MakeRegistry, make_rule: MakeRule
    ) -> None:
        registry = make_registry(
            rules=(
                make_rule(id="SCR-001", check="fountain.parses"),
                make_rule(id="SCR-002", check="fountain.no_metadata"),
                make_rule(id="SCR-003", tier=Tier.CRAFT, check="fountain.camera_words"),
                make_rule(id="SCR-004", tier=Tier.CRAFT, check="reviewer"),
            )
        )

        _, out, _ = run_dramakit(
            "health", load=serve(registry), implemented=registry.scripted_checks()
        )

        assert "[ok  ] script checks: 3 scripted checks, all built\n" in out

    def test_a_check_not_built_is_a_warning_that_fails_only_in_strict_mode(
        self, run_dramakit: Run
    ) -> None:
        status, out, _ = run_dramakit("health", implemented=frozenset())
        strict_status, _, _ = run_dramakit("health", "--strict", implemented=frozenset())

        assert (status, strict_status) == (EXIT_OK, EXIT_FAILED)
        assert out.splitlines()[2:4] == [
            "[warn] script checks: 0 of 1 scripted checks are built; not built yet: budget 1",
            f"       fix: {FIX_NOT_BUILT}",
        ]

    def test_the_checks_not_built_are_counted_by_group_in_the_order_of_their_names(
        self, run_dramakit: Run, make_registry: MakeRegistry, make_rule: MakeRule
    ) -> None:
        registry = make_registry(
            rules=(
                make_rule(id="SCR-001", check="fountain.parses"),
                make_rule(id="SCR-002", check="speech.density"),
                make_rule(id="TIM-001", check="budget.scene_sum"),
                make_rule(id="TIM-002", check="budget.window"),
                make_rule(id="TIM-003", check="vocab.camera"),
            )
        )

        _, out, _ = run_dramakit(
            "health", load=serve(registry), implemented=frozenset({"fountain.parses"})
        )

        assert (
            "[warn] script checks: 1 of 5 scripted checks are built; "
            "not built yet: budget 2, speech 1, vocab 1\n"
        ) in out

    def test_a_check_no_rule_names_fails(self, run_dramakit: Run) -> None:
        implemented = frozenset({"budget.scene_sum", "fountain.extra"})

        status, out, _ = run_dramakit("health", implemented=implemented)

        assert status == EXIT_FAILED
        assert out.splitlines()[2:4] == [
            "[FAIL] script checks: the code has 1 check that no rule names: fountain.extra",
            f"       fix: {FIX_UNNAMED}",
        ]

    @pytest.mark.parametrize(
        ("count", "named"),
        [
            (2, "fountain.a1, fountain.a2"),
            (8, FIRST_EIGHT_CHECKS),
            (9, f"{FIRST_EIGHT_CHECKS} and 1 more"),
        ],
    )
    def test_a_long_list_of_checks_no_rule_names_is_cut_after_eight(
        self, run_dramakit: Run, count: int, named: str
    ) -> None:
        implemented = frozenset(
            {"budget.scene_sum"} | {f"fountain.a{n}" for n in range(1, count + 1)}
        )

        _, out, _ = run_dramakit("health", implemented=implemented)

        assert f"the code has {count} checks that no rule names: {named}\n" in out

    def test_an_unnamed_check_is_a_failure_though_other_checks_are_not_built(
        self, run_dramakit: Run
    ) -> None:
        status, out, _ = run_dramakit("health", implemented=frozenset({"fountain.extra"}))

        assert (status, "[FAIL] script checks: " in out, "[warn] script checks" in out) == (
            EXIT_FAILED,
            True,
            False,
        )

    def test_a_registry_that_does_not_load_has_no_script_checks_line(
        self, run_dramakit: Run, broken_load: RegistrySource
    ) -> None:
        _, out, _ = run_dramakit("health", load=broken_load)

        assert "script checks" not in out


class TestScriptChecksLog:
    def test_checks_that_no_rule_names_are_a_warning(
        self,
        make_sources: MakeSources,
        today: date,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        with caplog.at_level(logging.INFO, logger="dramakit.health"):
            run(make_sources(), today, {"fountain.b", "fountain.a"})

        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (logging.WARNING, "the code has checks that no rule names: fountain.a, fountain.b")
        ]

    def test_checks_not_built_are_noted_with_their_number_by_group(
        self,
        make_registry: MakeRegistry,
        make_rule: MakeRule,
        make_sources: MakeSources,
        today: date,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        registry = make_registry(
            rules=(
                make_rule(id="SCR-001", check="fountain.parses"),
                make_rule(id="TIM-001", check="budget.scene_sum"),
                make_rule(id="TIM-002", check="budget.window"),
            )
        )

        with caplog.at_level(logging.INFO, logger="dramakit.health"):
            run(make_sources(registry=serve(registry)), today, {"fountain.parses"})

        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (logging.INFO, "2 of 3 scripted checks are not built: budget 2")
        ]

    def test_a_run_with_everything_built_logs_nothing(
        self,
        small_registry: RuleRegistry,
        make_sources: MakeSources,
        today: date,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        with caplog.at_level(logging.INFO, logger="dramakit.health"):
            run(make_sources(), today, small_registry.scripted_checks())

        assert caplog.records == []


class TestRatesCheck:
    def test_every_count_comes_from_its_own_part_of_the_pack(
        self, run_dramakit: Run, make_pack: MakePack, make_rate: MakeRate
    ) -> None:
        pack = make_pack(
            rates=(
                make_rate(id="density.doctrine", unit=Unit.WORDS_PER_MINUTE),
                make_rate(id="script.shorts", unit=Unit.WORDS_PER_MINUTE),
                make_rate(id="tempo.eleven_v3"),
                make_rate(id="tempo.human_audiobook"),
            )
        )

        _, out, _ = run_dramakit("health", pack=serve_pack(pack))

        assert "[ok  ] rates file: 4 rates, 3 groups, language en\n" in out

    def test_the_language_is_the_one_of_the_pack(
        self, run_dramakit: Run, make_pack: MakePack
    ) -> None:
        _, out, _ = run_dramakit("health", pack=serve_pack(make_pack(language="ru")))

        assert "language ru\n" in out


class TestAge:
    def test_a_stale_fact_is_a_warning_that_fails_only_in_strict_mode(
        self, run_dramakit: Run, today: date
    ) -> None:
        later = today + timedelta(days=91)
        stale = "2 entries: 0 fresh, 1 stale, 1 UNTESTED, 0 future"

        status, out, _ = run_dramakit("health", today=later)
        strict_status, strict_out, _ = run_dramakit("health", "--strict", today=later)

        assert (status, strict_status, out) == (EXIT_OK, EXIT_FAILED, strict_out)
        assert block(out, "rules evidence") == [
            f"[warn] rules evidence: {stale}",
            f"       fix: {FIX_STALE}TIM-001{show_hint('rules')}",
        ]
        assert block(out, "rates evidence") == [
            f"[warn] rates evidence: {stale}",
            f"       fix: {FIX_STALE}density.doctrine{show_hint('rates')}",
        ]

    def test_the_last_fresh_day_is_still_fresh(self, run_dramakit: Run, today: date) -> None:
        status, out, _ = run_dramakit("health", "--strict", today=today + timedelta(days=90))

        assert (status, out.count(" 0 stale")) == (EXIT_OK, 7)

    def test_a_fact_dated_after_today_fails(self, run_dramakit: Run, today: date) -> None:
        future = "2 entries: 0 fresh, 0 stale, 1 UNTESTED, 1 future"

        status, out, _ = run_dramakit("health", today=today - timedelta(days=1))

        assert status == EXIT_FAILED
        assert block(out, "rules evidence") == [
            f"[FAIL] rules evidence: {future}",
            f"       fix: {FIX_FUTURE}TIM-001",
        ]
        assert block(out, "rates evidence") == [
            f"[FAIL] rates evidence: {future}",
            f"       fix: {FIX_FUTURE}density.doctrine",
        ]

    def test_stale_and_future_entries_are_both_reported_and_each_rule_is_named_once(
        self,
        run_dramakit: Run,
        make_registry: MakeRegistry,
        make_rule: MakeRule,
        make_evidence: MakeEvidence,
        ageless_pack: RatePack,
    ) -> None:
        old, newer = date(2026, 1, 1), date(2026, 11, 1)
        evidence = (
            make_evidence(verified_on=old),
            make_evidence(verified_on=old, source="second"),
            make_evidence(verified_on=newer, source="third"),
        )
        registry = make_registry(rules=(make_rule(evidence=evidence),))

        status, out, _ = run_dramakit("health", load=serve(registry), pack=serve_pack(ageless_pack))

        assert status == EXIT_FAILED
        assert out.splitlines()[1:3] == [
            "[FAIL] rules evidence: 3 entries: 0 fresh, 2 stale, 0 UNTESTED, 1 future",
            f"       fix: {FIX_FUTURE}TIM-001; {FIX_STALE}TIM-001{show_hint('rules')}",
        ]

    @pytest.mark.parametrize(
        ("count", "named"),
        [
            (1, "SCR-001"),
            (8, FIRST_EIGHT),
            (9, f"{FIRST_EIGHT} and 1 more"),
            (12, f"{FIRST_EIGHT} and 4 more"),
        ],
    )
    def test_a_long_list_of_stale_rules_is_cut_after_eight(
        self,
        run_dramakit: Run,
        make_registry: MakeRegistry,
        make_rule: MakeRule,
        make_evidence: MakeEvidence,
        count: int,
        named: str,
    ) -> None:
        rules = tuple(
            make_rule(
                id=f"SCR-{number:03d}",
                tier=Tier.CRAFT,
                evidence=(make_evidence(verified_on=date(2025, 1, 1)),),
            )
            for number in range(1, count + 1)
        )

        _, out, _ = run_dramakit("health", load=serve(make_registry(rules=rules)))

        assert f"update verified_on in {named}{show_hint('rules')}" in out

    def test_stale_rates_are_named_and_cut_like_stale_rules(
        self,
        run_dramakit: Run,
        make_pack: MakePack,
        make_rate: MakeRate,
        make_evidence: MakeEvidence,
    ) -> None:
        stale = (make_evidence(verified_on=date(2025, 1, 1)),)
        rates = tuple(make_rate(id=f"tempo.v{number}", evidence=stale) for number in range(1, 10))

        status, out, _ = run_dramakit("health", pack=serve_pack(make_pack(rates=rates)))

        assert status == EXIT_OK
        assert "[warn] rates evidence: 9 entries: 0 fresh, 9 stale, 0 UNTESTED, 0 future\n" in out
        assert f"{FIX_STALE}{FIRST_EIGHT_RATES} and 1 more{show_hint('rates')}" in out

    def test_a_stale_rate_does_not_taint_the_rules(
        self,
        run_dramakit: Run,
        make_pack: MakePack,
        make_rate: MakeRate,
        make_evidence: MakeEvidence,
    ) -> None:
        old = make_rate(evidence=(make_evidence(verified_on=date(2025, 1, 1)),))

        _, out, _ = run_dramakit("health", pack=serve_pack(make_pack(rates=(old,))))

        assert "[ok  ] rules evidence: " in out
        assert "[warn] rates evidence: " in out


class TestReferences:
    @pytest.fixture
    def resting(self, make_registry: MakeRegistry, make_rule: MakeRule) -> RuleRegistry:
        return make_registry(rules=(make_rule(evidence=(), rests_on=("rate:tempo.eleven_v3",)),))

    def test_the_references_of_the_rules_are_counted(
        self, run_dramakit: Run, resting: RuleRegistry
    ) -> None:
        _, out, _ = run_dramakit("health", load=serve(resting))

        assert (
            "[ok  ] rule references: 1 reference in the rules, all found; "
            "no evidence copied from a row\n"
        ) in out

    def test_a_reference_to_a_row_that_does_not_exist_fails(
        self, run_dramakit: Run, make_registry: MakeRegistry, make_rule: MakeRule
    ) -> None:
        rule = make_rule(evidence=(), rests_on=("rate:tempo.eleven_v4",))

        status, out, _ = run_dramakit("health", load=serve(make_registry(rules=(rule,))))

        assert status == EXIT_FAILED
        assert out.splitlines()[-3:-1] == [
            "[FAIL] rule references: 1 problem: "
            "TIM-001 rests on 'rate:tempo.eleven_v4', which no data file holds",
            f"       fix: {FIX_REFERENCES}",
        ]

    def test_a_rule_that_copies_the_evidence_of_a_rate_fails(
        self,
        run_dramakit: Run,
        small_pack: RatePack,
        make_registry: MakeRegistry,
        make_rule: MakeRule,
    ) -> None:
        copied = small_pack.get("tempo.eleven_v3").evidence
        registry = make_registry(rules=(make_rule(evidence=copied),))

        status, out, _ = run_dramakit("health", load=serve(registry))

        assert status == EXIT_FAILED
        assert (
            "[FAIL] rule references: 1 problem: TIM-001 repeats the evidence of "
            "rate:tempo.eleven_v3 in its entry 1; name rate:tempo.eleven_v3 in rests_on "
            "and drop the copy\n"
        ) in out

    def test_several_problems_are_listed_in_one_line_separated_by_semicolons(
        self, run_dramakit: Run, make_registry: MakeRegistry, make_rule: MakeRule
    ) -> None:
        rules = tuple(
            make_rule(
                id=f"SCR-{number:03d}",
                tier=Tier.CRAFT,
                evidence=(),
                rests_on=(f"rate:tempo.missing{number}",),
            )
            for number in (1, 2)
        )

        _, out, _ = run_dramakit("health", load=serve(make_registry(rules=rules)))

        assert (
            "[FAIL] rule references: 2 problems: "
            "SCR-001 rests on 'rate:tempo.missing1', which no data file holds; "
            "SCR-002 rests on 'rate:tempo.missing2', which no data file holds\n"
        ) in out

    @pytest.mark.parametrize(
        ("count", "cut"),
        [(3, ""), (4, "; and 1 more"), (6, "; and 3 more")],
    )
    def test_a_long_list_of_problems_is_cut_after_three(
        self,
        run_dramakit: Run,
        make_registry: MakeRegistry,
        make_rule: MakeRule,
        count: int,
        cut: str,
    ) -> None:
        rules = tuple(
            make_rule(
                id=f"SCR-{number:03d}",
                tier=Tier.CRAFT,
                evidence=(),
                rests_on=(f"rate:tempo.missing{number}",),
            )
            for number in range(1, count + 1)
        )

        _, out, _ = run_dramakit("health", load=serve(make_registry(rules=rules)))

        problem = next(line for line in out.splitlines() if "rule references" in line)
        assert problem.startswith(f"[FAIL] rule references: {count} problems: SCR-001 rests on")
        assert problem.endswith(
            f"SCR-003 rests on 'rate:tempo.missing3', which no data file holds{cut}"
        )

    @pytest.mark.parametrize("broken", ["registry", "pack"])
    def test_a_file_that_does_not_load_leaves_nothing_to_hold_the_references_against(
        self,
        run_dramakit: Run,
        broken_load: RegistrySource,
        broken_pack: RatePackSource,
        broken: str,
    ) -> None:
        _, out, _ = run_dramakit(
            "health",
            **({"load": broken_load} if broken == "registry" else {"pack": broken_pack}),
        )

        assert "rule references" not in out


class TestRegistryFile:
    def test_a_registry_that_does_not_load_fails_its_own_checks_and_only_those(
        self, run_dramakit: Run, broken_load: RegistrySource
    ) -> None:
        status, out, err = run_dramakit("health", load=broken_load)

        assert (status, err) == (EXIT_FAILED, "")
        assert out.splitlines() == [
            "[FAIL] rules file: the rules registry is broken: rules[0] has no statement",
            "       fix: reinstall the plugin, or restore data/rules.json from its release",
            RATES_LINE,
            f"[ok  ] rates evidence: {FRESH_EVIDENCE}",
            *DATA_LINES,
            "dramakit health: 12 ok, 0 warn, 1 fail",
        ]

    def test_any_error_the_loader_means_to_report_fails_the_run(self, run_dramakit: Run) -> None:
        def load() -> RuleRegistry:
            raise DramaError("some other trouble")

        status, out, _ = run_dramakit("health", load=load)

        assert (status, "[FAIL] rules file: some other trouble" in out) == (EXIT_FAILED, True)

    def test_a_bug_in_the_loader_is_not_hidden(self, run_dramakit: Run) -> None:
        def load() -> RuleRegistry:
            raise RuntimeError("a bug")

        with pytest.raises(RuntimeError):
            run_dramakit("health", load=load)


class TestRatesFile:
    def test_a_pack_that_does_not_load_fails_its_own_checks_and_only_those(
        self, run_dramakit: Run, broken_pack: RatePackSource
    ) -> None:
        status, out, err = run_dramakit("health", pack=broken_pack)

        assert (status, err) == (EXIT_FAILED, "")
        assert out.splitlines() == [
            RULES_LINE,
            f"[ok  ] rules evidence: {FRESH_EVIDENCE}",
            SCRIPT_LINE,
            "[FAIL] rates file: the rates file is broken: rates[0] has no unit",
            "       fix: reinstall the plugin, or restore data/rates/en.json from its release",
            *NOT_READ_LINES,
            *NAMES_LINES,
            *REVIEW_LINES,
            *GATES_LINES,
            "dramakit health: 9 ok, 2 warn, 1 fail",
        ]

    def test_any_error_the_loader_means_to_report_fails_the_run(self, run_dramakit: Run) -> None:
        def load_pack() -> RatePack:
            raise DramaError("some other trouble")

        status, out, _ = run_dramakit("health", pack=load_pack)

        assert (status, "[FAIL] rates file: some other trouble" in out) == (EXIT_FAILED, True)

    def test_a_bug_in_the_loader_is_not_hidden(self, run_dramakit: Run) -> None:
        def load_pack() -> RatePack:
            raise RuntimeError("a bug")

        with pytest.raises(RuntimeError):
            run_dramakit("health", pack=load_pack)


class TestBothFilesBroken:
    def test_each_file_reports_its_own_failure(
        self, run_dramakit: Run, broken_load: RegistrySource, broken_pack: RatePackSource
    ) -> None:
        status, out, _ = run_dramakit("health", load=broken_load, pack=broken_pack)

        assert status == EXIT_FAILED
        assert [line.partition(":")[0] for line in out.splitlines() if line.startswith("[")] == [
            "[FAIL] rules file",
            "[FAIL] rates file",
            "[warn] families file",
            "[warn] profiles file",
            "[ok  ] names file",
            "[ok  ] names evidence",
            "[ok  ] review file",
            "[ok  ] review evidence",
            "[ok  ] gates file",
            "[ok  ] gates evidence",
        ]
        assert out.endswith("dramakit health: 6 ok, 2 warn, 2 fail\n")

    def test_the_json_of_a_failed_run_says_it_is_not_ok(
        self, run_dramakit: Run, broken_load: RegistrySource, broken_pack: RatePackSource
    ) -> None:
        _, out, _ = run_dramakit("health", "--json", load=broken_load, pack=broken_pack)

        report = json.loads(out)
        assert (report["ok"], [check["level"] for check in report["checks"]]) == (
            False,
            ["fail", "fail", "warn", "warn", "ok", "ok", "ok", "ok", "ok", "ok"],
        )


def failing(error: Exception) -> Callable[..., object]:
    def load(*review: object) -> object:
        raise error

    return load


class TestReviewFile:
    def test_the_line_counts_the_classes_and_the_passes_of_its_own_file(
        self,
        run_dramakit: Run,
        make_sources: MakeSources,
        make_review: MakeReview,
        make_class: MakeClass,
    ) -> None:
        review = make_review(classes=(make_class(), make_class(seconds=60, joins=("a", "b"))))

        _, out, _ = run_dramakit("health", sources=make_sources(review=lambda: review))

        assert block(out, "review file") == ["[ok  ] review file: 2 runtime classes, 3 passes"]

    def test_a_stale_row_is_named_by_its_place_in_the_file(
        self, run_dramakit: Run, today: date
    ) -> None:
        _, out, _ = run_dramakit("health", today=today + timedelta(days=200))

        lines = block(out, "review evidence")

        assert (
            lines[0] == "[warn] review evidence: 7 entries: 0 fresh, 7 stale, 0 UNTESTED, 0 future"
        )
        assert lines[1].startswith(f"       fix: {FIX_STALE}review:assignment, review:class.30, ")
        assert lines[1].endswith("; the sources of a row are in data/review.json")

    def test_a_review_file_that_does_not_load_fails_its_own_line_and_leaves_the_gates_unread(
        self, run_dramakit: Run, make_sources: MakeSources
    ) -> None:
        broken = failing(DataFileError("the review file is broken: classes must be a list"))

        status, out, _ = run_dramakit("health", sources=make_sources(review=broken))

        assert status == EXIT_FAILED
        assert block(out, "review file") == [
            "[FAIL] review file: the review file is broken: classes must be a list",
            "       fix: reinstall the plugin, or restore data/review.json from its release",
        ]
        assert block(out, "gates file") == [
            "[warn] gates file: not read: it takes its rows from the review file, "
            "which did not load",
            "       fix: fix the review file first",
        ]
        assert "review evidence" not in out
        assert "gates evidence" not in out

    def test_a_bug_in_the_review_loader_is_not_hidden(
        self, run_dramakit: Run, make_sources: MakeSources
    ) -> None:
        with pytest.raises(RuntimeError):
            run_dramakit("health", sources=make_sources(review=failing(RuntimeError("a bug"))))


class TestGatesFile:
    def test_the_line_counts_the_gates_and_the_rows_of_its_own_plan(
        self, run_dramakit: Run, make_sources: MakeSources
    ) -> None:
        plan = GatePlan(
            (gate("G1", "drama-brief"), gate("G2", "drama-story")),
            (row(60, *_asking("G1", "G2")), row(120, *_asking("G1", "G2"))),
        )

        _, out, _ = run_dramakit("health", sources=make_sources(gates=lambda review: plan))

        assert block(out, "gates file") == ["[ok  ] gates file: 2 gates, 2 rows"]

    def test_the_rows_are_those_of_the_review_that_was_read(
        self, run_dramakit: Run, make_sources: MakeSources, make_review: MakeReview
    ) -> None:
        seen: list[ReviewData] = []

        def load(review: ReviewData) -> GatePlan:
            seen.append(review)
            return GatePlan((gate("G1", "drama-brief"),), (row(30, *_asking("G1")),))

        review = make_review()
        run_dramakit("health", sources=make_sources(review=lambda: review, gates=load))

        assert seen == [review]

    def test_a_gates_file_that_does_not_load_fails_its_own_line_and_nothing_else(
        self, run_dramakit: Run, make_sources: MakeSources
    ) -> None:
        broken = failing(DataFileError("the gates file is broken: gates[0] needs a skill"))

        status, out, _ = run_dramakit("health", sources=make_sources(gates=broken))

        assert status == EXIT_FAILED
        assert block(out, "gates file") == [
            "[FAIL] gates file: the gates file is broken: gates[0] needs a skill",
            "       fix: reinstall the plugin, or restore data/gates.json from its release",
        ]
        assert block(out, "review file") == [REVIEW_LINES[0]]
        assert "gates evidence" not in out

    def test_a_stale_gate_is_named_with_the_file_that_holds_its_sources(
        self, run_dramakit: Run, today: date
    ) -> None:
        _, out, _ = run_dramakit("health", today=today + timedelta(days=200))

        assert block(out, "gates evidence") == [
            "[warn] gates evidence: 1 entries: 0 fresh, 1 stale, 0 UNTESTED, 0 future",
            f"       fix: {FIX_STALE}gate:G1; the sources of a gate are in data/gates.json",
        ]
