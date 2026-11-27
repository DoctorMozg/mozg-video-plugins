"""What several animation test modules share: the fixtures folder and the real-tool marker."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"

requires_tools = pytest.mark.skipif(
    shutil.which("ffmpeg") is None
    or shutil.which("ffprobe") is None
    or not any(
        shutil.which(name)
        for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")
    ),
    reason="a real render needs Chrome, ffmpeg and ffprobe",
)
