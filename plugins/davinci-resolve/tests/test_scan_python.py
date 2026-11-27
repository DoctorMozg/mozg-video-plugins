"""Python guard scanner: one table per rule, plus the cases that tend to slip through."""

from __future__ import annotations

import textwrap
from collections.abc import Callable
from pathlib import Path

import pytest
from dvrkit.api_classes import ApiClassTable
from dvrkit.guard_types import ScanError, ScanResult
from dvrkit.scan_python import PythonScanner

HEADER = "import DaVinciResolveScript\n"

Scan = Callable[[str], ScanResult]


@pytest.fixture
def scanner(
    table: ApiClassTable, render_roots: tuple[Path, ...], project_dir: Path
) -> PythonScanner:
    return PythonScanner(table.lookup, render_roots, project_dir)


@pytest.fixture
def scan(scanner: PythonScanner) -> Scan:
    """Scan a snippet as a Resolve script; its first line is line 2, after the marker import."""

    def run(body: str) -> ScanResult:
        return scanner.scan(HEADER + textwrap.dedent(body).lstrip("\n"))

    return run


def rules(result: ScanResult) -> list[str]:
    return sorted(finding.rule for finding in result.findings)


class TestRelevance:
    def test_text_without_a_marker_is_not_scanned(self, scanner: PythonScanner) -> None:
        # DeleteFolder is banned, but other programs have a method of that name too.
        assert scanner.scan("project.DeleteFolder([])\n") == ScanResult()

    @pytest.mark.parametrize(
        "marker",
        [
            "DaVinciResolveScript",
            "scriptapp",
            "fusionscript",
            "GetProjectManager",
            "pool = project.GetMediaPool()",
            "project.AddRenderJob()",
        ],
    )
    def test_each_marker_makes_it_a_resolve_script(
        self, scanner: PythonScanner, marker: str
    ) -> None:
        result = scanner.scan(f"{marker}\nproject.DeleteFolder([])\n")
        assert result.relevant
        assert rules(result) == ["G1"]

    def test_a_banned_call_only_the_api_has_is_a_marker_itself(
        self, scanner: PythonScanner
    ) -> None:
        result = scanner.scan("def purge(pool):\n    pool.DeleteClips([])\n")
        assert (result.relevant, rules(result)) == (True, ["G1"])

    def test_force_scans_text_without_a_marker(self, scanner: PythonScanner) -> None:
        result = scanner.scan("project.DeleteTimelines([])\n", force=True)
        assert (result.relevant, rules(result)) == (True, ["G1"])

    def test_unparseable_resolve_script_is_a_scan_error(self, scanner: PythonScanner) -> None:
        with pytest.raises(ScanError, match="cannot analyse the script"):
            scanner.scan(HEADER + "def (:\n")

    def test_unparseable_text_without_a_marker_is_ignored(self, scanner: PythonScanner) -> None:
        assert scanner.scan("def (:\n") == ScanResult()

    def test_forced_text_that_does_not_parse_fails_closed(self, scanner: PythonScanner) -> None:
        with pytest.raises(ScanError):
            scanner.scan("def (:\n", force=True)

    def test_a_null_byte_fails_closed(self, scanner: PythonScanner) -> None:
        with pytest.raises(ScanError):
            scanner.scan(HEADER + "x = 1\0\n")

    def test_bytes_are_a_type_error(self, scanner: PythonScanner) -> None:
        with pytest.raises(TypeError, match="must be str"):
            scanner.scan(b"scriptapp")  # type: ignore[arg-type]


class TestBannedCalls:
    @pytest.mark.parametrize(
        ("call", "rule"),
        [
            ("project.DeleteTimelines([t])", "G1"),
            ("pool.DeleteClips([c])", "G1"),
            ("item.DeleteMarkerAtFrame(3)", "G1"),
            ("resolve.Quit()", "G2"),
            ("manager.CloseProject(project)", "G2"),
            ("manager.ArchiveProject('p', '/x')", "G2"),
            ("project.RenderWithQuickExport('H.264', {})", "G2"),
            ("resolve.DisableBackgroundTasksForCurrentResolveSession()", "G2"),
            ("resolve.Fusion()", "G2"),
        ],
    )
    def test_banned_call_is_denied(self, scan: Scan, call: str, rule: str) -> None:
        result = scan(call)
        assert rules(result) == [rule]
        assert result.decision == "deny"

    def test_the_message_names_the_call_and_the_cause(self, scan: Scan) -> None:
        (finding,) = scan("manager.ArchiveProject('p', '/x')").findings
        assert finding.line == 2
        assert "ArchiveProject" in finding.message
        assert "SIGSEGV" in finding.message

    def test_delete_tells_the_agent_to_hand_the_job_to_the_user(self, scan: Scan) -> None:
        (finding,) = scan("pool.DeleteClips([c])").findings
        assert "ask the user" in finding.message

    def test_a_reference_without_a_call_is_denied_too(self, scan: Scan) -> None:
        assert rules(scan("callback = project.DeleteTimelines")) == ["G1"]

    def test_calls_in_nested_scopes_are_found(self, scan: Scan) -> None:
        result = scan(
            """
            handlers = [lambda: project.DeleteClips([])]
            def stop():
                return resolve.Quit()
            class Cleaner:
                def run(self):
                    project.DeleteTimelines([])
            """
        )
        assert [(f.rule, f.line) for f in result.findings] == [("G1", 2), ("G2", 4), ("G1", 7)]

    def test_a_name_in_a_comment_is_not_a_call(self, scan: Scan) -> None:
        assert scan("# project.DeleteTimelines([])\nproject.GetName()").findings == ()

    def test_reads_are_clean(self, scan: Scan) -> None:
        assert scan("project.GetName()\npool.GetRootFolder()").decision is None

    def test_a_classifier_that_knows_nothing_still_bans_the_listed_names(
        self, table: ApiClassTable
    ) -> None:
        blind = PythonScanner(lambda name: None)
        assert rules(blind.scan("resolve.Quit()", force=True)) == ["G2"]

    def test_the_classifier_decides_for_names_that_are_not_listed(
        self, scanner: PythonScanner
    ) -> None:
        # DeleteBrandNewThing is in no table: the Delete prefix rule bans it.
        assert rules(scanner.scan("pool.DeleteBrandNewThing()", force=True)) == ["G1"]


class TestDynamicDispatch:
    @pytest.mark.parametrize(
        "code",
        [
            "getattr(project, name)",
            "setattr(project, name, 1)",
            "getattr(project, 'Get' + 'Name')",
            "getattr(project)",
            "getattr(*pair)",
            "getattr(project, *rest)",
            "exec(source)",
            "eval(source)",
            "compile(source, 'f', 'exec')",
            "__import__('os')",
            "import importlib",
            "from importlib import import_module",
            "import runpy",
            "import builtins",
            "from builtins import getattr",
            "operator.methodcaller('GetName')(project)",
            "operator.attrgetter('name')",
            "from operator import methodcaller",
            "from operator import attrgetter",
            "project.__getattribute__('GetName')",
            "handler = getattr",
            "run = exec",
            "functools.partial(setattr, project)",
            "__builtins__['getattr'](project, name)",
        ],
    )
    def test_dynamic_dispatch_is_denied(self, scan: Scan, code: str) -> None:
        result = scan(code)
        assert set(rules(result)) == {"G3"}
        assert result.decision == "deny"

    @pytest.mark.parametrize(
        "code",
        [
            "getattr(project, 'GetName')()",
            "setattr(label, 'text', 'x')",
            "hasattr(project, 'GetName')",
            "re.compile('[0-9]+')",
            "sorted(items, key=lambda item: item[0])",
            "import operator",
            "import subprocess, json, os",
        ],
    )
    def test_literal_and_ordinary_code_is_allowed(self, scan: Scan, code: str) -> None:
        assert scan(code).findings == ()


class TestBannedStrings:
    @pytest.mark.parametrize(
        "code",
        [
            "calls = ['DeleteClips']",
            "table = {'Quit': 1}",
            "getattr(project, 'ArchiveProject')",
            "getattr(project, 'DeleteTimelines')()",
            "page = 'Fusion'",
        ],
    )
    def test_a_banned_name_as_a_string_is_denied(self, scan: Scan, code: str) -> None:
        assert rules(scan(code)) == ["G4"]

    @pytest.mark.parametrize(
        "code",
        [
            "print('Quit the app')",
            "note = 'DeleteClips is forbidden here'",
            "resolve.OpenPage('fusion')",
            "# DeleteClips",
        ],
    )
    def test_longer_text_comments_and_lower_case_pages_are_allowed(
        self, scan: Scan, code: str
    ) -> None:
        assert scan(code).findings == ()


class TestUploads:
    @pytest.mark.parametrize(
        "code",
        [
            "project.SetRenderSettings({'EnableUpload': True})",
            "project.SetRenderSettings({'EnableUpload': flag})",
            "settings['EnableUpload'] = True",
            "settings['EnableUpload'] = flag",
            "settings['EnableUpload'] += 1",
            "settings.setdefault('EnableUpload', True)",
            "options = dict(EnableUpload=True)",
            "options = dict(EnableUpload=flag)",
            "enabled = settings.get('EnableUpload')",
            "project.LoadRenderPreset('YouTube - 1080p')",
            "project.LoadRenderPreset('Vimeo - 720p')",
            "project.LoadRenderPreset('TikTok - 1080p')",
            "project.LoadRenderPreset('VR 180/360 - YouTube VR')",
            "project.LoadRenderPreset('youtube custom')",
        ],
    )
    def test_upload_is_denied(self, scan: Scan, code: str) -> None:
        result = scan(code)
        assert rules(result) == ["G5"]
        assert result.decision == "deny"

    @pytest.mark.parametrize(
        "code",
        [
            "project.SetRenderSettings({'EnableUpload': False})",
            "project.SetRenderSettings({'EnableUpload': 0, 'TargetDir': '/mnt/render/a'})",
            "settings['EnableUpload'] = False",
            "options = dict(EnableUpload=False)",
            "project.LoadRenderPreset('H.264 Master')",
            "project.LoadRenderPreset('ProRes 422 HQ')",
            "project.LoadRenderPreset('Presentations')",
            "project.LoadRenderPreset(name)",
        ],
    )
    def test_upload_off_and_local_presets_are_allowed(self, scan: Scan, code: str) -> None:
        assert scan(code).findings == ()

    def test_an_off_key_does_not_excuse_a_second_mention(self, scan: Scan) -> None:
        result = scan(
            """
            first = {'EnableUpload': False}
            second = {'EnableUpload': True}
            """
        )
        assert [(f.rule, f.line) for f in result.findings] == [("G5", 3)]

    def test_the_preset_message_names_the_preset(self, scan: Scan) -> None:
        (finding,) = scan("project.LoadRenderPreset('YouTube - 1080p')").findings
        assert "YouTube - 1080p" in finding.message


class TestRenderRoots:
    @pytest.mark.parametrize(
        "code",
        [
            "project.SetRenderSettings({'TargetDir': '/tmp/out'})",
            "project.SetRenderSettings({'TargetDir': 'out'})",
            "project.SetRenderSettings({'TargetDir': '/home/user/Videos/../secret'})",
            "project.SetRenderSettings({'TargetDir': '/home/user/VideosOld/a'})",
            "project.SetRenderSettings({'TargetDir': ''})",
            "settings['TargetDir'] = '/tmp/out'",
            "settings: dict = {}\nsettings['TargetDir'] = '/etc'",
            "options = dict(TargetDir='/tmp/out')",
        ],
    )
    def test_literal_target_outside_the_roots_is_denied(self, scan: Scan, code: str) -> None:
        result = scan(code)
        assert rules(result) == ["G6"]
        assert result.decision == "deny"

    @pytest.mark.parametrize(
        "code",
        [
            "project.SetRenderSettings({'TargetDir': '/home/user/Videos/ClaudeRenders'})",
            "project.SetRenderSettings({'TargetDir': '/home/user/Videos'})",
            "project.SetRenderSettings({'TargetDir': '/home/user/Videos/'})",
            "project.SetRenderSettings({'TargetDir': '/home/user/Videos/a/../b'})",
            "project.SetRenderSettings({'TargetDir': '/mnt/render/final'})",
            "project.SetRenderSettings({'TargetDir': out_dir})",
            "settings['TargetDir'] = out_dir",
            "settings['TargetDir'] += 'x'",
        ],
    )
    def test_targets_inside_the_roots_and_computed_ones_are_allowed(
        self, scan: Scan, code: str
    ) -> None:
        assert scan(code).findings == ()

    def test_the_message_lists_the_allowed_roots(self, scan: Scan) -> None:
        (finding,) = scan("project.SetRenderSettings({'TargetDir': '/tmp/out'})").findings
        assert "'/tmp/out'" in finding.message
        assert "/home/user/Videos, /mnt/render" in finding.message

    def test_without_configured_roots_every_literal_target_is_denied(
        self, table: ApiClassTable
    ) -> None:
        bare = PythonScanner(table.lookup)
        result = bare.scan(
            "project.SetRenderSettings({'TargetDir': '/home/user/Videos'})", force=True
        )
        assert rules(result) == ["G6"]
        assert "none configured" in result.findings[0].message

    def test_roots_are_normalised(self, table: ApiClassTable) -> None:
        scanner = PythonScanner(table.lookup, [Path("/home/user/other/../Videos/")])
        code = "project.SetRenderSettings({'TargetDir': '/home/user/Videos/a'})"
        assert scanner.scan(code, force=True).findings == ()


class TestProjectImports:
    @pytest.mark.parametrize(
        "code",
        [
            "manager.ImportProject('/tmp/a.drp')",
            "manager.ImportProject('/tmp/A.DRP')",
            "pool.ImportTimelineFromFile('/tmp/a.drt')",
            "pool.ImportTimelineFromFile('/tmp/look.drfx')",
            "pool.ImportTimelineFromFile('/tmp/comp.setting')",
            "manager.ImportProject('a.drp')",
            "manager.ImportProject('/work/project/../other/a.drp')",
        ],
    )
    def test_project_files_from_outside_the_project_ask(self, scan: Scan, code: str) -> None:
        result = scan(code)
        assert rules(result) == ["G8"]
        assert result.decision == "ask"

    @pytest.mark.parametrize(
        "code",
        [
            "manager.ImportProject('/work/project/backups/a.drp')",
            "pool.ImportTimelineFromFile('/tmp/cut.otio')",
            "pool.ImportTimelineFromFile('/tmp/cut.edl')",
            "pool.ImportTimelineFromFile('/tmp/cut.xml')",
            "pool.ImportTimelineFromFile(path)",
            "manager.ImportProject(path_to('a.drp'))",
        ],
    )
    def test_project_folder_other_formats_and_computed_paths_are_allowed(
        self, scan: Scan, code: str
    ) -> None:
        assert scan(code).findings == ()

    def test_without_a_project_folder_every_project_file_asks(self, table: ApiClassTable) -> None:
        bare = PythonScanner(table.lookup)
        result = bare.scan("manager.ImportProject('/work/project/a.drp')", force=True)
        assert rules(result) == ["G8"]


class TestWritesAndUnknown:
    def test_writes_are_the_sorted_unique_write_calls(self, scan: Scan) -> None:
        result = scan(
            """
            project.SetSetting('a', 'b')
            pool.AddSubFolder(folder, 'n')
            project.SetSetting('c', 'd')
            """
        )
        assert result.writes == ("AddSubFolder", "SetSetting")

    def test_reads_and_navigation_are_not_writes(self, scan: Scan) -> None:
        result = scan(
            """
            resolve.OpenPage('edit')
            project.GetName()
            manager.SaveProject()
            project.SetCurrentTimeline(timeline)
            """
        )
        assert (result.writes, result.unknown) == ((), ())

    def test_a_literal_getattr_counts_as_the_call(self, scan: Scan) -> None:
        assert scan("getattr(project, 'SetSetting')('a', 'b')").writes == ("SetSetting",)

    def test_names_the_table_lacks_follow_the_prefix_rules(self, scan: Scan) -> None:
        assert scan("project.AddBrandNewThing()").writes == ("AddBrandNewThing",)

    def test_a_capitalised_name_nobody_classified_is_unknown(self, scan: Scan) -> None:
        result = scan("project.Frobnicate()")
        assert (result.writes, result.unknown) == ((), ("Frobnicate",))

    def test_lower_case_attributes_and_constants_are_ignored(self, scan: Scan) -> None:
        result = scan("os.path.join('a')\nresolve.EXPORT_EDL\nnp.float64(1)")
        assert (result.writes, result.unknown) == ((), ())


class TestDecision:
    def test_a_clean_script_has_no_decision(self, scan: Scan) -> None:
        result = scan("project.GetName()")
        assert (result.relevant, result.decision) == (True, None)

    def test_ask_alone_is_ask(self, scan: Scan) -> None:
        assert scan("manager.ImportProject('/tmp/a.drp')").decision == "ask"

    def test_deny_beats_ask(self, scan: Scan) -> None:
        result = scan("manager.ImportProject('/tmp/a.drp')\nproject.DeleteTimelines([])")
        assert (rules(result), result.decision) == (["G1", "G8"], "deny")

    def test_identical_findings_are_reported_once(self, scan: Scan) -> None:
        assert len(scan("pair = (project.DeleteClips, project.DeleteClips)").findings) == 1


class TestSyntaxCoverage:
    def test_modern_syntax_parses_and_stays_clean(self, scan: Scan) -> None:
        result = scan(
            """
            from dataclasses import dataclass

            @dataclass
            class Job:
                name: str

            async def run(project: object, jobs: list[Job]) -> list[str]:
                async with lock:
                    match jobs:
                        case [Job(name="x")]:
                            pass
                return [f"{job.name}" for job in jobs if (n := len(job.name)) > 2]

            try:
                pass
            except* ValueError:
                pass
            """
        )
        assert result.findings == ()
