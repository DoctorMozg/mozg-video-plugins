"""Render-time evidence linking a take to the scene and assets that produced it."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TypeVar

from animkit.errors import AnimError
from animkit.graphics import Rendered
from animkit.scene_model import Scene, SceneError
from animkit.stage_model import Stage

LOG = logging.getLogger(__name__)
RECEIPT_VERSION = 1
SourceT = TypeVar("SourceT", Scene, Stage)
_SHA256 = re.compile(r"[0-9a-f]{64}")


def sha256(path: Path) -> str:
    try:
        with path.open("rb") as handle:
            return hashlib.file_digest(handle, "sha256").hexdigest()
    except OSError as error:
        raise AnimError(f"{path} cannot be read for SHA-256: {error}") from error


def source_bytes(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as error:
        raise SceneError(f"{path} cannot be read as JSON: {error}") from error


def parse_json(path: Path, raw: bytes) -> object:
    try:
        return json.loads(raw.decode("utf-8"))
    except ValueError as error:
        raise SceneError(f"{path} cannot be read as JSON: {error}") from error


def receipt_path(take: Path) -> Path:
    return take.with_name(f"{take.name}.receipt.json")


def has_receipt(take: Path) -> bool:
    return os.path.lexists(receipt_path(take))


def _assets(source: Scene | Stage) -> set[str]:
    if isinstance(source, Scene):
        return {part.image.file for part in source.parts if part.image is not None}
    files = {item.file for item in source.objects if item.file is not None}
    files.update(frame for item in source.objects for frame in item.frames)
    if source.environment.file is not None:
        files.add(source.environment.file)
    return files


@dataclass(frozen=True)
class SourceFingerprint:
    sha256: str
    assets: dict[str, str]

    @classmethod
    def capture(cls, path: Path, raw: bytes, source: Scene | Stage) -> SourceFingerprint:
        return cls(
            hashlib.sha256(raw).hexdigest(),
            {name: sha256(path.parent / name) for name in sorted(_assets(source))},
        )

    def check_source(self, source: Path, raw: bytes) -> None:
        if self.sha256 != hashlib.sha256(raw).hexdigest():
            raise AnimError(f"source changed: {source}")

    def check_assets(self, current: SourceFingerprint) -> None:
        for name in sorted(self.assets.keys() | current.assets.keys()):
            if self.assets.get(name) != current.assets.get(name):
                raise AnimError(f"render asset changed: {name}")


@dataclass(frozen=True)
class TakeReceipt:
    input: SourceFingerprint
    take_sha256: str
    frames: int
    fps: str

    @classmethod
    def read(cls, take: Path) -> TakeReceipt | None:
        path = receipt_path(take)
        if not has_receipt(take):
            return None
        try:
            data = json.loads(path.read_bytes())
        except (OSError, ValueError) as error:
            raise AnimError(f"render receipt {path} cannot be read: {error}") from error
        if not isinstance(data, dict) or type(data.get("receipt_version")) is not int:
            raise AnimError(f"render receipt {path} needs an integer receipt_version")
        if data["receipt_version"] != RECEIPT_VERSION:
            raise AnimError(f"unsupported receipt_version {data['receipt_version']} in {path}")
        source, digest = data.get("source_sha256"), data.get("take_sha256")
        assets = data.get("assets")
        frames, fps = data.get("frames"), data.get("fps")
        if (
            not isinstance(source, str)
            or not _SHA256.fullmatch(source)
            or not isinstance(digest, str)
            or not _SHA256.fullmatch(digest)
            or not isinstance(assets, dict)
            or not all(
                isinstance(value, str) and _SHA256.fullmatch(value) for value in assets.values()
            )
            or type(frames) is not int
            or frames < 1
            or not isinstance(fps, str)
        ):
            raise AnimError(f"render receipt {path} has invalid source, asset or take facts")
        return cls(SourceFingerprint(source, assets), digest, frames, fps)

    def write(self, take: Path) -> None:
        path = receipt_path(take)
        data = {
            "receipt_version": RECEIPT_VERSION,
            "source_sha256": self.input.sha256,
            "assets": self.input.assets,
            "take_sha256": self.take_sha256,
            "frames": self.frames,
            "fps": self.fps,
        }
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent) as draft:
                draft.write(json.dumps(data, indent=2) + "\n")
                draft.flush()
                os.link(draft.name, path)
        except OSError as error:
            raise AnimError(f"render receipt {path} cannot be written: {error}") from error
        LOG.info("recorded render receipt %s", path)


def render_with_receipt(
    path: Path,
    out: Path,
    parse: Callable[[object, Path], SourceT],
    render: Callable[[SourceT, Path], Rendered],
) -> Rendered:
    if has_receipt(out):
        raise AnimError(f"{receipt_path(out)} already exists; the renderer never overwrites a file")

    raw = source_bytes(path)
    source = parse(parse_json(path, raw), path.parent)
    before = SourceFingerprint.capture(path, raw, source)
    made = render(source, out)
    try:
        final_raw = source_bytes(path)
        before.check_source(path, final_raw)
        final_source = parse(parse_json(path, final_raw), path.parent)
        before.check_assets(SourceFingerprint.capture(path, final_raw, final_source))
        TakeReceipt(before, sha256(made.path), made.frames, str(source.fps)).write(made.path)
    except AnimError as error:
        made.path.unlink(missing_ok=True)
        raise AnimError(f"render of {path} was discarded: {error}") from error
    return replace(made, seconds=float(made.frames / source.fps))
