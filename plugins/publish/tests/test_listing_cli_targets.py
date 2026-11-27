"""`pubkit listing targets`: the targets the delivered cuts call for, and why."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from listing_cuts_docs import MakeVideo, WriteBound
from listing_cuts_docs import make_video as make_video  # the fixture
from listing_cuts_docs import write_bound as write_bound  # the fixture
from pubkit.app import main
from pubkit.cli import EXIT_OK, EXIT_USAGE

Answer = tuple[int, str, str]


def run_listing(*argv: str) -> Answer:
    out, err = io.StringIO(), io.StringIO()
    status = main(["listing", "targets", *argv], out, err)
    return status, out.getvalue(), err.getvalue()


class TestFromVideos:
    def test_a_vertical_video_calls_for_a_short_a_reel_and_a_tiktok(
        self, make_video: MakeVideo
    ) -> None:
        clip = make_video("tall.mp4", 180, 320, 2.0)

        status, out, err = run_listing("--video", str(clip))

        assert (status, err) == (EXIT_OK, "")
        assert out.splitlines() == [
            "youtube_video: no text (no cut is landscape or longer than a Short)",
            "youtube_short: text (tall.mp4: 180x320, 2 s)",
            "instagram_reel: text (tall.mp4: 180x320, 2 s)",
            "tiktok: text (tall.mp4: 180x320, 2 s)",
        ]

    def test_a_landscape_video_alone_calls_for_the_long_video(self, make_video: MakeVideo) -> None:
        clip = make_video("wide.mp4", 320, 180, 2.0)

        _, out, _ = run_listing("--video", str(clip))

        assert out.splitlines()[0] == "youtube_video: text (wide.mp4: 320x180, 2 s)"
        assert all(": no text (" in line for line in out.splitlines()[1:])

    def test_the_json_names_the_targets_and_the_cuts(self, make_video: MakeVideo) -> None:
        clips = [make_video("a.mp4", 320, 180), make_video("b.mp4", 180, 320)]

        _, out, _ = run_listing(
            "--json", *[arg for clip in clips for arg in ("--video", str(clip))]
        )

        found = json.loads(out)
        assert found["targets"] == ["youtube_video", "youtube_short", "instagram_reel", "tiktok"]
        assert [(each["name"], each["width"], each["height"]) for each in found["cuts"]] == [
            ("a.mp4", 320, 180),
            ("b.mp4", 180, 320),
        ]


class TestFromAFilmFolder:
    def test_the_delivery_folder_is_read(self, make_video: MakeVideo, tmp_path: Path) -> None:
        make_video("delivery/film-tall.mp4", 180, 320)
        make_video("delivery/film-wide.mp4", 320, 180)

        status, out, _ = run_listing("--film", str(tmp_path))

        assert status == EXIT_OK
        assert out.splitlines()[0].startswith("youtube_video: text (film-wide.mp4")
        assert out.splitlines()[1].startswith("youtube_short: text (film-tall.mp4")


class TestFromABoundManifest:
    def test_the_manifest_gives_the_shape_of_its_cut(self, write_bound: WriteBound) -> None:
        _, out, _ = run_listing("--cut", str(write_bound()))

        assert out.splitlines()[1] == "youtube_short: text (bound.json: 720x1280, 16 s)"


class TestRefusing:
    def test_no_cut_is_a_refusal(self) -> None:
        status, out, err = run_listing()

        assert (status, out) == (EXIT_USAGE, "")
        assert "name at least one cut" in err

    def test_a_file_that_is_no_video_is_refused_by_name(self, tmp_path: Path) -> None:
        path = tmp_path / "x.mp4"
        path.write_text("x", encoding="utf-8")

        status, _, err = run_listing("--video", str(path))

        assert status == EXIT_USAGE
        assert "x.mp4" in err


@pytest.mark.parametrize("flag", ["--video", "--cut", "--film"])
def test_a_flag_takes_a_path(flag: str) -> None:
    with pytest.raises(SystemExit):
        run_listing(flag)
