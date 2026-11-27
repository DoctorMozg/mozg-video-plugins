"""The shipped data/families.json: what every release of the family table has to keep true."""

from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import Path

import pytest
from data_hygiene import EvidenceHygiene, FileHygiene, Rows
from dramakit.band import Band
from dramakit.evidence import EvidenceKind
from dramakit.families import Families, HoldBand, SoundDefaults, Template
from dramakit.families_loader import DEFAULT_PATH
from dramakit.family_terms import ActionRow, ActionWords, StyleKind, StyleWords
from dramakit.package import Brief, Package
from dramakit.package_terms import Register, TextMode, Turn
from dramakit.rates import RatePack
from dramakit.rules import Mode, RuleRegistry

MakePackage = Callable[..., Package]

# Rules and skills name rows by id, so renaming one changes an interface and must show up here.
PARAMETERS = [
    "runtime_s",
    "beats_per_minute",
    "hook_deadline",
    "speech_band",
    "speaker_limits",
    "location_changes_per_minute",
    "shot_count_generated",
    "shot_count_footage",
    "same_size_run",
    "close_up_run",
    "dialogue_only_share",
    "sound",
    "coverage",
    "inserts",
    "max_uncut_s",
    "end_card_s",
    "brand_by_s",
    "version_min_s",
]
TEMPLATES = {
    "narrative": ["one-act@1", "four-stage@1"],
    "social": ["one-act@1", "recap@1", "hook-retain@1", "micro-drama@1"],
    "ad": ["ad-abcd@1", "ad-promo@1"],
    "explainer": ["question-answer@1"],
    "music-video": ["song-map@1"],
}
# The stage counts of the structure rows of the story-craft desk research, with their runtimes.
RESEARCH_ROWS = [
    ("social", 30, 5),
    ("social", 60, 5),
    ("social", 90, 4),
    ("ad", 30, 3),
    ("ad", 60, 6),
    ("explainer", 60, 5),
    ("explainer", 120, 5),
    ("music-video", 120, 8),
]
RUNTIMES = [10, 15, 30, 45, 60, 90, 120, 180, 300]


class TestShape:
    def test_the_families_are_those_of_the_rules(
        self, shipped_families: Families, shipped_registry: RuleRegistry
    ) -> None:
        assert list(shipped_families.names) == list(shipped_registry.families)

    def test_the_rows_are_the_ones_the_rules_name(self, shipped_families: Families) -> None:
        ids = [row_id for row_id, _ in shipped_families.rows()]

        assert ids[: len(PARAMETERS)] == PARAMETERS
        assert ids[len(PARAMETERS) :] == [
            *(f"template.{ref.replace('@', '.')}" for ref in self.shipped_refs(shipped_families)),
            "camera",
            "faces",
            "style_words.setting",
            "style_words.edit",
            "style_words.colour",
            *(row.row for row in ActionRow),
            "registers",
        ]

    @staticmethod
    def shipped_refs(table: Families) -> list[str]:
        return [template.ref for template in table.templates]

    @pytest.mark.parametrize(("family", "refs"), list(TEMPLATES.items()))
    def test_each_family_has_its_templates(
        self, shipped_families: Families, family: str, refs: list[str]
    ) -> None:
        assert [t.ref for t in shipped_families.templates_of(family)] == refs

    def test_no_template_is_left_to_a_family_outside_the_list(
        self, shipped_families: Families
    ) -> None:
        refs = {template.ref for template in shipped_families.templates}

        assert refs == {ref for listed in TEMPLATES.values() for ref in listed}

    def test_the_camera_words_are_the_closed_ladders(self, shipped_families: Families) -> None:
        camera = shipped_families.camera

        assert (len(camera.sizes), len(camera.angles), len(camera.movements)) == (6, 5, 9)
        assert camera.close_sizes == {"close-up", "extreme close-up"}
        assert camera.still_movements == {"static"}
        assert camera.people_first_sizes == {"medium close-up", "close-up", "extreme close-up"}


class TestStyleWords:
    @pytest.fixture
    def style(self, shipped_families: Families) -> StyleWords:
        assert shipped_families.style is not None
        return shipped_families.style

    # The words that leaked or were measured in the evidence of each row.
    @pytest.mark.parametrize(
        ("kind", "line", "said"),
        [
            (
                StyleKind.SETTING,
                "Painterly light over a sun-bleached clifftop, aquarium halls and a submersible",
                ("clifftop", "aquarium", "submersible"),
            ),
            (
                StyleKind.SETTING,
                "Wet shattered-glass reflections, fire sparks, the bat and gold hoops",
                ("bat", "hoops", "sparks", "shattered glass"),
            ),
            (StyleKind.EDIT, "Slow-motion moments against hard cuts on the beat", ("hard cuts",)),
            (StyleKind.COLOUR, "Near-monochrome night photography", ("near-monochrome",)),
        ],
    )
    def test_the_words_of_the_evidence_are_listed(
        self, style: StyleWords, kind: StyleKind, line: str, said: tuple[str, ...]
    ) -> None:
        assert set(said) <= set(style.said(kind, line))

    @pytest.mark.parametrize(
        "line",
        [
            "Deep forest greens, desert sand and ocean blues, sky-blue rim light",
            "Shallow depth of field, old-school film grain, museum-quality prints",
            "Soft light, hard shadows, a 35 mm lens and natural skin tones",
        ],
    )
    def test_a_palette_or_a_look_is_not_read_as_a_setting(
        self, style: StyleWords, line: str
    ) -> None:
        assert style.said(StyleKind.SETTING, line) == ()

    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_style_line_of_an_example_names_no_setting_and_no_edit(
        self, style: StyleWords, make_package: MakePackage, base: str
    ) -> None:
        line = make_package(base=base).brief.style_line

        assert (style.said(StyleKind.SETTING, line), style.said(StyleKind.EDIT, line)) == ((), ())

    def test_an_accent_colour_is_not_a_colour_word(self, style: StyleWords) -> None:
        assert (
            style.said(StyleKind.COLOUR, "Muted blues with one yellow accent, amber lights") == ()
        )


class TestActionWords:
    @pytest.fixture
    def actions(self, shipped_families: Families) -> ActionWords:
        assert shipped_families.actions is not None
        return shipped_families.actions

    def test_the_rows_list_their_moves(self, actions: ActionWords) -> None:
        counts = [
            len(actions.one_shot),
            len(actions.static),
            len(actions.opposites),
            len(actions.pre_poses),
            len(actions.take_verbs),
        ]

        assert counts == [14, 8, 11, 7, 8]

    # The banned primary actions of the cited prompt rules, which the static row must keep.
    @pytest.mark.parametrize(
        "verb", ["freezes", "stares", "stands", "waits", "remains", "holds still"]
    )
    def test_the_static_verbs_of_the_source_are_listed(
        self, actions: ActionWords, verb: str
    ) -> None:
        assert verb in actions.static

    def test_only_a_turn_around_opens_on_a_back(self, actions: ActionWords) -> None:
        turned = [(pose.verb, pose.turn) for pose in actions.pre_poses if pose.turn is not None]

        assert turned == [("turns around", Turn.BACK)]

    def test_every_opposite_pair_turns_its_own_moves_around(self, actions: ActionWords) -> None:
        mirrored = {(second, first) for first, second in actions.opposites}

        assert mirrored & set(actions.opposites) == set()

    @pytest.mark.parametrize("row", list(ActionRow), ids=str)
    def test_each_row_has_a_fetched_page_and_an_untested_decision(
        self, shipped_families: Families, row: ActionRow
    ) -> None:
        evidence = shipped_families.facts.get(row.row).evidence
        pages = [e.population for e in evidence if e.source.startswith("https://")]
        decisions = [e.note or "" for e in evidence if e.kind is EvidenceKind.THEORY]

        assert pages
        assert [page for page in pages if not page.endswith("; fetched 2026-11-03")] == []
        assert ["UNTESTED as a list" in note for note in decisions] == [True]


class TestNumbers:
    @pytest.mark.parametrize("family", TEMPLATES)
    def test_a_runtime_range_is_a_real_range(self, shipped_families: Families, family: str) -> None:
        runtime = shipped_families.params_of(family).runtime_s

        assert 0 < runtime.low < runtime.high <= 300

    @pytest.mark.parametrize("family", TEMPLATES)
    def test_the_hook_comes_in_the_first_half_of_the_shortest_piece(
        self, shipped_families: Families, family: str
    ) -> None:
        params = shipped_families.params_of(family)

        assert params.hook_deadline.at(params.runtime_s.low) <= params.runtime_s.low / 2

    @pytest.mark.parametrize("family", TEMPLATES)
    def test_more_speech_never_allows_fewer_words(
        self, shipped_families: Families, family: str
    ) -> None:
        bands = [shipped_families.params_of(family).speech_band(mode) for mode in TextMode]
        lows = [band.low for band in bands]
        highs = [band.high for band in bands]

        assert lows == sorted(lows)
        assert highs == sorted(highs)

    def test_the_balanced_default_is_the_doctrine_band_of_the_rates(
        self, shipped_families: Families, shipped_pack: RatePack
    ) -> None:
        low, high = shipped_pack.get("density.screenwriter_doctrine").band

        assert shipped_families.params_of("narrative").speech_band(TextMode.BALANCED) == Band(
            low, high
        )

    def test_the_top_of_speech_first_is_the_pace_of_narration(
        self, shipped_families: Families, shipped_pack: RatePack
    ) -> None:
        pace = shipped_pack.get("tempo.human_audiobook").number * 60

        top = shipped_families.params_of("narrative").speech_band(TextMode.SPEECH_FIRST).high

        assert math.isclose(top, pace, abs_tol=1)

    @pytest.mark.parametrize("family", TEMPLATES)
    @pytest.mark.parametrize("runtime_s", RUNTIMES)
    def test_a_generated_piece_has_no_more_shots_than_a_cut_of_footage(
        self, shipped_families: Families, family: str, runtime_s: int
    ) -> None:
        params = shipped_families.params_of(family)

        generated = params.shot_count_band(Mode.GENERATED, runtime_s)
        footage = params.shot_count_band(Mode.FOOTAGE, runtime_s)

        assert generated.high <= footage.high
        assert generated.low <= footage.low

    @pytest.mark.parametrize(("family", "runtime_s", "stages"), RESEARCH_ROWS)
    def test_the_structure_rows_of_the_research_fit_the_beats_of_their_family(
        self, shipped_families: Families, family: str, runtime_s: int, stages: int
    ) -> None:
        band = shipped_families.params_of(family).beats_per_minute.scaled(runtime_s / 60)

        assert math.floor(band.low) <= stages <= math.ceil(band.high)

    def test_the_default_beats_cover_the_runtime_table_of_the_design(
        self, shipped_families: Families
    ) -> None:
        band = shipped_families.params_of("narrative").beats_per_minute
        table = [(30, 2, 3), (60, 5, 6), (120, 10, 12), (300, 25, 30)]

        assert [
            (math.floor(band.low * s / 60) <= low, high <= math.ceil(band.high * s / 60))
            for s, low, high in table
        ] == [(True, True)] * 4

    def test_speakers_grow_with_the_runtime_up_to_three(self, shipped_families: Families) -> None:
        limits = shipped_families.params_of("narrative").speaker_limits

        assert [limits.at(runtime) for runtime in (30, 120, 121, 300)] == [2, 2, 3, 3]


class TestSoundDefaults:
    def test_a_music_video_keeps_every_stem_on_its_cut(self, shipped_families: Families) -> None:
        assert shipped_families.params_of("music-video").sound == SoundDefaults(0, 0, 0)

    @pytest.mark.parametrize("family", TEMPLATES)
    def test_a_voice_over_leads_by_half_a_second_at_most(
        self, shipped_families: Families, family: str
    ) -> None:
        assert shipped_families.params_of(family).sound.voice_over_lead_s <= 0.5

    def test_the_values_are_dated_and_said_to_be_untested(self, shipped_families: Families) -> None:
        evidence = shipped_families.facts.get("sound").evidence

        assert [entry.verified_on is not None for entry in evidence] == [True] * len(evidence)
        assert any("UNTESTED" in (entry.note or "") for entry in evidence)


class TestRegisterHolds:
    def test_the_five_rows_are_those_of_the_cited_table(self, shipped_families: Families) -> None:
        assert shipped_families.registers == {
            Register.ELEGIAC: HoldBand(4.0, 2.5, 7.0),
            Register.REVERENT: HoldBand(3.5, 2.0, 6.0),
            Register.DREAMLIKE: HoldBand(3.0, 1.5, 5.5),
            Register.WRY: HoldBand(2.0, 1.0, 4.0),
            Register.URGENT: HoldBand(1.2, 0.5, 2.5),
        }

    def test_the_source_is_cited_at_its_commit_with_its_licence(
        self, shipped_families: Families
    ) -> None:
        cited = shipped_families.facts.get("registers").evidence[0]

        assert "calesthio/OpenMontage" in cited.source
        assert "commit 4eab34c" in cited.source
        assert "AGPL-3.0" in cited.population
        assert "no text or code taken" in cited.population

    def test_the_source_is_dated_and_the_use_of_it_untested(
        self, shipped_families: Families
    ) -> None:
        cited, decided = shipped_families.facts.get("registers").evidence

        assert (cited.verified_on is not None, decided.verified_on) == (True, None)
        assert "UNTESTED" in (decided.note or "")


class TestExamplesFit:
    """The two examples of the package contract are pieces the table has to accept."""

    @staticmethod
    def template_of(table: Families, brief: Brief) -> Template | None:
        assert brief.structure_template is not None
        name, _, revision = brief.structure_template.partition("@")
        return table.template(name, int(revision))

    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_template_of_an_example_is_shipped_and_serves_its_family(
        self, shipped_families: Families, make_package: MakePackage, base: str
    ) -> None:
        brief = make_package(base=base).brief

        template = self.template_of(shipped_families, brief)

        assert template is not None
        assert brief.family in template.families

    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_every_beat_of_an_example_has_a_function_the_template_knows(
        self, shipped_families: Families, make_package: MakePackage, base: str
    ) -> None:
        package = make_package(base=base)
        known = shipped_families.function_names(
            package.brief.family, self.template_of(shipped_families, package.brief)
        )

        assert {beat.function for beat in package.script.beats} <= known

    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_an_example_is_inside_the_numbers_of_its_family(
        self, shipped_families: Families, make_package: MakePackage, base: str
    ) -> None:
        package = make_package(base=base)
        params = shipped_families.params_of(package.brief.family)
        runtime = package.brief.runtime_s
        shots = params.shot_count_band(package.brief.mode, runtime)
        beats = params.beats_per_minute.scaled(runtime / 60)

        assert params.runtime_s.contains(runtime)
        assert math.floor(shots.low) <= len(package.shots) <= math.ceil(shots.high)
        assert math.floor(beats.low) <= len(package.script.beats) <= math.ceil(beats.high)


class TestEvidence(EvidenceHygiene):
    @pytest.fixture
    def rows(self, shipped_families: Families) -> Rows:
        return list(shipped_families.rows())

    @pytest.fixture
    def statements(self, shipped_families: Families) -> list[str]:
        return [shipped_families.facts.get(row_id).what for row_id, _ in shipped_families.rows()]


class TestFile(FileHygiene):
    @pytest.fixture
    def data_file(self) -> Path:
        return DEFAULT_PATH
