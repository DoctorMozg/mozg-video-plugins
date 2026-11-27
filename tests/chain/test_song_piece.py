"""A music video cut to a song of the user: the song goes from the package to the conform plan."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from .packages import MUSIC_CUE, SONG_FILE, SONG_LENGTH_S, song_package
from .reading import finding_codes, media_of, sha256_of, stem_of
from .suite import requires_programs
from .workshop import Bound, Conformed, Exported, MakeWorkshop, Workshop, load

pytestmark = requires_programs

TIMELINE_FPS = 24


@dataclass(frozen=True)
class Video:
    """The piece after each step; `song` is the file the package names."""

    workshop: Workshop
    exported: Exported
    song: Path
    ledger: Path
    bound: Bound
    conformed: Conformed


@pytest.fixture(scope="module")
def video(make_workshop: MakeWorkshop) -> Video:
    workshop = make_workshop("video")
    package = workshop.place(song_package())
    exported = workshop.export(package)
    ledger = workshop.deliver(exported.plan)
    bound = workshop.bind(exported.skeleton, ledger)
    return Video(
        workshop,
        exported,
        package.parent / SONG_FILE,
        ledger,
        bound,
        workshop.conform(bound.manifest),
    )


def is_file(manifest: Path, written: str, expected: Path) -> bool:
    """Whether a path a manifest wrote, relative to its folder or absolute, is the expected file."""
    return (manifest.parent / written).resolve() == expected.resolve()


class TestTheSongInTheSkeleton:
    def test_the_stem_of_the_cue_carries_the_song_it_hashed(self, video: Video) -> None:
        stem = stem_of(load(video.exported.skeleton), MUSIC_CUE)

        assert (stem["kind"], stem["status"], stem["sha256"], stem["duration_s"]) == (
            "music",
            "ok",
            sha256_of(video.song),
            SONG_LENGTH_S,
        )
        assert is_file(video.exported.skeleton, stem["file"], video.song)

    def test_the_plan_asks_fal_for_no_music(self, video: Video) -> None:
        requests = load(video.exported.plan)["requests"]

        assert "music" not in [each["kind"] for each in requests]
        assert MUSIC_CUE not in [each.get("links", {}).get("cue_id") for each in requests]

    def test_falkit_accepts_the_plan(self, video: Video) -> None:
        run = video.workshop.suite.falkit("plan", "check", video.exported.plan)

        assert run.status == 0, run.report

    def test_dvr_manifest_passes_the_skeleton_strictly(self, video: Video) -> None:
        run = video.workshop.suite.dvr_manifest("check", "--strict", video.exported.skeleton)

        assert run.status == 0, run.report


class TestTheSongInTheConformPlan:
    def test_bind_keeps_the_song_stem_as_the_exporter_wrote_it(self, video: Video) -> None:
        stem = stem_of(load(video.bound.manifest), MUSIC_CUE)

        assert (stem["status"], stem["sha256"]) == ("ok", sha256_of(video.song))
        assert is_file(video.bound.manifest, stem["file"], video.song)

    def test_the_plan_is_not_blocked(self, video: Video) -> None:
        assert video.conformed.run.status == 0, video.conformed.run.report
        assert video.conformed.plan["blocked"] is False
        assert finding_codes(video.conformed.plan, "fail") == []

    def test_the_song_is_placed_on_a_music_track_for_its_whole_length(self, video: Video) -> None:
        placed = {each["stem_id"]: each for each in video.conformed.plan["stems"]}

        song = placed[MUSIC_CUE]

        assert (song["kind"], song["start_frame"], song["source_out"]) == (
            "music",
            0,
            SONG_LENGTH_S * TIMELINE_FPS,
        )

    def test_the_media_of_the_song_is_its_file(self, video: Video) -> None:
        media = media_of(video.conformed.plan, f"stem:{MUSIC_CUE}")

        assert Path(media["path"]).resolve() == video.song.resolve()
        assert media["sha256"] == sha256_of(video.song)


class TestASongFileThatIsGone:
    def test_the_export_refuses_the_piece_and_names_the_file(
        self, make_workshop: MakeWorkshop
    ) -> None:
        workshop = make_workshop("song_gone")
        package = workshop.place(song_package())
        (package.parent / SONG_FILE).unlink()

        run = workshop.suite.dramakit(
            "package", "export", package, "--assembly-manifest", package.parent / "out.json"
        )

        assert run.status == 1, run.report
        assert SONG_FILE in run.out + run.err
        assert not (package.parent / "out.json").exists()
