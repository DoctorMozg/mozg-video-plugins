"""`falkit measure window`: the padding of the chosen take, and the window kept beside it."""

from __future__ import annotations

import io
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from fal_fetch_docs import requires_ffmpeg
from fal_judge_docs import a_clip_request
from fal_judge_rig import JudgeRig, Laid, digest_of
from fal_scan_docs import encode, held, scenes
from falkit.cli import build_parser, execute
from falkit.command import EXIT_OK
from falkit.fetch_process import SubprocessRunner
from falkit.measure_cli import MeasureCommand
from falkit.metrics_file import read_metrics

MakeJudge = Callable[..., JudgeRig]


@pytest.fixture
def padded(tmp_path: Path) -> bytes:
    moving = scenes("across", 60)[:48]
    pictures = [*held(moving[0], 24), *moving, *held(moving[-1], 24)]
    return encode(tmp_path / "padded.mp4", pictures).read_bytes()


def rig_of(make_judge: MakeJudge, content: bytes, **changes: object) -> JudgeRig:
    rig = make_judge(a_clip_request("shot", **changes))
    rig.sources = replace(rig.sources, runner=SubprocessRunner)
    rig.lay(Laid("shot", kind="video", content=content))
    return rig


def measure(rig: JudgeRig) -> tuple[int, str]:
    command = MeasureCommand(rig.sources, lambda: rig.journal)
    args = build_parser([command]).parse_args(
        ["measure", "window", str(rig.plan_path), "--step", "shot"]
    )
    out = io.StringIO()
    return execute(command, args, out, io.StringIO()), out.getvalue()


@requires_ffmpeg
class TestMeasuringTheWindow:
    def test_the_padding_is_told_and_the_window_kept_beside_the_take(
        self, make_judge: MakeJudge, padded: bytes
    ) -> None:
        rig = rig_of(make_judge, padded)

        status, text = measure(rig)

        assert status == EXIT_OK
        assert "held head: the picture holds the first frame until 1.0" in text
        assert "idle tail: the picture holds the last frame from 2.9" in text
        take = rig.files["shot#1"]
        kept = read_metrics(take, digest_of(padded))
        assert kept is not None
        window = kept["window"]
        assert isinstance(window, dict)
        proposed = window["window"]
        assert proposed["from_s"] == pytest.approx(1.0, abs=0.1)
        assert proposed["to_s"] == pytest.approx(3.0, abs=0.15)

    def test_a_planned_window_shortens_the_proposal_to_its_length(
        self, make_judge: MakeJudge, padded: bytes
    ) -> None:
        rig = rig_of(make_judge, padded, expect={"window": {"in_s": 0.5, "out_s": 1.5}})

        measure(rig)

        kept = read_metrics(rig.files["shot#1"], digest_of(padded))
        assert kept is not None
        proposed = kept["window"]["window"]  # type: ignore[index]
        assert proposed["to_s"] - proposed["from_s"] == pytest.approx(1.0, abs=0.01)
        assert proposed["from_s"] == pytest.approx(1.0, abs=0.1)
