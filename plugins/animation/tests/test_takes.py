"""Rendered takes as a generation-ledger export: the contract, the scene checks, the command."""

from __future__ import annotations

import io
import json
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
from anim_rig import requires_tools
from animkit import app
from animkit.errors import AnimError
from animkit.review_page_io import ReviewFolder
from animkit.scene import SceneReader
from animkit.stage_model import StageReader
from animkit.take_receipt import SourceFingerprint, TakeReceipt, receipt_path, sha256
from animkit.takes import CONTRACT_VERSION, TakeRecord, TakesExporter, ffprobe
from animkit.takes_page import TakesPage
from jsonschema import Draft202012Validator
from stage_builders import save_stage, stage_folder

CONTRACTS = Path(__file__).resolve().parents[3] / "contracts"
SCHEMA = CONTRACTS / "generation-ledger" / "schema.json"
PAGE_SCHEMA = CONTRACTS / "review-page" / "schema.json"
NOON = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)


@pytest.fixture
def shot(pendulum: dict[str, Any], tmp_path: Path) -> TakeRecord:
    """A scene of the pendulum and a stand-in file for its take."""
    scene = tmp_path / "s1.scene.json"
    scene.write_text(json.dumps(pendulum))
    take = tmp_path / "s1.mp4"
    take.write_bytes(b"take")
    scene_file = SceneReader().read(scene)
    source = SourceFingerprint.capture(scene, scene.read_bytes(), scene_file)
    TakeReceipt(source, sha256(take), 24, "24").write(take)
    return TakeRecord("s1", scene, take)


def matching(scene: Path) -> dict[str, object]:
    """The probe of a take that fits its scene."""
    read = SceneReader().read(scene)
    return {
        "duration_s": read.duration_s, "frames": round(read.duration_s * read.fps),
        "width": read.size[0], "height": read.size[1], "fps": float(read.fps),
        "has_audio": False, "video_codec": "h264",
    }  # fmt: skip


def matching_shape(size: tuple[int, int], fps: int | Fraction, frames: int) -> dict[str, object]:
    return {
        "frames": frames, "width": size[0], "height": size[1], "fps": float(fps),
        "has_audio": False, "video_codec": "h264",
    }  # fmt: skip


def listed(document: dict[str, object], field: str) -> list[dict[str, Any]]:
    found = document[field]
    assert isinstance(found, list)
    return found


def entries(document: dict[str, object]) -> list[dict[str, Any]]:
    return listed(document, "entries")


def exporter(probe: dict[str, object]) -> TakesExporter:
    return TakesExporter(probe=lambda _: dict(probe), now=lambda: NOON)


class TestDocument:
    def test_a_legacy_take_can_be_used_in_an_edit_but_not_attested_by_the_ledger(
        self, shot: TakeRecord
    ) -> None:
        receipt_path(shot.take).unlink()
        with pytest.raises(AnimError, match="no render receipt"):
            exporter(matching(shot.scene)).document([shot], "anim-1")

    def test_the_export_fits_the_ledger_contract(self, shot: TakeRecord) -> None:
        document = exporter(matching(shot.scene)).document([shot], "anim-1")
        schema = json.loads(SCHEMA.read_text())
        assert list(Draft202012Validator(schema).iter_errors(document)) == []
        assert schema["properties"]["contract_version"]["const"] == CONTRACT_VERSION

    def test_a_take_is_a_free_verified_call_of_the_animation_plugin(self, shot: TakeRecord) -> None:
        entry = entries(exporter(matching(shot.scene)).document([shot], "anim-1"))[0]
        assert (entry["provider"], entry["state"], entry["usd_charged"]) == (
            "animation",
            "verified",
            0,
        )
        assert entry["links"] == {"shot_id": "s1"}
        assert entry["files"][0]["path"] == str(shot.take.resolve())

    def test_a_shot_named_again_is_its_next_attempt(self, shot: TakeRecord) -> None:
        again = TakeRecord("s1", shot.scene, shot.take)
        other = TakeRecord("s2", shot.scene, shot.take)
        made = entries(exporter(matching(shot.scene)).document([shot, other, again], "a"))
        assert [(e["links"]["shot_id"], e["attempt"]) for e in made] == [
            ("s1", 1), ("s2", 1), ("s1", 2)
        ]  # fmt: skip

    def test_a_take_that_does_not_fit_its_scene_is_refused(self, shot: TakeRecord) -> None:
        short = {**matching(shot.scene), "frames": 3}
        with pytest.raises(
            AnimError, match=r"shot s1: .* 3 frames, but its scene .* render the scene again"
        ):
            exporter(short).document([shot], "anim-1")

    def test_a_stage_take_is_checked_against_its_stage(self, tmp_path: Path) -> None:
        stage = save_stage(tmp_path, stage_folder(tmp_path))
        take = tmp_path / "stage.mp4"
        take.write_bytes(b"take")
        source = SourceFingerprint.capture(stage, stage.read_bytes(), StageReader().read(stage))
        TakeReceipt(source, sha256(take), 24, "24").write(take)
        fits = {**matching_shape((320, 568), 24, 24), "duration_s": 1.0}
        record = TakeRecord("s3d", stage, take)

        assert entries(exporter(fits).document([record], "anim-1"))[0]["links"] == {
            "shot_id": "s3d"
        }
        with pytest.raises(AnimError, match=r"shot s3d: .* 12 frames, but its scene"):
            exporter({**fits, "frames": 12}).document([record], "anim-1")

    def test_a_missing_take_is_refused(self, shot: TakeRecord) -> None:
        shot.take.unlink()
        with pytest.raises(AnimError, match=r"the take .* is not a file"):
            exporter(matching(shot.scene)).document([shot], "anim-1")

    def test_editing_a_scene_even_at_the_same_shape_makes_the_take_stale(
        self, shot: TakeRecord
    ) -> None:
        scene = json.loads(shot.scene.read_text())
        scene["background"] = "#225588"
        shot.scene.write_text(json.dumps(scene))
        with pytest.raises(AnimError, match=r"source changed:.*s1\.scene\.json"):
            exporter(matching(shot.scene)).document([shot], "anim-1")


class TestReviewSection:
    def test_each_take_is_an_attempt_of_its_shot_and_the_newest_is_chosen(
        self, shot: TakeRecord, tmp_path: Path
    ) -> None:
        again = TakeRecord("s1", shot.scene, tmp_path / "s1-v2.mp4")
        folder = ReviewFolder.of_film(tmp_path)
        section = TakesPage(folder, "animkit 0.0.0").section([shot, again], "2026-11-18T12:00:00Z")

        schema = json.loads(PAGE_SCHEMA.read_text())
        assert list(Draft202012Validator(schema).iter_errors(section)) == []
        assert [
            (a["step"], a["n"], a["chosen"], a["file"]) for a in listed(section, "attempts")
        ] == [
            ("s1", 1, False, "../s1.mp4"),
            ("s1", 2, True, "../s1-v2.mp4"),
        ]

    def test_no_take_is_no_section(self, tmp_path: Path) -> None:
        with pytest.raises(AnimError, match="at least one take"):
            TakesPage(ReviewFolder.of_film(tmp_path), "animkit 0.0.0").section([], "x")


class TestCommand:
    def test_the_export_is_written_once_and_never_over(
        self, shot: TakeRecord, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        out = tmp_path / "ledger.json"
        argv = ["takes", "export", "--take", "s1", str(shot.scene), str(shot.take),
                "--ledger-id", "anim-1", "--out", str(out)]  # fmt: skip
        monkeypatch.setattr(app, "TakesExporter", lambda: exporter(matching(shot.scene)))
        printed = io.StringIO()
        assert app.main(argv, printed, io.StringIO()) == app.EXIT_OK
        assert json.loads(out.read_text())["ledger_id"] == "anim-1"
        err = io.StringIO()
        assert app.main(argv, io.StringIO(), err) == app.EXIT_FAILED
        assert "never overwrites" in err.getvalue()

    def test_a_film_gets_the_animation_section_of_its_review_page(
        self, shot: TakeRecord, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        film = tmp_path / "film"
        argv = ["takes", "export", "--take", "s1", str(shot.scene), str(shot.take),
                "--ledger-id", "anim-1", "--out", str(tmp_path / "l.json"),
                "--film", str(film)]  # fmt: skip
        monkeypatch.setattr(app, "TakesExporter", lambda: exporter(matching(shot.scene)))
        assert app.main(argv, io.StringIO(), io.StringIO()) == app.EXIT_OK
        data = (film / "review" / "data" / "animation.js").read_text()
        assert '"step": "s1"' in data
        assert (film / "review" / "index.html").is_file()


@requires_tools
@pytest.mark.parametrize(
    ("fps", "duration", "frames"),
    [(24, 0.10417, 2), (30, 0.15, 4), ("24000/1001", 0.17, 4)],
)
def test_a_real_take_is_probed_and_fits(
    pendulum: dict[str, Any], tmp_path: Path, fps: int | str, duration: float, frames: int
) -> None:
    scene_path = tmp_path / "s1.scene.json"
    scene_path.write_text(
        json.dumps({**pendulum, "fps": fps, "duration_s": duration, "tracks": []})
    )
    take = tmp_path / "s1.mp4"
    err = io.StringIO()
    assert app.main(["render", str(scene_path), "--out", str(take)], io.StringIO(), err) == 0, (
        err.getvalue()
    )
    probe = ffprobe(take)
    assert {name: value for name, value in probe.items() if name != "duration_s"} == matching_shape(
        (320, 180), Fraction(fps), frames
    )
    document = TakesExporter().document([TakeRecord("s1", scene_path, take)], "live")
    assert entries(document)[0]["files"][0]["probe"] == probe
    receipt = json.loads(take.with_suffix(".mp4.receipt.json").read_text())
    assert receipt["frames"] == frames
    assert receipt["fps"] == str(Fraction(fps))
    assert receipt["take_sha256"] == entries(document)[0]["files"][0]["sha256"]
