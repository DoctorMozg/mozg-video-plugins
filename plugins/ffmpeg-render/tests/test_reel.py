"""The reel edit: its format, its plan and graph, and a render end to end on synthetic clips."""

from __future__ import annotations

import copy
import io
import json
import os
import re
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from builders import FakeProber, facts, make_clip, make_wav, requires_ffmpeg
from ffkit.cli import main
from ffkit.errors import ManifestError, PlanError, RenderError
from ffkit.fonts import FONTS_DIR
from ffkit.graph import compile_plan
from ffkit.plan import Captions, Loudness, RenderPlan
from ffkit.reel import ReelPlanner, is_reel_file, load_reel
from ffkit.render import Renderer, choose_outputs
from ffkit.verify import Level, check_reel_captions

EDIT: dict[str, Any] = {
    "schema": "ffkit-reel/1",
    "size": [64, 36],
    "fps": 24,
    "sources": {"phone": "clips/phone.mov"},
    "shots": [
        {"id": "talk", "source": "phone", "in_s": 1.0, "out_s": 2.0, "voice": True},
        {"id": "punch", "source": "phone", "in_s": 3.0, "frames": 24, "zoom": 1.12},
        {
            "id": "item",
            "source": "phone",
            "in_s": 5.0,
            "frames": 24,
            "voice": False,
            "zoom": 1.5,
            "centre": [0.4, 0.5],
            "effect": "dissolve",
        },
    ],
    "beds": [
        {"file": "bed.wav", "in_s": 0.5, "from_s": 0, "to_s": 2, "gain_db": -22},
        {"file": "bed.wav", "in_s": 6, "from_s": 2, "to_s": 3, "gain_db": -4},
    ],
    "captions": {"file": "subs.ass", "fonts_dir": "fonts"},
    "voice_chain": "phone",
    "fade_out_s": 0.5,
}


def write(folder: Path, **changes: object) -> Path:
    document = copy.deepcopy(EDIT) | changes
    path = folder / "reel.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def shot_change(index: int, **fields: object) -> dict[str, Any]:
    shots = copy.deepcopy(EDIT["shots"])
    shots[index].update(fields)
    return {"shots": shots}


class TestFormat:
    def test_defaults_and_paths_relative_to_the_edit_file(self, tmp_path: Path) -> None:
        minimal = {
            "schema": "ffkit-reel/1",
            "size": [64, 36],
            "fps": 24,
            "sources": {"a": "a.mov"},
            "shots": [{"id": "s", "source": "a", "in_s": 0, "frames": 12}],
        }
        path = tmp_path / "edit.json"
        path.write_text(json.dumps(minimal), encoding="utf-8")
        edit = load_reel(path)
        (shot,) = edit.shots
        assert (shot.zoom, shot.voice, shot.centre) == (1.0, True, (0.5, 0.33))
        assert (edit.voice_chain, edit.lufs, edit.true_peak) == ("none", -14.0, -1.5)
        assert edit.sources["a"] == tmp_path / "a.mov"
        assert edit.beds == ()
        assert edit.captions is None

    def test_a_reel_is_told_from_a_manifest_by_its_schema(self, tmp_path: Path) -> None:
        manifest = tmp_path / "m.json"
        manifest.write_text(json.dumps({"contract_version": "1.5.0"}), encoding="utf-8")
        assert is_reel_file(write(tmp_path))
        assert not is_reel_file(manifest)
        assert not is_reel_file(tmp_path / "missing.json")

    @pytest.mark.parametrize(
        ("changes", "fragments"),
        [
            ({"schema": "ffkit-reel/2"}, ["schema", "'ffkit-reel/2'"]),
            ({"size": [1080]}, ["size", "[1080]"]),
            ({"fps": 0}, ["root.fps", "more than 0"]),
            ({"colour": 1}, ["root", "unknown field(s) colour"]),
            ({"voice_chain": "studio"}, ["voice_chain", "'studio'", "phone"]),
            ({"fade_out_s": -1}, ["fade_out_s", "at least 0", "-1"]),
            ({"loudness": {"lufs": 3}}, ["loudness.lufs", "at most 0"]),
            (shot_change(1, zoom=0.5), ["shots[1].zoom", "at least 1", "0.5"]),
            (shot_change(1, source="tablet"), ["shots[1].source", "'tablet'", "phone"]),
            (shot_change(0, out_s=0.5), ["shots[0].out_s", "more than 1"]),
            (shot_change(1, out_s=4.0), ["shots[1]", "exactly one of out_s and frames"]),
            (shot_change(1, frames=2.5), ["shots[1].frames", "whole number", "2.5"]),
            (shot_change(1, centre=[2, 0.5]), ["shots[1].centre", "0..1"]),
            (shot_change(1, voice="yes"), ["shots[1].voice", "'yes'"]),
            (shot_change(1, id="talk"), ["shots[1].id", "repeats 'talk'"]),
            (shot_change(2, effect="sparkle"), ["shots[2].effect", "sparkle"]),
            (shot_change(0, effect="dissolve"), ["shots[0].effect", "first has none before"]),
            (shot_change(1, audio_lead_s=2.5), ["shots[1].audio_lead_s", "at most 2", "2.5"]),
            (shot_change(1, audio_tail_s=-0.1), ["shots[1].audio_tail_s", "at least 0"]),
            (shot_change(0, audio_lead_s=0.2), ["shots[0].audio_lead_s", "nothing before"]),
            (
                shot_change(2, voice=True, audio_tail_s=0.2),
                ["shots[2].audio_tail_s", "nothing after"],
            ),
            (shot_change(2, audio_lead_s=0.2), ["shots[2].audio_lead_s", "voice is off"]),
            (
                {"beds": [{"file": "b.wav", "from_s": 3, "to_s": 2}]},
                ["beds[0].to_s", "more than 3"],
            ),
            ({"captions": {"fonts_dir": "f"}}, ["captions.file", "is missing"]),
            ({"titles": {}}, ["titles", "must be a list"]),
            ({"titles": [{"text": "A", "end_s": 1}]}, ["titles[0].start_s", "is missing"]),
            (
                {"titles": [{"start_s": 2, "end_s": 1, "text": "A"}]},
                ["titles[0].end_s", "more than 2"],
            ),
            ({"titles": [{"start_s": 0, "end_s": 1, "text": "{x}"}]}, ["titles[0].text", "braces"]),
            (
                {"titles": [{"start_s": 0, "end_s": 1, "text": "A", "position": [0.5, 0.5]}]},
                ["titles[0]", "unknown field(s) position"],
            ),
            (
                {"labels": [{"start_s": 0, "end_s": 1, "text": "A", "style": "nope"}]},
                ["labels[0].style", "'nope'", "title_box"],
            ),
            (
                {"labels": [{"start_s": 0, "end_s": 1, "text": "A", "position": [0.5, 0.05]}]},
                ["labels[0].position", "top safe zone"],
            ),
            (
                {"labels": [{"start_s": 0, "end_s": 1, "text": "A", "tilt_deg": 80}]},
                ["labels[0].tilt_deg", "at most 45"],
            ),
        ],
    )
    def test_a_fault_is_named_by_file_field_and_value(
        self, tmp_path: Path, changes: dict[str, Any], fragments: list[str]
    ) -> None:
        path = write(tmp_path, **changes)
        with pytest.raises(ManifestError) as caught:
            load_reel(path)
        message = str(caught.value)
        assert str(path) in message
        for piece in fragments:
            assert piece in message


LABELS: dict[str, Any] = {
    "titles": [{"start_s": 0.0, "end_s": 1.5, "text": "Big day"}],
    "labels": [
        {
            "start_s": 0.5,
            "end_s": 2.0,
            "text": "first look",
            "position": [0.5, 0.25],
            "tilt_deg": -5,
        }
    ],
}


class TestTexts:
    def test_titles_and_labels_load_by_start_with_the_default_styles(self, tmp_path: Path) -> None:
        edit = load_reel(write(tmp_path, **LABELS))
        title, label = edit.texts
        assert (title.style, title.position, title.tilt_deg) == ("title_box", None, 0.0)
        assert (label.style, label.position, label.tilt_deg) == (
            "label_handwritten",
            (0.5, 0.25),
            -5.0,
        )

    def test_a_reel_without_either_has_no_texts(self, tmp_path: Path) -> None:
        assert load_reel(write(tmp_path)).texts == ()


class TestTextPlan:
    def test_the_events_come_from_the_reel_in_a_file_of_their_own(self, tmp_path: Path) -> None:
        plan = plan_reel(tmp_path, **LABELS)
        assert plan.titles is not None
        assert plan.titles.fonts_dir == FONTS_DIR
        text = plan.titles.file.read_text(encoding="utf-8")
        assert "Style: title_box,Montserrat ExtraBold" in text
        assert "Dialogue: 0,0:00:00.00,0:00:01.50,title_box,,0,0,0,,BIG DAY" in text
        assert r"{\pos(540,480)\frz-5}FIRST LOOK" in text

    def test_the_titles_are_burned_after_the_captions(self, tmp_path: Path) -> None:
        script = compile_plan(plan_reel(tmp_path, **LABELS)).script
        assert script.index("subs.ass") < script.index("_titles.ass")

    def test_titles_work_when_the_reel_has_no_captions(self, tmp_path: Path) -> None:
        plan = plan_reel(tmp_path, captions=None, **LABELS)
        assert plan.captions is None
        assert plan.titles is not None
        assert "ass=filename=" in compile_plan(plan).script

    def test_a_reel_without_texts_burns_no_titles(self, tmp_path: Path) -> None:
        assert plan_reel(tmp_path).titles is None

    def test_a_title_past_the_end_of_the_reel_is_refused(self, tmp_path: Path) -> None:
        late = [{"start_s": 1, "end_s": 9, "text": "Long"}]
        with pytest.raises(PlanError, match=re.escape("ends at 9 s but the reel ends at 3.00 s")):
            plan_reel(tmp_path, titles=late)

    def test_a_style_whose_font_is_not_shipped_is_refused(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        empty = tmp_path / "empty"
        empty.mkdir()
        monkeypatch.setattr("ffkit.reel.FONTS_DIR", empty)
        with pytest.raises(PlanError, match="titles: font 'Montserrat ExtraBold'"):
            plan_reel(tmp_path, **LABELS)


class TestJoint:
    def joint(self, tmp_path: Path, **second: object) -> Path:
        changes = shot_change(0, audio_tail_s=0.3)
        shots = changes["shots"]
        shots[1].update(second)
        return write(tmp_path, shots=shots)

    def test_a_tail_and_a_lead_at_one_joint_are_refused_naming_both_shots(
        self, tmp_path: Path
    ) -> None:
        with pytest.raises(ManifestError) as caught:
            load_reel(self.joint(tmp_path, audio_lead_s=0.2))
        message = str(caught.value)
        assert "shots[0].audio_tail_s" in message
        assert "shots[1].audio_lead_s" in message
        assert "'talk'" in message
        assert "'punch'" in message

    def test_a_tail_alone_or_a_lead_one_joint_further_is_accepted(self, tmp_path: Path) -> None:
        load_reel(self.joint(tmp_path))
        load_reel(self.joint(tmp_path, audio_tail_s=0.2))


class TestEdgeSound:
    def test_a_long_lead_is_kept_but_warned_about(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        edit = load_reel(write(tmp_path, **shot_change(1, audio_lead_s=0.75)))
        assert edit.shots[1].audio_lead_s == 0.75
        assert "audio_lead_s 0.75" in caplog.text

    def test_a_short_one_is_not_warned_about(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        load_reel(write(tmp_path, **shot_change(1, audio_lead_s=0.25, audio_tail_s=0.5)))
        assert "audio_" not in caplog.text


def planner_for(tmp_path: Path, *, audio: bool = True, seconds: float = 10.0) -> ReelPlanner:
    return ReelPlanner(
        FakeProber(
            facts(tmp_path / "clips/phone.mov", seconds=seconds, audio=audio, size=(36, 64)),
            facts(tmp_path / "bed.wav", seconds=10.0),
        )
    )


def ass_with(font: str) -> str:
    return (
        "[V4+ Styles]\nFormat: Name, Fontname, Fontsize\nStyle: Sub," + font + ",40\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, "
        "Text\n"
        "Dialogue: 0,0:00:00.00,0:00:01.00,Sub,,0,0,0,,HELLO\n"
    )


def plan_reel(tmp_path: Path, ass: str = "[Script Info]\n", **changes: object) -> RenderPlan:
    (tmp_path / "subs.ass").write_text(ass, encoding="utf-8")
    (tmp_path / "fonts").mkdir(exist_ok=True)
    return planner_for(tmp_path).plan(load_reel(write(tmp_path, **changes)))


class TestPlan:
    def test_the_shots_lay_out_in_order_with_zoom_voice_and_a_dissolve(
        self, tmp_path: Path
    ) -> None:
        plan = plan_reel(tmp_path)
        assert [(p.shot_id, p.start, p.frames) for p in plan.pieces] == [
            ("talk", 0, 24),
            ("punch", 24, 24),
            ("item", 48, 24),
        ]
        talk, punch, item = plan.pieces
        assert talk.punch is None
        assert talk.sound == "own"
        assert (punch.punch.zoom, punch.punch.cx, punch.punch.cy) == (1.12, 0.5, 0.33)  # type: ignore[union-attr]
        assert item.sound == "muted"
        assert item.joint is not None
        assert item.joint.applied.effect.effect_id == "dissolve"
        assert (plan.width, plan.height, plan.manifest_id) == (64, 36, "reel")

    def test_beds_become_parts_at_their_levels_with_the_offset_into_the_file(
        self, tmp_path: Path
    ) -> None:
        plan = plan_reel(tmp_path)
        assert [(p.start, p.frames, p.seek_s, p.gain_db) for p in plan.parts] == [
            (0, 48, 0.5, -22.0),
            (48, 24, 6.0, -4.0),
        ]
        assert all(part.fade_s > 0 for part in plan.parts)

    def test_the_graph_holds_each_piece_of_the_reel(self, tmp_path: Path) -> None:
        plan = plan_reel(tmp_path)
        script = compile_plan(plan).script
        # Zoom 1.12 centred high, held inside the frame.
        assert (
            "crop=iw/1.120000:ih/1.120000:x='clip(0.500000*iw-iw/1.120000/2\\,0\\,iw-iw/1.120000)'"
            in script
        )
        assert "y='clip(0.330000*ih-ih/1.120000/2\\,0\\,ih-ih/1.120000)'" in script
        assert "highpass=f=90,afftdn=nf=-45,acompressor=threshold=-28dB:ratio=3" in script
        assert "volume=20dB" in script
        assert "xfade=transition=fade" in script
        # 10 ms is 480 samples at 48 kHz.
        assert "afade=t=in:ss=0:ns=480" in script
        assert "volume=-22dB" in script
        assert "volume=-4dB" in script
        burn = f"ass=filename={tmp_path}/subs.ass:fontsdir={tmp_path}/fonts:shaping=complex"
        assert burn in script
        assert "fade=t=out:start_frame=60:nb_frames=12" in script
        assert "afade=t=out:st=2.500000:d=0.500000" in script
        # Unfitted, the graph hands the ungained mix out to be measured; the limiter sits 1.5 dB
        # under the -1.5 dBTP target and comes after the fade, once.
        assert "afade=t=out:st=2.500000:d=0.500000[sfade]" in script
        assert "[sfade]asplit=2[smain][smix]" in script
        assert "[smain]alimiter=limit=0.7079:level=disabled:latency=1," in script
        assert "loudnorm" not in script
        assert script.count("alimiter") == 1

    def test_a_fitted_plan_applies_the_found_gain_and_ceiling(self, tmp_path: Path) -> None:
        from dataclasses import replace

        from ffkit.plan import LoudnessFit

        plan = plan_reel(tmp_path)
        fit = LoudnessFit(gain_db=6.78, ceiling_db=-3.0, lufs=-14.2, peak=-1.8)
        graph = compile_plan(replace(plan, loudnorm=Loudness(-14, -1.5, fit)))
        assert "[sfade]volume=6.780dB,alimiter=limit=0.7079:level=disabled:latency=1," in (
            graph.script
        )
        assert graph.mix is None
        assert "asplit=2[smain][smix]" not in graph.script

    def test_a_reel_without_the_optional_parts_has_none_of_their_filters(
        self, tmp_path: Path
    ) -> None:
        plan = plan_reel(
            tmp_path,
            voice_chain="none",
            captions=None,
            beds=[],
            fade_out_s=0,
            shots=[EDIT["shots"][0], EDIT["shots"][1]],
        )
        script = compile_plan(plan).script
        for name in (
            "highpass",
            "subtitles",
            "xfade",
            "start_frame",
            "afade=t=out:st=",
            "volume=-22dB",
        ):
            assert name not in script

    @pytest.mark.parametrize(
        ("changes", "fragment"),
        [
            (shot_change(1, in_s=9.5, frames=24), "shot punch: its window ends at"),
            ({"beds": [{"file": "bed.wav", "from_s": 0, "to_s": 9}]}, "runs to 9 s"),
            ({"beds": [{"file": "bed.wav", "in_s": 9, "from_s": 0, "to_s": 2}]}, "needs the file"),
            ({"captions": {"file": "nope.ass"}}, "captions.file is not there"),
            ({"captions": {"file": "reel.json"}}, "must be an .ass file"),
            ({"fade_out_s": 9}, "longer than the reel"),
        ],
    )
    def test_a_reel_the_files_cannot_carry_is_refused_by_name(
        self, tmp_path: Path, changes: dict[str, Any], fragment: str
    ) -> None:
        with pytest.raises(PlanError, match=re.escape(fragment)):
            plan_reel(tmp_path, **changes)

    def test_captions_without_a_fonts_folder_use_the_shipped_fonts(self, tmp_path: Path) -> None:
        plan = plan_reel(tmp_path, ass_with("Rubik Black"), captions={"file": "subs.ass"})
        assert plan.captions is not None
        assert plan.captions.fonts_dir == FONTS_DIR
        assert f"fontsdir={FONTS_DIR}" in compile_plan(plan).script

    @pytest.mark.parametrize(
        "captions", [{"file": "subs.ass"}, {"file": "subs.ass", "fonts_dir": "fonts"}]
    )
    def test_a_font_the_folder_lacks_is_refused_before_ffmpeg_runs(
        self, tmp_path: Path, captions: dict[str, str]
    ) -> None:
        font = "Rubik Black" if "fonts_dir" in captions else "No Such Font"
        with pytest.raises(PlanError, match=re.escape(f"font {font!r}")):
            plan_reel(tmp_path, ass_with(font), captions=captions)

    def test_voice_on_over_a_silent_source_is_refused(self, tmp_path: Path) -> None:
        edit = load_reel(write(tmp_path))
        with pytest.raises(PlanError, match="shot talk: voice is on"):
            planner_for(tmp_path, audio=False).plan(edit)


class TestCaptionRule:
    def test_a_vertical_reel_with_speech_and_no_captions_is_an_error(self, tmp_path: Path) -> None:
        plan = plan_reel(tmp_path, size=[36, 64], captions=None)
        found = check_reel_captions(plan)
        assert [(each.level, each.code) for each in found] == [(Level.ERROR, "captions_missing")]
        assert "burned-in captions" in found[0].message

    def test_captions_voice_off_or_a_wide_frame_satisfy_the_rule(self, tmp_path: Path) -> None:
        assert check_reel_captions(plan_reel(tmp_path, size=[36, 64])) == []
        silent = [dict(each, voice=False) for each in EDIT["shots"]]
        assert (
            check_reel_captions(plan_reel(tmp_path, size=[36, 64], shots=silent, captions=None))
            == []
        )
        assert check_reel_captions(plan_reel(tmp_path, captions=None)) == []


def call(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    return main(list(argv), out, err), out.getvalue(), err.getvalue()


class TestSilencedStretch:
    def test_a_tail_over_a_voiced_neighbour_is_warned_about_without_words(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        shots = shot_change(0, audio_tail_s=0.25)["shots"]
        shots[1]["voice"] = True
        plan_reel(tmp_path, shots=shots)
        assert "silences the first 0.25 s of shot punch" in caplog.text

    def test_a_tail_over_a_voice_off_neighbour_is_not(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        shots = shot_change(1, audio_tail_s=0.3)["shots"]
        plan_reel(tmp_path, shots=shots)
        assert "silences" not in caplog.text


class TestEdgeSoundPlan:
    def edge(self, tmp_path: Path, **fields: object) -> RenderPlan:
        return plan_reel(tmp_path, **shot_change(1, **fields))

    def test_a_lead_and_a_tail_become_frames_and_mute_the_neighbour_under_them(
        self, tmp_path: Path
    ) -> None:
        plan = self.edge(tmp_path, audio_lead_s=0.25, audio_tail_s=0.5)
        punch = plan.pieces[1]
        assert (punch.audio_lead, punch.audio_tail) == (6, 12)
        # Talk ends at 24, so its last 6 frames hold the lead; the tail covers the first 12 of
        # the shot after punch (frames 48 to 60).
        assert [(span.start, span.end) for span in plan.cut_sound] == [(18, 24), (48, 60)]

    def test_the_graph_adds_the_voice_read_before_and_after_the_window(
        self, tmp_path: Path
    ) -> None:
        plain = compile_plan(plan_reel(tmp_path))
        graph = compile_plan(self.edge(tmp_path, audio_lead_s=0.25, audio_tail_s=0.5))
        seeks = {float(spec.options[1]) for spec in graph.inputs if spec.options[0] == "-ss"}
        before = {float(spec.options[1]) for spec in plain.inputs if spec.options[0] == "-ss"}
        # The voice is read 0.25 s ahead of 3.0 s, and the tail starts where the window ends.
        assert seeks - before == {2.75, 4.0}
        assert "adelay=delays=36000S:all=1" in graph.script
        assert "adelay=delays=96000S:all=1" in graph.script

    def test_beds_never_take_part(self, tmp_path: Path) -> None:
        def bed_chains(plan: RenderPlan) -> list[str]:
            return [line for line in compile_plan(plan).script.split(";") if "bed" in line]

        edge = self.edge(tmp_path, audio_lead_s=0.25, audio_tail_s=0.5)
        assert bed_chains(edge) == bed_chains(plan_reel(tmp_path))
        assert len(edge.parts) == 2

    @pytest.mark.parametrize(
        ("fields", "fragment"),
        [
            ({"in_s": 0.1, "audio_lead_s": 0.25}, "reads the source from -0.167 s"),
            ({"in_s": 9.9, "audio_tail_s": 0.5}, "lasts 10.000 s"),
            ({"audio_lead_s": 1.5}, "longer than shot talk"),
            ({"audio_tail_s": 1.5}, "longer than shot item"),
        ],
    )
    def test_an_edge_the_neighbour_or_the_file_cannot_hold_is_refused(
        self, tmp_path: Path, fields: dict[str, Any], fragment: str
    ) -> None:
        with pytest.raises(PlanError, match=re.escape(fragment)):
            self.edge(tmp_path, **fields)


class TestCommandLine:
    def test_side_files_are_refused_beside_a_reel_edit(self, tmp_path: Path) -> None:
        path = write(tmp_path)
        effects = tmp_path / "fx.json"
        effects.write_text("{}", encoding="utf-8")
        status, _, err = call("plan", str(path), "--effects", str(effects))
        assert status == 1
        assert "--effects cannot be used with a reel edit" in err

    def test_a_reel_fault_is_reported_without_a_traceback(self, tmp_path: Path) -> None:
        path = write(tmp_path, **shot_change(1, zoom=0.5))
        status, out, err = call("plan", str(path))
        assert (status, out) == (1, "")
        assert "shots[1].zoom" in err


@requires_ffmpeg
class TestRealRender:
    @pytest.fixture
    def folder(self, tmp_path: Path) -> Path:
        make_clip(tmp_path / "phone.mov", frames=144, size=(96, 54), tone=440, rate=24)
        make_wav(tmp_path / "bed.wav", seconds=6, tone=220, volume=0.5)
        (tmp_path / "subs.ass").write_text(
            "[Script Info]\nPlayResX: 96\nPlayResY: 54\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, "
            "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
            "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            "Style: Sub,Rubik Black,40,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,"
            "5,0,0,0,1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, "
            "MarginV, Effect, Text\nDialogue: 0,0:00:00.00,0:00:03.00,Sub,,0,0,0,,HELLO\n",
            encoding="utf-8",
        )
        return tmp_path

    def edit(self, folder: Path, **changes: object) -> Path:
        document = {
            "schema": "ffkit-reel/1",
            "size": [96, 54],
            "fps": 24,
            "sources": {"phone": "phone.mov"},
            "shots": [
                {"id": "a", "source": "phone", "in_s": 0.5, "frames": 24},
                {"id": "b", "source": "phone", "in_s": 2.0, "frames": 24, "zoom": 1.5},
                {"id": "c", "source": "phone", "in_s": 3.5, "frames": 24, "voice": False},
            ],
            "beds": [
                {"file": "bed.wav", "from_s": 0, "to_s": 1, "gain_db": -22},
                {"file": "bed.wav", "in_s": 2, "from_s": 1, "to_s": 3, "gain_db": -6},
            ],
            "voice_chain": "phone",
            "fade_out_s": 0.25,
        } | changes
        path = folder / "edit.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def render(self, folder: Path, path: Path, name: str) -> tuple[int, str, Path]:
        code, text, err = call("render", str(path), "--out", str(folder / "out"), "--name", name)
        assert "measured" in err
        return code, text, folder / "out" / f"{name}_review.mp4"

    def loudness(self, path: Path, peak: bool = False) -> float:
        done = subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-i",
                str(path),
                "-vn",
                "-af",
                "ebur128=peak=true",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        summary = done.stderr[done.stderr.rfind("Summary:") :]
        found = re.search(r"Peak:\s+(-?[\d.]+) dBFS" if peak else r"I:\s+(-?[\d.]+) LUFS", summary)
        assert found is not None
        return float(found[1])

    def frame(self, path: Path, number: int) -> bytes:
        done = subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-i",
                str(path),
                "-vf",
                f"select=eq(n\\,{number}),format=gray",
                "-frames:v",
                "1",
                "-f",
                "rawvideo",
                "-",
            ],
            capture_output=True,
            check=True,
        )
        return done.stdout

    def test_it_renders_both_files_to_the_plan_at_the_loudness_target(self, folder: Path) -> None:
        code, text, review = self.render(folder, self.edit(folder), "reel")
        assert code == 0, text
        assert (folder / "out" / "reel_master.mov").is_file()
        assert "verdict: passed" in text
        probed = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "stream=width,height,nb_frames",
                "-select_streams",
                "v:0",
                "-of",
                "csv=p=0",
                str(review),
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        assert probed == "96,54,72"
        assert abs(self.loudness(review) - -14.0) < 1.0

    def test_master_none_writes_only_the_review_file_and_verifies_it(self, folder: Path) -> None:
        code, text, _ = call(
            "render", str(self.edit(folder)), "--out", str(folder / "out"), "--name", "lean",
            "--master", "none",
        )  # fmt: skip
        assert code == 0, text
        assert sorted(p.name for p in (folder / "out").iterdir()) == [
            "lean.graph.txt",
            "lean.receipt.json",
            "lean_review.mp4",
        ]
        assert "lean_review.mp4" in text
        assert "master:" not in text
        assert "verdict: passed" in text

    def test_a_dnxhr_master_is_a_lighter_mov_that_verifies(self, folder: Path) -> None:
        code, text, _ = call(
            "render", str(self.edit(folder, size=[256, 144])), "--out", str(folder / "out"),
            "--name", "mez",
            "--master", "dnxhr_lb",
        )  # fmt: skip
        assert code == 0, text
        master = folder / "out" / "mez_master.mov"
        codec = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
             "stream=codec_name", "-of", "csv=p=0", str(master)],
            capture_output=True, text=True, check=True,
        ).stdout.strip()  # fmt: skip
        assert codec == "dnxhd"

    def test_jump_cuts_of_one_take_raise_no_colour_or_saturation_jump(self, folder: Path) -> None:
        _, text, _ = self.render(folder, self.edit(folder), "take")
        assert "colour_jump" not in text
        assert "saturation_jump" not in text

    def voice_clip(self, folder: Path, voice: str) -> Path:
        """A 20 s clip whose sound is the aevalsrc expression `voice`."""
        subprocess.run(
            [
                *("ffmpeg", "-nostdin", "-v", "error", "-n"),
                *("-f", "lavfi", "-i", "testsrc2=size=96x54:rate=24:duration=20"),
                *("-f", "lavfi", "-i", f"aevalsrc='{voice}':s=48000:d=20"),
                *("-c:v", "libx264", "-pix_fmt", "yuv420p", str(folder / "voice.mov")),
            ],
            check=True,
            timeout=60,
        )
        return self.edit(
            folder,
            sources={"phone": "voice.mov"},
            beds=[],
            shots=[{"id": "a", "source": "phone", "in_s": 0, "frames": 480}],
        )

    @pytest.mark.parametrize(
        "body",
        [
            # Quiet syllables with rare spikes: the phone chain's makeup puts them over 0 dBFS.
            "0.02*sin(2*PI*180*t)*pow(abs(sin(2*PI*2*t)),3)",
            # A body so quiet that the spikes outweigh it: loudnorm gave up linear gain here
            # and the encoded file landed 1.5 LU under the target.
            "0.004*(sin(2*PI*180*t)*pow(abs(sin(2*PI*2*t)),3)"
            "+sin(2*PI*1300*t)*pow(abs(sin(2*PI*3*t)),6))",
        ],
        ids=["hot", "spikes-over-body"],
    )
    def test_a_peaky_voice_lands_on_the_target_and_under_the_peak_ceiling(
        self, folder: Path, body: str
    ) -> None:
        spikes = "+if(lt(mod(t,0.37),0.002),0.9,0)+if(lt(mod(t,0.53),0.001),-0.7,0)"
        code, text, review = self.render(folder, self.voice_clip(folder, body + spikes), "hot")
        assert code == 0, text
        assert "warn  loudness_off_target" not in text
        assert "warn  true_peak_over_target" not in text
        for path in (review, folder / "out" / "hot_master.mov"):
            assert abs(self.loudness(path) - -14.0) <= 0.5
            assert self.loudness(path, peak=True) <= -1.5

    def out_of_range_share(self, path: Path) -> float:
        """The share of pixels outside the legal range over the decoded frames, in percent."""
        done = subprocess.run(
            [
                *("ffmpeg", "-nostdin", "-v", "error", "-i", str(path)),
                *("-vf", "signalstats=stat=brng,metadata=print:file=-", "-f", "null", "-"),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        shares = [float(x) for x in re.findall(r"lavfi\.signalstats\.BRNG=([\d.]+)", done.stdout)]
        return 100 * sum(shares) / len(shares)

    def test_hard_edges_at_the_legal_limits_stay_inside_the_legal_range(self, folder: Path) -> None:
        # Squares of black and white at the legal limits: x264 rings on every edge, and without the
        # margin kept before the encode 18 % of the decoded pixels came out of range.
        pattern = "if(lt(mod(floor(X/6)+floor(Y/6),2),1),235,16)"
        subprocess.run(
            [
                *("ffmpeg", "-nostdin", "-v", "error", "-n"),
                *("-f", "lavfi", "-i", "color=c=black:s=96x54:r=24:d=2,format=yuv420p"),
                *("-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000"),
                *("-vf", f"geq=lum='{pattern}':cb=128:cr=128", "-t", "2"),
                *("-c:v", "libx264", "-crf", "0", "-pix_fmt", "yuv420p", str(folder / "edges.mov")),
            ],
            check=True,
            timeout=60,
        )
        edit = self.edit(
            folder,
            sources={"phone": "edges.mov"},
            beds=[],
            captions=None,
            voice_chain="none",
            shots=[{"id": "a", "source": "phone", "in_s": 0, "frames": 48}],
        )
        code, text, review = self.render(folder, edit, "edges")
        assert code == 0, text
        assert self.out_of_range_share(review) < 0.05

    def pitch(self, path: Path, start_s: float, end_s: float) -> float:
        """The strongest frequency of the sound between two times, from an FFT."""
        done = subprocess.run(
            [
                *("ffmpeg", "-nostdin", "-v", "error", "-i", str(path)),
                *("-vn", "-ac", "1", "-ar", "48000", "-f", "s16le", "-"),
            ],
            capture_output=True,
            check=True,
        )
        data = np.frombuffer(done.stdout, dtype=np.int16).astype(float)
        part = data[round(start_s * 48000) : round(end_s * 48000)]
        spectrum = np.abs(np.fft.rfft(part * np.hanning(len(part))))
        return float(np.argmax(spectrum) * 48000 / len(part))

    def test_a_j_cut_starts_the_next_voice_under_the_end_of_the_picture_before(
        self, folder: Path
    ) -> None:
        make_clip(folder / "other.mov", frames=144, size=(96, 54), tone=1000, rate=24)
        shots = [
            {"id": "a", "source": "phone", "in_s": 0.5, "frames": 24},
            {"id": "b", "source": "other", "in_s": 2.0, "frames": 24, "audio_lead_s": 0.25},
        ]
        sources = {"phone": "phone.mov", "other": "other.mov"}
        edit = self.edit(folder, shots=shots, sources=sources, beds=[])
        review = self.render(folder, edit, "j")[2]
        # The picture cuts at 1.0 s; b's tone is already there from 0.75 s.
        assert abs(self.pitch(review, 0.5, 0.7) - 440) < 40
        assert abs(self.pitch(review, 0.8, 0.95) - 1000) < 40
        assert abs(self.pitch(review, 1.1, 1.4) - 1000) < 40

    def test_an_l_cut_keeps_the_outgoing_voice_under_the_next_picture(self, folder: Path) -> None:
        make_clip(folder / "other.mov", frames=144, size=(96, 54), tone=1000, rate=24)
        shots = [
            {"id": "a", "source": "phone", "in_s": 0.5, "frames": 24, "audio_tail_s": 0.25},
            {"id": "b", "source": "other", "in_s": 2.0, "frames": 24},
        ]
        sources = {"phone": "phone.mov", "other": "other.mov"}
        edit = self.edit(folder, shots=shots, sources=sources, beds=[])
        review = self.render(folder, edit, "l")[2]
        assert abs(self.pitch(review, 0.8, 0.95) - 440) < 40
        assert abs(self.pitch(review, 1.03, 1.2) - 440) < 40
        assert abs(self.pitch(review, 1.35, 1.7) - 1000) < 40

    def test_captions_are_burned_into_the_picture(self, folder: Path) -> None:
        plain = self.render(folder, self.edit(folder), "plain")[2]
        captioned = self.render(folder, self.edit(folder, captions={"file": "subs.ass"}), "capt")[2]
        assert self.frame(plain, 10) != self.frame(captioned, 10)

    def test_captions_run_under_isolated_fonts_and_the_guard_passes(
        self, folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        seen = folder / "env.log"
        wrapper = folder / "bin" / "ffmpeg"
        wrapper.parent.mkdir()
        real = shutil.which("ffmpeg")
        wrapper.write_text(
            f'#!/bin/sh\ncase "$*" in *filter_complex_script*|*fontsdir*)\n'
            f'echo "$HOME $XDG_DATA_HOME" >> {seen}\n;; esac\nexec {real} "$@"\n',
            encoding="utf-8",
        )
        wrapper.chmod(0o755)
        monkeypatch.setenv("PATH", f"{wrapper.parent}:{os.environ['PATH']}")
        monkeypatch.setenv("HOME", "/nonexistent-home")
        code = self.render(folder, self.edit(folder, captions={"file": "subs.ass"}), "iso")[0]
        assert code == 0
        lines = seen.read_text(encoding="utf-8").splitlines()
        assert len(lines) >= 3
        for line in lines:
            home, data = line.split()
            assert home == data != "/nonexistent-home"

    def test_titles_are_burned_into_the_picture_under_the_same_guard(self, folder: Path) -> None:
        plain = self.render(folder, self.edit(folder), "plain")[2]
        edit = self.edit(folder, **LABELS)
        titled = self.render(folder, edit, "titled")[2]
        assert self.frame(plain, 10) != self.frame(titled, 10)
        receipt = titled.with_name("titled.receipt.json")
        inputs = json.loads(receipt.read_text())["inputs"]
        assert all(not name.endswith("_titles.ass") for name in inputs)
        status, _, err = call("verify", str(edit), str(titled), "--receipt", str(receipt))
        assert status == 0, err

    def test_the_render_guard_refuses_a_face_that_resolved_outside_the_fonts_folder(
        self, folder: Path
    ) -> None:
        empty = folder / "empty"
        empty.mkdir()
        plan = plan_reel(folder, ass_with("Rubik Black"), captions={"file": "subs.ass"})
        loose = replace(plan, captions=Captions(folder / "subs.ass", empty))
        outputs = choose_outputs(folder / "out", "guard")
        with pytest.raises(RenderError, match="outside"):
            Renderer().render(loose, compile_plan(loose), outputs)
        assert outputs.master is not None
        assert not outputs.master.exists()

    def test_a_vertical_reel_with_speech_and_no_captions_fails_the_render_verdict(
        self, folder: Path
    ) -> None:
        code, text, _ = self.render(folder, self.edit(folder, size=[54, 96]), "tall")
        assert code == 1
        assert "captions_missing" in text

    def test_verify_checks_a_reel_without_a_manifest(self, folder: Path) -> None:
        path = self.edit(folder)
        review = self.render(folder, path, "reel")[2]
        status, out, _ = call("verify", str(path), str(review))
        assert status == 0, out
        assert "loudness" in out
        assert "verdict: passed" in out
        shorter = self.edit(
            folder, shots=json.loads(path.read_text())["shots"][:2], beds=[], fade_out_s=0
        )
        status, out, _ = call("verify", str(shorter), str(review))
        assert status == 1
        assert "duration" in out
