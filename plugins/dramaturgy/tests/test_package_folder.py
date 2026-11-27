"""Where the files a package names may lie: beside the package file or below it."""

from __future__ import annotations

from pathlib import Path

import pytest
from dramakit.errors import DramaError
from dramakit.package_folder import path_below

PACKAGE = Path("/work/morning/package.json")


class TestPathBelow:
    @pytest.mark.parametrize(
        ("file", "lies"),
        [
            ("pier.fountain", "/work/morning/pier.fountain"),
            ("scripts/pier.fountain", "/work/morning/scripts/pier.fountain"),
            ("./pier.fountain", "/work/morning/pier.fountain"),
        ],
    )
    def test_a_relative_name_counts_from_the_folder_of_the_package_file(
        self, file: str, lies: str
    ) -> None:
        assert path_below(PACKAGE, file, "the script") == Path(lies)

    @pytest.mark.parametrize("file", ["/etc/passwd", "../pier.fountain", "scripts/../../pier"])
    def test_a_name_that_leaves_the_folder_is_refused_with_its_owner(self, file: str) -> None:
        with pytest.raises(DramaError, match=f"the script of morning is named '{file}'"):
            path_below(PACKAGE, file, "the script of morning")

    @pytest.mark.parametrize("file", ["", "  "])
    def test_a_blank_name_is_no_file(self, file: str) -> None:
        with pytest.raises(DramaError, match="the script is named by a blank text"):
            path_below(PACKAGE, file, "the script")

    def test_a_name_with_two_dots_inside_a_word_stays_inside(self) -> None:
        found = path_below(PACKAGE, "a..b.fountain", "the script")

        assert found == PACKAGE.with_name("a..b.fountain")
