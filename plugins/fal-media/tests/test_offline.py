"""The suite-wide guard against the network: every test runs with sockets that refuse to open."""

from __future__ import annotations

import socket
from collections.abc import Callable

import pytest

LOCAL = ("127.0.0.1", 9)

Attempt = Callable[[], object]


def create_connection() -> object:
    return socket.create_connection(LOCAL)


def connect_a_socket() -> None:
    with socket.socket() as sock:
        sock.connect(LOCAL)


def look_up_a_host() -> object:
    return socket.getaddrinfo("queue.fal.run", 443)


ATTEMPTS: dict[str, Attempt] = {
    "create_connection": create_connection,
    "connect": connect_a_socket,
    "getaddrinfo": look_up_a_host,
}


class TestNoNetwork:
    @pytest.mark.parametrize("attempt", ATTEMPTS.values(), ids=ATTEMPTS.keys())
    def test_a_way_to_reach_the_network_fails_the_test_that_takes_it(
        self, attempt: Attempt
    ) -> None:
        with pytest.raises(AssertionError, match="a test tried to use the network"):
            attempt()

    def test_a_socket_that_is_never_connected_still_works(self) -> None:
        with socket.socket() as sock:
            assert sock.fileno() >= 0
