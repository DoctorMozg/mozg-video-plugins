from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from ffkit.errors import DependencyError
from ffkit.reframe import need

SRC = Path(__file__).resolve().parents[1] / "src"

# Runs the command in a fresh interpreter and prints the heavy packages that got imported.
RUNNER = (
    "import sys; sys.path.insert(0, sys.argv[1]); "
    "from ffkit.cli import main; "
    "main(sys.argv[2:]); "
    "print(sorted(m for m in ('numpy', 'cv2', 'faster_whisper', 'torch') if m in sys.modules))"
)


def heavy_imports(*argv: str) -> str:
    done = subprocess.run(
        [sys.executable, "-c", RUNNER, str(SRC), *argv],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    return done.stdout.splitlines()[-1]


class TestLightCommands:
    @pytest.mark.parametrize(
        "argv",
        [
            ("--help",),
            ("fonts", "list"),
            ("verify", "--help"),
            ("effects", "list"),
            ("doctor", "weights"),
        ],
        ids=lambda argv: " ".join(argv),
    )
    def test_they_leave_numpy_and_opencv_unimported(self, argv: tuple[str, ...]) -> None:
        assert heavy_imports(*argv) == "[]"


class TestNeed:
    def test_the_message_names_the_asking_command(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setitem(sys.modules, "ffkit_absent_module", None)
        monkeypatch.setattr("ffkit.reframe.PIP_NAMES", {"ffkit_absent_module": "absent-package"})
        with pytest.raises(DependencyError, match="ffkit transitions needs it"):
            need("ffkit_absent_module", "transitions")
