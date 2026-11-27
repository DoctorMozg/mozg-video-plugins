"""The GLB inspection of a fetched set piece: counts, image headers, the box, and each fault."""

from __future__ import annotations

import base64
import io
import json
import math
import struct
from pathlib import Path
from typing import Any

import pytest
from falkit.fetch_mesh import BIN_CHUNK, JSON_CHUNK, read_mesh
from falkit.mesh_inspect import MeshInspector, MeshReport, picture_header
from PIL import Image


def encoded(mode: str, size: tuple[int, int], form: str, **options: Any) -> bytes:  # noqa: ANN401
    buffer = io.BytesIO()
    Image.new(mode, size, (200, 120, 80, 128)[: len(mode)]).save(buffer, form, **options)
    return buffer.getvalue()


PNG_RGB = encoded("RGB", (64, 32), "PNG")
PNG_RGBA = encoded("RGBA", (64, 32), "PNG")


def glb(document: dict[str, Any], images: tuple[bytes, ...] = ()) -> bytes:
    """A GLB whose BIN chunk holds `images` back to back, each with its buffer view."""
    blob, views = b"", []
    for data in images:
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(data)})
        blob += data + b"\x00" * (-len(data) % 4)
    if images:
        document = {**document, "bufferViews": views, "buffers": [{"byteLength": len(blob)}]}
        document.setdefault(
            "images", [{"bufferView": i, "mimeType": "x"} for i in range(len(images))]
        )
    text = json.dumps(document).encode()
    text += b" " * (-len(text) % 4)
    chunks = struct.pack("<II", len(text), JSON_CHUNK) + text
    chunks += struct.pack("<II", len(blob or b"\x00" * 4), BIN_CHUNK) + (blob or b"\x00" * 4)
    return struct.pack("<4sII", b"glTF", 2, 12 + len(chunks)) + chunks


def model(**extra: Any) -> dict[str, Any]:  # noqa: ANN401
    """One indexed triangle mesh of 2 x 1 x 0.5 units under one node, with a matte material."""
    document: dict[str, Any] = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "accessors": [
            {"count": 300, "min": [-1, 0, -0.25], "max": [1, 1, 0.25]},
            {"count": 600},
        ],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "material": 0}]}],
        "materials": [{"pbrMetallicRoughness": {"metallicFactor": 0}}],
    }
    document.update(extra)
    return document


def inspected(
    tmp_path: Path, document: dict[str, Any], images: tuple[bytes, ...] = ()
) -> MeshReport:
    path = tmp_path / "piece.glb"
    path.write_bytes(glb(document, images))
    return MeshInspector().inspect(path, read_mesh(path))


class TestHeaders:
    @pytest.mark.parametrize(
        ("data", "expected"),
        [
            (PNG_RGB, ("image/png", 64, 32, False)),
            (PNG_RGBA, ("image/png", 64, 32, True)),
            (encoded("RGB", (300, 20), "JPEG"), ("image/jpeg", 300, 20, False)),
            (encoded("RGB", (48, 16), "WEBP", quality=80), ("image/webp", 48, 16, False)),
            (encoded("RGBA", (48, 16), "WEBP", lossless=True), ("image/webp", 48, 16, True)),
            (b"GIF89a....", None),
        ],
    )
    def test_the_type_size_and_alpha_come_from_the_first_bytes(
        self, data: bytes, expected: tuple[str, int, int, bool] | None
    ) -> None:
        assert picture_header(data) == expected


class TestCounts:
    def test_a_clean_piece_is_counted_and_has_no_warning(self, tmp_path: Path) -> None:
        report = inspected(tmp_path, model(), (PNG_RGB,))

        assert report.triangles == 200
        assert [(p.mime, p.width, p.height) for p in report.pictures] == [("image/png", 64, 32)]
        assert report.box == (-1, 0, -0.25, 1, 1, 0.25)
        assert report.warnings == ()
        assert report.summary() == "200 triangles; 1 image(s) 64x32 png; size 2 x 1 x 0.5"

    def test_strips_and_unindexed_primitives_are_counted(self, tmp_path: Path) -> None:
        primitives = [{"attributes": {"POSITION": 0}}, {"attributes": {"POSITION": 0}, "mode": 5}]

        report = inspected(tmp_path, model(meshes=[{"primitives": primitives}]))

        assert report.triangles == 100 + 298

    def test_the_box_follows_the_node_transforms(self, tmp_path: Path) -> None:
        # A quarter turn about x on a child node, as Hunyuan writes it, under a scaled parent.
        half = math.sqrt(0.5)
        nodes = [{"children": [1], "scale": [2, 2, 2]}, {"mesh": 0, "rotation": [half, 0, 0, half]}]

        report = inspected(tmp_path, model(nodes=nodes))

        assert report.box == pytest.approx((-2, -0.5, 0, 2, 0.5, 2), abs=1e-9)

    def test_a_data_uri_image_is_read(self, tmp_path: Path) -> None:
        uri = "data:image/png;base64," + base64.b64encode(PNG_RGBA).decode()

        report = inspected(tmp_path, model(images=[{"uri": uri}]))

        assert report.pictures[0].alpha


class TestFaults:
    def test_too_many_triangles_names_the_face_count_inputs(self, tmp_path: Path) -> None:
        accessors = [{"count": 3, "min": [0, 0, 0], "max": [1, 1, 1]}, {"count": 300_003}]

        report = inspected(tmp_path, model(accessors=accessors))

        assert report.warnings == (
            "100,001 triangles, over the 100,000 of a stage set piece; ask for fewer "
            "(face_count, face_limit, target_polycount or decimation_target)",
        )

    def test_a_texture_over_2048_is_named_with_its_size(self, tmp_path: Path) -> None:
        report = inspected(tmp_path, model(), (encoded("RGB", (4096, 8), "JPEG"),))

        assert report.warnings[0].startswith("image 0 is 4096x8, over 2048")

    def test_a_material_without_metal_reads_as_metal(self, tmp_path: Path) -> None:
        materials = [{"name": "crate"}, {"pbrMetallicRoughness": {"metallicRoughnessTexture": {}}}]

        report = inspected(tmp_path, model(materials=materials))

        assert len(report.warnings) == 1
        assert report.warnings[0].startswith("material 0 (crate) has no metallic factor")

    @pytest.mark.parametrize(("mode", "faults"), [("OPAQUE", 1), ("MASK", 0), ("BLEND", 0)])
    def test_an_opaque_material_over_an_alpha_image_is_flagged(
        self, tmp_path: Path, mode: str, faults: int
    ) -> None:
        pbr = {"metallicFactor": 0, "baseColorTexture": {"index": 0}}
        # TRELLIS.2 points the texture at its WebP through EXT_texture_webp.
        texture = {"extensions": {"EXT_texture_webp": {"source": 0}}}
        document = model(
            materials=[{"alphaMode": mode, "pbrMetallicRoughness": pbr}], textures=[texture]
        )

        report = inspected(tmp_path, document, (encoded("RGBA", (8, 8), "WEBP", lossless=True),))

        assert sum("alphaTest" in w for w in report.warnings) == faults

    @pytest.mark.parametrize(
        ("extensions", "faults"),
        [
            ({"extensionsUsed": ["KHR_draco_mesh_compression"]}, 1),
            ({"extensionsUsed": ["EXT_meshopt_compression"]}, 0),
            ({"extensionsRequired": ["EXT_meshopt_compression"]}, 1),
            ({"extensionsRequired": ["KHR_texture_basisu"]}, 1),
            ({"extensionsUsed": ["KHR_materials_specular"]}, 0),
        ],
    )
    def test_extensions_the_loader_cannot_decode_are_flagged(
        self, tmp_path: Path, extensions: dict[str, list[str]], faults: int
    ) -> None:
        report = inspected(tmp_path, model(**extensions))

        assert sum("cannot decode" in w for w in report.warnings) == faults

    def test_an_external_image_is_reported_unread(self, tmp_path: Path) -> None:
        report = inspected(tmp_path, model(images=[{"uri": "texture.png"}]))

        assert report.pictures == ()
        assert report.warnings == ("image 0 could not be read (external file or unknown type)",)

    def test_a_mesh_without_a_scene_has_no_box(self, tmp_path: Path) -> None:
        document = model()
        del document["scenes"]

        assert inspected(tmp_path, document).box is None
