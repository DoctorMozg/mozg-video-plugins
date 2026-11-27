"""The footage dataset: camera-like clips, their inventory and a skeleton of footage shots."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from dvrkit.testmedia_dataset import ClipJob, DatasetRecipe, DatasetWriter
from dvrkit.testmedia_footage import (
    CAMERAS,
    INVENTORY_NAME,
    MANIFEST_ID,
    TAKES,
    Footage,
    inventory_document,
    skeleton_document,
)
from dvrkit.testmedia_kinds import Scale
from dvrkit.testmedia_maker import MadeClip
from testmedia_dataset_docs import FakeSource, manifest_findings

RECIPE = Footage()
CLIP_NAMES = ["cam_a01.mp4", "cam_a02.mp4", "cam_b01.mp4", "cam_b02.mp4"]
SHOT_IDS = ["f01", "f02", "f03", "f04", "f05", "f06"]
# The four clips at 30 fps: 4.0, 3.2, 4.8 and 2.4 s at full scale, a quarter of that at small.
FRAMES = {
    Scale.FULL: [120, 96, 144, 72],
    Scale.SMALL: [30, 24, 36, 18],
}


def inventory_clips(made: Mapping[str, MadeClip]) -> list[dict[str, Any]]:
    clips: list[dict[str, Any]] = inventory_document(made)["clips"]  # type: ignore[assignment]
    return clips


@pytest.fixture(params=[Scale.FULL, Scale.SMALL], ids=["full", "small"])
def scale(request: pytest.FixtureRequest) -> Scale:
    return Scale(request.param)


@pytest.fixture
def made(tmp_path: Path, scale: Scale) -> dict[str, MadeClip]:
    source = FakeSource(tmp_path)
    return {job.name: source.make(job.plan, tmp_path / job.name) for job in RECIPE.jobs(scale)}


@pytest.fixture
def shots(scale: Scale) -> dict[str, dict[str, Any]]:
    listed: list[dict[str, Any]] = skeleton_document(scale)["shots"]  # type: ignore[assignment]
    return {shot["shot_id"]: shot for shot in listed}


class TestTheRecipe:
    def test_it_is_a_dataset_recipe_named_footage(self) -> None:
        assert isinstance(RECIPE, DatasetRecipe)
        assert RECIPE.name == "footage"

    def test_the_summary_tells_about_the_two_shots_that_cannot_be_bound(self) -> None:
        assert "reaches past the end of its clip" in RECIPE.summary
        assert "has not been copied yet" in RECIPE.summary

    def test_the_documents_are_an_inventory_and_a_skeleton(
        self, scale: Scale, made: dict[str, MadeClip]
    ) -> None:
        assert list(RECIPE.documents(scale, made)) == [INVENTORY_NAME, "skeleton.json"]


class TestTheClips:
    def test_there_are_four_clips_named_after_their_clip_ids(self, scale: Scale) -> None:
        assert [job.name for job in RECIPE.jobs(scale)] == CLIP_NAMES
        assert [camera.clip_id + ".mp4" for camera in CAMERAS] == CLIP_NAMES

    def test_they_are_camera_like_clips_at_30_fps(self, scale: Scale) -> None:
        kinds = {job.plan.kind.name for job in RECIPE.jobs(scale)}
        rates = {job.plan.kind.fps for job in RECIPE.jobs(scale)}

        assert (kinds, rates) == ({"footage-like"}, {30})

    def test_the_frame_counts_are_whole_seconds_of_the_clips_at_30_fps(self, scale: Scale) -> None:
        assert [job.plan.frames for job in RECIPE.jobs(scale)] == FRAMES[scale]

    def test_every_clip_has_its_own_length(self, scale: Scale) -> None:
        assert len({job.plan.seconds for job in RECIPE.jobs(scale)}) == 4

    def test_every_clip_has_its_own_title_and_look_so_no_two_are_alike(self, scale: Scale) -> None:
        kinds = [job.plan.kind for job in RECIPE.jobs(scale)]

        assert [kind.title for kind in kinds] == [camera.title for camera in CAMERAS]
        assert len({kind.palette for kind in kinds}) == 4

    def test_the_jobs_are_clip_jobs_at_the_scale_asked_for(self, scale: Scale) -> None:
        jobs = RECIPE.jobs(scale)

        assert all(isinstance(job, ClipJob) for job in jobs)
        assert {job.plan.scale for job in jobs} == {scale}

    def test_a_scale_may_be_given_as_its_name(self) -> None:
        assert RECIPE.jobs("small") == RECIPE.jobs(Scale.SMALL)

    def test_a_scale_that_is_no_scale_is_refused(self) -> None:
        with pytest.raises(ValueError, match="scale must be one of full, small"):
            RECIPE.jobs("huge")


class TestTheInventory:
    def test_it_lists_each_clip_with_its_id_file_and_length(
        self, scale: Scale, made: dict[str, MadeClip]
    ) -> None:
        inventory = inventory_document(made)

        lengths = [frames / 30 for frames in FRAMES[scale]]
        assert inventory == {
            "clips": [
                {"clip_id": camera.clip_id, "file": camera.file, "duration_s": round(length, 3)}
                for camera, length in zip(CAMERAS, lengths, strict=True)
            ]
        }

    def test_the_length_is_the_one_the_file_has_when_it_differs_from_the_plan(
        self, made: dict[str, MadeClip]
    ) -> None:
        clip = made["cam_a02.mp4"]
        made["cam_a02.mp4"] = replace(clip, facts=replace(clip.facts, seconds=3.14159))

        assert inventory_clips(made)[1]["duration_s"] == 3.142

    def test_a_clip_that_was_not_made_is_refused(self, made: dict[str, MadeClip]) -> None:
        del made["cam_b01.mp4"]

        with pytest.raises(ValueError, match=r"made holds no clip named cam_b01\.mp4"):
            inventory_document(made)

    def test_something_that_is_no_mapping_of_clips_is_refused(self) -> None:
        with pytest.raises(ValueError, match="made must map clip names to made clips"):
            inventory_document([])  # type: ignore[arg-type]


class TestTheSkeleton:
    def test_the_manifest_checker_finds_nothing_in_it(self, scale: Scale) -> None:
        assert manifest_findings(skeleton_document(scale)) == ()

    def test_it_names_itself_and_has_no_ledger_plan(self, scale: Scale) -> None:
        skeleton = skeleton_document(scale)

        assert skeleton["manifest_id"] == MANIFEST_ID
        assert "sources" not in skeleton

    def test_the_project_is_30_fps_at_the_size_of_the_footage(self, scale: Scale) -> None:
        project: dict[str, Any] = skeleton_document(scale)["project"]  # type: ignore[assignment]
        size = (1080, 1920) if scale is Scale.FULL else (144, 256)

        assert (project["timeline_fps"], project["width"], project["height"]) == (30, *size)
        assert project["audio_rate"] == 48000

    def test_the_footage_is_not_ai_generated(self, scale: Scale) -> None:
        project: dict[str, Any] = skeleton_document(scale)["project"]  # type: ignore[assignment]

        assert project["disclosure"] == {"ai_generated": False}

    def test_it_plans_six_shots_in_order(self, shots: dict[str, dict[str, Any]]) -> None:
        assert list(shots) == SHOT_IDS
        assert [shot["order"] for shot in shots.values()] == [1, 2, 3, 4, 5, 6]
        assert [take.shot_id for take in TAKES] == SHOT_IDS

    def test_every_shot_is_planned_footage_that_expects_sound(
        self, shots: dict[str, dict[str, Any]]
    ) -> None:
        assert {shot["origin"] for shot in shots.values()} == {"footage"}
        assert {shot["status"] for shot in shots.values()} == {"planned"}
        assert {shot["audio_content"] for shot in shots.values()} == {"ambience"}

    def test_a_shot_asks_for_a_range_of_a_clip_by_its_clip_id(
        self, shots: dict[str, dict[str, Any]]
    ) -> None:
        assert {shot_id: shot["clip_id"] for shot_id, shot in shots.items()} == {
            "f01": "cam_a01",
            "f02": "cam_a01",
            "f03": "cam_a02",
            "f04": "cam_b01",
            "f05": "cam_b02",
            "f06": "cam_c01",
        }

    def test_the_planned_length_is_the_range(self, shots: dict[str, dict[str, Any]]) -> None:
        assert all(
            shot["planned_s"] == pytest.approx(shot["out_s"] - shot["in_s"])
            for shot in shots.values()
        )

    def test_the_first_clip_is_cut_into_two_halves_that_meet(
        self, scale: Scale, shots: dict[str, dict[str, Any]]
    ) -> None:
        length = FRAMES[scale][0] / 30

        assert shots["f01"]["in_s"] == 0.0
        assert shots["f01"]["out_s"] == pytest.approx(length / 2)
        assert shots["f02"]["in_s"] == shots["f01"]["out_s"]
        assert shots["f02"]["out_s"] == pytest.approx(length)

    def test_only_one_range_reaches_past_the_end_of_its_clip(
        self, scale: Scale, shots: dict[str, dict[str, Any]]
    ) -> None:
        lengths = {
            camera.clip_id: frames / 30
            for camera, frames in zip(CAMERAS, FRAMES[scale], strict=True)
        }
        past = [
            shot_id
            for shot_id, shot in shots.items()
            if shot["clip_id"] in lengths and shot["out_s"] > lengths[shot["clip_id"]] + 1e-9
        ]

        assert past == ["f05"]

    def test_the_last_shot_asks_for_a_clip_the_inventory_does_not_list(
        self, scale: Scale, made: dict[str, MadeClip], shots: dict[str, dict[str, Any]]
    ) -> None:
        listed = {clip["clip_id"] for clip in inventory_clips(made)}

        assert shots["f06"]["clip_id"] not in listed
        assert {shot["clip_id"] for shot in shots.values()} - listed == {"cam_c01"}

    def test_a_scale_may_be_given_as_its_name(self) -> None:
        assert skeleton_document("small") == skeleton_document(Scale.SMALL)

    def test_a_scale_that_is_no_scale_is_refused(self) -> None:
        with pytest.raises(ValueError, match="scale must be one of full, small"):
            skeleton_document("huge")


class TestTheRows:
    def test_there_is_a_row_for_each_clip_and_one_for_the_shot_without_a_clip(
        self, scale: Scale
    ) -> None:
        rows = RECIPE.rows(scale)

        assert [row.file for row in rows] == [*CLIP_NAMES, None]
        assert [row.shot_id for row in rows] == ["f01, f02", "f03", "f04", "f05", "f06"]

    def test_a_clip_row_names_the_kind_and_the_camera_and_its_length(self, scale: Scale) -> None:
        rows = RECIPE.rows(scale)
        size = "1080x1920" if scale is Scale.FULL else "144x256"
        seconds = "4" if scale is Scale.FULL else "1"

        assert rows[0].kind == "footage-like"
        assert rows[0].tests == (
            f"Camera A, clip 1, {seconds} s: 30 fps, {size}, AAC, "
            "a still card with slow handheld drift."
        )

    def test_every_clip_has_the_same_two_probe_warnings_and_the_same_preparation(
        self, scale: Scale
    ) -> None:
        rows = RECIPE.rows(scale)[:4]

        assert {row.probe for row in rows} == {(("warn", "colour_untagged"), ("warn", "aac_audio"))}
        assert {row.prepare for row in rows} == {"AAC sound to PCM"}

    def test_the_shots_of_each_clip_are_bound_or_refused_as_the_ranges_say(
        self, scale: Scale
    ) -> None:
        assert [row.shot_status for row in RECIPE.rows(scale)] == [
            "ok",
            "ok",
            "ok",
            "refused",
            "planned",
        ]

    @pytest.mark.parametrize(
        ("chosen", "expected"),
        [
            (
                Scale.FULL,
                [
                    "ok: f01 frames 0-60, f02 frames 60-120 of 120; the file is hashed once",
                    "ok: f03 frames 24-72 of 96",
                    "ok: f04 frames 0-144 of 144",
                    "refused: source_range_invalid, f05 ends at frame 108 and the clip has 72",
                ],
            ),
            (
                Scale.SMALL,
                [
                    "ok: f01 frames 0-15, f02 frames 15-30 of 30; the file is hashed once",
                    "ok: f03 frames 6-18 of 24",
                    "ok: f04 frames 0-36 of 36",
                    "refused: source_range_invalid, f05 ends at frame 27 and the clip has 18",
                ],
            ),
        ],
    )
    def test_the_bind_column_gives_the_source_frames_of_each_range(
        self, chosen: Scale, expected: list[str]
    ) -> None:
        assert [row.bind for row in RECIPE.rows(chosen)[:4]] == expected

    def test_the_shot_without_a_clip_stays_planned_and_has_nothing_to_probe(
        self, scale: Scale
    ) -> None:
        row = RECIPE.rows(scale)[-1]

        assert (row.file, row.kind, row.probe) == (None, None, ())
        assert row.tests == "Asks for cam_c01, a clip that is on no card yet."
        assert row.bind == "stays planned: a clip that was not copied yet is not missing"
        assert row.prepare == "nothing: there is no file"


class TestRowsForAnotherScale:
    def test_a_scale_may_be_given_as_its_name(self) -> None:
        assert RECIPE.rows("small") == RECIPE.rows(Scale.SMALL)

    def test_a_scale_that_is_no_scale_is_refused(self) -> None:
        with pytest.raises(ValueError, match="scale must be one of full, small"):
            RECIPE.rows("huge")


class TestTheNotes:
    def test_the_first_note_explains_how_a_shot_finds_its_clip(self, scale: Scale) -> None:
        assert RECIPE.notes(scale)[0].startswith("`inventory.json` lists each clip with its id")

    def test_the_second_note_explains_the_range(self, scale: Scale) -> None:
        assert "`in_s` to `out_s` in seconds of the source clip" in RECIPE.notes(scale)[1]


class TestThroughTheWriter:
    def test_the_dataset_is_written_with_its_four_documents(
        self, tmp_path: Path, scale: Scale
    ) -> None:
        written = DatasetWriter(FakeSource(tmp_path)).write(RECIPE, tmp_path / "set", scale)

        names = [file.path.name for file in written.files]
        assert names == [*CLIP_NAMES, "inventory.json", "skeleton.json", "INDEX.md", "dataset.json"]

    def test_the_inventory_on_disk_has_the_lengths_the_clips_claim(
        self, tmp_path: Path, scale: Scale
    ) -> None:
        DatasetWriter(FakeSource(tmp_path)).write(RECIPE, tmp_path / "set", scale)

        inventory = json.loads((tmp_path / "set" / INVENTORY_NAME).read_text())
        assert [clip["duration_s"] for clip in inventory["clips"]] == [
            round(frames / 30, 3) for frames in FRAMES[scale]
        ]

    def test_the_index_has_a_row_for_every_clip_and_for_the_shot_without_one(
        self, tmp_path: Path, scale: Scale
    ) -> None:
        DatasetWriter(FakeSource(tmp_path)).write(RECIPE, tmp_path / "set", scale)

        index = (tmp_path / "set" / "INDEX.md").read_text()
        assert all(f"| `{name}` |" in index for name in CLIP_NAMES)
        assert "| none | f06 |" in index
