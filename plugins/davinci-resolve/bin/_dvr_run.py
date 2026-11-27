"""Runs main() of one dvrkit module from the plugin's own files. `python3 -I` keeps PYTHONPATH
and the user site off the path, so a stray json.py there cannot replace a stdlib module."""

import importlib
import sys
from pathlib import Path

MINIMUM_PYTHON = (3, 11)
SRC = Path(__file__).resolve().parents[1] / "src"
PACKAGE = "dvrkit"


def missing_package(error: ImportError) -> str | None:
    """The top-level package an import could not find, or None when it is not a third-party one."""
    if not isinstance(error, ModuleNotFoundError) or not error.name:
        return None
    top = error.name.partition(".")[0]
    return None if top == PACKAGE else top


def run(argv: list[str]) -> int:
    if not argv or not argv[0].startswith(f"{PACKAGE}."):
        sys.stderr.write(f"usage: _dvr_run.py {PACKAGE}.<module> [arguments]\n")
        return 2
    name = argv[0]
    if sys.version_info < MINIMUM_PYTHON:
        found = ".".join(str(part) for part in sys.version_info[:3])
        sys.stderr.write(f"{name}: needs Python 3.11 or newer, found {found}\n")
        return 2
    sys.path.insert(0, str(SRC))
    try:
        module = importlib.import_module(name)
    except ImportError as error:
        package = missing_package(error)
        if package is None:
            sys.stderr.write(f"cannot load {name} from {SRC}: {error}\n")
        else:
            # The pip names and the install line live in one place, shared with require_package.
            from dvrkit.optional import install_text

            sys.stderr.write(
                f"{name}: the Python package {package!r} is not installed for {sys.executable}; "
                f"install it with: {install_text(package)}\n"
            )
        return 2
    return int(module.main(argv[1:]))


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
