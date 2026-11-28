"""The side file of take gains: {"<shot_id>": dB}, the level added to a take's own sound."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from ffkit.errors import ManifestError

LOG = logging.getLogger(__name__)


def load_take_gains(path: Path) -> dict[str, float]:
    """Reads a take-gain file. There is no loudness target here: the gain is a plain number."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ManifestError(f"take-gain file {path} cannot be read: {error}") from error
    if not isinstance(document, dict):
        raise ManifestError(f"take-gain file {path} must hold a JSON object")
    for shot_id, value in document.items():
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise ManifestError(
                f"take-gain file {path}: the gain of shot {shot_id} must be a number of dB, "
                f"got {value!r}"
            )
    LOG.info("take gains: %d shot(s) from %s", len(document), path)
    return {shot_id: float(value) for shot_id, value in document.items()}
