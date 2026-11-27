"""`ffkit transitions suggest`: the decision table on measured features, the frequency caps, and
the measurements on synthetic clips (flat colours, a panning test pattern, a moving dot)."""

from __future__ import annotations

import hashlib
import io
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
from builders import document, make_clip, make_wav, requires_ffmpeg, shot, stem
from ffkit.cli import main
from ffkit.transitions import Features, Settings, Suggestion, apply_caps, decide

SETTINGS = Settings()


def features(**changes: object) -> Features:
    still = (0.0, 0.0)
    base = Features(50, 50, 1.0, 0.5, still, still, still, still, 1.0, 1.0)
    return Features(**{**base.__dict__, **changes})


class TestDecisionTable:
    def test_a_quiet_cut_is_a_hard_cut(self) -> None:
        found = decide(features(), SETTINGS)
        assert (found.proposal, found.effect) == ("hard cut", None)

    @pytest.mark.parametrize(
        ("light_in", "effect"), [(85, "flash"), (10, "dip-black")], ids=["brighter", "darker"]
    )
    def test_a_big_brightness_change_is_a_flash_or_a_dip(
        self, light_in: float, effect: str
    ) -> None:
        assert decide(features(lightness_in=light_in), SETTINGS).effect == effect

    @pytest.mark.parametrize(
        ("light_in", "effect"), [(55, "flash"), (45, "dip-black")], ids=["brighter", "darker"]
    )
    def test_a_colour_jump_at_equal_brightness_is_a_flash_or_a_dip(
        self, light_in: float, effect: str
    ) -> None:
        found = decide(features(lightness_in=light_in, colour_delta=12.0), SETTINGS)
        assert found.effect == effect
        assert "dE 12.0" in found.reasons[0]

    def test_a_small_colour_difference_stays_a_hard_cut(self) -> None:
        assert decide(features(colour_delta=3.0), SETTINGS).effect is None

    def test_a_much_larger_incoming_subject_is_a_pull_in(self) -> None:
        assert decide(features(scale_ratio=1.6), SETTINGS).effect == "zoom-punch"

    def test_agreeing_position_and_motion_is_a_match_candidate_and_stays_a_hard_cut(self) -> None:
        found = decide(
            features(centre_distance=0.05, subject_out=(0.02, 0.0), subject_in=(0.025, 0.0)),
            SETTINGS,
        )
        assert found.proposal == "match-cut candidate"
        assert found.effect is None

    def test_a_whip_needs_fast_coherent_blurred_sides(self) -> None:
        fast = {
            "flow_out": (-0.08, 0.0),
            "flow_in": (-0.09, 0.0),
            "sharp_out": 0.3,
            "sharp_in": 0.3,
        }
        assert decide(features(**fast), SETTINGS).effect == "whip-left"
        assert (
            decide(
                features(**{**fast, "flow_out": (0.08, 0.0), "flow_in": (0.09, 0.0)}), SETTINGS
            ).effect
            == "whip-right"
        )
        sharp = {**fast, "sharp_in": 0.9}
        assert decide(features(**sharp), SETTINGS).effect is None
        opposed = {**fast, "flow_in": (0.09, 0.0)}
        assert decide(features(**opposed), SETTINGS).effect is None
        slow = {**fast, "flow_out": (-0.01, 0.0), "flow_in": (-0.01, 0.0)}
        assert decide(features(**slow), SETTINGS).effect is None


class TestCaps:
    def make(self, effects: list[str | None]) -> list[Suggestion]:
        return [
            Suggestion(i, "a", "b", i * 10, effect or "hard cut", effect, float(10 - i), [])
            for i, effect in enumerate(effects)
        ]

    def test_designed_transitions_are_limited_by_the_length_of_the_reel(self) -> None:
        found = apply_caps(self.make(["flash", "dip-black", "zoom-punch", None]), 25.0, SETTINGS)
        assert [each.effect for each in found] == ["flash", "dip-black", "zoom-punch", None]
        short = apply_caps(self.make(["flash", "dip-black", "zoom-punch"]), 8.0, SETTINGS)
        assert [each.effect for each in short] == ["flash", None, None]
        assert "frequency cap" in short[1].reasons[-1]

    def test_the_strongest_are_kept_and_one_loud_effect_stops_at_its_limit(self) -> None:
        found = self.make(["flash"] * 5)
        apply_caps(found, 100.0, Settings(loud_uses=2))
        assert [each.effect for each in found] == ["flash", "flash", None, None, None]
        assert "already used 2 times" in found[2].reasons[-1]


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    return main(list(argv), out, err), out.getvalue(), err.getvalue()


def ffmpeg(*argv: str) -> None:
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-n", *argv], check=True, timeout=60)


@requires_ffmpeg
class TestOnSyntheticClips:
    @pytest.fixture
    def media(self, tmp_path: Path) -> dict[str, Path]:
        size = (96, 96)
        made = {
            "dark": make_clip(
                tmp_path / "dark.mp4",
                frames=48,
                size=size,
                tone=None,
                rate=24,
                pattern="color",
                pattern_args="c=black",
            ),
            "light": make_clip(
                tmp_path / "light.mp4",
                frames=48,
                size=size,
                tone=None,
                rate=24,
                pattern="color",
                pattern_args="c=white",
            ),
            "olive": make_clip(
                tmp_path / "olive.mp4",
                frames=48,
                size=size,
                tone=None,
                rate=24,
                pattern="color",
                pattern_args="c=0x808000",
            ),
            "teal": make_clip(
                tmp_path / "teal.mp4",
                frames=48,
                size=size,
                tone=None,
                rate=24,
                pattern="color",
                pattern_args="c=0x008080",
            ),
            "calm": make_clip(tmp_path / "calm.mp4", frames=96, size=size, tone=None, rate=24),
        }
        # A wide test pattern panned slowly and then at 6 px a frame, blurred over the last
        # frames of the fast part; and the reverse for the incoming side.
        for name, expression, blur in (
            ("pan_out", "if(lt(n,24),n,24+(n-24)*6)", "gte(n,29)"),
            ("pan_in", "if(lt(n,8),n*6,48+(n-8))", "lt(n,3)"),
        ):
            path = tmp_path / f"{name}.mp4"
            ffmpeg(
                *("-f", "lavfi", "-i", "testsrc2=size=2400x96:rate=24"),
                *("-vf", f"crop=96:96:x='{expression}':y=0,gblur=sigma=5:sigmaV=0:enable='{blur}'"),
                *("-frames:v", "32", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an", str(path)),
            )
            made[name] = path
        for name, x0 in (("dot_out", 10), ("dot_in", 46)):
            path = tmp_path / f"{name}.mp4"
            ffmpeg(
                *("-f", "lavfi", "-i", "color=c=black:size=96x96:rate=24"),
                *("-f", "lavfi", "-i", "color=c=white:size=14x14:rate=24"),
                *("-filter_complex", f"[0][1]overlay=x='{x0}+3*n':y=40"),
                *("-frames:v", "20", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an", str(path)),
            )
            made[name] = path
        return made

    def edit(
        self, folder: Path, media: dict[str, Path], shots: list[dict[str, Any]], **extra: object
    ) -> Path:
        document = {
            "schema": "ffkit-reel/1",
            "size": [96, 96],
            "fps": 24,
            "sources": {name: str(path) for name, path in media.items()},
            "shots": shots,
        } | extra
        path = folder / "edit.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def proposals(self, path: Path, *args: str) -> list[dict[str, Any]]:
        out = path.parent / f"{len(list(path.parent.glob('out*.json')))}.out.json"
        status, _, err = run("transitions", "suggest", str(path), "--out", str(out), *args)
        assert status == 0, err
        return json.loads(out.read_text())["cuts"]  # type: ignore[no-any-return]

    def shot(
        self, name: str, source: str, in_s: float, frames: int, **fields: object
    ) -> dict[str, Any]:
        return {
            "id": name,
            "source": source,
            "in_s": in_s,
            "frames": frames,
            "voice": False,
            **fields,
        }

    def test_flat_colours_give_a_flash_dip_or_hard_cut_by_brightness(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        shots = [
            self.shot("a", "dark", 0, 12),
            self.shot("b", "light", 0, 12),
            self.shot("c", "dark", 0, 12),
            self.shot("d", "dark", 1, 12),
        ]
        cuts = self.proposals(self.edit(tmp_path, media, shots), "--seconds-per-transition", "1")
        assert [cut["effect"] for cut in cuts] == ["flash", "dip-black", None]
        assert cuts[0]["features"]["lightness_in"] > 90

    def test_two_shots_of_very_different_colour_get_a_transition_and_similar_ones_a_cut(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        shots = [
            self.shot("a", "olive", 0, 12),
            self.shot("b", "teal", 0, 12),
            self.shot("c", "teal", 1, 12),
        ]
        cuts = self.proposals(self.edit(tmp_path, media, shots), "--seconds-per-transition", "1")
        assert abs(cuts[0]["features"]["lightness_in"] - cuts[0]["features"]["lightness_out"]) < 25
        assert cuts[0]["effect"] in ("flash", "dip-black")
        assert cuts[0]["features"]["colour_delta"] > 6
        assert "dE" in cuts[0]["reasons"][0]
        assert cuts[1]["effect"] is None

    def test_a_zoom_in_the_edit_makes_a_pull_in_and_equal_scale_does_not(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        shots = [
            self.shot("a", "calm", 0, 12),
            self.shot("b", "calm", 1, 12, zoom=2.5),
            self.shot("c", "calm", 2, 12, zoom=2.5),
        ]
        cuts = self.proposals(self.edit(tmp_path, media, shots))
        assert cuts[0]["effect"] == "zoom-punch"
        assert cuts[1]["effect"] is None

    def test_a_fast_blurred_pan_on_both_sides_is_a_whip_in_the_pan_direction(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        shots = [self.shot("a", "pan_out", 0, 32), self.shot("b", "pan_in", 0, 32)]
        (cut,) = self.proposals(self.edit(tmp_path, media, shots))
        assert cut["effect"] == "whip-left"

    def test_a_calm_pan_is_not_a_whip(self, tmp_path: Path, media: dict[str, Path]) -> None:
        shots = [self.shot("a", "pan_out", 0, 12), self.shot("b", "pan_in", 20 / 24, 12)]
        # The two stretches of the test pattern differ in colour, which is not what is asked here.
        (cut,) = self.proposals(self.edit(tmp_path, media, shots), "--colour-jump", "1000")
        assert cut["effect"] is None

    def test_a_dot_that_keeps_its_place_and_motion_is_a_match_candidate(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        shots = [self.shot("a", "dot_out", 0, 12), self.shot("b", "dot_in", 0, 12)]
        (cut,) = self.proposals(self.edit(tmp_path, media, shots))
        assert cut["proposal"] == "match-cut candidate"
        assert cut["effect"] is None

    def test_the_cut_is_reported_against_the_nearest_beat(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        song = tmp_path / "song.json"
        beats = [i * 0.5 + 0.0625 for i in range(8)]
        song.write_text(
            json.dumps({"contract_version": "0.2.0", "beats_s": beats, "downbeats_s": beats[::4]})
        )
        shots = [self.shot("a", "calm", 0, 12), self.shot("b", "calm", 1, 12)]
        (cut,) = self.proposals(self.edit(tmp_path, media, shots), "--beats", str(song))
        # The cut is at 0.5 s; the nearest beat is at 0.5625 s, 1.5 frames later.
        assert cut["beat_offset_frames"] == -1.5

    def test_the_edit_is_untouched_and_an_existing_output_is_never_replaced(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        path = self.edit(
            tmp_path, media, [self.shot("a", "calm", 0, 12), self.shot("b", "calm", 1, 12)]
        )
        before = hashlib.sha256(path.read_bytes()).hexdigest()
        out = tmp_path / "proposals.json"
        assert run("transitions", "suggest", str(path), "--out", str(out))[0] == 0
        document = json.loads(out.read_text())
        assert document["schema"] == "ffkit-transitions/1"
        assert "heuristic" in document["settings"]["note"]
        status, _, err = run("transitions", "suggest", str(path), "--out", str(out))
        assert status == 1
        assert "never overwrites" in err
        assert hashlib.sha256(path.read_bytes()).hexdigest() == before

    def test_a_transition_the_edit_already_states_is_kept(
        self, tmp_path: Path, media: dict[str, Path]
    ) -> None:
        shots = [self.shot("a", "dark", 0, 12), self.shot("b", "light", 0, 12, effect="dissolve")]
        (cut,) = self.proposals(self.edit(tmp_path, media, shots))
        assert cut["proposal"] == "keep dissolve"


@requires_ffmpeg
class TestAgainstTheSong:
    """A reel whose bed is cut from different places of one track, and its manifest twin."""

    SHOTS = (12, 14, 10)

    @pytest.fixture
    def folder(self, tmp_path: Path) -> Path:
        make_clip(tmp_path / "calm.mp4", frames=96, size=(96, 96), tone=None, rate=24)
        make_wav(tmp_path / "song.wav", seconds=6.0)
        beats = [i * 0.5 for i in range(12)]
        document = {"contract_version": "0.2.0", "beats_s": beats, "downbeats_s": beats[::4]}
        (tmp_path / "grid.json").write_text(json.dumps(document | {"song": {"file": "song.wav"}}))
        return tmp_path

    def reel(self, folder: Path, beds: list[dict[str, Any]]) -> Path:
        shots = [
            {"id": f"s{i}", "source": "calm", "in_s": float(i), "frames": n, "voice": False}
            for i, n in enumerate(self.SHOTS)
        ]
        document = {
            "schema": "ffkit-reel/1",
            "size": [96, 96],
            "fps": 24,
            "sources": {"calm": "calm.mp4"},
            "shots": shots,
            "beds": beds,
        }
        path = folder / "reel.json"
        path.write_text(json.dumps(document))
        return path

    def rows(self, path: Path) -> list[dict[str, Any]]:
        out = path.parent / f"{path.stem}.out.json"
        status, _, err = run(
            "transitions",
            "suggest",
            str(path),
            "--beats",
            str(path.parent / "grid.json"),
            "--out",
            str(out),
        )
        assert status == 0, err
        return [
            {k: v for k, v in cut.items() if k not in ("before", "after")}
            for cut in json.loads(out.read_text())["cuts"]
        ]

    def test_each_cut_is_placed_against_the_bed_section_under_it(self, folder: Path) -> None:
        beds = [
            {"file": "song.wav", "in_s": 0.0, "from_s": 0.0, "to_s": 1.0, "gain_db": 0},
            {"file": "song.wav", "in_s": 3.25, "from_s": 1.0, "to_s": 1.5, "gain_db": 0},
        ]
        first, second = self.rows(self.reel(folder, beds))
        # Cut 2 is at 1.083 s of the reel, 3.333 s of the song; the beat at 3.5 s is 4 frames on.
        assert (first["beat_offset_frames"], second["beat_offset_frames"]) == (0.0, -4.0)

    def test_a_cut_with_no_bed_under_it_has_no_offset(self, folder: Path) -> None:
        beds = [{"file": "song.wav", "in_s": 0.0, "from_s": 0.0, "to_s": 1.0, "gain_db": 0}]
        first, second = self.rows(self.reel(folder, beds))
        assert (first["beat_offset_frames"], second["beat_offset_frames"]) == (0.0, None)

    def test_a_manifest_gives_the_rows_of_its_reel(self, folder: Path) -> None:
        beds = [{"file": "song.wav", "in_s": 0.0, "from_s": 0.0, "to_s": 1.5, "gain_db": 0}]
        wanted = self.rows(self.reel(folder, beds))
        shots = [
            shot(
                f"s{i}",
                i,
                origin="footage",
                file=str(folder / "calm.mp4"),
                in_s=float(i),
                out_s=i + n / 24,
                audio_content="none",
            )
            for i, n in enumerate(self.SHOTS)
        ]
        manifest = document(
            shots, [stem("song", file=str(folder / "song.wav"))], width=96, height=96
        )
        path = folder / "manifest.json"
        path.write_text(json.dumps(manifest))
        assert self.rows(path) == wanted
