"""The platform specs files shipped with the resolve-deliver skill match the shipped data."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from dvrkit.paths import PLUGIN_ROOT
from dvrkit.platform_specs import PlatformSpecs
from lint_skills import MAX_REFERENCE_LINES
from platform_render import FILE_NAMES, Script, loaded_script

REFERENCES = PLUGIN_ROOT / "skills" / "resolve-deliver" / "references"


@pytest.fixture(scope="module")
def script() -> Iterator[Script]:
    with loaded_script() as loaded:
        yield loaded


@pytest.fixture(scope="module")
def fresh(script: Script) -> dict[str, str]:
    return script.render(PlatformSpecs.load())


class TestShippedPlatformSpecsReference:
    def test_the_shipped_names_are_the_generated_names(self, fresh: dict[str, str]) -> None:
        shipped = sorted(path.name for path in REFERENCES.glob("platform-*.md"))

        assert shipped == sorted(FILE_NAMES)
        assert sorted(fresh) == shipped

    @pytest.mark.parametrize("name", FILE_NAMES)
    def test_text_is_the_rendering_of_the_data(self, fresh: dict[str, str], name: str) -> None:
        # Bytes, not read_text: a changed line end would pass a text comparison and fail --check.
        shipped = (REFERENCES / name).read_bytes().decode("utf-8")

        assert shipped.splitlines() == fresh[name].splitlines()
        assert shipped == fresh[name]

    @pytest.mark.parametrize("name", FILE_NAMES)
    def test_a_file_stays_within_the_line_limit_of_the_linter(
        self, fresh: dict[str, str], name: str
    ) -> None:
        assert len(fresh[name].splitlines()) <= MAX_REFERENCE_LINES

    def test_the_check_command_finds_the_set_current(self, script: Script) -> None:
        assert script.run("--check") == 0
