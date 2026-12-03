"""Evidence needed to verify a render against the inputs that made it."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import math
import os
import tempfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

from ffkit.errors import FfkitError
from ffkit.verify import Finding, report_json

LOG = logging.getLogger(__name__)
VERSION = 1
PATH_OPTIONS = ("grades", "effects", "take_gain", "reframe", "caption_places", "font", "graphics")
SCALAR_OPTIONS = ("texture", "cut_fade_ms")
Setting = str | float | None


def _digest(path: Path, known: Mapping[Path, str]) -> str:
    try:
        resolved = path.resolve()
        if resolved in known:
            return known[resolved]
        with resolved.open("rb") as handle:
            return hashlib.file_digest(handle, "sha256").hexdigest()
    except OSError as error:
        raise FfkitError(f"cannot read {path} for its render receipt: {error}") from error


@dataclass(frozen=True)
class RenderInputs:
    manifest: Path
    options: Mapping[str, Setting]
    digests: Mapping[Path, str]

    @classmethod
    def capture(
        cls,
        args: argparse.Namespace,
        media: Iterable[Path],
        known: Mapping[Path, str],
        *,
        missing_ok: bool = False,
    ) -> RenderInputs:
        manifest = args.manifest.absolute()
        paths = {manifest, *(path.absolute() for path in media)}
        options: dict[str, Setting] = {}
        for key in PATH_OPTIONS:
            value = getattr(args, key, None)
            if value is not None:
                path: Path = value.absolute()
                if key != "font" or path.is_file():
                    paths.add(path)
                options[key] = str(path)
        for key in SCALAR_OPTIONS:
            value = getattr(args, key, None)
            if value is not None:
                options[key] = value
        digests = dict(known)
        inputs: dict[Path, str] = {}
        for path in sorted(paths):
            if missing_ok and not path.is_file():
                continue
            value = _digest(path, digests)
            inputs[path] = value
            digests[path.resolve()] = value
        return cls(manifest, options, inputs)

    def check(self) -> dict[Path, str]:
        digests: dict[Path, str] = {}
        for path, expected in self.digests.items():
            try:
                actual = _digest(path, digests)
            except FfkitError as error:
                raise FfkitError(f"changed_input: {path} is no longer readable") from error
            if actual != expected:
                raise FfkitError(f"changed_input: {path} differs from the render receipt")
            digests[path.resolve()] = actual
        LOG.info("verified %d recorded input digests", len(self.digests))
        return digests


@dataclass(frozen=True)
class ReceiptReplay:
    inputs: RenderInputs
    cards: tuple[tuple[float, float], ...]
    artifacts: frozenset[Path]

    def restore(self, args: argparse.Namespace) -> None:
        if args.manifest.absolute() != self.inputs.manifest:
            raise FfkitError(
                f"render receipt belongs to {self.inputs.manifest}, not {args.manifest}"
            )
        if args.file.absolute() not in self.artifacts:
            raise FfkitError(f"{args.file} is not an artifact in the render receipt")
        for key in (*PATH_OPTIONS, *SCALAR_OPTIONS):
            value = self.inputs.options.get(key)
            if isinstance(value, str) and key in PATH_OPTIONS:
                setattr(args, key, Path(value))
            elif key != "font" or value is not None:
                setattr(args, key, value)


@dataclass(frozen=True)
class RenderReceipt:
    inputs: RenderInputs
    cards: tuple[tuple[float, float], ...]
    artifacts: Mapping[Path, list[Finding]]
    coverage: Mapping[Path, Mapping[str, str]] = field(default_factory=dict)

    def write(self, path: Path) -> None:
        document = {
            "receipt_version": VERSION,
            "manifest": str(self.inputs.manifest),
            "options": self.inputs.options,
            "inputs": {str(path): digest for path, digest in self.inputs.digests.items()},
            "end_cards": self.cards,
            "artifacts": {
                str(path.absolute()): {
                    **json.loads(report_json(findings)),
                    "coverage": self.coverage.get(path, {}),
                }
                for path, findings in self.artifacts.items()
            },
        }
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent) as draft:
                json.dump(document, draft, indent=2)
                draft.write("\n")
                draft.flush()
                os.link(draft.name, path)
        except OSError as error:
            raise FfkitError(f"cannot write render receipt {path}: {error}") from error
        LOG.info("wrote render receipt %s", path)

    @classmethod
    def read(cls, path: Path) -> ReceiptReplay:
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise FfkitError(f"cannot read render receipt {path}: {error}") from error
        version = document.get("receipt_version") if isinstance(document, dict) else None
        if type(version) is not int or version != VERSION:
            raise FfkitError(f"unsupported render receipt version in {path}")
        try:
            manifest = _absolute_path(document["manifest"])
            raw = document["options"]
            if not isinstance(raw, dict) or set(raw) - {*PATH_OPTIONS, *SCALAR_OPTIONS}:
                raise ValueError("invalid render options")
            options = _options(raw)
            digests = {
                _absolute_path(name): _hash_value(digest)
                for name, digest in document["inputs"].items()
            }
            if manifest not in digests:
                raise ValueError("missing manifest digest")
            cards = tuple(_window(span) for span in document["end_cards"])
            artifacts = frozenset(_absolute_path(name) for name in document["artifacts"])
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            raise FfkitError(f"invalid render receipt {path}: {error}") from error
        return ReceiptReplay(RenderInputs(manifest, options, digests), cards, artifacts)


def _options(raw: Mapping[str, object]) -> dict[str, Setting]:
    for key, value in raw.items():
        if key in PATH_OPTIONS:
            _absolute_path(value)
        elif key == "texture" and not isinstance(value, str):
            raise ValueError("texture must be text")
        elif key == "cut_fade_ms" and not _number(value):
            raise ValueError("cut_fade_ms must be a finite number")
    return cast("dict[str, Setting]", dict(raw))


def _absolute_path(value: object) -> Path:
    if not isinstance(value, str) or not Path(value).is_absolute():
        raise ValueError(f"expected an absolute file path, got {value!r}")
    return Path(value)


def _hash_value(value: object) -> str:
    if (
        not isinstance(value, str)
        or len(value) != 64
        or any(character not in "0123456789abcdef" for character in value)
    ):
        raise ValueError("invalid SHA-256")
    return value


def _number(value: object) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


def _window(value: object) -> tuple[float, float]:
    if not isinstance(value, list) or len(value) != 2 or not all(_number(part) for part in value):
        raise ValueError("invalid end-card window")
    start, end = map(float, value)
    if not 0 <= start < end:
        raise ValueError("invalid end-card window")
    return start, end
