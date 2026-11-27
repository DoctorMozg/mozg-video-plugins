"""The rules registry: tiers and their ceilings, evidence, rule consistency and the queries."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime, timedelta

import pytest
from dramakit.evidence import Binds, Evidence, EvidenceKind
from dramakit.findings import FixKind, Issue, Severity, Status, Waiver, WaiverBy
from dramakit.freshness import Freshness
from dramakit.rules import (
    AREAS,
    Mode,
    Override,
    RaisedOn,
    Rule,
    RuleQuery,
    RuleRegistry,
    Tier,
)

MakeEvidence = Callable[..., Evidence]
MakeRule = Callable[..., Rule]
MakeRegistry = Callable[..., RuleRegistry]

WAIVER = Waiver("the user wants the long shot", "2026-10-19")
USER_WAIVER = Waiver("the user wants the long shot", "2026-10-19", WaiverBy.USER)
ON_H3 = (RaisedOn("h3-max", Severity.ERROR),)


@pytest.fixture
def raised(make_rule: MakeRule) -> Rule:
    """A craft rule a script checks, raised to an error on one generator profile."""
    return make_rule(tier=Tier.CRAFT, check="ledger.style_words", raised_on=ON_H3)


class TestVocabulary:
    def test_the_tiers_are_the_four_of_the_design(self) -> None:
        assert [tier.value for tier in Tier] == [
            "structural_invariant",
            "reviewed_invariant",
            "craft_default",
            "taste_option",
        ]

    @pytest.mark.parametrize(
        ("tier", "ceiling"),
        [
            (Tier.STRUCTURAL, Severity.ERROR),
            (Tier.REVIEWED, Severity.ERROR),
            (Tier.CRAFT, Severity.WARNING),
            (Tier.TASTE, Severity.INFO),
        ],
    )
    def test_each_tier_has_the_ceiling_of_what_it_may_block(
        self, tier: Tier, ceiling: Severity
    ) -> None:
        assert tier.ceiling is ceiling

    def test_the_areas_are_the_seven_prefixes_of_the_design_and_the_canon(self) -> None:
        assert AREAS == {
            "SCR": "script",
            "CHR": "character",
            "DLG": "dialogue",
            "SHT": "shot",
            "TIM": "timing",
            "SND": "sound",
            "PKG": "package",
            "CAN": "canon",
        }

    def test_the_evidence_kinds_and_modes(self) -> None:
        assert [kind.value for kind in EvidenceKind] == [
            "measured",
            "community",
            "vendor",
            "theory",
            "definition",
        ]
        assert [mode.value for mode in Mode] == ["generated", "footage", "mixed"]
        assert [override.value for override in Override] == ["with_reason", "never"]


class TestEvidence:
    @pytest.mark.parametrize(
        ("age_days", "expected"),
        [
            (0, Freshness.FRESH),
            (90, Freshness.FRESH),
            (91, Freshness.STALE),
            (-1, Freshness.FUTURE),
        ],
    )
    def test_freshness_counts_days_since_verification(
        self, make_evidence: MakeEvidence, today: date, age_days: int, expected: Freshness
    ) -> None:
        evidence = make_evidence(verified_on=today - timedelta(days=age_days))

        assert evidence.freshness(today) is expected

    def test_an_entry_never_verified_is_untested(
        self, make_evidence: MakeEvidence, today: date
    ) -> None:
        assert make_evidence(verified_on=None).freshness(today) is Freshness.UNTESTED

    @pytest.mark.parametrize("n", [None, 1, 14, 57])
    def test_a_sample_size_is_a_positive_whole_number_or_unknown(
        self, make_evidence: MakeEvidence, n: int | None
    ) -> None:
        assert make_evidence(n=n).n == n

    @pytest.mark.parametrize("n", [0, -3, 2.5, True, "14"])
    def test_any_other_sample_size_is_refused(self, make_evidence: MakeEvidence, n: object) -> None:
        with pytest.raises(ValueError, match="the sample size of an evidence entry"):
            make_evidence(n=n)

    @pytest.mark.parametrize(
        ("field", "label"),
        [
            ("source", "the source of an evidence entry"),
            ("population", "the population of an evidence entry"),
            ("note", "the note of an evidence entry"),
        ],
    )
    @pytest.mark.parametrize("blank", ["", "  ", "\n"])
    def test_texts_cannot_be_blank(
        self, make_evidence: MakeEvidence, field: str, label: str, blank: str
    ) -> None:
        with pytest.raises(ValueError, match=f"{label} must be a non-empty text"):
            make_evidence(**{field: blank})

    @pytest.mark.parametrize(
        "day", ["2026-10-19", datetime(2026, 10, 19), 20261019], ids=["text", "datetime", "number"]
    )
    def test_the_day_must_be_a_date_and_nothing_else(
        self, make_evidence: MakeEvidence, day: object
    ) -> None:
        with pytest.raises(ValueError, match="verified_on must be a date or None"):
            make_evidence(verified_on=day)

    def test_the_note_is_optional(self, make_evidence: MakeEvidence) -> None:
        assert make_evidence().note is None
        assert make_evidence(note="compliance, not quality").note == "compliance, not quality"

    def test_a_measured_entry_must_give_its_sample_size(self, make_evidence: MakeEvidence) -> None:
        with pytest.raises(ValueError, match="a measured evidence entry must give its sample size"):
            make_evidence(kind=EvidenceKind.MEASURED, n=None)

    def test_a_measured_entry_with_a_sample_size_is_fine(self, make_evidence: MakeEvidence) -> None:
        assert make_evidence(kind=EvidenceKind.MEASURED, n=9).n == 9

    @pytest.mark.parametrize("kind", [kind for kind in EvidenceKind if kind.value != "measured"])
    def test_other_kinds_may_leave_the_sample_size_open(
        self, make_evidence: MakeEvidence, kind: EvidenceKind
    ) -> None:
        assert make_evidence(kind=kind, n=None).n is None

    def test_an_entry_is_written_as_the_registry_file_writes_it(
        self, make_evidence: MakeEvidence
    ) -> None:
        entry = make_evidence(kind=EvidenceKind.MEASURED, n=14, note="one voice")

        assert entry.as_dict() == {
            "kind": "measured",
            "source": "contracts/production-package/schema.json",
            "population": "every package",
            "n": 14,
            "verified_on": "2026-10-19",
            "note": "one voice",
        }

    def test_an_open_day_is_written_as_null_and_a_missing_note_is_left_out(
        self, make_evidence: MakeEvidence
    ) -> None:
        data = make_evidence(verified_on=None).as_dict()

        assert data["verified_on"] is None
        assert "note" not in data


class TestBinds:
    def test_nothing_is_bound_by_default(self) -> None:
        assert (Binds().model, Binds().language, Binds().voice) == (None, None, None)

    def test_a_binding_keeps_what_it_was_given(self) -> None:
        binds = Binds(model="eleven_v3", language="en", voice="narrator")

        assert (binds.model, binds.language, binds.voice) == ("eleven_v3", "en", "narrator")

    @pytest.mark.parametrize("field", ["model", "language", "voice"])
    @pytest.mark.parametrize("blank", ["", " "])
    def test_a_given_binding_cannot_be_blank(self, field: str, blank: str) -> None:
        with pytest.raises(ValueError, match=f"the {field} of a binding must be a non-empty"):
            Binds(**{field: blank})

    @pytest.mark.parametrize(
        ("binds", "written"),
        [
            (Binds(), {}),
            (Binds(model="eleven_v3"), {"model": "eleven_v3"}),
            (Binds(language="en", voice="narrator"), {"language": "en", "voice": "narrator"}),
            (
                Binds(model="eleven_v3", language="en", voice="narrator"),
                {"model": "eleven_v3", "language": "en", "voice": "narrator"},
            ),
        ],
    )
    def test_only_what_is_set_is_written(self, binds: Binds, written: dict[str, str]) -> None:
        assert binds.as_dict() == written


class TestRuleIds:
    @pytest.mark.parametrize("rule_id", ["SCR-001", "CHR-999", "DLG-010", "SHT-004", "PKG-000"])
    def test_an_area_prefix_and_three_digits_is_an_id(
        self, make_rule: MakeRule, rule_id: str
    ) -> None:
        assert make_rule(id=rule_id).id == rule_id

    @pytest.mark.parametrize(
        "rule_id",
        [
            "",
            "scr-001",
            "SCR-01",
            "SCR-0001",
            "XYZ-001",
            " SCR-001",
            "SCR-001 ",
            "SCR_001",
            "SCR-00a",
            "-001",
        ],
        ids=[
            "empty",
            "lower case",
            "two digits",
            "four digits",
            "unknown area",
            "leading space",
            "trailing space",
            "underscore",
            "letter",
            "no area",
        ],
    )
    def test_anything_else_is_refused(self, make_rule: MakeRule, rule_id: str) -> None:
        message = f"a rule id is an area prefix and three digits, such as TIM-004; got {rule_id!r}"

        with pytest.raises(ValueError, match=re.escape(message)):
            make_rule(id=rule_id)

    @pytest.mark.parametrize(
        ("rule_id", "area"), [("SCR-001", "script"), ("TIM-004", "timing"), ("PKG-009", "package")]
    )
    def test_the_prefix_names_the_area(self, make_rule: MakeRule, rule_id: str, area: str) -> None:
        assert make_rule(id=rule_id).area == area


class TestRuleStatement:
    @pytest.mark.parametrize("blank", ["", "   ", "\n"])
    def test_a_statement_cannot_be_blank(self, make_rule: MakeRule, blank: str) -> None:
        with pytest.raises(ValueError, match="the statement of TIM-001 must be a non-empty text"):
            make_rule(statement=blank)

    @pytest.mark.parametrize(
        "statement",
        ["two\nlines", "double  space", " padded", "padded ", "tab\there"],
        ids=["newline", "double space", "leading", "trailing", "tab"],
    )
    def test_a_statement_is_one_clean_line(self, make_rule: MakeRule, statement: str) -> None:
        with pytest.raises(ValueError, match="statement of TIM-001 must be a single clean line"):
            make_rule(statement=statement)

    @pytest.mark.parametrize("blank", ["", " "])
    def test_a_rule_needs_an_owning_skill(self, make_rule: MakeRule, blank: str) -> None:
        with pytest.raises(ValueError, match="the owning skill of TIM-001 must be a non-empty"):
            make_rule(skill=blank)


class TestRuleCheck:
    @pytest.mark.parametrize(
        "check", ["budget.scene_sum", "a.b", "speech.band_2", "fountain.parses", "scene_sum.over"]
    )
    def test_a_group_and_a_name_make_a_check(self, make_rule: MakeRule, check: str) -> None:
        assert make_rule(check=check).check == check

    @pytest.mark.parametrize(
        "check",
        [
            "",
            "Budget.scene",
            "budget",
            "budget.",
            ".scene",
            "budget.scene.sum",
            "budget.1scene",
            "1budget.scene",
            "budget scene",
            "reviewer ",
            "REVIEWER",
            "None",
        ],
    )
    def test_any_other_spelling_is_refused(self, make_rule: MakeRule, check: str) -> None:
        with pytest.raises(ValueError, match=r"the check of TIM-001 is a name like group\.check"):
            make_rule(tier=Tier.CRAFT, check=check)

    @pytest.mark.parametrize("check", ["reviewer", "none"])
    @pytest.mark.parametrize("tier", [Tier.REVIEWED, Tier.CRAFT, Tier.TASTE])
    def test_a_reviewer_or_no_check_is_fine_below_the_structural_tier(
        self, make_rule: MakeRule, tier: Tier, check: str
    ) -> None:
        assert make_rule(tier=tier, check=check).check == check

    @pytest.mark.parametrize("check", ["reviewer", "none"])
    def test_a_structural_rule_needs_a_check_that_a_script_runs(
        self, make_rule: MakeRule, check: str
    ) -> None:
        with pytest.raises(ValueError, match="TIM-001 is a structural invariant, so a script"):
            make_rule(tier=Tier.STRUCTURAL, check=check)

    @pytest.mark.parametrize(
        ("check", "runnable"),
        [("budget.scene_sum", True), ("reviewer", False), ("none", False)],
    )
    def test_only_a_named_check_is_run_by_a_script(
        self, make_rule: MakeRule, check: str, runnable: bool
    ) -> None:
        assert make_rule(tier=Tier.CRAFT, check=check).runnable is runnable


class TestRuleOverride:
    @pytest.mark.parametrize("override", list(Override))
    @pytest.mark.parametrize("tier", [Tier.STRUCTURAL, Tier.REVIEWED])
    def test_an_invariant_may_or_may_not_allow_an_override(
        self, make_rule: MakeRule, tier: Tier, override: Override
    ) -> None:
        assert make_rule(tier=tier, override=override).override is override

    @pytest.mark.parametrize("tier", [Tier.CRAFT, Tier.TASTE])
    def test_a_default_or_an_option_is_always_overridable_with_a_reason(
        self, make_rule: MakeRule, tier: Tier
    ) -> None:
        assert make_rule(tier=tier, override=Override.WITH_REASON).override is Override.WITH_REASON

    @pytest.mark.parametrize("tier", [Tier.CRAFT, Tier.TASTE])
    def test_never_contradicts_those_tiers(self, make_rule: MakeRule, tier: Tier) -> None:
        with pytest.raises(
            ValueError, match=f"TIM-001 is a {tier.value}, which the writer can always"
        ):
            make_rule(tier=tier, override=Override.NEVER)


class TestRuleEvaluator:
    def test_a_rule_names_no_evaluator_unless_it_is_told_to(self, make_rule: MakeRule) -> None:
        assert make_rule(tier=Tier.CRAFT, check="reviewer").evaluator is None

    @pytest.mark.parametrize("evaluator", ["general", "pacing", "theme-tone", "generator-linter"])
    @pytest.mark.parametrize("tier", [Tier.REVIEWED, Tier.CRAFT, Tier.TASTE])
    def test_a_rule_a_reviewer_decides_may_name_the_pass_that_judges_it(
        self, make_rule: MakeRule, tier: Tier, evaluator: str
    ) -> None:
        assert make_rule(tier=tier, check="reviewer", evaluator=evaluator).evaluator == evaluator

    @pytest.mark.parametrize("check", ["budget.scene_sum", "none"])
    def test_a_rule_that_no_reviewer_decides_has_no_pass_to_name(
        self, make_rule: MakeRule, check: str
    ) -> None:
        with pytest.raises(ValueError, match=r"TIM-001 has the check .*, so no review pass judges"):
            make_rule(tier=Tier.CRAFT, check=check, evaluator="pacing")

    @pytest.mark.parametrize(
        "evaluator", ["", "Pacing", "theme tone", "theme_tone", "1pacing", " pacing", 7]
    )
    def test_an_evaluator_is_a_lower_case_word_joined_by_dashes(
        self, make_rule: MakeRule, evaluator: object
    ) -> None:
        with pytest.raises(ValueError, match="the evaluator of TIM-001 is a lower case word"):
            make_rule(tier=Tier.CRAFT, check="reviewer", evaluator=evaluator)


class TestRuleIdleWhenEmpty:
    def test_a_rule_idles_on_no_part_unless_it_is_told_to(self, make_rule: MakeRule) -> None:
        assert make_rule(tier=Tier.CRAFT, check="reviewer").idle_when_empty == ()

    def test_a_judged_rule_may_name_the_parts_it_reads_as_a_tuple(
        self, make_rule: MakeRule
    ) -> None:
        rule = make_rule(tier=Tier.CRAFT, check="reviewer", idle_when_empty=["narration"])

        assert rule.idle_when_empty == ("narration",)

    @pytest.mark.parametrize("check", ["budget.scene_sum", "none"])
    def test_a_rule_that_no_reviewer_decides_names_no_part(
        self, make_rule: MakeRule, check: str
    ) -> None:
        with pytest.raises(ValueError, match=r"TIM-001 has the check .*, so its check reads"):
            make_rule(tier=Tier.CRAFT, check=check, idle_when_empty=("narration",))

    def test_a_part_named_twice_is_refused(self, make_rule: MakeRule) -> None:
        with pytest.raises(ValueError, match="idle_when_empty of TIM-001 lists the same entry"):
            make_rule(tier=Tier.CRAFT, check="reviewer", idle_when_empty=("narration",) * 2)


class TestRuleRaisedOn:
    def test_a_rule_is_raised_on_no_profile_unless_it_is_told_to(self, make_rule: MakeRule) -> None:
        rule = make_rule(tier=Tier.CRAFT)

        assert rule.raised_on == ()
        assert rule.ceiling_on("h3-max") is Severity.WARNING

    def test_the_profiles_given_as_a_list_are_kept_as_a_tuple(self, make_rule: MakeRule) -> None:
        rule = make_rule(tier=Tier.CRAFT, check="ledger.style_words", raised_on=list(ON_H3))

        assert rule.raised_on == ON_H3

    @pytest.mark.parametrize(
        ("profile", "ceiling"),
        [
            ("h3-max", Severity.ERROR),
            ("seedance-2.5", Severity.WARNING),
            ("h3", Severity.WARNING),
            (None, Severity.WARNING),
        ],
    )
    def test_the_ceiling_is_raised_on_the_named_profile_only(
        self, raised: Rule, profile: str | None, ceiling: Severity
    ) -> None:
        assert raised.ceiling_on(profile) is ceiling

    def test_a_taste_rule_may_be_raised_to_a_warning_or_an_error(self, make_rule: MakeRule) -> None:
        rule = make_rule(
            tier=Tier.TASTE,
            check="ledger.style_words",
            raised_on=(RaisedOn("h3-max", Severity.ERROR), RaisedOn("h3", Severity.WARNING)),
        )

        assert (rule.ceiling_on("h3-max"), rule.ceiling_on("h3")) == (
            Severity.ERROR,
            Severity.WARNING,
        )

    @pytest.mark.parametrize("check", ["reviewer", "none"])
    def test_a_rule_no_script_checks_is_not_raised(self, make_rule: MakeRule, check: str) -> None:
        with pytest.raises(ValueError, match="only a rule a script checks names raised_on"):
            make_rule(tier=Tier.CRAFT, check=check, raised_on=ON_H3)

    @pytest.mark.parametrize(
        ("tier", "severity"),
        [
            (Tier.CRAFT, Severity.WARNING),
            (Tier.CRAFT, Severity.INFO),
            (Tier.TASTE, Severity.INFO),
            (Tier.STRUCTURAL, Severity.ERROR),
        ],
    )
    def test_a_severity_no_harsher_than_the_tier_gives_is_refused(
        self, make_rule: MakeRule, tier: Tier, severity: Severity
    ) -> None:
        message = f"raised_on names only a harsher severity, not {severity.value} on h3-max"

        with pytest.raises(ValueError, match=re.escape(message)):
            make_rule(
                tier=tier, check="ledger.style_words", raised_on=(RaisedOn("h3-max", severity),)
            )

    def test_a_profile_named_twice_is_refused(self, make_rule: MakeRule) -> None:
        with pytest.raises(ValueError, match="raised_on of TIM-001 lists the same entry"):
            make_rule(
                tier=Tier.CRAFT,
                check="ledger.style_words",
                raised_on=(RaisedOn("h3-max", Severity.ERROR),) * 2,
            )

    def test_a_rule_bound_to_one_model_is_raised_on_that_model_only(
        self, make_rule: MakeRule
    ) -> None:
        bound = make_rule(
            tier=Tier.CRAFT,
            check="ledger.style_words",
            binds=Binds(model="h3-max"),
            raised_on=ON_H3,
        )

        assert bound.ceiling_on("h3-max") is Severity.ERROR
        message = "bound to the generator profile seedance-2.5, so it never runs on h3-max"
        with pytest.raises(ValueError, match=re.escape(message)):
            make_rule(
                tier=Tier.CRAFT,
                check="ledger.style_words",
                binds=Binds(model="seedance-2.5"),
                raised_on=ON_H3,
            )

    @pytest.mark.parametrize("name", ["", "H3-Max", "h3-max@1", " h3", "-h3", 3])
    def test_a_profile_is_named_by_its_name_alone(self, name: object) -> None:
        with pytest.raises(ValueError, match="names a generator profile without its revision"):
            RaisedOn(name, Severity.ERROR)  # type: ignore[arg-type]

    def test_a_severity_written_as_text_is_refused(self) -> None:
        with pytest.raises(ValueError, match="the severity on h3-max must be a Severity"):
            RaisedOn("h3-max", "error")  # type: ignore[arg-type]


class TestRuleEvidenceAndScope:
    def test_a_rule_needs_evidence_or_data_to_rest_on(self, make_rule: MakeRule) -> None:
        with pytest.raises(
            ValueError, match="TIM-001 needs at least one evidence entry, or data to rest on"
        ):
            make_rule(evidence=())

    def test_a_rule_that_rests_on_data_needs_no_evidence_of_its_own(
        self, make_rule: MakeRule
    ) -> None:
        rule = make_rule(evidence=(), rests_on=("rate:density.features",))

        assert (rule.evidence, rule.rests_on) == ((), ("rate:density.features",))

    def test_evidence_given_as_a_list_is_kept_as_a_tuple(
        self, make_rule: MakeRule, make_evidence: MakeEvidence
    ) -> None:
        entries = [make_evidence()]
        rule = make_rule(evidence=entries)
        entries.append(make_evidence(source="other"))

        assert len(rule.evidence) == 1

    def test_scope_lists_default_to_empty_which_means_everything(self, make_rule: MakeRule) -> None:
        rule = make_rule()

        assert (rule.applies_to, rule.modes, rule.binds, rule.rests_on) == ((), (), Binds(), ())

    def test_a_scope_listing_the_same_entry_twice_is_refused(self, make_rule: MakeRule) -> None:
        with pytest.raises(ValueError, match="applies_to of TIM-001 lists the same entry twice"):
            make_rule(applies_to=("social", "social"))
        with pytest.raises(ValueError, match="modes of TIM-001 lists the same entry twice"):
            make_rule(modes=(Mode.FOOTAGE, Mode.FOOTAGE))

    def test_what_a_rule_rests_on_given_as_a_list_is_kept_as_a_tuple(
        self, make_rule: MakeRule
    ) -> None:
        names = ["rate:density.features", "family:hook_deadline"]
        rule = make_rule(rests_on=names)
        names.append("profile:seedance-2.5/window")

        assert rule.rests_on == ("rate:density.features", "family:hook_deadline")

    def test_a_reference_listed_twice_is_refused(self, make_rule: MakeRule) -> None:
        with pytest.raises(ValueError, match="rests_on of TIM-001 lists the same entry twice"):
            make_rule(rests_on=("rate:tempo.eleven_v3", "rate:tempo.eleven_v3"))

    @pytest.mark.parametrize(
        "reference",
        [
            "rate:density.features",
            "rate:speed.elevenlabs_setting",
            "family:hook_deadline",
            "profile:seedance-2.5/window",
            "profile:eleven_v3/audio_tags",
            "profile:seedance-2.5/clip_4s",
            "names:llm_defaults.en",
            "names:llm_defaults.en/story_prompts",
        ],
    )
    def test_a_reference_is_a_kind_and_an_id(self, make_rule: MakeRule, reference: str) -> None:
        assert make_rule(rests_on=(reference,)).rests_on == (reference,)

    @pytest.mark.parametrize(
        "reference",
        [
            "density.features",
            "rate:",
            "rate:Density.features",
            "rates:density.features",
            "rate: density.features",
            "family:hook deadline",
            "profile:seedance-2.5/Window",
            "profile:seedance-2.5/window/size",
            "model:seedance-2.5",
            "name:llm_defaults.en",
            "names:LLM_defaults.en",
            "",
        ],
    )
    def test_any_other_spelling_of_a_reference_is_refused(
        self, make_rule: MakeRule, reference: str
    ) -> None:
        with pytest.raises(ValueError, match="rests_on of TIM-001 names data as kind:id"):
            make_rule(rests_on=(reference,))

    @pytest.mark.parametrize(
        ("applies_to", "family", "expected"),
        [
            ((), "narrative", True),
            (("narrative",), "narrative", True),
            (("narrative", "ad"), "ad", True),
            (("narrative",), "social", False),
        ],
    )
    def test_a_rule_covers_the_families_it_lists_or_all_when_it_lists_none(
        self, make_rule: MakeRule, applies_to: tuple[str, ...], family: str, expected: bool
    ) -> None:
        assert make_rule(applies_to=applies_to).covers_family(family) is expected

    @pytest.mark.parametrize(
        ("modes", "mode", "expected"),
        [
            ((), Mode.FOOTAGE, True),
            ((Mode.FOOTAGE,), Mode.FOOTAGE, True),
            ((Mode.FOOTAGE, Mode.MIXED), Mode.MIXED, True),
            ((Mode.FOOTAGE,), Mode.GENERATED, False),
        ],
    )
    def test_a_rule_covers_the_modes_it_lists_or_all_when_it_lists_none(
        self, make_rule: MakeRule, modes: tuple[Mode, ...], mode: Mode, expected: bool
    ) -> None:
        assert make_rule(modes=modes).covers_mode(mode) is expected


class TestRuleAsDict:
    def test_a_rule_without_scope_or_binding_is_written_without_them(
        self, make_rule: MakeRule
    ) -> None:
        data = make_rule().as_dict()

        assert list(data) == ["id", "tier", "statement", "check", "skill", "override", "evidence"]

    def test_scope_and_binding_are_written_in_file_order(self, make_rule: MakeRule) -> None:
        rule = make_rule(
            applies_to=("narrative",), modes=(Mode.GENERATED, Mode.MIXED), binds=Binds(model="m")
        )

        data = rule.as_dict()

        assert list(data) == [
            "id",
            "tier",
            "statement",
            "check",
            "skill",
            "override",
            "applies_to",
            "modes",
            "binds",
            "evidence",
        ]
        assert (data["applies_to"], data["modes"], data["binds"]) == (
            ["narrative"],
            ["generated", "mixed"],
            {"model": "m"},
        )

    def test_the_evaluator_is_written_between_the_override_and_the_scope(
        self, make_rule: MakeRule
    ) -> None:
        rule = make_rule(
            tier=Tier.CRAFT, check="reviewer", evaluator="pacing", applies_to=("narrative",)
        )

        data = rule.as_dict()

        assert list(data)[5:8] == ["override", "evaluator", "applies_to"]
        assert data["evaluator"] == "pacing"

    def test_what_a_rule_rests_on_is_written_between_the_binding_and_the_evidence(
        self, make_rule: MakeRule
    ) -> None:
        rule = make_rule(binds=Binds(model="m"), rests_on=("rate:tempo.eleven_v3",))

        data = rule.as_dict()

        assert list(data)[-3:] == ["binds", "rests_on", "evidence"]
        assert data["rests_on"] == ["rate:tempo.eleven_v3"]

    def test_the_parts_a_rule_idles_on_are_written_just_before_the_evidence(
        self, make_rule: MakeRule
    ) -> None:
        rule = make_rule(
            tier=Tier.CRAFT,
            check="reviewer",
            rests_on=("rate:tempo.eleven_v3",),
            idle_when_empty=("narration", "overlays"),
        )

        data = rule.as_dict()

        assert list(data)[-3:] == ["rests_on", "idle_when_empty", "evidence"]
        assert data["idle_when_empty"] == ["narration", "overlays"]

    def test_the_raised_profiles_are_written_after_the_binding_as_names_and_severities(
        self, make_rule: MakeRule
    ) -> None:
        rule = make_rule(
            tier=Tier.TASTE,
            check="ledger.style_words",
            binds=Binds(language="en"),
            raised_on=(RaisedOn("h3-max", Severity.ERROR), RaisedOn("h3", Severity.WARNING)),
            rests_on=("rate:tempo.eleven_v3",),
        )

        data = rule.as_dict()

        assert list(data)[-4:] == ["binds", "raised_on", "rests_on", "evidence"]
        assert data["raised_on"] == {"h3-max": "error", "h3": "warning"}

    def test_tier_and_override_are_written_by_value(self, make_rule: MakeRule) -> None:
        data = make_rule().as_dict()

        assert (data["tier"], data["override"]) == ("structural_invariant", "never")

    def test_every_evidence_entry_is_written(
        self, make_rule: MakeRule, make_evidence: MakeEvidence
    ) -> None:
        rule = make_rule(evidence=(make_evidence(), make_evidence(source="another source")))

        data = rule.as_dict()

        assert isinstance(data["evidence"], list)
        assert [entry["source"] for entry in data["evidence"]] == [
            "contracts/production-package/schema.json",
            "another source",
        ]


class TestRuleFinding:
    @pytest.mark.parametrize(
        ("tier", "severity"),
        [
            (Tier.STRUCTURAL, Severity.ERROR),
            (Tier.REVIEWED, Severity.ERROR),
            (Tier.CRAFT, Severity.WARNING),
            (Tier.TASTE, Severity.INFO),
        ],
    )
    def test_a_finding_takes_the_ceiling_of_the_tier_unless_told_otherwise(
        self, make_rule: MakeRule, tier: Tier, severity: Severity
    ) -> None:
        finding = make_rule(tier=tier).finding("too long", "scene sc1: 9 s against 8 s")

        assert finding.severity is severity

    @pytest.mark.parametrize(
        ("tier", "severity"),
        [
            (Tier.STRUCTURAL, Severity.INFO),
            (Tier.STRUCTURAL, Severity.WARNING),
            (Tier.CRAFT, Severity.INFO),
            (Tier.CRAFT, Severity.WARNING),
            (Tier.TASTE, Severity.INFO),
        ],
    )
    def test_a_milder_severity_than_the_ceiling_is_allowed(
        self, make_rule: MakeRule, tier: Tier, severity: Severity
    ) -> None:
        assert make_rule(tier=tier).finding("m", "q", severity).severity is severity

    @pytest.mark.parametrize(
        ("tier", "severity", "ceiling"),
        [
            (Tier.CRAFT, Severity.ERROR, "warning"),
            (Tier.TASTE, Severity.ERROR, "info"),
            (Tier.TASTE, Severity.WARNING, "info"),
        ],
    )
    def test_a_harsher_severity_than_the_ceiling_is_refused(
        self, make_rule: MakeRule, tier: Tier, severity: Severity, ceiling: str
    ) -> None:
        message = f"so a finding of it is {ceiling} at most, not {severity.value}"

        with pytest.raises(ValueError, match=re.escape(message)):
            make_rule(tier=tier).finding("m", "q", severity)

    @pytest.mark.parametrize(
        ("profile", "severity"),
        [("h3-max", Severity.ERROR), ("seedance-2.5", Severity.WARNING), (None, Severity.WARNING)],
    )
    def test_a_raised_rule_takes_the_ceiling_on_the_profile(
        self, raised: Rule, profile: str | None, severity: Severity
    ) -> None:
        finding = raised.finding("m", "q", profile=profile)

        assert (finding.severity, finding.tier) == (severity, "craft_default")

    def test_a_milder_severity_stays_allowed_on_a_raised_profile(self, raised: Rule) -> None:
        assert raised.finding("m", "q", Severity.WARNING, profile="h3-max").severity is (
            Severity.WARNING
        )

    def test_the_raise_does_not_reach_another_profile(self, raised: Rule) -> None:
        message = "so a finding of it is warning at most on seedance-2.5, not error"

        with pytest.raises(ValueError, match=re.escape(message)):
            raised.finding("m", "q", Severity.ERROR, profile="seedance-2.5")

    def test_the_finding_carries_the_rule_and_its_owner(self, make_rule: MakeRule) -> None:
        finding = make_rule(id="SHT-004", tier=Tier.CRAFT, skill="drama-story").finding(
            "too many beats", "shots[2]"
        )

        assert (finding.rule, finding.tier, finding.skill) == (
            "SHT-004",
            "craft_default",
            "drama-story",
        )
        assert (finding.message, finding.quote) == ("too many beats", "shots[2]")
        assert finding.path is None
        assert finding.fix_kind is None

    @pytest.mark.parametrize(
        ("check", "status"),
        [
            ("budget.scene_sum", Status.VERIFIED),
            ("reviewer", Status.UNVERIFIED),
            ("none", Status.UNVERIFIED),
        ],
    )
    def test_a_script_finding_is_verified_and_a_reviewer_one_is_not_yet(
        self, make_rule: MakeRule, check: str, status: Status
    ) -> None:
        assert make_rule(tier=Tier.CRAFT, check=check).finding("m", "q").status is status

    @pytest.mark.parametrize("blank", ["", " "])
    def test_a_finding_without_a_message_or_a_quote_is_refused(
        self, make_rule: MakeRule, blank: str
    ) -> None:
        with pytest.raises(ValueError, match="the message of a finding"):
            make_rule().finding(blank, "q")
        with pytest.raises(ValueError, match="the quote of a finding"):
            make_rule().finding("m", blank)


class TestRuleFindingOfIssue:
    ISSUE = Issue(
        "script.fountain:12",
        "a note is left",
        "scene text holds no note",
        FixKind.CREATIVE,
        "move it",
    )

    def test_the_finding_keeps_what_the_issue_found(self, make_rule: MakeRule) -> None:
        finding = make_rule(tier=Tier.CRAFT, skill="drama-story").finding_of(self.ISSUE)

        assert (finding.message, finding.quote) == ("a note is left", "scene text holds no note")
        assert (finding.path, finding.fix_kind, finding.suggested_fix) == (
            "script.fountain:12",
            FixKind.CREATIVE,
            "move it",
        )

    def test_the_rule_gives_it_its_id_tier_owner_and_status(self, make_rule: MakeRule) -> None:
        rule = make_rule(id="SCR-002", tier=Tier.CRAFT, skill="drama-story", check="fountain.x")

        finding = rule.finding_of(self.ISSUE)

        assert (finding.rule, finding.tier, finding.skill, finding.status) == (
            "SCR-002",
            "craft_default",
            "drama-story",
            Status.VERIFIED,
        )

    @pytest.mark.parametrize(
        ("tier", "severity"),
        [
            (Tier.STRUCTURAL, Severity.ERROR),
            (Tier.REVIEWED, Severity.ERROR),
            (Tier.CRAFT, Severity.WARNING),
            (Tier.TASTE, Severity.INFO),
        ],
    )
    def test_the_severity_is_the_ceiling_of_the_tier(
        self, make_rule: MakeRule, tier: Tier, severity: Severity
    ) -> None:
        assert make_rule(tier=tier).finding_of(self.ISSUE).severity is severity

    @pytest.mark.parametrize(
        ("profile", "severity"), [("h3-max", Severity.ERROR), ("seedance-2.5", Severity.WARNING)]
    )
    def test_the_severity_is_the_ceiling_on_the_profile_of_the_brief(
        self, raised: Rule, profile: str, severity: Severity
    ) -> None:
        finding = raised.finding_of(self.ISSUE, profile)

        assert (finding.severity, finding.path) == (severity, "script.fountain:12")

    @pytest.mark.parametrize(
        ("profile", "cap", "severity"),
        [
            ("h3-max", Severity.WARNING, Severity.WARNING),
            ("h3-max", Severity.INFO, Severity.INFO),
            ("h3-max", Severity.ERROR, Severity.ERROR),
            ("seedance-2.5", Severity.ERROR, Severity.WARNING),
            ("seedance-2.5", Severity.INFO, Severity.INFO),
        ],
    )
    def test_the_cap_of_an_issue_lowers_the_ceiling_and_never_raises_it(
        self, raised: Rule, profile: str, cap: Severity, severity: Severity
    ) -> None:
        issue = replace(self.ISSUE, at_most=cap)

        assert raised.finding_of(issue, profile).severity is severity

    def test_an_issue_without_a_fix_makes_a_finding_without_one(self, make_rule: MakeRule) -> None:
        finding = make_rule().finding_of(Issue("p", "m", "q"))

        assert (finding.path, finding.fix_kind, finding.suggested_fix) == ("p", None, None)


class TestRuleWaived:
    def test_an_overridable_rule_accepts_the_users_waiver_on_its_error(
        self, make_rule: MakeRule
    ) -> None:
        rule = make_rule(tier=Tier.REVIEWED, override=Override.WITH_REASON)
        finding = rule.finding("m", "q")

        waived = rule.waived(finding, USER_WAIVER)

        assert waived.waiver == USER_WAIVER
        assert finding.waiver is None
        assert waived.blocking is False
        assert finding.blocking is True

    def test_an_error_refuses_the_agents_waiver(self, make_rule: MakeRule) -> None:
        rule = make_rule(tier=Tier.REVIEWED, override=Override.WITH_REASON)

        with pytest.raises(ValueError, match="TIM-001 found an error, which only the user waives"):
            rule.waived(rule.finding("m", "q"), WAIVER)

    @pytest.mark.parametrize("tier", [Tier.CRAFT, Tier.TASTE])
    def test_an_agent_may_waive_a_finding_below_an_error(
        self, make_rule: MakeRule, tier: Tier
    ) -> None:
        rule = make_rule(tier=tier)

        assert rule.waived(rule.finding("m", "q"), WAIVER).waiver == WAIVER

    def test_a_rule_that_is_never_overridden_refuses_a_waiver(self, make_rule: MakeRule) -> None:
        rule = make_rule()

        with pytest.raises(ValueError, match="TIM-001 cannot be overridden; fix the cause"):
            rule.waived(rule.finding("m", "q"), WAIVER)

    def test_a_finding_of_another_rule_cannot_be_waived_through_this_one(
        self, make_rule: MakeRule
    ) -> None:
        other = make_rule(id="SCR-001", tier=Tier.CRAFT).finding("m", "q")

        with pytest.raises(
            ValueError, match="a finding of SCR-001 cannot be waived through TIM-001"
        ):
            make_rule(override=Override.WITH_REASON, tier=Tier.REVIEWED).waived(other, WAIVER)

    def test_the_fix_fields_of_the_finding_survive_the_waiver(self, make_rule: MakeRule) -> None:
        rule = make_rule(tier=Tier.CRAFT)
        finding = replace(rule.finding("m", "q"), fix_kind=FixKind.CREATIVE)

        assert rule.waived(finding, WAIVER).fix_kind is FixKind.CREATIVE


class TestRegistryShape:
    def test_a_valid_registry_keeps_its_parts_as_tuples(
        self, make_registry: MakeRegistry, make_rule: MakeRule
    ) -> None:
        rule = make_rule()

        registry = make_registry(families=["narrative", "ad"], skills=["drama-shots"], rules=[rule])

        assert registry.families == ("narrative", "ad")
        assert registry.skills == ("drama-shots",)
        assert registry.rules == (rule,)

    @pytest.mark.parametrize("field", ["families", "skills"])
    def test_names_cannot_be_missing(self, make_registry: MakeRegistry, field: str) -> None:
        with pytest.raises(ValueError, match=f"the registry needs at least one entry in {field}"):
            make_registry(**{field: ()})

    @pytest.mark.parametrize("field", ["families", "skills"])
    @pytest.mark.parametrize("name", ["Narrative", "two words", "1st", "", "snake_case"])
    def test_names_are_lower_case_words_joined_by_dashes(
        self, make_registry: MakeRegistry, field: str, name: str
    ) -> None:
        with pytest.raises(ValueError, match=f"{field} are lower case words joined by dashes"):
            make_registry(**{field: (name,)})

    @pytest.mark.parametrize("field", ["families", "skills"])
    def test_names_are_not_repeated(self, make_registry: MakeRegistry, field: str) -> None:
        with pytest.raises(ValueError, match=f"{field} lists the same entry twice"):
            make_registry(**{field: ("drama-story", "drama-story")})

    def test_one_check_cannot_serve_two_rules(
        self, make_registry: MakeRegistry, make_rule: MakeRule
    ) -> None:
        rules = (
            make_rule(id="CHR-001", check="vocab.characters_exist"),
            make_rule(id="TIM-001", check="budget.scene_sum"),
            make_rule(id="TIM-002", check="budget.scene_sum"),
        )
        message = "the check budget.scene_sum is named by both TIM-001 and TIM-002; a check serves"

        with pytest.raises(ValueError, match=message):
            make_registry(rules=rules)

    @pytest.mark.parametrize("check", ["reviewer", "none"])
    def test_a_reviewer_or_no_check_may_stand_for_many_rules(
        self, make_registry: MakeRegistry, make_rule: MakeRule, check: str
    ) -> None:
        rules = (
            make_rule(id="TIM-001", tier=Tier.CRAFT, check=check),
            make_rule(id="TIM-002", tier=Tier.CRAFT, check=check),
        )

        assert len(make_registry(rules=rules).rules) == 2

    def test_the_registry_is_written_as_the_file_reads_it(
        self, make_registry: MakeRegistry
    ) -> None:
        data = make_registry().as_dict()

        assert list(data) == ["families", "skills", "rules"]
        assert (data["families"], data["skills"]) == (
            ["narrative", "social"],
            ["drama-shots", "drama-story"],
        )

    def test_a_registry_needs_a_rule(self, make_registry: MakeRegistry) -> None:
        with pytest.raises(ValueError, match="the registry needs at least one rule"):
            make_registry(rules=())

    def test_ids_are_unique(self, make_registry: MakeRegistry, make_rule: MakeRule) -> None:
        with pytest.raises(ValueError, match="rule ids must be unique; TIM-001 appears twice"):
            make_registry(rules=(make_rule(), make_rule()))

    def test_ids_come_in_order_so_that_diffs_stay_small(
        self, make_registry: MakeRegistry, make_rule: MakeRule
    ) -> None:
        with pytest.raises(ValueError, match="listed in id order; SCR-001 comes after TIM-001"):
            make_registry(rules=(make_rule(), make_rule(id="SCR-001")))

    def test_an_unknown_skill_is_refused(
        self, make_registry: MakeRegistry, make_rule: MakeRule
    ) -> None:
        with pytest.raises(
            ValueError, match="TIM-001 is owned by 'drama-ghost', which is not among"
        ):
            make_registry(rules=(make_rule(skill="drama-ghost"),))

    def test_an_unknown_family_is_refused(
        self, make_registry: MakeRegistry, make_rule: MakeRule
    ) -> None:
        with pytest.raises(ValueError, match="TIM-001 applies to 'opera', which is not among"):
            make_registry(rules=(make_rule(applies_to=("opera",)),))


@pytest.fixture
def varied(make_registry: MakeRegistry, make_rule: MakeRule) -> RuleRegistry:
    """Five rules that differ in tier, skill, area, family, mode and check."""
    return make_registry(
        families=("narrative", "social", "ad"),
        skills=("drama-shots", "drama-story", "drama-audio"),
        rules=(
            make_rule(id="PKG-001", skill="drama-story", check="package.schema"),
            make_rule(
                id="SCR-001", tier=Tier.CRAFT, skill="drama-story", applies_to=("narrative",)
            ),
            make_rule(id="SHT-001", tier=Tier.REVIEWED, skill="drama-shots", modes=(Mode.FOOTAGE,)),
            make_rule(id="SND-001", tier=Tier.TASTE, skill="drama-audio", check="none"),
            make_rule(id="TIM-001", skill="drama-shots", applies_to=("narrative", "social")),
        ),
    )


def rule_ids(rules: tuple[Rule, ...]) -> list[str]:
    return [rule.id for rule in rules]


class TestRegistryQueries:
    def test_get_finds_a_rule_by_id(self, varied: RuleRegistry) -> None:
        assert varied.get("SND-001").tier is Tier.TASTE

    def test_get_names_the_range_when_the_id_is_unknown(self, varied: RuleRegistry) -> None:
        with pytest.raises(
            ValueError, match="there is no rule 'DLG-001'; the ids run from PKG-001 to TIM-001"
        ):
            varied.get("DLG-001")

    def test_an_empty_query_keeps_every_rule(self, varied: RuleRegistry) -> None:
        assert rule_ids(varied.select()) == ["PKG-001", "SCR-001", "SHT-001", "SND-001", "TIM-001"]
        assert rule_ids(varied.select(RuleQuery())) == rule_ids(varied.select())

    @pytest.mark.parametrize(
        ("query", "expected"),
        [
            (RuleQuery(tier=Tier.STRUCTURAL), ["PKG-001", "TIM-001"]),
            (RuleQuery(tier=Tier.REVIEWED), ["SHT-001"]),
            (RuleQuery(skill="drama-story"), ["PKG-001", "SCR-001"]),
            (RuleQuery(skill="drama-audio"), ["SND-001"]),
            (RuleQuery(area="timing"), ["TIM-001"]),
            (RuleQuery(area="package"), ["PKG-001"]),
        ],
        ids=["structural", "reviewed", "story", "audio", "timing", "package"],
    )
    def test_tier_skill_and_area_filter_by_equality(
        self, varied: RuleRegistry, query: RuleQuery, expected: list[str]
    ) -> None:
        assert rule_ids(varied.select(query)) == expected

    @pytest.mark.parametrize(
        ("family", "expected"),
        [
            ("narrative", ["PKG-001", "SCR-001", "SHT-001", "SND-001", "TIM-001"]),
            ("social", ["PKG-001", "SHT-001", "SND-001", "TIM-001"]),
            ("ad", ["PKG-001", "SHT-001", "SND-001"]),
        ],
    )
    def test_a_family_keeps_rules_that_list_it_and_rules_that_list_none(
        self, varied: RuleRegistry, family: str, expected: list[str]
    ) -> None:
        assert rule_ids(varied.select(RuleQuery(family=family))) == expected

    @pytest.mark.parametrize(
        ("mode", "expected"),
        [
            (Mode.FOOTAGE, ["PKG-001", "SCR-001", "SHT-001", "SND-001", "TIM-001"]),
            (Mode.GENERATED, ["PKG-001", "SCR-001", "SND-001", "TIM-001"]),
            (Mode.MIXED, ["PKG-001", "SCR-001", "SND-001", "TIM-001"]),
        ],
    )
    def test_a_mode_keeps_rules_that_list_it_and_rules_that_list_none(
        self, varied: RuleRegistry, mode: Mode, expected: list[str]
    ) -> None:
        assert rule_ids(varied.select(RuleQuery(mode=mode))) == expected

    @pytest.mark.parametrize("series", [None, True, False])
    def test_whether_the_brief_names_a_series_leaves_every_other_area_alone(
        self, varied: RuleRegistry, series: bool | None
    ) -> None:
        assert varied.select(RuleQuery(series=series)) == varied.select()

    @pytest.mark.parametrize(
        ("series", "expected"),
        [(None, ["CAN-001", "PKG-001"]), (True, ["CAN-001", "PKG-001"]), (False, ["PKG-001"])],
        ids=["not said", "an episode", "no episode"],
    )
    def test_a_piece_that_is_no_episode_drops_the_canon_area(
        self,
        make_registry: MakeRegistry,
        make_rule: MakeRule,
        series: bool | None,
        expected: list[str],
    ) -> None:
        registry = make_registry(
            rules=(make_rule(id="CAN-001", check="canon.gone_cast"), make_rule(id="PKG-001"))
        )

        assert rule_ids(registry.select(RuleQuery(series=series))) == expected

    def test_filters_combine_with_and(self, varied: RuleRegistry) -> None:
        query = RuleQuery(tier=Tier.STRUCTURAL, family="ad", skill="drama-shots")

        assert rule_ids(varied.select(query)) == []
        assert rule_ids(varied.select(RuleQuery(tier=Tier.STRUCTURAL, family="social"))) == [
            "PKG-001",
            "TIM-001",
        ]

    @pytest.mark.parametrize(
        ("query", "label"),
        [
            (RuleQuery(skill="drama-ghost"), "skill"),
            (RuleQuery(family="opera"), "family"),
            (RuleQuery(area="plumbing"), "area"),
        ],
    )
    def test_an_unknown_name_is_refused_and_the_choices_are_listed(
        self, varied: RuleRegistry, query: RuleQuery, label: str
    ) -> None:
        with pytest.raises(ValueError, match=f"unknown {label} .*; choose from \\["):
            varied.select(query)

    def test_scripted_checks_are_the_named_ones_only(self, varied: RuleRegistry) -> None:
        assert varied.scripted_checks() == frozenset({"package.schema", "budget.scene_sum"})

    def test_evidence_entries_pair_each_entry_with_its_rule_in_order(
        self, make_registry: MakeRegistry, make_rule: MakeRule, make_evidence: MakeEvidence
    ) -> None:
        second = make_evidence(source="second")
        registry = make_registry(
            rules=(
                make_rule(id="SCR-001", tier=Tier.CRAFT, skill="drama-story"),
                make_rule(evidence=(make_evidence(source="first"), second)),
            )
        )

        pairs = [(rule.id, entry.source) for rule, entry in registry.evidence_entries()]

        assert pairs == [
            ("SCR-001", "contracts/production-package/schema.json"),
            ("TIM-001", "first"),
            ("TIM-001", "second"),
        ]
