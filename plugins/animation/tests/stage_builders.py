"""Tiny stage files built on the fly: a GLB box, cut-out PNGs and a stage that passes the reader."""

from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any

from PIL import Image

# A unit cube: 8 corners and 12 triangles, enough for a bounding box and a shadow.
_CORNERS = [(x, y, z) for x in (-0.5, 0.5) for y in (0.0, 1.0) for z in (-0.5, 0.5)]
_FACES = [
    (0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1),
    (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3),
]  # fmt: skip


def write_glb(
    path: Path, gltf_extra: dict[str, Any] | None = None, *, open_top: bool = False
) -> Path:
    """A binary glTF 2.0 cube, without its lid when `open_top`; `gltf_extra` overrides top-level
    fields of its JSON."""
    faces = _FACES[:-2] if open_top else _FACES
    points = b"".join(struct.pack("<3f", *corner) for corner in _CORNERS)
    indices = b"".join(struct.pack("<3H", *face) for face in faces)
    binary = points + indices
    gltf: dict[str, Any] = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": 8,
                "type": "VEC3",
                "min": [-0.5, 0.0, -0.5],
                "max": [0.5, 1.0, 0.5],
            },
            {"bufferView": 1, "componentType": 5123, "count": 3 * len(faces), "type": "SCALAR"},
        ],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(points)},
            {"buffer": 0, "byteOffset": len(points), "byteLength": len(indices)},
        ],
        "buffers": [{"byteLength": len(binary)}],
        **(gltf_extra or {}),
    }
    text = json.dumps(gltf).encode()
    text += b" " * (-len(text) % 4)
    binary += b"\0" * (-len(binary) % 4)
    body = struct.pack("<II", len(text), 0x4E4F534A) + text
    body += struct.pack("<II", len(binary), 0x004E4942) + binary
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 12 + len(body)) + body)
    return path


def write_card(path: Path, size: tuple[int, int] = (32, 64), mode: str = "RGBA") -> Path:
    """A figure-shaped cut-out: an opaque ellipse on a transparent field."""
    picture = Image.new(mode, size, (0, 0, 0, 0) if mode == "RGBA" else 0)
    for x in range(size[0]):
        for y in range(size[1]):
            inside = ((x - size[0] / 2) / (size[0] / 2)) ** 2 + (
                (y - size[1] / 2) / (size[1] / 2)
            ) ** 2
            if inside < 1:
                picture.putpixel((x, y), (200, 90, 70, 255) if mode == "RGBA" else 200)
    picture.save(path)
    return path


def stage_folder(folder: Path) -> dict[str, Any]:
    """Writes a box GLB and a card beside a stage that the reader accepts, and returns the stage."""
    write_glb(folder / "house.glb")
    write_card(folder / "puppet.png")
    return {
        "stage_version": 2,
        "size": [320, 568],
        "fps": 24,
        "duration_s": 1,
        "look": "miniature",
        "background": "#f4efe6",
        "camera": {
            "intent": "medium",
            "fov_y": 38,
            "position": [0, 1.6, 6],
            "target": "house",
            "keys": [{"t": 1, "position": [0, 1.4, 5]}],
        },
        "lights": [{"id": "key", "kind": "sun", "azimuth": 35, "elevation": 40, "intensity": 3}],
        "objects": [
            {"id": "house", "kind": "mesh", "file": "house.glb", "height": 2.4},
            {
                "id": "crate",
                "kind": "box",
                "size": [0.5, 0.5, 0.5],
                "against": "house",
                "side": "left",
            },
            {"id": "lamp", "kind": "cylinder", "size": [0.1, 0.4, 0.1], "on": "crate"},
            {
                "id": "puppet",
                "kind": "card",
                "image": "puppet.png",
                "height": 1.1,
                "position": [1.2, 0, 1],
            },
        ],
    }


def save_stage(folder: Path, stage: dict[str, Any]) -> Path:
    path = folder / "stage.json"
    path.write_text(json.dumps(stage), encoding="utf-8")
    return path
