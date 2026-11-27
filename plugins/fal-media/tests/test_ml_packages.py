"""The ML packages and weights of data/ml.json, and the import that names its install line."""

from __future__ import annotations

import copy
import json
import sys
from datetime import date
from pathlib import Path

import pytest
from falkit.ml_packages import (
    ML_PATH,
    MissingPackageError,
    MlData,
    MlDataError,
    install_line,
    require,
    shipped_ml,
)

Document = dict[str, object]


@pytest.fixture
def document() -> Document:
    loaded = json.loads(ML_PATH.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def entry(document: Document, part: str, index: int) -> dict[str, object]:
    found = document[part]
    assert isinstance(found, list)
    item = found[index]
    assert isinstance(item, dict)
    return item


def data_with(module: str, pip: str = "a-missing-package", *also: Document) -> MlData:
    listed = {"module": module, "pip": pip, "for": "a test", "licence": "MIT"}
    document = {
        "schema_version": 1,
        "what": "a test",
        "packages": [listed | {"source": "a test", "read_on": "2026-11-05"}, *also],
        "weights": [
            {
                "name": "w",
                "file": "w.onnx",
                "url": "https://example.org/w.onnx",
                "sha256": "a" * 64,
                "bytes": 1,
                "module": module,
                "for": "a test",
                "licence": "MIT",
                "source": "a test",
                "read_on": "2026-11-05",
            }
        ],
    }
    return MlData.parse(document)


class TestShippedData:
    def test_it_lists_the_three_packages_every_measure_may_import(self) -> None:
        found = shipped_ml()
        assert {package.module: package.pip for package in found.required()} == {
            "numpy": "numpy",
            "cv2": "opencv-contrib-python",
            "mediapipe": "mediapipe",
        }

    def test_torch_torchaudio_and_speechbrain_are_optional_for_the_speaker_measure(self) -> None:
        found = shipped_ml()
        assert {package.module: package.pip for package in found.optional("speaker")} == {
            "torch": "torch",
            "torchaudio": "torchaudio",
            "speechbrain": "speechbrain==1.1.1",
        }
        assert {package.optional_for for package in found.packages} == {None, "speaker"}

    def test_every_weight_is_pinned_by_size_and_sha256_and_runs_on_a_listed_package(self) -> None:
        found = shipped_ml()
        assert [weight.name for weight in found.weights][:3] == [
            "yunet",
            "auraface",
            "face_landmarker",
        ]
        assert found.weight("auraface").size == 260_694_151
        assert found.weight("face_landmarker").module == "mediapipe"
        assert found.weight("yamnet").read_on == date(2026, 11, 14)
        older = [weight for weight in found.weights if weight.name != "yamnet"]
        assert all(weight.read_on == date(2026, 11, 5) for weight in older)

    def test_an_unknown_name_is_refused(self) -> None:
        with pytest.raises(MlDataError, match="'tensorflow' is not a package"):
            shipped_ml().package("tensorflow")
        with pytest.raises(MlDataError, match="'arcface' is not a weight"):
            shipped_ml().weight("arcface")


def optional(module: str, pip: str, measure: str = "speaker") -> Document:
    listed: Document = {"module": module, "pip": pip, "for": "a test", "licence": "MIT"}
    return listed | {"source": "a test", "read_on": "2026-11-05", "optional_for": measure}


class TestOptionalPackages:
    def test_a_package_without_optional_for_is_required(self) -> None:
        found = data_with("numpy", "numpy", optional("torch", "torch"))
        assert [package.module for package in found.required()] == ["numpy"]
        assert found.package("numpy").optional_for is None

    def test_the_optional_packages_of_a_measure_keep_their_order(self) -> None:
        found = data_with(
            "numpy",
            "numpy",
            optional("torch", "torch"),
            optional("other", "other", "lyrics"),
            optional("speechbrain", "speechbrain==1.1.1"),
        )
        assert [package.pip for package in found.optional("speaker")] == [
            "torch",
            "speechbrain==1.1.1",
        ]
        assert found.optional("faces") == ()

    @pytest.mark.parametrize("measure", ["", "two words", 3])
    def test_optional_for_names_a_measure_in_one_word(
        self, document: Document, measure: object
    ) -> None:
        entry(document, "packages", 0)["optional_for"] = measure
        with pytest.raises(MlDataError, match="packages/0/optional_for: must be"):
            MlData.parse(document)


class TestDataFormat:
    def test_a_weight_with_a_short_hash_is_refused(self, document: Document) -> None:
        entry(document, "weights", 0)["sha256"] = "abc"
        with pytest.raises(MlDataError, match="weights/0/sha256: must be 64 hex digits"):
            MlData.parse(document)

    @pytest.mark.parametrize("size", [0, -1, 1.5, True])
    def test_a_weight_size_must_be_a_positive_count(self, document: Document, size: object) -> None:
        entry(document, "weights", 1)["bytes"] = size
        with pytest.raises(MlDataError, match="weights/1/bytes: must be a positive whole"):
            MlData.parse(document)

    @pytest.mark.parametrize("name", ["../w.onnx", "a/b.onnx", "..", "a b.onnx"])
    def test_a_weight_file_must_be_a_plain_name(self, document: Document, name: str) -> None:
        entry(document, "weights", 0)["file"] = name
        with pytest.raises(MlDataError, match="weights/0/file: must be"):
            MlData.parse(document)

    def test_a_plain_http_address_is_refused(self, document: Document) -> None:
        entry(document, "weights", 2)["url"] = "http://storage.googleapis.com/x.task"
        with pytest.raises(MlDataError, match="weights/2/url: must be an https address"):
            MlData.parse(document)

    def test_a_weight_must_run_on_a_listed_package(self, document: Document) -> None:
        entry(document, "weights", 1)["module"] = "onnxruntime"
        with pytest.raises(MlDataError, match="weights/1/module: names no listed package"):
            MlData.parse(document)

    def test_a_package_listed_twice_is_refused(self, document: Document) -> None:
        packages = document["packages"]
        assert isinstance(packages, list)
        packages.append(copy.deepcopy(packages[0]))
        with pytest.raises(MlDataError, match="packages: repeats the module numpy"):
            MlData.parse(document)

    def test_a_missing_read_date_is_named(self, document: Document) -> None:
        del entry(document, "packages", 1)["read_on"]
        with pytest.raises(MlDataError, match="packages/1: lacks read_on"):
            MlData.parse(document)

    def test_an_unreadable_file_is_a_data_error(self, tmp_path: Path) -> None:
        broken = tmp_path / "ml.json"
        broken.write_text("{", encoding="utf-8")
        with pytest.raises(MlDataError):
            MlData.load(broken)


class TestRequire:
    def test_a_listed_package_that_imports_is_returned(self) -> None:
        assert require("json", "a test", data_with("json")) is json

    def test_a_missing_package_names_the_install_line_and_the_user_site(self) -> None:
        missing = "falkit_no_such_module"
        with pytest.raises(MissingPackageError) as raised:
            require(missing, "falkit measure faces", data_with(missing))
        message = str(raised.value)
        assert message.startswith("falkit measure faces needs the Python package a-missing-package")
        assert f"{sys.executable} -m pip install a-missing-package" in message
        assert "`pip install --user` is not seen" in message
        assert "python3 -I" in message

    def test_a_package_that_breaks_on_import_is_reported_the_same_way(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / "falkit_broken_module.py").write_text(
            "raise ImportError('libGL.so.1: cannot open shared object file')\n", encoding="utf-8"
        )
        monkeypatch.syspath_prepend(str(tmp_path))
        with pytest.raises(MissingPackageError, match=r"cannot import it: libGL\.so\.1"):
            require("falkit_broken_module", "a test", data_with("falkit_broken_module"))

    def test_a_module_inside_a_listed_package_is_imported(self) -> None:
        assert require("json.decoder", "a test", data_with("json")).__name__ == "json.decoder"

    def test_a_missing_optional_package_names_one_line_for_its_whole_measure(self) -> None:
        missing = "falkit_no_such_module"
        found = data_with(
            "json",
            "json",
            optional("falkit_no_torch", "torch"),
            optional(missing, "speechbrain==1.1.1"),
            optional("falkit_other", "other", "lyrics"),
        )
        with pytest.raises(MissingPackageError) as raised:
            require(f"{missing}.inference", "falkit measure sound --speaker", found)
        message = str(raised.value)
        assert "needs the Python package speechbrain==1.1.1" in message
        assert f"(import {missing}.inference)" in message
        assert f"{sys.executable} -m pip install torch speechbrain==1.1.1." in message

    def test_a_package_not_in_the_data_is_refused_before_any_import(self) -> None:
        with pytest.raises(MlDataError, match="'json' is not a package"):
            require("json", "a test")

    def test_a_purpose_is_required(self) -> None:
        with pytest.raises(ValueError, match="purpose"):
            require("numpy", " ")


class TestInstallLine:
    def test_it_runs_pip_of_this_interpreter(self) -> None:
        assert install_line("mediapipe") == f"{sys.executable} -m pip install mediapipe"

    def test_several_packages_go_on_one_line(self) -> None:
        assert install_line("torch", "speechbrain==1.1.1") == (
            f"{sys.executable} -m pip install torch speechbrain==1.1.1"
        )

    def test_a_line_needs_a_package(self) -> None:
        with pytest.raises(ValueError, match="at least one"):
            install_line()

    @pytest.mark.parametrize("pip", ["", "numpy; rm -rf ~"])
    def test_a_pip_name_must_be_one_word(self, pip: str) -> None:
        with pytest.raises(ValueError, match="one word"):
            install_line("numpy", pip)
