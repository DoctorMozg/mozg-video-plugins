"""The plan of a review: which passes run for a piece of this length, and what each one judges."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace

import pytest
from document_edits import Json
from dramakit.review_data import ReviewData
from dramakit.review_loader import parse_review
from dramakit.review_plan import (
    AUDITION_LINE,
    CUT_LINE,
    IdleRule,
    ReviewPlan,
    brief_scope,
    empty_parts,
    plan_review,
)
from dramakit.rules import Mode, RuleRegistry, Tier
from fixtures_package import MakeDocument
from fixtures_review import MakeReview
from fixtures_review import make_class as make_class  # the fixtures make_review uses
from fixtures_review import make_review as make_review
from fixtures_review import make_rubric as make_rubric
from fixtures_review import shipped_review as shipped_review
from review_docs import MakeRule, judged, registry_of, scripted
from review_docs import pass_registry as pass_registry  # the fixture

PlanFor = Callable[..., ReviewPlan]

PASSES_BY_RUNTIME = [
    (30, ["general"]),
    (60, ["general", "pacing"]),
    (120, ["general", "pacing", "continuity", "theme-tone"]),
    (300, ["general", "pacing", "continuity", "theme-tone", "speakability", "generator-linter"]),
]
JUDGED = ["DLG-009", "SCR-029", "SCR-033", "SHT-007", "SHT-027", "TIM-010"]
SERIES_LINK = {
    "series_id": "harbour-tales",
    "episode": 3,
    "bible": "../../series/bible.json",
    "story_time": {"start": {"day": 4}, "end": {"day": 4}},
    "bible_sha": "a" * 64,
}


@pytest.fixture
def plan_for(shipped_review: ReviewData, make_document: MakeDocument) -> PlanFor:
    """The plan for the example package with another runtime; `edits` change it further."""

    def plan(
        registry: RuleRegistry,
        runtime: object = 16,
        *,
        skill: str | None = None,
        edits: dict[str, object] | None = None,
        cut: bool = False,
    ) -> ReviewPlan:
        document = make_document({"brief.runtime_s": runtime, **(edits or {})})
        scope = brief_scope(document)
        empty = empty_parts(document)
        return plan_review(registry, shipped_review, scope, skill, empty, cut=cut)

    return plan


def rules_by_pass(plan: ReviewPlan) -> dict[str, list[str]]:
    return {each.name: list(each.rules) for each in plan.passes}


class TestTheClassOfThePiece:
    @pytest.mark.parametrize(
        ("runtime", "class_s"),
        [
            (1, 30),
            (16, 30),
            (30, 30),
            (30.5, 60),
            (60, 60),
            (61, 120),
            (120, 120),
            (121, 300),
            (300, 300),
            (5400, 300),
        ],
    )
    def test_it_is_the_first_one_that_holds_the_runtime(
        self, plan_for: PlanFor, pass_registry: RuleRegistry, runtime: float, class_s: int
    ) -> None:
        plan = plan_for(pass_registry, runtime)

        assert (plan.class_s, plan.runtime_s) == (class_s, runtime)

    def test_the_audition_is_named_only_at_the_longest_class(
        self, plan_for: PlanFor, pass_registry: RuleRegistry
    ) -> None:
        short, long = plan_for(pass_registry, 120), plan_for(pass_registry, 300)

        assert (short.audition, long.audition) == (False, True)
        assert "audition" not in short.text()
        assert AUDITION_LINE in long.text()

    def test_the_audition_line_leaves_the_question_to_drama_audio_and_names_its_status(
        self, plan_for: PlanFor, pass_registry: RuleRegistry
    ) -> None:
        line = plan_for(pass_registry, 300).text().splitlines()[-1]

        assert line.startswith("audition: dialogue scenes, paid")
        assert "drama-audio asks the cost question once" in line
        assert "Audition: <not run | planned | done>" in line
        assert "fal-media" not in line


class TestThePasses:
    @pytest.mark.parametrize(("runtime", "expected"), PASSES_BY_RUNTIME)
    def test_each_class_runs_the_passes_it_adds_to_those_of_the_shorter_ones(
        self, plan_for: PlanFor, pass_registry: RuleRegistry, runtime: int, expected: list[str]
    ) -> None:
        plan = plan_for(pass_registry, runtime)

        assert list(rules_by_pass(plan)) == expected
        assert plan.judge_runs == len(expected)

    @pytest.mark.parametrize(("runtime", "expected"), PASSES_BY_RUNTIME)
    def test_every_judged_rule_is_in_exactly_one_pass(
        self, plan_for: PlanFor, pass_registry: RuleRegistry, runtime: int, expected: list[str]
    ) -> None:
        assert sorted(plan_for(pass_registry, runtime).all_rules) == JUDGED

    def test_the_rules_of_passes_that_do_not_run_are_judged_in_general(
        self, plan_for: PlanFor, pass_registry: RuleRegistry
    ) -> None:
        assert rules_by_pass(plan_for(pass_registry, 30)) == {"general": JUDGED}

    def test_a_pass_that_runs_keeps_its_own_rules(
        self, plan_for: PlanFor, pass_registry: RuleRegistry
    ) -> None:
        assert rules_by_pass(plan_for(pass_registry, 60)) == {
            "general": ["DLG-009", "SCR-029", "SCR-033", "SHT-007", "SHT-027"],
            "pacing": ["TIM-010"],
        }

    def test_a_rule_that_names_no_evaluator_is_judged_in_general(
        self, plan_for: PlanFor, make_rule: MakeRule
    ) -> None:
        registry = registry_of(
            judged(make_rule, "SCR-029"),
            judged(make_rule, "SHT-027", skill="drama-shots", evaluator="continuity"),
        )

        assert rules_by_pass(plan_for(registry, 300)) == {
            "general": ["SCR-029"],
            "continuity": ["SHT-027"],
        }

    def test_the_rules_a_script_decides_are_left_to_the_script(
        self, plan_for: PlanFor, pass_registry: RuleRegistry
    ) -> None:
        assert "TIM-009" not in plan_for(pass_registry, 300).all_rules

    def test_no_judged_rule_gives_no_judge_runs(
        self, plan_for: PlanFor, make_rule: MakeRule
    ) -> None:
        registry = registry_of(scripted(make_rule, "TIM-009", "budget.script_length"))

        plan = plan_for(registry, 60)

        assert (plan.passes, plan.judge_runs, plan.all_rules) == ((), 0, ())

    def test_the_rules_of_a_skill_are_all_that_is_planned_for_it(
        self, plan_for: PlanFor, pass_registry: RuleRegistry
    ) -> None:
        plan = plan_for(pass_registry, 300, skill="drama-shots")

        assert rules_by_pass(plan) == {
            "pacing": ["TIM-010"],
            "continuity": ["SHT-027"],
            "generator-linter": ["SHT-007"],
        }
        assert (plan.judge_runs, plan.all_rules) == (3, ("TIM-010", "SHT-027", "SHT-007"))

    def test_a_skill_the_registry_does_not_have_is_refused(
        self, plan_for: PlanFor, pass_registry: RuleRegistry
    ) -> None:
        with pytest.raises(ValueError, match="unknown skill 'drama-x'"):
            plan_for(pass_registry, 60, skill="drama-x")


class TestWhichRulesApply:
    def test_a_rule_of_another_family_is_not_planned(
        self, plan_for: PlanFor, make_rule: MakeRule
    ) -> None:
        registry = registry_of(
            judged(make_rule, "SCR-002", applies_to=("narrative",)),
            judged(make_rule, "SCR-029", applies_to=("social",)),
            judged(make_rule, "SCR-033"),
        )

        assert plan_for(registry).all_rules == ("SCR-029", "SCR-033")

    def test_a_rule_of_another_mode_is_not_planned(
        self, plan_for: PlanFor, make_rule: MakeRule
    ) -> None:
        registry = registry_of(
            judged(make_rule, "SCR-002", modes=(Mode.FOOTAGE,)),
            judged(make_rule, "SCR-029", modes=(Mode.GENERATED, Mode.MIXED)),
        )

        assert plan_for(registry).all_rules == ("SCR-029",)

    def test_a_pass_left_without_a_rule_is_not_a_judge_run(
        self, plan_for: PlanFor, make_rule: MakeRule
    ) -> None:
        registry = registry_of(
            judged(make_rule, "SCR-029"),
            judged(
                make_rule,
                "SHT-027",
                skill="drama-shots",
                evaluator="continuity",
                modes=(Mode.FOOTAGE,),
            ),
        )

        assert list(rules_by_pass(plan_for(registry, 300))) == ["general"]


class TestTheBriefIsRead:
    @pytest.mark.parametrize("runtime", [0, -5, "16", True, None, float("nan")])
    def test_a_runtime_that_is_not_a_positive_number_is_refused(
        self, make_document: MakeDocument, runtime: object
    ) -> None:
        with pytest.raises(ValueError, match=r"brief\.runtime_s must be a positive number"):
            brief_scope(make_document({"brief.runtime_s": runtime}))

    @pytest.mark.parametrize(
        "edit", [{"brief.family": None}, {"brief.family": " "}, {"brief.family": 3}]
    )
    def test_a_family_that_is_not_a_name_is_refused(
        self, make_document: MakeDocument, edit: dict[str, object]
    ) -> None:
        with pytest.raises(ValueError, match=r"brief\.family must name the content family"):
            brief_scope(make_document(edit))

    @pytest.mark.parametrize("mode", [None, "film", 3])
    def test_a_mode_that_is_none_of_the_three_is_refused(
        self, make_document: MakeDocument, mode: object
    ) -> None:
        with pytest.raises(
            ValueError, match=r"brief\.mode must be one of generated, footage, mixed"
        ):
            brief_scope(make_document({"brief.mode": mode}))

    @pytest.mark.parametrize("document", [{}, {"brief": None}, {"brief": []}])
    def test_a_package_without_a_brief_is_refused(self, document: dict[str, object]) -> None:
        with pytest.raises(ValueError, match="the package has no brief"):
            brief_scope(document)

    def test_a_family_the_registry_does_not_have_is_refused_with_the_families_it_has(
        self, plan_for: PlanFor, pass_registry: RuleRegistry
    ) -> None:
        with pytest.raises(ValueError, match=r"unknown family 'drama'.*narrative"):
            plan_for(pass_registry, 60, edits={"brief.family": "drama"})

    def test_the_scope_is_the_runtime_the_family_and_the_mode(
        self, make_document: MakeDocument
    ) -> None:
        scope = brief_scope(make_document({"brief.runtime_s": 45.5}))

        assert (scope.runtime_s, scope.family, scope.mode) == (45.5, "social", Mode.GENERATED)

    def test_a_brief_that_names_a_series_makes_the_piece_an_episode(
        self, make_document: MakeDocument
    ) -> None:
        episode = brief_scope(make_document({"brief.series": SERIES_LINK}))

        assert (episode.series, brief_scope(make_document({})).series) == (True, False)

    @pytest.mark.parametrize("series", ["harbour-tales", [], 3])
    def test_a_series_that_is_not_an_object_is_refused(
        self, make_document: MakeDocument, series: object
    ) -> None:
        with pytest.raises(ValueError, match=r"brief\.series must be an object naming the series"):
            brief_scope(make_document({"brief.series": series}))


SPEAKABILITY = {"evaluator": "speakability"}
NO_LINES: dict[str, object] = {"narration": []}


@pytest.fixture
def sound_registry(make_rule: MakeRule) -> RuleRegistry:
    """Two rules of one pass that read only the narration, and a third that reads more."""
    return registry_of(
        judged(make_rule, "SND-005", idle_when_empty=("narration",), **SPEAKABILITY),
        judged(make_rule, "SND-008"),
        judged(make_rule, "SND-009", idle_when_empty=("narration",), **SPEAKABILITY),
    )


class TestRulesWithNothingToRead:
    def test_a_rule_whose_part_is_written_empty_idles_with_the_reason(
        self, plan_for: PlanFor, sound_registry: RuleRegistry
    ) -> None:
        plan = plan_for(sound_registry, 300, edits=NO_LINES)

        assert plan.idle == (
            IdleRule("SND-005", "speakability", "narration is []"),
            IdleRule("SND-009", "speakability", "narration is []"),
        )

    def test_a_pass_left_with_no_rule_makes_no_judge_run(
        self, plan_for: PlanFor, sound_registry: RuleRegistry
    ) -> None:
        plan = plan_for(sound_registry, 300, edits=NO_LINES)

        assert (rules_by_pass(plan), plan.judge_runs) == ({"general": ["SND-008"]}, 1)

    def test_an_idle_rule_stays_on_the_list_that_review_record_takes(
        self, plan_for: PlanFor, sound_registry: RuleRegistry
    ) -> None:
        plan = plan_for(sound_registry, 300, edits=NO_LINES)

        assert plan.all_rules == ("SND-008", "SND-005", "SND-009")

    def test_a_rule_whose_part_holds_an_item_is_judged(
        self, plan_for: PlanFor, sound_registry: RuleRegistry
    ) -> None:
        plan = plan_for(sound_registry, 300)

        assert (plan.idle, plan.judge_runs) == ((), 2)

    def test_a_rule_on_two_parts_idles_only_when_both_are_empty(
        self, plan_for: PlanFor, make_rule: MakeRule
    ) -> None:
        registry = registry_of(
            judged(make_rule, "PKG-010", idle_when_empty=("narration", "overlays"))
        )

        one_empty = plan_for(registry, edits=NO_LINES)
        both_empty = plan_for(registry, edits={**NO_LINES, "overlays": []})

        assert one_empty.idle == ()
        assert both_empty.idle == (IdleRule("PKG-010", "general", "narration and overlays are []"),)

    def test_an_idle_rule_takes_the_pass_it_would_have_fallen_to(
        self, plan_for: PlanFor, sound_registry: RuleRegistry
    ) -> None:
        plan = plan_for(sound_registry, 30, edits=NO_LINES)

        assert [each.evaluator for each in plan.idle] == ["general", "general"]

    def test_the_text_gives_each_idle_rule_a_line_before_all_rules(
        self, plan_for: PlanFor, sound_registry: RuleRegistry
    ) -> None:
        text = plan_for(sound_registry, 30, edits=NO_LINES).text()

        assert text.splitlines() == [
            "class 30 s (brief.runtime_s 30)",
            "pass general: 1 rule: SND-008",
            "idle SND-005 (general): narration is [], so not_applicable with no judge",
            "idle SND-009 (general): narration is [], so not_applicable with no judge",
            "all rules: SND-008,SND-005,SND-009",
            "judge runs: 1",
        ]

    def test_the_json_names_each_idle_rule_its_pass_and_the_reason(
        self, plan_for: PlanFor, sound_registry: RuleRegistry
    ) -> None:
        data = plan_for(sound_registry, 30, edits=NO_LINES).as_dict()

        assert (data["idle"], data["judge_runs"]) == (
            [
                {"rule": "SND-005", "pass": "general", "reason": "narration is []"},
                {"rule": "SND-009", "pass": "general", "reason": "narration is []"},
            ],
            1,
        )


class TestEmptyParts:
    def test_a_part_written_as_an_empty_list_is_empty(self) -> None:
        assert empty_parts({"narration": [], "audio_cues": [{"id": "c1"}]}) == {"narration"}

    def test_a_part_inside_a_section_is_found_by_its_path(self) -> None:
        assert empty_parts({"script": {"beats": []}}) == {"script.beats"}

    @pytest.mark.parametrize(
        "document",
        [{}, {"narration": None}, {"narration": {}}, {"narration": "none"}, {"script": []}],
        ids=["not written", "null", "an object", "text", "a section that is a list"],
    )
    def test_anything_but_an_empty_list_is_not_empty(self, document: dict[str, object]) -> None:
        assert empty_parts(document) == frozenset()

    def test_a_member_that_no_stage_writes_is_never_listed(self) -> None:
        assert empty_parts({"notes": []}) == frozenset()


class TestTheReport:
    def test_the_text_lists_the_class_each_pass_the_rules_of_all_and_the_runs(
        self, plan_for: PlanFor, pass_registry: RuleRegistry
    ) -> None:
        text = plan_for(pass_registry, 60).text()

        assert text.splitlines() == [
            "class 60 s (brief.runtime_s 60)",
            "pass general: 5 rules: DLG-009,SCR-029,SCR-033,SHT-007,SHT-027",
            "pass pacing: 1 rule: TIM-010",
            "all rules: DLG-009,SCR-029,SCR-033,SHT-007,SHT-027,TIM-010",
            "judge runs: 2",
        ]

    def test_a_runtime_with_a_fraction_keeps_it(
        self, plan_for: PlanFor, pass_registry: RuleRegistry
    ) -> None:
        assert plan_for(pass_registry, 30.5).text().startswith("class 60 s (brief.runtime_s 30.5)")

    def test_the_audition_line_closes_the_text_at_the_longest_class(
        self, plan_for: PlanFor, pass_registry: RuleRegistry
    ) -> None:
        assert plan_for(pass_registry, 300).text().splitlines()[-1] == AUDITION_LINE

    def test_the_json_holds_the_same_facts(
        self, plan_for: PlanFor, pass_registry: RuleRegistry
    ) -> None:
        data = plan_for(pass_registry, 60).as_dict()

        assert json.loads(json.dumps(data)) == {
            "class_s": 60,
            "runtime_s": 60,
            "passes": [
                {
                    "name": "general",
                    "rules": ["DLG-009", "SCR-029", "SCR-033", "SHT-007", "SHT-027"],
                },
                {"name": "pacing", "rules": ["TIM-010"]},
            ],
            "idle": [],
            "all_rules": ["DLG-009", "SCR-029", "SCR-033", "SHT-007", "SHT-027", "TIM-010"],
            "judge_runs": 2,
            "audition": False,
            "cut": False,
        }

    def test_a_whole_runtime_is_written_without_a_fraction_in_the_json(
        self, plan_for: PlanFor, pass_registry: RuleRegistry
    ) -> None:
        assert json.dumps(plan_for(pass_registry, 16).as_dict()["runtime_s"]) == "16"
        assert json.dumps(plan_for(pass_registry, 16.5).as_dict()["runtime_s"]) == "16.5"


@pytest.fixture
def cut_registry(make_rule: MakeRule) -> RuleRegistry:
    """A judged rule of each kind of pass and two of the cut pass, which a stage never reads."""
    return registry_of(
        judged(make_rule, "SCR-029", evaluator="general"),
        judged(make_rule, "SCR-040", skill="drama-shots", evaluator="cut"),
        judged(make_rule, "SHT-077", skill="drama-shots", evaluator="cut"),
        judged(make_rule, "TIM-010", skill="drama-shots", evaluator="pacing"),
    )


class TestTheCutRound:
    def test_a_stage_round_lists_the_cut_rules_as_idle(
        self, plan_for: PlanFor, cut_registry: RuleRegistry
    ) -> None:
        plan = plan_for(cut_registry, 300)

        assert rules_by_pass(plan) == {"general": ["SCR-029"], "pacing": ["TIM-010"]}
        assert plan.idle == (
            IdleRule("SCR-040", "cut", "no bound cut"),
            IdleRule("SHT-077", "cut", "no bound cut"),
        )
        assert "idle SHT-077 (cut): no bound cut, so not_applicable with no judge" in plan.text()

    def test_a_stage_round_leaves_the_findings_of_the_cut_rules_on_record(
        self, plan_for: PlanFor, cut_registry: RuleRegistry
    ) -> None:
        # `review record` clears what each rule of this line held, and no cut was judged here.
        plan = plan_for(cut_registry, 300)

        assert plan.all_rules == ("SCR-029", "TIM-010")
        assert "all rules: SCR-029,TIM-010" in plan.text().splitlines()

    def test_a_cut_round_makes_one_judge_run_of_the_cut_rules_alone(
        self, plan_for: PlanFor, cut_registry: RuleRegistry
    ) -> None:
        plan = plan_for(cut_registry, 300, cut=True)

        assert rules_by_pass(plan) == {"cut": ["SCR-040", "SHT-077"]}
        assert (plan.judge_runs, plan.idle, plan.audition) == (1, (), False)
        assert plan.all_rules == ("SCR-040", "SHT-077")
        assert plan.text().splitlines()[1] == CUT_LINE
        assert plan.as_dict()["cut"] is True

    def test_a_cut_round_of_a_short_piece_still_runs_the_cut_pass(
        self, plan_for: PlanFor, cut_registry: RuleRegistry
    ) -> None:
        assert rules_by_pass(plan_for(cut_registry, 16, cut=True)) == {
            "cut": ["SCR-040", "SHT-077"]
        }

    def test_a_cut_round_without_a_cut_pass_in_the_data_is_refused(
        self, make_review: MakeReview, cut_registry: RuleRegistry, make_document: MakeDocument
    ) -> None:
        scope = brief_scope(make_document({}))
        with pytest.raises(ValueError, match="names no cut pass"):
            plan_review(cut_registry, make_review(), scope, cut=True)


class TestTheCutPassInTheData:
    def test_the_shipped_cut_pass_joins_no_runtime_class(self, shipped_review: ReviewData) -> None:
        assert shipped_review.cut == "cut"
        assert "cut" not in shipped_review.evaluators

    def test_a_cut_pass_that_joins_a_class_is_refused(self, make_review: MakeReview) -> None:
        with pytest.raises(ValueError, match="the cut pass 'pacing' joins a runtime class"):
            make_review(cut="pacing")

    def test_the_file_may_name_no_cut_pass(self, review_json: Callable[[], Json]) -> None:
        document = review_json()
        assert parse_review(document, "small").cut is None
        document["assignment"]["cut"] = "cut"
        assert parse_review(document, "small").cut == "cut"


@pytest.fixture
def canon_registry(make_rule: MakeRule) -> RuleRegistry:
    """A judged rule of a class pass, one of the cut pass and two of the canon pass."""
    return registry_of(
        judged(make_rule, "SCR-029", evaluator="general"),
        judged(make_rule, "SCR-040", skill="drama-shots", evaluator="cut"),
        judged(make_rule, "SCR-090", tier=Tier.REVIEWED, evaluator="canon"),
        judged(make_rule, "SCR-091", tier=Tier.REVIEWED, evaluator="canon"),
        judged(make_rule, "TIM-010", skill="drama-shots", evaluator="pacing"),
    )


@pytest.fixture
def episode_plan(shipped_review: ReviewData, make_document: MakeDocument) -> PlanFor:
    """The plan of the example package under review data with a canon pass; `series` makes the
    package an episode."""
    review = replace(shipped_review, canon="canon")

    def plan(
        registry: RuleRegistry, runtime: object = 300, *, series: bool = True, cut: bool = False
    ) -> ReviewPlan:
        edits: dict[str, object] = {"brief.runtime_s": runtime}
        if series:
            edits["brief.series"] = SERIES_LINK
        document = make_document(edits)
        return plan_review(registry, review, brief_scope(document), None, cut=cut)

    return plan


class TestTheCanonRound:
    @pytest.mark.parametrize(
        ("runtime", "classes"), [(16, ["general"]), (60, ["general", "pacing"])]
    )
    def test_every_round_of_an_episode_adds_the_canon_pass_after_those_of_its_class(
        self,
        episode_plan: PlanFor,
        canon_registry: RuleRegistry,
        runtime: int,
        classes: list[str],
    ) -> None:
        plan = episode_plan(canon_registry, runtime)

        assert list(rules_by_pass(plan)) == [*classes, "canon"]
        assert rules_by_pass(plan)["canon"] == ["SCR-090", "SCR-091"]
        assert "pass canon: 2 rules: SCR-090,SCR-091" in plan.text().splitlines()

    def test_the_canon_rules_never_fall_to_the_general_pass(
        self, episode_plan: PlanFor, canon_registry: RuleRegistry
    ) -> None:
        assert rules_by_pass(episode_plan(canon_registry, 16))["general"] == ["SCR-029", "TIM-010"]

    def test_a_cut_round_of_an_episode_runs_the_cut_pass_alone(
        self, episode_plan: PlanFor, canon_registry: RuleRegistry
    ) -> None:
        plan = episode_plan(canon_registry, cut=True)

        assert rules_by_pass(plan) == {"cut": ["SCR-040"]}
        assert (plan.idle, plan.all_rules) == ((), ("SCR-040",))

    def test_a_piece_that_is_no_episode_plans_as_if_the_canon_rules_were_not_there(
        self, episode_plan: PlanFor, canon_registry: RuleRegistry
    ) -> None:
        without = registry_of(*(rule for rule in canon_registry.rules if rule.evaluator != "canon"))

        plan = episode_plan(canon_registry, series=False)

        assert plan == episode_plan(without, series=False)
        assert "canon" not in plan.text()

    def test_review_data_without_a_canon_pass_gives_an_episode_no_canon_pass(
        self, plan_for: PlanFor, pass_registry: RuleRegistry
    ) -> None:
        episode = plan_for(pass_registry, 300, edits={"brief.series": SERIES_LINK})

        assert episode == plan_for(pass_registry, 300)


class TestTheCanonPassInTheData:
    def test_the_canon_pass_is_listed_after_the_class_passes_and_the_cut_pass(
        self, make_review: MakeReview
    ) -> None:
        review = make_review(cut="cut", canon="canon")

        assert review.all_passes[-2:] == ("cut", "canon")
        assert review.all_passes[:-2] == review.evaluators
        assert "canon" not in review.evaluators

    def test_a_canon_pass_that_joins_a_class_is_refused(self, make_review: MakeReview) -> None:
        with pytest.raises(ValueError, match="the canon pass 'general' joins a runtime class"):
            make_review(canon="general")

    def test_a_canon_pass_that_is_the_cut_pass_is_refused(self, make_review: MakeReview) -> None:
        with pytest.raises(ValueError, match="the canon pass and the cut pass are both 'cut'"):
            make_review(cut="cut", canon="cut")

    def test_the_file_may_name_a_canon_pass(self, review_json: Callable[[], Json]) -> None:
        document = review_json()
        assert parse_review(document, "small").canon is None
        document["assignment"]["canon"] = "canon"
        assert parse_review(document, "small").canon == "canon"
