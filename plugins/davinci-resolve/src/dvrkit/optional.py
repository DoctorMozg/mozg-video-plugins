"""Imports of the declared packages, so a missing one says how to install it."""

from __future__ import annotations

import importlib
import logging
import sys
from types import ModuleType

from dvrkit.errors import ResolveError

logger = logging.getLogger("dvrkit.optional")

# Only the packages whose pip name differs from their import name; requirements.txt lists them all.
PIP_NAMES = {
    "PIL": "Pillow",
    "cv2": "opencv-contrib-python",
    "faster_whisper": "faster-whisper",
}


def pip_name(module: str) -> str:
    """The name pip installs the top-level package of a module under."""
    top = module.strip().partition(".")[0]
    if not top:
        raise ValueError(f"pip_name needs a module name, got {module!r}")
    return PIP_NAMES.get(top, top)


def install_text(module: str) -> str:
    """The one install line for a missing package, aimed at the interpreter that runs the tools."""
    # The wrappers run python3 -I, which drops the user site, so --user is ruled out by name.
    return (
        f"{sys.executable} -m pip install {pip_name(module)} "
        "(a --user install is not seen: the tools run python3 -I)"
    )


class MissingPackageError(ResolveError):
    """A package one tool needs is not installed; `module` names what failed to import."""

    def __init__(self, module: str, purpose: str) -> None:
        super().__init__(
            f"{module} is not installed, but {purpose} needs it; "
            f"install it with: {install_text(module)}"
        )
        self.module = module


def require_package(module: str, purpose: str) -> ModuleType:
    """Imports a declared package; `purpose` completes "..., but <purpose> needs it"."""
    if not module.strip() or not purpose.strip():
        raise ValueError("require_package needs a module name and what it is needed for")
    try:
        return importlib.import_module(module)
    except ModuleNotFoundError as error:
        # A package that is installed but lacks a dependency of its own is a different problem.
        if module != error.name and not module.startswith(f"{error.name}."):
            raise
        logger.error("package %s is missing; %s needs it", module, purpose)
        raise MissingPackageError(module, purpose) from error
