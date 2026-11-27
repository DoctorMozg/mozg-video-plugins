"""dvr-init detect: the doctor's checks plus the volumes, the config file and the MCP servers."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import SETUP_HOME, SETUP_PROJECT, FakeFiles
from dvrkit.errors import ResolveError
from dvrkit.guard_config import ConfigError, GuardConfig
from dvrkit.init_detect import MAX_REMOVAL, Detection, Detector
from dvrkit.init_sources import InitSources
from dvrkit.mcp_scan import McpScan, Registration
from dvrkit.report import Check, Level, Report
from dvrkit.text_files import read_optional_text

HOME = SETUP_HOME
PROJECT = SETUP_PROJECT
ENV = {"HOME": HOME}
USER_FILE = Path(HOME) / ".claude.json"
PROJECT_FILE = PROJECT / ".mcp.json"
VENDOR = "/opt/resolve/bin/ResolveMCP"
ALL_CHECKS = [
    "process",
    "ports",
    "dialog",
    "scripting",
    "project",
    "build",
    "config",
    "render-roots",
    "backup",
    "disk",
    "tools",
    "packages",
    "weights",
]

MakeSources = Callable[..., InitSources]


def servers(**named: str) -> str:
    """A Claude settings file holding stdio servers: name to the program they start."""
    entries = {name: {"type": "stdio", "command": command} for name, command in named.items()}
    return json.dumps({"mcpServers": entries})


def silent_resolve() -> Any:  # noqa: ANN401
    raise ResolveError("Resolve is not answering")


def broken_config() -> GuardConfig:
    raise ConfigError("/home/user/.config/davinci-resolve/config.json is not valid JSON")


def detect(sources: InitSources) -> Detection:
    return Detector(sources).detect()


class TestSources:
    @pytest.mark.parametrize("folder", [Path("relative/project"), Path(".")])
    def test_the_project_folder_must_be_absolute(
        self, make_sources: MakeSources, folder: Path
    ) -> None:
        sources = make_sources()
        with pytest.raises(ValueError, match=r"^project_dir must be an absolute path"):
            InitSources(sources.doctor, sources.read, sources.env, folder)

    def test_the_real_sources_read_the_environment_and_the_files_of_the_machine(self) -> None:
        sources = InitSources.system(PROJECT)
        assert sources.project_dir == PROJECT
        assert sources.read is read_optional_text
        assert sources.env is os.environ


class TestWhatItReads:
    def test_the_report_holds_the_doctors_checks_under_the_detect_title(
        self, make_sources: MakeSources
    ) -> None:
        detection = detect(make_sources())
        assert detection.report.title == "detect"
        assert [check.name for check in detection.report.checks] == ALL_CHECKS

    def test_the_media_storage_volumes_of_resolve_are_listed(
        self, make_sources: MakeSources
    ) -> None:
        assert detect(make_sources()).volumes == ("/home/user/Videos", "/mnt/render")

    def test_a_resolve_that_does_not_answer_leaves_no_volumes_and_fails_the_report(
        self, make_sources: MakeSources
    ) -> None:
        detection = detect(make_sources(connect=silent_resolve))
        assert detection.volumes == ()
        assert detection.exit_code == 1
        scripting = next(c for c in detection.report.checks if c.name == "scripting")
        assert scripting.level is Level.FAIL

    def test_the_config_file_is_the_one_the_other_tools_read(
        self, make_sources: MakeSources
    ) -> None:
        expected = Path(HOME) / ".config" / "davinci-resolve" / "config.json"
        assert detect(make_sources()).config_file == expected

    def test_xdg_config_home_moves_the_config_file(self, make_sources: MakeSources) -> None:
        sources = make_sources(env={**ENV, "XDG_CONFIG_HOME": "/xdg"})
        assert detect(sources).config_file == Path("/xdg/davinci-resolve/config.json")

    def test_it_reads_only_the_two_claude_files_and_writes_nothing(
        self, make_sources: MakeSources, claude_files: FakeFiles
    ) -> None:
        detect(make_sources())
        assert claude_files.reads == [USER_FILE, PROJECT_FILE]


class TestRegistrations:
    def test_a_registration_of_the_vendor_server_is_found(
        self, make_sources: MakeSources, claude_files: FakeFiles
    ) -> None:
        claude_files.files[USER_FILE] = servers(davinci_resolve=VENDOR, fal="npx")
        assert detect(make_sources()).scan.found == (
            Registration("user", "davinci_resolve", VENDOR, USER_FILE),
        )

    def test_only_the_vendors_program_is_looked_for(
        self, make_sources: MakeSources, claude_files: FakeFiles
    ) -> None:
        claude_files.files[USER_FILE] = servers(mine="/opt/other/StudioMCP", vendor=VENDOR)
        found = detect(make_sources()).scan.found
        assert [item.name for item in found] == ["vendor"]

    def test_a_broken_config_does_not_hide_the_registrations(
        self, make_sources: MakeSources, claude_files: FakeFiles
    ) -> None:
        claude_files.files[USER_FILE] = servers(vendor=VENDOR)
        detection = detect(make_sources(read_config=broken_config))
        assert [item.name for item in detection.scan.found] == ["vendor"]
        config = next(c for c in detection.report.checks if c.name == "config")
        assert config.level is Level.FAIL

    def test_a_file_that_cannot_be_read_is_a_problem_and_the_other_is_still_scanned(
        self, make_sources: MakeSources, claude_files: FakeFiles
    ) -> None:
        claude_files.files[USER_FILE] = "{not json"
        claude_files.files[PROJECT_FILE] = servers(shared=VENDOR)
        detection = detect(make_sources())
        assert [item.scope for item in detection.scan.found] == ["project"]
        assert len(detection.scan.problems) == 1


def sample(**changes: Any) -> Detection:  # noqa: ANN401
    """A detection with one registration and one unread file, for the text and the JSON."""
    scan = McpScan(
        (Registration("user", "davinci_resolve", VENDOR, USER_FILE),),
        ("/work/reel/.mcp.json is not valid JSON: x",),
    )
    fields: dict[str, Any] = {
        "report": Report("detect", (Check("process", Level.OK, "Resolve is running"),)),
        "volumes": ("/home/user/Videos", "/mnt/render"),
        "config_file": Path("/home/user/.config/davinci-resolve/config.json"),
        "scan": scan,
    }
    return Detection(**{**fields, **changes})


class TestText:
    def test_the_checks_come_first_and_the_extra_lines_follow_the_summary(self) -> None:
        lines = sample().render().splitlines()
        assert lines[0] == "[ok  ] process: Resolve is running"
        assert lines[1] == "detect: 1 ok, 0 warn, 0 fail, 0 skip"
        assert lines[2] == "Media Storage volumes: /home/user/Videos, /mnt/render"
        assert lines[3] == "config file: /home/user/.config/davinci-resolve/config.json"

    def test_without_volumes_it_says_why(self) -> None:
        assert "Media Storage volumes: none (Resolve did not answer)" in sample(volumes=()).render()

    def test_without_registrations_it_says_none_were_found(self) -> None:
        text = sample(scan=McpScan()).render()
        assert "MCP registrations of Resolve's server: none found" in text
        assert "claude mcp" not in text

    def test_a_registration_the_guard_watches_is_listed_and_left_alone(self) -> None:
        lines = sample().render().splitlines()
        assert lines[4] == (
            "MCP registrations of Resolve's server: 1 found; the plugin does not use them"
        )
        assert lines[5] == (
            f"  user: davinci_resolve runs {VENDOR} (in {USER_FILE}); the guard watches it"
        )
        assert lines[6].startswith("not read: ")

    def test_the_heading_counts_every_registration(self) -> None:
        found = (
            Registration("user", "davinci_resolve", VENDOR, USER_FILE),
            Registration("project", "resolve", VENDOR, PROJECT_FILE),
        )
        text = sample(scan=McpScan(found)).render()
        assert (
            "MCP registrations of Resolve's server: 2 found; the plugin does not use them" in text
        )

    def test_a_server_the_guard_does_not_watch_is_flagged_with_the_ways_out(self) -> None:
        scan = McpScan((Registration("project", "studio", VENDOR, PROJECT_FILE),))
        lines = sample(scan=scan).render().splitlines()
        assert lines[5] == (
            f"  project: studio runs {VENDOR} (in {PROJECT_FILE}); "
            'NOT watched by the guard: its name has neither "davinci" nor "resolve"'
        )
        assert lines[6] == (
            "    its tool calls pass the guard unseen; "
            'register it again under a name that contains "resolve" or "davinci", '
            "or remove it: claude mcp remove studio -s project"
        )

    def test_a_watched_name_with_control_characters_is_shown_safely(self) -> None:
        name = "davinci\x1b[31m resolve"
        scan = McpScan((Registration("user", name, VENDOR, USER_FILE),))
        text = sample(scan=scan).render()
        assert "\x1b" not in text
        assert "davinci?[31m resolve" in text
        assert "claude mcp" not in text

    def test_an_unwatched_name_with_control_characters_gets_no_removal_command(self) -> None:
        scan = McpScan((Registration("user", "studio\x1b[31m", VENDOR, USER_FILE),))
        lines = sample(scan=scan).render().splitlines()
        assert "\x1b" not in "".join(lines)
        assert "studio?[31m" in lines[5]
        assert "claude mcp remove" not in lines[6]
        assert "find it with `claude mcp list`" in lines[6]

    def test_files_that_were_not_read_are_listed(self) -> None:
        assert "not read: /work/reel/.mcp.json is not valid JSON: x" in sample().render()

    @pytest.mark.parametrize("length", [300, 5000])
    def test_a_long_name_is_cut_and_gets_no_removal_command(self, length: int) -> None:
        scan = McpScan((Registration("user", "studio" + "x" * length, VENDOR, USER_FILE),))
        lines = sample(scan=scan).render().splitlines()
        assert len(lines[5]) < 400
        assert "…" in lines[5]
        assert "claude mcp remove" not in lines[6]
        assert "claude mcp list" in lines[6]

    def test_a_long_command_is_cut(self) -> None:
        command = "/opt/" + "y" * 500 + "/ResolveMCP"
        scan = McpScan((Registration("user", "davinci", command, USER_FILE),))
        line = sample(scan=scan).render().splitlines()[5]
        assert len(line) < 400
        assert "…" in line

    def test_a_long_source_path_is_cut(self) -> None:
        scan = McpScan((Registration("user", "davinci", VENDOR, Path("/home/u/" + "y" * 500)),))
        line = sample(scan=scan).render().splitlines()[5]
        assert len(line) < 400
        assert "…" in line

    def test_a_problem_is_cut_and_shown_without_control_characters(self) -> None:
        scan = McpScan(problems=("bad\x1b[31m" + "z" * 500,))
        line = sample(scan=scan).render().splitlines()[-1]
        assert line.startswith("not read: bad?[31mzzz")
        assert line.endswith("…")
        assert len(line) < 300

    def test_a_name_the_listing_cuts_still_gets_its_whole_removal_command(self) -> None:
        name = "studio" + "x" * 144
        scan = McpScan((Registration("user", name, VENDOR, USER_FILE),))
        lines = sample(scan=scan).render().splitlines()
        assert name not in lines[5]
        assert lines[6].endswith(f"or remove it: claude mcp remove {name} -s user")

    def test_a_removal_command_that_fits_is_given_whole(self) -> None:
        scan = McpScan((Registration("local", "My  Studio", VENDOR, USER_FILE),))
        line = sample(scan=scan).render().splitlines()[6]
        assert line.endswith("or remove it: claude mcp remove 'My  Studio' -s local")

    @pytest.mark.parametrize(
        ("over", "given"), [(0, True), (1, False)], ids=["at the limit", "one past it"]
    )
    def test_a_removal_command_is_given_whole_up_to_the_limit(self, over: int, given: bool) -> None:
        bare = Registration("user", "x", VENDOR, USER_FILE).removal
        item = Registration("user", "x" * (MAX_REMOVAL - len(bare) + 1 + over), VENDOR, USER_FILE)
        line = sample(scan=McpScan((item,))).render().splitlines()[6]
        assert len(item.removal) == MAX_REMOVAL + over
        assert (item.removal in line) is given


class TestJson:
    def test_it_adds_the_findings_to_the_report(self) -> None:
        data = json.loads(sample().as_json())
        assert data["title"] == "detect"
        assert data["ok"] is True
        assert [check["name"] for check in data["checks"]] == ["process"]
        assert data["volumes"] == ["/home/user/Videos", "/mnt/render"]
        assert data["config_file"] == "/home/user/.config/davinci-resolve/config.json"
        assert data["mcp"]["problems"] == ["/work/reel/.mcp.json is not valid JSON: x"]

    def test_a_registration_carries_everything_the_text_shows(self) -> None:
        (item,) = json.loads(sample().as_json())["mcp"]["registrations"]
        assert item == {
            "scope": "user",
            "name": "davinci_resolve",
            "command": VENDOR,
            "source": str(USER_FILE),
            "watched": True,
            "removal": "claude mcp remove davinci_resolve -s user",
        }

    def test_a_server_the_guard_does_not_watch_says_so(self) -> None:
        scan = McpScan((Registration("project", "studio", VENDOR, PROJECT_FILE),))
        (item,) = json.loads(sample(scan=scan).as_json())["mcp"]["registrations"]
        assert item["watched"] is False

    def test_a_name_with_control_characters_stays_exact_in_json(self) -> None:
        name = "davinci\x1b[31m"
        scan = McpScan((Registration("user", name, VENDOR, USER_FILE),))
        (item,) = json.loads(sample(scan=scan).as_json())["mcp"]["registrations"]
        assert item["name"] == name


class TestExitCode:
    def test_it_follows_the_report(self) -> None:
        failed = Report("detect", (Check("dialog", Level.FAIL, "open"),))
        assert sample().exit_code == 0
        assert sample(report=failed).exit_code == 1
