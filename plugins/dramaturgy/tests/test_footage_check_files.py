"""`dramakit check --files`: the clip files of a package are looked at only when asked."""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from pathlib import Path

import pytest
from dramakit.app import main
from dramakit.cli import EXIT_FAILED, EXIT_OK
from footage_docs import Json, put_clips

WritePackage = Callable[..., Path]
RunCheck = Callable[..., tuple[int, Json]]

CLIPS = ("A001_C003.mov", "A001_C007.mov")


@pytest.fixture
def run_check(write_package: WritePackage) -> RunCheck:
    """Runs `dramakit check --json` on the kitchen example; gives the status and the report."""

    def run(*argv: str, put: tuple[str, ...] = ()) -> tuple[int, Json]:
        path = write_package(base="kitchen")
        put_clips(path.parent, *put)
        out, err = io.StringIO(), io.StringIO()
        status = main(["check", str(path), "--json", *argv], out, err)
        assert err.getvalue() == ""
        return status, dict(json.loads(out.getvalue()))

    return run


def answer_to(path: Path, *argv: str) -> str:
    out = io.StringIO()
    main(["check", str(path), *argv], out, io.StringIO())
    return out.getvalue()


def pkg_008(report: Json) -> list[Json]:
    return [finding for finding in report["findings"] if finding["rule"] == "PKG-008"]


class TestWithoutTheFlag:
    def test_the_clip_files_are_not_looked_at_and_the_check_says_so(
        self, run_check: RunCheck
    ) -> None:
        status, report = run_check()

        assert (status, pkg_008(report)) == (EXIT_OK, [])
        assert [skip["reason"] for skip in report["skipped"] if skip["rule"] == "PKG-008"] == [
            "the clip files on disk were not looked at in this run"
        ]


class TestWithTheFlag:
    def test_clip_files_that_are_not_there_are_errors(self, run_check: RunCheck) -> None:
        status, report = run_check("--files")

        assert status == EXIT_FAILED
        assert [finding["path"] for finding in pkg_008(report)] == [
            "footage[0].file",
            "footage[1].file",
        ]

    def test_clip_files_beside_the_package_pass(self, run_check: RunCheck) -> None:
        status, report = run_check("--files", "--group", "footage", put=CLIPS)

        assert (status, pkg_008(report)) == (EXIT_OK, [])
        assert "PKG-008" in [ran["rule"] for ran in report["ran"]]

    def test_one_missing_file_is_one_error(self, run_check: RunCheck) -> None:
        _, report = run_check("--files", put=CLIPS[:1])

        assert [finding["path"] for finding in pkg_008(report)] == ["footage[1].file"]

    def test_a_folder_is_not_a_clip_file(self, write_package: WritePackage) -> None:
        path = write_package(base="kitchen")
        put_clips(path.parent, CLIPS[1])
        (path.parent / CLIPS[0]).mkdir()

        findings = pkg_008(json.loads(answer_to(path, "--files", "--json")))

        assert [finding["path"] for finding in findings] == ["footage[0].file"]


class TestOtherModes:
    def test_the_flag_changes_nothing_for_a_generated_package(
        self, write_package: WritePackage
    ) -> None:
        path = write_package()

        assert answer_to(path, "--json") == answer_to(path, "--files", "--json")
