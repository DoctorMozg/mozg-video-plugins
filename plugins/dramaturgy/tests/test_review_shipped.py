"""The shipped data/review.json: what every release of the review data has to keep true."""

from __future__ import annotations

from pathlib import Path

import pytest
from data_hygiene import PLUGIN_DESIGN, EvidenceHygiene, FileHygiene, Rows, entries_of
from dramakit.review_data import ReviewData
from dramakit.review_loader import DEFAULT_PATH
from dramakit.review_plan import NO_CUT, BriefScope, plan_review
from dramakit.rules import REVIEWER, Mode, RuleRegistry
from dramakit.view_lyrics import LYRICS_FILE
from fixtures_review import shipped_review as shipped_review  # the fixture


class TestShape:
    def test_the_classes_are_the_four_runtimes_of_the_design(
        self, shipped_review: ReviewData
    ) -> None:
        assert [item.seconds for item in shipped_review.classes] == [30, 60, 120, 300]

    def test_only_the_longest_class_adds_the_paid_audition(
        self, shipped_review: ReviewData
    ) -> None:
        assert [item.audition for item in shipped_review.classes] == [False, False, False, True]

    def test_the_passes_are_the_six_evaluators_of_the_design(
        self, shipped_review: ReviewData
    ) -> None:
        assert sorted(shipped_review.evaluators) == [
            "continuity",
            "general",
            "generator-linter",
            "pacing",
            "speakability",
            "theme-tone",
        ]

    def test_a_piece_of_thirty_seconds_is_read_by_the_general_pass_alone(
        self, shipped_review: ReviewData
    ) -> None:
        assert shipped_review.passes_at(shipped_review.runtime_class(30)) == ("general",)

    def test_the_rules_of_a_pass_that_is_not_added_yet_fall_to_the_general_pass(
        self, shipped_review: ReviewData
    ) -> None:
        assert shipped_review.fallback == "general"

    def test_the_cut_offs_are_those_of_the_research_grid(self, shipped_review: ReviewData) -> None:
        rubric = shipped_review.rubric

        assert (rubric.ship_from, rubric.revise_from, rubric.guarded) == (20, 15, (1, 4, 7, 11))


class TestRulesLink:
    def test_every_pass_a_rule_names_is_a_pass_of_the_review(
        self, shipped_registry: RuleRegistry, shipped_review: ReviewData
    ) -> None:
        named = {rule.evaluator for rule in shipped_registry.rules if rule.check == REVIEWER}

        assert named <= set(shipped_review.all_passes)

    def test_a_plot_hole_is_kept_only_with_its_two_lines(self, shipped_review: ReviewData) -> None:
        assert dict(shipped_review.least_excerpts) == {"SCR-039": 2}

    @pytest.mark.parametrize(
        ("runtime_s", "name"),
        [(30, "general"), (60, "general"), (120, "continuity"), (300, "continuity")],
    )
    def test_the_plot_hole_is_read_by_continuity_from_120_s_and_by_general_below(
        self,
        shipped_registry: RuleRegistry,
        shipped_review: ReviewData,
        runtime_s: float,
        name: str,
    ) -> None:
        scope = BriefScope(runtime_s, "narrative", Mode.GENERATED)
        plan = plan_review(shipped_registry, shipped_review, scope)

        assert [each.name for each in plan.passes if "SCR-039" in each.rules] == [name]

    def test_every_rule_given_excerpts_is_one_a_reviewer_judges(
        self, shipped_registry: RuleRegistry, shipped_review: ReviewData
    ) -> None:
        # The gate reads only the answer of a judge, so a scripted rule here would never be held.
        judged = {rule.id for rule in shipped_registry.rules if rule.check == REVIEWER}

        assert set(shipped_review.least_excerpts) <= judged

    def test_every_pass_of_the_review_reads_a_rule(
        self, shipped_registry: RuleRegistry, shipped_review: ReviewData
    ) -> None:
        named = {rule.evaluator for rule in shipped_registry.rules if rule.check == REVIEWER}

        assert set(shipped_review.all_passes) <= named


class TestTheCutRound:
    @pytest.mark.parametrize("runtime_s", [30, 60, 120, 300])
    @pytest.mark.parametrize(
        ("family", "rules"),
        [
            ("narrative", ("SCR-040", "SCR-041", "TIM-019")),
            ("music-video", ("SCR-040", "SCR-041", "SHT-079", "TIM-019")),
        ],
    )
    def test_a_round_on_a_bound_cut_is_one_run_of_the_cut_pass_at_any_length(
        self,
        shipped_registry: RuleRegistry,
        shipped_review: ReviewData,
        runtime_s: float,
        family: str,
        rules: tuple[str, ...],
    ) -> None:
        scope = BriefScope(runtime_s, family, Mode.GENERATED)
        plan = plan_review(shipped_registry, shipped_review, scope, cut=True)

        assert [(each.name, each.rules) for each in plan.passes] == [("cut", rules)]
        assert (plan.judge_runs, plan.audition) == (1, False)

    @pytest.mark.parametrize("runtime_s", [30, 300])
    def test_a_round_on_the_package_idles_the_cut_rules(
        self, shipped_registry: RuleRegistry, shipped_review: ReviewData, runtime_s: float
    ) -> None:
        scope = BriefScope(runtime_s, "music-video", Mode.GENERATED)
        plan = plan_review(shipped_registry, shipped_review, scope)

        idle = {each.rule: each.reason for each in plan.idle if each.evaluator == "cut"}
        assert idle == dict.fromkeys(("SCR-040", "SCR-041", "SHT-079", "TIM-019"), NO_CUT)
        assert "cut" not in {each.name for each in plan.passes}


JUDGE_BRIEF = DEFAULT_PATH.parents[1] / "skills" / "drama-review" / "references" / "judge-brief.md"


def section(title: str) -> str:
    """The text of one `##` section of the judge brief, up to the next one."""
    text = JUDGE_BRIEF.read_text(encoding="utf-8")
    start = text.index(f"\n## {title}\n")
    end = text.find("\n## ", start + 1)
    return text[start : None if end == -1 else end]


class TestTheJudgeBrief:
    # The judge reads the brief, never the review data, so the words it may give live in both.
    def test_each_label_kind_has_a_row_that_names_its_words(
        self, shipped_review: ReviewData
    ) -> None:
        rows = {
            line.split("|")[1].strip(): line
            for line in section("Labels").splitlines()
            if line.startswith("| `")
        }

        assert set(rows) == {f"`{kind.name}`" for kind in shipped_review.labels}
        for kind in shipped_review.labels:
            row = rows[f"`{kind.name}`"]
            assert [value for value in kind.values if f"`{value}`" not in row] == []

    def test_each_rule_given_excerpts_is_named_with_the_quote_it_needs(
        self, shipped_review: ReviewData
    ) -> None:
        text = section("Plot holes")

        for rule, least in shipped_review.least_excerpts.items():
            assert rule in text
            assert ("two excerpts" if least == 2 else f"{least} excerpts") in text

    def test_the_lyric_rule_is_not_applicable_in_a_round_folder_without_the_lyric_file(
        self,
    ) -> None:
        # No part of the package is an empty list without a lyric file, so no plan idles SHT-076.
        assert (
            f"Without `{LYRICS_FILE}` in the round folder, SHT-076 is `not_applicable`, and the "
            "evidence says that the round folder holds no lyric file."
        ) in section("Lyrics")


class TestEvidence(EvidenceHygiene):
    @pytest.fixture
    def rows(self, shipped_review: ReviewData) -> Rows:
        return list(shipped_review.rows())

    @pytest.fixture
    def statements(self, shipped_review: ReviewData) -> list[str]:
        rubric = shipped_review.rubric
        return (
            [shipped_review.assignment.what]
            + [item.fact.what for item in shipped_review.classes]
            + [fact.what for fact in rubric.facts.values()]
        )

    def test_the_classes_rest_on_the_plugin_design(self, shipped_review: ReviewData) -> None:
        entries = [entry for item in shipped_review.classes for entry in item.fact.evidence]

        assert entries
        assert [e.source for e in entries if e.source != PLUGIN_DESIGN] == []

    def test_the_split_of_the_rules_and_the_cut_offs_are_marked_untested(
        self, shipped_review: ReviewData
    ) -> None:
        untested = [
            [entry.verified_on for entry in fact.evidence]
            for fact in (shipped_review.assignment, *shipped_review.rubric.facts.values())
        ]

        assert untested == [[None]] * 4

    def test_the_cut_offs_come_from_the_story_craft_research_and_say_they_are_untested(
        self, rows: Rows
    ) -> None:
        notes = [
            entry.note or ""
            for entry in entries_of(rows)
            if entry.source.startswith("desk research of 2026-10-18 on story craft")
        ]

        assert len(notes) == 3
        assert [note for note in notes if "untested on AI video" not in note] == []


class TestFile(FileHygiene):
    @pytest.fixture
    def data_file(self) -> Path:
        return DEFAULT_PATH
