"""The declared packages and the pinned models, looked at without importing or hashing anything."""

from __future__ import annotations

import importlib.metadata
import importlib.util
import re
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from dvrkit.optional import PIP_NAMES
from dvrkit.paths import PLUGIN_ROOT
from dvrkit.readings import Reading, Unread
from dvrkit.report import Check, Level
from dvrkit.weights import (
    FileLook,
    Model,
    WeightsCache,
    load_models,
    pinned_model,
    weights_dir,
)

REQUIREMENTS = PLUGIN_ROOT / "requirements.txt"
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_MODULES = {pip: module for module, pip in PIP_NAMES.items()}

FindSpec = Callable[[str], object | None]
Version = Callable[[str], str]


@dataclass(frozen=True)
class PackageLook:
    """One declared package; `version` is None when its module cannot be found."""

    pip: str
    module: str
    version: str | None


@dataclass(frozen=True)
class ModelLook:
    model: Model
    files: tuple[FileLook, ...]


def declared_packages(path: Path = REQUIREMENTS) -> tuple[str, ...]:
    """The pip names in requirements.txt, in its order."""
    names: list[str] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        text = line.split("#", 1)[0].strip()
        if not text:
            continue
        match = _NAME.match(text)
        if match is None:
            raise ValueError(f"{path} line {number} names no package: {line!r}")
        names.append(match.group(0))
    return tuple(names)


def module_of(pip: str) -> str:
    return _MODULES.get(pip, pip.replace("-", "_"))


def _version(pip: str) -> str:
    try:
        return importlib.metadata.version(pip)
    except importlib.metadata.PackageNotFoundError:
        return "version unknown"


def look_packages(
    find_spec: FindSpec = importlib.util.find_spec,
    version: Version = _version,
    path: Path = REQUIREMENTS,
) -> tuple[PackageLook, ...]:
    """find_spec locates a module without running it, so a slow or broken package costs nothing."""
    looks = []
    for pip in declared_packages(path):
        module = module_of(pip)
        found = find_spec(module) is not None
        looks.append(PackageLook(pip, module, version(pip) if found else None))
    return tuple(looks)


def look_weights(
    root: Path | None = None, models: Callable[[], Mapping[str, Model]] = load_models
) -> tuple[ModelLook, ...]:
    """Sizes only: hashing 1.6 GB on every doctor run would take seconds; each use hashes."""
    cache = WeightsCache(root or weights_dir())
    return tuple(ModelLook(model, cache.look(model, hashed=False)) for model in models().values())


def fetch_model(name: str) -> Path:
    """The model's folder in the per-user cache, its missing files fetched first."""
    return WeightsCache(weights_dir()).ensure(pinned_model(name))


def judge_packages(looks: Reading[tuple[PackageLook, ...]]) -> Check:
    if isinstance(looks, Unread):
        return Check("packages", Level.WARN, f"cannot read the declared packages: {looks.problem}")
    missing = [look.pip for look in looks.value if look.version is None]
    if not missing:
        found = ", ".join(f"{look.pip} {look.version}" for look in looks.value)
        return Check("packages", Level.OK, found)
    return Check(
        "packages",
        Level.WARN,
        f"not installed for {sys.executable}: {', '.join(missing)}; each tool that needs one "
        "stops with the install line",
        fix=f"{sys.executable} -m pip install -r {REQUIREMENTS}",
    )


def _wrong(look: ModelLook) -> list[FileLook]:
    return [file for file in look.files if file.state not in ("present", "absent")]


def model_state(look: ModelLook) -> str:
    """present, absent, partly fetched, or the files that are not the pinned ones."""
    states = [file.state for file in look.files]
    if wrong := _wrong(look):
        return ", ".join(f"{file.pinned.file} {file.state}" for file in wrong)
    if all(state == "present" for state in states):
        return "present"
    if all(state == "absent" for state in states):
        return "absent"
    return f"partly fetched ({states.count('present')} of {len(states)} files)"


def judge_weights(looks: Reading[tuple[ModelLook, ...]]) -> Check:
    if isinstance(looks, Unread):
        return Check("weights", Level.WARN, f"cannot look at the weights cache: {looks.problem}")
    parts = [f"{look.model.name} {model_state(look)}" for look in looks.value]
    detail = "; ".join(parts) or "no model is pinned"
    wrong = [look for look in looks.value if _wrong(look)]
    if wrong:
        folders = ", ".join(str(look.files[0].path.parent) for look in wrong)
        return Check(
            "weights",
            Level.WARN,
            detail,
            fix=f"remove the wrong files under {folders}; they are fetched again on the next use",
        )
    return Check("weights", Level.OK, f"{detail} (sizes read; each use checks the sha256)")
