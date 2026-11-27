"""Writing a dataset: the folder, the refusals, the rollback of a failed run and the limits."""

from __future__ import annotations

import errno
import json
import logging
import os
from pathlib import Path

import pytest
from dvrkit import testmedia_dataset
from dvrkit.cli_io import json_text
from dvrkit.testmedia_dataset import (
    DESCRIPTION_NAME,
    INDEX_NAME,
    MAX_DATASET_BYTES,
    DatasetWriter,
    index_markdown,
)
from dvrkit.testmedia_kinds import ClipError, Scale
from testmedia_dataset_docs import FakeSource, StubRecipe, WriteRefusing
from testmedia_docs import leftovers, sealed_folder

LOGGER = "dvrkit.testmedia_dataset"
HALF = MAX_DATASET_BYTES // 2


@pytest.fixture
def source(tmp_path: Path) -> FakeSource:
    return FakeSource(tmp_path)


@pytest.fixture
def writer(source: FakeSource) -> DatasetWriter:
    return DatasetWriter(source)


@pytest.fixture
def recipe() -> StubRecipe:
    return StubRecipe()


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "set"


class TestWritingADataset:
    def test_the_folder_holds_the_clips_the_documents_and_nothing_else(
        self, writer: DatasetWriter, recipe: StubRecipe, folder: Path
    ) -> None:
        writer.write(recipe, folder)

        assert leftovers(folder) == ["INDEX.md", "a.mp4", "b.mp4", "dataset.json", "docs.json"]

    def test_the_result_lists_clips_then_documents_then_the_index_then_the_description(
        self, writer: DatasetWriter, recipe: StubRecipe, folder: Path
    ) -> None:
        written = writer.write(recipe, folder)

        assert [file.path.name for file in written.files] == [
            "a.mp4",
            "b.mp4",
            "docs.json",
            INDEX_NAME,
            DESCRIPTION_NAME,
        ]

    def test_every_file_is_listed_with_its_real_size_and_the_kind_of_a_clip(
        self, writer: DatasetWriter, recipe: StubRecipe, folder: Path
    ) -> None:
        written = writer.write(recipe, folder)

        assert [file.size for file in written.files] == [
            (folder / file.path.name).stat().st_size for file in written.files
        ]
        assert [file.kind for file in written.files] == ["plain-24n1"] * 2 + [None] * 3

    def test_the_size_of_a_document_with_letters_beyond_ascii_is_counted_in_bytes(
        self,
        writer: DatasetWriter,
        recipe: StubRecipe,
        folder: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(recipe, "documents", lambda scale, made: {"docs.json": {"t": "клип ü"}})

        written = writer.write(recipe, folder)

        assert [file.size for file in written.files] == [
            (folder / file.path.name).stat().st_size for file in written.files
        ]

    def test_the_total_adds_up_and_the_result_names_its_dataset(
        self, writer: DatasetWriter, recipe: StubRecipe, folder: Path
    ) -> None:
        written = writer.write(recipe, folder, Scale.SMALL)

        assert written.total_bytes == sum(file.size for file in written.files)
        assert (written.name, written.scale, written.folder) == ("stub", Scale.SMALL, folder)

    def test_the_scale_defaults_to_full_and_reaches_the_recipe(
        self, writer: DatasetWriter, recipe: StubRecipe, folder: Path
    ) -> None:
        writer.write(recipe, folder)

        assert json.loads((folder / "docs.json").read_text())["scale"] == "full"

    def test_the_small_scale_reaches_the_recipe_and_the_index(
        self, writer: DatasetWriter, recipe: StubRecipe, folder: Path
    ) -> None:
        writer.write(recipe, folder, Scale.SMALL)

        assert json.loads((folder / "docs.json").read_text())["scale"] == "small"
        assert "--scale small" in (folder / INDEX_NAME).read_text()

    def test_documents_are_json_with_a_final_newline(
        self, writer: DatasetWriter, recipe: StubRecipe, folder: Path
    ) -> None:
        writer.write(recipe, folder)

        text = (folder / "docs.json").read_text()
        assert text == json_text({"clips": ["a.mp4", "b.mp4"], "scale": "full"})

    def test_the_description_lists_every_document_and_a_row_for_every_clip(
        self, writer: DatasetWriter, recipe: StubRecipe, folder: Path
    ) -> None:
        writer.write(recipe, folder)

        description = json.loads((folder / DESCRIPTION_NAME).read_text())
        assert description["documents"] == ["docs.json", "INDEX.md", "dataset.json"]
        assert [item["file"] for item in description["rows"]] == ["a.mp4", "b.mp4"]

    def test_the_index_is_the_markdown_of_the_rows(
        self, writer: DatasetWriter, recipe: StubRecipe, folder: Path
    ) -> None:
        writer.write(recipe, folder)

        assert (folder / INDEX_NAME).read_text() == index_markdown(
            recipe, Scale.FULL, recipe.rows(Scale.FULL)
        )

    def test_the_room_is_checked_for_the_folder_that_holds_the_new_one(
        self, writer: DatasetWriter, recipe: StubRecipe, source: FakeSource, folder: Path
    ) -> None:
        writer.write(recipe, folder)

        assert source.ready == [folder.parent]

    def test_rows_may_also_describe_shots_that_have_no_clip(
        self, writer: DatasetWriter, recipe: StubRecipe, folder: Path
    ) -> None:
        recipe.row_files = ["a.mp4", "b.mp4", None]

        writer.write(recipe, folder)

        description = json.loads((folder / DESCRIPTION_NAME).read_text())
        assert [item["file"] for item in description["rows"]] == ["a.mp4", "b.mp4", None]

    @pytest.mark.parametrize("name", ["docs.json", INDEX_NAME, DESCRIPTION_NAME])
    def test_two_runs_write_the_same_documents(
        self, writer: DatasetWriter, recipe: StubRecipe, tmp_path: Path, name: str
    ) -> None:
        writer.write(recipe, tmp_path / "one")
        writer.write(recipe, tmp_path / "two")

        assert (tmp_path / "one" / name).read_bytes() == (tmp_path / "two" / name).read_bytes()

    def test_nothing_is_written_beside_the_folder(
        self, writer: DatasetWriter, recipe: StubRecipe, tmp_path: Path, folder: Path
    ) -> None:
        writer.write(recipe, folder)

        assert leftovers(tmp_path) == ["set"]


class TestRefusingAFolder:
    def test_a_folder_that_exists_is_never_touched(
        self, writer: DatasetWriter, recipe: StubRecipe, source: FakeSource, folder: Path
    ) -> None:
        folder.mkdir()
        (folder / "mine.txt").write_text("precious")

        with pytest.raises(ClipError) as caught:
            writer.write(recipe, folder)

        assert str(caught.value) == f"refusing to overwrite {folder}"
        assert leftovers(folder) == ["mine.txt"]
        assert (source.ready, source.made) == ([], [])

    def test_a_file_in_the_place_of_the_folder_is_refused(
        self, writer: DatasetWriter, recipe: StubRecipe, folder: Path
    ) -> None:
        folder.write_text("a file")

        with pytest.raises(ClipError, match="refusing to overwrite"):
            writer.write(recipe, folder)

        assert folder.read_text() == "a file"

    def test_a_dangling_link_counts_as_taken(
        self, writer: DatasetWriter, recipe: StubRecipe, tmp_path: Path, folder: Path
    ) -> None:
        folder.symlink_to(tmp_path / "nowhere")

        with pytest.raises(ClipError, match="refusing to overwrite"):
            writer.write(recipe, folder)

        assert not (tmp_path / "nowhere").exists()

    def test_a_link_to_a_folder_is_refused_and_the_folder_it_points_to_is_untouched(
        self, writer: DatasetWriter, recipe: StubRecipe, tmp_path: Path, folder: Path
    ) -> None:
        (tmp_path / "real").mkdir()
        folder.symlink_to(tmp_path / "real")

        with pytest.raises(ClipError, match="refusing to overwrite"):
            writer.write(recipe, folder)

        assert leftovers(tmp_path / "real") == []

    def test_a_missing_parent_is_named(
        self, writer: DatasetWriter, recipe: StubRecipe, tmp_path: Path
    ) -> None:
        with pytest.raises(ClipError) as caught:
            writer.write(recipe, tmp_path / "no" / "set")

        assert str(caught.value) == f"the folder of set does not exist: {tmp_path / 'no'}"

    def test_a_folder_that_appears_during_the_run_is_left_alone(
        self,
        writer: DatasetWriter,
        recipe: StubRecipe,
        folder: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        def raced(self: Path, *args: object, **kwargs: object) -> None:
            os.mkdir(self)
            (self / "theirs.txt").write_text("theirs")
            raise FileExistsError(17, "File exists", str(self))

        monkeypatch.setattr(Path, "mkdir", raced)

        with pytest.raises(ClipError, match="refusing to overwrite"):
            writer.write(recipe, folder)

        assert leftovers(folder) == ["theirs.txt"]

    @pytest.mark.skipif(os.geteuid() == 0, reason="root writes into any folder")
    def test_a_parent_that_cannot_be_written_is_a_clip_error(
        self, writer: DatasetWriter, recipe: StubRecipe, tmp_path: Path
    ) -> None:
        with sealed_folder(tmp_path / "sealed") as sealed, pytest.raises(ClipError) as caught:
            writer.write(recipe, sealed / "set")

        assert str(caught.value).startswith(f"cannot create {sealed / 'set'}: ")

    def test_a_folder_that_cannot_be_made_for_another_reason_says_which(
        self,
        writer: DatasetWriter,
        recipe: StubRecipe,
        folder: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        def full(self: Path, *args: object, **kwargs: object) -> None:
            raise OSError(errno.ENOSPC, "No space left on device")

        monkeypatch.setattr(Path, "mkdir", full)

        with pytest.raises(ClipError) as caught:
            writer.write(recipe, folder)

        assert str(caught.value) == f"cannot create {folder}: [Errno 28] No space left on device"

    def test_a_source_that_is_not_ready_stops_the_run_before_the_folder_is_made(
        self,
        writer: DatasetWriter,
        recipe: StubRecipe,
        source: FakeSource,
        tmp_path: Path,
        folder: Path,
    ) -> None:
        source.ready_error = ClipError("only 0.00 GiB are free")

        with pytest.raises(ClipError, match=r"only 0\.00 GiB are free"):
            writer.write(recipe, folder)

        assert leftovers(tmp_path) == []
        assert source.made == []

    def test_without_a_source_of_its_own_the_writer_still_refuses_a_taken_folder(
        self, recipe: StubRecipe, folder: Path
    ) -> None:
        folder.mkdir()

        with pytest.raises(ClipError, match="refusing to overwrite"):
            DatasetWriter().write(recipe, folder)


class TestCallerMistakes:
    @pytest.mark.parametrize("recipe", [None, "ai-batch", object(), 5])
    def test_a_recipe_that_is_no_recipe_is_refused(
        self, writer: DatasetWriter, folder: Path, recipe: object
    ) -> None:
        with pytest.raises(ValueError, match="recipe must be a dataset recipe"):
            writer.write(recipe, folder)  # type: ignore[arg-type]

    @pytest.mark.parametrize("target", [None, "set", b"set", 5])
    def test_a_folder_that_is_no_path_is_refused(
        self, writer: DatasetWriter, recipe: StubRecipe, target: object
    ) -> None:
        with pytest.raises(ValueError, match="folder must be a Path"):
            writer.write(recipe, target)  # type: ignore[arg-type]

    @pytest.mark.parametrize("scale", ["small", "full", None, 1])
    def test_a_scale_that_is_no_scale_is_refused(
        self, writer: DatasetWriter, recipe: StubRecipe, folder: Path, scale: object
    ) -> None:
        with pytest.raises(ValueError, match="scale must be a Scale"):
            writer.write(recipe, folder, scale)  # type: ignore[arg-type]

    @pytest.mark.parametrize("source", ["maker", 5, object()])
    def test_a_source_that_cannot_make_clips_is_refused(self, source: object) -> None:
        with pytest.raises(ValueError, match="source must make clips"):
            DatasetWriter(source)  # type: ignore[arg-type]

    def test_the_refused_source_and_recipe_are_shown_in_the_message(
        self, writer: DatasetWriter, folder: Path
    ) -> None:
        with pytest.raises(ValueError, match=r"^source must make clips, got 'maker'$"):
            DatasetWriter("maker")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match=r"^recipe must be a dataset recipe, got None$"):
            writer.write(None, folder)  # type: ignore[arg-type]


class TestRollback:
    def test_a_clip_that_fails_takes_the_clips_before_it_and_the_folder_away(
        self,
        writer: DatasetWriter,
        recipe: StubRecipe,
        source: FakeSource,
        tmp_path: Path,
        folder: Path,
    ) -> None:
        source.fail_on = "b.mp4"

        with pytest.raises(ClipError, match="ffmpeg could not make that clip"):
            writer.write(recipe, folder)

        assert source.made == [folder / "a.mp4"]
        assert leftovers(tmp_path) == []

    def test_the_first_clip_failing_leaves_nothing_either(
        self,
        writer: DatasetWriter,
        recipe: StubRecipe,
        source: FakeSource,
        tmp_path: Path,
        folder: Path,
    ) -> None:
        source.fail_on = "a.mp4"

        with pytest.raises(ClipError):
            writer.write(recipe, folder)

        assert leftovers(tmp_path) == []

    def test_an_interrupt_cleans_up_as_well_and_still_reaches_the_caller(
        self,
        writer: DatasetWriter,
        recipe: StubRecipe,
        source: FakeSource,
        tmp_path: Path,
        folder: Path,
    ) -> None:
        source.fail_on = "b.mp4"
        source.fail_with = KeyboardInterrupt()

        with pytest.raises(KeyboardInterrupt):
            writer.write(recipe, folder)

        assert leftovers(tmp_path) == []

    def test_a_document_that_fails_takes_the_clips_away_too(
        self,
        writer: DatasetWriter,
        recipe: StubRecipe,
        tmp_path: Path,
        folder: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        def broken(scale: Scale, made: object) -> dict[str, object]:
            raise ClipError("the ledger could not be built")

        monkeypatch.setattr(recipe, "documents", broken)

        with pytest.raises(ClipError, match="the ledger could not be built"):
            writer.write(recipe, folder)

        assert leftovers(tmp_path) == []

    def test_a_document_that_cannot_be_written_takes_the_ones_before_it_away(
        self,
        writer: DatasetWriter,
        recipe: StubRecipe,
        tmp_path: Path,
        folder: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(testmedia_dataset, "write_text_once", WriteRefusing(INDEX_NAME))

        with pytest.raises(ClipError, match="the disk is full"):
            writer.write(recipe, folder)

        assert leftovers(tmp_path) == []

    def test_something_that_is_gone_already_does_not_stop_the_cleaning(
        self,
        writer: DatasetWriter,
        recipe: StubRecipe,
        tmp_path: Path,
        folder: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        def meddling(scale: Scale, made: dict[str, object]) -> dict[str, object]:
            (folder / "a.mp4").unlink()
            raise ClipError("boom")

        monkeypatch.setattr(recipe, "documents", meddling)

        with pytest.raises(ClipError, match="boom"):
            writer.write(recipe, folder)

        assert leftovers(tmp_path) == []

    def test_a_document_json_cannot_hold_is_a_failure_with_nothing_left(
        self,
        writer: DatasetWriter,
        recipe: StubRecipe,
        tmp_path: Path,
        folder: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(
            recipe, "documents", lambda scale, made: {"x.json": {"n": float("nan")}}
        )

        with pytest.raises(ValueError, match="not JSON compliant"):
            writer.write(recipe, folder)

        assert leftovers(tmp_path) == []

    def test_a_folder_with_something_else_in_it_stays_and_says_so(
        self,
        writer: DatasetWriter,
        recipe: StubRecipe,
        folder: Path,
        caplog: pytest.LogCaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        caplog.set_level(logging.DEBUG, logger=LOGGER)

        def meddling(scale: Scale, made: dict[str, object]) -> dict[str, object]:
            (folder / "foreign.txt").write_text("not ours")
            raise ClipError("boom")

        monkeypatch.setattr(recipe, "documents", meddling)

        with pytest.raises(ClipError, match="boom"):
            writer.write(recipe, folder)

        assert leftovers(folder) == ["foreign.txt"]
        assert [record.levelno for record in caplog.records] == [
            logging.INFO,
            logging.WARNING,
            logging.WARNING,
        ]
        assert (
            caplog.records[-1]
            .getMessage()
            .startswith(f"the folder {folder} stays, it holds something else: ")
        )


class TestSizeLimit:
    def test_exactly_the_limit_is_still_fine(
        self, writer: DatasetWriter, recipe: StubRecipe, source: FakeSource, folder: Path
    ) -> None:
        source.reported_size = HALF

        written = writer.write(recipe, folder)

        assert sum(file.size for file in written.files if file.kind) == MAX_DATASET_BYTES

    def test_one_byte_over_is_refused_with_the_clip_that_crossed_it(
        self,
        writer: DatasetWriter,
        recipe: StubRecipe,
        source: FakeSource,
        tmp_path: Path,
        folder: Path,
    ) -> None:
        source.reported_size = HALF + 1

        with pytest.raises(ClipError) as caught:
            writer.write(recipe, folder)

        assert str(caught.value) == (
            "the clips passed 40 MB after b.mp4, which is too much for this disk"
        )
        assert leftovers(tmp_path) == []

    def test_the_limit_is_forty_mebibytes(self) -> None:
        assert MAX_DATASET_BYTES == 40 * 1024 * 1024


class TestRecipeMistakes:
    def test_a_clip_named_twice_is_refused_before_anything_is_made(
        self,
        writer: DatasetWriter,
        recipe: StubRecipe,
        source: FakeSource,
        tmp_path: Path,
        folder: Path,
    ) -> None:
        recipe.clips = ["a.mp4", "b.mp4", "a.mp4", "b.mp4", "c.mp4"]

        with pytest.raises(ClipError) as caught:
            writer.write(recipe, folder)

        assert str(caught.value) == "a dataset names these clips twice: a.mp4, b.mp4"
        assert (source.ready, source.made, leftovers(tmp_path)) == ([], [], [])

    def test_a_dataset_without_clips_is_refused(
        self, writer: DatasetWriter, recipe: StubRecipe, folder: Path
    ) -> None:
        recipe.clips = []

        with pytest.raises(ClipError, match="a dataset needs at least one clip"):
            writer.write(recipe, folder)

    def test_a_document_cannot_take_the_name_of_the_description(
        self, writer: DatasetWriter, recipe: StubRecipe, tmp_path: Path, folder: Path
    ) -> None:
        recipe.document_names = ["dataset.json"]

        with pytest.raises(ClipError) as caught:
            writer.write(recipe, folder)

        assert str(caught.value) == (
            "a dataset document cannot be named dataset.json, which is the index"
        )
        assert leftovers(tmp_path) == []

    @pytest.mark.parametrize("name", ["INDEX.md", "docs.txt", "../docs.json", "sub/docs.json"])
    def test_a_document_name_that_is_not_a_json_file_in_the_folder_is_refused(
        self, writer: DatasetWriter, recipe: StubRecipe, tmp_path: Path, folder: Path, name: str
    ) -> None:
        recipe.document_names = [name]

        with pytest.raises(ValueError, match="file name"):
            writer.write(recipe, folder)

        assert leftovers(tmp_path) == []

    def test_a_clip_without_a_row_is_refused(
        self, writer: DatasetWriter, recipe: StubRecipe, tmp_path: Path, folder: Path
    ) -> None:
        recipe.row_files = ["a.mp4"]

        with pytest.raises(ClipError, match=r"the index has no row for b\.mp4"):
            writer.write(recipe, folder)

        assert leftovers(tmp_path) == []

    def test_a_row_for_a_file_that_is_no_clip_is_refused(
        self, writer: DatasetWriter, recipe: StubRecipe, folder: Path
    ) -> None:
        recipe.row_files = ["a.mp4", "b.mp4", "c.mp4"]

        with pytest.raises(ClipError) as caught:
            writer.write(recipe, folder)

        assert str(caught.value) == "the index has a row for c.mp4, which is no clip of the dataset"

    def test_two_rows_for_one_clip_are_refused(
        self, writer: DatasetWriter, recipe: StubRecipe, folder: Path
    ) -> None:
        recipe.row_files = ["a.mp4", "a.mp4", "b.mp4"]

        with pytest.raises(ClipError, match=r"the index has two rows for a\.mp4"):
            writer.write(recipe, folder)
