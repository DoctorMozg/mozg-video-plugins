"""The ML packages and weights of `data/ml.json`, and the one way a measure imports a package.

A package `optional_for` a measure is needed by that measure alone: without it the doctor warns,
and only that measure fails.
"""

from __future__ import annotations

import importlib
import logging
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from types import ModuleType

from falkit.config import PLUGIN_ROOT
from falkit.data_reader import DataReader
from falkit.errors import FalError
from falkit.strict_json import StrictJsonError, read_json_file
from falkit.text import quoted
from falkit.validate import is_sha256, is_whole

LOG = logging.getLogger(__name__)

ML_PATH = PLUGIN_ROOT / "data" / "ml.json"
SCHEMA_VERSION = 1
_PACKAGE_KEYS = ("module", "pip", "for", "licence", "source", "read_on")
OPTIONAL_FOR = "optional_for"
_WEIGHT_KEYS = (
    *("name", "file", "url", "sha256", "bytes", "module"),
    *("for", "licence", "source", "read_on"),
)


class MlDataError(FalError):
    """`data/ml.json` breaks a rule of its own format, or names no such package or weight."""


class MissingPackageError(FalError):
    """A package a measure needs cannot be imported; the message names the line that installs it."""


@dataclass(frozen=True)
class Package:
    module: str
    pip: str
    purpose: str
    licence: str
    read_on: date
    # The one measure that needs the package; None when every measure may.
    optional_for: str | None = None


@dataclass(frozen=True)
class Weight:
    name: str
    file: str
    url: str
    sha256: str
    size: int
    module: str
    purpose: str
    licence: str
    read_on: date


@dataclass(frozen=True)
class MlData:
    packages: tuple[Package, ...]
    weights: tuple[Weight, ...]

    def package(self, module: str) -> Package:
        for package in self.packages:
            if package.module == module:
                return package
        raise MlDataError(f"{quoted(module)} is not a package of data/ml.json")

    def required(self) -> tuple[Package, ...]:
        return tuple(package for package in self.packages if package.optional_for is None)

    def optional(self, measure: str) -> tuple[Package, ...]:
        return tuple(package for package in self.packages if package.optional_for == measure)

    def weight(self, name: str) -> Weight:
        for weight in self.weights:
            if weight.name == name:
                return weight
        raise MlDataError(f"{quoted(name)} is not a weight of data/ml.json")

    @classmethod
    def parse(cls, document: object, origin: str = "ML data") -> MlData:
        return _Reader(origin).check(document)

    @classmethod
    def load(cls, path: Path = ML_PATH) -> MlData:
        try:
            document = read_json_file(path, "ML data")
        except (StrictJsonError, OSError) as error:
            LOG.warning("ML data %s cannot be read: %s", path, error)
            raise MlDataError(str(error)) from error
        return cls.parse(document, str(path))


class _Reader(DataReader):
    def __init__(self, origin: str) -> None:
        super().__init__(origin, MlDataError)

    def check(self, document: object) -> MlData:
        top = self.as_object(document, "the file")
        self.require_keys(top, "the file", ("schema_version", "what", "packages", "weights"))
        version = top["schema_version"]
        if not is_whole(version) or version != SCHEMA_VERSION:
            raise self.failure("schema_version", f"must be {SCHEMA_VERSION}, got {quoted(version)}")
        self.require_text(top, "what", "the file")
        packages = tuple(
            self._package(self.as_object(entry, f"packages/{index}"), f"packages/{index}")
            for index, entry in enumerate(self._list(top, "packages"))
        )
        self._unique([package.module for package in packages], "packages", "module")
        modules = {package.module for package in packages}
        weights = tuple(
            self._weight(self.as_object(entry, f"weights/{index}"), f"weights/{index}", modules)
            for index, entry in enumerate(self._list(top, "weights"))
        )
        self._unique([weight.name for weight in weights], "weights", "name")
        self._unique([weight.file for weight in weights], "weights", "file")
        return MlData(packages, weights)

    def _list(self, top: Mapping[str, object], key: str) -> list[object]:
        value = top[key]
        if not isinstance(value, list) or not value:
            raise self.failure(key, f"must be a non-empty list, got {quoted(value)}")
        return value

    def _unique(self, values: list[str], where: str, key: str) -> None:
        repeated = sorted({value for value in values if values.count(value) > 1})
        if repeated:
            raise self.failure(where, f"repeats the {key} {', '.join(repeated)}")

    def _package(self, body: Mapping[str, object], where: str) -> Package:
        self.require_keys(body, where, _PACKAGE_KEYS, (OPTIONAL_FOR,))
        self.require_text(body, "source", where)
        return Package(
            module=self.require_text(body, "module", where),
            pip=self._word(body, "pip", where),
            purpose=self.require_text(body, "for", where),
            licence=self.require_text(body, "licence", where),
            read_on=self.require_day(body, "read_on", where),
            optional_for=self._word(body, OPTIONAL_FOR, where) if OPTIONAL_FOR in body else None,
        )

    def _weight(self, body: Mapping[str, object], where: str, modules: set[str]) -> Weight:
        self.require_keys(body, where, _WEIGHT_KEYS)
        self.require_text(body, "source", where)
        module = self.require_text(body, "module", where)
        if module not in modules:
            raise self.failure(f"{where}/module", f"names no listed package: {quoted(module)}")
        sha256, size = body["sha256"], body["bytes"]
        if not is_sha256(sha256):
            raise self.failure(f"{where}/sha256", f"must be 64 hex digits, got {quoted(sha256)}")
        if not is_whole(size) or size <= 0:
            raise self.failure(f"{where}/bytes", f"must be a positive whole number, got {size!r}")
        return Weight(
            name=self._word(body, "name", where),
            file=self._file_name(body, where),
            url=self.require_url(body, "url", where),
            sha256=sha256,
            size=size,
            module=module,
            purpose=self.require_text(body, "for", where),
            licence=self.require_text(body, "licence", where),
            read_on=self.require_day(body, "read_on", where),
        )

    def _word(self, body: Mapping[str, object], key: str, where: str) -> str:
        value = self.require_text(body, key, where)
        if any(char.isspace() for char in value):
            raise self.failure(f"{where}/{key}", f"must be one word, got {quoted(value)}")
        return value

    def _file_name(self, body: Mapping[str, object], where: str) -> str:
        # The cache keeps each weight under this name, so a path in it could leave the cache.
        value = self._word(body, "file", where)
        if value in {".", ".."} or "/" in value or "\\" in value:
            raise self.failure(f"{where}/file", f"must be a plain file name, got {quoted(value)}")
        return value


@lru_cache(maxsize=1)
def shipped_ml() -> MlData:
    """The packages and weights that came with the plugin, read once per process."""
    return MlData.load()


def install_line(*pips: str) -> str:
    """The one command that installs the packages for the interpreter falkit runs on."""
    if not pips:
        raise ValueError("an install line needs at least one pip name")
    for pip in pips:
        if not pip.strip() or any(char.isspace() for char in pip):
            raise ValueError(f"a pip name must be one word, got {pip!r}")
    return f"{sys.executable} -m pip install {' '.join(pips)}"


def require(module: str, purpose: str, data: MlData | None = None) -> ModuleType:
    """Import a listed package, or a module inside one, where a measure needs it; a failed import
    names the install line, which holds every package of an optional measure at once."""
    if not purpose.strip():
        raise ValueError("purpose must say what the package is needed for")
    listed = data or shipped_ml()
    package = listed.package(module.partition(".")[0])
    group = (package,) if package.optional_for is None else listed.optional(package.optional_for)
    try:
        return importlib.import_module(module)
    except ImportError as error:
        LOG.warning("%s cannot import %s: %s", purpose, module, error)
        raise MissingPackageError(
            f"{purpose} needs the Python package {package.pip} (import {module}), and this Python "
            f"cannot import it: {error}. Install it for the interpreter falkit runs on: "
            f"{install_line(*(each.pip for each in group))}. A `pip install --user` is not "
            "seen, because falkit runs under python3 -I, which leaves the user's site folder off "
            "the path."
        ) from error
