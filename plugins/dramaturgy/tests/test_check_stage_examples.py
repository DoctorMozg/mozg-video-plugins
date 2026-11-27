"""Each example, cut down to the stages written, is checked as the whole example is.

The one thing that cannot hold is a check that reads a part a later stage writes: cut down it can
only be skipped, with the part named. GUARDED lists those checks, so that none passes unread.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import NamedTuple

import pytest
from document_edits import Json
from dramakit.rules import RuleRegistry
from dramakit.stages import due_at, stage_named
from stage_docs import SKILLS, STAGE_NAMES, WRITES, WriteCut, check_at
from stage_docs import write_cut as write_cut  # the fixture

EXAMPLES = ["harbour", "kitchen"]

# Why a check cannot judge a package that lacks a part: what it reads there.
WHY = {
    "CHR-001": "holds every character the shots and the spoken lines name against the cast",
    "CHR-003": "compares the spelling of a name in the cast, the script, the shots and the lines",
    "CHR-022": "holds every character, look, location and prop of the bible against the shots",
    "CHR-030": "reads the words of the shots beside those of the places and assets",
    "CHR-025": "holds the size of each prop and the height of each character against the shots",
    "DLG-008": "counts the words of the lip-sync lines against what the generator syncs",
    "SCR-015": "counts the changes of place between the scenes, as no beat names its place",
    "SHT-019": "weighs the text in a frame against the overlays that carry the rest",
    "SHT-042": "holds the line a lip-sync shot names against the lines of the narration",
    "SHT-088": "keeps a cut-in of a listener off the first and last words of a lip-sync line",
    "TIM-006": "fits the voice of a lip-sync shot into the shot and the cap of the generator",
    "TIM-016": "holds the voice of a lip-sync shot against the shortest voice the generator takes",
}

PLACED = {rule: "shots" for rule in ("CHR-001", "CHR-003", "CHR-022")}
SCENES = {"SCR-015": "scenes"}
# A rule for generated pieces, which the footage example is not held to.
SIZES = {"CHR-025": "shots"}
# The words of the shots are read beside those of the bible, so the bible stage cannot judge them.
WORDS = {"CHR-030": "shots"}

# Per example and stage: the rules skipped because they read this part, which a later stage writes.
# The beats of harbour name their place, so its changes of place are read from them before the
# scenes exist; the beats of kitchen name none, and only the scenes could tell.
GUARDED: dict[str, dict[str, dict[str, str]]] = {
    "harbour": {
        "brief": {},
        "story": {},
        "bible": {**PLACED, **SIZES, **WORDS},
        "script": {**PLACED, **SIZES, **WORDS, "DLG-008": "narration"},
        "shots": {
            "DLG-008": "narration",
            "SHT-019": "overlays",
            "SHT-042": "narration",
            "SHT-088": "narration",
            "TIM-006": "narration",
            "TIM-016": "narration",
        },
        "audio": {},
        "package": {},
    },
    "kitchen": {
        "brief": {},
        "story": {**SCENES},
        "bible": {**PLACED, **SCENES},
        "script": {**PLACED, **SCENES},
        "shots": {"SHT-042": "narration", "SHT-088": "narration"},
        "audio": {},
        "package": {},
    },
}

CASES = [(base, stage) for base in EXAMPLES for stage in STAGE_NAMES]


class Pair(NamedTuple):
    """An example checked cut at a stage and whole, and the ids of the rules due at the stage."""

    status: int
    cut: Json
    whole_status: int
    whole: Json
    due: set[str]


Compare = Callable[[str, str], Pair]


def rules_in(report: Json, *keys: str) -> set[str]:
    return {each["rule"] for key in keys for each in report[key]}


def skips(report: Json, only: set[str]) -> list[tuple[str, str]]:
    return [(each["rule"], each["reason"]) for each in report["skipped"] if each["rule"] in only]


def not_written(part: str) -> str:
    """What a skipped check says when `part` is the one it read."""
    stage = next(name for name, parts in WRITES.items() if part in parts)
    return f"{part} is not written yet: the stage {stage} (skill {SKILLS[stage]}) writes it"


@pytest.fixture
def compare(write_cut: WriteCut, shipped_registry: RuleRegistry) -> Compare:
    def both(base: str, stage: str) -> Pair:
        status, cut, _ = check_at(write_cut(stage, base=base), "--stage", stage)
        whole_status, whole, _ = check_at(write_cut(base=base))
        due = {rule.id for rule in shipped_registry.rules if due_at(stage_named(stage), rule.skill)}
        return Pair(status, cut, whole_status, whole, due)

    return both


class TestWhatCannotBeJudgedCutDown:
    @pytest.mark.parametrize(("base", "stage"), CASES)
    def test_the_checks_skipped_for_a_part_not_written_are_those_the_table_names(
        self, compare: Compare, base: str, stage: str
    ) -> None:
        skipped = {
            skip["rule"]: skip["reason"]
            for skip in compare(base, stage).cut["skipped"]
            if "is not written yet" in skip["reason"] or "is not read yet" in skip["reason"]
        }

        assert skipped == {rule: not_written(part) for rule, part in GUARDED[base][stage].items()}

    def test_the_table_gives_the_reason_of_each_rule_it_names_and_of_no_other(self) -> None:
        named = {rule for stages in GUARDED.values() for rules in stages.values() for rule in rules}

        assert named == set(WHY)

    def test_the_table_has_a_row_for_each_stage_of_each_example(self) -> None:
        assert {base: tuple(stages) for base, stages in GUARDED.items()} == {
            base: STAGE_NAMES for base in EXAMPLES
        }


class TestEverythingElseIsJudgedAsTheWholeExampleIs:
    @pytest.mark.parametrize(("base", "stage"), CASES)
    def test_the_findings_are_those_the_whole_example_gives_for_the_same_rules(
        self, compare: Compare, base: str, stage: str
    ) -> None:
        pair = compare(base, stage)
        compared = pair.due - set(GUARDED[base][stage])

        assert pair.cut["findings"] == [
            each for each in pair.whole["findings"] if each["rule"] in compared
        ]

    @pytest.mark.parametrize(("base", "stage"), CASES)
    def test_the_same_rules_run_and_are_skipped_for_the_same_reasons(
        self, compare: Compare, base: str, stage: str
    ) -> None:
        pair = compare(base, stage)
        compared = pair.due - set(GUARDED[base][stage])

        assert rules_in(pair.cut, "ran") == rules_in(pair.whole, "ran") & compared
        assert skips(pair.cut, compared) == skips(pair.whole, compared)
        assert rules_in(pair.cut, "not_built") == rules_in(pair.whole, "not_built") & compared

    @pytest.mark.parametrize(("base", "stage"), CASES)
    def test_every_rule_the_whole_example_reaches_is_judged_skipped_or_left_for_later(
        self, compare: Compare, base: str, stage: str
    ) -> None:
        pair = compare(base, stage)
        reached = rules_in(pair.whole, "ran", "skipped", "not_built")

        assert rules_in(pair.cut, "ran", "skipped", "not_built") == reached & pair.due
        assert set(pair.cut["later"]) == reached - pair.due

    @pytest.mark.parametrize(("base", "stage"), CASES)
    def test_the_notes_and_the_status_are_those_of_the_whole_example(
        self, compare: Compare, base: str, stage: str
    ) -> None:
        pair = compare(base, stage)

        assert (pair.status, pair.cut["notes"]) == (pair.whole_status, pair.whole["notes"])
