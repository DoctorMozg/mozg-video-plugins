"""A program named ffprobe on the PATH of a test, for the code that measures a sound with it."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

FakeFfprobe = Callable[[str], Path]

# The shell that runs the fake and the tools it calls; the PATH of a test is this and its folder.
SYSTEM_TOOLS = "/usr/bin:/bin"


@pytest.fixture
def fake_ffprobe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FakeFfprobe:
    """Puts a program named ffprobe that runs this shell body first on the PATH; gives its path."""

    def put(body: str) -> Path:
        folder = tmp_path / "bin"
        folder.mkdir(exist_ok=True)
        program = folder / "ffprobe"
        program.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        program.chmod(0o755)
        monkeypatch.setenv("PATH", f"{folder}:{SYSTEM_TOOLS}")
        return program

    return put
