"""Both datasets written for real at the small scale: files, hashes and documents."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from dvrkit.testmedia_footage import INVENTORY_NAME
from testmedia_dataset_docs import (
    DatasetShelf,
    ledger_errors,
    manifest_findings,
    read_document,
)
from testmedia_docs import leftovers, probe_clip, requires_render

AI_CLIPS = ["s01.mp4", "s02.mp4", "s03.mp4", "s04.mp4", "s05.mp4", "s06_a1.mp4", "s06_a2.mp4"]
FOOTAGE_CLIPS = ["cam_a01.mp4", "cam_a02.mp4", "cam_b01.mp4", "cam_b02.mp4"]
AI_FILES = [*AI_CLIPS, "ledger.json", "skeleton.json", "INDEX.md", "dataset.json"]
FOOTAGE_FILES = [*FOOTAGE_CLIPS, INVENTORY_NAME, "skeleton.json", "INDEX.md", "dataset.json"]
FOOTAGE_FRAMES = {"cam_a01.mp4": 30, "cam_a02.mp4": 24, "cam_b01.mp4": 36, "cam_b02.mp4": 18}
MEBIBYTE = 1024 * 1024


@pytest.fixture(scope="module")
def shelf(tmp_path_factory: pytest.TempPathFactory) -> DatasetShelf:
    return DatasetShelf(tmp_path_factory.mktemp("datasets"))


@pytest.fixture(scope="module")
def ai_batch(shelf: DatasetShelf) -> Path:
    return shelf.dataset("ai-batch")


@pytest.fixture(scope="module")
def footage(shelf: DatasetShelf) -> Path:
    return shelf.dataset("footage")


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def table_lines(folder: Path) -> list[str]:
    return [
        line
        for line in (folder / "INDEX.md").read_text(encoding="utf-8").splitlines()
        if line.startswith("|")
    ]


@requires_render
class TestAiBatchFolder:
    def test_the_folder_holds_seven_clips_and_four_documents(self, ai_batch: Path) -> None:
        assert leftovers(ai_batch) == sorted(AI_FILES)

    def test_the_dataset_is_small_and_every_file_has_content(self, ai_batch: Path) -> None:
        sizes = [path.stat().st_size for path in ai_batch.iterdir()]

        assert min(sizes) > 100
        assert sum(sizes) < MEBIBYTE

    def test_no_two_clips_are_the_same_bytes(self, ai_batch: Path) -> None:
        hashes = {sha256_of(ai_batch / name) for name in AI_CLIPS}

        assert len(hashes) == len(AI_CLIPS)

    @pytest.mark.parametrize("name", AI_CLIPS)
    def test_the_ledger_and_the_description_hold_the_hash_of_the_file(
        self, ai_batch: Path, name: str
    ) -> None:
        ledger = read_document(ai_batch, "ledger.json")
        listed = {
            file["path"]: file["sha256"]
            for entry in ledger["entries"]
            for file in entry.get("files", [])
        }
        described = {
            row["file"]: row["sha256"] for row in read_document(ai_batch, "dataset.json")["rows"]
        }

        assert listed[name] == described[name] == sha256_of(ai_batch / name)

    def test_the_ledger_is_valid_for_its_schema(self, ai_batch: Path) -> None:
        assert ledger_errors(read_document(ai_batch, "ledger.json")) == []

    def test_the_manifest_checker_finds_nothing_in_the_skeleton(self, ai_batch: Path) -> None:
        assert manifest_findings(read_document(ai_batch, "skeleton.json")) == ()

    @pytest.mark.parametrize("name", AI_CLIPS)
    def test_a_clip_decodes_as_many_frames_as_it_claims_unless_it_is_the_damaged_one(
        self, ai_batch: Path, name: str
    ) -> None:
        video = probe_clip(ai_batch / name).video
        claimed, decoded = int(video["nb_frames"]), int(video["nb_read_frames"])

        assert (decoded < claimed) is (name == "s06_a1.mp4")

    def test_the_damaged_clip_still_opens_and_shows_the_start_of_the_picture(
        self, ai_batch: Path
    ) -> None:
        probed = probe_clip(ai_batch / "s06_a1.mp4")

        assert int(probed.video["nb_read_frames"]) > 0

    def test_the_index_has_the_header_the_rule_and_a_row_for_each_submission(
        self, ai_batch: Path
    ) -> None:
        assert len(table_lines(ai_batch)) == 2 + 9

    @pytest.mark.parametrize("name", AI_CLIPS)
    def test_the_index_names_every_clip(self, ai_batch: Path, name: str) -> None:
        assert f"| `{name}` |" in (ai_batch / "INDEX.md").read_text(encoding="utf-8")

    def test_the_description_lists_the_documents_in_the_order_they_were_written(
        self, ai_batch: Path
    ) -> None:
        documents = read_document(ai_batch, "dataset.json")["documents"]

        assert documents == ["ledger.json", "skeleton.json", "INDEX.md", "dataset.json"]

    @pytest.mark.parametrize("name", AI_FILES)
    def test_a_second_run_writes_the_same_bytes(
        self, shelf: DatasetShelf, ai_batch: Path, name: str
    ) -> None:
        again = shelf.dataset("ai-batch", "second")

        assert sha256_of(again / name) == sha256_of(ai_batch / name)


@requires_render
class TestFootageFolder:
    def test_the_folder_holds_four_clips_and_four_documents(self, footage: Path) -> None:
        assert leftovers(footage) == sorted(FOOTAGE_FILES)

    def test_the_dataset_is_small_and_every_file_has_content(self, footage: Path) -> None:
        sizes = [path.stat().st_size for path in footage.iterdir()]

        assert min(sizes) > 100
        assert sum(sizes) < MEBIBYTE

    def test_no_two_clips_are_the_same_bytes(self, footage: Path) -> None:
        hashes = {sha256_of(footage / name) for name in FOOTAGE_CLIPS}

        assert len(hashes) == len(FOOTAGE_CLIPS)

    @pytest.mark.parametrize("name", FOOTAGE_CLIPS)
    def test_a_clip_holds_whole_seconds_of_frames_at_30_fps(self, footage: Path, name: str) -> None:
        video = probe_clip(footage / name).video

        assert (int(video["nb_frames"]), int(video["nb_read_frames"])) == (
            FOOTAGE_FRAMES[name],
            FOOTAGE_FRAMES[name],
        )
        assert video["r_frame_rate"] == "30/1"

    @pytest.mark.parametrize("name", FOOTAGE_CLIPS)
    def test_the_inventory_gives_the_length_the_file_has(self, footage: Path, name: str) -> None:
        listed = {
            clip["file"]: clip["duration_s"]
            for clip in read_document(footage, INVENTORY_NAME)["clips"]
        }

        assert listed[name] == pytest.approx(
            float(probe_clip(footage / name).video["duration"]), abs=0.05
        )

    def test_the_manifest_checker_finds_nothing_in_the_skeleton(self, footage: Path) -> None:
        assert manifest_findings(read_document(footage, "skeleton.json")) == ()

    def test_the_index_has_the_header_the_rule_and_a_row_for_each_clip_and_the_unbound_shot(
        self, footage: Path
    ) -> None:
        assert len(table_lines(footage)) == 2 + 5

    @pytest.mark.parametrize("name", FOOTAGE_FILES)
    def test_a_second_run_writes_the_same_bytes(
        self, shelf: DatasetShelf, footage: Path, name: str
    ) -> None:
        again = shelf.dataset("footage", "second")

        assert sha256_of(again / name) == sha256_of(footage / name)


@requires_render
class TestNothingElseIsWritten:
    def test_the_shelf_holds_only_dataset_folders(
        self, shelf: DatasetShelf, ai_batch: Path, footage: Path
    ) -> None:
        folders = {"ai-batch-first", "ai-batch-second", "footage-first", "footage-second"}

        assert set(leftovers(shelf.folder)) <= folders
        assert {ai_batch.name, footage.name} <= set(leftovers(shelf.folder))
