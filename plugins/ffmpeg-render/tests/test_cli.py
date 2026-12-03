from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import pytest
from builders import document, make_clip, shot, stem
from ffkit.cli import main
from ffkit.mediarun import ToolOutput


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


class TestBoundMediaIntegrity:
    def test_a_shared_path_is_hashed_once_and_hashless_media_is_reported(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        take = make_clip(tmp_path / "take.mp4", frames=24, tone=None)
        other = make_clip(tmp_path / "other.mp4", frames=24, tone=None)
        digest = hashlib.sha256(take.read_bytes()).hexdigest()
        manifest = tmp_path / "film.json"
        manifest.write_text(json.dumps(document([
            shot("a", 1, file=str(take), sha256=digest),
            shot("b", 2, file=str(take), sha256=digest),
            shot("c", 3, file=str(other)),
        ])), encoding="utf-8")  # fmt: skip
        counted = 0
        original = hashlib.file_digest

        def count(source: io.BufferedReader, algorithm: str) -> object:
            nonlocal counted
            counted += 1
            return original(source, algorithm)

        monkeypatch.setattr(hashlib, "file_digest", count)

        status, _, err = call("plan", str(manifest))

        assert status == 0
        assert counted == 1
        assert "integrity: 1 checked, 1 unchecked" in err

    @pytest.mark.parametrize("media", ["shot", "stem"])
    def test_replaced_bound_media_stops_before_encoding(self, tmp_path: Path, media: str) -> None:
        clip = tmp_path / "s1.mp4"
        take = make_clip(clip, frames=24, tone=300)
        replacement = make_clip(tmp_path / "new.mp4", frames=24, tone=450)
        digest = hashlib.sha256(take.read_bytes()).hexdigest()
        picture = shot("s1", 1, file=str(clip))
        voice = []
        if media == "shot":
            picture["sha256"] = digest
        else:
            voice = [stem("v1", kind="voice", file=str(clip), sha256=digest)]
        manifest = tmp_path / "film.json"
        manifest.write_text(json.dumps(document([picture], voice)), encoding="utf-8")
        replacement.replace(clip)
        output = tmp_path / "render"

        for command in (("plan",), ("render", "--out", str(output))):
            status, _, err = call(command[0], str(manifest), *command[1:])
            assert status == 1
            assert "hash_mismatch" in err
            assert ("shot s1" if media == "shot" else "stem v1") in err
            assert "rebind" in err
        assert not output.exists()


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
        logo_file = manifest.parent / "logo.svg"
        logo_file.write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")
        digest = hashlib.sha256(logo_file.read_bytes()).hexdigest()
        logo = {"file": "logo.svg", "sha256": digest, "position": "top_left", "size": 0.05}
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
        assert "encode: frame 24/24" in err


class TestPreflight:
    @pytest.fixture
    def film(self, tmp_path: Path) -> Path:
        clip = make_clip(tmp_path / "take.mp4", frames=24, tone=None)
        manifest = tmp_path / "film.json"
        manifest.write_text(json.dumps(document([shot("a", 1, file=str(clip))])), encoding="utf-8")
        return manifest

    def refusals(self, film: Path, *options: str) -> str:
        output = film.parent / "render"
        planned, graph, plan_err = call("plan", str(film), *options)
        rendered, media, render_err = call("render", str(film), "--out", str(output), *options)
        assert (planned, graph, rendered, media) == (1, "", 1, "")
        assert plan_err == render_err
        assert "next:" in plan_err
        assert not output.exists()
        return plan_err

    @pytest.mark.parametrize(
        ("entry", "message"),
        [
            ({"file": "missing.mov", "start": 0}, "file is not there"),
            ({"file": "take.mp4", "shot": "z"}, "has no shot 'z'"),
            ({"file": "take.mp4", "start": 1}, "outside the film"),
            ({"file": "take.mp4", "start": 0.5, "duration": 1}, "ends past the film"),
            ({"file": "take.mp4", "start": 0, "x": 1.5}, ".x must be a whole number"),
            ({"file": "take.mp4", "start": float("nan")}, ".start must be a number"),
            ({"page": "missing.html", "start": 0}, "page is not there"),
            ({"page": "template:missing", "start": 0}, "no template 'missing'"),
        ],
    )
    def test_both_commands_reject_bad_overlays_before_writing(
        self, film: Path, entry: dict[str, object], message: str
    ) -> None:
        graphics = film.parent / "bad.json"
        graphics.write_text(json.dumps({"overlays": [entry]}), encoding="utf-8")

        error = self.refusals(film, "--graphics", str(graphics))

        assert "graphics_input" in error
        assert message in error

    def test_missing_filter_is_named_before_render(
        self, film: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        graphics = film.parent / "graphics.json"
        graphics.write_text(
            json.dumps({"overlays": [{"file": "take.mp4", "start": 0}]}), encoding="utf-8"
        )

        def run(argv: list[str], timeout: float) -> ToolOutput:
            assert argv[-1] == "-filters"
            return ToolOutput(b" ... scale V->V dummy\n", b"")

        monkeypatch.setattr("ffkit.cli.run_tool", run)
        error = self.refusals(film, "--graphics", str(graphics))

        assert "ffmpeg_filters" in error
        assert "overlay" in error

    def test_an_explicit_voice_without_sound_is_refused(self, film: Path) -> None:
        body = json.loads(film.read_text(encoding="utf-8"))
        body["stems"] = [stem("v", kind="voice", file="take.mp4")]
        film.write_text(json.dumps(body), encoding="utf-8")

        error = self.refusals(film)

        assert "voice_unusable" in error
        assert "voice stem v" in error

    def test_an_explicit_voice_entirely_outside_the_edit_is_refused(self, film: Path) -> None:
        voice = make_clip(film.parent / "voice.mp4", frames=24, tone=300)
        body = json.loads(film.read_text(encoding="utf-8"))
        body["stems"] = [stem("v", kind="voice", file=str(voice), offset_s=10)]
        film.write_text(json.dumps(body), encoding="utf-8")

        error = self.refusals(film)

        assert "voice_unusable" in error
        assert "voice stem v has no playable span" in error

    def test_voice_falls_back_to_a_stem_when_its_lip_sync_take_is_missing(self, film: Path) -> None:
        voice = make_clip(film.parent / "voice.mp4", frames=24, tone=300)
        body = json.loads(film.read_text(encoding="utf-8"))
        body["shots"][0].update({"status": "missing", "file": None})
        owner = body["shots"][0]["shot_id"]
        body["stems"] = [stem("v", kind="voice", file=str(voice), shot_id=owner, lip_sync=True)]
        film.write_text(json.dumps(body), encoding="utf-8")

        status, graph, err = call("plan", str(film))

        assert status == 0, err
        assert "1 sound part(s)" in err
        assert "[0:a:0]" in graph

    def test_a_page_is_checked_without_launching_chrome_or_writing_files(
        self, film: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        page = film.parent / "card.html"
        page.write_text("<p>Card</p>", encoding="utf-8")
        graphics = film.parent / "graphics.json"
        graphics.write_text(
            json.dumps({"overlays": [{"page": page.name, "start": 0}]}), encoding="utf-8"
        )

        def launch(*args: object, **kwargs: object) -> None:
            pytest.fail("plan must not start a browser")

        monkeypatch.setattr("ffkit.cli.find_chrome", lambda: "/test/chrome")
        monkeypatch.setattr("ffkit.graphics.ChromeSession.__enter__", launch)
        before = list(film.parent.iterdir())
        status, graph, err = call(
            "plan", str(film), "--graphics", str(graphics), "--preflight-json"
        )

        assert status == 0
        assert "setpts=" in graph
        [record] = [line for line in err.splitlines() if line.startswith("preflight-json: ")]
        assert json.loads(record.removeprefix("preflight-json: ")) == {"ok": True, "findings": []}
        assert list(film.parent.iterdir()) == before

    def test_json_preflight_failure_has_a_stable_code_and_action(self, film: Path) -> None:
        error = self.refusals(film, "--graphics", str(film.parent / "no.json"), "--preflight-json")

        [record] = [line for line in error.splitlines() if line.startswith("preflight-json: ")]
        report = json.loads(record.removeprefix("preflight-json: "))
        assert not report["ok"]
        [finding] = report["findings"]
        assert finding["code"] == "graphics_input"
        assert finding["next"]
