"""The round reel cut by the real ffmpeg from tiny takes and read back with ffprobe: its frames,
its sound, the song under a slate and a name that is never cut twice."""

from __future__ import annotations

import array
import hashlib
import json
import math
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from dvrkit.prepare_io import PrepareInputError
from dvrkit.prepare_reel import Reel, ReelPlanner, write_reel
from dvrkit.prepare_select import select_manifest
from dvrkit.probe import MediaProber
from manifest_docs import Doc, manifest, shot, stem
from media_files import ClipSpec, make_clip, requires_ffmpeg
from prepare_media import stem_file

pytestmark = requires_ffmpeg

STEP_TIMEOUT_S = 60
PROBE = ("ffprobe", "-v", "error", "-count_frames")
DECODE = ("ffmpeg", "-nostdin", "-v", "error")
MONO_PCM = ("-map", "0:a:0", "-ac", "1", "-f", "s16le", "-")
SIZE = (160, 90)
# Below this a stretch is silence; a sine of ffmpeg's default level reads about -21 dBFS.
SILENT_DB = -60.0
SOUNDING_DB = -35.0


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def streams(path: Path) -> dict[str, dict[str, Any]]:
    """The first picture and sound stream of `path`, frames counted by decoding."""
    entries = "stream=codec_type,codec_name,width,height,r_frame_rate,nb_read_frames,duration"
    done = subprocess.run(
        [*PROBE, "-show_entries", f"{entries},sample_rate", "-of", "json", str(path)],
        capture_output=True,
        text=True,
        timeout=STEP_TIMEOUT_S,
        check=True,
    )
    found: list[dict[str, Any]] = json.loads(done.stdout)["streams"]
    return {each["codec_type"]: each for each in found}


def level_db(path: Path, start: float, end: float) -> float:
    """The RMS level of the sound between `start` and `end` seconds, in dBFS of mono 16-bit."""
    done = subprocess.run(
        [*DECODE, "-ss", f"{start}", "-t", f"{end - start}", "-i", str(path), *MONO_PCM],
        capture_output=True,
        timeout=STEP_TIMEOUT_S,
        check=True,
    )
    samples = array.array("h", done.stdout)
    power = sum(value * value for value in samples) / max(1, len(samples))
    return 10 * math.log10(max(power, 1e-12) / 32768**2)


@dataclass(frozen=True)
class Cut:
    """A reel cut from a folder of takes: what it was planned as and where it lies."""

    reel: Reel
    path: Path


def cut(folder: Path, with_song: bool) -> Cut:
    """Take a with a window, a silent insert over it shorter than its span, an unbound shot b,
    and, when asked, a song of 2 s from 2 s on, which lies under the slate of b."""
    folder.mkdir()
    take = make_clip(folder, ClipSpec(name="a.mp4", frames=72, audio_codec="aac", audio_rate=44100))
    over = make_clip(folder, ClipSpec(name="i.mp4", frames=10, size=(36, 64)))
    shots: list[Doc] = [
        shot(
            "a", 1, status="ok", file="a.mp4", sha256=sha256(take), planned_s=2, in_s=0.5, out_s=2.5
        ),
        shot("i", 2, status="ok", file="i.mp4", sha256=sha256(over), planned_s=1)
        | {"insert_over": "a", "at_s": 0.5},
        shot("b", 3, status="missing", planned_s=1),
    ]
    stems: list[Doc] = []
    if with_song:
        song = stem_file(folder, "m1.wav", codec="pcm_s16le", rate=48000)
        stems = [
            stem("m1", kind="music", status="ok", file="m1.wav", sha256=sha256(song), offset_s=2)
        ]
    document = manifest(shots, stems, width=SIZE[0], height=SIZE[1])
    (folder / "assembly.json").write_text(json.dumps(document))
    reel = ReelPlanner(MediaProber()).plan(select_manifest(folder / "assembly.json"))
    write_reel(reel, folder / "reel.mp4")
    return Cut(reel, folder / "reel.mp4")


@pytest.fixture(scope="module")
def with_song(tmp_path_factory: pytest.TempPathFactory) -> Cut:
    return cut(tmp_path_factory.mktemp("reel") / "song", with_song=True)


class TestTheReelAsCut:
    def test_the_picture_has_every_planned_frame_at_the_size_and_rate_of_the_project(
        self, with_song: Cut
    ) -> None:
        picture = streams(with_song.path)["video"]

        found = (int(picture["nb_read_frames"]), picture["width"], picture["height"])
        assert (found, picture["r_frame_rate"], with_song.reel.length) == ((72, *SIZE), "24/1", 72)

    def test_the_sound_is_aac_at_the_project_rate_as_long_as_the_picture(
        self, with_song: Cut
    ) -> None:
        sound = streams(with_song.path)["audio"]

        assert (sound["codec_name"], sound["sample_rate"]) == ("aac", "48000")
        assert float(sound["duration"]) == pytest.approx(3.0, abs=1 / 24)

    def test_the_take_plays_its_sound_and_the_song_plays_under_the_slate(
        self, with_song: Cut
    ) -> None:
        levels = [level_db(with_song.path, *span) for span in [(0.1, 0.4), (2.2, 2.8)]]

        assert min(levels) > SOUNDING_DB, levels

    def test_a_name_that_is_taken_is_never_cut_again(self, with_song: Cut) -> None:
        before = with_song.path.read_bytes()

        with pytest.raises(PrepareInputError, match="never overwrites a file"):
            write_reel(with_song.reel, with_song.path)

        assert with_song.path.read_bytes() == before


def test_without_a_song_the_slate_is_silent(tmp_path: Path) -> None:
    made = cut(tmp_path / "plain", with_song=False)

    assert (made.reel.has_song, level_db(made.path, 2.2, 2.8) < SILENT_DB) == (False, True)
