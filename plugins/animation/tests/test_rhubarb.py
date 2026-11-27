"""The Rhubarb runner and `animkit lipsync`: the calls it makes, its refusals, and a real run."""

from __future__ import annotations

import io
import json
import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from animkit import app
from animkit.errors import AnimError
from animkit.rhubarb import LipsyncRequest, Rhubarb
from animkit.scene import SceneReader
from animkit.scene_model import Part

CUES = [
    {"start": 0.0, "end": 0.3, "value": "X"},
    {"start": 0.3, "end": 0.8, "value": "C"},
    {"start": 0.8, "end": 1.0, "value": "X"},
]


class FakeTools:
    """Stands in for ffmpeg and rhubarb: records each call and answers rhubarb with `cues`."""

    def __init__(self, cues: object = CUES) -> None:
        self.calls: list[tuple[str, ...]] = []
        self.answer = json.dumps({"metadata": {}, "mouthCues": cues}).encode()

    def __call__(self, argv: Sequence[str], **_: object) -> subprocess.CompletedProcess[bytes]:
        self.calls.append(tuple(argv))
        out = self.answer if argv[0] == "rhubarb" else b""
        return subprocess.CompletedProcess(argv, 0, out, b"")


def mouth(drawn: str = "ABCDEFX") -> Part:
    return Part("mouth", None, (0, 0), (0, 0), swaps={m: "<rect/>" for m in drawn})


@pytest.fixture
def voice(tmp_path: Path) -> Path:
    path = tmp_path / "line.mp3"
    path.write_bytes(b"not read by the fake")
    return path


class TestRunner:
    def test_the_line_goes_through_ffmpeg_and_rhubarb_with_the_drawn_shapes(
        self, voice: Path, tmp_path: Path
    ) -> None:
        tools = FakeTools()
        text = tmp_path / "line.txt"
        text.write_text("hello there\n")
        action = Rhubarb(run=tools).action(
            LipsyncRequest(voice, mouth(), dialog=text, phonetic=True, at_s=0.5)
        )
        convert, rhubarb = tools.calls
        assert convert[0] == "ffmpeg"
        assert convert[convert.index("-ar") + 1] == "16000"
        assert rhubarb[:6] == ("rhubarb", "-q", "-f", "json", "--extendedShapes", "X")
        assert rhubarb[6:10] == ("-d", str(text), "-r", "phonetic")
        assert rhubarb[-1] == convert[-1]
        assert action == {"do": "lipsync", "part": "mouth", "at": 0.5, "cues": CUES}

    def test_the_extended_shapes_follow_the_drawings(self, voice: Path) -> None:
        tools = FakeTools()
        Rhubarb(run=tools).action(LipsyncRequest(voice, mouth("ABCDEFGH")))
        assert tools.calls[1][5] == "GH"

    @pytest.mark.parametrize(
        ("part", "answer", "message"),
        [
            (mouth("ABCX"), CUES, "part mouth has no mouth drawing D, E, F"),
            (mouth(), [{"start": 0, "end": 1, "value": "Z"}], "rhubarb wrote no usable mouth cues"),
            (mouth(), "not a list", "rhubarb wrote no usable mouth cues"),
        ],
        ids=["undrawn", "bad shape", "bad json"],
    )
    def test_a_fault_is_one_anim_error(
        self, voice: Path, part: Part, answer: object, message: str
    ) -> None:
        with pytest.raises(AnimError, match=message):
            Rhubarb(run=FakeTools(answer)).action(LipsyncRequest(voice, part))

    def test_a_missing_voice_line_is_refused_before_any_call(self, tmp_path: Path) -> None:
        tools = FakeTools()
        with pytest.raises(AnimError, match="is not a file"):
            Rhubarb(run=tools).action(LipsyncRequest(tmp_path / "gone.wav", mouth()))
        assert tools.calls == []

    def test_a_missing_rhubarb_points_at_the_doctor(self, voice: Path) -> None:
        def missing(argv: Sequence[str], **_: object) -> subprocess.CompletedProcess[bytes]:
            if argv[0].endswith("rhubarb"):
                raise FileNotFoundError(argv[0])
            return subprocess.CompletedProcess(argv, 0, b"", b"")

        with pytest.raises(AnimError, match=r"not on the PATH.*animkit doctor"):
            Rhubarb("/no/such/rhubarb", run=missing).action(LipsyncRequest(voice, mouth()))


@pytest.fixture
def talker(pendulum: dict[str, Any], tmp_path: Path) -> Path:
    pendulum["duration_s"] = 2
    pendulum["parts"].append({"id": "mouth", "swaps": {m: "<rect/>" for m in "ABCDEFX"}})
    path = tmp_path / "talker.json"
    path.write_text(json.dumps(pendulum))
    return path


class TestCommand:
    def test_the_action_is_printed_for_the_named_part(self, talker: Path, voice: Path) -> None:
        out = io.StringIO()
        args = app.build_parser().parse_args(
            ["lipsync", str(voice), "--scene", str(talker), "--part", "mouth", "--at", "0.25"]
        )
        assert app.run_lipsync(args, out, Rhubarb(run=FakeTools())) == app.EXIT_OK
        assert json.loads(out.getvalue())["at"] == 0.25

    def test_a_part_the_scene_lacks_is_one_message(self, talker: Path, voice: Path) -> None:
        err = io.StringIO()
        argv = ["lipsync", str(voice), "--scene", str(talker), "--part", "beak"]
        assert app.main(argv, io.StringIO(), err) == app.EXIT_FAILED
        assert err.getvalue() == f"animkit: {talker} has no part beak\n"


@pytest.mark.skipif(
    shutil.which("rhubarb") is None or shutil.which("ffmpeg") is None,
    reason="a real lip-sync needs rhubarb and ffmpeg",
)
def test_a_real_rhubarb_opens_the_mouth_on_sound_and_rests_in_silence(
    talker: Path, tmp_path: Path
) -> None:
    tone = tmp_path / "bursts.wav"
    bursts = "volume='if(between(t,0.3,0.8)+between(t,1.1,1.6),1,0)':eval=frame"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"sine=f=180:d=2,{bursts}", str(tone)],
        check=True,
        timeout=60,
    )
    scene = SceneReader().read(talker)
    action = Rhubarb().action(LipsyncRequest(tone, next(p for p in scene.parts if p.id == "mouth")))
    cues = action["cues"]
    assert isinstance(cues, list)
    assert (cues[0]["start"], cues[-1]["end"]) == (0, pytest.approx(2, abs=0.05))

    def shape_at(t: float) -> str:
        return str(next(c["value"] for c in cues if c["start"] <= t < c["end"]))

    assert [shape_at(t) for t in (0.1, 0.95, 1.8)] == ["X", "X", "X"]
    assert "X" not in (shape_at(0.55), shape_at(1.35))
    raw = json.loads(talker.read_text())
    raw["actions"] = [action]
    track = next(t for t in SceneReader().parse(raw).tracks if t.part == "mouth")
    assert len({key.v for key in track.keys}) >= 2
