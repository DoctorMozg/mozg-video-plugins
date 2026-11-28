"""A pin set in a shell for the CLI reaches the guard, which otherwise reads another folder."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fal_main_docs import run_hook
from falkit.cli import main
from falkit.cli_home import CliHomePin
from falkit.errors import FalError
from falkit.ledger_notice import HookHomeRecord

PRE_BASH = {
    "hook_event_name": "PreToolUse",
    "tool_name": "Bash",
    "tool_input": {},
    "tool_use_id": "t1",
    "session_id": "s1",
}


@pytest.fixture
def session(tmp_path: Path) -> dict[str, str]:
    """What Claude Code gives a hook: no FAL_MEDIA_HOME, the HOME of the session."""
    return {
        "HOME": str(tmp_path / "session"),
        "XDG_DATA_HOME": str(tmp_path / "session" / "share"),
        "FAL_MEDIA_LOGIN_HOME": os.environ["FAL_MEDIA_LOGIN_HOME"],
    }


def hook_folder(session: dict[str, str]) -> str | None:
    run_hook(PRE_BASH, "pre", env=session)
    return HookHomeRecord(session).recorded_folder()


class TestGuardFollowsTheCli:
    def test_a_hook_reads_the_folder_a_pinned_cli_command_wrote(
        self, session: dict[str, str], fal_home: Path
    ) -> None:
        assert main(["budget", "show"]) == 0

        assert hook_folder(session) == str(fal_home)

    def test_a_later_unpinned_command_returns_the_hook_to_its_own_folder(
        self, session: dict[str, str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        main(["budget", "show"])
        monkeypatch.delenv("FAL_MEDIA_HOME")
        monkeypatch.setenv("XDG_DATA_HOME", session["XDG_DATA_HOME"])
        monkeypatch.setenv("HOME", session["HOME"])

        main(["budget", "show"])

        own = Path(session["XDG_DATA_HOME"]) / "mozg-video" / "fal-media"
        assert hook_folder(session) == str(own)

    def test_a_pin_in_the_hook_environment_wins_over_the_cli_record(
        self, session: dict[str, str], tmp_path: Path
    ) -> None:
        main(["budget", "show"])
        own = tmp_path / "settings-pin"

        assert hook_folder(session | {"FAL_MEDIA_HOME": str(own)}) == str(own)

    def test_a_damaged_record_blocks_the_guard(self, session: dict[str, str]) -> None:
        main(["budget", "show"])
        CliHomePin(session).path.write_text("{not json", encoding="utf-8")

        ran = run_hook(PRE_BASH, "pre", env=session)

        assert ran.code == 2
        assert "CLI home" in ran.err

    def test_a_record_that_is_not_an_absolute_path_is_refused(
        self, session: dict[str, str]
    ) -> None:
        pin = CliHomePin(session)
        pin.path.parent.mkdir(parents=True, exist_ok=True)
        pin.path.write_text('{"data_home": "relative/dir"}', encoding="utf-8")

        with pytest.raises(FalError, match="relative/dir"):
            pin.recorded()
