"""What the plugin says of itself, for documents that name the tool that wrote them."""

from __future__ import annotations

import logging

from dvrkit.cli_io import read_capped_text
from dvrkit.paths import PLUGIN_ROOT
from dvrkit.strict_json import loads_strict

LOG = logging.getLogger(__name__)

PLUGIN_JSON = PLUGIN_ROOT / ".claude-plugin" / "plugin.json"
TOOL = "dvrkit"


def writer_name() -> str | None:
    """`dvrkit <version>` as the plugin manifest states it; None when it cannot be read."""
    try:
        manifest = loads_strict(read_capped_text(PLUGIN_JSON))
    except (OSError, ValueError) as error:
        LOG.warning("the plugin version is not known, %s cannot be read: %s", PLUGIN_JSON, error)
        return None
    version = manifest.get("version") if isinstance(manifest, dict) else None
    if not isinstance(version, str) or not version.strip():
        LOG.warning("the plugin manifest %s states no version", PLUGIN_JSON)
        return None
    return f"{TOOL} {version.strip()}"
