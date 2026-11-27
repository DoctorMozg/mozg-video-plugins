"""Loading the family table: what is accepted and where the file is read from."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path

import pytest
from document_edits import edited
from dramakit.band import Band
from dramakit.errors import DataFileError, DramaError
from dramakit.families import (
    Coverage,
    Families,
    FamilyParams,
    HoldBand,
    InsertFloors,
    SoundDefaults,
)
from dramakit.families_loader import DEFAULT_PATH, load_families, parse_families
from dramakit.family_terms import ActionWords, Deadline, PrePose
from dramakit.package_terms import Register, TextMode, Turn
from dramakit.rates import RatePack
from dramakit.rates_loader import parse_rates
from dramakit.rules import Mode
from family_docs import SOURCE, Json, refused
from fixtures_families import (
    HOLD_BANDS,
    ONE_SHOT,
    OPPOSITES,
    PRE_POSES,
    STATIC,
    STYLE_PHRASES,
    TAKE_VERBS,
    actions_json,
    coverage_json,
    inserts_json,
    registers_json,
    sound_json,
    style_words_json,
)

MakeJson = Callable[[], Json]


def bands(low: float, high: float) -> Json:
    return {"low": low, "high": high}


# Each row: a parameter, a value for the social family alone, how to read it, what it reads as.
OVERRIDES = [
    pytest.param(
        "beats_per_minute", bands(1, 2), lambda p: p.beats_per_minute, Band(1, 2), id="beats"
    ),
    pytest.param(
        "speech_band",
        {"visual_first": bands(0, 1), "balanced": bands(2, 3), "speech_first": bands(4, 5)},
        lambda p: p.speech_band(TextMode.BALANCED),
        Band(2, 3),
        id="speech band",
    ),
    pytest.param(
        "speaker_limits",
        [{"up_to_s": 60, "speakers": 1}],
        lambda p: p.speaker_limits.at(10),
        1,
        id="speaker limits",
    ),
    pytest.param(
        "location_changes_per_minute", 2, lambda p: p.location_changes_per_minute, 2, id="locations"
    ),
    pytest.param(
        "shot_count_generated",
        [{"runtime_s": 30, "low": 1, "high": 2}],
        lambda p: p.shot_count_band(Mode.GENERATED, 30),
        Band(1, 2),
        id="generated shots",
    ),
    pytest.param("same_size_run", 5, lambda p: p.same_size_run, 5, id="same size"),
    pytest.param("close_up_run", 4, lambda p: p.close_up_run, 4, id="close up"),
    pytest.param(
        "dialogue_only_share",
        {"visual_first": 0.1, "balanced": 0.5, "speech_first": 0.9},
        lambda p: p.dialogue_only_share[TextMode.BALANCED],
        0.5,
        id="dialogue share",
    ),
]


class TestParseValid:
    def test_a_valid_file_becomes_a_table(self, small_families: Families) -> None:
        assert small_families.names == ("narrative", "social")
        assert [t.ref for t in small_families.templates] == ["one-act@1", "recap@2"]

    def test_a_family_without_a_value_of_its_own_takes_the_default(
        self, small_families: Families
    ) -> None:
        narrative = small_families.params_of("narrative")

        assert narrative.runtime_s == Band(30, 300)
        assert narrative.hook_deadline == Deadline(share=0.1)

    def test_a_family_with_a_value_of_its_own_keeps_it(self, small_families: Families) -> None:
        social = small_families.params_of("social")

        assert social.runtime_s == Band(10, 120)
        assert social.hook_deadline == Deadline(seconds=3)

    def test_a_speech_band_that_names_a_rate_takes_the_band_of_the_rate(
        self, small_families: Families
    ) -> None:
        bands = small_families.params_of("narrative").speech_bands

        assert bands == {
            TextMode.VISUAL_FIRST: Band(0, 60),
            TextMode.BALANCED: Band(60, 75),
            TextMode.SPEECH_FIRST: Band(75, 155),
        }

    def test_a_rate_is_read_from_the_pack_given_not_from_the_shipped_one(
        self, families_json: MakeJson, rates_json: MakeJson
    ) -> None:
        rates = rates_json()
        rates["rates"][0].update(low=50.0, high=90.0)

        table = parse_families(families_json(), SOURCE, parse_rates(rates, "the pack"))

        assert table.params_of("social").speech_band(TextMode.BALANCED) == Band(50, 90)

    def test_the_speaker_limits_are_read_in_rows(self, small_families: Families) -> None:
        limits = small_families.params_of("narrative").speaker_limits

        assert [limits.at(runtime) for runtime in (60, 120, 121, 300, 900)] == [2, 2, 3, 3, 3]

    def test_the_shot_counts_are_two_curves_by_origin(self, small_families: Families) -> None:
        narrative = small_families.params_of("narrative")
        social = small_families.params_of("social")

        assert narrative.shot_count_band(Mode.GENERATED, 30) == Band(2, 7)
        assert narrative.shot_count_band(Mode.FOOTAGE, 30) == Band(8, 20)
        assert social.shot_count_band(Mode.FOOTAGE, 30) == Band(8, 15)
        assert social.shot_count_band(Mode.GENERATED, 30) == Band(2, 7)

    @pytest.mark.parametrize(("name", "value", "read", "expected"), OVERRIDES)
    def test_every_parameter_can_be_overridden_for_one_family(
        self,
        families_json: MakeJson,
        small_pack: RatePack,
        name: str,
        value: object,
        read: Callable[[FamilyParams], object],
        expected: object,
    ) -> None:
        data = families_json()
        data["parameters"][name]["by_family"] = {"social": value}

        table = parse_families(data, SOURCE, small_pack)

        assert read(table.params_of("social")) == expected
        assert read(table.params_of("narrative")) != expected

    def test_the_plain_numbers_are_read(self, small_families: Families) -> None:
        params = small_families.params_of("narrative")

        assert params.location_changes_per_minute == 1
        assert (params.same_size_run, params.close_up_run) == (3, 2)
        assert params.dialogue_only_share[TextMode.BALANCED] == 0.67

    def test_a_template_keeps_its_stages_and_placements(self, small_families: Families) -> None:
        one_act = small_families.template("one-act", 1)

        assert one_act is not None
        assert one_act.families == ("narrative", "social")
        assert one_act.stages == ("hook", "catalyst", "development", "turn", "ending")
        assert one_act.hook_stage == "hook"
        assert one_act.catalyst is not None
        assert (one_act.catalyst.stage, one_act.catalyst.share) == ("catalyst", Band(0.1, 0.2))
        assert one_act.exposition is None

    def test_a_template_may_leave_the_optional_keys_out(self, small_families: Families) -> None:
        recap = small_families.template("recap", 2)

        assert recap is not None
        assert (recap.hook_stage, recap.catalyst, recap.exposition) == (None, None, None)

    def test_the_camera_words_are_read(self, small_families: Families) -> None:
        camera = small_families.camera

        assert camera.sizes == ("wide", "medium", "close-up")
        assert camera.close_sizes == {"close-up"}
        assert camera.still_movements == {"static"}
        assert camera.people_first_sizes == {"medium", "close-up"}

    def test_the_face_words_are_read(self, small_families: Families) -> None:
        faces = small_families.faces

        assert faces.wide_sizes == {"wide"}
        assert faces.open_mouth == ("mouth open", "mid-word")

    def test_a_table_without_style_words_has_none(self, small_families: Families) -> None:
        assert small_families.style is None

    def test_the_style_words_are_read_by_kind(
        self, families_json: MakeJson, small_pack: RatePack
    ) -> None:
        data = families_json()
        data["style_words"] = style_words_json()

        style = parse_families(data, SOURCE, small_pack).style

        assert style is not None
        assert dict(style.phrases) == STYLE_PHRASES

    def test_each_kind_of_style_word_is_a_row_a_rule_can_name(
        self, families_json: MakeJson, small_pack: RatePack
    ) -> None:
        data = families_json()
        data["style_words"] = style_words_json()

        table = parse_families(data, SOURCE, small_pack)

        assert [row_id for row_id, _ in table.rows()][-3:] == [
            "style_words.setting",
            "style_words.edit",
            "style_words.colour",
        ]
        assert table.facts.get("style_words.edit").what == "The edit words of a style line."

    def test_every_row_has_an_id_that_a_rule_can_name(self, small_families: Families) -> None:
        ids = [row_id for row_id, _ in small_families.rows()]

        assert ids == [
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
            "template.one-act.1",
            "template.recap.2",
            "camera",
            "faces",
        ]

    def test_a_row_keeps_what_it_says_and_its_evidence(self, small_families: Families) -> None:
        row = small_families.facts.get("template.recap.2")

        assert row.what == "A recap of work shown in footage."
        assert [entry.source for entry in row.evidence] == ["the design"]


def with_actions(data: Json, edits: Json | None = None) -> Json:
    """The small table with the action words, edited by paths under `actions`."""
    return edited({**data, "actions": actions_json()}, edits or {})


class TestActionWords:
    def test_a_table_without_action_words_has_none(self, small_families: Families) -> None:
        assert small_families.actions is None

    def test_the_action_words_are_read_by_list(
        self, families_json: MakeJson, small_pack: RatePack
    ) -> None:
        actions = parse_families(with_actions(families_json()), SOURCE, small_pack).actions

        assert actions == ActionWords(
            one_shot=ONE_SHOT,
            static=STATIC,
            opposites=OPPOSITES,
            pre_poses=PRE_POSES,
            take_verbs=TAKE_VERBS,
        )

    def test_a_pre_pose_without_a_turn_gives_the_face_no_turn(
        self, families_json: MakeJson, small_pack: RatePack
    ) -> None:
        actions = parse_families(with_actions(families_json()), SOURCE, small_pack).actions

        assert actions is not None
        assert [(pose.verb, pose.turn) for pose in actions.pre_poses] == [
            ("stands up", None),
            ("turns around", Turn.BACK),
        ]

    def test_each_list_is_a_row_a_rule_can_name(
        self, families_json: MakeJson, small_pack: RatePack
    ) -> None:
        table = parse_families(with_actions(families_json()), SOURCE, small_pack)

        assert [row_id for row_id, _ in table.rows()][-5:] == [
            "actions.one_shot",
            "actions.static",
            "actions.opposites",
            "actions.pre_poses",
            "actions.take_verbs",
        ]
        assert table.facts.get("actions.pre_poses").what == "The pre_poses row."

    def test_the_style_and_action_words_are_read_side_by_side(
        self, families_json: MakeJson, small_pack: RatePack
    ) -> None:
        data = with_actions(families_json(), {"style_words": style_words_json()})

        table = parse_families(data, SOURCE, small_pack)

        assert (table.style is not None, table.actions is not None) == (True, True)

    @pytest.mark.parametrize(
        ("edits", "message"),
        [
            pytest.param(
                {"actions.extra": {}}, "actions has unknown keys ['extra']", id="unknown row"
            ),
            pytest.param(
                {"actions.static": None},
                "actions.static must be an object, got null",
                id="null row",
            ),
            pytest.param(
                {"actions.static.pairs": []},
                "actions.static has unknown keys ['pairs']",
                id="key of another row",
            ),
            pytest.param(
                {"actions.one_shot.evidence": []},
                "needs at least one evidence entry",
                id="no evidence",
            ),
            pytest.param(
                {"actions.take_verbs.words": "takes"},
                "actions.take_verbs.words must be a list, got text",
                id="words text",
            ),
            pytest.param(
                {"actions.one_shot.words": ["nods", 3]},
                "actions.one_shot.words[1] must be text, got a number",
                id="word number",
            ),
            pytest.param(
                {"actions.one_shot.words": []},
                "actions: the one-shot verbs need at least one phrase",
                id="no verb",
            ),
            pytest.param(
                {"actions.one_shot.words": ["nods", "--"]},
                "actions: a phrase of the one-shot verbs holds no words",
                id="no letters",
            ),
            pytest.param(
                {"actions.static.words": ["stands", "Stands"]},
                "actions: the static verbs list one phrase twice: ['Stands', 'stands']",
                id="twice",
            ),
            pytest.param(
                {"actions.static.words": ["stands", "sits-down"]},
                "actions: a verb is done in one move or in none, not both: ['sits down']",
                id="both lists",
            ),
            pytest.param(
                {"actions.opposites.pairs": [["opens"]]},
                "actions.opposites.pairs[0] holds two moves, got 1",
                id="one move",
            ),
            pytest.param(
                {"actions.opposites.pairs": [["opens", "Opens"]]},
                "actions: an opposite pair holds two different moves, got ['opens', 'Opens']",
                id="same move",
            ),
            pytest.param(
                {"actions.opposites.pairs": [["opens", "closes"], ["closes", "opens"]]},
                "actions: the opposite pairs list ['closes', 'opens'] twice",
                id="pair reversed",
            ),
            pytest.param(
                {"actions.opposites.pairs": []},
                "actions: the opposite pairs need at least one pair",
                id="no pair",
            ),
            pytest.param(
                {"actions.pre_poses.poses[1].turn": "sideways"},
                "actions.pre_poses.poses[1].turn must be one of",
                id="unknown turn",
            ),
            pytest.param(
                {"actions.pre_poses.poses[0].mood": "calm"},
                "actions.pre_poses.poses[0] has unknown keys ['mood']",
                id="unknown pose key",
            ),
            pytest.param(
                {"actions.pre_poses.poses[0].start": "  "},
                "the start pose of a pre-pose must be a non-empty text",
                id="blank start",
            ),
            pytest.param(
                {"actions.pre_poses.poses[1].verb": "Stands-up"},
                "actions: the verbs of the pre-poses list one phrase twice",
                id="verb twice",
            ),
            pytest.param(
                {"actions.pre_poses.poses": []},
                "actions: the verbs of the pre-poses need at least one phrase",
                id="no pose",
            ),
        ],
    )
    def test_a_faulty_list_is_refused_with_its_place(
        self, families_json: MakeJson, small_pack: RatePack, edits: Json, message: str
    ) -> None:
        assert message in refused(with_actions(families_json(), edits), small_pack)

    def test_a_faulty_list_leaves_the_rest_of_the_file_read(
        self, families_json: MakeJson, small_pack: RatePack
    ) -> None:
        data = with_actions(families_json(), {"actions.static": None, "camera.sizes": "wide"})

        assert "(2 problem(s))" in refused(data, small_pack)

    def test_a_pre_pose_made_by_hand_must_name_a_turn(self) -> None:
        with pytest.raises(ValueError, match=re.escape("must be a Turn")):
            PrePose("turns around", "back to the camera", "back")  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "pair", [("opens",), ("opens", "closes", "opens")], ids=["one", "three"]
    )
    def test_a_pair_made_by_hand_holds_two_moves(self, pair: tuple[str, ...]) -> None:
        with pytest.raises(ValueError, match=re.escape("an opposite pair holds two moves")):
            ActionWords(
                one_shot=ONE_SHOT,
                static=STATIC,
                opposites=(pair,),  # type: ignore[arg-type]
                pre_poses=PRE_POSES,
                take_verbs=TAKE_VERBS,
            )


def with_sound(data: Json, edits: Json | None = None) -> Json:
    """The small table with the sound defaults, edited by paths under `parameters.sound`."""
    parameters = {**data["parameters"], "sound": sound_json()}
    return edited({**data, "parameters": parameters}, edits or {})


class TestSoundDefaults:
    def test_a_table_without_them_keeps_every_stem_on_its_cut(
        self, small_families: Families
    ) -> None:
        sounds = [small_families.params_of(name).sound for name in small_families.names]

        assert sounds == [SoundDefaults(0, 0, 0)] * 2
        assert "sound" not in [row_id for row_id, _ in small_families.rows()]

    def test_each_family_reads_the_default_or_its_own(
        self, families_json: MakeJson, small_pack: RatePack
    ) -> None:
        table = parse_families(with_sound(families_json()), SOURCE, small_pack)

        assert [table.params_of(name).sound for name in table.names] == [
            SoundDefaults(bed_lead_s=1, bed_tail_s=1.5, voice_over_lead_s=0.5),
            SoundDefaults(bed_lead_s=0, bed_tail_s=0.5, voice_over_lead_s=0),
        ]

    def test_the_row_comes_after_the_other_parameters_with_its_evidence(
        self, families_json: MakeJson, small_pack: RatePack
    ) -> None:
        table = parse_families(with_sound(families_json()), SOURCE, small_pack)
        ids = [row_id for row_id, _ in table.rows()]

        assert ids[ids.index("dialogue_only_share") + 1] == "sound"
        assert table.facts.get("sound").what == "How far sound runs past a cut."

    @pytest.mark.parametrize(
        ("edits", "message"),
        [
            pytest.param(
                {"parameters.sound.default.bed_tail_s": -0.5},
                "parameters.sound.default: the tail of a bed must be a number, 0 or more, got -0.5",
                id="negative",
            ),
            pytest.param(
                {"parameters.sound.by_family.social.voice_over_lead_s": "0.5"},
                "parameters.sound.by_family.social.voice_over_lead_s must be a finite number, "
                "got text",
                id="no number",
            ),
            pytest.param(
                {"parameters.sound.default": {"bed_tail_s": 1, "voice_over_lead_s": 0}},
                "parameters.sound.default is missing ['bed_lead_s']",
                id="missing",
            ),
            pytest.param(
                {"parameters.sound.default.music_lead_s": 1},
                "parameters.sound.default has unknown keys ['music_lead_s']",
                id="unknown",
            ),
        ],
    )
    def test_a_faulty_value_is_refused_with_its_place(
        self, families_json: MakeJson, small_pack: RatePack, edits: Json, message: str
    ) -> None:
        assert message in refused(with_sound(families_json(), edits), small_pack)

    def test_a_lead_made_by_hand_is_never_negative(self) -> None:
        with pytest.raises(ValueError, match=re.escape("the lead of a voice-over must be")):
            SoundDefaults(voice_over_lead_s=-1)


def with_coverage(data: Json, edits: Json | None = None) -> Json:
    """The small table with the coverage row, edited by paths under `parameters.coverage`."""
    parameters = {**data["parameters"], "coverage": coverage_json()}
    return edited({**data, "parameters": parameters}, edits or {})


def with_inserts(data: Json, edits: Json | None = None) -> Json:
    """The small table with the inserts row, edited by paths under `parameters.inserts`."""
    parameters = {**data["parameters"], "inserts": inserts_json()}
    return edited({**data, "parameters": parameters}, edits or {})


class TestInsertFloors:
    def test_a_table_without_it_asks_no_insert(self, small_families: Families) -> None:
        assert [small_families.params_of(name).inserts for name in small_families.names] == [
            None,
            None,
        ]
        assert "inserts" not in [row_id for row_id, _ in small_families.rows()]

    def test_each_family_reads_the_default_or_its_own(
        self, families_json: MakeJson, small_pack: RatePack
    ) -> None:
        table = parse_families(with_inserts(families_json()), SOURCE, small_pack)

        assert [table.params_of(name).inserts for name in table.names] == [
            InsertFloors(6, 5, 0.5),
            InsertFloors(8, 4, 1),
        ]

    @pytest.mark.parametrize(
        ("edits", "message"),
        [
            pytest.param(
                {"parameters.inserts.default.scene_s": 0},
                "parameters.inserts.default: the scene length that asks an insert must be",
                id="no scene length",
            ),
            pytest.param(
                {"parameters.inserts.default.every_s": -1},
                "parameters.inserts.default: the seconds of main line for each dense",
                id="negative spacing",
            ),
            pytest.param(
                {"parameters.inserts.default.anchor_s": 0},
                "parameters.inserts.default: the reach of an insert anchor must be",
                id="no reach",
            ),
            pytest.param(
                {"parameters.inserts.default.gap": 1},
                "parameters.inserts.default has unknown keys ['gap']",
                id="unknown",
            ),
        ],
    )
    def test_a_faulty_value_is_refused_with_its_place(
        self, families_json: MakeJson, small_pack: RatePack, edits: Json, message: str
    ) -> None:
        assert message in refused(with_inserts(families_json(), edits), small_pack)


class TestCoverage:
    def test_a_table_without_it_asks_nothing_of_a_scene(self, small_families: Families) -> None:
        assert [small_families.params_of(name).coverage for name in small_families.names] == [
            None,
            None,
        ]
        assert "coverage" not in [row_id for row_id, _ in small_families.rows()]

    def test_each_family_reads_the_default_or_its_own(
        self, families_json: MakeJson, small_pack: RatePack
    ) -> None:
        table = parse_families(with_coverage(families_json()), SOURCE, small_pack)

        assert [table.params_of(name).coverage for name in table.names] == [
            Coverage(3, ("wide",), ("close-up",), 1),
            Coverage(4, ("wide",), ("medium", "close-up"), 2),
        ]

    @pytest.mark.parametrize(
        ("edits", "message"),
        [
            pytest.param(
                {"parameters.coverage.default.size_step": 0},
                "parameters.coverage.default: the size step must be a whole number, 1 or more",
                id="no step",
            ),
            pytest.param(
                {"parameters.coverage.default.scene_shots": 1},
                "parameters.coverage.default: the scene shots must be a whole number, 2 or more",
                id="one shot",
            ),
            pytest.param(
                {"parameters.coverage.default.far_sizes": []},
                "parameters.coverage.default: far_sizes of the coverage names no size",
                id="no far size",
            ),
            pytest.param(
                {"parameters.coverage.default.near_sizes": ["wide"]},
                "a size is far or near, not both: ['wide']",
                id="a size on both sides",
            ),
            pytest.param(
                {"parameters.coverage.default.far_sizes": ["huge"]},
                "the coverage of narrative names sizes outside the camera sizes: ['huge']",
                id="off the ladder",
            ),
            pytest.param(
                {"parameters.coverage.default.depth": 1},
                "parameters.coverage.default has unknown keys ['depth']",
                id="unknown",
            ),
        ],
    )
    def test_a_faulty_value_is_refused_with_its_place(
        self, families_json: MakeJson, small_pack: RatePack, edits: Json, message: str
    ) -> None:
        assert message in refused(with_coverage(families_json(), edits), small_pack)


def with_registers(data: Json, edits: Json | None = None) -> Json:
    """The small table with the hold bands, edited by paths under `registers`."""
    return edited({**data, "registers": registers_json()}, edits or {})


class TestRegisterHolds:
    def test_a_table_without_them_has_none(self, small_families: Families) -> None:
        assert small_families.registers is None
        assert "registers" not in [row_id for row_id, _ in small_families.rows()]

    def test_each_register_reads_its_band(
        self, families_json: MakeJson, small_pack: RatePack
    ) -> None:
        table = parse_families(with_registers(families_json()), SOURCE, small_pack)

        assert table.registers == {
            Register(name): HoldBand(base, low, high)
            for name, (base, low, high) in HOLD_BANDS.items()
        }

    def test_the_bands_are_one_row_a_rule_can_name(
        self, families_json: MakeJson, small_pack: RatePack
    ) -> None:
        table = parse_families(with_registers(families_json()), SOURCE, small_pack)

        assert [row_id for row_id, _ in table.rows()][-1] == "registers"
        assert table.facts.get("registers").what == "How long a shot holds in each register."

    @pytest.mark.parametrize(
        ("edits", "message"),
        [
            pytest.param(
                {"registers.bands.wry.base_s": 5},
                "registers.bands.wry: a hold band runs from its shortest hold over its base to its "
                "longest; got min 1 s, base 5 s, max 4 s",
                id="base above the band",
            ),
            pytest.param(
                {"registers.bands.urgent.min_s": 1.5},
                "registers.bands.urgent: a hold band runs from its shortest hold over its base to "
                "its longest; got min 1.5 s, base 1 s, max 2.5 s",
                id="base below the band",
            ),
            pytest.param(
                {"registers.bands.elegiac.min_s": 0},
                "registers.bands.elegiac: the shortest hold must be",
                id="no hold",
            ),
            pytest.param(
                {"registers.bands.dreamlike.max_s": "5"},
                "registers.bands.dreamlike.max_s must be a finite number, got text",
                id="no number",
            ),
            pytest.param(
                {"registers.bands.reverent": {"base_s": 3.5, "min_s": 2}},
                "registers.bands.reverent is missing ['max_s']",
                id="missing seconds",
            ),
            pytest.param(
                {"registers.bands.solemn": {"base_s": 3, "min_s": 2, "max_s": 4}},
                "registers.bands has unknown keys ['solemn']",
                id="unknown register",
            ),
            pytest.param(
                {"registers.note": "x"},
                "registers has unknown keys ['note']",
                id="unknown key",
            ),
        ],
    )
    def test_a_faulty_band_is_refused_with_its_place(
        self, families_json: MakeJson, small_pack: RatePack, edits: Json, message: str
    ) -> None:
        assert message in refused(with_registers(families_json(), edits), small_pack)

    def test_a_table_missing_a_register_is_refused(
        self, families_json: MakeJson, small_pack: RatePack
    ) -> None:
        data = with_registers(families_json())
        data["registers"]["bands"].pop("wry")

        assert "registers.bands is missing ['wry']" in refused(data, small_pack)

    def test_a_table_made_by_hand_covers_every_register(
        self, make_families: Callable[..., Families]
    ) -> None:
        with pytest.raises(ValueError, match="the hold bands must cover the registers"):
            make_families(registers={Register.WRY: HoldBand(2, 1, 4)})

    def test_a_band_may_hold_its_base_at_either_end(self) -> None:
        assert (HoldBand(1, 1, 2).min_s, HoldBand(2, 1, 2).max_s) == (1, 2)


class TestLoadFile:
    def test_the_shipped_file_is_where_the_loader_looks(self) -> None:
        assert DEFAULT_PATH.name == "families.json"
        assert DEFAULT_PATH.parent.name == "data"
        assert DEFAULT_PATH.is_file()

    def test_a_file_is_loaded_from_a_path(
        self, tmp_path: Path, families_json: MakeJson, small_pack: RatePack
    ) -> None:
        target = tmp_path / "families.json"
        target.write_text(json.dumps(families_json()), encoding="utf-8")

        table = load_families(small_pack, target)

        assert table.names == ("narrative", "social")

    def test_a_missing_file_is_a_data_file_error_that_names_it(
        self, tmp_path: Path, small_pack: RatePack
    ) -> None:
        with pytest.raises(DataFileError, match=r"missing\.json"):
            load_families(small_pack, tmp_path / "missing.json")

    @pytest.mark.parametrize("text", ["", "{", "[1, 2", '{"families": NaN}'])
    def test_a_file_that_is_not_json_is_a_data_file_error(
        self, tmp_path: Path, small_pack: RatePack, text: str
    ) -> None:
        target = tmp_path / "families.json"
        target.write_text(text, encoding="utf-8")

        with pytest.raises(DramaError):
            load_families(small_pack, target)

    def test_a_faulty_file_names_its_path(
        self, tmp_path: Path, families_json: MakeJson, small_pack: RatePack
    ) -> None:
        data = families_json()
        data.pop("camera")
        target = tmp_path / "families.json"
        target.write_text(json.dumps(data), encoding="utf-8")

        with pytest.raises(DataFileError, match=re.escape(str(target))):
            load_families(small_pack, target)


# The optional one-number rows, each with the name its refusal gives a value not positive.
ONE_VALUE_ROWS = {
    "max_uncut_s": "the longest stretch without a cut",
    "end_card_s": "the hold of an end card",
    "brand_by_s": "the second the brand shows by",
    "version_min_s": "the shortest cut-down",
}


@pytest.mark.parametrize("parameter", sorted(ONE_VALUE_ROWS))
class TestOneValueForEveryFamily:
    def test_a_table_without_it_has_none(self, small_families: Families, parameter: str) -> None:
        values = [
            getattr(small_families.params_of(name), parameter) for name in small_families.names
        ]

        assert values == [None, None]
        assert parameter not in [row_id for row_id, _ in small_families.rows()]

    def test_every_family_reads_the_one_value(
        self, families_json: MakeJson, small_pack: RatePack, parameter: str
    ) -> None:
        data = families_json()
        row = {"what": "One number.", "default": 4, "evidence": inserts_json()["evidence"]}
        data["parameters"] = {**data["parameters"], parameter: row}

        table = parse_families(data, SOURCE, small_pack)

        assert [getattr(table.params_of(name), parameter) for name in table.names] == [4.0, 4.0]

    @pytest.mark.parametrize("value", [0, -1])
    def test_a_value_that_is_not_positive_is_refused_with_its_place(
        self, families_json: MakeJson, small_pack: RatePack, value: int, parameter: str
    ) -> None:
        data = families_json()
        row = {"what": "One number.", "default": value, "evidence": inserts_json()["evidence"]}
        data["parameters"] = {**data["parameters"], parameter: row}

        assert f"{ONE_VALUE_ROWS[parameter]} must be a positive number" in refused(data, small_pack)
