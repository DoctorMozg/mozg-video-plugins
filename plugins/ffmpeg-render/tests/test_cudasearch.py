"""The cuBLAS search of `captions doctor`, on fake folder trees."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from ffkit import captionrun, cudasearch
from ffkit import transcribe as transcribing
from ffkit.cli import main
from ffkit.cudasearch import CublasFinder, ld_library_path_line


def library(folder: Path) -> Path:
    folder.mkdir(parents=True)
    (folder / "libcublas.so.12").write_bytes(b"")
    return folder


@pytest.fixture
def home(tmp_path: Path) -> Path:
    found = tmp_path / "home"
    found.mkdir()
    return found


def finder(home: Path, system: tuple[Path, ...] = (), **options: object) -> CublasFinder:
    options.setdefault("verify", lambda folder: True)
    return CublasFinder(home=home, system_roots=system, **options)  # type: ignore[arg-type]


class TestFinder:
    def test_a_conda_env_and_a_pip_install_under_the_home_are_found(self, home: Path) -> None:
        conda = library(home / "conda/envs/a/lib/python3.8/site-packages/nvidia/cublas/lib")
        pip = library(home / ".local/lib/python3.12/site-packages/nvidia/cublas/lib")
        usable, broken = finder(home).find()
        assert sorted(usable) == sorted([conda, pip])
        assert broken == []

    def test_system_places_are_searched_too(self, home: Path, tmp_path: Path) -> None:
        resolve = library(tmp_path / "opt/resolve/libs")
        usable, _ = finder(home, (tmp_path / "opt/resolve/libs",)).find()
        assert usable == [resolve]

    def test_a_folder_that_does_not_load_is_set_apart(self, home: Path) -> None:
        library(home / "env/lib")
        usable, broken = finder(home, verify=lambda folder: False).find()
        assert usable == []
        assert broken == [home / "env/lib"]

    def test_only_the_nvidia_package_is_entered_inside_site_packages(self, home: Path) -> None:
        library(home / "env/site-packages/other/lib")
        assert finder(home).find() == ([], [])

    def test_unrelated_hidden_folders_of_the_home_are_skipped(self, home: Path) -> None:
        library(home / ".secret/env/lib")
        assert finder(home).find() == ([], [])

    def test_the_walk_stops_at_its_depth(self, home: Path) -> None:
        deep = home.joinpath(*"abcdefghijklmn")
        library(deep)
        assert finder(home).find() == ([], [])

    def test_the_walk_stops_when_the_time_is_up(self, home: Path) -> None:
        library(home / "env/lib")
        assert finder(home, budget_s=-1.0).find() == ([], [])

    def test_the_line_keeps_the_library_path_that_is_already_set(self) -> None:
        assert ld_library_path_line(Path("/x/lib")) == (
            "LD_LIBRARY_PATH=/x/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
        )


class TestDoctor:
    @staticmethod
    def doctor(monkeypatch: pytest.MonkeyPatch, home: Path) -> str:
        monkeypatch.setattr(transcribing, "cuda_device_count", lambda: 1)
        monkeypatch.setattr(transcribing, "cuda_library_loads", lambda name="": False)
        monkeypatch.setattr("importlib.metadata.version", lambda name: "9.9")
        monkeypatch.setattr(transcribing, "need_whisper", lambda: None)
        monkeypatch.setattr(captionrun, "CublasFinder", lambda: finder(home), raising=True)
        out = io.StringIO()
        assert main(["captions", "doctor"], out, io.StringIO()) == 0
        return out.getvalue()

    def test_it_prints_the_line_to_use_when_a_library_is_found(
        self, monkeypatch: pytest.MonkeyPatch, home: Path
    ) -> None:
        folder = library(home / "env/lib")
        assert ld_library_path_line(folder) in self.doctor(monkeypatch, home)

    def test_it_says_so_when_nothing_is_found(
        self, monkeypatch: pytest.MonkeyPatch, home: Path
    ) -> None:
        assert "nothing was installed" in self.doctor(monkeypatch, home)


def test_the_child_check_fails_for_a_folder_without_the_library(tmp_path: Path) -> None:
    assert cudasearch.loads_in_child(tmp_path) is False
