"""The doctor's `ml` and `weights` lines: found by name and by stat, nothing imported or written."""

from __future__ import annotations

import sys
from collections.abc import Callable
from datetime import date
from pathlib import Path

import pytest
from fal_doctor_docs import machine, tree_state
from falkit.doctor_checks import Checkup, Probes
from falkit.doctor_finding import Finding
from falkit.doctor_ml import ml_finding, module_found, speaker_finding, weights_finding
from falkit.ml_packages import MlData, MlDataError, Package, Weight, shipped_ml

DAY = date(2026, 11, 5)


def package(module: str, pip: str, optional_for: str | None = None) -> Package:
    return Package(module, pip, "a test", "MIT", DAY, optional_for)


def weight(name: str, size: int) -> Weight:
    url = f"https://huggingface.co/acme/{name}/resolve/0123/{name}.onnx"
    return Weight(name, f"{name}.onnx", url, "a" * 64, size, "cv2", "a test", "MIT", DAY)


TOY = MlData(
    (
        package("numpy", "numpy"),
        package("cv2", "opencv-contrib-python"),
        package("torch", "torch", "speaker"),
        package("speechbrain", "speechbrain==1.1.1", "speaker"),
    ),
    (weight("small", 10), weight("large", 20)),
)


def lacking(*modules: str) -> Callable[[str], bool]:
    return lambda name: name not in modules


def put(home: Path, name: str, size: int) -> Path:
    home.mkdir(parents=True, exist_ok=True)
    path = home / name
    path.write_bytes(b"w" * size)
    return path


class TestThePackages:
    def test_all_found_is_ok_and_names_the_interpreter(self) -> None:
        found = ml_finding(shipped_ml(), lambda name: True)
        assert found.status == "ok"
        assert found.detail == (
            f"numpy, opencv-contrib-python, mediapipe found for {sys.executable}"
        )

    def test_a_missing_mediapipe_fails_with_its_install_line(self) -> None:
        found = ml_finding(shipped_ml(), lambda name: name != "mediapipe")
        assert found.status == "fail"
        assert found.detail == (
            f"mediapipe cannot be found by {sys.executable}; falkit measure needs it"
        )
        assert found.fix.startswith(f"{sys.executable} -m pip install mediapipe (")
        assert "`pip install --user` is not seen" in found.fix

    def test_each_missing_package_gets_its_own_line(self) -> None:
        found = ml_finding(TOY, lambda name: False)
        assert "numpy, opencv-contrib-python cannot be found" in found.detail
        assert found.fix.startswith(
            f"{sys.executable} -m pip install numpy; {sys.executable} -m pip install "
            "opencv-contrib-python ("
        )

    def test_a_missing_optional_package_does_not_fail_the_line(self) -> None:
        found = ml_finding(TOY, lacking("torch", "speechbrain"))
        assert found.status == "ok"
        assert found.detail == f"numpy, opencv-contrib-python found for {sys.executable}"


class TestTheSpeakerPackages:
    def test_all_found_is_ok(self) -> None:
        found = speaker_finding(TOY, lambda name: True)
        assert found.status == "ok"
        assert found.detail == f"torch, speechbrain==1.1.1 found for {sys.executable}"

    def test_one_missing_warns_and_installs_the_whole_measure_on_one_line(self) -> None:
        found = speaker_finding(TOY, lacking("speechbrain"))
        assert found.status == "warn"
        assert found.detail == (
            f"speechbrain==1.1.1 cannot be found by {sys.executable}; only falkit measure "
            "sound --speaker needs it"
        )
        assert found.fix.startswith(f"{sys.executable} -m pip install torch speechbrain==1.1.1 (")
        assert "`pip install --user` is not seen" in found.fix

    def test_data_with_no_speaker_package_is_refused(self) -> None:
        with pytest.raises(MlDataError, match="no package optional for the speaker measure"):
            speaker_finding(MlData((package("numpy", "numpy"),), TOY.weights), lambda name: True)


class TestLookingUpAModule:
    def test_a_module_on_the_path_is_found_and_not_imported(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / "falkit_doctor_probe.py").write_text("raise SystemExit(9)\n", encoding="utf-8")
        monkeypatch.syspath_prepend(str(tmp_path))
        assert module_found("falkit_doctor_probe")
        assert "falkit_doctor_probe" not in sys.modules

    def test_a_module_nowhere_is_not_found(self) -> None:
        assert not module_found("falkit_no_such_module")

    def test_the_machine_looks_up_and_never_imports(self) -> None:
        assert Probes.here().find_module is module_found


class TestTheWeights:
    def test_an_empty_cache_is_ok_and_says_what_the_first_measure_fetches(
        self, tmp_path: Path
    ) -> None:
        found = weights_finding(shipped_ml(), tmp_path / "weights")
        assert found.status == "ok"
        assert found.detail.startswith(f"0 of 9 weights in {tmp_path / 'weights'}; the first")
        assert found.detail.endswith("(358 MB)")
        assert not (tmp_path / "weights").exists()

    def test_pinned_sizes_are_ok(self, tmp_path: Path) -> None:
        put(tmp_path, "small.onnx", 10)
        put(tmp_path, "large.onnx", 20)
        assert weights_finding(TOY, tmp_path).detail == f"2 weights in {tmp_path}, sizes as pinned"

    def test_some_present_names_what_is_left(self, tmp_path: Path) -> None:
        put(tmp_path, "small.onnx", 10)
        found = weights_finding(TOY, tmp_path)
        assert found.status == "ok"
        assert found.detail.startswith("1 of 2 weights")

    def test_a_wrong_size_fails_and_names_the_file_to_remove(self, tmp_path: Path) -> None:
        path = put(tmp_path, "large.onnx", 19)
        found = weights_finding(TOY, tmp_path)
        assert found.status == "fail"
        assert found.detail == f"{path} is 19 bytes where 20 are pinned"
        assert found.fix.startswith(f"remove {path}; falkit measure fetches")

    def test_a_folder_in_the_place_of_a_weight_fails(self, tmp_path: Path) -> None:
        (tmp_path / "small.onnx").mkdir()
        assert weights_finding(TOY, tmp_path).detail.endswith("small.onnx is not a regular file")

    def test_a_left_over_part_warns(self, tmp_path: Path) -> None:
        part = put(tmp_path, "large.onnx.part", 3)
        found = weights_finding(TOY, tmp_path)
        assert found.status == "warn"
        assert found.fix == f"once no falkit measure runs, remove {part}"


class TestInTheReport:
    def finding(self, probes: Probes, check: str) -> Finding:
        return next(found for found in Checkup(probes).run() if found.check == check)

    def test_a_machine_without_mediapipe_fails_ml(self, fal_home: Path) -> None:
        probes = machine(fal_home, find_module=lacking("mediapipe"))
        assert self.finding(probes, "ml").status == "fail"

    def test_a_machine_without_torch_warns_speaker_and_passes_ml(self, fal_home: Path) -> None:
        probes = machine(fal_home, find_module=lacking("torch", "torchaudio", "speechbrain"))
        speaker = self.finding(probes, "speaker")
        assert (self.finding(probes, "ml").status, speaker.status) == ("ok", "warn")
        assert speaker.fix.startswith(
            f"{sys.executable} -m pip install torch torchaudio speechbrain==1.1.1 ("
        )

    def test_the_weights_line_reads_the_cache_of_the_environment_and_writes_nothing(
        self, fal_home: Path, tmp_path: Path
    ) -> None:
        cache = tmp_path / "xdg-cache"
        put(cache / "mozg-video" / "fal-media" / "weights", "glintr100.onnx", 7)
        before = tree_state(cache)
        probes = machine(
            fal_home, env={"FAL_MEDIA_HOME": str(fal_home), "XDG_CACHE_HOME": str(cache)}
        )
        found = self.finding(probes, "weights")
        assert found.status == "fail"
        assert "glintr100.onnx is 7 bytes where 260694151 are pinned" in found.detail
        assert tree_state(cache) == before
