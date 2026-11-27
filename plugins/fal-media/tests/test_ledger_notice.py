"""The line that names the ledger a command reads, and the warning when the hooks write another."""

from __future__ import annotations

from pathlib import Path

import pytest
from fal_main_docs import run_hook
from falkit.cli import main
from falkit.ledger_notice import HookHomeRecord, LedgerNotice

SESSION_HOME = "session-home"
OTHER_HOME = "other-home"


def environment(root: Path, home: str) -> dict[str, str]:
    return {
        "HOME": str(root / home),
        "XDG_DATA_HOME": str(root / home / "share"),
        "FAL_MEDIA_LOGIN_HOME": str(root / "login"),
    }


class TestLedgerNotice:
    def test_names_a_ledger_that_does_not_exist_yet(self, tmp_path: Path) -> None:
        lines = LedgerNotice(environment(tmp_path, SESSION_HOME)).lines()

        assert len(lines) == 1
        assert "none yet" in lines[0]
        assert str(tmp_path / SESSION_HOME) in lines[0]

    def test_names_path_rows_and_cap(self, tmp_path: Path) -> None:
        env = environment(tmp_path, SESSION_HOME)
        folder = tmp_path / SESSION_HOME / "share" / "mozg-video" / "fal-media"
        folder.mkdir(parents=True)
        (folder / "ledger.jsonl").write_bytes(b"")

        [line] = LedgerNotice(env).lines()

        assert f"{folder / 'ledger.jsonl'}: 0 rows, no cap set" in line

    def test_silent_when_hooks_wrote_the_same_folder(self, tmp_path: Path) -> None:
        env = environment(tmp_path, SESSION_HOME)
        HookHomeRecord(env).remember()

        assert len(LedgerNotice(env).lines()) == 1

    def test_warns_when_home_differs_from_the_hooks(self, tmp_path: Path) -> None:
        HookHomeRecord(environment(tmp_path, SESSION_HOME)).remember()
        reader = environment(tmp_path, OTHER_HOME)

        lines = LedgerNotice(reader).lines()

        assert len(lines) == 2
        assert "WARNING" in lines[1]
        assert str(tmp_path / SESSION_HOME / "share") in lines[1]
        assert f"HOME={tmp_path / OTHER_HOME}" in lines[1]

    def test_an_unreadable_record_gives_no_warning(self, tmp_path: Path) -> None:
        env = environment(tmp_path, SESSION_HOME)
        record = tmp_path / "login" / ".local" / "share" / "mozg-video"
        record.mkdir(parents=True)
        (record / "fal-media-hook-home.json").write_text("{not json", encoding="utf-8")

        assert len(LedgerNotice(env).lines()) == 1


class TestHookRecordsItsHome:
    def test_a_pre_hook_leaves_its_folder_for_commands(self, tmp_path: Path) -> None:
        env = environment(tmp_path, SESSION_HOME)
        payload = {
            "hook_event_name": "PreToolUse",
            "tool_name": "Bash",
            "tool_input": {},
            "tool_use_id": "t1",
            "session_id": "s1",
        }

        run_hook(payload, "pre", env=env)

        expected = str(tmp_path / SESSION_HOME / "share" / "mozg-video" / "fal-media")
        assert HookHomeRecord(env).recorded_folder() == expected

    def test_a_hook_with_a_pinned_data_folder_records_it_as_pinned(self, tmp_path: Path) -> None:
        env = environment(tmp_path, SESSION_HOME) | {"FAL_MEDIA_HOME": str(tmp_path / "pinned")}
        payload = {
            "hook_event_name": "PreToolUse",
            "tool_name": "Bash",
            "tool_input": {},
            "tool_use_id": "t1",
            "session_id": "s1",
        }

        run_hook(payload, "pre", env=env)

        record = HookHomeRecord(env)
        assert (record.recorded_folder(), record.recorded_pin()) == (str(tmp_path / "pinned"), True)

    def test_a_command_without_the_pin_is_told_to_set_it(self, tmp_path: Path) -> None:
        pinned = tmp_path / "pinned"
        HookHomeRecord(
            environment(tmp_path, SESSION_HOME) | {"FAL_MEDIA_HOME": str(pinned)}
        ).remember()

        lines = LedgerNotice(environment(tmp_path, SESSION_HOME)).lines()

        assert len(lines) == 2
        assert f"under {pinned} (FAL_MEDIA_HOME pins it)" in lines[1]
        assert f"export FAL_MEDIA_HOME={pinned} here" in lines[1]

    def test_dropping_the_pin_rewrites_the_record(self, tmp_path: Path) -> None:
        env = environment(tmp_path, SESSION_HOME)
        folder = str(tmp_path / SESSION_HOME / "share" / "mozg-video" / "fal-media")
        HookHomeRecord(env | {"FAL_MEDIA_HOME": folder}).remember()

        HookHomeRecord(env).remember()

        assert HookHomeRecord(env).recorded_pin() is False

    def test_a_data_folder_under_the_system_temp_dir_is_not_recorded_over_a_real_record(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        scratch = tmp_path / "sys-tmp"
        monkeypatch.setattr("tempfile.gettempdir", lambda: str(scratch))
        real = environment(tmp_path, SESSION_HOME)
        HookHomeRecord(real).remember()
        test_run = real | {"HOME": str(scratch / "pytest-of-user" / "pytest-0" / "t")}
        test_run["XDG_DATA_HOME"] = str(scratch / "pytest-of-user" / "pytest-0" / "t" / "share")

        HookHomeRecord(test_run).remember()

        recorded = HookHomeRecord(real).recorded_folder()
        assert recorded == str(tmp_path / SESSION_HOME / "share" / "mozg-video" / "fal-media")

    def test_a_record_kept_in_the_temp_dir_takes_a_temp_folder(self, tmp_path: Path) -> None:
        env = environment(tmp_path, SESSION_HOME)

        HookHomeRecord(env).remember()

        assert HookHomeRecord(env).recorded_folder() is not None


class TestCommandsNameTheLedger:
    def test_budget_prints_the_notice_on_stderr(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        HookHomeRecord(environment(tmp_path, SESSION_HOME)).remember()
        for name, value in environment(tmp_path, OTHER_HOME).items():
            monkeypatch.setenv(name, value)
        monkeypatch.delenv("FAL_MEDIA_HOME")

        main(["budget", "show"])

        err = capsys.readouterr().err
        assert "falkit: ledger" in err
        assert "WARNING the hooks last wrote" in err
