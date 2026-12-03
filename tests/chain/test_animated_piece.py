"""A piece that mixes fal shots with animated ones: the plan asks fal only for its own shots,
animkit's export hands over the animated takes, and bind and the ffmpeg render cut all four."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

from .media import Media
from .reading import sha256_of
from .suite import requires_programs
from .workshop import EXAMPLES, Bound, Exported, Json, MakeWorkshop, Workshop, example, load

pytestmark = requires_programs

ANIMATED = {"s01": "cutout", "s04": "motion"}
ON_FAL = ("s02", "s03")
SHOT_S = 4
# The chain's clips are 72x128 at 24 fps, so a scene of that page renders a take that fits.
SCENE = {
    "scene_version": 2,
    "size": [72, 128],
    "fps": 24,
    "duration_s": SHOT_S,
    "parts": [{"id": "dot", "position": [36, 64], "pivot": [0, 0], "art": '<circle r="8"/>'}],
    "tracks": [],
}


def animated_package() -> Json:
    package = example("harbour-morning")
    package["package_id"] = "harbour-animated"
    for shot in package["shots"]:
        if shot["id"] in ANIMATED:
            shot["engine"] = "animated"
            shot["animation"] = {"technique": ANIMATED[shot["id"]]}
    return package


@dataclass(frozen=True)
class Piece:
    workshop: Workshop
    exported: Exported
    takes: dict[str, Path]
    film: Path
    bound: Bound


@pytest.fixture(scope="module")
def piece(make_workshop: MakeWorkshop, media: Media) -> Piece:
    workshop = make_workshop("animated")
    package = workshop.place(animated_package())
    exported = workshop.export(package)
    fal_ledger = workshop.deliver(exported.plan)
    film = package.parent / "film"
    takes: dict[str, Path] = {}
    take_args: list[str | Path] = []
    for shot in ANIMATED:
        scene = workshop.save(SCENE, f"{shot}.scene.json")
        take = media.make(scene.with_name(f"{shot}.mp4"), SHOT_S, sound=False)
        # Separate render tests exercise Chrome. This fixture exercises the ledger and conform.
        take.with_suffix(".mp4.receipt.json").write_text(json.dumps({
            "receipt_version": 1,
            "source_sha256": sha256_of(scene),
            "assets": {},
            "take_sha256": sha256_of(take),
            "frames": 24 * SHOT_S,
            "fps": "24",
        }))  # fmt: skip
        takes[shot] = take
        take_args += ["--take", shot, scene, take]
    animkit_ledger = scene.with_name("animkit-ledger.json")
    workshop.suite.animkit(
        "takes", "export", *take_args, "--ledger-id", "harbour-anim",
        "--out", animkit_ledger, "--film", film,
    ).succeeded()  # fmt: skip
    bound = workshop.suite.dvr_manifest(
        "bind", "--skeleton", exported.skeleton, "--ledger", fal_ledger,
        "--ledger", animkit_ledger, "--out", scene.with_name("bound.json"),
    ).succeeded()  # fmt: skip
    return Piece(workshop, exported, takes, film, Bound(scene.with_name("bound.json"), bound))


def clips(manifest: Path) -> dict[str, Json]:
    return {shot["shot_id"]: shot for shot in load(manifest)["shots"]}


class TestThePlan:
    def test_fal_is_asked_only_for_the_shots_it_makes(self, piece: Piece) -> None:
        requests = load(piece.exported.plan)["requests"]
        videos = [r["links"]["shot_id"] for r in requests if r["kind"] == "video"]

        assert videos == list(ON_FAL)

    def test_animated_shots_add_no_error_to_the_check(self, piece: Piece) -> None:
        def errors(package: Path) -> list[str]:
            report = piece.workshop.check(package)
            return [f["message"] for f in report["findings"] if f["severity"] == "error"]

        assert errors(piece.exported.package) == errors(EXAMPLES / "harbour-morning.json")


class TestTheCut:
    def test_bind_takes_each_animated_take_from_animkit(self, piece: Piece) -> None:
        bound = clips(piece.bound.manifest)

        for shot, take in piece.takes.items():
            assert (bound[shot]["generation"]["provider"], bound[shot]["sha256"]) == (
                "animation",
                sha256_of(take),
            )

    def test_every_shot_is_bound(self, piece: Piece) -> None:
        assert {shot: each["status"] for shot, each in clips(piece.bound.manifest).items()} == {
            shot: "ok" for shot in ("s01", "s02", "s03", "s04")
        }

    def test_the_review_page_shows_the_animated_takes(self, piece: Piece) -> None:
        data = (piece.film / "review" / "data" / "animation.js").read_text(encoding="utf-8")
        section = json.loads(data.split("window.REVIEW_DATA.animation = ", 1)[1].rstrip(";\n"))

        assert [a["step"] for a in section["attempts"]] == list(ANIMATED)

    def test_ffkit_renders_the_mixed_cut(self, piece: Piece, tmp_path: Path) -> None:
        run = piece.workshop.suite.ffkit(
            "render", piece.bound.manifest, "--out", tmp_path, "--master", "none"
        )

        assert run.status == 0, run.report
        [review] = tmp_path.glob("*.mp4")
        probed = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type",
             "-of", "json", str(review)],
            capture_output=True, text=True, check=True, timeout=60,
        )  # fmt: skip
        found = json.loads(probed.stdout)
        assert float(found["format"]["duration"]) == pytest.approx(4 * SHOT_S, abs=0.1)
        assert "video" in [stream["codec_type"] for stream in found["streams"]]
