"""Finds a CUDA 12 cuBLAS that already sits on the machine, so `captions doctor` can print the
LD_LIBRARY_PATH line that makes the GPU usable. It reads folders and loads a library in a child
process; it never installs or changes anything."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import time
from collections import deque
from collections.abc import Callable, Iterator
from pathlib import Path

LOG = logging.getLogger(__name__)

LIBRARY = "libcublas.so.12"
SEARCH_BUDGET_S = 5.0
HOME_DEPTH = 11
# Hidden folders of a home that can hold an environment; the rest of the dot folders are skipped.
HOME_HIDDEN = {".local", ".conda", ".pyenv", ".virtualenvs", ".venv", ".cache"}
SKIPPED = {"node_modules", ".git", "__pycache__"}
PACKAGE_FOLDERS = {"site-packages", "dist-packages"}
MAX_VERIFIED = 8


def loads_in_child(folder: Path) -> bool:
    """True when a fresh Python can load the library with `folder` on LD_LIBRARY_PATH."""
    env = {**os.environ, "LD_LIBRARY_PATH": str(folder)}
    code = f"import ctypes; ctypes.CDLL({LIBRARY!r})"
    try:
        run = subprocess.run(
            [sys.executable, "-I", "-c", code],
            env=env,
            capture_output=True,
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return run.returncode == 0


class CublasFinder:
    """Looks for `libcublas.so.12` in the places a pip or conda install, the Resolve install or a
    CUDA toolkit leaves it. The walk is bounded in depth and in time."""

    def __init__(
        self,
        home: Path | None = None,
        system_roots: tuple[Path, ...] | None = None,
        budget_s: float = SEARCH_BUDGET_S,
        verify: Callable[[Path], bool] = loads_in_child,
    ) -> None:
        self._home = Path.home() if home is None else home
        self._system = self._default_system_roots() if system_roots is None else system_roots
        self._budget_s = budget_s
        self._verify = verify

    @staticmethod
    def _default_system_roots() -> tuple[Path, ...]:
        roots = [Path("/opt/resolve/libs"), Path("/usr/lib/python3/dist-packages/nvidia")]
        roots += sorted(Path("/usr/local").glob("cuda*/lib64"))
        roots += sorted(Path("/usr/local/lib").glob("python3*/dist-packages/nvidia"))
        return tuple(roots)

    def find(self) -> tuple[list[Path], list[Path]]:
        """(folders where a fresh Python loads the library, folders that hold it but fail)."""
        deadline = time.monotonic() + self._budget_s
        folders: list[Path] = []
        for root, depth in [*((root, 6) for root in self._system), (self._home, HOME_DEPTH)]:
            for folder in self._walk(root, depth, deadline):
                if folder not in folders:
                    folders.append(folder)
            if time.monotonic() > deadline:
                LOG.warning("the cuBLAS search stopped after %.0f s", self._budget_s)
                break
        usable = [folder for folder in folders[:MAX_VERIFIED] if self._verify(folder)]
        return usable, [folder for folder in folders[:MAX_VERIFIED] if folder not in usable]

    def _walk(self, root: Path, depth: int, deadline: float) -> Iterator[Path]:
        """Breadth first, so environments near the root are found before deep project trees."""
        queue = deque([(root, depth)])
        while queue and time.monotonic() <= deadline:
            folder, left = queue.popleft()
            try:
                entries = sorted(os.scandir(folder), key=lambda entry: entry.name)
            except OSError:
                continue
            if any(entry.name == LIBRARY for entry in entries):
                yield folder
            if left > 0:
                queue.extend(
                    (Path(entry.path), left - 1) for entry in entries if self._enters(folder, entry)
                )

    def _enters(self, parent: Path, entry: os.DirEntry[str]) -> bool:
        try:
            if not entry.is_dir(follow_symlinks=False):
                return False
        except OSError:
            return False
        if entry.name in SKIPPED:
            return False
        if parent.name in PACKAGE_FOLDERS:
            return entry.name == "nvidia"
        if parent == self._home and entry.name.startswith("."):
            return entry.name in HOME_HIDDEN
        return True


def ld_library_path_line(folder: Path) -> str:
    return f"LD_LIBRARY_PATH={folder}${{LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}}"
