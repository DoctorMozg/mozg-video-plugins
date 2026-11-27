"""The family table: what each family allows, its structure templates and the lookups of checks."""

from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import PurePath

import pytest
from dramakit.band import Band
from dramakit.evidence import Evidence
from dramakit.facts import Fact, FactTable
from dramakit.families import Families, FamilyParams, Template
from dramakit.family_terms import Curve, CurvePoint, FaceWords, Placement
from dramakit.package_terms import TextMode
from dramakit.rules import Mode

MakeParams = Callable[..., FamilyParams]
MakeTemplate = Callable[..., Template]
MakeFamilies = Callable[..., Families]


def curve(*points: tuple[float, float, float]) -> Curve:
    return Curve(tuple(CurvePoint(runtime, Band(low, high)) for runtime, low, high in points))


class TestTemplate:
    def test_a_brief_names_a_template_by_id_and_revision(self, make_template: MakeTemplate) -> None:
        assert make_template(id="one-act", revision=2).ref == "one-act@2"

    def test_the_stages_keep_their_order(self, make_template: MakeTemplate) -> None:
        template = make_template(
            stages=["ending", "hook"], hook_stage=None, catalyst=None, exposition=None
        )

        assert template.stages == ("ending", "hook")

    def test_a_template_may_have_no_hook_stage_and_no_placements(
        self, make_template: MakeTemplate
    ) -> None:
        template = make_template(hook_stage=None, catalyst=None, exposition=None)

        assert (template.hook_stage, template.catalyst, template.exposition) == (None, None, None)

    @pytest.mark.parametrize("template_id", ["", "One", "one act", "1act", "-act", None, 7])
    def test_the_id_is_a_lower_case_word_with_dashes(
        self, make_template: MakeTemplate, template_id: object
    ) -> None:
        with pytest.raises(ValueError, match="a template id is a lower case word"):
            make_template(id=template_id)

    @pytest.mark.parametrize("revision", [0, -1, 1.5, True, "1", None])
    def test_the_revision_is_a_whole_number_from_one(
        self, make_template: MakeTemplate, revision: object
    ) -> None:
        with pytest.raises(ValueError, match="the revision of one-act"):
            make_template(revision=revision)

    def test_a_template_serves_at_least_one_family(self, make_template: MakeTemplate) -> None:
        with pytest.raises(ValueError, match="one-act must serve at least one family"):
            make_template(families=())

    @pytest.mark.parametrize(
        ("changes", "message"),
        [
            ({"families": ("social", "social")}, "the families of one-act list a word twice"),
            ({"families": ("Social",)}, "the families of one-act are lower case words"),
            ({"stages": ("hook", "hook")}, "the stages of one-act list a word twice"),
            ({"stages": ("Hook", "end")}, "the stages of one-act are lower case words"),
            ({"stages": (3, "end")}, "the stages of one-act are lower case words"),
        ],
    )
    def test_the_names_are_distinct_lower_case_words(
        self, make_template: MakeTemplate, changes: dict[str, object], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            make_template(hook_stage=None, catalyst=None, exposition=None, **changes)

    def test_a_name_that_only_prints_like_a_word_is_not_a_word(
        self, make_template: MakeTemplate
    ) -> None:
        with pytest.raises(ValueError, match="the stages of one-act are lower case words"):
            make_template(
                stages=(PurePath("hook"), "ending"), hook_stage=None, catalyst=None, exposition=None
            )

    def test_a_template_needs_two_stages(self, make_template: MakeTemplate) -> None:
        with pytest.raises(ValueError, match=r"one-act needs at least two stages, got \['hook'\]"):
            make_template(stages=("hook",), catalyst=None, exposition=None)

    @pytest.mark.parametrize(
        ("changes", "label"),
        [
            ({"hook_stage": "nowhere"}, "hook stage"),
            ({"catalyst": Placement("nowhere", Band(0.1, 0.2))}, "catalyst stage"),
            ({"exposition": Placement("nowhere", Band(0, 0.2))}, "exposition stage"),
        ],
    )
    def test_the_marked_stages_are_among_the_stages(
        self, make_template: MakeTemplate, changes: dict[str, object], label: str
    ) -> None:
        with pytest.raises(
            ValueError, match=f"the {label} of one-act is 'nowhere', not one of its stages"
        ):
            make_template(**changes)


class TestFamilyParams:
    @pytest.mark.parametrize(
        ("text_mode", "band"),
        [
            (TextMode.VISUAL_FIRST, Band(0, 60)),
            (TextMode.BALANCED, Band(60, 75)),
            (TextMode.SPEECH_FIRST, Band(75, 155)),
        ],
    )
    def test_each_text_mode_has_its_speech_band(
        self, make_params: MakeParams, text_mode: TextMode, band: Band
    ) -> None:
        assert make_params().speech_band(text_mode) == band

    @pytest.mark.parametrize(
        ("mode", "runtime_s", "band"),
        [
            (Mode.GENERATED, 30, Band(2, 7)),
            (Mode.GENERATED, 45, Band(3, 11)),
            (Mode.FOOTAGE, 30, Band(8, 20)),
            (Mode.FOOTAGE, 45, Band(11.5, 25)),
        ],
    )
    def test_a_single_origin_piece_takes_the_curve_of_its_mode(
        self, make_params: MakeParams, mode: Mode, runtime_s: float, band: Band
    ) -> None:
        assert make_params().shot_count_band(mode, runtime_s) == band

    @pytest.mark.parametrize(("runtime_s", "band"), [(30, Band(2, 20)), (60, Band(4, 30))])
    def test_a_mixed_piece_may_count_like_either_so_it_gets_the_wider_band(
        self, make_params: MakeParams, runtime_s: float, band: Band
    ) -> None:
        assert make_params().shot_count_band(Mode.MIXED, runtime_s) == band

    def test_the_wider_band_takes_each_end_from_whichever_curve_reaches_further(
        self, make_params: MakeParams
    ) -> None:
        params = make_params(
            shot_counts={
                Mode.GENERATED: curve((30, 10, 25)),
                Mode.FOOTAGE: curve((30, 8, 20)),
            }
        )

        assert params.shot_count_band(Mode.MIXED, 30) == Band(8, 25)

    def test_a_runtime_outside_the_curve_keeps_its_proportion(
        self, make_params: MakeParams
    ) -> None:
        assert make_params().shot_count_band(Mode.GENERATED, 120) == Band(8, 30)

    @pytest.mark.parametrize("field", ["speech_bands", "dialogue_only_share"])
    @pytest.mark.parametrize("missing", list(TextMode))
    def test_a_per_mode_table_must_cover_every_text_mode(
        self, make_params: MakeParams, field: str, missing: TextMode
    ) -> None:
        table = dict(getattr(make_params(), field))
        del table[missing]

        label = {"speech_bands": "speech bands", "dialogue_only_share": "dialogue-only shares"}
        with pytest.raises(ValueError, match=f"the {label[field]} of narrative must cover every"):
            make_params(**{field: table})

    @pytest.mark.parametrize("field", ["speech_bands", "dialogue_only_share"])
    def test_a_per_mode_table_cannot_name_a_mode_that_does_not_exist(
        self, make_params: MakeParams, field: str
    ) -> None:
        table = {
            **getattr(make_params(), field),
            "loud": getattr(make_params(), field)[TextMode.BALANCED],
        }

        with pytest.raises(ValueError, match="must cover every text mode"):
            make_params(**{field: table})

    @pytest.mark.parametrize(
        "shot_counts",
        [
            {Mode.GENERATED: curve((30, 2, 7))},
            {Mode.FOOTAGE: curve((30, 8, 20))},
            {
                Mode.GENERATED: curve((30, 2, 7)),
                Mode.FOOTAGE: curve((30, 8, 20)),
                Mode.MIXED: curve((30, 2, 20)),
            },
        ],
    )
    def test_the_shot_counts_are_those_of_generated_and_footage_alone(
        self, make_params: MakeParams, shot_counts: dict[Mode, Curve]
    ) -> None:
        with pytest.raises(ValueError, match="must cover generated and footage"):
            make_params(shot_counts=shot_counts)

    @pytest.mark.parametrize("share", [-0.01, 1.01, math.inf])
    def test_a_dialogue_only_share_lies_between_nothing_and_everything(
        self, make_params: MakeParams, share: float
    ) -> None:
        shares = {mode: 0.5 for mode in TextMode} | {TextMode.BALANCED: share}

        with pytest.raises(ValueError, match="for balanced lies between 0 and 1"):
            make_params(dialogue_only_share=shares)

    @pytest.mark.parametrize("share", [0, 1])
    def test_nothing_and_everything_are_possible_shares(
        self, make_params: MakeParams, share: float
    ) -> None:
        shares = {mode: share for mode in TextMode}

        assert (
            make_params(dialogue_only_share=shares).dialogue_only_share[TextMode.BALANCED] == share
        )

    @pytest.mark.parametrize("count", [0, -1, math.nan, "1", None])
    def test_the_location_changes_a_minute_are_positive(
        self, make_params: MakeParams, count: object
    ) -> None:
        with pytest.raises(ValueError, match="the location changes per minute"):
            make_params(location_changes_per_minute=count)

    @pytest.mark.parametrize(
        ("field", "label"),
        [("same_size_run", "the same-size run"), ("close_up_run", "the close-up run")],
    )
    @pytest.mark.parametrize("run", [0, -2, 1.5, True, "3"])
    def test_a_run_is_a_whole_number_from_one(
        self, make_params: MakeParams, field: str, label: str, run: object
    ) -> None:
        with pytest.raises(ValueError, match=label):
            make_params(**{field: run})

    @pytest.mark.parametrize("family", ["", "  ", None])
    def test_a_family_has_a_name(self, make_params: MakeParams, family: object) -> None:
        with pytest.raises(ValueError, match="the name of a family"):
            make_params(family=family)

    def test_the_tables_cannot_be_changed_through_their_sources(
        self, make_params: MakeParams
    ) -> None:
        bands = {mode: Band(0, 10) for mode in TextMode}
        params = make_params(speech_bands=bands)

        bands[TextMode.BALANCED] = Band(5, 6)

        assert params.speech_band(TextMode.BALANCED) == Band(0, 10)

    @pytest.mark.parametrize("field", ["speech_bands", "dialogue_only_share", "shot_counts"])
    def test_the_tables_cannot_be_changed_afterwards(
        self, make_params: MakeParams, field: str
    ) -> None:
        with pytest.raises(TypeError):
            getattr(make_params(), field)[TextMode.BALANCED] = None


class TestFamilies:
    def test_a_wide_size_must_be_a_camera_size(self, make_families: MakeFamilies) -> None:
        faces = FaceWords(frozenset({"panoramic"}), ("mouth open",))

        with pytest.raises(ValueError, match=r"wide sizes \['panoramic'\] are not all among"):
            make_families(faces=faces)

    @pytest.fixture
    def two_families(self, make_families: MakeFamilies, make_params: MakeParams) -> Families:
        return make_families(
            names=("narrative", "social"),
            params={"narrative": make_params(), "social": make_params(family="social")},
            templates=(
                self.template("one-act", 1, ("narrative", "social")),
                self.template("recap", 1, ("social",), stages=("teardown", "work", "result")),
            ),
        )

    @staticmethod
    def template(
        template_id: str,
        revision: int,
        families: tuple[str, ...],
        stages: tuple[str, ...] = ("hook", "ending"),
    ) -> Template:
        return Template(template_id, revision, families, stages)

    def test_the_parameters_of_a_family_are_found_by_name(self, two_families: Families) -> None:
        assert two_families.params_of("social").family == "social"

    def test_an_unknown_family_is_refused_with_the_names_there_are(
        self, two_families: Families
    ) -> None:
        with pytest.raises(
            ValueError, match=r"no family 'nowhere'; the families are \['narrative', 'social'\]"
        ):
            two_families.params_of("nowhere")

    def test_a_template_is_found_by_id_and_revision(self, two_families: Families) -> None:
        found = two_families.template("recap", 1)

        assert found is not None
        assert found.stages == ("teardown", "work", "result")

    @pytest.mark.parametrize(
        ("template_id", "revision"), [("recap", 2), ("recap", 0), ("nowhere", 1), ("one-act", 9)]
    )
    def test_a_template_that_is_not_shipped_is_not_found(
        self, two_families: Families, template_id: str, revision: int
    ) -> None:
        assert two_families.template(template_id, revision) is None

    def test_the_templates_of_a_family_are_those_that_serve_it(
        self, two_families: Families
    ) -> None:
        assert [t.ref for t in two_families.templates_of("narrative")] == ["one-act@1"]
        assert [t.ref for t in two_families.templates_of("social")] == ["one-act@1", "recap@1"]

    def test_a_beat_may_have_any_stage_of_any_template_of_the_family(
        self, two_families: Families
    ) -> None:
        assert two_families.function_names("social") == {
            "hook",
            "ending",
            "teardown",
            "work",
            "result",
        }

    def test_with_a_template_chosen_only_its_stages_count(self, two_families: Families) -> None:
        recap = two_families.template("recap", 1)

        assert two_families.function_names("social", recap) == {"teardown", "work", "result"}

    def test_the_templates_are_kept_as_a_tuple(self, make_families: MakeFamilies) -> None:
        families = make_families(templates=[self.template("one-act", 1, ("narrative",))])

        assert isinstance(families.templates, tuple)

    def test_a_beat_of_a_family_may_not_borrow_the_stages_of_another_familys_template(
        self, two_families: Families
    ) -> None:
        assert two_families.function_names("narrative") == {"hook", "ending"}

    def test_the_rows_are_those_of_the_fact_table(
        self, make_families: MakeFamilies, make_evidence: Callable[..., Evidence]
    ) -> None:
        facts = FactTable({"camera": Fact("The words.", (make_evidence(), make_evidence()))})

        rows = list(make_families(facts=facts).rows())

        assert [(row_id, len(entries)) for row_id, entries in rows] == [("camera", 2)]

    def test_the_tables_cannot_be_changed_through_their_sources(
        self, make_families: MakeFamilies, make_params: MakeParams
    ) -> None:
        params = {"narrative": make_params()}
        families = make_families(params=params)

        params["social"] = make_params(family="social")

        assert list(families.params) == ["narrative"]

    @pytest.mark.parametrize("names", [(), ("Narrative",), ("narrative", "narrative")])
    def test_the_names_are_distinct_lower_case_words(
        self, make_families: MakeFamilies, names: tuple[str, ...]
    ) -> None:
        with pytest.raises(ValueError, match="family"):
            make_families(names=names)

    def test_the_parameters_cover_exactly_the_families(
        self, make_families: MakeFamilies, make_params: MakeParams
    ) -> None:
        with pytest.raises(
            ValueError, match=r"must cover the families \['narrative', 'social'\], got"
        ):
            make_families(names=("narrative", "social"))
        with pytest.raises(ValueError, match=r"must cover the families \['narrative'\], got"):
            make_families(params={"narrative": make_params(), "social": make_params()})

    def test_parameters_are_filed_under_their_own_family(
        self, make_families: MakeFamilies, make_params: MakeParams
    ) -> None:
        with pytest.raises(ValueError, match="filed under 'narrative' are those of 'social'"):
            make_families(params={"narrative": make_params(family="social")})

    def test_a_template_is_listed_once(self, make_families: MakeFamilies) -> None:
        twice = (self.template("one-act", 1, ("narrative",)),) * 2

        with pytest.raises(ValueError, match=r"list one twice: \['one-act@1', 'one-act@1'\]"):
            make_families(templates=twice)

    def test_two_revisions_of_a_template_may_be_shipped_together(
        self, make_families: MakeFamilies
    ) -> None:
        both = (
            self.template("one-act", 1, ("narrative",)),
            self.template("one-act", 2, ("narrative",)),
        )

        assert [t.ref for t in make_families(templates=both).templates] == [
            "one-act@1",
            "one-act@2",
        ]

    def test_a_template_cannot_serve_a_family_that_does_not_exist(
        self, make_families: MakeFamilies
    ) -> None:
        stray = (self.template("one-act", 1, ("narrative", "social")),)

        with pytest.raises(ValueError, match=r"one-act@1 serves unknown families \['social'\]"):
            make_families(templates=stray)

    def test_every_family_has_a_template(
        self, make_families: MakeFamilies, make_params: MakeParams
    ) -> None:
        with pytest.raises(ValueError, match="no template serves the family 'social'"):
            make_families(
                names=("narrative", "social"),
                params={"narrative": make_params(), "social": make_params(family="social")},
            )
