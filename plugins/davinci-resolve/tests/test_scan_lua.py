"""Lua guard scanner: the lexer, then the same rule tables as the Python scanner."""

from __future__ import annotations

import textwrap
from collections.abc import Callable
from pathlib import Path

import pytest
from dvrkit.api_classes import ApiClassTable
from dvrkit.guard_types import ScanError, ScanResult
from dvrkit.scan_lua import LuaScanner, tokenize
from dvrkit.scan_python import PythonScanner

HEADER = "local project = resolve:GetProjectManager():GetCurrentProject()\n"

Scan = Callable[[str], ScanResult]


@pytest.fixture
def scanner(table: ApiClassTable, render_roots: tuple[Path, ...], project_dir: Path) -> LuaScanner:
    return LuaScanner(table.lookup, render_roots, project_dir)


@pytest.fixture
def scan(scanner: LuaScanner) -> Scan:
    """Scan a snippet as a Resolve script; its first line is line 2, after the marker line."""

    def run(body: str) -> ScanResult:
        return scanner.scan(HEADER + textwrap.dedent(body).lstrip("\n"))

    return run


def rules(result: ScanResult) -> list[str]:
    return sorted(finding.rule for finding in result.findings)


def pairs(source: str) -> list[tuple[str, str]]:
    return [(token.kind, token.text) for token in tokenize(source)]


class TestLexer:
    def test_comments_vanish(self) -> None:
        source = "a -- line comment\n--[[ block\ncomment ]] b --[==[ x ]] still ]==] c"
        assert pairs(source) == [("name", "a"), ("name", "b"), ("name", "c")]

    def test_a_comment_marker_inside_a_string_is_text(self) -> None:
        assert pairs('x = "a -- b"') == [("name", "x"), ("op", "="), ("string", "a -- b")]

    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            ('"plain"', "plain"),
            ("'single'", "single"),
            (r'"tab\there"', "tab\there"),
            (r'"quote\"d"', 'quote"d'),
            (r'"back\\slash"', "back\\slash"),
            (r'"\68elete"', "Delete"),
            (r'"\x44elete"', "Delete"),
            (r'"\u{44}elete"', "Delete"),
            ('"a\\z   \n   b"', "ab"),
            ("[[long]]", "long"),
            ("[==[with ]] inside]==]", "with ]] inside"),
            ("[[\nfirst newline dropped]]", "first newline dropped"),
        ],
    )
    def test_strings_are_decoded(self, source: str, expected: str) -> None:
        assert pairs(source) == [("string", expected)]

    def test_numbers_do_not_swallow_neighbours(self) -> None:
        source = "t[1]:A(0x1F, 1e5, .5) .. x"
        assert [text for kind, text in pairs(source) if kind == "number"] == [
            "1",
            "0x1F",
            "1e5",
            ".5",
        ]

    def test_operators_are_grouped(self) -> None:
        assert [t for _, t in pairs("a..b ... c==d ~= e ::l::")] == [
            "a", "..", "b", "...", "c", "==", "d", "~=", "e", "::", "l", "::",
        ]  # fmt: skip

    def test_lines_are_counted_through_comments_and_strings(self) -> None:
        tokens = tokenize("a\n--[[ two\nlines ]]\nb [[x\ny]] c\n")
        assert [(t.text, t.line) for t in tokens if t.kind == "name"] == [
            ("a", 1),
            ("b", 4),
            ("c", 5),
        ]

    def test_an_unusual_character_is_an_operator(self) -> None:
        assert pairs("a @ b") == [("name", "a"), ("op", "@"), ("name", "b")]

    def test_unicode_names_are_names(self) -> None:
        assert pairs("naïve = 1")[0] == ("name", "naïve")

    @pytest.mark.parametrize(
        ("source", "message"),
        [
            ('x = "never closed', "unterminated string at line 1"),
            ('x = "line\nbreak"', "unterminated string at line 1"),
            ("x = 'ends with a backslash\\", "unterminated string"),
            ("x = [[never closed", "unterminated long bracket opened at line 1"),
            ("\n--[==[ never closed ]]", "unterminated long bracket opened at line 2"),
        ],
    )
    def test_unterminated_text_is_an_error(self, source: str, message: str) -> None:
        with pytest.raises(ScanError, match=message):
            tokenize(source)


class TestRelevance:
    def test_text_without_a_marker_is_not_scanned(self, scanner: LuaScanner) -> None:
        # DeleteFolder is banned, but other programs have a method of that name too.
        assert scanner.scan("project:DeleteFolder({})\n") == ScanResult()

    @pytest.mark.parametrize(
        "marker",
        [
            "resolve = Resolve()",
            "x = scriptapp",
            "GetProjectManager",
            "pool = project:GetMediaPool()",
        ],
    )
    def test_each_marker_makes_it_a_resolve_script(self, scanner: LuaScanner, marker: str) -> None:
        result = scanner.scan(f"{marker}\nproject:DeleteFolder({{}})\n")
        assert (result.relevant, rules(result)) == (True, ["G1"])

    def test_a_banned_call_only_the_api_has_is_a_marker_itself(self, scanner: LuaScanner) -> None:
        result = scanner.scan("pool:DeleteClips({})\n")
        assert (result.relevant, rules(result)) == (True, ["G1"])

    def test_force_scans_text_without_a_marker(self, scanner: LuaScanner) -> None:
        assert rules(scanner.scan("project:DeleteTimelines({})", force=True)) == ["G1"]

    def test_an_unterminated_script_fails_closed(self, scanner: LuaScanner) -> None:
        with pytest.raises(ScanError, match="cannot analyse the Lua script"):
            scanner.scan(HEADER + 'x = "open')

    def test_unterminated_text_without_a_marker_is_ignored(self, scanner: LuaScanner) -> None:
        assert scanner.scan('x = "open') == ScanResult()

    def test_bytes_are_a_type_error(self, scanner: LuaScanner) -> None:
        with pytest.raises(TypeError, match="must be str"):
            scanner.scan(b"Resolve()")  # type: ignore[arg-type]


class TestBannedCalls:
    @pytest.mark.parametrize(
        ("call", "rule"),
        [
            ("project:DeleteTimelines({timeline})", "G1"),
            ("pool.DeleteClips(pool, {clip})", "G1"),
            ("item:DeleteMarkerAtFrame(3)", "G1"),
            ("resolve:Quit()", "G2"),
            ("manager:CloseProject(project)", "G2"),
            ("manager:ArchiveProject(name, path)", "G2"),
            ("project:RenderWithQuickExport(preset, {})", "G2"),
            ("resolve:DisableBackgroundTasksForCurrentResolveSession()", "G2"),
            ("resolve:Fusion()", "G2"),
            ("resolve.Fusion(resolve)", "G2"),
            ("local drop = project.DeleteTimelines", "G1"),
        ],
    )
    def test_banned_call_is_denied(self, scan: Scan, call: str, rule: str) -> None:
        result = scan(call)
        assert (rules(result), result.decision) == ([rule], "deny")

    def test_the_fuscript_constructor_is_not_the_banned_call(self, scan: Scan) -> None:
        assert scan("local fu = Fusion()").findings == ()

    def test_the_message_names_the_call_the_cause_and_the_line(self, scan: Scan) -> None:
        (finding,) = scan("manager:ArchiveProject(name, path)").findings
        assert (
            finding.line,
            "ArchiveProject" in finding.message,
            "SIGSEGV" in finding.message,
        ) == (
            2,
            True,
            True,
        )

    def test_a_name_in_a_comment_or_block_comment_is_not_a_call(self, scan: Scan) -> None:
        result = scan("-- project:DeleteTimelines({})\n--[[ resolve:Quit() ]]\nproject:GetName()")
        assert result.findings == ()

    def test_findings_come_in_source_order(self, scan: Scan) -> None:
        result = scan("resolve:Quit()\nproject:GetName()\npool:DeleteClips({})")
        assert [(f.rule, f.line) for f in result.findings] == [("G2", 2), ("G1", 4)]

    def test_reads_are_clean(self, scan: Scan) -> None:
        assert scan("project:GetName()\npool:GetRootFolder()").decision is None


class TestDynamicDispatch:
    @pytest.mark.parametrize(
        "code",
        [
            "loadstring(source)()",
            "load(source)()",
            "loadfile(path)()",
            "dofile(path)",
            "require('module')",
            "getfenv(1)",
            "setfenv(1, env)",
            "_G[name](project)",
            "local env = _ENV",
            "debug.getinfo(1)",
            "package.loaded.thing = 1",
            "resolve[name](resolve)",
            "project[prefix .. 'Name'](project)",
            "handlers[index](value)",
        ],
    )
    def test_dynamic_dispatch_is_denied(self, scan: Scan, code: str) -> None:
        result = scan(code)
        assert set(rules(result)) == {"G3"}
        assert result.decision == "deny"

    @pytest.mark.parametrize(
        "code",
        [
            "local first = clips[1]",
            "local name = clips[index]:GetName()",
            "clips[1](value)",
            "project['GetName'](project)",
            "local t = { [key] = 1 }",
            "obj.load(1)",
            "local count = #items + items[#items]",
            "for i = 1, 3 do print(items[i]) end",
        ],
    )
    def test_ordinary_indexing_and_calls_are_allowed(self, scan: Scan, code: str) -> None:
        assert scan(code).findings == ()


class TestBannedStrings:
    @pytest.mark.parametrize(
        "code",
        [
            "local names = { 'DeleteClips' }",
            'local names = { "Quit" }',
            "local name = [[ArchiveProject]]",
            "local name = [==[DeleteTimelines]==]",
            "project['DeleteTimelines'](project, {})",
            'local sneaky = "\\68eleteClips"',
            "local sneaky = '\\x44eleteClips'",
            'local page = "Fusion"',
        ],
    )
    def test_a_banned_name_as_a_string_is_denied(self, scan: Scan, code: str) -> None:
        assert rules(scan(code)) == ["G4"]

    @pytest.mark.parametrize(
        "code",
        [
            "print('Quit the app')",
            "local note = 'DeleteClips is forbidden here'",
            "resolve:OpenPage('fusion')",
            "-- 'DeleteClips'",
        ],
    )
    def test_prose_comments_and_lower_case_pages_are_allowed(self, scan: Scan, code: str) -> None:
        assert scan(code).findings == ()


class TestUploads:
    @pytest.mark.parametrize(
        "code",
        [
            "project:SetRenderSettings({ EnableUpload = true })",
            "project:SetRenderSettings({ EnableUpload = flag })",
            "project:SetRenderSettings({ EnableUpload = false or flag })",
            "project:SetRenderSettings({ ['EnableUpload'] = true })",
            "settings.EnableUpload = true",
            "settings['EnableUpload'] = flag",
            "if settings.EnableUpload then end",
            "local key = 'EnableUpload'",
            "project:LoadRenderPreset('YouTube - 1080p')",
            'project:LoadRenderPreset("Vimeo - 720p")',
            "project:LoadRenderPreset('TikTok - 1080p')",
            "project:LoadRenderPreset('youtube custom')",
        ],
    )
    def test_upload_is_denied(self, scan: Scan, code: str) -> None:
        result = scan(code)
        assert (rules(result), result.decision) == (["G5"], "deny")

    @pytest.mark.parametrize(
        "code",
        [
            "project:SetRenderSettings({ EnableUpload = false })",
            "project:SetRenderSettings({ EnableUpload = false, CustomName = 'a' })",
            "project:SetRenderSettings({ ['EnableUpload'] = false })",
            "settings.EnableUpload = false\nlocal next_statement = 1",
            "settings['EnableUpload'] = false",
            "project:LoadRenderPreset('H.264 Master')",
            "project:LoadRenderPreset(name)",
        ],
    )
    def test_upload_off_and_local_presets_are_allowed(self, scan: Scan, code: str) -> None:
        assert scan(code).findings == ()

    def test_an_off_key_does_not_excuse_a_second_mention(self, scan: Scan) -> None:
        result = scan("local a = { EnableUpload = false }\nlocal b = { EnableUpload = true }")
        assert [(f.rule, f.line) for f in result.findings] == [("G5", 3)]


class TestRenderRoots:
    @pytest.mark.parametrize(
        "code",
        [
            "project:SetRenderSettings({ TargetDir = '/tmp/out' })",
            "project:SetRenderSettings({ TargetDir = 'out' })",
            "project:SetRenderSettings({ TargetDir = '/home/user/Videos/../secret' })",
            "project:SetRenderSettings({ TargetDir = '/home/user/VideosOld/a' })",
            "project:SetRenderSettings({ ['TargetDir'] = '/tmp/out' })",
            "settings.TargetDir = '/tmp/out'",
            "settings['TargetDir'] = '/tmp/out'",
        ],
    )
    def test_literal_target_outside_the_roots_is_denied(self, scan: Scan, code: str) -> None:
        result = scan(code)
        assert (rules(result), result.decision) == (["G6"], "deny")

    @pytest.mark.parametrize(
        "code",
        [
            "project:SetRenderSettings({ TargetDir = '/home/user/Videos/ClaudeRenders' })",
            "project:SetRenderSettings({ TargetDir = '/mnt/render/final' })",
            "project:SetRenderSettings({ TargetDir = out_dir })",
            "project:SetRenderSettings({ TargetDir = '/tmp/' .. name })",
            "local directory = '/tmp/out'",
        ],
    )
    def test_targets_inside_the_roots_and_computed_ones_are_allowed(
        self, scan: Scan, code: str
    ) -> None:
        assert scan(code).findings == ()

    def test_without_configured_roots_every_literal_target_is_denied(
        self, table: ApiClassTable
    ) -> None:
        bare = LuaScanner(table.lookup)
        result = bare.scan("settings.TargetDir = '/home/user/Videos'", force=True)
        assert rules(result) == ["G6"]
        assert "none configured" in result.findings[0].message


class TestProjectImports:
    @pytest.mark.parametrize(
        "code",
        [
            "manager:ImportProject('/tmp/a.drp')",
            "manager:ImportProject('/tmp/A.DRP')",
            "pool:ImportTimelineFromFile('/tmp/a.drt')",
            "pool:ImportTimelineFromFile('/tmp/look.drfx')",
            "manager:ImportProject('/work/project/../other/a.drp')",
        ],
    )
    def test_project_files_from_outside_the_project_ask(self, scan: Scan, code: str) -> None:
        result = scan(code)
        assert (rules(result), result.decision) == (["G8"], "ask")

    @pytest.mark.parametrize(
        "code",
        [
            "manager:ImportProject('/work/project/backups/a.drp')",
            "pool:ImportTimelineFromFile('/tmp/cut.otio')",
            "pool:ImportTimelineFromFile(path)",
        ],
    )
    def test_project_folder_other_formats_and_computed_paths_are_allowed(
        self, scan: Scan, code: str
    ) -> None:
        assert scan(code).findings == ()


class TestWritesAndUnknown:
    def test_writes_are_the_sorted_unique_write_calls(self, scan: Scan) -> None:
        result = scan(
            """
            project:SetSetting('a', 'b')
            pool:AddSubFolder(folder, 'n')
            project:SetSetting('c', 'd')
            """
        )
        assert result.writes == ("AddSubFolder", "SetSetting")

    def test_reads_navigation_and_plain_functions_are_not_writes(self, scan: Scan) -> None:
        result = scan(
            "resolve:OpenPage('edit')\nproject:GetName()\nmanager:SaveProject()\n"
            "SetUp()\nlocal text = string.format('%d', 1)"
        )
        assert (result.writes, result.unknown) == ((), ())

    def test_a_string_key_counts_as_the_call(self, scan: Scan) -> None:
        assert scan("project['SetSetting'](project, 'a', 'b')").writes == ("SetSetting",)

    def test_names_the_table_lacks_follow_the_prefix_rules(self, scan: Scan) -> None:
        assert scan("project:AddBrandNewThing()").writes == ("AddBrandNewThing",)

    def test_a_capitalised_name_nobody_classified_is_unknown(self, scan: Scan) -> None:
        result = scan("project:Frobnicate()")
        assert (result.writes, result.unknown) == ((), ("Frobnicate",))

    def test_prose_in_brackets_is_not_a_name(self, scan: Scan) -> None:
        assert scan("local x = labels['Some Text']").unknown == ()

    def test_constants_are_ignored(self, scan: Scan) -> None:
        assert scan("local format = resolve.EXPORT_EDL").unknown == ()


PARITY_CASES = [
    ("project.DeleteTimelines([t])", "project:DeleteTimelines({t})", "G1"),
    ("resolve.Quit()", "resolve:Quit()", "G2"),
    ("names = ['DeleteClips']", "local names = { 'DeleteClips' }", "G4"),
    ("s = {'EnableUpload': True}", "local s = { EnableUpload = true }", "G5"),
    (
        "project.LoadRenderPreset('YouTube - 720p')",
        "project:LoadRenderPreset('YouTube - 720p')",
        "G5",
    ),
    ("s = {'TargetDir': '/tmp/x'}", "local s = { TargetDir = '/tmp/x' }", "G6"),
    ("manager.ImportProject('/tmp/a.drp')", "manager:ImportProject('/tmp/a.drp')", "G8"),
]


class TestParityWithPython:
    """The same mistake gets the same rule and the same message in either language."""

    @pytest.mark.parametrize(("python", "lua", "rule"), PARITY_CASES)
    def test_both_scanners_report_the_same_rule(
        self,
        table: ApiClassTable,
        render_roots: tuple[Path, ...],
        project_dir: Path,
        python: str,
        lua: str,
        rule: str,
    ) -> None:
        from_python = PythonScanner(table.lookup, render_roots, project_dir).scan(
            python, force=True
        )
        from_lua = LuaScanner(table.lookup, render_roots, project_dir).scan(lua, force=True)
        assert (rules(from_python), rules(from_lua)) == ([rule], [rule])
        assert from_python.findings[0].message == from_lua.findings[0].message
