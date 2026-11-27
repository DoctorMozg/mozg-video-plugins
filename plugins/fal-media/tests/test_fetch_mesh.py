"""A mesh is a binary glTF file: its layout is checked, and ffprobe never reads it."""

from __future__ import annotations

import json
import struct
from pathlib import Path

import pytest
from fal_fetch_docs import STILL_PICTURE, a_job, media_reply, names, only, rig
from falkit.fetch import Fetched, Rejected
from falkit.fetch_mesh import BIN_CHUNK, JSON_CHUNK, MeshError, read_companion, read_mesh

ONE_MESH = {"asset": {"version": "2.0"}, "meshes": [{"primitives": []}], "materials": [{}, {}]}
# Trellis 2 packs its textures as WebP with no PNG fallback (fal-ai/trellis-2, 2026-11-16).
WEBP_MESH = {**ONE_MESH, "extensionsRequired": ["EXT_texture_webp"]}
MESH_URL = "https://v3b.fal.media/files/b/0ab1/model.glb"


def glb(
    document: object = ONE_MESH,
    binary: bytes = b"\x00" * 16,
    *,
    magic: bytes = b"glTF",
    version: int = 2,
    length_delta: int = 0,
    first_chunk: int = JSON_CHUNK,
) -> bytes:
    """A GLB file: the header, a JSON chunk padded with spaces, and a binary chunk."""
    text = json.dumps(document).encode()
    text += b" " * (-len(text) % 4)
    chunks = struct.pack("<II", len(text), first_chunk) + text
    if binary:
        chunks += struct.pack("<II", len(binary), BIN_CHUNK) + binary
    total = 12 + len(chunks)
    return struct.pack("<4sII", magic, version, total + length_delta) + chunks


def written(tmp_path: Path, body: bytes) -> Path:
    path = tmp_path / "model.glb"
    path.write_bytes(body)
    return path


class TestReadMesh:
    def test_a_whole_file_is_read_as_its_meshes_and_materials(self, tmp_path: Path) -> None:
        mesh = read_mesh(written(tmp_path, glb()))
        assert (mesh.meshes, mesh.materials, mesh.has_binary) == (1, 2, True)

    def test_a_mesh_with_no_binary_chunk_is_kept(self, tmp_path: Path) -> None:
        assert not read_mesh(written(tmp_path, glb(binary=b""))).has_binary

    def test_the_extensions_a_reader_needs_are_named(self, tmp_path: Path) -> None:
        assert read_mesh(written(tmp_path, glb())).required_extensions == ()
        mesh = read_mesh(written(tmp_path, glb(WEBP_MESH)))
        assert mesh.required_extensions == ("EXT_texture_webp",)

    @pytest.mark.parametrize(
        ("body", "problem"),
        [
            pytest.param(b"", "shorter than its 12-byte header", id="empty"),
            pytest.param(glb(magic=b"RIFF"), "starts with b'RIFF'", id="not glb"),
            pytest.param(glb(version=1), "version 1", id="glTF 1"),
            pytest.param(glb()[:-4], "header says", id="cut short"),
            pytest.param(glb(length_delta=4) + b"\x00" * 4, "chunk header is cut", id="tail"),
            pytest.param(glb(first_chunk=BIN_CHUNK), "first chunk is not a JSON", id="bin first"),
            pytest.param(struct.pack("<4sII", b"glTF", 2, 12), "no JSON chunk", id="header only"),
            pytest.param(glb({"asset": {}}, b"")[:-2] + b"{{", "not JSON", id="broken json"),
            pytest.param(glb({"meshes": [{}]}), "no asset object", id="no asset"),
            pytest.param(glb({"asset": {}, "meshes": {}}), "meshes must be a list", id="meshes"),
            pytest.param(glb({"asset": {}}), "holds no mesh", id="no mesh"),
            pytest.param(
                glb({**ONE_MESH, "extensionsRequired": "EXT_texture_webp"}),
                "extensionsRequired must be a list of names",
                id="extensions",
            ),
        ],
    )
    def test_a_file_that_is_no_mesh_is_refused_with_what_is_wrong(
        self, tmp_path: Path, body: bytes, problem: str
    ) -> None:
        with pytest.raises(MeshError, match=problem):
            read_mesh(written(tmp_path, body))

    def test_a_chunk_that_runs_past_the_end_is_refused(self, tmp_path: Path) -> None:
        body = bytearray(glb())
        json_length = struct.unpack_from("<I", body, 12)[0]
        struct.pack_into("<I", body, 20 + json_length, 10_000)
        with pytest.raises(MeshError, match="runs to byte"):
            read_mesh(written(tmp_path, bytes(body)))


class TestReadCompanion:
    @pytest.mark.parametrize(
        ("suffix", "body"),
        [
            pytest.param(".obj", b"# made by fal\nmtllib model.mtl\nv 0 0 0\n", id="obj"),
            pytest.param(".mtl", b"newmtl skin\nKd 1 1 1\n", id="mtl"),
            pytest.param(".fbx", b"Kaydara FBX Binary  \x00\x1a\x00", id="binary fbx"),
            pytest.param(".usdz", b"PK\x03\x04rest", id="usdz"),
        ],
    )
    def test_each_format_is_known_by_its_opening(
        self, tmp_path: Path, suffix: str, body: bytes
    ) -> None:
        path = tmp_path / "model.part"
        path.write_bytes(body)
        assert read_companion(path, suffix) == suffix[1:]

    @pytest.mark.parametrize(
        ("suffix", "body", "problem"),
        [
            pytest.param(".obj", b"# only a comment\n", "names no vertex", id="obj"),
            pytest.param(".mtl", b"Kd 1 1 1\n", "names no material", id="mtl"),
            pytest.param(".fbx", b"<html>", "not an FBX", id="fbx"),
            pytest.param(".usdz", b"<html>", "no zip", id="usdz"),
            pytest.param(".stl", b"solid", "no check for a .stl", id="unknown"),
        ],
    )
    def test_a_file_that_is_not_its_format_is_refused(
        self, tmp_path: Path, suffix: str, body: bytes, problem: str
    ) -> None:
        path = tmp_path / "model.part"
        path.write_bytes(body)
        with pytest.raises(MeshError, match=problem):
            read_companion(path, suffix)


class TestFetchOfAMesh:
    def test_it_is_kept_hashed_and_never_given_to_ffprobe(self, tmp_path: Path) -> None:
        folder, body = tmp_path / "out", glb()
        fetching = rig([media_reply(body, "model/gltf-binary")])

        outcome = only(fetching, a_job(folder, MESH_URL, kind="mesh"))

        assert isinstance(outcome, Fetched)
        assert (outcome.path, outcome.size, outcome.probe.format_name) == (
            folder / "call.glb",
            len(body),
            "glb",
        )
        assert [args[:2] for args, _ in fetching.runner.calls] == [("ffprobe", "-version")]

    def test_a_mesh_is_kept_with_its_inspection_and_extension_notes(self, tmp_path: Path) -> None:
        fetching = rig([media_reply(glb(WEBP_MESH), "model/gltf-binary")])

        outcome = only(fetching, a_job(tmp_path / "out", MESH_URL, kind="mesh"))

        assert isinstance(outcome, Fetched)
        metal = (
            "has no metallic factor and no metal-rough map, so glTF reads it as metal 1.0, "
            "black without an environment; set metalness 0, roughness 0.85"
        )
        assert outcome.notes == (
            "0 triangles; 0 image(s); no bounding box",
            f"material 0 {metal}",
            f"material 1 {metal}",
            "needs the glTF extension EXT_texture_webp; a viewer without it drops what it carries",
        )

    def test_a_link_with_no_suffix_is_named_by_the_type_the_server_sent(
        self, tmp_path: Path
    ) -> None:
        folder = tmp_path / "out"
        fetching = rig([media_reply(glb(), "model/gltf-binary")])

        outcome = only(fetching, a_job(folder, "https://v3.fal.media/files/a/out"))

        assert isinstance(outcome, Fetched)
        assert names(folder) == ["call.glb"]

    @pytest.mark.parametrize(
        ("url", "body", "kind", "problem"),
        [
            pytest.param(MESH_URL, glb(), "video", "a 3D model, but a video", id="asked a video"),
            # A link of no known suffix is named .glb, so it has to be one.
            pytest.param(
                "https://v3b.fal.media/files/b/0ab1/model.stl",
                b"solid cube of twelve",
                "mesh",
                "starts with",
                id="unknown format",
            ),
            pytest.param(MESH_URL, glb()[:-4], "mesh", "header says", id="cut short"),
        ],
    )
    def test_a_file_that_is_not_the_mesh_asked_for_is_set_aside(
        self, tmp_path: Path, url: str, body: bytes, kind: str, problem: str
    ) -> None:
        folder = tmp_path / "out"
        fetching = rig([media_reply(body, "application/octet-stream")])

        outcome = only(fetching, a_job(folder, url, kind=kind))

        assert isinstance(outcome, Rejected)
        assert problem in outcome.problems[0]
        assert not any(name.endswith((".glb", ".stl")) for name in names(folder))

    def test_every_file_of_a_hunyuan_call_is_checked_and_kept(self, tmp_path: Path) -> None:
        """Hunyuan 3D returns a GLB, an OBJ with its MTL, a texture and a thumbnail."""
        folder, base = tmp_path / "out", "https://v3b.fal.media/files/b/0ab1/"
        bodies = [glb(), b"v 0 0 0\n", b"newmtl a\n", b"\x89PNG", b"\x89PNG"]
        files = ["model.glb", "model.obj", "model.mtl", "texture.png", "preview.png"]
        fetching = rig([media_reply(body, None) for body in bodies], STILL_PICTURE, STILL_PICTURE)

        outcomes = list(
            fetching.fetcher.fetch(a_job(folder, *(base + f for f in files), kind="mesh"))
        )

        assert [type(outcome) for outcome in outcomes] == [Fetched] * 5
        assert [o.probe.format_name for o in outcomes if isinstance(o, Fetched)][:3] == [
            "glb",
            "obj",
            "mtl",
        ]
