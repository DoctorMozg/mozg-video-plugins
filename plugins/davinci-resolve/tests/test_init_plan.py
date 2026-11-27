"""dvr-init plan: what is proposed for the guard's config and for the permission rules."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from conftest import PLUGIN_ROOT, SETUP_HOME, SETUP_PROJECT, FakeFiles
from dvrkit.doctor_cli import build_parser as doctor_parser
from dvrkit.errors import ResolveError
from dvrkit.guard_config import parse_config
from dvrkit.init_cli import build_parser as init_parser
from dvrkit.init_items import Item, Plan, State
from dvrkit.init_plan import Planner, allow_rules
from dvrkit.init_sources import InitSources

MakeSources = Callable[..., InitSources]
MakePlan = Callable[..., Plan]
ItemOf = Callable[..., Item]

HOME = Path(SETUP_HOME)
CONFIG_FILE = HOME / ".config" / "davinci-resolve" / "config.json"
LOCAL_FILE = SETUP_PROJECT / ".claude" / "settings.local.json"
PROJECT_FILE = SETUP_PROJECT / ".claude" / "settings.json"
USER_FILE = HOME / ".claude" / "settings.json"
ALLOW = [
    "Bash(dvr-doctor status *)",
    "Bash(dvr-doctor preflight *)",
    "Bash(dvr-doctor probe-build *)",
    "Bash(dvr-doctor watch *)",
    "Bash(dvr-init detect *)",
    "Bash(ffprobe *)",
]
FRESH_PERMISSIONS = {"permissions": {"allow": ALLOW}}


def silent_resolve() -> Any:  # noqa: ANN401
    raise ResolveError("Resolve is not answering")


def fails_reading(error: Exception) -> Callable[[Path], str | None]:
    def read(path: Path) -> str | None:
        raise error

    return read


@pytest.fixture
def make_plan(make_sources: MakeSources) -> MakePlan:
    """The plan for the fake machine: make_plan(scope, roots, sources=...)."""

    def make(
        scope: str = "local",
        roots: tuple[str, ...] = (),
        *,
        sources: InitSources | None = None,
    ) -> Plan:
        planner = Planner(sources or make_sources())
        return planner.plan(scope, roots)

    return make


@pytest.fixture
def item_of(make_plan: MakePlan) -> ItemOf:
    """One item of that plan: item_of("config", roots=(...))."""

    def pick(item_id: str, *args: Any, **options: Any) -> Item:  # noqa: ANN401
        found = make_plan(*args, **options).item(item_id)
        assert found is not None
        return found

    return pick


def written(item: Item) -> dict[str, Any]:
    assert item.after is not None
    loaded: dict[str, Any] = json.loads(item.after)
    return loaded


class TestScopes:
    @pytest.mark.parametrize(
        ("scope", "expected"),
        [("local", LOCAL_FILE), ("project", PROJECT_FILE), ("user", USER_FILE)],
    )
    def test_each_scope_has_its_settings_file(
        self, item_of: ItemOf, scope: str, expected: Path
    ) -> None:
        assert item_of("permissions", scope).path == expected

    def test_the_user_scope_follows_the_account_of_the_environment(
        self, item_of: ItemOf, make_sources: MakeSources
    ) -> None:
        sources = make_sources(env={"HOME": "/home/other"})
        item = item_of("permissions", "user", sources=sources)
        assert item.path == Path("/home/other/.claude/settings.json")

    @pytest.mark.parametrize("scope", ["", "global", "LOCAL", "managed"])
    def test_any_other_scope_is_refused(self, make_plan: MakePlan, scope: str) -> None:
        with pytest.raises(ValueError, match=r"^scope must be one of local, project, user"):
            make_plan(scope)

    def test_one_folder_given_as_a_bare_string_is_refused_instead_of_read_letter_by_letter(
        self, make_plan: MakePlan
    ) -> None:
        with pytest.raises(ValueError, match=r"^render_roots must be a list of folders"):
            make_plan(roots="/mnt/render")

    def test_the_plan_knows_its_scope_and_project(self, make_plan: MakePlan) -> None:
        plan = make_plan("project")
        assert (plan.scope, plan.project_dir) == ("project", SETUP_PROJECT)


class TestPermissions:
    def test_a_fresh_machine_gets_the_read_only_rules(self, item_of: ItemOf) -> None:
        item = item_of("permissions")

        assert item.state is State.CREATE
        assert written(item) == FRESH_PERMISSIONS

    def test_the_proposal_is_the_exact_text_that_would_be_written(self, item_of: ItemOf) -> None:
        expected = json.dumps(FRESH_PERMISSIONS, indent=2) + "\n"
        assert item_of("permissions").after == expected

    def test_the_users_rules_and_other_settings_stay_and_ours_follow(
        self, item_of: ItemOf, claude_files: FakeFiles
    ) -> None:
        permissions = {"deny": ["Bash(rm *)"], "allow": ["Bash(ls *)"], "ask": ["Bash(git *)"]}
        claude_files.files[LOCAL_FILE] = json.dumps(
            {"model": "opus", "permissions": permissions, "hooks": {}}
        )

        item = item_of("permissions")

        assert item.state is State.UPDATE
        data = written(item)
        assert list(data) == ["model", "permissions", "hooks"]
        assert list(data["permissions"]) == ["deny", "allow", "ask"]
        assert data["permissions"]["allow"] == ["Bash(ls *)", *ALLOW]
        assert data["permissions"]["deny"] == ["Bash(rm *)"]
        assert data["permissions"]["ask"] == ["Bash(git *)"]

    def test_only_the_rules_that_are_missing_are_added(
        self, item_of: ItemOf, claude_files: FakeFiles
    ) -> None:
        present = {"allow": [ALLOW[0], ALLOW[3]]}
        claude_files.files[LOCAL_FILE] = json.dumps({"permissions": present})

        data = written(item_of("permissions"))

        assert data["permissions"]["allow"] == [ALLOW[0], ALLOW[3], *ALLOW[1:3], *ALLOW[4:]]

    def test_a_file_that_has_everything_already_is_left_alone(
        self, item_of: ItemOf, claude_files: FakeFiles
    ) -> None:
        text = json.dumps(FRESH_PERMISSIONS)
        claude_files.files[LOCAL_FILE] = text

        item = item_of("permissions")

        assert item.state is State.SAME
        assert item.after == text
        assert item.note == "every rule is in place already"
        assert item.digest is None

    def test_the_deny_list_is_neither_read_nor_written(
        self, item_of: ItemOf, claude_files: FakeFiles
    ) -> None:
        claude_files.files[LOCAL_FILE] = json.dumps({"permissions": {"deny": {"not": "a list"}}})

        item = item_of("permissions")

        assert item.state is State.UPDATE
        assert written(item)["permissions"] == {"deny": {"not": "a list"}, "allow": ALLOW}

    def test_the_title_says_what_the_rules_are_for(self, item_of: ItemOf) -> None:
        assert item_of("permissions").title == "Read-only checks run without a prompt"

    def test_a_blank_settings_file_counts_as_an_empty_one_and_is_updated(
        self, item_of: ItemOf, claude_files: FakeFiles
    ) -> None:
        claude_files.files[LOCAL_FILE] = "  \n"

        item = item_of("permissions")

        assert (item.state, item.before) == (State.UPDATE, "  \n")
        assert written(item) == FRESH_PERMISSIONS

    def test_every_scope_gets_the_same_rules_in_its_own_file(self, item_of: ItemOf) -> None:
        assert written(item_of("permissions", "user")) == written(item_of("permissions", "local"))


class TestWhatTheRulesAllow:
    def test_the_rules_the_tool_adds_are_the_listed_ones(self) -> None:
        assert allow_rules() == ALLOW

    def test_no_rule_is_about_an_mcp_tool(self) -> None:
        assert [rule for rule in allow_rules() if "mcp__" in rule] == []

    def test_every_command_rule_names_a_wrapper_and_a_subcommand_that_exist(self) -> None:
        parsers = {"dvr-doctor": doctor_parser(), "dvr-init": init_parser()}
        rules = [rule for rule in ALLOW if rule.startswith("Bash(")]
        assert rules
        for rule in rules:
            match = re.fullmatch(r"Bash\((.+) \*\)", rule)
            assert match is not None
            program, *subcommand = match.group(1).split()
            if program == "ffprobe":
                continue
            assert os.access(PLUGIN_ROOT / "bin" / program, os.X_OK)
            parsers[program].parse_args(subcommand)

    def test_a_backup_or_a_recovery_is_never_allowed_without_a_prompt(self) -> None:
        assert not [rule for rule in ALLOW if "dvr-backup" in rule or "recover" in rule]


class TestConfig:
    def test_without_a_render_folder_nothing_is_proposed_and_resolve_is_not_asked(
        self, item_of: ItemOf, make_sources: MakeSources
    ) -> None:
        asked: list[int] = []

        def connect() -> Any:  # noqa: ANN401
            asked.append(1)
            return silent_resolve()

        item = item_of("config", sources=make_sources(connect=connect))

        assert item.state is State.SAME
        assert (item.before, item.after) == (None, None)
        assert "no render folder was chosen" in item.note
        assert asked == []

    def test_without_a_render_folder_an_existing_config_is_left_as_it_is(
        self, item_of: ItemOf, claude_files: FakeFiles
    ) -> None:
        text = '{"render_roots": ["/mnt/render"], "backup_max_age_minutes": 5}'
        claude_files.files[CONFIG_FILE] = text

        item = item_of("config")

        assert (item.state, item.after) == (State.SAME, text)

    def test_a_fresh_machine_gets_a_config_with_the_chosen_folder(self, item_of: ItemOf) -> None:
        item = item_of("config", roots=("/mnt/render/reels",))

        assert item.state is State.CREATE
        assert item.path == CONFIG_FILE
        assert written(item) == {"render_roots": ["/mnt/render/reels"]}

    @pytest.mark.parametrize(
        ("given", "stored"),
        [
            ("/mnt/render", "/mnt/render"),
            ("/mnt/render/", "/mnt/render"),
            ("/mnt/render/../render/out", "/mnt/render/out"),
            ("~/Videos/Renders", "/home/user/Videos/Renders"),
            ("/home/user/Videos", "/home/user/Videos"),
        ],
    )
    def test_a_folder_is_stored_as_the_absolute_path_the_guard_will_compare(
        self, item_of: ItemOf, given: str, stored: str
    ) -> None:
        assert written(item_of("config", roots=(given,))) == {"render_roots": [stored]}

    def test_several_folders_keep_the_order_and_drop_a_repeat(self, item_of: ItemOf) -> None:
        roots = ("/mnt/render/b", "/home/user/Videos/a", "/mnt/render/b/")
        item = item_of("config", roots=roots)
        assert written(item) == {"render_roots": ["/mnt/render/b", "/home/user/Videos/a"]}

    def test_what_is_written_loads_as_a_guard_config(self, item_of: ItemOf) -> None:
        item = item_of("config", roots=("~/Videos/Renders", "/mnt/render"))
        config = parse_config(written(item), CONFIG_FILE, {"HOME": SETUP_HOME})
        assert config.render_roots == (Path("/home/user/Videos/Renders"), Path("/mnt/render"))

    def test_an_existing_config_keeps_its_folders_as_written_and_its_other_keys(
        self, item_of: ItemOf, claude_files: FakeFiles
    ) -> None:
        claude_files.files[CONFIG_FILE] = json.dumps(
            {"backup_max_age_minutes": 5, "render_roots": ["~/Videos/old"], "note": "mine"}
        )

        item = item_of("config", roots=("/mnt/render",))

        assert item.state is State.UPDATE
        assert written(item) == {
            "backup_max_age_minutes": 5,
            "render_roots": ["~/Videos/old", "/mnt/render"],
            "note": "mine",
        }

    def test_a_folder_that_is_there_already_under_another_spelling_is_not_added(
        self, item_of: ItemOf, claude_files: FakeFiles
    ) -> None:
        claude_files.files[CONFIG_FILE] = json.dumps({"render_roots": ["~/Videos/Renders"]})

        item = item_of("config", roots=("/home/user/Videos/Renders/",))

        assert item.state is State.SAME
        assert "every chosen folder is allowed already" in item.note

    def test_a_folder_under_an_allowed_one_is_allowed_already_as_the_guard_reads_it(
        self, item_of: ItemOf, claude_files: FakeFiles
    ) -> None:
        claude_files.files[CONFIG_FILE] = json.dumps({"render_roots": ["/mnt/render"]})

        item = item_of("config", roots=("/mnt/render/reels",))

        assert item.state is State.SAME
        assert "every chosen folder is allowed already" in item.note

    def test_a_folder_above_an_allowed_one_widens_the_config_and_is_added(
        self, item_of: ItemOf, claude_files: FakeFiles
    ) -> None:
        claude_files.files[CONFIG_FILE] = json.dumps({"render_roots": ["/mnt/render/reels"]})

        item = item_of("config", roots=("/mnt/render",))

        assert written(item) == {"render_roots": ["/mnt/render/reels", "/mnt/render"]}

    def test_a_folder_under_another_one_of_the_same_request_is_left_out(
        self, item_of: ItemOf
    ) -> None:
        item = item_of("config", roots=("/mnt/render", "/mnt/render/reels"))
        assert written(item) == {"render_roots": ["/mnt/render"]}

    def test_a_folder_that_was_allowed_before_is_not_held_to_the_volumes_again(
        self, item_of: ItemOf, claude_files: FakeFiles
    ) -> None:
        claude_files.files[CONFIG_FILE] = json.dumps({"render_roots": ["/tmp/old"]})

        item = item_of("config", roots=("/mnt/render",))

        assert written(item) == {"render_roots": ["/tmp/old", "/mnt/render"]}

    def test_resolve_is_not_asked_for_volumes_when_nothing_is_to_be_added(
        self, item_of: ItemOf, claude_files: FakeFiles, make_sources: MakeSources
    ) -> None:
        claude_files.files[CONFIG_FILE] = json.dumps({"render_roots": ["/mnt/render"]})

        item = item_of(
            "config", roots=("/mnt/render",), sources=make_sources(connect=silent_resolve)
        )

        assert item.state is State.SAME

    @pytest.mark.parametrize("given", ["/mnt/render", "/mnt/render/reels", "/home/user/Videos/x/y"])
    def test_a_volume_and_whatever_lies_under_it_is_allowed(
        self, item_of: ItemOf, given: str
    ) -> None:
        assert item_of("config", roots=(given,)).state is State.CREATE

    @pytest.mark.parametrize(
        "given", ["/tmp/renders", "/mnt/render2", "/mnt", "/home/user/Videos/../x"]
    )
    def test_a_folder_outside_every_volume_is_blocked_because_resolve_would_open_a_dialog(
        self, item_of: ItemOf, given: str
    ) -> None:
        item = item_of("config", roots=(given,))

        assert item.state is State.BLOCKED
        assert "outside Resolve's Media Storage volumes (/home/user/Videos, /mnt/render)" in (
            item.note
        )
        assert "blocking dialog" in item.note

    def test_a_resolve_that_does_not_answer_blocks_the_folders_it_cannot_check(
        self, item_of: ItemOf, make_sources: MakeSources
    ) -> None:
        sources = make_sources(connect=silent_resolve)

        item = item_of("config", roots=("/mnt/render",), sources=sources)

        assert item.state is State.BLOCKED
        assert "Media Storage volumes are unknown" in item.note

    @pytest.mark.parametrize(
        ("roots", "problem"),
        [
            (("relative/dir",), "render_roots[0] must be an absolute path"),
            (("/mnt/render", "videos"), "render_roots[1] must be an absolute path"),
            (("/",), "render_roots[0] must not be the root of the file system"),
            (("",), "render_roots[0] must be a non-empty string"),
        ],
    )
    def test_a_folder_the_guard_would_refuse_is_blocked_with_the_guards_own_words(
        self, item_of: ItemOf, roots: tuple[str, ...], problem: str
    ) -> None:
        item = item_of("config", roots=roots)

        assert item.state is State.BLOCKED
        assert f"{CONFIG_FILE}: {problem}" in item.note

    @pytest.mark.parametrize(
        "text",
        [
            '{"backup_max_age_minutes": 0}',
            '{"render_roots": "/mnt/render"}',
            '{"backup_dir": "relative"}',
            "{not json",
            "[]",
            '{"a": 1, "a": 2}',
        ],
    )
    def test_a_config_the_guard_already_rejects_is_not_touched(
        self, item_of: ItemOf, claude_files: FakeFiles, text: str
    ) -> None:
        claude_files.files[CONFIG_FILE] = text

        item = item_of("config", roots=("/mnt/render",))

        assert item.state is State.BLOCKED
        assert str(CONFIG_FILE) in item.note

    def test_a_config_the_guard_would_reject_is_never_proposed(
        self, item_of: ItemOf, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        broken = {"render_roots": ["relative"]}
        monkeypatch.setattr("dvrkit.init_plan.append_missing", lambda *args, **kwargs: broken)

        item = item_of("config", roots=("/mnt/render",))

        assert item.state is State.BLOCKED
        assert f"{CONFIG_FILE}: render_roots[0] must be an absolute path" in item.note

    def test_a_broken_config_is_reported_even_when_no_folder_was_chosen(
        self, item_of: ItemOf, claude_files: FakeFiles
    ) -> None:
        claude_files.files[CONFIG_FILE] = '{"backup_max_age_minutes": 0}'

        item = item_of("config")

        assert item.state is State.BLOCKED
        assert f"{CONFIG_FILE}: backup_max_age_minutes must be above 0" in item.note

    def test_a_blank_config_file_counts_as_an_empty_one_and_is_updated(
        self, item_of: ItemOf, claude_files: FakeFiles
    ) -> None:
        claude_files.files[CONFIG_FILE] = "\n"

        item = item_of("config", roots=("/mnt/render",))

        assert (item.state, item.before) == (State.UPDATE, "\n")
        assert written(item) == {"render_roots": ["/mnt/render"]}

    def test_an_unreadable_config_is_blocked_with_the_reason(
        self, item_of: ItemOf, make_sources: MakeSources
    ) -> None:
        denied = PermissionError(13, "Permission denied")
        sources = replace(make_sources(), read=fails_reading(denied))

        item = item_of("config", sources=sources)

        assert item.state is State.BLOCKED
        assert item.note == f"cannot read {CONFIG_FILE}: [Errno 13] Permission denied"

    def test_the_config_file_follows_xdg_config_home(
        self, item_of: ItemOf, make_sources: MakeSources
    ) -> None:
        sources = make_sources(env={"HOME": SETUP_HOME, "XDG_CONFIG_HOME": "/xdg"})
        item = item_of("config", roots=("/mnt/render",), sources=sources)
        assert item.path == Path("/xdg/davinci-resolve/config.json")


class TestBlockedPermissions:
    @pytest.mark.parametrize(
        ("text", "problem"),
        [
            ("{not json", "is not valid JSON"),
            ("[]", "does not hold a JSON object"),
            ('{"permissions": []}', "permissions must be a JSON object"),
            ('{"permissions": {"allow": "Bash"}}', "permissions.allow must be a JSON list"),
            ('{"a": 1, "a": 2}', "repeats the key 'a'"),
        ],
    )
    def test_a_file_that_cannot_be_merged_without_loss_is_blocked_and_named(
        self, item_of: ItemOf, claude_files: FakeFiles, text: str, problem: str
    ) -> None:
        claude_files.files[LOCAL_FILE] = text

        item = item_of("permissions")

        assert item.state is State.BLOCKED
        assert item.note.startswith(str(LOCAL_FILE))
        assert problem in item.note

    @pytest.mark.parametrize(
        ("error", "reason"),
        [
            (PermissionError(13, "Permission denied"), "[Errno 13] Permission denied"),
            (IsADirectoryError(21, "Is a directory"), "[Errno 21] Is a directory"),
            (
                UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte"),
                "invalid start byte",
            ),
        ],
    )
    def test_a_file_that_cannot_be_read_is_blocked_with_the_reason(
        self, item_of: ItemOf, make_sources: MakeSources, error: Exception, reason: str
    ) -> None:
        sources = replace(make_sources(), read=fails_reading(error))

        item = item_of("permissions", sources=sources)

        assert item.state is State.BLOCKED
        assert item.note.startswith(f"cannot read {LOCAL_FILE}: ")
        assert reason in item.note

    def test_one_blocked_item_leaves_the_other_alone(
        self, make_plan: MakePlan, claude_files: FakeFiles
    ) -> None:
        claude_files.files[LOCAL_FILE] = "{not json"

        plan = make_plan(roots=("/mnt/render",))

        assert plan.item("permissions") is not None
        assert [item.state for item in plan.items] == [State.CREATE, State.BLOCKED]
        assert plan.exit_code == 1


class TestPlan:
    def test_the_items_come_in_a_fixed_order(self, make_plan: MakePlan) -> None:
        assert [item.id for item in make_plan().items] == ["config", "permissions"]

    def test_it_reads_the_two_files_it_may_change_and_nothing_else(
        self, make_plan: MakePlan, claude_files: FakeFiles
    ) -> None:
        make_plan()
        assert claude_files.reads == [CONFIG_FILE, LOCAL_FILE]

    def test_a_plan_of_a_healthy_machine_does_not_fail(self, make_plan: MakePlan) -> None:
        assert make_plan(roots=("/mnt/render",)).exit_code == 0

    def test_planning_twice_gives_the_same_digests(self, make_plan: MakePlan) -> None:
        first = [item.digest for item in make_plan(roots=("/mnt/render",)).items]
        second = [item.digest for item in make_plan(roots=("/mnt/render",)).items]
        assert first == second
        assert all(first)
