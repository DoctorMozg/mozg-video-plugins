"""Declared packages: a missing one says how to install it instead of a bare ImportError."""

from __future__ import annotations

import ast
import importlib
import json
import logging
import re
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from dvrkit.errors import ResolveError
from dvrkit.optional import MissingPackageError, pip_name, require_package

ABSENT = "dvrkit_test_absent_package"
PLUGIN = Path(__file__).resolve().parents[1]
SOURCES = PLUGIN / "src" / "dvrkit"
# Resolve ships its own scripting module; pip has nothing to install for it.
NOT_FROM_PIP = {"DaVinciResolveScript"}


@pytest.fixture
def make_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Callable[[str, str], str]]:
    """Makes an importable package whose __init__ holds the given source; gives back its name."""
    made: list[str] = []

    def make(name: str, source: str) -> str:
        (tmp_path / name).mkdir()
        (tmp_path / name / "__init__.py").write_text(source, encoding="utf-8")
        importlib.invalidate_caches()
        made.append(name)
        return name

    monkeypatch.syspath_prepend(str(tmp_path))
    yield make
    for name in made:
        sys.modules.pop(name, None)


class TestInstalledPackages:
    def test_an_installed_package_is_returned(self) -> None:
        assert require_package("json", "reading a file") is json

    def test_a_dotted_name_gives_the_submodule(self) -> None:
        assert require_package("json.tool", "pretty printing") is importlib.import_module(
            "json.tool"
        )

    def test_a_package_found_on_the_path_is_returned(
        self, make_package: Callable[[str, str], str]
    ) -> None:
        name = make_package("dvrkit_test_fine", "VALUE = 7\n")

        assert require_package(name, "a test").VALUE == 7


class TestMissingPackages:
    def test_the_message_says_what_is_missing_what_needs_it_and_how_to_install_it(self) -> None:
        with pytest.raises(MissingPackageError) as caught:
            require_package(ABSENT, "beat tracking")

        assert str(caught.value) == (
            f"{ABSENT} is not installed, but beat tracking needs it; "
            f"install it with: {sys.executable} -m pip install {ABSENT} "
            "(a --user install is not seen: the tools run python3 -I)"
        )
        assert caught.value.module == ABSENT

    def test_a_missing_faster_whisper_names_the_interpreter_and_its_pip_name(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setitem(sys.modules, "faster_whisper", None)

        with pytest.raises(MissingPackageError) as caught:
            require_package("faster_whisper", "transcription")

        assert f"{sys.executable} -m pip install faster-whisper " in str(caught.value)

    def test_it_is_an_error_of_the_toolkit_and_keeps_its_cause(self) -> None:
        with pytest.raises(ResolveError) as caught:
            require_package(ABSENT, "a test")

        assert isinstance(caught.value.__cause__, ModuleNotFoundError)

    def test_a_missing_submodule_of_an_installed_package_is_missing_too(self) -> None:
        with pytest.raises(MissingPackageError, match=r"json\.nosuchchild is not installed"):
            require_package("json.nosuchchild", "a test")

    def test_a_submodule_of_a_missing_package_is_missing_too(self) -> None:
        with pytest.raises(MissingPackageError, match=f"{ABSENT}.sub is not installed"):
            require_package(f"{ABSENT}.sub", "a test")

    def test_the_failure_is_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.INFO, logger="dvrkit.optional")

        with pytest.raises(MissingPackageError):
            require_package(ABSENT, "beat tracking")

        assert [(r.name, r.levelno, r.getMessage()) for r in caplog.records] == [
            (
                "dvrkit.optional",
                logging.ERROR,
                f"package {ABSENT} is missing; beat tracking needs it",
            )
        ]


class TestBrokenPackages:
    def test_a_package_that_lacks_a_dependency_of_its_own_is_not_called_missing(
        self, make_package: Callable[[str, str], str]
    ) -> None:
        name = make_package("dvrkit_test_needy", "import dvrkit_test_dependency_nobody_has\n")

        with pytest.raises(
            ModuleNotFoundError, match="dvrkit_test_dependency_nobody_has"
        ) as caught:
            require_package(name, "a test")

        assert not isinstance(caught.value, MissingPackageError)

    def test_a_missing_dependency_named_like_the_start_of_the_package_is_not_the_package(
        self, make_package: Callable[[str, str], str]
    ) -> None:
        name = make_package("dvrkit_zz_wide", "import dvrkit_zz\n")

        with pytest.raises(ModuleNotFoundError, match="No module named 'dvrkit_zz'") as caught:
            require_package(name, "a test")

        assert not isinstance(caught.value, MissingPackageError)

    def test_an_import_error_inside_the_package_passes_through(
        self, make_package: Callable[[str, str], str]
    ) -> None:
        name = make_package("dvrkit_test_broken", "raise ImportError('wrong binary build')\n")

        with pytest.raises(ImportError, match="wrong binary build") as caught:
            require_package(name, "a test")

        assert not isinstance(caught.value, MissingPackageError)

    def test_a_package_that_raises_something_else_is_not_hidden(
        self, make_package: Callable[[str, str], str]
    ) -> None:
        name = make_package("dvrkit_test_crashing", "raise RuntimeError('boom')\n")

        with pytest.raises(RuntimeError, match="boom"):
            require_package(name, "a test")


class TestArguments:
    @pytest.mark.parametrize("module", ["", " ", "\n\t"])
    def test_a_blank_module_name_is_refused(self, module: str) -> None:
        with pytest.raises(ValueError, match="needs a module name"):
            require_package(module, "a test")

    @pytest.mark.parametrize("purpose", ["", "  ", "\n"])
    def test_a_blank_purpose_is_refused(self, purpose: str) -> None:
        with pytest.raises(ValueError, match="what it is needed for"):
            require_package("json", purpose)


class TestPipNames:
    @pytest.mark.parametrize(
        ("module", "pip"),
        [
            ("numpy", "numpy"),
            ("scipy.ndimage", "scipy"),
            ("PIL.Image", "Pillow"),
            ("cv2", "opencv-contrib-python"),
            ("faster_whisper", "faster-whisper"),
        ],
    )
    def test_the_top_level_package_is_mapped_to_what_pip_installs(
        self, module: str, pip: str
    ) -> None:
        assert pip_name(module) == pip

    @pytest.mark.parametrize("module", ["", "  ", ".sub"])
    def test_a_name_without_a_top_level_package_is_refused(self, module: str) -> None:
        with pytest.raises(ValueError, match="needs a module name"):
            pip_name(module)


def declared() -> set[str]:
    names = set()
    for line in (PLUGIN / "requirements.txt").read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            match = re.match(r"[A-Za-z0-9][A-Za-z0-9._-]*", line)
            assert match, f"requirements.txt line {line!r} names no package"
            names.add(match.group(0).lower())
    return names


def imported_by_the_tools() -> set[str]:
    """Top-level third-party modules the sources import or hand to require_package."""
    found: set[str] = set()
    for path in SOURCES.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.If) and "TYPE_CHECKING" in ast.unparse(node.test):
                node.body = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                found.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                found.add(node.module)
            elif (
                isinstance(node, ast.Call)
                and ast.unparse(node.func).endswith("require_package")
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                found.add(node.args[0].value)
    tops = {name.partition(".")[0] for name in found}
    return {
        top
        for top in tops
        if top not in sys.stdlib_module_names and top not in {"dvrkit", "__future__"}
    } - NOT_FROM_PIP


class TestDeclaredPackages:
    def test_every_package_the_tools_import_is_declared_under_its_pip_name(self) -> None:
        missing = {pip_name(top).lower() for top in imported_by_the_tools()} - declared()

        assert not missing, f"imported but not in requirements.txt: {sorted(missing)}"

    def test_the_scan_sees_the_lazy_imports_too(self) -> None:
        assert {"numpy", "jsonschema", "faster_whisper"} <= imported_by_the_tools()
