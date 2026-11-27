"""What a seal records about the tools: the version of dramakit and the data its checks read."""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from dramakit.errors import DataFileError
from dramakit.strict_json import read_json_file
from dramakit.validate import require_text

LOG = logging.getLogger(__name__)

SHIPPED_DATA: Final = Path(__file__).resolve().parents[2] / "data"
MANIFEST: Final = SHIPPED_DATA.parent / ".claude-plugin" / "plugin.json"

# The data a scripted check reads, in the order the hash takes it; the files of one pattern go by
# name. gates.json, review.json and hard_rules.md are read by no check, so they are not hashed;
# cut.json is read only by the checks of a bound cut, which run after the package is sealed.
DOCTRINE: Final = (
    "rules.json",
    "rates/*.json",
    "families.json",
    "names.json",
    "premises.json",
    "producibility.json",
    "profiles/*.json",
    "contracts/*.schema.json",
)


@dataclass(frozen=True)
class Toolchain:
    """The versions of the tools that made a package and the hash of the doctrine they used."""

    versions: Mapping[str, str]
    doctrine_hash: str

    def __post_init__(self) -> None:
        for tool, version in self.versions.items():
            require_text(tool, "the name of a tool")
            require_text(version, f"the version of {tool}")
        require_text(self.doctrine_hash, "the doctrine hash")


ToolchainSource = Callable[[], Toolchain]


def doctrine_files(folder: Path) -> tuple[Path, ...]:
    """The files of `folder` that the doctrine hash takes, in the order it takes them."""
    if not folder.is_dir():
        raise DataFileError(f"the data folder does not exist: {folder}")
    found: list[Path] = []
    for pattern in DOCTRINE:
        matches = sorted(folder.glob(pattern))
        if not matches:
            raise DataFileError(
                f"no file of {folder} matches {pattern}; the doctrine is incomplete"
            )
        found.extend(matches)
    return tuple(found)


def doctrine_hash(folder: Path) -> str:
    """The sha256 of the doctrine files, each framed by its name and length so that no byte can
    move from one file to the next unseen.
    """
    digest = hashlib.sha256()
    for path in doctrine_files(folder):
        data = path.read_bytes()
        digest.update(f"{path.relative_to(folder).as_posix()}\0{len(data)}\0".encode())
        digest.update(data)
    LOG.debug("doctrine hash %s over the data of %s", digest.hexdigest(), folder)
    return digest.hexdigest()


def plugin_version(manifest: Path = MANIFEST) -> str:
    """The version the plugin manifest gives, which is the version of dramakit."""
    try:
        data = read_json_file(manifest, "the plugin manifest")
    except (OSError, ValueError) as error:
        raise DataFileError(str(error)) from error
    version = data.get("version") if isinstance(data, dict) else None
    if not isinstance(version, str) or not version.strip():
        raise DataFileError(f"the plugin manifest {manifest} gives no version")
    return version


def shipped_toolchain() -> Toolchain:
    return Toolchain({"dramakit": plugin_version()}, doctrine_hash(SHIPPED_DATA))
