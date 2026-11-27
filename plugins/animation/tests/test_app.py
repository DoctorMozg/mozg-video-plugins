"""The animkit command line: version, usage and the doctor's report."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from animkit import app
from animkit.doctor import RHUBARB_RELEASE, Doctor
from animkit.errors import AnimError
from animkit.weights import WeightsCache

# A cache that holds nothing, so the doctor's model line does not depend on this machine.
EMPTY_CACHE = Path("/nonexistent/animkit-weights")


@pytest.fixture
def fake_chrome(tmp_path: Path) -> str:
    program = tmp_path / "chrome"
    program.write_text("#!/bin/sh\n", encoding="utf-8")
    program.chmod(0o755)
    return str(program)


def doctor_with(chrome: str, programs: set[str], modules: set[str]) -> Doctor:
    return Doctor(
        which=lambda name: f"/usr/bin/{name}" if name in programs else None,
        has_module=lambda name: name in modules,
        environ={"FFKIT_CHROME": chrome},
        cache=lambda: WeightsCache(EMPTY_CACHE),
    )


def run(argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    status = app.main(argv, out, err)
    return status, out.getvalue(), err.getvalue()


class TestCommandLine:
    def test_help_prints_a_percent_sign_once(self, capsys: pytest.CaptureFixture[str]) -> None:
        with pytest.raises(SystemExit):
            app.main(["scene", "visibility", "--help"])
        shown = " ".join(capsys.readouterr().out.split())
        assert "under 30% visible" in shown

    def test_version_is_the_manifest_version(self) -> None:
        manifest = json.loads(app.MANIFEST.read_text(encoding="utf-8"))
        assert run(["--version"]) == (0, f"animkit {manifest['version']}\n", "")

    def test_no_command_prints_usage_and_exits_two(self) -> None:
        status, _, err = run([])
        assert status == app.EXIT_USAGE
        assert err.startswith("usage: animkit")

    def test_unreadable_manifest_is_one_message(self, tmp_path: Path) -> None:
        with pytest.raises(AnimError, match="cannot be read"):
            app.plugin_version(tmp_path / "missing.json")


class TestDoctor:
    def test_everything_found_exits_zero(self, fake_chrome: str) -> None:
        modules = {"vtracer", "psd_tools", "onnxruntime"}
        doctor = doctor_with(fake_chrome, {"ffmpeg", "rhubarb"}, modules)
        out = io.StringIO()
        assert app.run_doctor(app.build_parser().parse_args(["doctor"]), out, doctor) == 0
        assert out.getvalue().splitlines() == [
            f"chrome: {fake_chrome}",
            "ffmpeg: /usr/bin/ffmpeg",
            "rhubarb: /usr/bin/rhubarb",
            "vtracer: importable",
            "psd-tools: importable",
            "onnxruntime: importable",
            "depth-anything-v2-small: missing; needed for animkit depth and panel split; "
            "install: animkit doctor --fetch depth-anything-v2-small (99 MB, Apache-2.0)",
            "moge-2-vitl-normal: missing; needed for animkit stage camera; "
            "install: animkit doctor --fetch moge-2-vitl-normal (1324 MB, MIT)",
        ]

    def test_missing_optional_tools_name_their_use_and_install_line(self, fake_chrome: str) -> None:
        findings = {f.name: f for f in doctor_with(fake_chrome, {"ffmpeg"}, set()).findings()}
        assert findings["rhubarb"].line() == (
            "rhubarb: missing; needed for lip-sync; "
            f"install: unpack {RHUBARB_RELEASE} and put its rhubarb on the PATH"
        )
        assert findings["vtracer"].line().endswith("python3 -m pip install vtracer==0.6.15")
        assert findings["psd-tools"].line().endswith("python3 -m pip install psd-tools==1.26.1")
        assert findings["onnxruntime"].line().endswith("python3 -m pip install onnxruntime==1.31.1")

    def test_a_model_animkit_does_not_read_is_not_fetched(self, fake_chrome: str) -> None:
        args = app.build_parser().parse_args(["doctor", "--fetch", "htdemucs"])
        with pytest.raises(AnimError, match="not 'htdemucs'"):
            app.run_doctor(args, io.StringIO(), doctor_with(fake_chrome, set(), set()))

    @pytest.mark.parametrize("absent", ["chrome", "ffmpeg"])
    def test_a_missing_required_tool_exits_one(
        self, fake_chrome: str, tmp_path: Path, absent: str
    ) -> None:
        chrome = str(tmp_path / "no-such-chrome") if absent == "chrome" else fake_chrome
        programs = {"rhubarb"} | ({"ffmpeg"} if absent != "ffmpeg" else set())
        out = io.StringIO()
        status = app.run_doctor(
            app.build_parser().parse_args(["doctor"]), out, doctor_with(chrome, programs, set())
        )
        assert status == app.EXIT_FAILED
        assert f"{absent}: missing, required" in out.getvalue()
