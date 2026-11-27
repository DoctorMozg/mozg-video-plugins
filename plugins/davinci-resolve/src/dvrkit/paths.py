"""Plugin file locations; the layout is the same in the repository and in the install cache."""

from __future__ import annotations

from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PLUGIN_ROOT / "data"
