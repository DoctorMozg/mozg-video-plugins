from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from builders import document, make_clip, shot
from ffkit.cli import main


def call(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    return main(list(argv), out, err), out.getvalue(), err.getvalue()


class TestCommandLine:
    def test_a_missing_manifest_is_reported_without_a_traceback(self, tmp_path: Path) -> None:
        status, _, err = call("plan", str(tmp_path / "nope.json"))
        assert status == 1
        assert "manifest not found" in err

    def test_a_missing_media_file_names_the_shot(self, tmp_path: Path) -> None:
        path = tmp_path / "m.json"
        path.write_text(json.dumps(document([shot("s7", 1)])), encoding="utf-8")
        status, out, err = call("plan", str(path))
        assert (status, out) == (1, "")
        assert "shot s7" in err
        assert "/media/s7.mp4" in err

    def test_a_command_is_required(self) -> None:
        assert call()[0] == 2

    def test_render_needs_an_output_folder(self, tmp_path: Path) -> None:
        assert call("render", str(tmp_path / "m.json"))[0] == 2


class TestEffectsCommand:
    def test_the_list_names_every_catalogue_entry_once(self) -> None:
        status, out, _ = call("effects", "list")
        ids = [line.split()[0] for line in out.splitlines()]
        assert status == 0
        assert {"dissolve", "whip-left", "shake", "speed-ramp", "whoosh"} <= set(ids)
        assert len(ids) == len(set(ids))

    def test_an_effects_file_with_an_unknown_effect_names_it(self, tmp_path: Path) -> None:
        manifest = tmp_path / "m.json"
        manifest.write_text(json.dumps(document([shot("s1", 1)])), encoding="utf-8")
        effects = tmp_path / "e.json"
        effects.write_text(json.dumps({"s1": "sparkle"}), encoding="utf-8")
        status, _, err = call("plan", str(manifest), "--effects", str(effects))
        assert status == 1
        assert "unknown effect 'sparkle'" in err


def text_cue(cue_id: str, kind: str, shot_id: str = "s1") -> dict[str, object]:
    return {
        "cue_id": cue_id,
        "kind": kind,
        "text": "Night shift",
        "shot_id": shot_id,
        "start_s": 0,
        "end_s": 1,
        "timing_source": "shot",
    }


class TestTextCues:
    @pytest.fixture
    def manifest(self, tmp_path: Path) -> Path:
        clip = make_clip(tmp_path / "s1.mp4", frames=24, tone=None)
        cues = [text_cue("c1", "on_screen_text"), text_cue("c2", "title")]
        body = document([shot("s1", 1, file=str(clip))]) | {"cues": cues}
        path = tmp_path / "m.json"
        path.write_text(json.dumps(body), encoding="utf-8")
        return path

    def test_cues_over_a_picture_are_said_to_be_left_undrawn(self, manifest: Path) -> None:
        status, _, err = call("plan", str(manifest))

        assert status == 0
        assert "note: 2 text cue(s) of the manifest are not drawn" in err

    def test_plan_says_how_many_caption_cues_the_render_burns_in(self, manifest: Path) -> None:
        body = json.loads(manifest.read_text(encoding="utf-8"))
        body["cues"].append(text_cue("c3", "caption") | {"timing_source": "alignment"})
        manifest.write_text(json.dumps(body), encoding="utf-8")

        status, _, err = call("plan", str(manifest))

        assert status == 0
        assert "captions: the render burns in 1 caption cue(s) of the manifest" in err

    def test_plan_counts_the_caption_places_and_refuses_a_cue_the_manifest_lacks(
        self, manifest: Path, tmp_path: Path
    ) -> None:
        body = json.loads(manifest.read_text(encoding="utf-8"))
        body["cues"].append(text_cue("c3", "caption") | {"timing_source": "alignment"})
        manifest.write_text(json.dumps(body), encoding="utf-8")
        places = tmp_path / "places.json"
        places.write_text(json.dumps({"cues": {"c3": {"position": "top"}}}), encoding="utf-8")
        wrong = tmp_path / "wrong.json"
        wrong.write_text(json.dumps({"cues": {"c9": {"position": "top"}}}), encoding="utf-8")

        status, _, err = call("plan", str(manifest), "--caption-places", str(places))
        refused, _, why = call("plan", str(manifest), "--caption-places", str(wrong))

        assert status == 0
        assert f"caption cue(s) of the manifest, 1 place(s) from {places}" in err
        assert refused != 0
        assert "the manifest has no cue c9" in why

    def test_plan_warns_of_a_logo_too_narrow_to_read(self, manifest: Path) -> None:
        body = json.loads(manifest.read_text(encoding="utf-8"))
        logo = {"file": "logo.svg", "sha256": "0" * 64, "position": "top_left", "size": 0.05}
        body["cues"].append(
            {"cue_id": "mark", "kind": "logo", "logo": logo, "start_s": 0, "end_s": 1}
        )
        manifest.write_text(json.dumps(body), encoding="utf-8")

        status, _, err = call("plan", str(manifest))

        assert status == 0
        assert "warn: logo mark is drawn " in err
        assert "where the letters of a wordmark blur" in err

    def test_a_graphics_file_is_checked_by_plan_and_silences_the_note(
        self, manifest: Path, tmp_path: Path
    ) -> None:
        clip = make_clip(tmp_path / "lower.mov", frames=24, tone=None)
        graphics = tmp_path / "graphics.json"
        graphics.write_text(json.dumps({"overlays": [{"file": str(clip), "start": 0}]}), "utf-8")

        status, _, err = call("plan", str(manifest), "--graphics", str(graphics))

        assert (status, "not drawn" in err) == (0, False)
        assert "graphics: 1 overlay(s)" in err

    def test_a_graphics_file_that_is_a_bare_list_is_refused_at_plan(
        self, manifest: Path, tmp_path: Path
    ) -> None:
        graphics = tmp_path / "graphics.json"
        graphics.write_text(json.dumps([{"file": "x.mov"}]), "utf-8")

        status, _, err = call("plan", str(manifest), "--graphics", str(graphics))

        assert status == 1
        assert 'must be an object with a non-empty "overlays" list' in err


class TestRenderProgress:
    def test_each_pass_of_a_render_says_so_on_stderr(self, tmp_path: Path) -> None:
        clip = make_clip(tmp_path / "s1.mp4", frames=24, tone=None)
        manifest = tmp_path / "m.json"
        manifest.write_text(json.dumps(document([shot("s1", 1, file=str(clip))])), "utf-8")

        status, out, err = call(
            "render", str(manifest), "--out", str(tmp_path / "o"), "--master", "none"
        )

        assert status == 0
        lines = err.splitlines()
        started = [line for line in lines if line.startswith(("render:", "verify:"))]
        assert [line.split(":")[0] for line in started] == ["render", "render", "verify", "verify"]
        assert started[0].endswith("...")
        assert "done in" in started[1]
        assert "done in" not in out
