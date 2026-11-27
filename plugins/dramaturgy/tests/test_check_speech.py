"""The speech checks as the runner calls them: which are built and at what level they report."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import pytest
from check_docs import declared_in, not_built_in
from dramakit.catalog import Catalog
from dramakit.check_speech import EVALUATORS
from dramakit.rules import Mode, RuleRegistry
from speech_docs import Json, caption, counted, line, narration, overlays, screenplay

Report = dict[str, Any]
CheckPackage = Callable[..., tuple[int, Report, str]]

# A name leaves this set in the commit that ships its check; an empty set means the group is done.
NOT_BUILT: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Fault:
    """An edit to the example package, or a script in its place, that a rule must find."""

    rule: str
    level: tuple[str, str]
    edits: Json = field(default_factory=dict)
    script: str | None = None


# For each built check, a fault in the example and the level and path where it is reported.
FAULTS = [
    pytest.param(
        Fault(
            "SND-001",
            ("error", "narration[1].shot_id"),
            narration(line("One.", ident="a"), line("Two.", ident="b")),
        ),
        id="one segment to a shot",
    ),
    pytest.param(
        Fault(
            "SND-002",
            ("error", "narration[0].speaker_ref"),
            narration(line("Hi.", shot="s02", mode="lip_sync", speaker="narrator")),
        ),
        id="a lip-sync speaker in the shot",
    ),
    pytest.param(
        Fault(
            "SND-003",
            ("error", "narration[0].tts_text"),
            narration(line("[calm] Wait <break/> now.")),
        ),
        id="no SSML",
    ),
    pytest.param(
        Fault("SND-004", ("warning", "narration[0].tts_text"), narration(line("No tags here."))),
        id="the tag count",
    ),
    pytest.param(
        Fault(
            "DLG-008",
            ("warning", "narration[0].tts_text"),
            narration(line(counted(6), shot="s02", mode="lip_sync", speaker="fisherman")),
        ),
        id="the lip-sync budget",
    ),
    pytest.param(
        Fault(
            "TIM-007",
            ("warning", "narration[0].tts_text"),
            narration(line(f"[calm] {counted(13)}")),
        ),
        id="the window of a shot",
    ),
    pytest.param(
        Fault("TIM-008", ("warning", "brief.runtime_s"), narration(line(f"[calm] {counted(50)}"))),
        id="the runtime estimate",
    ),
    pytest.param(
        Fault(
            "DLG-001", ("warning", "harbour-morning.fountain"), {"brief.text_mode": "speech_first"}
        ),
        id="the speech band",
    ),
    pytest.param(
        Fault(
            "DLG-002",
            ("warning", "harbour-morning.fountain"),
            script=screenplay(("ANNA", "Hi."), ("BORIS", "Hey."), ("CARL", "Yo.")),
        ),
        id="the speakers",
    ),
    pytest.param(
        Fault(
            "DLG-003",
            ("warning", "harbour-morning.fountain:7"),
            script=screenplay(("ANNA", "We have to go home."), ("BORIS", "We have to go home.")),
        ),
        id="the repeated phrase",
    ),
    pytest.param(
        Fault(
            "DLG-004",
            ("warning", "harbour-morning.fountain:4"),
            script=screenplay(("ANNA", "We need to talk.")),
        ),
        id="the stock line",
    ),
    pytest.param(
        Fault("SND-006", ("warning", "overlays[0].text"), overlays(caption("x" * 50))),
        id="the subtitle limits",
    ),
    pytest.param(
        Fault("SND-012", ("warning", "narration"), narration()),
        id="a script that speaks and no narration",
    ),
    pytest.param(
        Fault("SND-013", ("warning", "narration[0].speaker_ref"), narration(line("Dawn."))),
        id="a voice-over that names no speaker",
    ),
    pytest.param(
        Fault(
            "SND-014",
            ("warning", "narration[0].text"),
            narration(line("Dawn.", speaker="narrator")),
        ),
        id="a narration text that is no line of the script",
    ),
]


def speech_rule_ids(registry: RuleRegistry) -> set[str]:
    return {rule.id for rule in registry.rules if rule.check.startswith("speech.")}


SPEECH_AND_VOICE = frozenset({"DLG-001", "TIM-008"})
LIP_SYNC = frozenset({"DLG-008", "TIM-007", "TIM-006"})


def found_among(report: Report, rules: frozenset[str]) -> list[str]:
    """The ids of the findings of these rules, each once, in alphabetical order."""
    return sorted({f["rule"] for f in report["findings"] if f["rule"] in rules})


def dense_piece(words: int, family: str, mode: str) -> Json:
    """Arguments for `check_package`: a narrator says `words` words in a piece of 16 s."""
    edits = {
        **narration(line(counted(words))),
        "brief.runtime_s": 16,
        "brief.family": family,
        "brief.text_mode": mode,
    }
    return {"edits": edits, "script": screenplay(("NARRATOR (V.O.)", counted(words)))}


class TestTheBaseline:
    def test_the_checks_the_rules_name_and_the_code_lacks_are_those_listed_here(
        self, shipped_registry: RuleRegistry
    ) -> None:
        assert not_built_in(shipped_registry, "speech") == NOT_BUILT


class TestTheEvaluators:
    def test_the_checks_that_are_built_are_those_the_rules_name_less_the_baseline(
        self, shipped_registry: RuleRegistry
    ) -> None:
        assert set(EVALUATORS) == declared_in(shipped_registry, "speech") - NOT_BUILT

    def test_the_table_cannot_be_changed_at_run_time(self) -> None:
        with pytest.raises(TypeError):
            EVALUATORS["speech.extra"] = lambda subject: []  # type: ignore[index]


class TestAFaultIsReportedAtTheLevelOfItsTier:
    @pytest.mark.parametrize("fault", FAULTS)
    def test_the_finding_stands_where_the_fault_is(
        self, check_package: CheckPackage, fault: Fault
    ) -> None:
        _, report, _ = check_package(fault.edits, script=fault.script)

        found = [(f["severity"], f["path"]) for f in report["findings"] if f["rule"] == fault.rule]
        assert fault.level in found

    @pytest.mark.parametrize("fault", FAULTS)
    def test_the_finding_quotes_the_field_it_read(
        self, check_package: CheckPackage, fault: Fault
    ) -> None:
        _, report, _ = check_package(fault.edits, script=fault.script)

        quotes = [f["quote"] for f in report["findings"] if f["rule"] == fault.rule]
        assert any(fault.level[1] in quote for quote in quotes)

    @pytest.mark.parametrize("fault", FAULTS)
    def test_the_rule_is_among_those_that_ran(
        self, check_package: CheckPackage, fault: Fault
    ) -> None:
        _, report, _ = check_package(fault.edits, script=fault.script)

        assert fault.rule in {entry["rule"] for entry in report["ran"]}

    def test_a_structural_fault_blocks_the_package_and_a_craft_one_does_not(
        self, check_package: CheckPackage
    ) -> None:
        crowded, _, _ = check_package(
            narration(line("[a] One.", ident="a"), line("[a] Two.", ident="b"))
        )
        untagged, _, _ = check_package(narration(line("No tags here.")))

        assert (crowded, untagged) == (1, 0)


class TestOneDefectIsOneFinding:
    """Rules that read one defect two ways: the narrower finding stays, the wider one yields."""

    @pytest.mark.parametrize(
        ("family", "mode", "words", "found"),
        [
            ("social", "visual_first", 48, ["DLG-001"]),
            ("social", "speech_first", 42, ["DLG-001"]),
            ("ad", "balanced", 43, ["DLG-001", "TIM-008"]),
            ("ad", "balanced", 42, ["TIM-008"]),
            ("social", "visual_first", 16, []),
        ],
        ids=[
            "far above a slow band",
            "the band ends where the voice does",
            "the band ends above the voice",
            "inside the band and past the voice",
            "cut to what the band asks for",
        ],
    )
    def test_a_script_too_dense_for_its_band_is_not_also_reported_as_too_long_to_say(
        self, check_package: CheckPackage, family: str, mode: str, words: int, found: list[str]
    ) -> None:
        _, report, _ = check_package(**dense_piece(words, family, mode))

        assert found_among(report, SPEECH_AND_VOICE) == found

    def test_a_long_lip_sync_line_is_reported_by_the_budget_and_not_by_the_voice_speed(
        self, check_package: CheckPackage
    ) -> None:
        edits = narration(line(counted(14), shot="s02", mode="lip_sync", speaker="fisherman"))

        _, report, _ = check_package(edits)

        # TIM-006 belongs to the budget group, which a run can ask for alone, so it stays.
        assert found_among(report, LIP_SYNC) == ["DLG-008", "TIM-006"]

    @pytest.mark.parametrize(("group", "found"), [("speech", ["DLG-008"]), ("budget", ["TIM-006"])])
    def test_each_group_run_alone_still_reports_the_long_lip_sync_line(
        self, check_package: CheckPackage, group: str, found: list[str]
    ) -> None:
        edits = narration(line(counted(14), shot="s02", mode="lip_sync", speaker="fisherman"))

        _, report, _ = check_package(edits, argv=["--group", group])

        assert found_among(report, LIP_SYNC) == found

    @pytest.mark.parametrize(
        ("words", "planned_s"), [(5, 4), (14, 11)], ids=["cut to the budget", "longer shot"]
    )
    def test_the_fix_of_the_lip_sync_budget_leaves_nothing_of_the_three(
        self, check_package: CheckPackage, words: int, planned_s: int
    ) -> None:
        edits = {
            **narration(line(counted(words), shot="s02", mode="lip_sync", speaker="fisherman")),
            "shots[1].planned_s": planned_s,
        }

        _, report, _ = check_package(edits)

        assert found_among(report, LIP_SYNC) == []


class TestTheRulesThatYieldHoldWhereTheirKeepersDo:
    """The checks that yield assume this of the rules in data/rules.json; a change fails here."""

    @pytest.mark.parametrize(
        ("keeper", "yielding"), [("DLG-001", "TIM-008"), ("DLG-008", "TIM-007")]
    )
    def test_both_rules_are_written_for_the_same_language(
        self, shipped_registry: RuleRegistry, keeper: str, yielding: str
    ) -> None:
        by_id = {rule.id: rule for rule in shipped_registry.rules}

        assert by_id[keeper].binds.language == by_id[yielding].binds.language == "en"

    @pytest.mark.parametrize("keeper", ["DLG-001", "DLG-008"])
    def test_a_keeping_rule_holds_for_every_mode_but_footage(
        self, shipped_registry: RuleRegistry, keeper: str
    ) -> None:
        by_id = {rule.id: rule for rule in shipped_registry.rules}

        assert set(by_id[keeper].modes) == set(Mode) - {Mode.FOOTAGE}

    def test_the_lip_sync_budget_is_bound_to_the_generators_that_speak(
        self, shipped_registry: RuleRegistry, shipped_catalog: Catalog
    ) -> None:
        # A generator that starts to speak needs a budget measured on it before it is let in.
        by_id = {rule.id: rule for rule in shipped_registry.rules}
        speaking = {
            generator.name
            for generator in shipped_catalog.profiles.generators
            if generator.speech_audio
        }

        assert speaking == {by_id["DLG-008"].binds.model}


class TestTheExamples:
    # The kitchen example is vertical with a voice-over and plans no caption (SND-020); the
    # test gives it the one caption that SND-020 asks for.
    @pytest.mark.parametrize(
        ("base", "edits"),
        [
            ("harbour", {}),
            (
                "kitchen",
                overlays(caption("Six weeks, one wall, no regrets.", ident="cap_f03", shot="f03")),
            ),
        ],
    )
    def test_no_speech_rule_finds_a_fault_in_an_example(
        self, check_package: CheckPackage, shipped_registry: RuleRegistry, base: str, edits: Json
    ) -> None:
        _, report, _ = check_package(edits, base=base)

        found = {f["rule"] for f in report["findings"]} & speech_rule_ids(shipped_registry)
        assert found == set()


class TestTheScopeOfTheRules:
    @pytest.mark.parametrize("rule", ["SND-002", "DLG-008"])
    def test_a_footage_brief_does_not_run_the_lip_sync_checks(
        self, check_package: CheckPackage, rule: str
    ) -> None:
        _, report, _ = check_package(base="kitchen")

        assert rule not in {entry["rule"] for entry in report["ran"]}

    def test_a_brief_that_names_another_voice_skips_the_checks_bound_to_eleven_v3(
        self, check_package: CheckPackage
    ) -> None:
        _, report, _ = check_package({"brief.voice_profile": "other_voice@1"})

        skipped = {entry["rule"]: entry["reason"] for entry in report["skipped"]}
        assert skipped["SND-003"] == (
            "bound to the voice profile eleven_v3; the brief uses other_voice"
        )
        assert {"SND-003", "SND-004"} <= set(skipped)

    def test_a_brief_in_another_language_skips_the_checks_bound_to_english(
        self, check_package: CheckPackage
    ) -> None:
        _, report, _ = check_package({"brief.language": "ru"})

        skipped = {entry["rule"]: entry["reason"] for entry in report["skipped"]}
        english = {"DLG-001", "DLG-004", "DLG-008", "SND-004", "SND-006", "TIM-007", "TIM-008"}
        assert {rule: skipped.get(rule) for rule in english} == dict.fromkeys(
            english, "bound to the language en; the brief is written in ru"
        )

    def test_the_checks_that_read_any_language_still_run_in_another_one(
        self, check_package: CheckPackage
    ) -> None:
        _, report, _ = check_package({"brief.language": "ru"})

        ran = {entry["rule"] for entry in report["ran"]}
        assert {"DLG-002", "DLG-003", "SND-001", "SND-003"} <= ran
