"""The placement checks: where the hook, the catalyst and the exposition fall in the runtime."""

from __future__ import annotations

import pytest
from budget_docs import MakeSubject, Run, beats_of, runner
from catalog_edits import with_params, with_template
from dramakit.band import Band
from dramakit.catalog import Catalog
from dramakit.family_terms import Deadline, Placement
from dramakit.findings import FixKind, Issue
from dramakit.subject import Unavailable
from dramakit.tolerance import EPSILON
from issue_docs import one

# Hook, catalyst and ending where all three checks are content with them in a 16 s piece.
IN_PLACE = beats_of(("hook", 0, 2), ("catalyst", 2, 6), ("ending", 6, 16))
LATE_CATALYST = beats_of(("hook", 0, 5), ("catalyst", 5, 9), ("ending", 9, 16))


@pytest.fixture
def hook(make_subject: MakeSubject) -> Run:
    return runner("budget.hook_deadline", make_subject)


@pytest.fixture
def catalyst(make_subject: MakeSubject) -> Run:
    return runner("budget.catalyst_position", make_subject)


@pytest.fixture
def exposition(make_subject: MakeSubject) -> Run:
    return runner("budget.exposition_deadline", make_subject)


@pytest.fixture(params=["hook", "catalyst", "exposition"])
def placement_check(request: pytest.FixtureRequest) -> Run:
    return request.getfixturevalue(request.param)  # type: ignore[no-any-return]


# Why each check is skipped on a piece whose beats are not those of the stage it times.
NO_STAGE = {
    ("hook", "harbour"): "no beat has the function hook, the hook stage of one-act@1",
    ("hook", "kitchen"): "the script map has no beat, and recap@1 takes its first beat as the hook",
    ("catalyst", "harbour"): "no beat has the function catalyst, the catalyst stage of one-act@1",
    ("catalyst", "kitchen"): "the structure template recap@1 places no catalyst",
    (
        "exposition",
        "harbour",
    ): "no beat has the function catalyst, the exposition stage of one-act@1",
    ("exposition", "kitchen"): "the structure template recap@1 places no exposition",
}


def skipped_for(run: Run, edits: dict[str, object], base: str) -> str:
    with pytest.raises(Unavailable) as skipped:
        run(edits, base=base)
    return str(skipped.value)


class TestWhatAllThreeChecksNeed:
    def test_a_piece_with_everything_in_place_passes(self, placement_check: Run) -> None:
        assert placement_check({"script.beats": IN_PLACE}) == []

    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_examples_pass_the_hook_check(self, hook: Run, base: str) -> None:
        assert hook(base=base) == []

    @pytest.mark.parametrize(("check", "base"), [each for each in NO_STAGE if each[0] != "hook"])
    def test_an_example_that_has_no_beat_of_the_stage_to_time_is_skipped_not_passed(
        self, request: pytest.FixtureRequest, check: str, base: str
    ) -> None:
        run: Run = request.getfixturevalue(check)

        assert skipped_for(run, {}, base) == NO_STAGE[(check, base)]

    @pytest.mark.parametrize(("check", "base"), list(NO_STAGE))
    def test_a_piece_without_beats_is_skipped_naming_what_it_lacks(
        self, request: pytest.FixtureRequest, check: str, base: str
    ) -> None:
        run: Run = request.getfixturevalue(check)

        assert skipped_for(run, {"script.beats": []}, base) == NO_STAGE[(check, base)]

    def test_a_brief_without_a_template_skips_the_check(self, placement_check: Run) -> None:
        with pytest.raises(Unavailable, match="the brief names no structure template"):
            placement_check({"brief.structure_template": None})

    def test_a_template_the_plugin_does_not_ship_skips_the_check(
        self, placement_check: Run
    ) -> None:
        with pytest.raises(Unavailable, match="no-such@1 is not one the plugin ships"):
            placement_check({"brief.structure_template": "no-such@1"})

    @pytest.mark.parametrize("runtime", [0, -16])
    def test_a_runtime_that_no_share_can_be_taken_of_skips_the_check(
        self, placement_check: Run, runtime: float
    ) -> None:
        with pytest.raises(Unavailable, match="needs a runtime above 0"):
            placement_check({"brief.runtime_s": runtime, "script.beats": IN_PLACE})


class TestHookDeadline:
    @pytest.mark.parametrize(
        ("runtime", "start", "faults"),
        [
            (16, 0, 0),
            (16, 3, 0),
            (16, 3.0000001, 0),
            (16, 3 + EPSILON, 0),
            (16, 3.1, 1),
            (60, 3, 0),
            (60, 3.1, 1),
            (120, 3, 0),
            (120, 3.1, 1),
        ],
    )
    def test_a_social_hook_starts_by_the_same_seconds_whatever_the_runtime(
        self, hook: Run, runtime: float, start: float, faults: int
    ) -> None:
        edits = {"brief.runtime_s": runtime, "script.beats": beats_of(("hook", start, runtime))}

        assert len(hook(edits)) == faults

    def test_a_late_hook_is_named_with_its_stage_and_the_deadline(self, hook: Run) -> None:
        beats = beats_of(("development", 0, 4), ("hook", 4, 8), ("ending", 8, 16))

        issue = one(hook({"script.beats": beats}))

        assert issue == Issue(
            "script.beats[1].start_s",
            "The hook beat b2 starts at 4 s, after the hook deadline of 3 s for the social family",
            "script.beats[1].start_s is 4; the hook (the hook stage of one-act@1) starts by 3, "
            "the social hook deadline at brief.runtime_s 16",
            FixKind.CREATIVE,
            "Open on the hook: start b2 by 3 s, or make an earlier beat the hook.",
        )

    def test_a_hook_beat_that_plants_is_still_the_hook(self, hook: Run) -> None:
        late = beats_of(("development", 0, 4), ("hook", 4, 8), ("ending", 8, 16))
        edits = {"script.beats": late, "script.beats[1].plants": ["a wet rope"]}

        assert one(hook(edits)).path == "script.beats[1].start_s"

    def test_the_first_beat_of_the_hook_stage_listed_is_the_hook(self, hook: Run) -> None:
        issue = one(hook({"script.beats": beats_of(("hook", 5, 8), ("hook", 0, 5))}))

        assert issue.path == "script.beats[0].start_s"

    def test_a_later_beat_of_the_stage_is_of_no_concern(self, hook: Run) -> None:
        beats = beats_of(("hook", 0, 4), ("hook", 4, 8), ("ending", 8, 16))

        assert hook({"script.beats": beats}) == []

    def test_a_piece_whose_hook_stage_no_beat_carries_is_skipped_not_passed(
        self, hook: Run
    ) -> None:
        beats = beats_of(("development", 5, 8), ("ending", 8, 16))

        assert (
            skipped_for(hook, {"script.beats": beats}, "harbour") == NO_STAGE[("hook", "harbour")]
        )

    def test_a_template_without_a_hook_stage_takes_its_first_beat_as_the_hook(
        self, hook: Run
    ) -> None:
        beats = beats_of(("teardown", 4, 10), ("result", 10, 15))

        issue = one(hook({"script.beats": beats}, base="kitchen"))

        assert issue.path == "script.beats[0].start_s"
        assert issue.quote == (
            "script.beats[0].start_s is 4; the hook (the first beat, since recap@1 has no hook "
            "stage) starts by 3, the social hook deadline at brief.runtime_s 15"
        )

    def test_that_first_beat_may_start_at_the_deadline(self, hook: Run) -> None:
        beats = beats_of(("teardown", 3, 10), ("result", 10, 15))

        assert hook({"script.beats": beats}, base="kitchen") == []

    @pytest.mark.parametrize(
        ("family", "start", "faults"),
        [
            ("social", 3.5, 1),
            ("ad", 3.5, 1),
            ("narrative", 3.5, 0),
            ("narrative", 6, 0),
            ("narrative", 6.5, 1),
            ("music-video", 2, 0),
            ("music-video", 2.5, 1),
        ],
    )
    def test_the_deadline_is_that_of_the_family_a_share_for_narrative_and_seconds_elsewhere(
        self, hook: Run, family: str, start: float, faults: int
    ) -> None:
        edits = {
            "brief.family": family,
            "brief.runtime_s": 60,
            "script.beats": beats_of(("hook", start, 60)),
        }

        assert len(hook(edits)) == faults

    @pytest.mark.parametrize(
        ("deadline", "start", "faults"),
        [
            (Deadline(seconds=5), 5, 0),
            (Deadline(seconds=5), 5.5, 1),
            (Deadline(share=0.5), 8, 0),
            (Deadline(share=0.5), 8.5, 1),
            (Deadline(seconds=20, share=0.25), 4, 0),
            (Deadline(seconds=20, share=0.25), 4.5, 1),
        ],
    )
    def test_the_deadline_comes_from_the_data(
        self, hook: Run, shipped_catalog: Catalog, deadline: Deadline, start: float, faults: int
    ) -> None:
        catalog = with_params(shipped_catalog, "social", hook_deadline=deadline)

        assert len(hook({"script.beats": beats_of(("hook", start, 16))}, catalog=catalog)) == faults


class TestCatalystPosition:
    @pytest.mark.parametrize(
        ("start", "end", "faults"),
        [
            (2, 6, 0),
            (1.6, 3.2, 0),
            (0, 16, 0),
            (3.2, 8, 0),
            (3.2000001, 8, 0),
            (3.2 + EPSILON, 8, 0),
            (3.3, 8, 1),
            (0, 1.7, 0),
            (0, 1.6, 1),
            (0, 1.6000001, 1),
            (0, 1.6 + EPSILON, 1),
            (0, 1, 1),
            (5, 9, 1),
            (10, 16, 1),
        ],
    )
    def test_a_beat_of_the_stage_must_reach_the_share_of_the_runtime(
        self, catalyst: Run, start: float, end: float, faults: int
    ) -> None:
        edits = {"script.beats": beats_of(("catalyst", start, end))}

        assert len(catalyst(edits)) == faults

    @pytest.mark.parametrize(
        ("start", "end", "faults"),
        [(12, 30, 0), (20, 40, 0), (20.5, 40, 1), (0, 10, 1), (0, 11, 0)],
    )
    def test_the_share_is_taken_of_the_runtime_of_the_piece(
        self, catalyst: Run, start: float, end: float, faults: int
    ) -> None:
        edits = {"brief.runtime_s": 100, "script.beats": beats_of(("catalyst", start, end))}

        assert len(catalyst(edits)) == faults

    def test_a_late_catalyst_is_named_in_full(self, catalyst: Run) -> None:
        issue = one(catalyst({"script.beats": LATE_CATALYST}))

        assert issue == Issue(
            "script.beats[1].start_s",
            "The catalyst stage of one-act@1, beat b2 (5 to 9 s), lies outside the 1.6 s to "
            "3.2 s where the template puts the catalyst (10 % to 20 % of 16 s)",
            "script.beats[1].start_s is 5; a beat of the catalyst stage reaches 1.6 to 3.2, "
            "10 to 20 % of brief.runtime_s 16",
            FixKind.CREATIVE,
            "Place the catalyst stage so that a beat of it reaches 1.6 s to 3.2 s, or choose "
            "another template.",
        )

    def test_a_catalyst_beat_that_plants_and_pays_off_is_still_the_catalyst(
        self, catalyst: Run
    ) -> None:
        edits = {
            "script.beats": LATE_CATALYST,
            "script.beats[1].plants": ["a wet rope"],
            "script.beats[1].pays_off": ["b1"],
        }

        assert one(catalyst(edits)).path == "script.beats[1].start_s"

    def test_one_beat_of_the_stage_in_the_share_is_enough(self, catalyst: Run) -> None:
        beats = beats_of(("catalyst", 0, 1), ("development", 1, 2), ("catalyst", 2, 4))

        assert catalyst({"script.beats": beats}) == []

    def test_a_stage_that_misses_the_share_whole_is_named_once_with_all_its_beats(
        self, catalyst: Run
    ) -> None:
        beats = beats_of(
            ("hook", 0, 1), ("catalyst", 1, 1.5), ("development", 1.5, 5), ("catalyst", 5, 8)
        )

        issue = one(catalyst({"script.beats": beats}))

        assert issue.path == "script.beats[1].start_s"
        assert issue.message == (
            "The catalyst stage of one-act@1, beats b2 (1 to 1.5 s), b4 (5 to 8 s), lies "
            "outside the 1.6 s to 3.2 s where the template puts the catalyst (10 % to 20 % "
            "of 16 s)"
        )

    def test_a_piece_without_a_beat_of_the_stage_is_skipped_not_passed(self, catalyst: Run) -> None:
        beats = beats_of(("hook", 0, 8), ("development", 8, 16))

        reason = skipped_for(catalyst, {"script.beats": beats}, "harbour")

        assert reason == NO_STAGE[("catalyst", "harbour")]

    def test_four_stage_looks_for_the_catalyst_in_its_setup(self, catalyst: Run) -> None:
        template = {"brief.structure_template": "four-stage@1"}
        reaching = beats_of(("setup", 0, 8), ("complication", 8, 16))
        missing = beats_of(("setup", 0, 1), ("complication", 1, 16))

        assert catalyst({**template, "script.beats": reaching}) == []
        issue = one(catalyst({**template, "script.beats": missing}))
        assert issue.message.startswith("The setup stage of four-stage@1, beat b1 (0 to 1 s)")

    @pytest.mark.parametrize("template", ["hook-retain@1", "micro-drama@1", "ad-abcd@1"])
    def test_a_template_without_a_catalyst_is_skipped_not_passed(
        self, catalyst: Run, template: str
    ) -> None:
        edits = {"brief.structure_template": template, "script.beats": LATE_CATALYST}

        reason = skipped_for(catalyst, edits, "harbour")

        assert reason == f"the structure template {template} places no catalyst"

    def test_a_template_that_places_the_catalyst_elsewhere_is_followed(
        self, catalyst: Run, shipped_catalog: Catalog
    ) -> None:
        catalog = with_template(
            shipped_catalog, "one-act@1", catalyst=Placement("turn", Band(0.5, 0.6))
        )
        beats = beats_of(("catalyst", 2, 6), ("turn", 10, 12))

        issue = one(catalyst({"script.beats": beats}, catalog=catalog))

        assert issue.path == "script.beats[1].start_s"
        assert issue.message.startswith("The turn stage of one-act@1, beat b2 (10 to 12 s)")
        assert "8 s to 9.6 s" in issue.message

    def test_the_same_beats_pass_under_the_shipped_template(self, catalyst: Run) -> None:
        beats = beats_of(("catalyst", 2, 6), ("turn", 10, 12))

        assert catalyst({"script.beats": beats}) == []


class TestExpositionDeadline:
    @pytest.mark.parametrize(
        ("runtime", "start", "faults"),
        [
            (16, 0, 0),
            (16, 4, 0),
            (16, 4.0000001, 0),
            (16, 4 + EPSILON, 0),
            (16, 4.1, 1),
            (60, 15, 0),
            (60, 16, 1),
            (100, 25, 0),
            (100, 25.5, 1),
        ],
    )
    def test_the_stage_is_reached_by_the_high_end_of_its_share_of_the_runtime(
        self, exposition: Run, runtime: float, start: float, faults: int
    ) -> None:
        edits = {"brief.runtime_s": runtime, "script.beats": beats_of(("catalyst", start, runtime))}

        assert len(exposition(edits)) == faults

    def test_a_late_exposition_is_named_in_full(self, exposition: Run) -> None:
        issue = one(exposition({"script.beats": LATE_CATALYST}))

        assert issue == Issue(
            "script.beats[1].start_s",
            "The catalyst stage of one-act@1, where the exposition is done, is first reached by "
            "beat b2 at 5 s, after the exposition deadline of 4 s (25 % of 16 s)",
            "script.beats[1].start_s is 5; the catalyst stage starts by 4, 25 % of "
            "brief.runtime_s 16",
            FixKind.CREATIVE,
            "Reach the catalyst stage by 4 s. This check measures the timing only; whether the "
            "stage tells who the hero cares about, what happened and what connects them is for "
            "a reviewer.",
        )

    def test_only_the_first_beat_of_the_stage_counts(self, exposition: Run) -> None:
        beats = beats_of(("hook", 0, 2), ("catalyst", 2, 5), ("catalyst", 5, 16))

        assert exposition({"script.beats": beats}) == []

    def test_a_piece_without_a_beat_of_the_stage_is_skipped_not_passed(
        self, exposition: Run
    ) -> None:
        beats = beats_of(("hook", 0, 8), ("ending", 8, 16))

        reason = skipped_for(exposition, {"script.beats": beats}, "harbour")

        assert reason == NO_STAGE[("exposition", "harbour")]

    def test_four_stage_expects_its_setup_by_a_quarter_of_the_runtime(
        self, exposition: Run
    ) -> None:
        template = {"brief.structure_template": "four-stage@1"}
        early = beats_of(("setup", 0, 8), ("complication", 8, 16))
        late = beats_of(("complication", 0, 5), ("setup", 5, 9), ("development", 9, 16))

        assert exposition({**template, "script.beats": early}) == []
        issue = one(exposition({**template, "script.beats": late}))
        assert issue.path == "script.beats[1].start_s"
        assert issue.message.startswith("The setup stage of four-stage@1,")

    @pytest.mark.parametrize("template", ["hook-retain@1", "micro-drama@1", "ad-abcd@1"])
    def test_a_template_without_an_exposition_is_skipped_not_passed(
        self, exposition: Run, template: str
    ) -> None:
        edits = {"brief.structure_template": template, "script.beats": LATE_CATALYST}

        reason = skipped_for(exposition, edits, "harbour")

        assert reason == f"the structure template {template} places no exposition"

    @pytest.mark.parametrize(("start", "faults"), [(0.5, 0), (8, 0), (12, 0), (12.5, 1)])
    def test_the_stage_and_the_deadline_are_the_templates_and_its_low_end_is_no_part_of_one(
        self, exposition: Run, shipped_catalog: Catalog, start: float, faults: int
    ) -> None:
        catalog = with_template(
            shipped_catalog, "one-act@1", exposition=Placement("turn", Band(0.5, 0.75))
        )
        edits = {"script.beats": beats_of(("turn", start, 16))}

        assert len(exposition(edits, catalog=catalog)) == faults

    def test_the_same_beat_is_not_of_the_stage_of_the_shipped_template(
        self, exposition: Run
    ) -> None:
        reason = skipped_for(exposition, {"script.beats": beats_of(("turn", 12.5, 16))}, "harbour")

        assert reason == NO_STAGE[("exposition", "harbour")]
