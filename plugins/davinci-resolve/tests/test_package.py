"""The plugin skeleton: manifest, data folder and every dvrkit module import cleanly."""

from __future__ import annotations

import importlib
import json
import pkgutil
from pathlib import Path

import dvrkit
import pytest


def _module_names() -> list[str]:
    return sorted(info.name for info in pkgutil.walk_packages(dvrkit.__path__, "dvrkit."))


class TestSkeleton:
    def test_manifest_names_the_plugin(self, plugin_root: Path) -> None:
        manifest = json.loads((plugin_root / ".claude-plugin" / "plugin.json").read_text("utf-8"))
        assert manifest["name"] == "davinci-resolve"

    def test_the_contract_copies_it_reads_ship_and_no_other(self, plugin_root: Path) -> None:
        copies = {p.name for p in (plugin_root / "data" / "contracts").glob("*.schema.json")}
        assert copies == {
            "assembly-manifest.schema.json",
            "generation-ledger.schema.json",
            "review-page.schema.json",
            "song-analysis.schema.json",
        }

    @pytest.mark.parametrize("module", ["dvrkit", *_module_names()])
    def test_every_module_imports(self, module: str) -> None:
        assert importlib.import_module(module).__name__ == module
