"""The `rules` command: what a skill reads to know its rules, and what shows the evidence."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date, timedelta

import pytest
from dramakit.cli import EXIT_OK, EXIT_USAGE
from dramakit.findings import Severity
from dramakit.rules import Mode, RaisedOn, Rule, RuleRegistry, Tier
from dramakit.rules_loader import RegistrySource

Run = Callable[..., tuple[int, str, str]]

LISTING = """\
SCR-002  craft_default  reviewer  drama-story
    Beats keep to the pace of their family.
    (families narrative; modes generated, mixed; binds model=seedance-2.5 language=en)
TIM-001  structural_invariant  budget.scene_sum  drama-shots
    A scene lasts exactly as long as its shots added together.
2 rules
"""

SHOWN_UNCHECKED = """\
SCR-002  craft_default  (a finding is warning at most; override: with_reason)
    Beats keep to the pace of their family.
check: reviewer
skill: drama-story
families: narrative
modes: generated, mixed
binds: model=seedance-2.5 language=en
evidence: 1
1. measured, not checked (UNTESTED)
    source: prompt experiment
    population: Opus, 18 samples
    n: 18
    note: compliance, not quality
"""

SHOWN_UNSCOPED = """\
TIM-001  structural_invariant  (a finding is error at most; override: never)
    A scene lasts exactly as long as its shots added together.
check: budget.scene_sum
skill: drama-shots
families: all
modes: all
binds: nothing, so the rule holds for any model and voice
evidence: 1
1. definition, checked 2026-10-19 (fresh)
    source: contracts/production-package/schema.json
    population: every package
"""


def listed_ids(output: str) -> list[str]:
    return [rule["id"] for rule in json.loads(output)["rules"]]


class TestList:
    def test_every_rule_is_listed_in_id_order_with_its_scope(self, run_dramakit: Run) -> None:
        assert run_dramakit("rules", "list") == (EXIT_OK, LISTING, "")

    @pytest.mark.parametrize(
        ("flag", "value", "ids"),
        [
            ("--tier", "structural_invariant", ["TIM-001"]),
            ("--tier", "craft_default", ["SCR-002"]),
            ("--tier", "reviewed_invariant", []),
            ("--skill", "drama-shots", ["TIM-001"]),
            ("--skill", "drama-story", ["SCR-002"]),
            ("--area", "timing", ["TIM-001"]),
            ("--area", "script", ["SCR-002"]),
            ("--area", "sound", []),
            ("--family", "narrative", ["SCR-002", "TIM-001"]),
            ("--family", "social", ["TIM-001"]),
            ("--mode", "generated", ["SCR-002", "TIM-001"]),
            ("--mode", "footage", ["TIM-001"]),
            ("--check", "budget.scene_sum", ["TIM-001"]),
            ("--check", "reviewer", ["SCR-002"]),
        ],
    )
    def test_each_filter_keeps_the_rules_that_match(
        self, run_dramakit: Run, flag: str, value: str, ids: list[str]
    ) -> None:
        status, out, err = run_dramakit("rules", "list", flag, value, "--json")

        assert (status, listed_ids(out), err) == (EXIT_OK, ids, "")

    @pytest.mark.parametrize(
        ("filters", "ids"),
        [
            (["--tier", "craft_default", "--skill", "drama-shots"], []),
            (["--tier", "craft_default", "--skill", "drama-story"], ["SCR-002"]),
            (["--family", "narrative", "--mode", "footage"], ["TIM-001"]),
            (["--family", "social", "--mode", "generated", "--area", "timing"], ["TIM-001"]),
            (["--check", "budget.scene_sum", "--skill", "drama-shots"], ["TIM-001"]),
            (["--check", "budget.scene_sum", "--skill", "drama-story"], []),
            (["--check", "reviewer", "--mode", "footage"], []),
        ],
    )
    def test_filters_combine(self, run_dramakit: Run, filters: list[str], ids: list[str]) -> None:
        _, out, _ = run_dramakit("rules", "list", "--json", *filters)

        assert listed_ids(out) == ids

    def test_nothing_matching_is_an_empty_list_and_not_an_error(self, run_dramakit: Run) -> None:
        assert run_dramakit("rules", "list", "--tier", "taste_option") == (EXIT_OK, "0 rules\n", "")

    def test_one_rule_is_counted_in_the_singular(self, run_dramakit: Run) -> None:
        _, out, _ = run_dramakit("rules", "list", "--skill", "drama-shots")

        assert out.endswith("\n1 rule\n")

    def test_the_json_leaves_out_the_evidence_and_keeps_the_scope(self, run_dramakit: Run) -> None:
        _, out, _ = run_dramakit("rules", "list", "--json", "--skill", "drama-story")

        expected = {
            "rules": [
                {
                    "id": "SCR-002",
                    "tier": "craft_default",
                    "statement": "Beats keep to the pace of their family.",
                    "check": "reviewer",
                    "skill": "drama-story",
                    "override": "with_reason",
                    "applies_to": ["narrative"],
                    "modes": ["generated", "mixed"],
                    "binds": {"model": "seedance-2.5", "language": "en"},
                }
            ]
        }
        assert out == json.dumps(expected, indent=2) + "\n"

    @pytest.mark.parametrize(
        ("flag", "value", "kind"),
        [
            ("--skill", "drama-poetry", "skill"),
            ("--family", "documentary", "family"),
            ("--check", "budget.nothing", "check"),
        ],
    )
    def test_a_name_the_registry_does_not_know_is_refused_with_the_choices(
        self, run_dramakit: Run, flag: str, value: str, kind: str
    ) -> None:
        status, out, err = run_dramakit("rules", "list", flag, value)

        assert (status, out) == (EXIT_USAGE, "")
        assert f"unknown {kind} '{value}'; choose from" in err

    def test_the_checks_to_choose_from_are_those_of_the_registry(self, run_dramakit: Run) -> None:
        _, _, err = run_dramakit("rules", "list", "--check", "budget.nothing")

        assert err.endswith("choose from ['budget.scene_sum', 'reviewer']\n")

    def test_a_check_that_a_filter_leaves_out_is_not_an_unknown_one(
        self, run_dramakit: Run
    ) -> None:
        assert run_dramakit("rules", "list", "--check", "reviewer", "--tier", "taste_option") == (
            EXIT_OK,
            "0 rules\n",
            "",
        )

    @pytest.mark.parametrize(
        "flags",
        [["--tier", "optional"], ["--area", "music"], ["--mode", "animated"]],
    )
    def test_a_value_outside_the_fixed_choices_is_a_usage_error(
        self, run_dramakit: Run, flags: list[str], capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            run_dramakit("rules", "list", *flags)

        assert stop.value.code == EXIT_USAGE
        assert "invalid choice" in capsys.readouterr().err

    def test_a_registry_that_does_not_load_is_a_refusal(
        self, run_dramakit: Run, broken_load: RegistrySource
    ) -> None:
        status, out, err = run_dramakit("rules", "list", load=broken_load)

        assert (status, out) == (EXIT_USAGE, "")
        assert err == "dramakit: the rules registry is broken: rules[0] has no statement\n"


class TestScopeWording:
    @pytest.fixture
    def widely_scoped(
        self, make_registry: Callable[..., RuleRegistry], make_rule: Callable[..., Rule]
    ) -> RegistrySource:
        rule = make_rule(
            tier=Tier.CRAFT,
            applies_to=("narrative", "social"),
            modes=(Mode.GENERATED, Mode.FOOTAGE),
        )
        registry = make_registry(rules=(rule,))
        return lambda: registry

    def test_several_families_and_modes_are_listed_with_commas(
        self, run_dramakit: Run, widely_scoped: RegistrySource
    ) -> None:
        _, out, _ = run_dramakit("rules", "list", load=widely_scoped)

        assert "    (families narrative, social; modes generated, footage)\n" in out

    def test_several_families_and_modes_are_shown_with_commas(
        self, run_dramakit: Run, widely_scoped: RegistrySource
    ) -> None:
        _, out, _ = run_dramakit("rules", "show", "TIM-001", load=widely_scoped)

        assert "\nfamilies: narrative, social\nmodes: generated, footage\n" in out


class TestRestsOn:
    @pytest.fixture
    def resting(
        self, make_registry: Callable[..., RuleRegistry], make_rule: Callable[..., Rule]
    ) -> RegistrySource:
        rule = make_rule(evidence=(), rests_on=("rate:density.features", "family:hook_deadline"))
        registry = make_registry(rules=(rule,))
        return lambda: registry

    def test_the_data_a_rule_rests_on_is_named_before_its_evidence(
        self, run_dramakit: Run, resting: RegistrySource
    ) -> None:
        _, out, _ = run_dramakit("rules", "show", "TIM-001", load=resting)

        assert "\nrests on: rate:density.features, family:hook_deadline\nevidence: 0\n" in out

    def test_the_json_names_it_too(self, run_dramakit: Run, resting: RegistrySource) -> None:
        _, out, _ = run_dramakit("rules", "show", "TIM-001", "--json", load=resting)

        assert json.loads(out)["rests_on"] == ["rate:density.features", "family:hook_deadline"]

    def test_the_brief_json_keeps_it_for_a_skill_that_lists_the_rules(
        self, run_dramakit: Run, resting: RegistrySource
    ) -> None:
        _, out, _ = run_dramakit("rules", "list", "--json", load=resting)

        assert json.loads(out)["rules"][0]["rests_on"] == [
            "rate:density.features",
            "family:hook_deadline",
        ]

    def test_a_rule_that_rests_on_nothing_says_nothing_of_it(self, run_dramakit: Run) -> None:
        _, out, _ = run_dramakit("rules", "show", "TIM-001")

        assert "rests on" not in out


class TestRaisedOn:
    @pytest.fixture
    def raised(
        self, make_registry: Callable[..., RuleRegistry], make_rule: Callable[..., Rule]
    ) -> RegistrySource:
        rule = make_rule(
            tier=Tier.TASTE,
            check="ledger.style_words",
            raised_on=(RaisedOn("h3-max", Severity.ERROR), RaisedOn("h3", Severity.WARNING)),
        )
        registry = make_registry(rules=(rule,))
        return lambda: registry

    def test_the_heading_names_each_profile_with_its_harsher_ceiling(
        self, run_dramakit: Run, raised: RegistrySource
    ) -> None:
        _, out, _ = run_dramakit("rules", "show", "TIM-001", load=raised)

        assert out.startswith(
            "TIM-001  taste_option  "
            "(a finding is info at most, error on h3-max, warning on h3; override: with_reason)\n"
        )

    @pytest.mark.parametrize("command", ["list", "show"])
    def test_the_json_names_the_profiles_and_their_severities(
        self, run_dramakit: Run, raised: RegistrySource, command: str
    ) -> None:
        args = (
            ("rules", command, "--json")
            if command == "list"
            else ("rules", "show", "TIM-001", "--json")
        )

        _, out, _ = run_dramakit(*args, load=raised)

        data = json.loads(out)
        shown = data["rules"][0] if command == "list" else data
        assert shown["raised_on"] == {"h3-max": "error", "h3": "warning"}


class TestShow:
    def test_a_measured_rule_that_was_never_checked(self, run_dramakit: Run) -> None:
        assert run_dramakit("rules", "show", "SCR-002") == (EXIT_OK, SHOWN_UNCHECKED, "")

    def test_a_rule_without_scope_says_all_and_nothing(self, run_dramakit: Run) -> None:
        assert run_dramakit("rules", "show", "TIM-001") == (EXIT_OK, SHOWN_UNSCOPED, "")

    def test_a_judged_rule_names_the_pass_that_judges_it(
        self,
        run_dramakit: Run,
        make_registry: Callable[..., RuleRegistry],
        make_rule: Callable[..., Rule],
    ) -> None:
        registry = make_registry(rules=(make_rule(tier=Tier.CRAFT, evaluator="pacing"),))

        _, out, _ = run_dramakit("rules", "show", "TIM-001", load=lambda: registry)

        assert "\ncheck: reviewer\nevaluator: pacing\nskill: drama-shots\n" in out

    def test_a_judged_rule_names_the_parts_it_idles_on(
        self,
        run_dramakit: Run,
        make_registry: Callable[..., RuleRegistry],
        make_rule: Callable[..., Rule],
    ) -> None:
        rule = make_rule(tier=Tier.CRAFT, evaluator="pacing", idle_when_empty=("narration",))

        _, out, _ = run_dramakit(
            "rules", "show", "TIM-001", load=lambda: make_registry(rules=(rule,))
        )

        assert "\nevaluator: pacing\nidle when empty: narration\nskill: drama-shots\n" in out

    def test_the_plain_text_names_the_pass_the_json_names(
        self, run_dramakit: Run, shipped_registry: RuleRegistry
    ) -> None:
        _, text, _ = run_dramakit("rules", "show", "SCR-029", load=lambda: shipped_registry)
        _, data, _ = run_dramakit(
            "rules", "show", "SCR-029", "--json", load=lambda: shipped_registry
        )

        assert f"\nevaluator: {json.loads(data)['evaluator']}\n" in text

    @pytest.mark.parametrize(
        ("days_later", "word"),
        [(0, "fresh"), (90, "fresh"), (91, "stale"), (-1, "future")],
    )
    def test_the_age_of_a_check_is_judged_on_the_day_of_the_run(
        self, run_dramakit: Run, today: date, days_later: int, word: str
    ) -> None:
        later = today + timedelta(days_later)

        _, out, _ = run_dramakit("rules", "show", "TIM-001", today=later)

        assert f"checked 2026-10-19 ({word})" in out

    def test_the_json_adds_the_freshness_to_every_entry(self, run_dramakit: Run) -> None:
        _, out, _ = run_dramakit("rules", "show", "--json", "TIM-001", today=date(2027, 6, 1))

        expected = {
            "id": "TIM-001",
            "tier": "structural_invariant",
            "statement": "A scene lasts exactly as long as its shots added together.",
            "check": "budget.scene_sum",
            "skill": "drama-shots",
            "override": "never",
            "evidence": [
                {
                    "kind": "definition",
                    "source": "contracts/production-package/schema.json",
                    "population": "every package",
                    "n": None,
                    "verified_on": "2026-10-19",
                    "freshness": "stale",
                }
            ],
        }
        assert out == json.dumps(expected, indent=2) + "\n"

    def test_a_check_never_made_is_untested_in_the_json(self, run_dramakit: Run) -> None:
        _, out, _ = run_dramakit("rules", "show", "SCR-002", "--json")

        assert [e["freshness"] for e in json.loads(out)["evidence"]] == ["UNTESTED"]

    @pytest.mark.parametrize("rule_id", ["SHT-001", "tim-001", "TIM-1", ""])
    def test_an_id_that_is_not_in_the_registry_is_refused_with_the_range(
        self, run_dramakit: Run, rule_id: str
    ) -> None:
        status, out, err = run_dramakit("rules", "show", rule_id)

        assert (status, out) == (EXIT_USAGE, "")
        assert (
            err == f"dramakit: there is no rule {rule_id!r}; the ids run from SCR-002 to TIM-001\n"
        )

    def test_text_from_the_file_is_shown_on_one_clean_line(
        self,
        run_dramakit: Run,
        make_registry: Callable[..., RuleRegistry],
        make_rule: Callable[..., object],
        make_evidence: Callable[..., object],
    ) -> None:
        evidence = make_evidence(
            note="first\nsecond\x1b[31m", source="a\tb", population="one\r\ntwo"
        )
        registry = make_registry(rules=(make_rule(evidence=(evidence,)),))

        _, out, _ = run_dramakit("rules", "show", "TIM-001", load=lambda: registry)

        assert "    note: first second?[31m\n" in out
        assert "    source: a b\n" in out
        assert "    population: one two\n" in out

    def test_every_entry_is_numbered(
        self,
        run_dramakit: Run,
        make_registry: Callable[..., RuleRegistry],
        make_rule: Callable[..., object],
        make_evidence: Callable[..., object],
    ) -> None:
        registry = make_registry(
            rules=(make_rule(evidence=(make_evidence(), make_evidence(source="second"))),)
        )

        _, out, _ = run_dramakit("rules", "show", "TIM-001", load=lambda: registry)

        assert "evidence: 2\n1. definition" in out
        assert "\n2. definition" in out

    def test_a_registry_that_does_not_load_is_a_refusal(
        self, run_dramakit: Run, broken_load: RegistrySource
    ) -> None:
        status, _, err = run_dramakit("rules", "show", "TIM-001", load=broken_load)

        assert (status, err.startswith("dramakit: the rules registry is broken")) == (
            EXIT_USAGE,
            True,
        )


class TestUsage:
    def test_the_command_needs_an_action(
        self, run_dramakit: Run, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            run_dramakit("rules")

        assert stop.value.code == EXIT_USAGE
        assert "required: action" in capsys.readouterr().err

    def test_show_needs_an_id(self, run_dramakit: Run, capsys: pytest.CaptureFixture[str]) -> None:
        with pytest.raises(SystemExit) as stop:
            run_dramakit("rules", "show")

        assert stop.value.code == EXIT_USAGE
        assert "rule_id" in capsys.readouterr().err
