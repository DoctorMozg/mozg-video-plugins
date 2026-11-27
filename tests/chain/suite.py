"""The command lines of the three plugins, run as their READMEs show, in a scrubbed environment."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

LOG = logging.getLogger(__name__)

REPO = Path(__file__).resolve().parents[2]
PLUGINS = REPO / "plugins"
RUN_LIMIT_S = 120

# ffmpeg makes the media, ffprobe is read by bind and plan, the dvr wrappers run under timeout(1).
NEEDED_PROGRAMS = ("ffmpeg", "ffprobe", "timeout")
NEEDED_ENCODERS = ("libx264", "libmp3lame", "flac", "pcm_s16le")


def lacks_programs() -> list[str]:
    """What the chain needs and this machine does not have: programs, then ffmpeg encoders."""
    missing = [program for program in NEEDED_PROGRAMS if shutil.which(program) is None]
    if "ffmpeg" in missing:
        return missing
    listed = subprocess.run(
        ["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True, check=False
    ).stdout
    return missing + [name for name in NEEDED_ENCODERS if f" {name} " not in listed]


MISSING = lacks_programs()
requires_programs = pytest.mark.skipif(
    bool(MISSING), reason=f"the chain runs real programs, and this machine lacks {MISSING}"
)


@dataclass(frozen=True)
class Run:
    """One finished command line: what was typed, how it ended and what it said."""

    command: tuple[str, ...]
    status: int
    out: str
    err: str

    @property
    def report(self) -> str:
        return (
            f"$ {' '.join(self.command)}\nexit {self.status}\n"
            f"stdout:\n{self.out}\nstderr:\n{self.err}"
        )

    def succeeded(self) -> Run:
        """The run itself when it exited 0; otherwise the test fails with everything it said."""
        if self.status != 0:
            pytest.fail(self.report, pytrace=False)
        return self


class Suite:
    """Runs each tool of the suite as one process of its own, nothing shared."""

    def __init__(self, home: Path) -> None:
        if not home.is_dir():
            raise ValueError(f"home must be an existing folder, got {home}")
        self._home = home
        # The interpreter of the test run goes first, so the wrappers' python3 is the same one.
        path = os.pathsep.join(
            [str(Path(sys.executable).parent), os.environ.get("PATH", os.defpath)]
        )
        # Only these reach a tool: no fal key, no stray PYTHONPATH, no bytecode written in the repo.
        self._env = {
            "PATH": path,
            "HOME": str(home),
            "LANG": "C.UTF-8",
            "PYTHONDONTWRITEBYTECODE": "1",
        }

    def dramakit(self, *args: str | Path) -> Run:
        env = {**self._env, "PYTHONPATH": str(PLUGINS / "dramaturgy" / "src")}
        return self._run([sys.executable, "-P", "-m", "dramakit", *map(str, args)], env)

    def falkit(self, *args: str | Path) -> Run:
        return self._run([str(PLUGINS / "fal-media" / "bin" / "falkit"), *map(str, args)])

    def dvr_manifest(self, *args: str | Path) -> Run:
        return self._run(
            [str(PLUGINS / "davinci-resolve" / "bin" / "dvr-manifest"), *map(str, args)]
        )

    def dvr_conform(self, *args: str | Path) -> Run:
        return self._run(
            [str(PLUGINS / "davinci-resolve" / "bin" / "dvr-conform"), *map(str, args)]
        )

    def animkit(self, *args: str | Path) -> Run:
        return self._run([str(PLUGINS / "animation" / "bin" / "animkit"), *map(str, args)])

    def ffkit(self, *args: str | Path) -> Run:
        return self._run([str(PLUGINS / "ffmpeg-render" / "bin" / "ffkit"), *map(str, args)])

    def _run(self, command: list[str], env: dict[str, str] | None = None) -> Run:
        LOG.debug("running %s", command)
        done = subprocess.run(
            command,
            capture_output=True,
            text=True,
            env=env or self._env,
            cwd=self._home,
            timeout=RUN_LIMIT_S,
            check=False,
        )
        return Run(tuple(command), done.returncode, done.stdout, done.stderr)
