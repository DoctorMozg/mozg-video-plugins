"""The guard and the planning commands load no ML package: a real interpreter looks."""

from __future__ import annotations

import json
import pkgutil
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

import falkit
import pytest
from falkit.ml_packages import shipped_ml

SRC = Path(__file__).resolve().parents[1] / "src"
# The guard has 10 s and blocks every fal call when it fails, so it must stay standard library only;
# the commands that plan, price and check follow the same rule, so they run before any install.
FENCED_PREFIXES = ("hook_", "doctor_", "estimate_", "plan_")
FENCED_NAMES = ("cli",)

# Imports the modules in order and reports, for each watched package, the module that brought it.
PROBE = """
import importlib, json, sys
sys.path[:0] = sys.argv[1].split("\\n")
watched = sys.argv[2].split(",")
brought = {}
for name in sys.argv[3:]:
    importlib.import_module(name)
    for package in watched:
        if package in sys.modules and package not in brought:
            brought[package] = name
print(json.dumps(brought))
"""


def fenced_modules() -> list[str]:
    names = [found.name for found in pkgutil.iter_modules(falkit.__path__)]
    chosen = [name for name in names if name.startswith(FENCED_PREFIXES) or name in FENCED_NAMES]
    return sorted(f"falkit.{name}" for name in chosen)


def brought_in(paths: Sequence[Path], watched: Sequence[str], modules: Sequence[str]) -> object:
    # -I as the hooks run it: no PYTHONPATH and no user site, so only these paths are seen.
    path = "\n".join(map(str, paths))
    done = subprocess.run(
        [sys.executable, "-I", "-c", PROBE, path, ",".join(watched), *modules],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


class TestFence:
    def test_the_fence_holds_the_guard_the_cli_and_the_planning_commands(self) -> None:
        modules = fenced_modules()
        assert {"falkit.hook_main", "falkit.hook_pre", "falkit.cli"} <= set(modules)
        assert any(name.startswith("falkit.doctor_") for name in modules)
        assert any(name.startswith("falkit.estimate_") for name in modules)
        assert any(name.startswith("falkit.plan_") for name in modules)

    def test_no_fenced_module_imports_an_ml_package(self) -> None:
        watched = [package.module for package in shipped_ml().packages]
        assert {"cv2", "mediapipe", "numpy", "torch", "torchaudio", "speechbrain"} <= set(watched)
        assert brought_in([SRC], watched, fenced_modules()) == {}

    def test_the_speaker_model_imports_its_packages_only_when_it_opens(self) -> None:
        watched = [package.module for package in shipped_ml().optional("speaker")]
        assert brought_in([SRC], watched, ["falkit.speaker_models"]) == {}

    def test_the_probe_names_the_module_that_brought_a_package_in(self, tmp_path: Path) -> None:
        (tmp_path / "fake_ml_package.py").write_text("LOADED = True\n", encoding="utf-8")
        (tmp_path / "eager_measure.py").write_text("import fake_ml_package\n", encoding="utf-8")
        (tmp_path / "lazy_measure.py").write_text(
            "def run():\n    import fake_ml_package\n", encoding="utf-8"
        )
        found = brought_in([tmp_path], ["fake_ml_package"], ["lazy_measure", "eager_measure"])
        assert found == {"fake_ml_package": "eager_measure"}

    @pytest.mark.parametrize("module", ["falkit.hook_main", "falkit.cli"])
    def test_the_probe_runs_the_real_entry_points(self, module: str) -> None:
        assert brought_in([SRC], ["falkit.config"], [module]) == {"falkit.config": module}
