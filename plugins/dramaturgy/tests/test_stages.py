"""The stages a package is written in: the order, the parts of each, and what is due at a stage."""

from __future__ import annotations

import pytest
from document_edits import Json
from dramakit.rules import Mode, RuleRegistry
from dramakit.stages import (
    REVIEW_SKILL,
    STAGES,
    absent_parts,
    due_at,
    needs_through,
    part_at,
    require_parts,
    stage_named,
    stage_names,
    writer_of,
)
from stage_docs import SKILLS, STAGE_NAMES, WRITES


def every_path() -> list[str]:
    return [part.path for stage in STAGES for part in stage.parts]


class TestTheTable:
    def test_the_stages_follow_the_workflow_of_the_skills(self) -> None:
        assert stage_names() == STAGE_NAMES
        assert {stage.name: stage.skill for stage in STAGES} == SKILLS

    def test_each_stage_writes_the_parts_the_skills_write(self) -> None:
        written = {stage.name: tuple(part.path for part in stage.parts) for stage in STAGES}

        assert written == WRITES

    def test_no_part_is_written_by_two_stages(self) -> None:
        paths = every_path()

        assert len(paths) == len(set(paths))

    def test_the_parts_are_all_the_places_of_the_contract_a_stage_writes(
        self, package_schema: Json
    ) -> None:
        # A member added to the contract without a stage would pass every staged check unread.
        defs = package_schema["$defs"]
        sections = {"script": defs["script"], "tail": defs["tail"]}
        expected = {
            name
            for name in package_schema["properties"]
            if name not in {"contract_version", "package_id", *sections}
        }
        expected |= {
            f"{section}.{name}"
            for section, definition in sections.items()
            for name in definition["properties"]
        }
        # The reviewer adds findings at every stage, so the tail's list is nobody's single part.
        expected.discard("tail.findings")

        assert set(every_path()) == expected

    def test_the_shipped_rules_all_belong_to_a_stage_or_to_the_review(
        self, shipped_registry: RuleRegistry
    ) -> None:
        owners = {rule.skill for rule in shipped_registry.rules}

        assert owners <= {*SKILLS.values(), REVIEW_SKILL}
        assert all(due_at(STAGES[-1], skill) for skill in owners)


class TestLookups:
    def test_a_stage_is_found_by_its_name(self) -> None:
        assert stage_named("shots").skill == "drama-shots"

    @pytest.mark.parametrize("name", ["", "Brief", "review", "whole"])
    def test_an_unknown_stage_is_refused_with_the_stages_there_are(self, name: str) -> None:
        with pytest.raises(ValueError, match=r"unknown stage .*choose from \['brief', 'story'"):
            stage_named(name)

    @pytest.mark.parametrize(
        ("path", "stage"),
        [
            ("brief", "brief"),
            ("script.beats", "story"),
            ("script.file", "script"),
            ("scenes", "shots"),
            ("overlays", "audio"),
            ("tail.provenance", "package"),
        ],
    )
    def test_a_part_is_written_by_one_stage(self, path: str, stage: str) -> None:
        assert writer_of(path).name == stage

    def test_a_path_that_is_no_part_is_refused(self) -> None:
        with pytest.raises(ValueError, match=r"'tail\.findings' is no part a stage writes"):
            writer_of("tail.findings")

    def test_a_stage_names_itself_and_its_skill(self) -> None:
        assert stage_named("bible").label == "the stage bible (skill drama-bible)"

    def test_needs_are_the_paths_given(self) -> None:
        assert require_parts("brief", "scenes") == frozenset({"brief", "scenes"})

    def test_a_need_that_is_no_part_is_refused(self) -> None:
        with pytest.raises(ValueError, match="'scene' is no part"):
            require_parts("brief", "scene")

    def test_the_needs_of_a_stage_are_its_parts_and_those_before_it(self) -> None:
        through_story = needs_through(stage_named("story"))

        assert through_story == {"brief", "footage", "owner_notes", "script.beats", "script.facts"}

    def test_the_needs_of_the_last_stage_are_every_part(self) -> None:
        assert needs_through(STAGES[-1]) == set(every_path())


class TestWhatACommandFills:
    def test_only_the_provenance_is_filled_in_by_a_command(self) -> None:
        filled = {
            part.path: part.filled_by for stage in STAGES for part in stage.parts if part.filled_by
        }

        assert filled == {"tail.provenance": "dramakit package seal"}

    def test_a_part_is_looked_up_by_its_path(self) -> None:
        assert part_at("shots") in stage_named("shots").parts

    def test_a_path_that_is_no_part_is_refused(self) -> None:
        with pytest.raises(ValueError, match=r"'tail\.findings' is no part a stage writes"):
            part_at("tail.findings")


class TestWhatIsDue:
    @pytest.mark.parametrize(("stage", "skill"), list(SKILLS.items()))
    def test_a_skill_is_due_at_its_own_stage(self, stage: str, skill: str) -> None:
        assert due_at(stage_named(stage), skill)

    def test_a_skill_is_due_at_the_stages_after_its_own(self) -> None:
        assert due_at(stage_named("audio"), "drama-story")

    def test_a_skill_is_not_due_before_its_own_stage(self) -> None:
        assert not due_at(stage_named("bible"), "drama-script")

    @pytest.mark.parametrize("stage", STAGE_NAMES)
    def test_the_review_is_due_at_every_stage(self, stage: str) -> None:
        assert due_at(stage_named(stage), REVIEW_SKILL)

    def test_a_skill_that_writes_no_stage_is_refused(self) -> None:
        with pytest.raises(ValueError, match="the skill 'drama-poetry' writes no stage"):
            due_at(stage_named("brief"), "drama-poetry")

    @pytest.mark.parametrize("skill", ["", "  "])
    def test_a_blank_skill_is_refused(self, skill: str) -> None:
        with pytest.raises(ValueError, match="the skill of a rule must be a non-empty text"):
            due_at(stage_named("brief"), skill)


class TestAbsentParts:
    @staticmethod
    def nothing(path: str) -> bool:
        return False

    def test_every_part_is_absent_from_an_empty_package(self) -> None:
        absent = absent_parts(self.nothing)

        assert [part.path for _, part in absent] == every_path()

    def test_a_part_that_is_there_is_not_listed(self) -> None:
        absent = absent_parts(lambda path: path in {"brief", "scenes"})

        assert {"brief", "scenes"}.isdisjoint(part.path for _, part in absent)

    def test_each_absent_part_comes_with_the_stage_that_writes_it(self) -> None:
        assert all(writer_of(part.path) is stage for stage, part in absent_parts(self.nothing))


class TestWhatAModeNeeds:
    def parts_needed_in(self, mode: Mode) -> set[str]:
        return {part.path for stage in STAGES for part in stage.parts if part.is_needed_in(mode)}

    def test_a_generated_package_needs_a_cast_and_no_clips(self) -> None:
        needed = self.parts_needed_in(Mode.GENERATED)

        assert {"characters", "locations", "props", "assets"} <= needed
        assert "footage" not in needed

    def test_a_footage_package_needs_clips_and_no_cast(self) -> None:
        needed = self.parts_needed_in(Mode.FOOTAGE)

        assert "footage" in needed
        assert not {"characters", "locations", "props", "assets"} & needed

    def test_a_mixed_package_needs_both(self) -> None:
        assert {"footage", "characters"} <= self.parts_needed_in(Mode.MIXED)

    @pytest.mark.parametrize("mode", list(Mode))
    def test_the_word_count_is_needed_in_no_mode(self, mode: Mode) -> None:
        assert "script.words" not in self.parts_needed_in(mode)

    @pytest.mark.parametrize("mode", list(Mode))
    def test_the_brief_and_the_beats_are_needed_in_every_mode(self, mode: Mode) -> None:
        assert {"brief", "script.beats", "scenes", "shots"} <= self.parts_needed_in(mode)
