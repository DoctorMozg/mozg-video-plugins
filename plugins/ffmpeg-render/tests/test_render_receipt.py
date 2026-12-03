from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import pytest
from builders import document, make_clip, requires_ffmpeg, shot
from ffkit.compose import GraphicOverlay, GraphicsComposer, PreparedGraphic
from ffkit.errors import FfkitError
from ffkit.receipt import RenderInputs, RenderReceipt
from ffkit.verify import Finding, Level
from test_cli import call, text_cue


def test_the_receipt_replays_options_and_checks_the_original_inputs(tmp_path: Path) -> None:
    manifest = tmp_path / "film.json"
    graphics = tmp_path / "graphics.json"
    take = tmp_path / "take.mp4"
    for path in (manifest, graphics, take):
        path.write_bytes(path.name.encode())
    args = argparse.Namespace(
        manifest=manifest, graphics=graphics, texture="film-print", cut_fade_ms=12.0
    )
    known = {take: hashlib.sha256(take.read_bytes()).hexdigest()}
    inputs = RenderInputs.capture(args, [take], known)
    review = tmp_path / "film_review.mp4"
    receipt_path = tmp_path / "film.receipt.json"
    findings = {review: [Finding(Level.WARN, "example", "details")]}
    RenderReceipt(inputs, ((1.0, 2.0),), findings).write(receipt_path)

    saved = json.loads(receipt_path.read_text())
    assert saved["artifacts"][str(review)]["findings"][0]["code"] == "example"
    replay = RenderReceipt.read(receipt_path)
    verification = argparse.Namespace(manifest=manifest, file=review)
    replay.restore(verification)
    assert replay.inputs.check()[take] == known[take]
    assert (verification.graphics, verification.texture, verification.cut_fade_ms) == (
        graphics,
        "film-print",
        12.0,
    )
    assert replay.cards == ((1.0, 2.0),)

    graphics.write_text("changed")
    with pytest.raises(FfkitError, match=r"changed_input: .*graphics\.json"):
        replay.inputs.check()


def test_a_receipt_from_a_different_render_is_refused(tmp_path: Path) -> None:
    manifest = tmp_path / "film.json"
    manifest.touch()
    args = argparse.Namespace(manifest=manifest)
    inputs = RenderInputs.capture(args, [], {})
    path = tmp_path / "result.receipt.json"
    RenderReceipt(inputs, (), {tmp_path / "expected.mp4": []}).write(path)
    receipt = RenderReceipt.read(path)
    with pytest.raises(FfkitError, match=r"unexpected\.mp4"):
        receipt.restore(argparse.Namespace(manifest=manifest, file=tmp_path / "unexpected.mp4"))


@requires_ffmpeg
def test_render_and_receipt_verify_report_the_same_findings(tmp_path: Path) -> None:
    take = make_clip(tmp_path / "take.mp4", frames=24, tone=None)
    layer = make_clip(tmp_path / "layer.mp4", frames=8, tone=None)
    graphics = tmp_path / "overlays.json"
    graphics.write_text(json.dumps({"overlays": [{"file": layer.name, "start": 0.25}]}))
    cue = text_cue("line", "caption") | {"timing_source": "alignment"}
    manifest = tmp_path / "film.json"
    manifest.write_text(json.dumps(document([shot("s1", 1, file=str(take))]) | {"cues": [cue]}))
    output = tmp_path / "render"

    status, _, err = call(
        "render",
        str(manifest),
        "--out",
        str(output),
        "--master",
        "none",
        "--graphics",
        str(graphics),
    )
    assert status == 0, err
    receipt = output / "film.receipt.json"
    review = output / "film_review.mp4"
    result = json.loads(receipt.read_text())["artifacts"][str(review)]
    assert "caption_faces" in result["coverage"]

    verify = ("verify", str(manifest), str(review), "--receipt", str(receipt), "--json")
    status, out, err = call(*verify)
    assert status == 0, err
    assert json.loads(out)["findings"] == result["findings"]

    graphics.write_text("{}")
    status, _, err = call(*verify)
    assert status == 1
    assert "changed_input" in err
    assert "overlays.json" in err


@requires_ffmpeg
def test_an_edit_during_preparation_cannot_be_attested_by_the_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    take = make_clip(tmp_path / "take.mp4", frames=24, tone=None)
    graphics = tmp_path / "overlays.json"
    graphics.write_text(json.dumps({"overlays": [{"file": take.name, "start": 0}]}))
    manifest = tmp_path / "film.json"
    manifest.write_text(json.dumps(document([shot("s1", 1, file=str(take))])))
    output = tmp_path / "render"

    def edit_side_file(
        self: GraphicsComposer, entries: tuple[PreparedGraphic, ...]
    ) -> tuple[GraphicOverlay, ...]:
        graphics.write_text(json.dumps({"overlays": [{"file": take.name, "start": 0.5}]}))
        return tuple(entry.overlay for entry in entries)

    monkeypatch.setattr(GraphicsComposer, "render_overlays", edit_side_file)
    status, _, err = call(
        "render", str(manifest), "--out", str(output), "--graphics", str(graphics)
    )

    assert status == 1
    assert "changed_input" in err
    assert "overlays.json" in err
    assert not output.exists()
