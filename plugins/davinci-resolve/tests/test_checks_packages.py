"""The doctor's look at the declared packages and the weights cache: nothing imported or hashed."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from dvrkit.checks_packages import (
    REQUIREMENTS,
    ModelLook,
    PackageLook,
    declared_packages,
    judge_packages,
    judge_weights,
    look_packages,
    look_weights,
    model_state,
    module_of,
)
from dvrkit.readings import Read, Unread
from dvrkit.report import Level
from dvrkit.weights import Model, PinnedFile

BODY = b"weights" * 10
URL = "https://huggingface.co/vendor/model/resolve/abc/"


def pinned(name: str, body: bytes = BODY) -> PinnedFile:
    return PinnedFile(name, URL + name, hashlib.sha256(body).hexdigest(), len(body))


TOY = Model("toy", "a test", "MIT", "https://example.org", "2026-11-05", (pinned("a"), pinned("b")))


def write_requirements(folder: Path, text: str) -> Path:
    path = folder / "requirements.txt"
    path.write_text(text, encoding="utf-8")
    return path


class TestDeclaredPackages:
    def test_names_come_in_file_order_without_versions_or_comments(self, tmp_path: Path) -> None:
        path = write_requirements(tmp_path, "# heading\nnumpy>=2.3\n\nPillow>=12  # pictures\n")

        assert declared_packages(path) == ("numpy", "Pillow")

    def test_a_line_that_names_no_package_is_refused(self, tmp_path: Path) -> None:
        path = write_requirements(tmp_path, "numpy\n>=2\n")

        with pytest.raises(ValueError, match="line 2 names no package"):
            declared_packages(path)

    def test_the_shipped_file_declares_the_speech_and_picture_packages(self) -> None:
        assert {"faster-whisper", "opencv-contrib-python", "jsonschema"} <= set(
            declared_packages(REQUIREMENTS)
        )

    @pytest.mark.parametrize(
        ("pip", "module"),
        [
            ("numpy", "numpy"),
            ("Pillow", "PIL"),
            ("opencv-contrib-python", "cv2"),
            ("faster-whisper", "faster_whisper"),
        ],
    )
    def test_each_pip_name_maps_to_the_module_it_installs(self, pip: str, module: str) -> None:
        assert module_of(pip) == module


class TestLookPackages:
    def test_a_found_module_gets_its_version_and_a_missing_one_none(self, tmp_path: Path) -> None:
        path = write_requirements(tmp_path, "numpy\nfaster-whisper\n")
        asked: list[str] = []

        def find_spec(module: str) -> object | None:
            asked.append(module)
            return object() if module == "numpy" else None

        looks = look_packages(find_spec, lambda pip: f"{pip}-1.0", path)

        assert looks == (
            PackageLook("numpy", "numpy", "numpy-1.0"),
            PackageLook("faster-whisper", "faster_whisper", None),
        )
        assert asked == ["numpy", "faster_whisper"]

    def test_the_real_look_finds_the_standard_library_without_importing(
        self, tmp_path: Path
    ) -> None:
        path = write_requirements(tmp_path, "json\ndvrkit-test-absent-package\n")

        looks = look_packages(path=path)

        assert [look.version is None for look in looks] == [False, True]
        assert looks[0].version == "version unknown"


class TestJudgePackages:
    def test_every_package_found_is_ok_with_the_versions(self) -> None:
        check = judge_packages(Read((PackageLook("numpy", "numpy", "2.3.5"),)))

        assert (check.name, check.level, check.detail) == ("packages", Level.OK, "numpy 2.3.5")

    def test_a_missing_one_warns_with_the_install_line_for_the_interpreter(self) -> None:
        looks = (
            PackageLook("numpy", "numpy", "2.3.5"),
            PackageLook("faster-whisper", "faster_whisper", None),
        )

        check = judge_packages(Read(looks))

        assert check.level is Level.WARN
        assert ": faster-whisper; " in check.detail
        assert check.fix is not None
        assert check.fix.endswith(f"-m pip install -r {REQUIREMENTS}")

    def test_an_unreadable_list_is_a_warning(self) -> None:
        check = judge_packages(Unread("no file"))

        assert (check.level, check.detail) == (
            Level.WARN,
            "cannot read the declared packages: no file",
        )


class TestWeights:
    def make_cache(self, root: Path, files: dict[str, bytes]) -> Path:
        folder = root / "toy"
        folder.mkdir(parents=True)
        for name, body in files.items():
            (folder / name).write_bytes(body)
        return folder

    @pytest.mark.parametrize(
        ("files", "state"),
        [
            ({}, "absent"),
            ({"a": BODY, "b": BODY}, "present"),
            ({"a": BODY}, "partly fetched (1 of 2 files)"),
            ({"a": BODY, "b": b"short"}, "b wrong size"),
        ],
        ids=["absent", "present", "partly", "wrong-size"],
    )
    def test_a_model_reads_by_the_sizes_of_its_files(
        self, tmp_path: Path, files: dict[str, bytes], state: str
    ) -> None:
        self.make_cache(tmp_path, files)

        (look,) = look_weights(tmp_path, lambda: {"toy": TOY})

        assert model_state(look) == state

    def test_a_right_size_with_other_bytes_still_reads_present_since_nothing_is_hashed(
        self, tmp_path: Path
    ) -> None:
        self.make_cache(tmp_path, {"a": BODY, "b": b"x" * len(BODY)})

        (look,) = look_weights(tmp_path, lambda: {"toy": TOY})

        assert model_state(look) == "present"

    def test_wrong_files_warn_and_name_the_folder_to_clear(self, tmp_path: Path) -> None:
        folder = self.make_cache(tmp_path, {"a": b"short"})

        check = judge_weights(Read(look_weights(tmp_path, lambda: {"toy": TOY})))

        assert (check.level, check.detail) == (Level.WARN, "toy a wrong size")
        assert check.fix == (
            f"remove the wrong files under {folder}; they are fetched again on the next use"
        )

    def test_absent_and_present_models_are_fine(self, tmp_path: Path) -> None:
        other = Model("other", "x", "MIT", "https://example.org", "2026-11-05", (pinned("c"),))
        self.make_cache(tmp_path, {"a": BODY, "b": BODY})

        looks = look_weights(tmp_path, lambda: {"toy": TOY, "other": other})
        check = judge_weights(Read(looks))

        assert (check.level, check.detail) == (
            Level.OK,
            "toy present; other absent (sizes read; each use checks the sha256)",
        )

    def test_an_unreadable_cache_is_a_warning(self) -> None:
        check = judge_weights(Unread("broken pins"))

        assert check.level is Level.WARN
        assert check.detail == "cannot look at the weights cache: broken pins"

    def test_the_shipped_pins_are_looked_at_in_the_given_folder(self, tmp_path: Path) -> None:
        looks = look_weights(tmp_path)

        assert all(isinstance(look, ModelLook) for look in looks)
        assert {model_state(look) for look in looks} == {"absent"}
