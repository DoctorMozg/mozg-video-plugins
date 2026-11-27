"""What a fetched GLB holds for a three.js stage: triangles, textures, materials, extensions and its
size, with a warning for each thing that renders wrong or costs too much."""

from __future__ import annotations

import base64
import logging
import math
import struct
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from falkit.fetch_mesh import Mesh, MeshError

LOG = logging.getLogger(__name__)

# Opinion of the GLB research (2026-11-22): 30-100k triangles and 1-2k textures for a set piece;
# every pass of the stage (main, shadow, GTAO, depth of field) draws the whole mesh.
MAX_TRIANGLES = 100_000
MAX_TEXTURE_PX = 2048
# Image headers sit in the first bytes; this much always holds a JPEG's frame marker in practice.
HEADER_SCAN_BYTES = 65_536
# three.js r187's GLTFLoader throws on Draco without a DRACOLoader, which the stage does not load.
FATAL_IF_USED = ("KHR_draco_mesh_compression",)
FATAL_IF_REQUIRED = ("EXT_meshopt_compression", "KHR_meshopt_compression", "KHR_texture_basisu")
TRIANGLES, STRIP, FAN = 4, 5, 6
IDENTITY = (1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0)
Matrix = tuple[float, ...]
Json = Mapping[str, object]


@dataclass(frozen=True)
class Picture:
    """An image of the file: its type, pixel size and whether it carries an alpha channel."""

    index: int
    mime: str
    width: int
    height: int
    alpha: bool


@dataclass(frozen=True)
class MeshReport:
    triangles: int
    pictures: tuple[Picture, ...]
    # Min x, y, z then max x, y, z, in the units of the file after its node transforms.
    box: tuple[float, float, float, float, float, float] | None
    warnings: tuple[str, ...]

    def summary(self) -> str:
        sizes = ", ".join(
            f"{p.width}x{p.height} {p.mime.removeprefix('image/')}" for p in self.pictures
        )
        size = "no bounding box"
        if self.box is not None:
            low, high = self.box[:3], self.box[3:]
            size = "size " + " x ".join(f"{b - a:.3g}" for a, b in zip(low, high, strict=True))
        images = f"{len(self.pictures)} image(s)" + (f" {sizes}" if sizes else "")
        return f"{self.triangles:,} triangles; {images}; {size}"


def _list(document: Json, key: str) -> Sequence[Json]:
    found = document.get(key, [])
    if not isinstance(found, list):
        raise MeshError(f"not a glTF file: {key} must be a list")
    return [item if isinstance(item, dict) else {} for item in found]


def _number(value: object, default: float) -> float:
    return (
        float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else default
    )


def _index(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def picture_header(data: bytes) -> tuple[str, int, int, bool] | None:
    """The type, width, height and alpha of a PNG, JPEG or WebP from its first bytes, or None."""
    if data.startswith(b"\x89PNG\r\n\x1a\n") and data[12:16] == b"IHDR" and len(data) >= 26:
        width, height = struct.unpack(">II", data[16:24])
        # Colour types 4 and 6 carry alpha; a tRNS chunk is not looked for.
        return "image/png", width, height, data[25] in (4, 6)
    if data.startswith(b"\xff\xd8"):
        return _jpeg(data)
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP" and len(data) >= 30:
        return _webp(data)
    return None


def _jpeg(data: bytes) -> tuple[str, int, int, bool] | None:
    at = 2
    while at + 9 < len(data):
        if data[at] != 0xFF:
            return None
        marker = data[at + 1]
        length = struct.unpack(">H", data[at + 2 : at + 4])[0]
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            height, width = struct.unpack(">HH", data[at + 5 : at + 9])
            return "image/jpeg", width, height, False
        at += 2 + length
    return None


def _webp(data: bytes) -> tuple[str, int, int, bool] | None:
    chunk = data[12:16]
    if chunk == b"VP8X":
        alpha = bool(data[20] & 0x10)
        width = int.from_bytes(data[24:27], "little") + 1
        height = int.from_bytes(data[27:30], "little") + 1
        return "image/webp", width, height, alpha
    if chunk == b"VP8L":
        bits = int.from_bytes(data[21:25], "little")
        return "image/webp", (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1, bool(bits >> 28 & 1)
    if chunk == b"VP8 ":
        width, height = struct.unpack("<HH", data[26:30])
        return "image/webp", width & 0x3FFF, height & 0x3FFF, False
    return None


def multiply(a: Matrix, b: Matrix) -> Matrix:
    """a·b for column-major 4x4 matrices, as glTF stores them."""
    return tuple(
        sum(a[k * 4 + row] * b[col * 4 + k] for k in range(4))
        for col in range(4)
        for row in range(4)
    )


def local_matrix(node: Json) -> Matrix:
    matrix = node.get("matrix")
    if isinstance(matrix, list) and len(matrix) == 16:
        return tuple(_number(v, 0.0) for v in matrix)
    t = node.get("translation") if isinstance(node.get("translation"), list) else [0, 0, 0]
    r = node.get("rotation") if isinstance(node.get("rotation"), list) else [0, 0, 0, 1]
    s = node.get("scale") if isinstance(node.get("scale"), list) else [1, 1, 1]
    tx, ty, tz = (_number(v, 0.0) for v in t[:3])  # type: ignore[index]
    x, y, z, w = (_number(v, 0.0) for v in r[:4])  # type: ignore[index]
    sx, sy, sz = (_number(v, 1.0) for v in s[:3])  # type: ignore[index]
    return (
        (1 - 2 * (y * y + z * z)) * sx, 2 * (x * y + z * w) * sx, 2 * (x * z - y * w) * sx, 0.0,
        2 * (x * y - z * w) * sy, (1 - 2 * (x * x + z * z)) * sy, 2 * (y * z + x * w) * sy, 0.0,
        2 * (x * z + y * w) * sz, 2 * (y * z - x * w) * sz, (1 - 2 * (x * x + y * y)) * sz, 0.0,
        tx, ty, tz, 1.0,
    )  # fmt: skip


class MeshInspector:
    """Reads one GLB that `read_mesh` accepted; `path` is the same file."""

    def inspect(self, path: Path, mesh: Mesh) -> MeshReport:
        if not isinstance(path, Path):
            raise ValueError(f"path must be a Path, got {path!r}")
        document = mesh.document
        warnings: list[str] = []
        triangles = self._triangles(document)
        if triangles > MAX_TRIANGLES:
            warnings.append(
                f"{triangles:,} triangles, over the {MAX_TRIANGLES:,} of a stage set piece; "
                "ask for fewer (face_count, face_limit, target_polycount or decimation_target)"
            )
        pictures = self._pictures(path, mesh, warnings)
        for picture in pictures:
            if max(picture.width, picture.height) > MAX_TEXTURE_PX:
                warnings.append(
                    f"image {picture.index} is {picture.width}x{picture.height}, over "
                    f"{MAX_TEXTURE_PX}; it costs memory in every pass, so shrink it at load or "
                    "ask for a smaller texture_size where the model takes one"
                )
        warnings += self._materials(document, {p.index: p for p in pictures})
        warnings += self._extensions(document)
        report = MeshReport(triangles, tuple(pictures), self._box(document), tuple(warnings))
        LOG.info("%s: %s, %d warning(s)", path.name, report.summary(), len(warnings))
        return report

    @staticmethod
    def _triangles(document: Json) -> int:
        accessors = _list(document, "accessors")
        total = 0
        for each in _list(document, "meshes"):
            primitives = each.get("primitives", [])
            for primitive in primitives if isinstance(primitives, list) else []:
                if not isinstance(primitive, dict):
                    continue
                attributes = primitive.get("attributes", {})
                source = _index(primitive.get("indices"))
                if source is None and isinstance(attributes, dict):
                    source = _index(attributes.get("POSITION"))
                if source is None or source >= len(accessors):
                    continue
                count = int(_number(accessors[source].get("count"), 0))
                mode = int(_number(primitive.get("mode"), TRIANGLES))
                total += (
                    count // 3
                    if mode == TRIANGLES
                    else max(0, count - 2)
                    if mode in (STRIP, FAN)
                    else 0
                )
        return total

    def _pictures(self, path: Path, mesh: Mesh, warnings: list[str]) -> list[Picture]:
        views = _list(mesh.document, "bufferViews")
        found: list[Picture] = []
        for index, image in enumerate(_list(mesh.document, "images")):
            data = self._image_bytes(path, mesh, image, views)
            header = None if data is None else picture_header(data)
            if header is None:
                warnings.append(f"image {index} could not be read (external file or unknown type)")
                continue
            found.append(Picture(index, *header))
        return found

    @staticmethod
    def _image_bytes(path: Path, mesh: Mesh, image: Json, views: Sequence[Json]) -> bytes | None:
        uri = image.get("uri")
        if isinstance(uri, str):
            if not uri.startswith("data:") or ";base64," not in uri:
                return None
            encoded = uri.split(";base64,", 1)[1][: HEADER_SCAN_BYTES * 4 // 3]
            return base64.b64decode(encoded[: len(encoded) // 4 * 4])
        view = _index(image.get("bufferView"))
        if view is None or view >= len(views) or mesh.binary_span is None:
            return None
        start = mesh.binary_span[0] + int(_number(views[view].get("byteOffset"), 0))
        length = min(int(_number(views[view].get("byteLength"), 0)), HEADER_SCAN_BYTES)
        with path.open("rb") as file:
            file.seek(start)
            return file.read(length)

    @staticmethod
    def _materials(document: Json, pictures: Mapping[int, Picture]) -> list[str]:
        textures = _list(document, "textures")
        warnings = []
        for index, material in enumerate(_list(document, "materials")):
            name = f"material {index}" + (f" ({material['name']})" if material.get("name") else "")
            pbr = material.get("pbrMetallicRoughness")
            pbr = pbr if isinstance(pbr, dict) else {}
            if "metallicFactor" not in pbr and "metallicRoughnessTexture" not in pbr:
                warnings.append(
                    f"{name} has no metallic factor and no metal-rough map, so glTF reads it as "
                    "metal 1.0, black without an environment; set metalness 0, roughness 0.85"
                )
            colour = pbr.get("baseColorTexture")
            texture = _index(colour.get("index")) if isinstance(colour, dict) else None
            picture = None
            if texture is not None and texture < len(textures):
                source = textures[texture].get("source")
                extensions = textures[texture].get("extensions")
                if isinstance(extensions, dict):
                    for value in extensions.values():
                        if isinstance(value, dict) and _index(value.get("source")) is not None:
                            source = value["source"]
                picture = pictures.get(source) if isinstance(source, int) else None
            mode = material.get("alphaMode", "OPAQUE")
            if picture is not None and picture.alpha and mode == "OPAQUE":
                warnings.append(
                    f"{name} is OPAQUE but its base colour image carries alpha, so cut-out parts "
                    "show as solid; set alphaTest 0.5 on the material"
                )
        return warnings

    @staticmethod
    def _extensions(document: Json) -> list[str]:
        used = document.get("extensionsUsed", [])
        required = document.get("extensionsRequired", [])
        used = used if isinstance(used, list) else []
        required = required if isinstance(required, list) else []
        return [
            f"uses {name}, which the stage's GLTFLoader cannot decode; ask for an uncompressed GLB"
            for name in (*FATAL_IF_USED, *FATAL_IF_REQUIRED)
            if (name in used and name in FATAL_IF_USED) or name in required
        ]

    def _box(self, document: Json) -> tuple[float, float, float, float, float, float] | None:
        nodes = _list(document, "nodes")
        scenes = _list(document, "scenes")
        chosen = _index(document.get("scene")) or 0
        roots: list[object] = []
        if chosen < len(scenes) and isinstance(scenes[chosen].get("nodes"), list):
            roots = list(scenes[chosen]["nodes"])  # type: ignore[call-overload]
        low = [math.inf] * 3
        high = [-math.inf] * 3
        stack: list[tuple[object, Matrix]] = [(root, IDENTITY) for root in roots]
        seen: set[int] = set()
        while stack:
            index, parent = stack.pop()
            node_index = _index(index)
            if node_index is None or node_index >= len(nodes) or node_index in seen:
                continue
            seen.add(node_index)
            node = nodes[node_index]
            world = multiply(parent, local_matrix(node))
            mesh = _index(node.get("mesh"))
            if mesh is not None:
                for corner in self._corners(document, mesh):
                    point = [
                        sum(world[k * 4 + row] * (*corner, 1.0)[k] for k in range(4))
                        for row in range(3)
                    ]
                    low = [min(a, b) for a, b in zip(low, point, strict=True)]
                    high = [max(a, b) for a, b in zip(high, point, strict=True)]
            children = node.get("children", [])
            stack += [(child, world) for child in children] if isinstance(children, list) else []
        if math.inf in low:
            return None
        return (low[0], low[1], low[2], high[0], high[1], high[2])

    @staticmethod
    def _corners(document: Json, mesh: int) -> list[tuple[float, float, float]]:
        meshes = _list(document, "meshes")
        accessors = _list(document, "accessors")
        corners = []
        primitives = meshes[mesh].get("primitives", []) if mesh < len(meshes) else []
        for primitive in primitives if isinstance(primitives, list) else []:
            attributes = primitive.get("attributes") if isinstance(primitive, dict) else None
            position = _index(attributes.get("POSITION")) if isinstance(attributes, dict) else None
            if position is None or position >= len(accessors):
                continue
            low, high = accessors[position].get("min"), accessors[position].get("max")
            if not (
                isinstance(low, list) and isinstance(high, list) and len(low) == len(high) == 3
            ):
                continue
            for x in (low[0], high[0]):
                for y in (low[1], high[1]):
                    for z in (low[2], high[2]):
                        corners.append((_number(x, 0.0), _number(y, 0.0), _number(z, 0.0)))
        return corners
