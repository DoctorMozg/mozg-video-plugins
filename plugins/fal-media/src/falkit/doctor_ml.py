"""The doctor's `ml`, `speaker` and `weights` lines: packages looked up by name, weights by a
stat only."""

from __future__ import annotations

import importlib.util
import logging
import stat
import sys
from collections.abc import Callable
from pathlib import Path

from falkit.doctor_finding import MAX_NAMED, Finding, and_more, fail, ok, warn
from falkit.ml_packages import MlData, MlDataError, Weight, install_line

LOG = logging.getLogger(__name__)

MEGABYTE = 1_000_000
SPEAKER = "speaker"
_USER_SITE = "a `pip install --user` is not seen, because falkit runs under python3 -I"


def module_found(name: str) -> bool:
    """Whether the module is on the path, found without importing it."""
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError) as error:
        LOG.info("the module %s cannot be looked up: %s", name, error)
        return False


def ml_finding(data: MlData, find_module: Callable[[str], bool]) -> Finding:
    """Fails when a package the measures import is not on this interpreter's path."""
    required = data.required()
    missing = [package for package in required if not find_module(package.module)]
    if not missing:
        names = ", ".join(package.pip for package in required)
        return ok("ml", f"{names} found for {sys.executable}")
    named = ", ".join(package.pip for package in missing)
    LOG.info("ml packages missing: %s", named)
    return fail(
        "ml",
        f"{named} cannot be found by {sys.executable}; falkit measure needs "
        f"{'it' if len(missing) == 1 else 'them'}",
        "; ".join(install_line(package.pip) for package in missing) + f" ({_USER_SITE})",
    )


def speaker_finding(data: MlData, find_module: Callable[[str], bool]) -> Finding:
    """Warns, never fails, when a package of the speaker measure is missing: only that one
    display-only measure needs it, and a user who never runs it need not install torch."""
    group = data.optional(SPEAKER)
    if not group:
        raise MlDataError(f"data/ml.json lists no package optional for the {SPEAKER} measure")
    missing = [package for package in group if not find_module(package.module)]
    if not missing:
        return ok(
            SPEAKER, f"{', '.join(package.pip for package in group)} found for {sys.executable}"
        )
    named = ", ".join(package.pip for package in missing)
    LOG.info("speaker packages missing: %s", named)
    return warn(
        SPEAKER,
        f"{named} cannot be found by {sys.executable}; only falkit measure sound --speaker "
        f"needs {'it' if len(missing) == 1 else 'them'}",
        f"{install_line(*(package.pip for package in group))} ({_USER_SITE})",
    )


def weights_finding(data: MlData, home: Path) -> Finding:
    """A stat of each pinned weight in the cache; the sha256 is checked when a measure uses it."""
    wrong = [(weight, problem) for weight in data.weights if (problem := _problem(home, weight))]
    if wrong:
        shown = "; ".join(problem for _, problem in wrong[:MAX_NAMED])
        files = " ".join(str(home / weight.file) for weight, _ in wrong)
        return fail(
            "weights",
            f"{shown}{and_more(MAX_NAMED, len(wrong))}",
            f"remove {files}; falkit measure fetches each weight again on its next use",
        )
    parts = [weight for weight in data.weights if (home / f"{weight.file}.part").exists()]
    if parts:
        files = " ".join(str(home / f"{weight.file}.part") for weight in parts)
        return warn(
            "weights",
            f"a fetch of {', '.join(weight.name for weight in parts)} was cut off or is running",
            f"once no falkit measure runs, remove {files}",
        )
    present = [weight for weight in data.weights if (home / weight.file).exists()]
    missing = [weight for weight in data.weights if weight not in present]
    if not missing:
        return ok("weights", f"{len(present)} weights in {home}, sizes as pinned")
    left = sum(weight.size for weight in missing) / MEGABYTE
    return ok(
        "weights",
        f"{len(present)} of {len(data.weights)} weights in {home}; the first falkit measure that "
        f"needs the others fetches them ({left:.0f} MB)",
    )


def _problem(home: Path, weight: Weight) -> str:
    path = home / weight.file
    try:
        info = path.lstat()
    except FileNotFoundError:
        return ""
    if not stat.S_ISREG(info.st_mode):
        return f"{path} is not a regular file"
    if info.st_size != weight.size:
        return f"{path} is {info.st_size} bytes where {weight.size} are pinned"
    return ""
