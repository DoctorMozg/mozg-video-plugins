"""The name that documents carry as their writer."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest
from dvrkit import plugin_info
from dvrkit.plugin_info import writer_name


class TestWriterName:
    def test_it_is_the_tool_and_the_version_the_plugin_states(self, plugin_root: Path) -> None:
        stated = json.loads((plugin_root / ".claude-plugin" / "plugin.json").read_text("utf-8"))

        assert writer_name() == f"dvrkit {stated['version']}"

    @pytest.mark.parametrize(
        "content",
        [
            "",
            "not json",
            "[]",
            '{"name": "x"}',
            '{"version": ""}',
            '{"version": 3}',
            '{"version": "0.9.0", "version": "1.0.0"}',
            '{"version": "1.0.0", "size": NaN}',
            "[" * 100_000,
        ],
        ids=["empty", "text", "list", "no-version", "blank", "number", "twice", "nan", "nesting"],
    )
    def test_a_manifest_that_states_no_version_gives_none_and_a_warning(
        self,
        content: str,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        manifest = tmp_path / "plugin.json"
        manifest.write_text(content, encoding="utf-8")
        monkeypatch.setattr(plugin_info, "PLUGIN_JSON", manifest)

        with caplog.at_level(logging.WARNING, logger=plugin_info.LOG.name):
            assert writer_name() is None

        assert caplog.records

    def test_a_manifest_that_is_not_there_gives_none(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(plugin_info, "PLUGIN_JSON", tmp_path / "missing.json")

        assert writer_name() is None
