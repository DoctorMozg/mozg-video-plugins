"""What a judge reads of a package on disk: the package without its tail, and its script file."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest
from document_edits import edited
from dramakit import review_package
from dramakit.errors import DramaError
from dramakit.package_edit import PackageFile, read_package_file
from dramakit.review_package import artifact_of, script_name, script_text
from fixtures_package import WritePackage

ReadPackage = Callable[..., PackageFile]

SCRIPT_LINE_3 = (
    "Mist lies on flat water. Fishing boats rock at their moorings and nothing else moves."
)


@pytest.fixture
def read(write_package: WritePackage) -> ReadPackage:
    """The example package as written to disk, read back. `edits` and `script` are those of
    `write_package`; `rewritten` edits the file afterwards, for a script name that no script fits.
    """

    def load(
        edits: Mapping[str, object] | None = None,
        *,
        script: str | None = None,
        rewritten: Mapping[str, object] | None = None,
    ) -> PackageFile:
        path = write_package(edits, script=script)
        if rewritten:
            document = edited(json.loads(path.read_text(encoding="utf-8")), rewritten)
            path.write_text(json.dumps(document, indent=2), encoding="utf-8")
        return read_package_file(path)

    return load


class TestScriptName:
    def test_the_script_member_names_the_file(self) -> None:
        assert script_name({"script": {"file": "pier.fountain"}}) == "pier.fountain"

    @pytest.mark.parametrize(
        "document",
        [
            pytest.param({}, id="no script member"),
            pytest.param({"script": "pier.fountain"}, id="a script that is no object"),
            pytest.param({"script": {}}, id="no file"),
            pytest.param({"script": {"file": 7}}, id="a file that is no text"),
            pytest.param({"script": {"file": "  "}}, id="a blank file"),
        ],
    )
    def test_a_package_that_names_none_has_none(self, document: dict[str, object]) -> None:
        assert script_name(document) is None


class TestScriptText:
    def test_the_file_beside_the_package_is_read(
        self, read: ReadPackage, examples_dir: Path
    ) -> None:
        text = (examples_dir / "harbour-morning.fountain").read_text(encoding="utf-8")

        assert script_text(read()) == text

    def test_a_file_in_a_folder_below_the_package_is_read(self, read: ReadPackage) -> None:
        package = read({"script.file": "scripts/pier.fountain"}, script="INT. PIER - DAY\n")

        assert script_text(package) == "INT. PIER - DAY\n"

    def test_a_package_that_names_no_script_is_read_without_one(self, read: ReadPackage) -> None:
        assert script_text(read(rewritten={"script.file": None})) is None

    def test_a_script_file_that_is_not_there_yet_is_read_without_one(
        self, read: ReadPackage
    ) -> None:
        package = read()
        (package.path.parent / "harbour-morning.fountain").unlink()

        assert script_text(package) is None

    @pytest.mark.parametrize("name", ["../harbour-morning.fountain", "/etc/hostname"])
    def test_a_name_that_leaves_the_folder_of_the_package_is_refused(
        self, read: ReadPackage, name: str
    ) -> None:
        with pytest.raises(DramaError, match="not a path below the folder of the package file"):
            script_text(read(rewritten={"script.file": name}))

    def test_a_file_that_is_not_text_is_refused_with_its_place(self, read: ReadPackage) -> None:
        package = read()
        (package.path.parent / "harbour-morning.fountain").write_bytes(b"INT. PIER\n\xff\xfe\n")

        with pytest.raises(DramaError, match="is not UTF-8 text"):
            script_text(package)

    def test_a_name_that_is_a_folder_is_refused(self, read: ReadPackage) -> None:
        package = read(rewritten={"script.file": "scripts"})
        (package.path.parent / "scripts").mkdir()

        with pytest.raises(FileNotFoundError, match="is not a file"):
            script_text(package)

    def test_a_file_over_the_size_cap_is_refused(
        self, read: ReadPackage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(review_package, "MAX_SCRIPT_BYTES", 20)

        with pytest.raises(DramaError, match="is larger than 20 bytes"):
            script_text(read())


class TestArtifactOf:
    def test_the_artifact_holds_the_package_without_its_tail(self, read: ReadPackage) -> None:
        artifact = artifact_of(read())

        assert "tail" not in artifact.view
        assert artifact.view["package_id"] == "harbour-morning"

    def test_the_script_lines_are_numbered_as_a_place_counts_them(self, read: ReadPackage) -> None:
        artifact = artifact_of(read())

        assert artifact.lines[2] == SCRIPT_LINE_3

    def test_a_script_that_is_not_there_is_not_read(self, read: ReadPackage) -> None:
        artifact = artifact_of(read(rewritten={"script.file": None}))

        assert (artifact.script_read, artifact.lines) == (False, ())

    def test_the_file_is_read_as_the_judge_gets_it_not_as_the_package_was_loaded(
        self, read: ReadPackage
    ) -> None:
        package = read()
        (package.path.parent / "harbour-morning.fountain").write_text(
            "A new line.\n", encoding="utf-8"
        )

        assert artifact_of(package).lines == ("A new line.",)

    def test_the_tail_of_the_package_is_not_evidence(self, read: ReadPackage) -> None:
        tail_text = json.loads(read().path.read_text(encoding="utf-8"))["tail"]["findings"][0][
            "message"
        ]

        assert not artifact_of(read()).contains(tail_text.lower())
