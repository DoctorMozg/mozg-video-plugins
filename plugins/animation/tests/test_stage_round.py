"""The stage matching round from prepare through a resumed, recorded judgement."""

from __future__ import annotations

import io
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pytest
from animkit.app import main
from animkit.errors import AnimError
from animkit.stage_compare import StageComparer
from animkit.stage_model import Stage
from PIL import Image
from stage_builders import save_stage, stage_folder
from test_stage_judge import answer, code_of


@dataclass(frozen=True)
class Round:
    reference: Path
    candidate: Path
    incumbent: Path
    directory: Path

    def prepare(self) -> list[str]:
        return [
            "stage",
            "round",
            "prepare",
            str(self.reference),
            "--candidate",
            str(self.candidate),
            "--incumbent",
            str(self.incumbent),
            "--at",
            "0.25",
            "--out",
            str(self.directory),
        ]

    def document(self) -> dict[str, Any]:
        return cast("dict[str, Any]", json.loads((self.directory / "round.json").read_text()))


@pytest.fixture
def matching(tmp_path: Path) -> Round:
    sources = []
    for name in ("candidate", "incumbent"):
        folder = tmp_path / name
        folder.mkdir()
        stage = stage_folder(folder)
        sources.append(save_stage(folder, stage))
    reference = tmp_path / "ref.png"
    Image.new("RGB", (36, 60), "#E0A35E").save(reference)
    return Round(reference, sources[0], sources[1], tmp_path / "round")


def cli(*args: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    status = main(args, out, err)
    return status, out.getvalue(), err.getvalue()


class TestRound:
    def test_compare_and_judge_share_the_reference_snapshot(
        self, matching: Round, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        original = StageComparer.scene_frame

        def draw(comparer: StageComparer, source: Path, at: float) -> Image.Image:
            if source.suffix != ".json":
                return original(comparer, source, at)
            if source == matching.candidate:
                Image.new("RGB", (36, 60), "red").save(matching.reference)
            return Image.new("RGB", (36, 60), "#309FAA")

        monkeypatch.setattr(StageComparer, "scene_frame", draw)
        status, _, error = cli(*matching.prepare())

        assert status == 0, error
        with Image.open(matching.directory / "reference.png") as saved:
            assert saved.getpixel((0, 0)) == (224, 163, 94)
        judge = json.loads((matching.directory / "judge" / "sheet.json").read_text())
        assert judge["reference"] == "reference.png"

    def test_resume_reuses_the_completed_still_and_a_tie_keeps_the_incumbent(
        self, matching: Round, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        original = StageComparer.scene_frame
        rendered: list[Path] = []

        def draw(comparer: StageComparer, source: Path, at: float) -> Image.Image:
            if source.suffix != ".json":
                return original(comparer, source, at)
            assert at == 0.25
            rendered.append(source)
            if rendered == [matching.candidate, matching.incumbent]:
                raise AnimError("drawing interrupted")
            return Image.new("RGB", (36, 60), "#309FAA")

        monkeypatch.setattr(StageComparer, "scene_frame", draw)
        status, _, error = cli(*matching.prepare())
        assert (status, "drawing interrupted" in error) == (1, True)
        assert (matching.directory / "candidate.png").is_file()
        assert matching.document()["at"] == 0.25

        status, output, error = cli("stage", "round", "resume", str(matching.directory))
        assert status == 0, error
        assert rendered == [matching.candidate, matching.incumbent, matching.incumbent]
        assert str(matching.directory / "judge" / "sheet.md") in output
        assert (matching.directory / "compare.png").is_file()
        assert matching.document()["comparison"]["ssim"]["mean"] < 1

        reply = matching.directory.parent / "answer.json"
        reply.write_text(json.dumps(answer(code_of(matching.directory / "judge"), {}, {})))
        status, _, error = cli(
            "stage", "round", "record", str(matching.directory), "--answer", str(reply)
        )
        assert status == 0, error
        assert matching.document()["verdict"]["winner"] == "tie"
        assert matching.document()["best"] == str(matching.incumbent)

        assert cli("stage", "round", "resume", str(matching.directory))[0] == 0
        assert rendered == [matching.candidate, matching.incumbent, matching.incumbent]

        status, _, error = cli(
            "stage", "round", "record", str(matching.directory), "--answer", str(reply)
        )
        assert status == 1
        assert "already holds a verdict" in error

    def test_resume_refuses_a_changed_asset(
        self, matching: Round, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def draw(_comparer: StageComparer, _source: Path, _at: float) -> Image.Image:
            raise AnimError("drawing interrupted")

        monkeypatch.setattr(StageComparer, "scene_frame", draw)
        status, _, error = cli(*matching.prepare())
        assert status == 1
        assert "drawing interrupted" in error
        asset = matching.candidate.parent / "puppet.png"
        Image.new("RGBA", (32, 64), "red").save(asset)

        status, _, error = cli("stage", "round", "resume", str(matching.directory))

        assert status == 1
        assert "render asset changed: puppet.png" in error

    def test_prepare_refuses_an_existing_folder_without_touching_it(self, matching: Round) -> None:
        matching.directory.mkdir()
        marker = matching.directory / "existing"
        marker.write_text("keep")

        status, _, error = cli(*matching.prepare())

        assert status == 1
        assert "exists" in error
        assert list(matching.directory.iterdir()) == [marker]
        assert marker.read_text() == "keep"


class TestOrientations:
    def test_the_contact_sheet_uses_all_four_yaws_and_keeps_the_source(
        self, matching: Round, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        chosen: list[tuple[float, float, float]] = []

        def draw(_comparer: StageComparer, stage: Stage, at: float) -> Image.Image:
            assert at == 0.25
            prop = next(item for item in stage.objects if item.id == "house")
            chosen.append(prop.rotate)
            return Image.new("RGB", (36, 60), (32, 32 * len(chosen), 0))

        monkeypatch.setattr(StageComparer, "draw_stage", draw, raising=False)
        out = matching.directory.parent / "orientations.png"
        before = matching.candidate.read_bytes()
        args = ["stage", "orientations", str(matching.candidate), "house",
                "--at", "0.25", "--out", str(out)]  # fmt: skip
        status, _, error = cli(*args)
        assert status == 0, error
        assert chosen == [(0, 0, 0), (0, 90, 0), (0, 180, 0), (0, 270, 0)]
        assert matching.candidate.read_bytes() == before
        with Image.open(out) as picture:
            assert [picture.getpixel((20 + index * 46, 45)) for index in range(4)] == [
                (32, 32, 0),
                (32, 64, 0),
                (32, 96, 0),
                (32, 128, 0),
            ]
        finished = out.read_bytes()
        assert cli(*args)[0] == 1
        assert out.read_bytes() == finished
        assert len(chosen) == 4
