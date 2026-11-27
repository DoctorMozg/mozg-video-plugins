"""Which targets a film is uploaded to follows from the cuts that were delivered."""

from __future__ import annotations

from pathlib import Path

import pytest
from listing_cuts_docs import MakeVideo, WriteBound, make_video, write_bound
from pubkit.listing_cuts import (
    SHORT_LIMIT_S,
    CutError,
    CutShape,
    SceneStart,
    cut_of_manifest,
    cut_of_video,
    delivered_videos,
    targets_for,
)
from pubkit.listing_model import Target

__all__ = ["make_video", "write_bound"]

LANDSCAPE = CutShape("wide.mp4", 1920, 1080, 90.0)
VERTICAL = CutShape("tall.mp4", 1080, 1920, 45.0)
VIDEO, SHORT, REEL, TIKTOK = (
    Target.YOUTUBE_VIDEO,
    Target.YOUTUBE_SHORT,
    Target.INSTAGRAM_REEL,
    Target.TIKTOK,
)


class TestTargets:
    @pytest.mark.parametrize(
        ("cuts", "targets"),
        [
            pytest.param([LANDSCAPE], [VIDEO], id="landscape only: no short, no reel"),
            pytest.param([VERTICAL], [SHORT, REEL, TIKTOK], id="vertical only: no long video"),
            pytest.param([LANDSCAPE, VERTICAL], [VIDEO, SHORT, REEL, TIKTOK], id="both cuts"),
            pytest.param(
                [CutShape("t", 1080, 1920, SHORT_LIMIT_S)], [SHORT, REEL, TIKTOK], id="at the limit"
            ),
            pytest.param(
                [CutShape("t", 1080, 1920, SHORT_LIMIT_S + 1)], [VIDEO, REEL, TIKTOK], id="over it"
            ),
            pytest.param(
                [CutShape("w", 1920, 1080, 20.0)], [VIDEO], id="a short landscape is no short"
            ),
            pytest.param([CutShape("s", 1080, 1080, 30.0)], [], id="square, short"),
            pytest.param([CutShape("s", 1080, 1080, 400.0)], [VIDEO], id="square, long"),
            pytest.param([], [], id="no cut"),
        ],
    )
    def test_each_kind_of_cut_calls_for_its_targets(
        self, cuts: list[CutShape], targets: list[Target]
    ) -> None:
        assert targets_for(cuts) == tuple(targets)

    def test_two_cuts_of_a_kind_call_for_the_target_once(self) -> None:
        assert targets_for([VERTICAL, CutShape("again", 1080, 1920, 30.0)]) == (SHORT, REEL, TIKTOK)

    def test_the_cuts_must_be_cuts(self) -> None:
        with pytest.raises(ValueError, match="cuts must be CutShape"):
            targets_for(["tall.mp4"])  # type: ignore[list-item]


class TestShapeOfAManifest:
    def test_the_size_the_length_and_the_scene_starts_are_read(
        self, write_bound: WriteBound
    ) -> None:
        cut = cut_of_manifest(write_bound())

        assert (cut.width, cut.height) == (720, 1280)
        assert cut.duration_s == pytest.approx(16.0)
        assert cut.scenes == (SceneStart("sc1", 0.0), SceneStart("sc2", 8.0))

    def test_a_skipped_shot_takes_no_time_and_a_later_scene_moves_up(
        self, write_bound: WriteBound
    ) -> None:
        cut = cut_of_manifest(write_bound(edits={"shots[0].in_s": 0.0, "shots[0].out_s": 1.0}))

        assert cut.scenes[1].start_s == pytest.approx(5.0)

    def test_a_manifest_that_is_not_one_is_refused(self, tmp_path: Path) -> None:
        path = tmp_path / "x.json"
        path.write_text("{}", encoding="utf-8")

        with pytest.raises(CutError, match=r"x\.json"):
            cut_of_manifest(path)


class TestShapeOfAVideo:
    def test_the_size_and_the_length_are_what_ffprobe_says(self, make_video: MakeVideo) -> None:
        cut = cut_of_video(make_video("a.mp4", 320, 568, 2.0))

        assert (cut.name, cut.width, cut.height) == ("a.mp4", 320, 568)
        assert cut.duration_s == pytest.approx(2.0, abs=0.1)
        assert cut.scenes == ()

    def test_a_file_that_is_no_video_is_refused(self, tmp_path: Path) -> None:
        path = tmp_path / "x.mp4"
        path.write_text("not a video", encoding="utf-8")

        with pytest.raises(CutError, match=r"x\.mp4"):
            cut_of_video(path)


class TestDeliveredVideos:
    def test_the_mp4_files_of_the_delivery_folder_come_back_in_name_order(
        self, tmp_path: Path
    ) -> None:
        delivery = tmp_path / "delivery"
        delivery.mkdir()
        for name in ("b.mp4", "a.mp4", "a.pdf", "qc.json"):
            (delivery / name).write_bytes(b"x")
        (delivery / "inner").mkdir()

        assert [each.name for each in delivered_videos(tmp_path)] == ["a.mp4", "b.mp4"]

    def test_a_film_without_a_delivery_folder_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(CutError, match="delivery"):
            delivered_videos(tmp_path)

    def test_a_delivery_folder_without_a_video_is_refused(self, tmp_path: Path) -> None:
        (tmp_path / "delivery").mkdir()

        with pytest.raises(CutError, match=r"no \.mp4"):
            delivered_videos(tmp_path)
