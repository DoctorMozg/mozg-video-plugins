"""Fixtures of the export tests that read files: a package folder with tiny sounds in it."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from dramakit.export_refs import Folders

SONG_FILE = "audio/song.wav"
CRASH_FILE = "sfx/crash.wav"
BED_FILE = "music/bed.wav"
VOCAL_FILE = "audio/vocals.wav"
SOUND_FILES = (SONG_FILE, CRASH_FILE, BED_FILE, VOCAL_FILE)


def _content(name: str) -> bytes:
    # The content differs by name, so no two of the sounds share a hash.
    return f"RIFF {name}".encode()


def sha_of(name: str) -> str:
    """The sha256 of the tiny sound that `pack` writes at `name`."""
    return hashlib.sha256(_content(name)).hexdigest()


@pytest.fixture
def pack(tmp_path: Path) -> Path:
    """A package folder with a tiny sound at each of `SOUND_FILES`."""
    for name in SOUND_FILES:
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_bytes(_content(name))
    return tmp_path


@pytest.fixture
def beside(pack: Path) -> Folders:
    """The manifest is written in the folder of the package."""
    return Folders(pack, pack)


@pytest.fixture
def bare(tmp_path_factory: pytest.TempPathFactory) -> Folders:
    """A package folder with no sound in it."""
    folder = tmp_path_factory.mktemp("bare")
    return Folders(folder, folder)
