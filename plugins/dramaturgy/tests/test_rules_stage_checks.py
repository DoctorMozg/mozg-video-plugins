"""The rules that took over the hand checks of the bible and shots skills: where they stand."""

from __future__ import annotations

import json
import re

import pytest
from dramakit.evidence import EvidenceKind
from dramakit.rules import AREAS, Mode, Override, RuleRegistry, Tier
from stage_docs import run_command

STRUCTURAL = (Tier.STRUCTURAL, Override.NEVER)
CRAFT = (Tier.CRAFT, Override.WITH_REASON)
# Each new rule with its tier and override, the skill that owns it and the check that decides it.
NEW_RULES = [
    ("SCR-036", *STRUCTURAL, "drama-story", "package.payoff_beats"),
    ("SCR-038", *STRUCTURAL, "drama-story", "package.beat_ids"),
    ("PKG-018", *STRUCTURAL, "drama-story", "package.early_quotes"),
    ("CHR-012", *STRUCTURAL, "drama-bible", "package.bible_ids"),
    ("CHR-013", *STRUCTURAL, "drama-bible", "package.asset_graph"),
    ("CHR-014", *STRUCTURAL, "drama-bible", "package.asset_sources"),
    ("CHR-015", *STRUCTURAL, "drama-bible", "package.character_voices"),
    ("CHR-016", *CRAFT, "drama-bible", "package.asset_subjects"),
    ("CHR-017", *CRAFT, "drama-bible", "ledger.plate_style_line"),
    ("CHR-018", *CRAFT, "drama-bible", "ledger.specs_verbatim"),
    ("CHR-019", *CRAFT, "drama-bible", "vocab.passing_states"),
    ("CHR-020", *CRAFT, "drama-bible", "vocab.location_specs"),
    ("CHR-021", *STRUCTURAL, "drama-bible", "package.image_profile"),
    ("SHT-029", *STRUCTURAL, "drama-shots", "package.shot_ids"),
    ("SHT-030", *STRUCTURAL, "drama-shots", "package.shot_references"),
    ("SHT-031", *STRUCTURAL, "drama-shots", "package.beats_shot"),
    ("SHT-032", *STRUCTURAL, "drama-shots", "package.speech_refs"),
    ("SHT-042", *STRUCTURAL, "drama-shots", "package.speech_lines"),
    ("SHT-043", *STRUCTURAL, "drama-shots", "package.clip_points"),
    ("SHT-044", *CRAFT, "drama-shots", "package.clip_overlaps"),
    ("SHT-045", *CRAFT, "drama-shots", "package.continuation_source"),
    ("SHT-046", *CRAFT, "drama-shots", "package.causal_beats_listed"),
    ("SHT-047", *STRUCTURAL, "drama-shots", "package.empty_frame_characters"),
    ("SHT-048", *CRAFT, "drama-shots", "package.empty_frame_props"),
    ("SHT-049", *CRAFT, "drama-shots", "package.replaced_outfit"),
    ("TIM-013", *STRUCTURAL, "drama-shots", "package.shot_total"),
    ("TIM-016", *STRUCTURAL, "drama-shots", "budget.lipsync_floor"),
    ("TIM-017", *CRAFT, "drama-story", "budget.song_section_edges"),
    ("SND-012", *CRAFT, "drama-audio", "speech.script_voiced"),
    ("SND-013", *CRAFT, "drama-audio", "speech.voice_over_speaker"),
    ("SND-014", *CRAFT, "drama-audio", "speech.narration_in_script"),
]
# Rules that kept their id and now say what their check does, and the words that are new in them.
CHANGED = [
    ("PKG-002", "narration line, cue, overlay and speech_ref"),
    ("PKG-002", "defines an id twice"),
    ("PKG-003", "word count"),
    ("SHT-018", "at a second of the shot"),
    ("SHT-023", "lasts as long as the shot is planned for"),
    ("SHT-023", "claims sound only from a clip that has audio"),
    ("CHR-002", "or given any identity anchor"),
    ("CHR-004", "or given any identity anchor"),
    ("CHR-019", "the brief of a plate"),
]
RULE_ID = re.compile(r"\b(?:" + "|".join(AREAS) + r")-\d{3}\b")
RUN_OF_A_COMMAND = re.compile(r"^dramakit .+, run on .+, (\d{4}-\d{2}-\d{2})$")


class TestWhereTheNewRulesStand:
    @pytest.mark.parametrize(("rule", "tier", "override", "skill", "check"), NEW_RULES)
    def test_each_has_its_tier_its_owner_and_its_check(
        self,
        shipped_registry: RuleRegistry,
        rule: str,
        tier: Tier,
        override: Override,
        skill: str,
        check: str,
    ) -> None:
        shipped = shipped_registry.get(rule)

        assert (shipped.tier, shipped.override, shipped.skill, shipped.check) == (
            tier,
            override,
            skill,
            check,
        )

    @pytest.mark.parametrize(("rule", "_tier", "_override", "_skill", "check"), NEW_RULES)
    def test_each_check_decides_that_rule_and_no_other(
        self, rule: str, _tier: Tier, _override: Override, _skill: str, check: str
    ) -> None:
        status, out, _ = run_command("rules", "list", "--check", check, "--json")

        assert (status, [each["id"] for each in json.loads(out)["rules"]]) == (0, [rule])

    def test_the_spec_of_a_place_is_asked_where_a_picture_of_it_is_made(
        self, shipped_registry: RuleRegistry
    ) -> None:
        assert shipped_registry.get("CHR-020").modes == (Mode.GENERATED, Mode.MIXED)

    def test_the_words_of_a_passing_state_are_those_of_english(
        self, shipped_registry: RuleRegistry
    ) -> None:
        assert shipped_registry.get("CHR-019").binds.language == "en"

    def test_the_edges_of_a_song_are_asked_of_music_videos_only(
        self, shipped_registry: RuleRegistry
    ) -> None:
        assert shipped_registry.get("TIM-017").applies_to == ("music-video",)

    def test_the_cuts_of_a_shot_are_read_against_the_profile_floor(
        self, shipped_registry: RuleRegistry
    ) -> None:
        shipped = shipped_registry.get("SHT-018")

        assert (shipped.modes, shipped.rests_on) == (
            (Mode.GENERATED, Mode.MIXED),
            ("profile:seedance-2.5/internal_cut_min_s",),
        )


class TestTheStatementsOfTheRulesThatChanged:
    @pytest.mark.parametrize(("rule", "words"), CHANGED)
    def test_the_statement_says_what_the_check_does_now(
        self, shipped_registry: RuleRegistry, rule: str, words: str
    ) -> None:
        assert words in shipped_registry.get(rule).statement

    def test_the_sum_of_the_shots_is_no_longer_a_total_of_the_package_check(
        self, shipped_registry: RuleRegistry
    ) -> None:
        assert "runtime" not in shipped_registry.get("PKG-003").statement

    @pytest.mark.parametrize("rule", ["PKG-002", "PKG-003", "SHT-018", "SHT-023", "CHR-002"])
    def test_every_rule_that_a_statement_or_a_note_names_is_in_the_registry(
        self, shipped_registry: RuleRegistry, rule: str
    ) -> None:
        shipped = shipped_registry.get(rule)
        text = " ".join([shipped.statement, *(each.note or "" for each in shipped.evidence)])
        known = {each.id for each in shipped_registry.rules}

        assert [name for name in RULE_ID.findall(text) if name not in known] == []


class TestTheEvidenceOfTheNewRules:
    @pytest.mark.parametrize("rule", [each[0] for each in NEW_RULES])
    def test_a_measured_entry_names_the_command_that_was_run_and_the_day(
        self, shipped_registry: RuleRegistry, rule: str
    ) -> None:
        measured = [
            each
            for each in shipped_registry.get(rule).evidence
            if each.kind is EvidenceKind.MEASURED
        ]

        runs = [RUN_OF_A_COMMAND.match(each.source) for each in measured]
        assert [
            (each.verified_on.isoformat() if each.verified_on else None) for each in measured
        ] == [run[1] if run else None for run in runs]
