"""Loading the registry file: what is accepted, and how each fault of the file is reported."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import date
from pathlib import Path

import pytest
from dramakit.errors import DataFileError, DramaError
from dramakit.evidence import Binds, EvidenceKind
from dramakit.findings import Severity
from dramakit.rules import Mode, Override, RaisedOn, RuleRegistry, Tier
from dramakit.rules_loader import DEFAULT_PATH, load_registry, parse_registry

Registry = dict[str, object]
MakeJson = Callable[[], Registry]
Edit = Callable[[Registry], object]

SOURCE = "rules.json"


def nth_rule(data: Registry, index: int) -> dict[str, object]:
    rules = data["rules"]
    assert isinstance(rules, list)
    rule = rules[index]
    assert isinstance(rule, dict)
    return rule


def first_rule(data: Registry) -> dict[str, object]:
    return nth_rule(data, 0)


def first_evidence(data: Registry) -> dict[str, object]:
    evidence = first_rule(data)["evidence"]
    assert isinstance(evidence, list)
    entry = evidence[0]
    assert isinstance(entry, dict)
    return entry


def raise_first_rule(data: Registry, raised_on: object) -> None:
    """Makes the first rule one a script checks, so that it may be raised on a profile."""
    first_rule(data).update(check="ledger.style_words", binds={}, raised_on=raised_on)


def refused(data: object) -> str:
    with pytest.raises(DataFileError) as caught:
        parse_registry(data, SOURCE)
    return str(caught.value)


class TestParseValid:
    def test_a_valid_file_becomes_a_registry(self, registry_json: MakeJson) -> None:
        registry = parse_registry(registry_json(), SOURCE)

        assert isinstance(registry, RuleRegistry)
        assert registry.families == ("narrative", "social")
        assert registry.skills == ("drama-shots", "drama-story")
        assert [rule.id for rule in registry.rules] == ["SCR-002", "TIM-001"]

    def test_every_field_of_a_full_rule_is_read(self, registry_json: MakeJson) -> None:
        rule = parse_registry(registry_json(), SOURCE).get("SCR-002")

        assert rule.tier is Tier.CRAFT
        assert rule.statement == "Beats keep to the pace of their family."
        assert (rule.check, rule.skill, rule.override) == (
            "reviewer",
            "drama-story",
            Override.WITH_REASON,
        )
        assert rule.applies_to == ("narrative",)
        assert rule.modes == (Mode.GENERATED, Mode.MIXED)
        assert rule.binds == Binds(model="seedance-2.5", language="en")

    def test_every_field_of_an_evidence_entry_is_read(self, registry_json: MakeJson) -> None:
        entry = parse_registry(registry_json(), SOURCE).get("SCR-002").evidence[0]

        assert entry.kind is EvidenceKind.MEASURED
        assert (entry.source, entry.population, entry.n) == (
            "prompt experiment",
            "Opus, 18 samples",
            18,
        )
        assert entry.verified_on is None
        assert entry.note == "compliance, not quality"

    def test_a_day_is_read_as_a_date_and_null_stays_null(self, registry_json: MakeJson) -> None:
        entry = parse_registry(registry_json(), SOURCE).get("TIM-001").evidence[0]

        assert entry.verified_on == date(2026, 10, 19)
        assert entry.n is None
        assert entry.note is None

    def test_optional_parts_left_out_mean_everything(self, registry_json: MakeJson) -> None:
        rule = parse_registry(registry_json(), SOURCE).get("TIM-001")

        assert (rule.applies_to, rule.modes, rule.binds, rule.rests_on) == ((), (), Binds(), ())
        assert (rule.evaluator, rule.raised_on) == (None, ())

    def test_the_profiles_a_rule_is_raised_on_are_read_in_file_order(
        self, registry_json: MakeJson
    ) -> None:
        data = registry_json()
        first_rule(data)["tier"] = "taste_option"
        raise_first_rule(data, {"h3-max": "error", "h3": "warning"})

        rule = parse_registry(data, SOURCE).get("SCR-002")

        assert rule.raised_on == (
            RaisedOn("h3-max", Severity.ERROR),
            RaisedOn("h3", Severity.WARNING),
        )

    def test_an_empty_raise_is_no_raise(self, registry_json: MakeJson) -> None:
        data = registry_json()
        raise_first_rule(data, {})

        assert parse_registry(data, SOURCE).get("SCR-002").raised_on == ()

    def test_the_pass_that_judges_a_rule_is_read(self, registry_json: MakeJson) -> None:
        data = registry_json()
        first_rule(data)["evaluator"] = "pacing"

        rule = parse_registry(data, SOURCE).get("SCR-002")

        assert rule.evaluator == "pacing"

    def test_the_parts_a_rule_idles_on_are_read(self, registry_json: MakeJson) -> None:
        data = registry_json()
        first_rule(data)["idle_when_empty"] = ["narration", "script.beats"]

        rule = parse_registry(data, SOURCE).get("SCR-002")

        assert rule.idle_when_empty == ("narration", "script.beats")

    def test_the_data_a_rule_rests_on_is_read(self, registry_json: MakeJson) -> None:
        data = registry_json()
        first_rule(data)["rests_on"] = ["rate:density.features", "family:hook_deadline"]

        rule = parse_registry(data, SOURCE).get("SCR-002")

        assert rule.rests_on == ("rate:density.features", "family:hook_deadline")

    def test_a_rule_that_rests_on_data_may_leave_its_evidence_empty(
        self, registry_json: MakeJson
    ) -> None:
        data = registry_json()
        first_rule(data).update(evidence=[], rests_on=["rate:tempo.eleven_v3"])

        assert parse_registry(data, SOURCE).get("SCR-002").evidence == ()

    @pytest.mark.parametrize(
        ("binds", "expected"),
        [
            ({}, Binds()),
            (None, Binds()),
            ({"voice": "narrator"}, Binds(voice="narrator")),
            ({"model": None, "language": "en"}, Binds(language="en")),
        ],
    )
    def test_a_binding_may_be_partial_empty_or_null(
        self, registry_json: MakeJson, binds: object, expected: Binds
    ) -> None:
        data = registry_json()
        first_rule(data)["binds"] = binds

        assert parse_registry(data, SOURCE).get("SCR-002").binds == expected


TOP_LEVEL_FAULTS = [
    pytest.param(
        lambda d: d.pop("families"), "the file is missing ['families']", id="missing families"
    ),
    pytest.param(lambda d: d.pop("rules"), "the file is missing ['rules']", id="missing rules"),
    pytest.param(
        lambda d: d.update(extra=1), "the file has unknown keys ['extra']", id="unknown key"
    ),
    pytest.param(
        lambda d: d.update(echo=1, delta=1, charlie=1, bravo=1, alpha=1),
        "the file has unknown keys ['alpha', 'bravo', 'charlie', 'delta', 'echo']",
        id="unknown keys sorted",
    ),
    pytest.param(
        lambda d: d.update(families="narrative"),
        "families must be a list, got text",
        id="families text",
    ),
    pytest.param(
        lambda d: d.update(families=[1]),
        "families[0] must be text, got a number",
        id="family number",
    ),
    pytest.param(
        lambda d: d.update(skills={}), "skills must be a list, got an object", id="skills object"
    ),
    pytest.param(lambda d: d.update(rules=None), "rules must be a list, got null", id="rules null"),
    pytest.param(
        lambda d: d.update(rules=[5]),
        "rules[0]: the rule must be an object, got a number",
        id="rule number",
    ),
]

RULE_FAULTS = [
    pytest.param(lambda r: r.pop("check"), "the rule is missing ['check']", id="missing check"),
    pytest.param(
        lambda r: r.update(evidance=[]), "the rule has unknown keys ['evidance']", id="typo key"
    ),
    pytest.param(lambda r: r.update(id=7), "id must be text, got a number", id="id number"),
    pytest.param(
        lambda r: r.update(check=3), "check must be text, got a number", id="check number"
    ),
    pytest.param(lambda r: r.update(skill=None), "skill must be text, got null", id="skill null"),
    pytest.param(
        lambda r: r.update(tier="bogus"),
        "tier must be one of ['structural_invariant', 'reviewed_invariant', "
        "'craft_default', 'taste_option'], got 'bogus'",
        id="tier value",
    ),
    pytest.param(lambda r: r.update(tier=None), "tier must be text, got null", id="tier null"),
    pytest.param(
        lambda r: r.update(override="sometimes"),
        "override must be one of ['with_reason', 'never'], got 'sometimes'",
        id="override value",
    ),
    pytest.param(
        lambda r: r.update(statement=True),
        "statement must be text, got true or false",
        id="statement bool",
    ),
    pytest.param(
        lambda r: r.update(evidence={}),
        "evidence must be a list, got an object",
        id="evidence object",
    ),
    pytest.param(
        lambda r: r.update(applies_to=[1]),
        "applies_to[0] must be text, got a number",
        id="applies_to number",
    ),
    pytest.param(
        lambda r: r.update(applies_to=None),
        "applies_to must be a list, got null",
        id="applies_to null",
    ),
    pytest.param(
        lambda r: r.update(modes=["live"]),
        "modes[0] must be one of ['generated', 'footage', 'mixed'], got 'live'",
        id="mode value",
    ),
    pytest.param(lambda r: r.update(modes=None), "modes must be a list, got null", id="modes null"),
    pytest.param(
        lambda r: r.update(rests_on=[1]),
        "rests_on[0] must be text, got a number",
        id="rests_on number",
    ),
    pytest.param(
        lambda r: r.update(rests_on=None), "rests_on must be a list, got null", id="rests_on null"
    ),
    pytest.param(
        lambda r: r.update(rests_on=["density.features"]),
        "rests_on of SCR-002 names data as kind:id",
        id="rests_on spelling",
    ),
    pytest.param(
        lambda r: r.update(evaluator=None), "evaluator must be text, got null", id="evaluator null"
    ),
    pytest.param(
        lambda r: r.update(evaluator="Theme Tone"),
        "the evaluator of SCR-002 is a lower case word joined by dashes",
        id="evaluator spelling",
    ),
    pytest.param(
        lambda r: r.update(evaluator="pacing", check="budget.scene_sum"),
        "SCR-002 has the check 'budget.scene_sum', so no review pass judges it",
        id="evaluator on a scripted rule",
    ),
    pytest.param(
        lambda r: r.update(idle_when_empty=None),
        "idle_when_empty must be a list, got null",
        id="idle_when_empty null",
    ),
    pytest.param(
        lambda r: r.update(idle_when_empty=["voices"]),
        "'voices' is no part a stage writes",
        id="idle_when_empty part",
    ),
    pytest.param(
        lambda r: r.update(idle_when_empty=["narration"], check="budget.scene_sum"),
        "SCR-002 has the check 'budget.scene_sum', so its check reads the parts itself",
        id="idle_when_empty on a scripted rule",
    ),
    pytest.param(
        lambda r: r.update(check="ledger.style_words", binds={}, raised_on=["h3-max"]),
        "raised_on must be an object of generator profile names and severities, got a list",
        id="raised_on list",
    ),
    pytest.param(
        lambda r: r.update(check="ledger.style_words", binds={}, raised_on={"h3-max": "fatal"}),
        "raised_on.h3-max must be one of ['info', 'warning', 'error'], got 'fatal'",
        id="raised_on severity",
    ),
    pytest.param(
        lambda r: r.update(check="ledger.style_words", binds={}, raised_on={"h3-max@1": "error"}),
        "names a generator profile without its revision, such as h3-max; got 'h3-max@1'",
        id="raised_on revision",
    ),
    pytest.param(
        lambda r: r.update(check="ledger.style_words", binds={}, raised_on={"h3-max": "warning"}),
        "raised_on names only a harsher severity, not warning on h3-max",
        id="raised_on not harsher",
    ),
    pytest.param(
        lambda r: r.update(raised_on={"h3-max": "error"}),
        "only a rule a script checks names raised_on",
        id="raised_on on a judged rule",
    ),
    pytest.param(
        lambda r: r.update(binds="seedance"), "binds must be an object, got text", id="binds text"
    ),
    pytest.param(
        lambda r: r.update(binds={"accent": "x"}),
        "binds has unknown keys ['accent']",
        id="binds key",
    ),
    pytest.param(
        lambda r: r.update(binds={"model": 3}),
        "binds.model must be text, got a number",
        id="binds number",
    ),
    pytest.param(
        lambda r: r.update(id="scr-2"),
        "a rule id is an area prefix and three digits",
        id="id pattern",
    ),
    pytest.param(
        lambda r: r.update(tier="structural_invariant", override="never", check="reviewer"),
        "so a script must be able to check it",
        id="structural without script",
    ),
    pytest.param(
        lambda r: r.update(evidence=[]),
        "SCR-002 needs at least one evidence entry, or data to rest on",
        id="no evidence",
    ),
]

EVIDENCE_FAULTS = [
    pytest.param(lambda e: e.pop("n"), "evidence[0] is missing ['n']", id="missing n"),
    pytest.param(
        lambda e: e.pop("verified_on"), "evidence[0] is missing ['verified_on']", id="missing day"
    ),
    pytest.param(
        lambda e: e.update(unit="s"), "evidence[0] has unknown keys ['unit']", id="unknown key"
    ),
    pytest.param(
        lambda e: e.update(kind="rumour"),
        "evidence[0].kind must be one of ['measured', 'community', 'vendor', 'theory', "
        "'definition'], got 'rumour'",
        id="kind value",
    ),
    pytest.param(
        lambda e: e.update(source=None),
        "evidence[0].source must be text, got null",
        id="source null",
    ),
    pytest.param(
        lambda e: e.update(population=[]),
        "evidence[0].population must be text, got a list",
        id="population list",
    ),
    pytest.param(
        lambda e: e.update(n=2.5),
        "evidence[0].n must be a whole number or null, got 2.5",
        id="n float",
    ),
    pytest.param(
        lambda e: e.update(n=True),
        "evidence[0].n must be a whole number or null, got True",
        id="n bool",
    ),
    pytest.param(
        lambda e: e.update(n="18"),
        "evidence[0].n must be a whole number or null, got '18'",
        id="n text",
    ),
    pytest.param(lambda e: e.update(n=0), "the sample size of an evidence entry", id="n zero"),
    pytest.param(
        lambda e: e.update(verified_on=20261019),
        "evidence[0].verified_on must be text, got a number",
        id="day number",
    ),
    pytest.param(
        lambda e: e.update(verified_on="19.10.2026"),
        "evidence[0].verified_on must be a day written YYYY-MM-DD",
        id="day format",
    ),
    pytest.param(
        lambda e: e.update(verified_on="2026-02-30"),
        "evidence[0].verified_on is not a real calendar day",
        id="day impossible",
    ),
    pytest.param(
        lambda e: e.update(note=5), "evidence[0].note must be text, got a number", id="note number"
    ),
    pytest.param(
        lambda e: e.update(source=" "),
        "the source of an evidence entry must be a non-empty text",
        id="source blank",
    ),
]


class TestRoundTrip:
    def test_a_parsed_registry_is_written_back_as_the_file_it_came_from(
        self, registry_json: MakeJson
    ) -> None:
        assert parse_registry(registry_json(), SOURCE).as_dict() == registry_json()

    def test_what_a_rule_rests_on_is_written_back_too(self, registry_json: MakeJson) -> None:
        data = registry_json()
        rule = nth_rule(data, 1)
        rule["rests_on"] = ["rate:density.features"]
        rule["evidence"] = []

        assert parse_registry(data, SOURCE).as_dict() == data

    def test_the_profiles_a_rule_is_raised_on_are_written_back_too(
        self, registry_json: MakeJson
    ) -> None:
        data = registry_json()
        raise_first_rule(data, {"h3-max": "error"})
        del first_rule(data)["binds"]

        assert parse_registry(data, SOURCE).as_dict() == data

    def test_a_written_registry_reads_back_as_the_same_registry(
        self, registry_json: MakeJson
    ) -> None:
        registry = parse_registry(registry_json(), SOURCE)

        assert parse_registry(registry.as_dict(), SOURCE) == registry


class TestParseFaults:
    def test_the_top_level_must_be_an_object(self) -> None:
        assert refused([]) == (
            f"{SOURCE} breaks its own rules (1 problem(s)): the file must be an object, got a list"
        )

    @pytest.mark.parametrize(("edit", "fragment"), TOP_LEVEL_FAULTS)
    def test_a_fault_of_the_top_level_is_named(
        self, registry_json: MakeJson, edit: Edit, fragment: str
    ) -> None:
        data = registry_json()
        edit(data)

        assert fragment in refused(data)

    @pytest.mark.parametrize(("edit", "fragment"), RULE_FAULTS)
    def test_a_fault_of_a_rule_is_named_with_the_rule(
        self, registry_json: MakeJson, edit: Edit, fragment: str
    ) -> None:
        data = registry_json()
        edit(first_rule(data))

        message = refused(data)

        assert fragment in message
        assert "rules[0]" in message

    @pytest.mark.parametrize(("edit", "fragment"), EVIDENCE_FAULTS)
    def test_a_fault_of_an_evidence_entry_is_named_with_its_place(
        self, registry_json: MakeJson, edit: Edit, fragment: str
    ) -> None:
        data = registry_json()
        edit(first_evidence(data))

        assert fragment in refused(data)

    def test_two_faults_make_one_message_in_file_order(self, registry_json: MakeJson) -> None:
        data = registry_json()
        data["rules"] = [{"id": "SCR-001"}, {"id": "SCR-002"}]
        missing = "['check', 'evidence', 'override', 'skill', 'statement', 'tier']"

        assert refused(data) == (
            f"{SOURCE} breaks its own rules (2 problem(s)): "
            f"rules[0] (SCR-001): the rule is missing {missing}; "
            f"rules[1] (SCR-002): the rule is missing {missing}"
        )

    def test_the_rule_is_named_by_id_when_the_id_is_readable(self, registry_json: MakeJson) -> None:
        data = registry_json()
        first_rule(data).pop("check")

        assert "rules[0] (SCR-002): the rule is missing ['check']" in refused(data)

    def test_the_rule_is_named_by_place_alone_when_the_id_is_not_text(
        self, registry_json: MakeJson
    ) -> None:
        data = registry_json()
        first_rule(data)["id"] = 7

        assert "rules[0]: id must be text, got a number" in refused(data)

    def test_every_faulty_rule_is_reported_not_only_the_first(
        self, registry_json: MakeJson
    ) -> None:
        data = registry_json()
        first_rule(data)["tier"] = "bogus"
        nth_rule(data, 1)["override"] = "sometimes"

        message = refused(data)

        assert "(2 problem(s))" in message
        assert "rules[0] (SCR-002): tier must be one of" in message
        assert "rules[1] (TIM-001): override must be one of" in message

    def test_a_long_list_of_faults_is_cut_and_says_how_many_more(
        self, registry_json: MakeJson
    ) -> None:
        data = registry_json()
        data["rules"] = [{"id": f"SCR-{number:03d}"} for number in range(15)]

        message = refused(data)

        assert "(15 problem(s))" in message
        assert message.count("is missing") == 12
        assert message.endswith("; and 3 more")

    def test_faults_up_to_the_cut_are_all_listed_without_a_tail(
        self, registry_json: MakeJson
    ) -> None:
        data = registry_json()
        data["rules"] = [{"id": f"SCR-{number:03d}"} for number in range(12)]

        message = refused(data)

        assert "(12 problem(s))" in message
        assert message.count("is missing") == 12
        assert "more" not in message

    @pytest.mark.parametrize(
        ("edit", "fragment"),
        [
            pytest.param(
                lambda d: d.update(skills=["drama-story"]),
                "TIM-001 is owned by 'drama-shots', which is not among the skills ['drama-story']",
                id="unknown skill",
            ),
            pytest.param(
                lambda d: d.update(families=["social"]),
                "SCR-002 applies to 'narrative', which is not among the families ['social']",
                id="unknown family",
            ),
            pytest.param(
                lambda d: d["rules"].reverse(),
                "rules must be listed in id order; SCR-002 comes after TIM-001",
                id="order",
            ),
            pytest.param(
                lambda d: d["rules"].append(d["rules"][0]),
                "rules must be listed in id order; SCR-002 comes after TIM-001",
                id="repeated rule",
            ),
            pytest.param(
                lambda d: d.update(families=[]),
                "the registry needs at least one entry in families",
                id="no families",
            ),
            pytest.param(
                lambda d: d.update(skills=["Drama Story"]),
                "skills are lower case words joined by dashes",
                id="skill spelling",
            ),
            pytest.param(
                lambda d: d.update(rules=[]), "the registry needs at least one rule", id="no rules"
            ),
        ],
    )
    def test_faults_across_rules_are_found_once_every_rule_reads(
        self, registry_json: MakeJson, edit: Edit, fragment: str
    ) -> None:
        data = registry_json()
        edit(data)

        message = refused(data)

        assert fragment in message
        assert f"{SOURCE} breaks its own rules (1 problem(s))" in message

    def test_the_refusal_is_a_data_file_error_of_the_tools(self, registry_json: MakeJson) -> None:
        data = registry_json()
        data.pop("rules")

        with pytest.raises(DramaError):
            parse_registry(data, SOURCE)


class TestLoadFile:
    def test_a_file_is_read_and_parsed(self, tmp_path: Path, registry_json: MakeJson) -> None:
        path = tmp_path / "rules.json"
        path.write_text(json.dumps(registry_json()), encoding="utf-8")

        assert [rule.id for rule in load_registry(path).rules] == ["SCR-002", "TIM-001"]

    def test_the_shipped_path_sits_in_the_data_folder_beside_the_package(self) -> None:
        assert (DEFAULT_PATH.parent.name, DEFAULT_PATH.name) == ("data", "rules.json")
        assert (DEFAULT_PATH.parent.parent / "src" / "dramakit" / "rules_loader.py").is_file()

    def test_without_a_path_the_shipped_file_is_read(
        self, tmp_path: Path, registry_json: MakeJson, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        shipped = tmp_path / "shipped.json"
        shipped.write_text(json.dumps(registry_json()), encoding="utf-8")
        monkeypatch.setattr("dramakit.rules_loader.DEFAULT_PATH", shipped)

        assert [rule.id for rule in load_registry().rules] == ["SCR-002", "TIM-001"]

    def test_a_missing_file_is_a_data_file_error_naming_it(self, tmp_path: Path) -> None:
        path = tmp_path / "gone.json"

        with pytest.raises(DataFileError, match=re.escape(f"the rules registry not found: {path}")):
            load_registry(path)

    def test_a_file_that_is_not_json_is_a_data_file_error(self, tmp_path: Path) -> None:
        path = tmp_path / "rules.json"
        path.write_text("{not json", encoding="utf-8")

        with pytest.raises(DataFileError, match="is not valid JSON"):
            load_registry(path)

    def test_a_repeated_key_is_refused_rather_than_silently_merged(self, tmp_path: Path) -> None:
        path = tmp_path / "rules.json"
        path.write_text('{"families": [], "families": []}', encoding="utf-8")

        with pytest.raises(DataFileError, match="the key 'families' appears twice"):
            load_registry(path)

    def test_a_file_with_faulty_rules_is_refused_with_its_path(
        self, tmp_path: Path, registry_json: MakeJson
    ) -> None:
        data = registry_json()
        first_rule(data)["tier"] = "bogus"
        path = tmp_path / "rules.json"
        path.write_text(json.dumps(data), encoding="utf-8")

        with pytest.raises(DataFileError, match=re.escape(f"{path} breaks its own rules")):
            load_registry(path)
