"""What the check command reads of the package and script files, and hands to the checks."""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from pathlib import Path

import pytest
from dramakit.check_cli import (
    package_script_path,
    read_package_script,
    read_script_file,
    read_supplied_script,
)
from dramakit.errors import DramaError
from dramakit.package_loader import load_package
from dramakit.package_source import PackageSource, SuppliedScript, UnreadScript

WritePackage = Callable[..., Path]

SCRIPT = "INT. HARBOUR - DAWN\n\nA boat rocks.\n"
SOURCE_FILE = "source_script.txt"
SOURCE_TEXT = "A boat rocks at the pier.\n"
DIGEST = "ab" * 32
RECORDS_A_SOURCE = {"brief.source_script": {"file": SOURCE_FILE, "sha256": DIGEST}}


class TestPackageSource:
    def test_the_hash_is_that_of_the_bytes_given(self) -> None:
        source = PackageSource.of({"a": 1}, SCRIPT.encode("utf-8"))

        assert source.script_sha256 == hashlib.sha256(SCRIPT.encode("utf-8")).hexdigest()

    def test_the_document_is_kept_as_it_was_read(self) -> None:
        document = {"shots": [1, 2]}

        assert PackageSource.of(document, b"").document is document

    def test_an_empty_file_has_the_hash_of_nothing(self) -> None:
        assert PackageSource.of({}, b"").script_sha256 == hashlib.sha256(b"").hexdigest()

    @pytest.mark.parametrize("digest", ["", "abc", "A" * 64, "g" * 64, "0" * 63, "0" * 65])
    def test_a_hash_that_is_not_64_lower_case_hex_digits_is_refused(self, digest: str) -> None:
        with pytest.raises(ValueError, match="must be 64 lower-case hex digits"):
            PackageSource({}, digest)

    @pytest.mark.parametrize("script", ["text", None, 5])
    def test_a_script_that_is_not_bytes_is_refused(self, script: object) -> None:
        with pytest.raises(ValueError, match="must be given as bytes"):
            PackageSource.of({}, script)  # type: ignore[arg-type]

    def test_a_source_cannot_be_changed(self) -> None:
        source = PackageSource.of({}, b"")

        with pytest.raises(AttributeError):
            source.script_sha256 = "0" * 64  # type: ignore[misc]

    def test_a_source_has_no_supplied_script_unless_it_is_given_one(self) -> None:
        supplied = SuppliedScript(SOURCE_FILE, DIGEST, SOURCE_TEXT)

        assert (
            PackageSource.of({}, b"").supplied,
            PackageSource.of({}, b"", supplied).supplied,
        ) == (
            None,
            supplied,
        )


class TestTheSuppliedScriptRecords:
    @pytest.mark.parametrize("digest", ["", "abc", "A" * 64, "g" * 64, "0" * 63, "0" * 65])
    def test_a_supplied_script_needs_a_hash_of_64_lower_case_hex_digits(self, digest: str) -> None:
        with pytest.raises(ValueError, match="must be 64 lower-case hex digits"):
            SuppliedScript(SOURCE_FILE, digest, SOURCE_TEXT)

    def test_a_supplied_script_may_be_empty_text(self) -> None:
        assert SuppliedScript(SOURCE_FILE, DIGEST, "").text == ""

    @pytest.mark.parametrize("file", ["", "  "])
    def test_both_records_name_the_file(self, file: str) -> None:
        with pytest.raises(ValueError, match="the file of a supplied script"):
            SuppliedScript(file, DIGEST, SOURCE_TEXT)
        with pytest.raises(ValueError, match="the file of a supplied script"):
            UnreadScript(file, "not found")

    @pytest.mark.parametrize("problem", ["", "\n"])
    def test_an_unread_script_says_why(self, problem: str) -> None:
        with pytest.raises(ValueError, match="the problem with a supplied script"):
            UnreadScript(SOURCE_FILE, problem)


class TestTheScriptPath:
    def test_a_script_beside_the_package_file_is_found_in_its_folder(
        self, write_package: WritePackage
    ) -> None:
        path = write_package()

        assert (
            package_script_path(path, load_package(path))
            == path.parent / "harbour-morning.fountain"
        )

    def test_a_script_in_a_folder_below_is_found_there(self, write_package: WritePackage) -> None:
        path = write_package({"script.file": "drafts/harbour-morning.fountain"}, script=SCRIPT)

        found = package_script_path(path, load_package(path))

        assert found == path.parent / "drafts" / "harbour-morning.fountain"

    @pytest.mark.parametrize("named", ["/etc/script.fountain", "../script.fountain", "a/../../b"])
    def test_a_script_outside_the_folder_of_the_package_is_refused(
        self, write_package: WritePackage, named: str
    ) -> None:
        path = write_package({"script.file": named}, script="never read")

        with pytest.raises(DramaError, match="which is not a path below the folder"):
            package_script_path(path, load_package(path))


class TestReadingTheScriptFile:
    def test_the_script_and_the_bytes_it_was_read_from_are_given(
        self, write_package: WritePackage, examples_dir: Path
    ) -> None:
        path = write_package()

        script, data = read_script_file(path, load_package(path))

        assert data == (examples_dir / "harbour-morning.fountain").read_bytes()
        assert script.source == "harbour-morning.fountain"

    def test_the_bytes_are_those_on_disk_not_those_of_the_text(
        self, write_package: WritePackage
    ) -> None:
        path = write_package(script=SCRIPT)
        crlf = SCRIPT.replace("\n", "\r\n").encode()
        (path.parent / "harbour-morning.fountain").write_bytes(crlf)

        _, data = read_script_file(path, load_package(path))

        assert PackageSource.of({}, data).script_sha256 == hashlib.sha256(crlf).hexdigest()

    def test_the_script_alone_is_what_the_export_reads(self, write_package: WritePackage) -> None:
        path = write_package(script=SCRIPT)
        package = load_package(path)

        assert read_package_script(path, package) == read_script_file(path, package)[0]

    def test_a_script_that_is_missing_is_named_in_the_refusal(
        self, write_package: WritePackage
    ) -> None:
        path = write_package()
        package = load_package(path)
        (path.parent / "harbour-morning.fountain").unlink()

        with pytest.raises(
            DramaError, match=r"cannot read the script of harbour-morning: .*not found"
        ):
            read_script_file(path, package)

    def test_a_script_past_the_cap_is_refused(self, write_package: WritePackage) -> None:
        path = write_package()
        package = load_package(path)
        (path.parent / "harbour-morning.fountain").write_bytes(b"x" * 1_000_001)

        with pytest.raises(DramaError, match="script file is larger than 1000000 bytes"):
            read_script_file(path, package)

    def test_a_script_that_is_not_text_is_refused(self, write_package: WritePackage) -> None:
        path = write_package()
        package = load_package(path)
        (path.parent / "harbour-morning.fountain").write_bytes(b"\xff\xfe not utf-8")

        with pytest.raises(
            DramaError, match=r"cannot read the script of harbour-morning: .*not UTF-8"
        ):
            read_script_file(path, package)

    def test_a_script_named_outside_the_folder_is_refused_before_anything_is_read(
        self, write_package: WritePackage
    ) -> None:
        path = write_package({"script.file": "../script.fountain"}, script="never read")

        with pytest.raises(DramaError, match="which is not a path below the folder"):
            read_script_file(path, load_package(path))


class TestReadingTheSuppliedScript:
    def test_a_brief_that_records_none_has_nothing_to_read(
        self, write_package: WritePackage
    ) -> None:
        path = write_package()

        assert read_supplied_script(path, load_package(path)) is None

    def test_the_text_and_the_hash_of_the_bytes_on_disk_are_given(
        self, write_package: WritePackage
    ) -> None:
        path = write_package(RECORDS_A_SOURCE)
        (path.parent / SOURCE_FILE).write_text(SOURCE_TEXT, encoding="utf-8")

        read = read_supplied_script(path, load_package(path))

        assert read == SuppliedScript(
            SOURCE_FILE, hashlib.sha256(SOURCE_TEXT.encode()).hexdigest(), SOURCE_TEXT
        )

    def test_the_hash_is_that_of_the_file_whatever_its_line_ends(
        self, write_package: WritePackage
    ) -> None:
        path = write_package(RECORDS_A_SOURCE)
        crlf = SOURCE_TEXT.replace("\n", "\r\n").encode()
        (path.parent / SOURCE_FILE).write_bytes(crlf)

        read = read_supplied_script(path, load_package(path))

        assert isinstance(read, SuppliedScript)
        assert read.sha256 == hashlib.sha256(crlf).hexdigest()

    def test_a_file_in_a_folder_below_is_found_there(self, write_package: WritePackage) -> None:
        edits = {"brief.source_script": {"file": "user/script.txt", "sha256": DIGEST}}
        path = write_package(edits)
        (path.parent / "user").mkdir()
        (path.parent / "user" / "script.txt").write_text(SOURCE_TEXT, encoding="utf-8")

        read = read_supplied_script(path, load_package(path))

        assert isinstance(read, SuppliedScript)
        assert read.file == "user/script.txt"

    def test_a_missing_file_comes_back_with_the_reason_and_does_not_stop_the_command(
        self, write_package: WritePackage
    ) -> None:
        path = write_package(RECORDS_A_SOURCE)

        read = read_supplied_script(path, load_package(path))

        assert isinstance(read, UnreadScript)
        assert (read.file, "not found" in read.problem) == (SOURCE_FILE, True)

    @pytest.mark.parametrize("named", ["/etc/script.txt", "../script.txt", "a/../../b.txt"])
    def test_a_file_outside_the_folder_of_the_package_is_refused_unread(
        self, write_package: WritePackage, named: str
    ) -> None:
        path = write_package({"brief.source_script": {"file": named, "sha256": DIGEST}})

        read = read_supplied_script(path, load_package(path))

        assert isinstance(read, UnreadScript)
        assert "the supplied script of harbour-morning is named" in read.problem
        assert "which is not a path below the folder" in read.problem

    def test_a_folder_is_not_a_file(self, write_package: WritePackage) -> None:
        path = write_package(RECORDS_A_SOURCE)
        (path.parent / SOURCE_FILE).mkdir()

        read = read_supplied_script(path, load_package(path))

        assert isinstance(read, UnreadScript)
        assert "supplied script file is not a file" in read.problem

    def test_a_file_past_the_cap_is_refused(self, write_package: WritePackage) -> None:
        path = write_package(RECORDS_A_SOURCE)
        (path.parent / SOURCE_FILE).write_bytes(b"x" * 1_000_001)

        read = read_supplied_script(path, load_package(path))

        assert isinstance(read, UnreadScript)
        assert "supplied script file is larger than 1000000 bytes" in read.problem

    def test_a_file_that_is_not_text_is_refused_with_the_place_of_the_bad_byte(
        self, write_package: WritePackage
    ) -> None:
        path = write_package(RECORDS_A_SOURCE)
        (path.parent / SOURCE_FILE).write_bytes(b"A boat \xff\xfe rocks")

        read = read_supplied_script(path, load_package(path))

        assert isinstance(read, UnreadScript)
        assert "is not UTF-8 text" in read.problem
        assert "at byte 7" in read.problem

    def test_a_refusal_is_logged_as_a_warning_naming_the_package(
        self, write_package: WritePackage, caplog: pytest.LogCaptureFixture
    ) -> None:
        path = write_package(RECORDS_A_SOURCE)

        with caplog.at_level(logging.WARNING, logger="dramakit.check_cli"):
            read_supplied_script(path, load_package(path))

        assert [
            record.getMessage().startswith("the supplied script of harbour-morning cannot be read")
            for record in caplog.records
        ] == [True]
