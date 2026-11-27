"""The shipped data/rules.json: what every release of the registry has to keep true."""

from __future__ import annotations

import json
import re

import pytest
from dramakit.catalog import Catalog
from dramakit.evidence import EvidenceKind
from dramakit.findings import Severity
from dramakit.plan_slideshow import MAJORITY, MIN_SHOTS, NEAR_DUPLICATE, SIGNS_TO_FLAG
from dramakit.rules import AREAS, Mode, Override, RaisedOn, RuleRegistry, Tier
from dramakit.speech_captions import CHILD_AGE_MAX

# Each group is a phase of the plugin; a typo here would name a check no phase ever writes.
CHECK_GROUPS = {
    "fountain",
    "speech",
    "budget",
    "vocab",
    "plan",
    "footage",
    "ledger",
    "package",
    "cut",
    "canon",
}
PERSONAL = re.compile(r"\b(I|me|my|we|our|us)\b", re.IGNORECASE)
# The limits of the slideshow check live in code; the evidence of SHT-028 must state the same ones.
SLIDESHOW_LIMITS = {
    "MIN_SHOTS": MIN_SHOTS,
    "MAJORITY": MAJORITY,
    "NEAR_DUPLICATE": NEAR_DUPLICATE,
    "SIGNS_TO_FLAG": SIGNS_TO_FLAG,
}


class TestShape:
    def test_every_area_has_rules(self, shipped_registry: RuleRegistry) -> None:
        assert {rule.area for rule in shipped_registry.rules} == set(AREAS.values())

    def test_every_skill_owns_a_rule(self, shipped_registry: RuleRegistry) -> None:
        assert {rule.skill for rule in shipped_registry.rules} == set(shipped_registry.skills)

    def test_the_nine_skills_of_the_design(self, shipped_registry: RuleRegistry) -> None:
        assert shipped_registry.skills == (
            "drama-brief",
            "drama-story",
            "drama-bible",
            "drama-script",
            "drama-shots",
            "drama-audio",
            "drama-review",
            "drama-package",
        )

    def test_five_families_where_the_design_counts_four(
        self, shipped_registry: RuleRegistry
    ) -> None:
        # The design merges explainer and educational into one family and so counts four.
        assert shipped_registry.families == (
            "narrative",
            "social",
            "ad",
            "explainer",
            "music-video",
        )

    def test_checks_belong_to_a_known_group(self, shipped_registry: RuleRegistry) -> None:
        groups = {rule.check.partition(".")[0] for rule in shipped_registry.rules if rule.runnable}

        assert groups <= CHECK_GROUPS

    def test_structural_rules_are_never_waived_and_every_other_rule_can_be(
        self, shipped_registry: RuleRegistry
    ) -> None:
        policy = {(rule.tier is Tier.STRUCTURAL, rule.override) for rule in shipped_registry.rules}

        assert policy == {(True, Override.NEVER), (False, Override.WITH_REASON)}


class TestStatements:
    def test_numbers_stay_out_of_statements(self, shipped_registry: RuleRegistry) -> None:
        # A number in a sentence would drift from the data file that owns it.
        assert [
            rule.id for rule in shipped_registry.rules if re.search(r"\d", rule.statement)
        ] == []

    def test_statements_are_impersonal(self, shipped_registry: RuleRegistry) -> None:
        offenders = [rule.id for rule in shipped_registry.rules if PERSONAL.search(rule.statement)]

        assert offenders == []

    def test_statements_are_sentences(self, shipped_registry: RuleRegistry) -> None:
        offenders = [
            rule.id
            for rule in shipped_registry.rules
            if not (rule.statement[0].isupper() and rule.statement.endswith("."))
        ]

        assert offenders == []


class TestEvidence:
    def test_untested_entries_exist_and_are_never_vendor_pages(
        self, shipped_registry: RuleRegistry
    ) -> None:
        untested = [e for _, e in shipped_registry.evidence_entries() if e.verified_on is None]

        assert untested
        assert [e.source for e in untested if e.source.startswith("https://")] == []

    def test_the_narration_writer_prompt_is_not_called_russian(
        self, shipped_registry: RuleRegistry
    ) -> None:
        # The prompt is English apart from two short blocks; the evidence says so.
        offenders = [
            rule.id
            for rule, entry in shipped_registry.evidence_entries()
            if "narration writer" in entry.population and " is Russian" in entry.population
        ]

        assert offenders == []


# The rows each rule reads, so that a row of evidence is named once, where its numbers live.
RESTS_ON = {
    "CHR-008": [
        "names:llm_defaults.en/story_prompts",
        "names:llm_defaults.en/science_fiction_stories",
        "names:llm_defaults.en/gemini_story_app",
        "names:llm_defaults.en/claude_name_requests",
        "names:llm_defaults.en/llama_story_requests",
        "names:llm_defaults.en/fictional_researchers",
    ],
    "CHR-026": ["family:style_words.setting", "family:style_words.edit"],
    "DLG-001": [
        "rate:density.screenwriter_doctrine",
        "rate:density.features",
        "family:speech_band",
    ],
    "DLG-002": ["family:speaker_limits"],
    "DLG-008": ["rate:lipsync.words_per_15s", "rate:tempo.eleven_v3"],
    "SCR-011": ["family:hook_deadline"],
    "SCR-040": ["family:hook_deadline"],
    "SCR-012": ["family:template.one-act.1", "family:template.four-stage.1"],
    "SCR-014": ["family:template.one-act.1"],
    "SCR-015": ["family:location_changes_per_minute"],
    "SCR-027": ["family:dialogue_only_share"],
    "SHT-001": ["profile:seedance-2.5/clip_window", "profile:h3-max/clip_window"],
    "SHT-002": ["profile:seedance-2.5/beat_price_s", "profile:h3-max/beat_price_s"],
    "SHT-003": ["profile:seedance-2.5/arc_floor_s", "profile:seedance-2.5/arc_link_max_s"],
    "SHT-004": ["family:camera"],
    "SHT-008": ["family:same_size_run"],
    "SHT-009": ["family:close_up_run"],
    "SHT-010": ["family:shot_count_footage", "family:shot_count_generated"],
    "SHT-086": ["family:coverage"],
    "SHT-084": ["family:inserts"],
    "SHT-085": ["family:inserts"],
    "SHT-087": ["family:coverage"],
    "SHT-014": [
        "profile:seedance-2.5/speech_audio",
        "profile:h3-max/speech_audio",
        "profile:h3-max/request",
    ],
    "SHT-015": ["profile:seedance-2.5/camera_amplitude"],
    "SHT-016": ["profile:seedance-2.5/camera_amplitude"],
    "SHT-017": ["profile:seedance-2.5/face_reference_camera"],
    "SHT-018": ["profile:seedance-2.5/internal_cut_min_s"],
    "SHT-019": ["profile:seedance-2.5/in_frame_text_max_words"],
    "SHT-020": ["profile:seedance-2.5/negated_camera_phrases"],
    "SHT-021": ["profile:seedance-2.5/characters_in_frame_max"],
    "SHT-022": ["profile:seedance-2.5/likeness_filter"],
    "SHT-035": ["profile:seedance-2.5/content_filter"],
    "SHT-038": ["profile:seedance-2.5/audio_needs_reference"],
    "SHT-053": ["profile:seedance-2.5/request", "profile:h3-max/request"],
    "SHT-055": [
        "profile:seedance-2.5/speech_audio",
        "profile:h3-max/speech_audio",
        "profile:seedance-2.5/request",
        "profile:h3-max/request",
        "profile:seedance-2.5/target_audio_min_s",
        "profile:h3-max/target_audio_min_s",
    ],
    "SHT-056": ["profile:h3-max/request", "profile:seedance-2.5/request"],
    "SHT-058": ["family:actions.pre_poses", "family:faces"],
    "SHT-059": ["family:faces"],
    "SHT-060": ["family:faces"],
    "SHT-062": ["profile:h3-max/request", "profile:seedance-2.5/request"],
    "SHT-067": [
        "family:actions.one_shot",
        "family:actions.static",
        "family:actions.opposites",
        "family:actions.pre_poses",
        "family:actions.take_verbs",
    ],
    "SHT-068": ["family:actions.pre_poses"],
    "SHT-070": ["family:actions.take_verbs"],
    "SND-003": ["profile:eleven_v3/ssml_breaks"],
    "SND-004": ["profile:eleven_v3/tags_per_segment"],
    "SND-006": [
        "rate:subtitles.characters_per_line",
        "rate:subtitles.lines",
        "rate:subtitles.cps_adult",
        "rate:subtitles.cps_children",
    ],
    "TIM-003": ["family:beats_per_minute"],
    "TIM-004": ["family:runtime_s"],
    "TIM-005": ["profile:seedance-2.5/scene_limit_s"],
    "TIM-006": ["profile:seedance-2.5/lipsync_cap_s"],
    "TIM-007": [
        "rate:tempo.eleven_v3",
        "rate:speed.elevenlabs_setting",
        "rate:speed.design_wall",
        "profile:eleven_v3/takes_speed",
    ],
    "TIM-008": ["rate:tempo.human_audiobook", "rate:tempo.eleven_v3"],
    "TIM-009": [
        "rate:script.produced_shorts",
        "rate:script.fixtures_300s",
        "rate:script.wordless_feature",
    ],
    "TIM-015": ["rate:tempo.eleven_v3"],
    "TIM-016": [
        "profile:seedance-2.5/audio_min_s",
        "profile:h3-max/audio_min_s",
        "profile:h3/audio_min_s",
    ],
    "TIM-018": ["family:registers"],
    "TIM-020": ["family:max_uncut_s"],
    "TIM-021": ["family:end_card_s"],
    "TIM-022": ["family:brand_by_s"],
    "TIM-024": ["family:version_min_s"],
    "SND-019": [
        "rate:supers.seconds_per_word",
        "rate:supers.recognition_short_s",
        "rate:supers.recognition_long_s",
    ],
}


class TestRaisedOn:
    def test_only_the_style_words_are_raised_and_on_the_two_h3_models_alone(
        self, shipped_registry: RuleRegistry
    ) -> None:
        raised = {rule.id: rule.raised_on for rule in shipped_registry.rules if rule.raised_on}

        assert raised == {
            "CHR-026": (RaisedOn("h3-max", Severity.ERROR), RaisedOn("h3", Severity.ERROR))
        }

    def test_every_raised_profile_is_a_generator_the_plugin_ships(
        self, shipped_registry: RuleRegistry, shipped_catalog: Catalog
    ) -> None:
        shipped = {profile.name for profile in shipped_catalog.profiles.generators}
        raised = {each.profile for rule in shipped_registry.rules for each in rule.raised_on}

        assert raised <= shipped


class TestRestsOn:
    @pytest.mark.parametrize(("rule_id", "references"), RESTS_ON.items())
    def test_a_rule_that_reads_a_data_row_names_it(
        self, shipped_registry: RuleRegistry, rule_id: str, references: list[str]
    ) -> None:
        assert shipped_registry.get(rule_id).rests_on == tuple(references)

    def test_no_other_rule_rests_on_a_row(self, shipped_registry: RuleRegistry) -> None:
        resting = {rule.id for rule in shipped_registry.rules if rule.rests_on}

        assert resting == set(RESTS_ON)

    def test_the_speech_band_rule_has_no_evidence_of_its_own_beyond_its_scope(
        self, shipped_registry: RuleRegistry
    ) -> None:
        sources = [entry.source for entry in shipped_registry.get("DLG-001").evidence]

        assert sources == ["plugin scoping decision, 2026-10-24"]

    def test_the_default_names_rule_keeps_the_finding_of_the_design_that_no_list_holds(
        self, shipped_registry: RuleRegistry
    ) -> None:
        [entry] = shipped_registry.get("CHR-008").evidence

        assert "15 of 33 scripts" in (entry.note or "")


class TestScope:
    @pytest.mark.parametrize("rule_id", ["SCR-002", "DLG-001", "TIM-005"])
    def test_a_footage_brief_is_outside_the_rule(
        self, shipped_registry: RuleRegistry, rule_id: str
    ) -> None:
        assert shipped_registry.get(rule_id).modes == (Mode.GENERATED, Mode.MIXED)

    @pytest.mark.parametrize(
        "rule_id",
        [
            "CHR-008",
            "CHR-019",
            "DLG-004",
            "DLG-012",
            "SCR-003",
            "SCR-004",
            "SHT-015",
            "SHT-016",
            "SHT-017",
            "SHT-020",
        ],
    )
    def test_a_check_that_reads_english_words_is_bound_to_english(
        self, shipped_registry: RuleRegistry, rule_id: str
    ) -> None:
        assert shipped_registry.get(rule_id).binds.language == "en"

    def test_the_hook_rule_asks_for_a_beat_that_starts_by_the_deadline(
        self, shipped_registry: RuleRegistry
    ) -> None:
        # The beat plan cannot say when inside the beat the hook lands, so its start is what counts.
        statement = shipped_registry.get("SCR-011").statement

        assert statement == "The hook beat starts no later than the hook deadline of the family."

    def test_a_generated_or_mixed_brief_must_name_a_generator_profile(
        self, shipped_registry: RuleRegistry
    ) -> None:
        statement = shipped_registry.get("PKG-007").statement

        assert "a generated or mixed brief names a generator profile" in statement
        assert "a package with voiced lines (voice-over or lip-sync) names a voice profile" in (
            statement
        )

    def test_the_cue_rule_lets_a_bed_through_on_a_request_of_its_own(
        self, shipped_registry: RuleRegistry
    ) -> None:
        statement = shipped_registry.get("SND-010").statement

        assert "an ambience bed of a location is made by a sound request of its own" in statement
        assert "a generated shot written for ambience or sync sound" in statement

    @pytest.mark.parametrize(
        ("rule_id", "check", "tier"),
        [
            ("SND-015", "plan.beds_placed", Tier.STRUCTURAL),
            ("SND-016", "plan.event_seconds", Tier.STRUCTURAL),
            ("SND-017", "plan.library_cues", Tier.STRUCTURAL),
            ("SND-018", "plan.library_theme", Tier.CRAFT),
            ("SHT-080", "plan.library_footage", Tier.STRUCTURAL),
            ("SHT-071", "plan.vocal_windows", Tier.CRAFT),
        ],
    )
    def test_the_sound_and_song_rules_name_their_check_and_tier(
        self, shipped_registry: RuleRegistry, rule_id: str, check: str, tier: Tier
    ) -> None:
        rule = shipped_registry.get(rule_id)

        assert (rule.check, rule.tier) == (check, tier)

    @pytest.mark.parametrize(
        ("rule_id", "check"),
        [
            ("SHT-072", "plan.same_length_run"),
            ("SHT-073", "plan.key_shots"),
            ("TIM-018", "plan.hold_bands"),
        ],
    )
    def test_the_rhythm_rules_are_craft_defaults_of_the_shot_list(
        self, shipped_registry: RuleRegistry, rule_id: str, check: str
    ) -> None:
        rule = shipped_registry.get(rule_id)

        assert (rule.check, rule.tier, rule.skill, rule.override) == (
            check,
            Tier.CRAFT,
            "drama-shots",
            Override.WITH_REASON,
        )

    @pytest.mark.parametrize("rule_id", ["SHT-072", "SHT-073"])
    def test_the_rhythm_limits_of_the_code_are_recorded_as_untested_choices(
        self, shipped_registry: RuleRegistry, rule_id: str
    ) -> None:
        [choice] = [e for e in shipped_registry.get(rule_id).evidence if e.verified_on is None]

        assert (choice.kind, "UNTESTED" in (choice.note or "")) == (EvidenceKind.THEORY, True)

    def test_the_vocal_rule_holds_for_a_music_video_only(
        self, shipped_registry: RuleRegistry
    ) -> None:
        # Outside a music video a lip-synced line over a pause in the song is speech, not singing.
        assert shipped_registry.get("SHT-071").applies_to == ("music-video",)

    @pytest.mark.parametrize(
        ("rule_id", "check", "evaluator"),
        [
            ("SHT-074", "plan.story_share", None),
            ("SHT-075", "plan.interlude_story", None),
            ("SHT-076", "reviewer", "theme-tone"),
        ],
    )
    def test_the_story_rules_of_a_music_video_are_its_own_craft_defaults(
        self, shipped_registry: RuleRegistry, rule_id: str, check: str, evaluator: str | None
    ) -> None:
        rule = shipped_registry.get(rule_id)

        assert (rule.check, rule.evaluator, rule.tier, rule.applies_to, rule.override) == (
            check,
            evaluator,
            Tier.CRAFT,
            ("music-video",),
            Override.WITH_REASON,
        )

    @pytest.mark.parametrize("rule_id", ["SHT-074", "SHT-075", "SHT-076"])
    def test_the_story_rules_of_a_music_video_record_their_untested_choice(
        self, shipped_registry: RuleRegistry, rule_id: str
    ) -> None:
        [choice] = [e for e in shipped_registry.get(rule_id).evidence if e.verified_on is None]

        assert (choice.kind, "UNTESTED" in (choice.note or "")) == (EvidenceKind.THEORY, True)

    def test_the_lyric_rule_has_no_idle_part_and_leaves_a_round_without_lyrics_to_the_judge(
        self, shipped_registry: RuleRegistry
    ) -> None:
        # No part of the package is an empty list without a lyric file, so the judge decides.
        rule = shipped_registry.get("SHT-076")
        notes = " ".join(entry.note or "" for entry in rule.evidence)

        assert rule.idle_when_empty == ()
        assert "a round folder without lyrics.txt leaves the rule not_applicable" in notes

    @pytest.mark.parametrize(
        ("rule_id", "check", "evaluator"),
        [
            ("SHT-077", "cut.no_worse_than_plan", None),
            ("SHT-078", "cut.moving_near_static", None),
            ("SCR-040", "reviewer", "cut"),
            ("SCR-041", "reviewer", "cut"),
            ("TIM-019", "reviewer", "cut"),
            ("SHT-079", "reviewer", "cut"),
        ],
    )
    def test_the_cut_rules_are_craft_defaults_of_the_review(
        self, shipped_registry: RuleRegistry, rule_id: str, check: str, evaluator: str | None
    ) -> None:
        # The round on the bound cut is the review's; a finding goes to whoever re-cuts or retakes.
        rule = shipped_registry.get(rule_id)

        assert (rule.check, rule.evaluator, rule.tier, rule.skill, rule.override) == (
            check,
            evaluator,
            Tier.CRAFT,
            "drama-review",
            Override.WITH_REASON,
        )

    @pytest.mark.parametrize(
        "rule_id", ["SHT-077", "SHT-078", "SCR-040", "SCR-041", "TIM-019", "SHT-079"]
    )
    def test_the_cut_rules_record_their_untested_choice(
        self, shipped_registry: RuleRegistry, rule_id: str
    ) -> None:
        [choice] = [e for e in shipped_registry.get(rule_id).evidence if e.verified_on is None]

        assert (choice.kind, "UNTESTED" in (choice.note or "")) == (EvidenceKind.THEORY, True)

    def test_only_the_chorus_rule_of_the_cut_is_bound_to_a_family(
        self, shipped_registry: RuleRegistry
    ) -> None:
        cut = [rule for rule in shipped_registry.rules if rule.evaluator == "cut"]

        assert {rule.id: rule.applies_to for rule in cut if rule.applies_to} == {
            "SHT-079": ("music-video",)
        }

    def test_the_bar_rule_counts_on_the_measured_downbeats_first(
        self, shipped_registry: RuleRegistry
    ) -> None:
        statement = shipped_registry.get("PKG-019").statement

        assert "a measured downbeat when the brief lists them, else a bar of the tempo" in statement

    def test_the_story_facts_rule_belongs_to_the_story_and_is_never_waived(
        self, shipped_registry: RuleRegistry
    ) -> None:
        rule = shipped_registry.get("PKG-020")

        assert (rule.check, rule.tier, rule.skill, rule.override) == (
            "package.story_facts",
            Tier.STRUCTURAL,
            "drama-story",
            Override.NEVER,
        )
        assert "replaced only by a fact that the story establishes after it" in rule.statement

    def test_the_plot_hole_rule_is_judged_in_the_continuity_pass_of_generated_pictures(
        self, shipped_registry: RuleRegistry
    ) -> None:
        rule = shipped_registry.get("SCR-039")

        assert (rule.check, rule.evaluator, rule.tier, rule.skill, rule.override) == (
            "reviewer",
            "continuity",
            Tier.CRAFT,
            "drama-script",
            Override.WITH_REASON,
        )
        assert rule.modes == (Mode.GENERATED, Mode.MIXED)
        assert "a finding quotes both lines" in rule.statement


class TestWhatTheStatementsClaim:
    def test_the_exposition_rule_asks_for_a_stage_that_starts_by_the_deadline(
        self, shipped_registry: RuleRegistry
    ) -> None:
        # The check compares the start of the first exposition beat with the deadline, as SCR-011.
        statement = shipped_registry.get("SCR-014").statement

        assert statement == (
            "The exposition stage of the structure template starts no later than the "
            "exposition deadline of the template."
        )

    @pytest.mark.parametrize(
        ("rule_id", "claim"),
        [
            ("SCR-014", "cares about"),
            ("SHT-003", "caused"),
            ("SND-004", "contradict"),
            ("SCR-023", "named in words"),
        ],
    )
    def test_a_statement_leaves_out_the_part_that_only_a_reviewer_can_judge(
        self, shipped_registry: RuleRegistry, rule_id: str, claim: str
    ) -> None:
        assert claim not in shipped_registry.get(rule_id).statement

    @pytest.mark.parametrize("rule_id", ["SCR-014", "SHT-003", "SND-004", "SCR-023"])
    def test_that_part_is_recorded_as_a_judgement_of_the_skill_that_owns_the_rule(
        self, shipped_registry: RuleRegistry, rule_id: str
    ) -> None:
        rule = shipped_registry.get(rule_id)

        judged = [
            e.note.split(" judgement:")[0]
            for e in rule.evidence
            if e.note and " judgement:" in e.note
        ]

        assert judged == [rule.skill]

    def test_the_script_length_rule_counts_the_body_and_not_the_title_page_or_hidden_text(
        self, shipped_registry: RuleRegistry
    ) -> None:
        statement = shipped_registry.get("TIM-009").statement

        assert "script body, without its title page, notes and boneyards," in statement

    def test_the_captions_rule_names_the_viewer_that_sets_the_reading_speed(
        self, shipped_registry: RuleRegistry
    ) -> None:
        statement = shipped_registry.get("SND-006").statement

        assert "the children's speed when the brief names a young enough youngest viewer" in (
            statement
        )

    def test_the_captions_rule_records_the_age_of_the_childrens_speed_as_an_untested_choice(
        self, shipped_registry: RuleRegistry
    ) -> None:
        [choice] = [e for e in shipped_registry.get("SND-006").evidence if e.verified_on is None]

        assert choice.kind is EvidenceKind.THEORY
        assert f"{CHILD_AGE_MAX} (CHILD_AGE_MAX in speech_captions.py)" in (choice.note or "")

    def test_the_speed_rule_limits_a_line_to_the_speed_the_route_can_apply(
        self, shipped_registry: RuleRegistry
    ) -> None:
        statement = shipped_registry.get("TIM-007").statement

        assert "a ratio above the speed the route can apply fails" in statement
        assert "the natural tempo where the voice profile takes no speed" in statement

    def test_the_captions_rule_reads_a_caption_that_follows_its_voice_over_that_voice(
        self, shipped_registry: RuleRegistry
    ) -> None:
        rule = shipped_registry.get("SND-006")
        notes = " ".join(entry.note or "" for entry in rule.evidence)

        assert "a caption that the export times by its voice is read over the span" in (
            rule.statement
        )
        assert "its reading speed is measured over that span" in notes

    def test_the_speaker_rule_records_the_marks_of_unquoted_speech_as_an_untested_choice(
        self, shipped_registry: RuleRegistry
    ) -> None:
        [choice] = [
            entry
            for entry in shipped_registry.get("DLG-012").evidence
            if entry.kind is EvidenceKind.THEORY
        ]

        assert choice.verified_on is None
        assert all(mark in (choice.note or "") for mark in ("pronoun", "question mark", "dash"))

    def test_the_hash_rule_compares_every_listed_input_hash_with_its_file(
        self, shipped_registry: RuleRegistry
    ) -> None:
        rule = shipped_registry.get("PKG-004")
        notes = " ".join(entry.note or "" for entry in rule.evidence)

        assert "every other entry of the provenance input hashes equals the hash of the file" in (
            rule.statement
        )
        assert "with --files every hash listed in tail.provenance.input_hashes" in notes
        assert "only the script hash is checked" not in notes

    @pytest.mark.parametrize(("name", "value"), SLIDESHOW_LIMITS.items())
    def test_the_slideshow_rule_records_each_limit_of_its_check_as_an_untested_choice(
        self, shipped_registry: RuleRegistry, name: str, value: float
    ) -> None:
        [choice] = [e for e in shipped_registry.get("SHT-028").evidence if e.verified_on is None]

        assert choice.kind is EvidenceKind.THEORY
        assert re.search(rf"\b{value:g} [^;,()]*\({name}\)", choice.note or "")


class TestFile:
    def test_the_file_is_the_canonical_dump_of_the_registry(
        self, shipped_registry: RuleRegistry, shipped_text: str
    ) -> None:
        dump = json.dumps(shipped_registry.as_dict(), indent=2, ensure_ascii=True) + "\n"

        assert shipped_text == dump

    @pytest.mark.parametrize("fragment", ["/home/", "/Users/", "C:\\Users"])
    def test_the_file_names_no_machine_path_or_secret_file(
        self, shipped_text: str, fragment: str
    ) -> None:
        assert fragment not in shipped_text

    def test_the_file_is_ascii(self, shipped_text: str) -> None:
        assert shipped_text.isascii()
