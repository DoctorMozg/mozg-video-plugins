"""A pin set in a shell for the CLI reaches the guard of the same session, and of no other."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fal_main_docs import run_hook
from falkit.cli import main
from falkit.cli_home import CliHomePin
from falkit.errors import FalError
from falkit.ledger_notice import HookHomeRecord

SESSION_A = "11111111-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
SESSION_B = "22222222-bbbb-4bbb-8bbb-bbbbbbbbbbbb"


def pre_bash(session: str) -> dict[str, object]:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "Bash",
        "tool_input": {},
        "tool_use_id": "t1",
        "session_id": session,
    }


@pytest.fixture
def hook_env(tmp_path: Path) -> dict[str, str]:
    """What Claude Code gives a hook: no FAL_MEDIA_HOME, the HOME of the session."""
    return {
        "HOME": str(tmp_path / "session"),
        "XDG_DATA_HOME": str(tmp_path / "session" / "share"),
        "FAL_MEDIA_LOGIN_HOME": os.environ["FAL_MEDIA_LOGIN_HOME"],
    }


@pytest.fixture
def in_session_a(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", SESSION_A)


def hook_folder(env: dict[str, str], session: str) -> str | None:
    run_hook(pre_bash(session), "pre", env=env)
    return HookHomeRecord(env).recorded_folder()


class TestGuardFollowsTheCliOfItsSession:
    @pytest.mark.usefixtures("in_session_a")
    def test_a_hook_reads_the_folder_a_pinned_cli_command_of_its_session_wrote(
        self, hook_env: dict[str, str], fal_home: Path
    ) -> None:
        assert main(["budget", "show"]) == 0

        assert hook_folder(hook_env, SESSION_A) == str(fal_home)

    @pytest.mark.usefixtures("in_session_a")
    def test_another_session_keeps_its_own_default_folder(
        self, hook_env: dict[str, str], tmp_path: Path
    ) -> None:
        main(["budget", "show"])

        own = Path(hook_env["XDG_DATA_HOME"]) / "mozg-video" / "fal-media"
        assert hook_folder(hook_env, SESSION_B) == str(own)

    @pytest.mark.usefixtures("in_session_a")
    def test_an_unpinned_run_of_session_b_leaves_the_pin_of_session_a(
        self, hook_env: dict[str, str], fal_home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        main(["budget", "show"])
        monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", SESSION_B)
        monkeypatch.delenv("FAL_MEDIA_HOME")

        main(["budget", "show"])

        assert hook_folder(hook_env, SESSION_A) == str(fal_home)

    @pytest.mark.usefixtures("in_session_a")
    def test_an_unpinned_run_of_the_same_session_drops_its_pin(
        self, hook_env: dict[str, str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        main(["budget", "show"])
        monkeypatch.delenv("FAL_MEDIA_HOME")

        main(["budget", "show"])

        own = Path(hook_env["XDG_DATA_HOME"]) / "mozg-video" / "fal-media"
        assert hook_folder(hook_env, SESSION_A) == str(own)

    @pytest.mark.usefixtures("in_session_a")
    def test_a_pin_in_the_hook_environment_wins_over_the_cli_record(
        self, hook_env: dict[str, str], tmp_path: Path
    ) -> None:
        main(["budget", "show"])
        own = tmp_path / "settings-pin"

        assert hook_folder(hook_env | {"FAL_MEDIA_HOME": str(own)}, SESSION_A) == str(own)

    def test_a_plain_terminal_writes_nothing(
        self, hook_env: dict[str, str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)

        main(["budget", "show"])

        assert not CliHomePin(hook_env, SESSION_A).path.parent.exists()

    @pytest.mark.usefixtures("in_session_a")
    def test_a_damaged_record_blocks_the_guard_of_its_session(
        self, hook_env: dict[str, str]
    ) -> None:
        main(["budget", "show"])
        CliHomePin(hook_env, SESSION_A).path.write_text("{not json", encoding="utf-8")

        ran = run_hook(pre_bash(SESSION_A), "pre", env=hook_env)

        assert ran.code == 2
        assert "CLI home" in ran.err

    def test_a_record_that_is_not_an_absolute_path_is_refused(
        self, hook_env: dict[str, str]
    ) -> None:
        pin = CliHomePin(hook_env, SESSION_A)
        pin.path.parent.mkdir(parents=True, exist_ok=True)
        pin.path.write_text('{"data_home": "relative/dir"}', encoding="utf-8")

        with pytest.raises(FalError, match="relative/dir"):
            pin.recorded()


class TestSessionIds:
    @pytest.mark.parametrize("bad", ["../escape", "a/b", ".hidden", "", "x" * 200, "a b"])
    def test_an_id_that_is_not_a_safe_file_name_is_refused(
        self, hook_env: dict[str, str], bad: str
    ) -> None:
        with pytest.raises(FalError, match="not a safe file name"):
            CliHomePin(hook_env, bad)

    def test_a_hook_input_with_an_unsafe_session_id_is_blocked(
        self, hook_env: dict[str, str]
    ) -> None:
        ran = run_hook(pre_bash("../escape"), "pre", env=hook_env)

        assert ran.code == 2
