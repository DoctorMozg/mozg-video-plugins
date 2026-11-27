"""A film of animkit takes alone: takes manifest picks the newest retakes, reads the stems and the
series, and ffkit render cuts it into the series' folder with its sound."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

from .media import Media
from .suite import requires_programs
from .workshop import Json, MakeWorkshop, Workshop, load

pytestmark = requires_programs

SHOT_S = 2
SERIES = "chain-tales"
# The chain's clips are 72x128 at 24 fps, so a scene of that page takes them as its renders.
SCENE: Json = {
    "scene_version": 2,
    "size": [72, 128],
    "fps": 24,
    "duration_s": SHOT_S,
    "background": "#f4efe6",
    "parts": [{"id": "dot", "position": [36, 64], "art": '<circle r="8"/>'}],
}


@dataclass(frozen=True)
class Film:
    workshop: Workshop
    manifest: Path
    newest: Path
    printed: str


@pytest.fixture(scope="module")
def film(make_workshop: MakeWorkshop, media: Media) -> Film:
    """Two shots, the first retaken once, a voice line over a quieter bed, episode 2."""
    workshop = make_workshop("takes-film")
    scenes = {shot: workshop.save(SCENE, f"{shot}.scene.json") for shot in ("s01", "s02")}
    takes = scenes["s01"].parent / "takes"
    media.make(takes / "s01-v1.mp4", SHOT_S, sound=False)
    newest = media.make(takes / "s01-v2.mp4", SHOT_S, sound=False)
    media.make(takes / "s02-v1.mp4", SHOT_S, sound=False)
    media.make(takes / "audio" / "line.wav", 1.5)
    media.make(takes / "audio" / "bed.wav", 2 * SHOT_S)
    stems = takes / "stems.json"
    stems.write_text(json.dumps([
        {"kind": "voice", "file": "audio/line.wav", "at_s": 0.5, "duck_priority": 2},
        {"kind": "music", "file": "audio/bed.wav", "gain_db": -18, "duck_priority": 1},
    ]), encoding="utf-8")  # fmt: skip
    manifest = takes.parent / "ep2.manifest.json"
    run = workshop.suite.animkit(
        "takes", "manifest", "--take", "s01", scenes["s01"], takes,
        "--take", "s02", scenes["s02"], takes, "--stems", stems,
        "--series", SERIES, "--episode", "2", "--manifest-id", "chain-tales-2", "--out", manifest,
    ).succeeded()  # fmt: skip
    return Film(workshop, manifest, newest, run.out)


class TestTheManifest:
    def test_the_newest_retake_plays_and_the_stems_keep_their_levels(self, film: Film) -> None:
        document = load(film.manifest)
        assert document["shots"][0]["file"] == str(film.newest.resolve())
        assert [(s["kind"], s.get("gain_db"), s["duck_priority"]) for s in document["stems"]] == [
            ("voice", None, 2), ("music", -18, 1)
        ]  # fmt: skip
        assert document["project"]["series"] == {"series_id": SERIES, "episode": 2}
        assert "2 take(s) and 2 stem(s), 4 s" in film.printed


class TestTheRender:
    def test_ffkit_cuts_the_episode_into_its_series_folder_with_sound(
        self, film: Film, tmp_path: Path
    ) -> None:
        run = film.workshop.suite.ffkit(
            "render", film.manifest, "--out", tmp_path, "--master", "none"
        )

        assert run.status == 0, run.report
        assert not list(tmp_path.glob("*.mp4"))
        [review] = (tmp_path / SERIES).glob("*.mp4")
        probed = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type",
             "-of", "json", str(review)],
            capture_output=True, text=True, check=True, timeout=60,
        )  # fmt: skip
        found = json.loads(probed.stdout)
        assert float(found["format"]["duration"]) == pytest.approx(2 * SHOT_S, abs=0.1)
        assert sorted(stream["codec_type"] for stream in found["streams"]) == ["audio", "video"]
