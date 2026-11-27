"""The rows of the family file and the structure templates, as the entries `data` shows."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from data_docs import SOURCE, entry_of, exactly, ids, with_two_recaps
from dramakit.band import Band
from dramakit.data_entry import find_entry
from dramakit.data_families import family_entries, template_entries
from dramakit.errors import DataFileError
from dramakit.facts import Fact, FactTable
from dramakit.families import (
    Coverage,
    Families,
    FamilyParams,
    HoldBand,
    InsertFloors,
    SoundDefaults,
)
from dramakit.families_loader import parse_families
from dramakit.family_terms import (
    ActionRow,
    CameraVocabulary,
    Curve,
    CurvePoint,
    Deadline,
    FaceWords,
    SpeakerLimit,
    SpeakerLimits,
    StyleKind,
    StyleWords,
)
from dramakit.package_terms import Register, TextMode
from dramakit.rates import RatePack
from dramakit.rules import Mode
from fixtures_families import STYLE_PHRASES, action_words

Json = dict[str, Any]
MakeFamilies = Callable[..., Families]
MakeCamera = Callable[..., CameraVocabulary]
MakeFaces = Callable[..., FaceWords]

ROW_IDS = [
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

SPEECH = {
    "visual_first": {"low": 0, "high": 60},
    "balanced": {"low": 60, "high": 75},
    "speech_first": {"low": 75, "high": 155},
}
SHARES = {"visual_first": 0.34, "balanced": 0.67, "speech_first": 1}
LIMITS = [{"up_to_s": 120, "speakers": 2}, {"up_to_s": 300, "speakers": 3}]


def points(*rows: tuple[float, float, float]) -> list[Json]:
    return [{"runtime_s": at, "band": {"low": low, "high": high}} for at, low, high in rows]


# The small table: what each parameter row gives for its two families.
PARAMETERS = [
    pytest.param(
        "runtime_s",
        {"narrative": {"low": 30, "high": 300}, "social": {"low": 10, "high": 120}},
        id="a band with an own value for one family",
    ),
    pytest.param(
        "beats_per_minute",
        {"narrative": {"low": 4, "high": 6}, "social": {"low": 4, "high": 6}},
        id="a band both families share",
    ),
    pytest.param(
        "hook_deadline",
        {
            "narrative": {"seconds": None, "share": 0.1},
            "social": {"seconds": 3, "share": None},
        },
        id="a deadline in a share and one in seconds",
    ),
    pytest.param(
        "speech_band",
        {"narrative": SPEECH, "social": SPEECH},
        id="bands per text mode, one of them read from the rates",
    ),
    pytest.param(
        "speaker_limits",
        {"narrative": LIMITS, "social": LIMITS},
        id="the rows of the speaker limits",
    ),
    pytest.param("location_changes_per_minute", {"narrative": 1, "social": 1}, id="a number"),
    pytest.param(
        "shot_count_generated",
        {
            "narrative": points((30, 2, 7), (60, 4, 15)),
            "social": points((30, 2, 7), (60, 4, 15)),
        },
        id="the points of a curve",
    ),
    pytest.param(
        "shot_count_footage",
        {
            "narrative": points((30, 8, 20), (60, 15, 30)),
            "social": points((30, 8, 15), (60, 15, 30)),
        },
        id="a curve that one family draws differently",
    ),
    pytest.param("same_size_run", {"narrative": 3, "social": 3}, id="a whole number"),
    pytest.param("close_up_run", {"narrative": 2, "social": 2}, id="another whole number"),
    pytest.param(
        "dialogue_only_share",
        {"narrative": SHARES, "social": SHARES},
        id="a share per text mode",
    ),
]


def band(data: Json) -> Band:
    return Band(data["low"], data["high"])


def curve(data: list[Json]) -> Curve:
    return Curve(tuple(CurvePoint(point["runtime_s"], band(point["band"])) for point in data))


def limits(data: list[Json]) -> SpeakerLimits:
    return SpeakerLimits(tuple(SpeakerLimit(row["up_to_s"], row["speakers"]) for row in data))


def by_mode(data: Json, make: Callable[[Any], object]) -> dict[TextMode, object]:
    return {TextMode(mode): make(value) for mode, value in data.items()}


# What the checks read for a row, and how to make it again from what `data` shows.
ROUND_TRIPS: dict[str, tuple[Callable[[Any], object], Callable[[FamilyParams], object]]] = {
    "runtime_s": (band, lambda params: params.runtime_s),
    "beats_per_minute": (band, lambda params: params.beats_per_minute),
    "hook_deadline": (lambda data: Deadline(**data), lambda params: params.hook_deadline),
    "speech_band": (lambda data: by_mode(data, band), lambda params: dict(params.speech_bands)),
    "speaker_limits": (limits, lambda params: params.speaker_limits),
    "location_changes_per_minute": (float, lambda params: params.location_changes_per_minute),
    "shot_count_generated": (curve, lambda params: params.shot_counts[Mode.GENERATED]),
    "shot_count_footage": (curve, lambda params: params.shot_counts[Mode.FOOTAGE]),
    "same_size_run": (int, lambda params: params.same_size_run),
    "close_up_run": (int, lambda params: params.close_up_run),
    "dialogue_only_share": (
        lambda data: by_mode(data, float),
        lambda params: dict(params.dialogue_only_share),
    ),
    "sound": (lambda data: SoundDefaults(**data), lambda params: params.sound),
    "coverage": (lambda data: Coverage(**data), lambda params: params.coverage),
    "inserts": (lambda data: InsertFloors(**data), lambda params: params.inserts),
    "max_uncut_s": (float, lambda params: params.max_uncut_s),
    "end_card_s": (float, lambda params: params.end_card_s),
    "brand_by_s": (float, lambda params: params.brand_by_s),
    "version_min_s": (float, lambda params: params.version_min_s),
}


class TestFamilyEntries:
    def test_every_row_of_the_file_is_an_entry_in_the_order_the_file_is_read(
        self, small_families: Families
    ) -> None:
        assert ids(family_entries(small_families)) == ROW_IDS

    def test_the_ids_are_those_a_rule_names_after_family(self, small_families: Families) -> None:
        assert ids(family_entries(small_families)) == [row for row, _ in small_families.rows()]

    @pytest.mark.parametrize(("row", "values"), PARAMETERS)
    def test_a_parameter_row_gives_its_value_for_each_family(
        self, small_families: Families, row: str, values: Json
    ) -> None:
        assert entry_of(family_entries(small_families), row).values == values

    def test_the_families_come_in_the_order_the_file_names_them(
        self, families_json: Callable[[], Json], small_pack: RatePack
    ) -> None:
        data = families_json()
        data["families"] = ["social", "narrative"]
        families = parse_families(data, "families.json", small_pack)

        shown = entry_of(family_entries(families), "runtime_s").values

        assert list(shown) == ["social", "narrative"]

    def test_a_parameter_row_has_the_statement_and_the_sources_of_the_file(
        self, small_families: Families
    ) -> None:
        row = entry_of(family_entries(small_families), "runtime_s")
        fact = small_families.facts.get("runtime_s")

        assert (row.what, row.evidence, row.summary) == (fact.what, fact.evidence, "")

    def test_a_template_row_gives_the_template_and_names_the_families_it_serves(
        self, small_families: Families
    ) -> None:
        row = entry_of(family_entries(small_families), "template.one-act.1")

        assert dict(row.values) == {
            "families": ["narrative", "social"],
            "stages": ["hook", "catalyst", "development", "turn", "ending"],
            "hook_stage": "hook",
            "catalyst": {"stage": "catalyst", "share": {"low": 0.1, "high": 0.2}},
            "exposition": None,
        }
        assert row.summary == "narrative, social"

    def test_a_template_row_is_found_by_its_row_id_and_by_nothing_else(
        self, small_families: Families
    ) -> None:
        row = entry_of(family_entries(small_families), "template.one-act.1")

        assert row.aliases == ()

    def test_the_camera_row_lists_the_words_of_the_three_fields(
        self, small_families: Families
    ) -> None:
        row = entry_of(family_entries(small_families), "camera")

        assert dict(row.values) == {
            "sizes": ["wide", "medium", "close-up"],
            "angles": ["eye level", "low angle"],
            "movements": ["static", "push in"],
            "close_sizes": ["close-up"],
            "still_movements": ["static"],
            "people_first_sizes": ["medium", "close-up"],
        }

    def test_the_subsets_of_the_camera_words_keep_the_order_of_the_full_lists(
        self, make_families: MakeFamilies, make_camera: MakeCamera
    ) -> None:
        camera = make_camera(
            sizes=("wide", "medium", "close-up"),
            close_sizes=frozenset({"close-up", "wide"}),
            movements=("static", "push in", "pan"),
            still_movements=frozenset({"pan", "static"}),
            people_first_sizes=frozenset({"close-up", "medium"}),
        )

        row = entry_of(family_entries(make_families(camera=camera)), "camera")

        assert (
            row.values["close_sizes"],
            row.values["still_movements"],
            row.values["people_first_sizes"],
        ) == (["wide", "close-up"], ["static", "pan"], ["medium", "close-up"])

    def test_the_wide_sizes_keep_the_order_of_the_camera_sizes(
        self, make_families: MakeFamilies, make_camera: MakeCamera, make_faces: MakeFaces
    ) -> None:
        camera = make_camera(
            sizes=("extreme wide", "wide", "medium", "close-up"),
            close_sizes=frozenset({"close-up"}),
        )
        faces = make_faces(wide_sizes=frozenset({"wide", "extreme wide"}))

        row = entry_of(family_entries(make_families(camera=camera, faces=faces)), "faces")

        assert row.values == {
            "wide_sizes": ["extreme wide", "wide"],
            "open_mouth": ["mouth open", "mid-word"],
        }

    def test_each_kind_of_style_word_is_a_row_with_its_words_in_order(
        self, make_families: MakeFamilies
    ) -> None:
        facts = FactTable({kind.row: Fact(f"The {kind} words.", (SOURCE,)) for kind in StyleKind})

        entries = family_entries(make_families(style=StyleWords(STYLE_PHRASES), facts=facts))

        assert [(entry.id, entry.what, dict(entry.values)) for entry in entries] == [
            (kind.row, f"The {kind} words.", {"words": list(STYLE_PHRASES[kind])})
            for kind in StyleKind
        ]

    def test_each_action_row_shows_its_list_in_order(self, make_families: MakeFamilies) -> None:
        facts = FactTable({row.row: Fact(f"The {row} words.", (SOURCE,)) for row in ActionRow})

        entries = family_entries(make_families(actions=action_words(), facts=facts))

        assert [(entry.id, dict(entry.values)) for entry in entries] == [
            ("actions.one_shot", {"words": ["nods", "sits down", "stands up"]}),
            ("actions.static", {"words": ["stands", "waits"]}),
            ("actions.opposites", {"pairs": [["sits down", "stands up"], ["opens", "closes"]]}),
            (
                "actions.pre_poses",
                {
                    "poses": [
                        {"verb": "stands up", "start": "seated", "turn": None},
                        {"verb": "turns around", "start": "back to the camera", "turn": "back"},
                    ]
                },
            ),
            ("actions.take_verbs", {"words": ["takes", "picks up"]}),
        ]

    def test_the_registers_row_gives_the_band_of_each_register_in_order(
        self, make_families: MakeFamilies
    ) -> None:
        facts = FactTable({"registers": Fact("The holds by register.", (SOURCE,))})
        bands = {register: HoldBand(2, 1, 3) for register in reversed(Register)}

        row = entry_of(family_entries(make_families(registers=bands, facts=facts)), "registers")

        assert (row.what, list(row.values)) == (
            "The holds by register.",
            ["urgent", "wry", "dreamlike", "reverent", "elegiac"],
        )
        assert row.values["wry"] == {"base_s": 2, "min_s": 1, "max_s": 3}

    def test_a_registers_row_without_bands_is_a_row_no_view_knows(
        self, make_families: MakeFamilies
    ) -> None:
        facts = FactTable({"registers": Fact("The holds by register.", (SOURCE,))})
        message = (
            "the family file has a row 'registers' that `data` cannot show; "
            "teach data_families.py what it holds"
        )

        with pytest.raises(DataFileError, match=exactly(message)):
            family_entries(make_families(facts=facts))

    def test_an_action_row_without_action_words_is_a_row_no_view_knows(
        self, make_families: MakeFamilies
    ) -> None:
        facts = FactTable({"actions.static": Fact("The static verbs.", (SOURCE,))})

        message = (
            "the family file has a row 'actions.static' that `data` cannot show; "
            "teach data_families.py what it holds"
        )

        with pytest.raises(DataFileError, match=exactly(message)):
            family_entries(make_families(facts=facts))

    def test_a_style_row_without_style_words_is_a_row_no_view_knows(
        self, make_families: MakeFamilies
    ) -> None:
        facts = FactTable({"style_words.edit": Fact("The edit words.", (SOURCE,))})

        message = (
            "the family file has a row 'style_words.edit' that `data` cannot show; "
            "teach data_families.py what it holds"
        )

        with pytest.raises(DataFileError, match=exactly(message)):
            family_entries(make_families(facts=facts))

    def test_a_row_that_no_view_knows_stops_the_listing_and_says_which(
        self, make_families: MakeFamilies
    ) -> None:
        facts = FactTable(
            {
                "camera": Fact("The camera words.", (SOURCE,)),
                "mystery": Fact("A row nobody taught the view.", (SOURCE,)),
            }
        )
        message = (
            "the family file has a row 'mystery' that `data` cannot show; "
            "teach data_families.py what it holds"
        )

        with pytest.raises(DataFileError, match=exactly(message)):
            family_entries(make_families(facts=facts))


class TestTemplateEntries:
    def test_each_template_is_named_as_a_brief_names_it(self, small_families: Families) -> None:
        assert ids(template_entries(small_families)) == ["one-act@1", "recap@2"]

    def test_the_name_without_the_revision_is_an_alias(self, small_families: Families) -> None:
        assert [each.aliases for each in template_entries(small_families)] == [
            ("one-act",),
            ("recap",),
        ]

    def test_a_template_shows_the_same_data_under_both_ids(self, small_families: Families) -> None:
        as_row = entry_of(family_entries(small_families), "template.one-act.1")
        as_template = entry_of(template_entries(small_families), "one-act@1")

        assert (as_template.values, as_template.what, as_template.evidence) == (
            as_row.values,
            as_row.what,
            as_row.evidence,
        )

    def test_a_template_without_a_hook_stage_or_a_placement_shows_them_as_unset(
        self, small_families: Families
    ) -> None:
        recap = entry_of(template_entries(small_families), "recap@2")

        assert dict(recap.values) == {
            "families": ["social"],
            "stages": ["teardown", "work", "result"],
            "hook_stage": None,
            "catalyst": None,
            "exposition": None,
        }

    def test_the_summary_names_the_families_a_template_serves(
        self, small_families: Families
    ) -> None:
        assert [each.summary for each in template_entries(small_families)] == [
            "narrative, social",
            "social",
        ]

    def test_two_revisions_of_a_name_share_the_alias_so_the_bare_name_is_ambiguous(
        self, families_json: Callable[[], Json], small_pack: RatePack
    ) -> None:
        entries = template_entries(with_two_recaps(families_json, small_pack))
        message = "'recap' fits several template entries, recap@2, recap@1; name one of them"

        assert ids(entries) == ["one-act@1", "recap@2", "recap@1"]
        with pytest.raises(ValueError, match=exactly(message)):
            find_entry("template", entries, "recap")

    def test_a_revision_is_found_by_its_full_name(
        self, families_json: Callable[[], Json], small_pack: RatePack
    ) -> None:
        entries = template_entries(with_two_recaps(families_json, small_pack))

        assert find_entry("template", entries, "recap@1").id == "recap@1"


class TestShippedFamilies:
    def test_every_row_the_rules_can_name_is_listed_once(self, shipped_families: Families) -> None:
        listed = ids(family_entries(shipped_families))

        assert (listed, len(set(listed))) == (
            [row for row, _ in shipped_families.rows()],
            len(listed),
        )

    @pytest.mark.parametrize("row", sorted(ROUND_TRIPS))
    def test_what_a_parameter_row_shows_makes_what_the_checks_read(
        self, shipped_families: Families, row: str
    ) -> None:
        rebuild, read = ROUND_TRIPS[row]

        shown = entry_of(family_entries(shipped_families), row).values

        assert {name: rebuild(value) for name, value in shown.items()} == {
            name: read(shipped_families.params_of(name)) for name in shipped_families.names
        }

    def test_every_parameter_row_has_a_check_of_the_round_trip(
        self, shipped_families: Families
    ) -> None:
        rows = [row for row in ids(family_entries(shipped_families)) if "." not in row]

        assert sorted(rows) == sorted([*ROUND_TRIPS, "camera", "faces", "registers"])

    def test_what_the_registers_row_shows_makes_the_bands_the_checks_read(
        self, shipped_families: Families
    ) -> None:
        shown: Json = dict(entry_of(family_entries(shipped_families), "registers").values)

        assert {Register(name): HoldBand(**band) for name, band in shown.items()} == (
            shipped_families.registers
        )

    def test_every_template_of_the_file_is_listed_with_its_stages(
        self, shipped_families: Families
    ) -> None:
        listed = template_entries(shipped_families)

        assert [dict(each.values)["stages"] for each in listed] == [
            list(template.stages) for template in shipped_families.templates
        ]
