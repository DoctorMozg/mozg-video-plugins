"""Packages written with the files they name, runs of `package seal`, and readers of the result."""

from __future__ import annotations

import hashlib
import io
import itertools
import json
from collections.abc import Callable
from pathlib import Path

import pytest
from document_edits import Json
from dramakit.cli import CommandLine
from dramakit.export_cli import package_command
from dramakit.sources import Sources
from dramakit.toolchain import Toolchain

Answer = tuple[int, str, str]
Run = Callable[..., Answer]
WriteWhole = Callable[..., Path]
MakeSources = Callable[..., Sources]
MakeDocument = Callable[..., Json]

STUB = Toolchain({"dramakit": "9.9.9"}, "d" * 64)

# The files the footage example names, which the contract examples do not ship.
KITCHEN_FILES = ("A001_C003.mov", "A001_C003.srt", "A001_C007.mov", "after-photo.jpg")
# The kitchen example's two cues from outside, given the files that hold their sound.
CUE_FILES = {"audio_cues[0].file": "sfx/crash.wav", "audio_cues[1].file": "bed.wav"}


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def put_files(folder: Path, *names: str) -> dict[str, str]:
    """Writes a file of its own bytes for each name; gives the sha256 of each by name."""
    hashes = {}
    for name in names:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(f"the bytes of {name}\n".encode() * 3)
        hashes[name] = sha256_of(folder / name)
    return hashes


def stored(path: Path) -> Json:
    found: Json = json.loads(path.read_text(encoding="utf-8"))
    return found


def provenance_of(package: Path) -> Json:
    found: Json = stored(package)["tail"]["provenance"]
    return found


def script_of(package: Path) -> Path:
    return package.parent / str(stored(package)["script"]["file"])


@pytest.fixture
def write_whole(make_document: MakeDocument, examples_dir: Path, tmp_path: Path) -> WriteWhole:
    """Writes a document, which a test may have cut or edited, in a folder of its own, with the
    script of the example `base` beside it; gives the path of the package file. `script` replaces
    the text of the script and `text` the text of the package file. A script file that the
    document names outside the folder, or not at all, is not written.
    """
    folders = itertools.count()

    def write(
        document: Json, *, base: str = "harbour", script: str | None = None, text: str | None = None
    ) -> Path:
        folder = tmp_path / f"package-{next(folders)}"
        folder.mkdir()
        example = examples_dir / make_document(base=base)["script"]["file"]
        body = script if script is not None else example.read_text(encoding="utf-8")
        name = document["script"].get("file")
        if name and not Path(name).is_absolute() and ".." not in Path(name).parts:
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_text(body, encoding="utf-8")
        path = folder / f"{document['package_id']}.json"
        path.write_text(text or json.dumps(document, indent=2) + "\n", encoding="utf-8")
        return path

    return write


@pytest.fixture
def run_seal(make_sources: MakeSources) -> Run:
    """Runs `dramakit package seal`; the tools it records are `STUB` unless a test gives others."""

    def run(*argv: str, toolchain: Toolchain | Callable[[], Toolchain] = STUB) -> Answer:
        out, err = io.StringIO(), io.StringIO()
        provider = toolchain if callable(toolchain) else lambda: toolchain
        command = package_command(make_sources(), toolchain=provider)
        status = CommandLine("dramakit", [command]).run(["package", "seal", *argv], out, err)
        return status, out.getvalue(), err.getvalue()

    return run


@pytest.fixture
def harbour_file(make_document: MakeDocument, write_whole: WriteWhole) -> Path:
    """The package file of the harbour example, with its script beside it."""
    return write_whole(make_document())


@pytest.fixture
def kitchen_file(make_document: MakeDocument, write_whole: WriteWhole) -> Path:
    """The footage example, with the files it names written beside it."""
    package = write_whole(make_document(base="kitchen"), base="kitchen")
    put_files(package.parent, *KITCHEN_FILES)
    return package
