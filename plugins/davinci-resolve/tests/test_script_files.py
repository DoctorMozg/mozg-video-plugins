"""Script loader: which texts reach the scanners, and how far imports are followed."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, NoReturn

import pytest
from dvrkit.guard_types import ScanError
from dvrkit.scan_bash import ScriptRef
from dvrkit.script_files import (
    INLINE,
    MAX_SCRIPT_BYTES,
    ScriptLoader,
    Source,
    read_text_file,
)

if TYPE_CHECKING:
    # pytest runs in importlib mode, where conftest is not importable by name.
    from conftest import FakeFiles

    Files = Callable[[Mapping[str, str]], FakeFiles]

MARK = "import DaVinciResolveScript\n"
CHAIN = {
    "/work/a.py": "import b\n",
    "/work/b.py": "import c\n",
    "/work/c.py": "import d\n",
    "/work/d.py": "x = 1\n",
}
PLUGIN_FILES = {
    "/plugin/src/dvrkit/__init__.py": "",
    "/plugin/src/dvrkit/session.py": MARK,
    "/plugin/src/dvrkit/names.py": "def slug(text): return text\n",
    "/plugin/src/dvrkit/ops.py": "from dvrkit.session import ResolveSession\n",
    "/plugin/src/dvrkit/doctor.py": MARK + "def main(): ...\n",
}


def loader(files: FakeFiles, **options: object) -> ScriptLoader:
    return ScriptLoader(files, cwd=Path("/work"), **options)  # type: ignore[arg-type]


def run_file(path: str) -> ScriptRef:
    return ScriptRef("python", 1, path=path)


def origins(sources: list[Source]) -> list[str]:
    return [source.origin for source in sources]


class TestPythonFiles:
    def test_a_resolve_script_is_returned_whole_and_forced(self, fake_files: Files) -> None:
        text = MARK + "print(1)\n"
        sources = loader(fake_files({"/work/run.py": text})).sources([run_file("/work/run.py")])
        assert sources == [Source("python", text, "/work/run.py", force=True)]

    def test_a_script_without_a_marker_is_left_alone(self, fake_files: Files) -> None:
        files = fake_files({"/work/run.py": "print(1)\n"})
        assert loader(files).sources([run_file("/work/run.py")]) == []

    def test_a_missing_file_gives_nothing(self, fake_files: Files) -> None:
        assert loader(fake_files({})).sources([run_file("/work/run.py")]) == []

    def test_a_relative_path_is_taken_from_the_working_directory(self, fake_files: Files) -> None:
        files = fake_files({"/work/sub/run.py": MARK, "/other/run.py": MARK})
        found = loader(files).sources([run_file("sub/../sub/run.py"), run_file("/other/run.py")])
        assert origins(found) == ["/work/sub/run.py", "/other/run.py"]

    def test_the_same_file_named_twice_is_one_source(self, fake_files: Files) -> None:
        files = fake_files({"/work/run.py": MARK})
        found = loader(files).sources([run_file("/work/run.py"), run_file("run.py")])
        assert len(found) == 1

    def test_no_programs_give_no_sources(self, fake_files: Files) -> None:
        assert loader(fake_files({})).sources([]) == []


class TestInlineCode:
    def test_inline_code_with_a_marker(self, fake_files: Files) -> None:
        ref = ScriptRef("python", 3, text=MARK)
        assert loader(fake_files({})).sources([ref]) == [Source("python", MARK, INLINE, force=True)]

    def test_inline_code_without_a_marker_is_left_alone(self, fake_files: Files) -> None:
        assert loader(fake_files({})).sources([ScriptRef("python", 1, text="print(1)")]) == []

    def test_inline_imports_start_in_the_folder_the_shell_was_in(self, fake_files: Files) -> None:
        files = fake_files({"/work/sub/helper.py": MARK, "/work/helper.py": "other = 1\n"})
        ref = ScriptRef("python", 1, text="import helper\n", base="/work/sub")
        assert origins(loader(files).sources([ref])) == [INLINE, "/work/sub/helper.py"]

    def test_without_a_base_inline_imports_start_in_the_working_directory(
        self, fake_files: Files
    ) -> None:
        files = fake_files({"/work/helper.py": MARK})
        ref = ScriptRef("python", 1, text="import helper\n")
        assert origins(loader(files).sources([ref])) == [INLINE, "/work/helper.py"]

    def test_inline_code_cannot_use_relative_imports(self, fake_files: Files) -> None:
        files = fake_files({"/work/helper.py": MARK})
        ref = ScriptRef("python", 1, text="from . import helper\n")
        assert loader(files).sources([ref]) == []


class TestImports:
    def test_the_importer_of_a_resolve_helper_is_scanned_too(self, fake_files: Files) -> None:
        files = fake_files({"/work/run.py": "import helper\n", "/work/helper.py": MARK})
        found = loader(files).sources([run_file("/work/run.py")])
        assert origins(found) == ["/work/run.py", "/work/helper.py"]
        assert all(source.force for source in found)

    def test_imports_that_never_reach_resolve_are_not_scanned(self, fake_files: Files) -> None:
        files = fake_files({"/work/run.py": "import util\n", "/work/util.py": "import json\n"})
        assert loader(files).sources([run_file("/work/run.py")]) == []

    def test_a_helper_that_does_not_reach_resolve_is_skipped_beside_one_that_does(
        self, fake_files: Files
    ) -> None:
        files = fake_files(
            {
                "/work/run.py": "import util\nimport session\n",
                "/work/util.py": "x = 1\n",
                "/work/session.py": MARK,
            }
        )
        assert origins(loader(files).sources([run_file("/work/run.py")])) == [
            "/work/run.py",
            "/work/session.py",
        ]

    def test_script_folder_comes_before_the_working_directory(self, fake_files: Files) -> None:
        files = fake_files(
            {
                "/work/sub/run.py": "import helper\n",
                "/work/sub/helper.py": MARK,
                "/work/helper.py": "unrelated = 1\n",
            }
        )
        assert origins(loader(files).sources([run_file("/work/sub/run.py")])) == [
            "/work/sub/run.py",
            "/work/sub/helper.py",
        ]

    def test_imports_inside_functions_and_try_blocks_count(self, fake_files: Files) -> None:
        nested = "def f():\n    try:\n        import helper\n    except OSError:\n        pass\n"
        files = fake_files({"/work/run.py": nested, "/work/helper.py": MARK})
        assert "/work/helper.py" in origins(loader(files).sources([run_file("/work/run.py")]))

    @pytest.mark.parametrize("marked", ["tools", "more", "top"])
    def test_relative_imports_are_followed(self, fake_files: Files, marked: str) -> None:
        contents = {"tools": "t = 1\n", "more": "m = 1\n", "top": "p = 1\n"}
        contents[marked] = MARK
        imports = "from . import tools\nfrom .more import m\nfrom .. import top\n"
        files = fake_files(
            {
                "/work/pkg/__init__.py": "",
                "/work/pkg/run.py": imports,
                "/work/pkg/tools.py": contents["tools"],
                "/work/pkg/more.py": contents["more"],
                "/work/top.py": contents["top"],
            }
        )
        found = origins(loader(files).sources([run_file("/work/pkg/run.py")]))
        assert found[0] == "/work/pkg/run.py"
        assert len(found) == 2

    @pytest.mark.parametrize(
        "statement", ["import pkg.sub", "from pkg import sub", "from pkg.sub import x"]
    )
    def test_package_imports_reach_the_submodule(self, fake_files: Files, statement: str) -> None:
        files = fake_files(
            {
                "/work/run.py": statement + "\n",
                "/work/pkg/__init__.py": "",
                "/work/pkg/sub.py": MARK,
            }
        )
        assert origins(loader(files).sources([run_file("/work/run.py")])) == [
            "/work/run.py",
            "/work/pkg/sub.py",
        ]

    def test_a_package_init_that_mentions_resolve_runs_on_import(self, fake_files: Files) -> None:
        files = fake_files(
            {
                "/work/run.py": "import pkg.sub\n",
                "/work/pkg/__init__.py": MARK,
                "/work/pkg/sub.py": "x = 1\n",
            }
        )
        found = origins(loader(files).sources([run_file("/work/run.py")]))
        assert "/work/pkg/__init__.py" in found

    def test_a_folder_without_init_is_a_namespace_package(self, fake_files: Files) -> None:
        files = fake_files({"/work/run.py": "import ns.mod\n", "/work/ns/mod.py": MARK})
        assert origins(loader(files).sources([run_file("/work/run.py")])) == [
            "/work/run.py",
            "/work/ns/mod.py",
        ]

    def test_names_that_are_not_files_are_ignored(self, fake_files: Files) -> None:
        files = fake_files({"/work/run.py": "import os, json\nfrom collections import abc\n"})
        assert loader(files).sources([run_file("/work/run.py")]) == []

    def test_cycles_do_not_loop_and_both_files_count(self, fake_files: Files) -> None:
        files = fake_files({"/work/a.py": "import b\n", "/work/b.py": "import a\n" + MARK})
        assert sorted(origins(loader(files).sources([run_file("/work/a.py")]))) == [
            "/work/a.py",
            "/work/b.py",
        ]

    def test_installed_packages_and_resolves_own_module_are_not_followed(
        self, fake_files: Files
    ) -> None:
        site = "/work/.venv/lib/python3.11/site-packages"
        scripting = "/opt/resolve/Developer/Scripting/Modules"
        files = fake_files(
            {
                "/work/run.py": "import DaVinciResolveScript\nimport lib\n",
                f"{scripting}/DaVinciResolveScript.py": "dynamic = getattr(a, b)\n",
                f"{site}/lib.py": MARK,
            }
        )
        roots = [Path(scripting), Path(site)]
        found = loader(files, roots=roots).sources([run_file("/work/run.py")])
        assert origins(found) == ["/work/run.py"]
        # Not read at all: a foreign file may be huge, and reading it could even raise.
        assert Path(f"{site}/lib.py") not in files.reads
        assert Path(f"{scripting}/DaVinciResolveScript.py") not in files.reads

    def test_a_copy_of_resolves_module_is_not_followed_wherever_it_lies(
        self, fake_files: Files
    ) -> None:
        files = fake_files(
            {
                "/work/run.py": "import DaVinciResolveScript\n",
                "/work/DaVinciResolveScript.py": "x = 1\n",
            }
        )
        loader(files).sources([run_file("/work/run.py")])
        assert Path("/work/DaVinciResolveScript.py") not in files.reads

    def test_extra_roots_are_searched_last(self, fake_files: Files) -> None:
        files = fake_files({"/work/run.py": "import lib\n", "/proj/lib.py": MARK})
        found = loader(files, roots=[Path("/proj")]).sources([run_file("/work/run.py")])
        assert origins(found) == ["/work/run.py", "/proj/lib.py"]

    def test_an_unparseable_helper_is_still_returned_when_it_mentions_resolve(
        self, fake_files: Files
    ) -> None:
        files = fake_files(
            {"/work/run.py": "import broken\n", "/work/broken.py": MARK + "def (:\n"}
        )
        found = loader(files).sources([run_file("/work/run.py")])
        assert origins(found) == ["/work/run.py", "/work/broken.py"]

    def test_an_unparseable_helper_without_a_marker_is_just_skipped(
        self, fake_files: Files
    ) -> None:
        files = fake_files(
            {"/work/run.py": MARK + "import broken\n", "/work/broken.py": "def (:\n"}
        )
        assert origins(loader(files).sources([run_file("/work/run.py")])) == ["/work/run.py"]

    def test_each_path_is_read_once(self, fake_files: Files) -> None:
        files = fake_files(
            {
                "/work/run.py": "import helper\nimport helper\nfrom helper import x\n",
                "/work/helper.py": MARK,
            }
        )
        loader(files).sources([run_file("/work/run.py"), run_file("/work/run.py")])
        assert len(files.reads) == len(set(files.reads))


class TestTrustedCode:
    """The plugin's own package: it makes importers relevant but is never scanned itself."""

    def sources(self, fake_files: Files, run: str, *refs: ScriptRef) -> list[Source]:
        files = fake_files({"/work/run.py": run, **PLUGIN_FILES})
        selected = refs or (run_file("/work/run.py"),)
        return loader(files, trusted=[Path("/plugin/src")]).sources(selected)

    def test_a_script_using_the_session_is_scanned_and_the_session_is_not(
        self, fake_files: Files
    ) -> None:
        run = "from dvrkit.session import ResolveSession\n"
        assert self.sources(fake_files, run) == [Source("python", run, "/work/run.py", force=True)]

    def test_a_trusted_helper_that_never_reaches_resolve_changes_nothing(
        self, fake_files: Files
    ) -> None:
        assert self.sources(fake_files, "from dvrkit.names import slug\n") == []

    def test_relevance_travels_through_trusted_helpers(self, fake_files: Files) -> None:
        run = "from dvrkit.ops import conform\n"
        assert origins(self.sources(fake_files, run)) == ["/work/run.py"]

    def test_the_tools_of_the_plugin_run_as_modules_are_not_scanned(
        self, fake_files: Files
    ) -> None:
        ref = ScriptRef("python", 1, module="dvrkit.doctor", base="/work")
        assert self.sources(fake_files, "pass\n", ref) == []

    def test_a_trusted_file_named_on_the_command_line_is_not_scanned(
        self, fake_files: Files
    ) -> None:
        assert self.sources(fake_files, "pass\n", run_file("/plugin/src/dvrkit/doctor.py")) == []

    def test_a_copy_of_the_package_elsewhere_is_ordinary_code(self, fake_files: Files) -> None:
        copy = {"/work/run.py": "import dvrkit\n", "/work/dvrkit.py": MARK}
        files = fake_files({**PLUGIN_FILES, **copy})
        found = loader(files, trusted=[Path("/plugin/src")]).sources([run_file("/work/run.py")])
        assert origins(found) == ["/work/run.py", "/work/dvrkit.py"]

    def test_without_trusted_roots_the_same_helper_is_scanned_like_any_other(
        self, fake_files: Files
    ) -> None:
        files = fake_files({"/work/run.py": "import session\n", "/plugin/session.py": MARK})
        found = loader(files, roots=[Path("/plugin")]).sources([run_file("/work/run.py")])
        assert origins(found) == ["/work/run.py", "/plugin/session.py"]


class TestOversizeFiles:
    @staticmethod
    def reader(texts: Mapping[str, str], big: str) -> Callable[[Path], str | None]:
        def read(path: Path) -> str | None:
            if str(path) == big:
                raise ScanError(f"{path} is too big for the guard")
            return texts.get(str(path))

        return read

    def test_a_script_too_big_to_read_stops_the_scan(self) -> None:
        read = self.reader({}, big="/work/run.py")
        with pytest.raises(ScanError, match="too big"):
            ScriptLoader(read, cwd=Path("/work")).sources([run_file("/work/run.py")])

    def test_so_does_a_helper_it_imports(self) -> None:
        read = self.reader({"/work/run.py": "import helper\n"}, big="/work/helper.py")
        with pytest.raises(ScanError, match=r"helper\.py"):
            ScriptLoader(read, cwd=Path("/work")).sources([run_file("/work/run.py")])

    def test_a_big_lua_file_stops_the_scan_too(self) -> None:
        read = self.reader({}, big="/work/a.lua")
        with pytest.raises(ScanError, match="too big"):
            ScriptLoader(read, cwd=Path("/work")).sources([ScriptRef("lua", 1, path="/work/a.lua")])


class TestImportDepth:
    def chain(self, fake_files: Files, marked: str) -> FakeFiles:
        files = dict(CHAIN)
        path = f"/work/{marked}.py"
        files[path] = files[path] + MARK
        return fake_files(files)

    @pytest.mark.parametrize(("marked", "returned"), [("a", 1), ("b", 2), ("c", 3), ("d", 0)])
    def test_two_levels_below_the_script_are_read(
        self, fake_files: Files, marked: str, returned: int
    ) -> None:
        files = self.chain(fake_files, marked)
        assert len(loader(files).sources([run_file("/work/a.py")])) == returned

    def test_the_depth_can_be_raised(self, fake_files: Files) -> None:
        files = self.chain(fake_files, "d")
        assert len(loader(files, max_depth=3).sources([run_file("/work/a.py")])) == 4

    def test_depth_zero_reads_only_the_script(self, fake_files: Files) -> None:
        files = fake_files({"/work/run.py": "import helper\n", "/work/helper.py": MARK})
        assert loader(files, max_depth=0).sources([run_file("/work/run.py")]) == []

    def test_a_negative_depth_is_rejected(self, fake_files: Files) -> None:
        with pytest.raises(ValueError, match="max_depth"):
            ScriptLoader(fake_files({}), max_depth=-1)


class TestModules:
    def test_a_module_is_found_below_the_base(self, fake_files: Files) -> None:
        files = fake_files({"/work/reel/__init__.py": "", "/work/reel/build.py": MARK})
        ref = ScriptRef("python", 1, module="reel.build", base="/work")
        assert origins(loader(files).sources([ref])) == ["/work/reel/build.py"]

    def test_a_package_is_run_through_its_main_module(self, fake_files: Files) -> None:
        files = fake_files({"/work/reel/__init__.py": "", "/work/reel/__main__.py": MARK})
        ref = ScriptRef("python", 1, module="reel", base="/work")
        assert origins(loader(files).sources([ref])) == ["/work/reel/__main__.py"]

    def test_the_working_directory_is_the_default_base(self, fake_files: Files) -> None:
        files = fake_files({"/work/tool.py": MARK})
        assert origins(loader(files).sources([ScriptRef("python", 1, module="tool")])) == [
            "/work/tool.py"
        ]

    def test_installed_modules_are_not_found(self, fake_files: Files) -> None:
        ref = ScriptRef("python", 1, module="pytest", base="/work")
        assert loader(fake_files({})).sources([ref]) == []

    def test_a_module_reaches_its_own_imports(self, fake_files: Files) -> None:
        files = fake_files({"/work/tool.py": "import session\n", "/work/session.py": MARK})
        ref = ScriptRef("python", 1, module="tool")
        assert origins(loader(files).sources([ref])) == ["/work/tool.py", "/work/session.py"]


class TestLua:
    def test_a_file_is_returned_as_is_and_not_forced(self, fake_files: Files) -> None:
        files = fake_files({"/work/a.lua": "print(1)\n"})
        ref = ScriptRef("lua", 1, path="/work/a.lua")
        assert loader(files).sources([ref]) == [Source("lua", "print(1)\n", "/work/a.lua")]

    def test_inline_text(self, fake_files: Files) -> None:
        ref = ScriptRef("lua", 1, text="print(1)")
        assert loader(fake_files({})).sources([ref]) == [Source("lua", "print(1)", INLINE)]

    def test_a_missing_file_gives_nothing(self, fake_files: Files) -> None:
        assert loader(fake_files({})).sources([ScriptRef("lua", 1, path="/work/a.lua")]) == []

    def test_a_reference_with_nothing_to_read_gives_nothing(self, fake_files: Files) -> None:
        assert loader(fake_files({})).sources([ScriptRef("lua", 1)]) == []

    def test_lua_files_do_not_follow_requires(self, fake_files: Files) -> None:
        files = fake_files({"/work/a.lua": 'require("b")\n', "/work/b.lua": "print(2)\n"})
        found = loader(files).sources([ScriptRef("lua", 1, path="/work/a.lua")])
        assert origins(found) == ["/work/a.lua"]


class TestReadTextFile:
    def test_reads_a_regular_file(self, tmp_path: Path) -> None:
        target = tmp_path / "run.py"
        target.write_text("print('é')\n", encoding="utf-8")
        assert read_text_file(target) == "print('é')\n"

    def test_a_missing_file_and_a_folder_give_none(self, tmp_path: Path) -> None:
        assert read_text_file(tmp_path / "missing.py") is None
        assert read_text_file(tmp_path) is None

    def test_a_file_over_the_limit_is_an_error_not_a_skip(self, tmp_path: Path) -> None:
        big = tmp_path / "big.py"
        big.write_bytes(b"#" * (MAX_SCRIPT_BYTES + 1))
        with pytest.raises(ScanError, match="too big"):
            read_text_file(big)

    def test_an_unreadable_file_gives_none_and_a_warning(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        locked = tmp_path / "locked.py"
        locked.write_text("x = 1\n", encoding="utf-8")

        def refuse(self: Path, *args: object, **kwargs: object) -> NoReturn:
            raise PermissionError(13, "Permission denied")

        monkeypatch.setattr(Path, "open", refuse)
        with caplog.at_level(logging.WARNING):
            assert read_text_file(locked) is None
        assert "not scanned" in caplog.text

    def test_a_file_at_the_limit_is_read(self, tmp_path: Path) -> None:
        exact = tmp_path / "exact.py"
        exact.write_bytes(b"#" * MAX_SCRIPT_BYTES)
        assert read_text_file(exact) is not None

    def test_invalid_utf8_is_replaced_instead_of_failing(self, tmp_path: Path) -> None:
        odd = tmp_path / "odd.py"
        odd.write_bytes(b"x = '\xff'\n")
        assert read_text_file(odd) == "x = '�'\n"

    def test_the_loader_reads_the_real_disk_by_default(self, tmp_path: Path) -> None:
        (tmp_path / "run.py").write_text(MARK, encoding="utf-8")
        found = ScriptLoader(cwd=tmp_path).sources([run_file("run.py")])
        assert origins(found) == [str(tmp_path / "run.py")]
