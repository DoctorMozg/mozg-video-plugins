"""Fixtures of the live Claude Code tests and their offline checks."""

from __future__ import annotations

import socket
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

import pytest
from live_claude.fake_claude import FakeSpec, install
from live_claude.live_runner import LiveRunner, RunnerConfig
from live_claude.plugin_copy import THIS_PLUGIN
from live_claude.spend_book import SpendBook
from live_claude.stub_server import StubServer

LOOPBACK = ("127.0.0.1", "::1", "localhost")
Result = TypeVar("Result")


def loopback_only(
    real: Callable[..., Result], host_of: Callable[..., object]
) -> Callable[..., Result]:
    """Wraps a socket call so that only a destination on this machine goes through."""

    def guarded(*args: object, **kwargs: object) -> Result:
        host = host_of(*args)
        if host not in LOOPBACK:
            raise AssertionError(f"a test tried to reach {host!r}, which is not this machine")
        return real(*args, **kwargs)

    return guarded


def host_of_address(_sock: object, address: object) -> object:
    return address[0] if isinstance(address, tuple) else address


def host_of_lookup(host: object, *_rest: object) -> object:
    return host


@pytest.fixture(autouse=True)
def forbid_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Like the suite's guard, but a socket to this machine is fine: the fake API listens here."""
    monkeypatch.setattr(
        socket.socket, "connect", loopback_only(socket.socket.connect, host_of_address)
    )
    monkeypatch.setattr(socket, "getaddrinfo", loopback_only(socket.getaddrinfo, host_of_lookup))


@pytest.fixture
def stub_log(tmp_path: Path) -> Path:
    return tmp_path / "run" / "stub.jsonl"


@pytest.fixture
def make_stub(stub_log: Path) -> Callable[..., StubServer]:
    """Builds stubs on a frozen clock; a keyword is a tool that must fail, its value the kind."""
    stub_log.parent.mkdir(parents=True, exist_ok=True)

    def build(**failures: str) -> StubServer:
        return StubServer(stub_log, failures=failures, clock=lambda: 1000.0)

    return build


@pytest.fixture
def stub(make_stub: Callable[..., StubServer]) -> StubServer:
    return make_stub()


@pytest.fixture
def spend(tmp_path: Path) -> SpendBook:
    return SpendBook(tmp_path / "spend.jsonl")


@pytest.fixture
def runs_root(tmp_path: Path) -> Path:
    return tmp_path / "runs"


@pytest.fixture
def make_runner(tmp_path: Path, runs_root: Path, spend: SpendBook) -> Callable[..., LiveRunner]:
    """Builds runners whose `claude` is a fake that plays the given spec."""
    counter = iter(range(100))

    def build(fake: FakeSpec, plugin: Path = THIS_PLUGIN, ref: str | None = None) -> LiveRunner:
        directory = tmp_path / f"fake{next(counter)}"
        directory.mkdir()
        return LiveRunner(RunnerConfig(plugin, runs_root, install(directory, fake), ref), spend)

    return build
