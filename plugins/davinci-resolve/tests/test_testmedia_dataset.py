"""The dataset core: names, rows, the index and the description of a dataset."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from dvrkit.testmedia_dataset import (
    ClipJob,
    IndexRow,
    description_document,
    index_markdown,
    plain_file_name,
    require_clips,
    stamp,
)
from dvrkit.testmedia_kinds import Scale
from testmedia_dataset_docs import FakeSource, StubRecipe
from testmedia_fakes import plan_for


def row(**fields: object) -> IndexRow:
    """A valid row for a clip; `fields` replace what it has."""
    values: dict[str, object] = {
        "shot_id": "s1",
        "file": "a.mp4",
        "tests": "A plain clip",
        "probe": (("warn", "colour_untagged"),),
        "shot_status": "ok",
        "bind": "ok",
        "prepare": "AAC sound to PCM",
        "kind": "plain-24n1",
    }
    values.update(fields)
    return IndexRow(**values)  # type: ignore[arg-type]


@pytest.fixture
def source(tmp_path: Path) -> FakeSource:
    return FakeSource(tmp_path)


@pytest.fixture
def recipe() -> StubRecipe:
    return StubRecipe()


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "set"


class TestStamp:
    def test_the_epoch_is_spelled_the_way_the_schemas_want(self) -> None:
        assert stamp() == "2026-10-01T09:00:00Z"

    @pytest.mark.parametrize(
        ("minutes", "text"),
        [
            (1, "2026-10-01T09:01:00Z"),
            (59, "2026-10-01T09:59:00Z"),
            (60, "2026-10-01T10:00:00Z"),
            (900, "2026-10-02T00:00:00Z"),
        ],
    )
    def test_minutes_move_the_clock_on_through_hours_and_days(
        self, minutes: int, text: str
    ) -> None:
        assert stamp(minutes) == text

    @pytest.mark.parametrize("minutes", [-1, 1.5, "3", None, True])
    def test_minutes_that_are_not_a_count_are_refused(self, minutes: object) -> None:
        with pytest.raises(ValueError, match="minutes must be a whole number, 0 or more"):
            stamp(minutes)  # type: ignore[arg-type]


class TestPlainFileName:
    def test_a_good_name_comes_back_unchanged(self) -> None:
        assert plain_file_name("clip one.mp4", ".mp4") == "clip one.mp4"

    @pytest.mark.parametrize("name", ["a/b.mp4", "../b.mp4", "a\\b.mp4", "..", ".", "a\0b.mp4"])
    def test_a_name_that_reaches_outside_the_folder_is_refused(self, name: str) -> None:
        with pytest.raises(ValueError, match="a file name may not hold a path"):
            plain_file_name(name, ".mp4")

    @pytest.mark.parametrize("name", ["a.mov", "a", ".mp4", "a.mp4x", "A.MP4"])
    def test_a_name_with_another_ending_is_refused(self, name: str) -> None:
        with pytest.raises(ValueError, match=r"a file name here must end in \.mp4"):
            plain_file_name(name, ".mp4")

    def test_a_wrong_ending_is_named_in_the_message_together_with_the_name(self) -> None:
        message = "a file name here must end in .mp4: 'a.mov'"

        with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
            plain_file_name("a.mov", ".mp4")

    def test_a_long_name_with_a_wrong_ending_is_cut_in_the_message(self) -> None:
        with pytest.raises(ValueError, match="a file name here must end in") as caught:
            plain_file_name("x" * 5000, ".mp4")

        assert str(caught.value).startswith("a file name here must end in .mp4: 'xxxx")
        assert len(str(caught.value)) < 300

    @pytest.mark.parametrize("name", ["", "  ", None, 5, b"a.mp4"])
    def test_a_name_that_is_no_text_is_refused(self, name: object) -> None:
        with pytest.raises(ValueError, match="file name must be a non-empty text"):
            plain_file_name(name, ".mp4")

    def test_a_hostile_name_is_cut_and_quoted_in_the_message(self) -> None:
        with pytest.raises(ValueError, match="a file name may not hold a path") as caught:
            plain_file_name("../" + "x" * 5000, ".mp4")

        assert str(caught.value).startswith("a file name may not hold a path: '../xxxx")
        assert len(str(caught.value)) < 300


class TestClipJob:
    def test_a_job_keeps_its_name_and_plan(self) -> None:
        plan = plan_for("plain-24n1")

        job = ClipJob("a.mp4", plan)

        assert (job.name, job.plan) == ("a.mp4", plan)

    @pytest.mark.parametrize("name", ["a.mov", "dir/a.mp4", ""])
    def test_a_name_that_is_no_clip_name_is_refused(self, name: str) -> None:
        with pytest.raises(ValueError, match="file name"):
            ClipJob(name, plan_for("plain-24n1"))

    @pytest.mark.parametrize("plan", [None, "plain-24n1", 5])
    def test_a_plan_that_is_no_plan_is_refused(self, plan: object) -> None:
        with pytest.raises(ValueError, match="plan must be a ClipPlan"):
            ClipJob("a.mp4", plan)  # type: ignore[arg-type]


class TestIndexRow:
    def test_a_valid_row_keeps_what_it_was_given(self) -> None:
        made = row()

        assert (made.shot_id, made.file, made.kind) == ("s1", "a.mp4", "plain-24n1")
        assert made.probe == (("warn", "colour_untagged"),)

    def test_a_shot_without_a_clip_has_neither_file_nor_kind(self) -> None:
        assert row(file=None, kind=None).file is None

    @pytest.mark.parametrize("status", ["ok", "refused", "missing", "planned"])
    def test_every_shot_status_of_the_chain_is_accepted(self, status: str) -> None:
        assert row(shot_status=status).shot_status == status

    @pytest.mark.parametrize("status", ["stale", "OK", "", "done"])
    def test_another_status_is_refused_with_the_list(self, status: str) -> None:
        with pytest.raises(ValueError, match="shot_status must be one of") as caught:
            row(shot_status=status)

        assert str(caught.value) == (
            f"shot_status must be one of ok, refused, missing, planned, got {status!r}"
        )

    @pytest.mark.parametrize("level", ["info", "FAIL", "", "error"])
    def test_a_finding_level_other_than_warn_or_fail_is_refused(self, level: str) -> None:
        message = f"a finding level is warn or fail, got {level!r}"

        with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
            row(probe=((level, "colour_untagged"),))

    @pytest.mark.parametrize("field", ["shot_id", "tests", "bind", "prepare"])
    @pytest.mark.parametrize("text", ["a | b", "a\nb", "", "  "])
    def test_text_that_would_break_the_table_is_refused(self, field: str, text: str) -> None:
        with pytest.raises(ValueError, match=re.escape(field)):
            row(**{field: text})

    def test_a_cell_with_a_pipe_is_refused_with_the_text_quoted(self) -> None:
        message = "tests may not hold a pipe or a line break, got 'a | b'"

        with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
            row(tests="a | b")

    def test_a_very_long_cell_is_cut_in_the_message(self) -> None:
        with pytest.raises(ValueError, match="prepare may not hold") as caught:
            row(prepare="x" * 5000 + "|")

        assert str(caught.value).startswith("prepare may not hold a pipe or a line break, got 'xxx")
        assert len(str(caught.value)) < 300

    def test_a_finding_code_with_a_pipe_is_refused(self) -> None:
        with pytest.raises(ValueError, match="finding code may not hold a pipe"):
            row(probe=(("warn", "a|b"),))

    @pytest.mark.parametrize("file", ["a.mov", "dir/a.mp4"])
    def test_a_file_that_is_no_clip_name_is_refused(self, file: str) -> None:
        with pytest.raises(ValueError, match="a file name"):
            row(file=file)

    @pytest.mark.parametrize(("file", "kind"), [("a.mp4", None), (None, "plain-24n1")])
    def test_a_file_and_a_kind_come_together_or_not_at_all(
        self, file: str | None, kind: str | None
    ) -> None:
        with pytest.raises(ValueError, match="a row has a kind exactly when it has a file"):
            row(file=file, kind=kind)


class TestIndexMarkdown:
    def render(self, recipe: StubRecipe, rows: list[IndexRow], scale: Scale = Scale.FULL) -> str:
        return index_markdown(recipe, scale, rows)

    def test_the_title_the_summary_and_the_command_come_first(self, recipe: StubRecipe) -> None:
        lines = self.render(recipe, [row()], Scale.SMALL).split("\n")

        assert lines[0] == "# Test media: stub"
        assert lines[2] == "Two plain clips and one document."
        assert lines[4].startswith("Made by `dvr-testmedia dataset stub --scale small`.")

    def test_the_table_has_six_columns_in_a_header_a_rule_and_the_rows(
        self, recipe: StubRecipe
    ) -> None:
        lines = self.render(recipe, [row(), row(file="b.mp4", shot_id="s2")]).split("\n")
        table = [line for line in lines if line.startswith("|")]

        assert table[0] == (
            "| File | Shot | What it tests | dvr-probe | dvr-manifest bind | dvr-prepare |"
        )
        assert table[1] == "| --- | --- | --- | --- | --- | --- |"
        assert [line.count("|") for line in table] == [7, 7, 7, 7]

    def test_a_row_names_its_file_in_code_style_and_its_shot(self, recipe: StubRecipe) -> None:
        text = self.render(recipe, [row()])

        assert "| `a.mp4` | s1 | A plain clip | `colour_untagged` | ok | AAC sound to PCM |" in text

    def test_a_failing_finding_is_marked_and_a_warning_is_not(self, recipe: StubRecipe) -> None:
        text = self.render(
            recipe, [row(probe=(("fail", "frames_off_plan"), ("warn", "aac_audio")))]
        )

        assert "| FAIL `frames_off_plan`, `aac_audio` |" in text

    def test_a_clean_file_says_nothing_was_found(self, recipe: StubRecipe) -> None:
        assert "| nothing |" in self.render(recipe, [row(probe=())])

    def test_a_shot_without_a_clip_says_none(self, recipe: StubRecipe) -> None:
        assert "| none | s9 |" in self.render(recipe, [row(file=None, kind=None, shot_id="s9")])

    def test_notes_follow_the_table_each_as_a_paragraph(self, recipe: StubRecipe) -> None:
        recipe.note_lines = ["First note.", "Second note."]

        text = self.render(recipe, [row()])

        assert text.endswith("|\n\nFirst note.\n\nSecond note.\n")

    def test_without_notes_the_text_still_ends_with_one_newline(self, recipe: StubRecipe) -> None:
        recipe.note_lines = []

        text = self.render(recipe, [row()])

        assert text.endswith("|\n")
        assert not text.endswith("\n\n")


class TestRequireClips:
    def test_clips_that_were_made_pass(self, source: FakeSource, folder: Path) -> None:
        folder.mkdir()
        clip = source.make(plan_for("plain-24n1"), folder / "a.mp4")

        require_clips({"a.mp4": clip, "b.mp4": clip}, ["a.mp4", "b.mp4"])

    def test_no_names_need_no_clips(self) -> None:
        require_clips({}, [])

    def test_the_clips_that_are_missing_are_all_named(
        self, source: FakeSource, folder: Path
    ) -> None:
        folder.mkdir()
        clip = source.make(plan_for("plain-24n1"), folder / "a.mp4")

        with pytest.raises(ValueError, match="made holds no clip named") as caught:
            require_clips({"a.mp4": clip}, ["a.mp4", "b.mp4", "c.mp4"])

        assert str(caught.value) == "made holds no clip named b.mp4, c.mp4"

    @pytest.mark.parametrize("made", [None, ["a.mp4"], "a.mp4", 5])
    def test_something_that_is_no_mapping_is_refused(self, made: object) -> None:
        message = f"made must map clip names to made clips, got {made!r}"

        with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
            require_clips(made, [])  # type: ignore[arg-type]


class TestDescription:
    def test_it_names_the_dataset_the_scale_and_every_document(
        self, recipe: StubRecipe, source: FakeSource, folder: Path
    ) -> None:
        folder.mkdir()
        clip = source.make(plan_for("plain-24n1"), folder / "a.mp4")

        document = description_document(
            recipe, Scale.SMALL, [row()], {"a.mp4": clip}, ["x.json", "INDEX.md"]
        )

        assert document["dataset"] == "stub"
        assert document["scale"] == "small"
        assert document["summary"] == recipe.summary
        assert document["documents"] == ["x.json", "INDEX.md"]

    def test_a_clip_row_carries_its_size_and_hash_and_what_to_expect(
        self, recipe: StubRecipe, source: FakeSource, folder: Path
    ) -> None:
        folder.mkdir()
        clip = source.make(plan_for("plain-24n1"), folder / "a.mp4")

        document = description_document(
            recipe, Scale.FULL, [row(shot_status="refused")], {"a.mp4": clip}, []
        )

        assert document["rows"] == [
            {
                "shot_id": "s1",
                "file": "a.mp4",
                "kind": "plain-24n1",
                "tests": "A plain clip",
                "bytes": clip.size,
                "sha256": clip.sha256,
                "expect": {
                    "probe": [{"level": "warn", "code": "colour_untagged"}],
                    "shot_status": "refused",
                    "bind": "ok",
                    "prepare": "AAC sound to PCM",
                },
            }
        ]

    def test_a_row_for_a_clip_that_was_not_made_is_refused(self, recipe: StubRecipe) -> None:
        with pytest.raises(ValueError, match=r"made holds no clip named a\.mp4"):
            description_document(recipe, Scale.FULL, [row()], {}, [])

    def test_a_row_without_a_clip_has_no_size_and_no_hash(self, recipe: StubRecipe) -> None:
        document = description_document(recipe, Scale.FULL, [row(file=None, kind=None)], {}, [])

        rows = document["rows"]
        assert isinstance(rows, list)
        assert (rows[0]["file"], rows[0]["kind"], rows[0]["bytes"], rows[0]["sha256"]) == (
            None,
            None,
            None,
            None,
        )
