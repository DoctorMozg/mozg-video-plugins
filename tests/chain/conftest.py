"""Fixtures of the chain tests: one media maker for the run, one workshop folder per request."""

from __future__ import annotations

import socket
from pathlib import Path

import pytest

from .media import Media
from .workshop import MakeWorkshop, Workshop


@pytest.fixture(autouse=True)
def forbid_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Makes any attempt of the test process to open a socket fail the test."""

    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("a test tried to use the network")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


@pytest.fixture(scope="session")
def media() -> Media:
    return Media()


@pytest.fixture(scope="module")
def make_workshop(tmp_path_factory: pytest.TempPathFactory, media: Media) -> MakeWorkshop:
    """A new workshop in a folder of its own, kept for as long as the test module runs."""

    def make(name: str) -> Workshop:
        folder: Path = tmp_path_factory.mktemp(name)
        return Workshop(folder, media)

    return make
