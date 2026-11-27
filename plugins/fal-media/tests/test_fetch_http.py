"""The transport: what goes on the wire, what comes back, and what never does."""

from __future__ import annotations

import http.client
import io
import logging
import socket
import ssl
import urllib.error
from pathlib import Path

import pytest
from fal_fetch_docs import (
    FULLWIDTH_TWELVE,
    FakeHTTPS,
    FakeReply,
    canned_response,
    http_response,
    log_messages,
)
from falkit.config import HTTP_TIMEOUT_SECONDS
from falkit.fetch_http import (
    Reply,
    Request,
    TransportError,
    UrllibTransport,
    build_opener,
    check_header,
    declared_length,
    status_message,
    tls_context,
)

URL = "https://v3b.fal.media/files/a/clip.mp4"
SIGNED = "https://uploads.example.com/put/obj?X-Signature=SECRETSIGNATURE"


def transport_for(
    *script: http.client.HTTPResponse | Exception,
) -> tuple[UrllibTransport, FakeHTTPS]:
    handler = FakeHTTPS(*script)
    return UrllibTransport(build_opener(handler, proxies={})), handler


def read_all(reply: Reply) -> bytes:
    chunks = []
    while chunk := reply.read(7):
        chunks.append(chunk)
    return b"".join(chunks)


FORBIDDEN = [
    "authorization",
    "proxy-authorization",
    "cookie",
    "host",
    "content-length",
    "transfer-encoding",
    "connection",
]
FORBIDDEN_SPELLINGS = [
    spelled for name in FORBIDDEN for spelled in (name, name.upper(), name.title())
]


class Reading:
    """A body that only reads: no file number, no seeking, nothing a file would offer."""

    def __init__(self, source: io.BytesIO) -> None:
        self._source = source

    def read(self, size: int = -1, /) -> bytes:
        return self._source.read(size)


@pytest.fixture
def clip(tmp_path: Path) -> Path:
    path = tmp_path / "clip.bin"
    path.write_bytes(bytes(range(256)) * 40)
    return path


class TestRequestRules:
    def test_a_plain_get_is_valid(self) -> None:
        request = Request("GET", URL)

        assert (request.headers, request.body, request.length) == ({}, None, None)
        assert request.timeout == HTTP_TIMEOUT_SECONDS

    def test_a_put_with_a_body_and_its_length_is_valid(self, clip: Path) -> None:
        with clip.open("rb") as body:
            assert Request("PUT", SIGNED, body=body, length=10240).length == 10240

    @pytest.mark.parametrize(
        "url",
        [
            "http://v3.fal.media/x?SECRETSIGNATURE",
            "ftp://v3.fal.media/x?SECRETSIGNATURE",
            "file:///etc/passwd?SECRETSIGNATURE",
            "//v3.fal.media/x?SECRETSIGNATURE",
            "https://v3.fal.media/a b?SECRETSIGNATURE",
            "https://v3.fal.media/a\nb?SECRETSIGNATURE",
            "https://v3.fal.media/\x00?SECRETSIGNATURE",
            "https://v3.fal.media/\u0444?SECRETSIGNATURE",
            "",
            5,
            None,
        ],
    )
    def test_an_address_that_is_not_a_plain_https_one_is_refused_without_being_shown(
        self, url: object
    ) -> None:
        with pytest.raises(ValueError, match="url must be") as caught:
            Request("GET", url)  # type: ignore[arg-type]

        assert "SECRETSIGNATURE" not in str(caught.value)

    @pytest.mark.parametrize("method", ["POST", "DELETE", "get", "", None])
    def test_only_get_and_put_are_methods(self, method: object) -> None:
        with pytest.raises(ValueError, match="method must be GET or PUT"):
            Request(method, URL)  # type: ignore[arg-type]

    @pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf"), "5", None, True])
    def test_a_time_limit_must_be_a_positive_number(self, timeout: object) -> None:
        with pytest.raises(ValueError, match="timeout must be a positive number"):
            Request("GET", URL, timeout=timeout)  # type: ignore[arg-type]

    @pytest.mark.parametrize("name", FORBIDDEN_SPELLINGS)
    def test_a_header_that_is_a_credential_or_is_set_by_the_transport_is_refused(
        self, name: str
    ) -> None:
        with pytest.raises(ValueError, match="is set by the transport or would carry"):
            Request("GET", URL, headers={name: "x"})

    @pytest.mark.parametrize(
        "name", ["", "Bad Name", "Bad:Name", "Bad\nName", "X_Y", "\u0444", 5, None]
    )
    def test_a_header_name_is_letters_digits_and_dashes(self, name: object) -> None:
        with pytest.raises(ValueError, match="header name must be"):
            Request("GET", URL, headers={name: "x"})  # type: ignore[dict-item]

    @pytest.mark.parametrize(
        "value", ["a\r\nX-Evil: 1", "a\nb", "tab\there", "caf\u00e9", 5, None, b"x"]
    )
    def test_a_header_value_is_printable_ascii_on_one_line(self, value: object) -> None:
        with pytest.raises(ValueError, match="must have a printable ASCII value"):
            Request("GET", URL, headers={"X-Note": value})  # type: ignore[dict-item]

    def test_headers_that_are_not_a_mapping_are_refused(self) -> None:
        with pytest.raises(ValueError, match="headers must be a mapping"):
            Request("GET", URL, headers=[("X-Note", "1")])  # type: ignore[arg-type]

    def test_a_get_carries_no_body(self, clip: Path) -> None:
        with clip.open("rb") as body, pytest.raises(ValueError, match="a GET carries no body"):
            Request("GET", URL, body=body)
        with pytest.raises(ValueError, match="a GET carries no body"):
            Request("GET", URL, length=5)

    @pytest.mark.parametrize("length", [None, -1, 1.5, True, "5"])
    def test_a_put_needs_its_length_in_bytes(self, clip: Path, length: object) -> None:
        with clip.open("rb") as body, pytest.raises(ValueError, match="a PUT needs a body"):
            Request("PUT", SIGNED, body=body, length=length)  # type: ignore[arg-type]

    def test_a_put_needs_a_body(self) -> None:
        with pytest.raises(ValueError, match="a PUT needs a body"):
            Request("PUT", SIGNED, length=0)

    def test_an_empty_body_is_a_valid_length(self, clip: Path) -> None:
        with clip.open("rb") as body:
            assert Request("PUT", SIGNED, body=body, length=0).length == 0


class TestCheckingAHeader:
    def test_a_credential_is_refused_by_name_and_not_by_value(self) -> None:
        with pytest.raises(
            ValueError, match=r"^header Authorization is set by the transport"
        ) as caught:
            check_header("Authorization", "Bearer SECRETVALUE")

        assert "SECRETVALUE" not in str(caught.value)

    def test_a_value_that_is_not_plain_is_refused_without_being_shown(self) -> None:
        with pytest.raises(ValueError, match=r"^header X-Note must have a printable ASCII value$"):
            check_header("X-Note", "SECRET\nVALUE")


class TestStatusMessages:
    @pytest.mark.parametrize("status", [403, 404, 410])
    def test_a_status_of_a_dead_link_says_the_link_may_have_expired(self, status: int) -> None:
        assert status_message(status) == (
            f"the server answered {status}; the link has probably expired or was never valid"
        )

    @pytest.mark.parametrize("status", [429, 500, 502, 599])
    def test_a_busy_or_broken_server_is_to_be_tried_again_later(self, status: int) -> None:
        assert status_message(status) == f"the server answered {status}; try again later"

    @pytest.mark.parametrize("status", [100, 204, 301, 400, 401, 405, 499])
    def test_any_other_status_is_named_with_what_was_wanted(self, status: int) -> None:
        assert status_message(status) == f"the server answered {status}, not 200"
        assert status_message(status, "2xx") == f"the server answered {status}, not 2xx"

    def test_the_wanted_status_does_not_change_what_a_dead_link_says(self) -> None:
        assert status_message(404, "2xx") == status_message(404)


class TestDeclaredLength:
    @pytest.mark.parametrize(
        ("header", "size"),
        [
            ("0", 0),
            ("1234", 1234),
            (" 42 ", 42),
            ("9" * 18, 10**18 - 1),
            ("9" * 19, 10**18),
            ("9" * 5000, 10**18),
        ],
    )
    def test_a_number_is_the_size_and_a_huge_one_is_far_over_any_cap(
        self, header: str, size: int
    ) -> None:
        assert declared_length(FakeReply(200, {"Content-Length": header})) == size

    @pytest.mark.parametrize("headers", [{}, {"Content-Length": ""}, {"Content-Length": "   "}])
    def test_a_missing_or_blank_length_is_none_and_says_nothing(
        self, caplog: pytest.LogCaptureFixture, headers: dict[str, str]
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit")

        assert declared_length(FakeReply(200, headers)) is None
        assert caplog.records == []

    @pytest.mark.parametrize(
        "header", ["abc", "-5", "12.5", "1e3", "0x10", "1_000", "5, 5", FULLWIDTH_TWELVE]
    )
    def test_a_length_that_is_no_plain_number_is_none_with_a_warning(
        self, caplog: pytest.LogCaptureFixture, header: str
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit")

        assert declared_length(FakeReply(200, {"Content-Length": header})) is None
        assert log_messages(caplog) == [f"ignoring a Content-Length of {header!r}"]


class TestWhatGoesOnTheWire:
    def test_a_get_sends_a_user_agent_and_asks_for_the_bytes_as_they_are(self) -> None:
        transport, handler = transport_for(http_response())

        transport.send(Request("GET", URL)).close()

        (sent,) = handler.sent
        assert (sent.method, sent.host, sent.selector, sent.body) == (
            "GET",
            "v3b.fal.media",
            "/files/a/clip.mp4",
            None,
        )
        assert sent.headers == {
            "User-Agent": "falkit",
            "Accept-Encoding": "identity",
            "Host": "v3b.fal.media",
            "Connection": "close",
        }

    def test_the_query_of_an_address_goes_to_the_server_in_the_selector(self) -> None:
        transport, handler = transport_for(http_response())

        transport.send(Request("GET", "https://v3.fal.media/a.mp4?token=1&x=2")).close()

        assert handler.sent[0].selector == "/a.mp4?token=1&x=2"

    def test_no_credential_is_ever_added(self) -> None:
        transport, handler = transport_for(http_response())

        transport.send(Request("GET", URL, headers={"Accept": "video/mp4"})).close()

        names = {name.lower() for name in handler.sent[0].headers}
        assert names.isdisjoint({"authorization", "proxy-authorization", "cookie"})

    def test_the_headers_of_the_request_are_sent_and_may_replace_the_defaults(self) -> None:
        transport, handler = transport_for(http_response())

        transport.send(
            Request("GET", URL, headers={"Accept": "video/mp4", "User-Agent": "x/1"})
        ).close()

        assert handler.sent[0].headers["Accept"] == "video/mp4"
        assert handler.sent[0].headers["User-Agent"] == "x/1"

    def test_the_time_limit_reaches_the_connection(self) -> None:
        transport, handler = transport_for(http_response())

        transport.send(Request("GET", URL, timeout=7.5)).close()

        assert handler.sent[0].timeout == 7.5

    def test_a_put_streams_the_file_with_its_length_and_the_given_type(self, clip: Path) -> None:
        transport, handler = transport_for(http_response(200))

        with clip.open("rb") as body:
            transport.send(
                Request(
                    "PUT",
                    SIGNED,
                    headers={"Content-Type": "video/mp4"},
                    body=body,
                    length=10240,
                )
            ).close()

            (sent,) = handler.sent
            assert sent.method == "PUT"
            assert sent.selector == "/put/obj?X-Signature=SECRETSIGNATURE"
            assert sent.body is body
            assert sent.headers["Content-Length"] == "10240"
            assert sent.headers["Content-Type"] == "video/mp4"
            assert "Transfer-Encoding" not in sent.headers

    @pytest.mark.parametrize(
        ("headers", "sent_type"),
        [
            ({}, "application/octet-stream"),
            ({"content-type": "audio/mpeg"}, "audio/mpeg"),
            ({"CONTENT-TYPE": "image/png"}, "image/png"),
        ],
    )
    def test_a_put_is_octet_stream_unless_the_request_names_a_type(
        self, clip: Path, headers: dict[str, str], sent_type: str
    ) -> None:
        transport, handler = transport_for(http_response(200))

        with clip.open("rb") as body:
            transport.send(Request("PUT", SIGNED, headers=headers, body=body, length=10240)).close()

        assert handler.sent[0].headers["Content-Type"] == sent_type

    def test_a_put_streams_from_anything_that_reads_and_not_only_from_a_file(self) -> None:
        transport, handler = transport_for(http_response(200))
        body = io.BytesIO(b"abc")

        transport.send(Request("PUT", SIGNED, body=Reading(body), length=3)).close()

        (sent,) = handler.sent
        assert isinstance(sent.body, Reading)
        assert sent.body.read(2) == b"ab"

    def test_the_length_is_taken_from_the_request_and_not_guessed_from_the_file(
        self, clip: Path
    ) -> None:
        transport, handler = transport_for(http_response(200))

        with clip.open("rb") as body:
            transport.send(Request("PUT", SIGNED, body=body, length=3)).close()

        assert handler.sent[0].headers["Content-Length"] == "3"


class TestReplies:
    def test_the_status_the_lower_case_headers_and_the_body_come_back(self) -> None:
        answer = http_response(200, {"Content-Type": "video/mp4", "X-Odd-Name": "1"}, b"0123456789")
        transport, _ = transport_for(answer)

        reply = transport.send(Request("GET", URL))

        assert reply.status == 200
        assert reply.headers["content-type"] == "video/mp4"
        assert reply.headers["x-odd-name"] == "1"
        assert reply.headers["content-length"] == "10"
        assert read_all(reply) == b"0123456789"
        reply.close()

    def test_a_body_is_read_in_the_pieces_asked_for(self) -> None:
        transport, _ = transport_for(http_response(200, body=b"abcdefghij"))
        reply = transport.send(Request("GET", URL))

        assert [reply.read(4), reply.read(4), reply.read(4), reply.read(4)] == [
            b"abcd",
            b"efgh",
            b"ij",
            b"",
        ]
        reply.close()

    def test_a_redirect_is_a_reply_and_is_not_followed(self) -> None:
        moved = http_response(302, {"Location": "https://evil.example.com/x"})
        transport, handler = transport_for(moved, http_response(200, body=b"elsewhere"))

        reply = transport.send(Request("GET", URL))

        assert reply.status == 302
        assert reply.headers["location"] == "https://evil.example.com/x"
        assert len(handler.sent) == 1
        reply.close()

    @pytest.mark.parametrize("status", [301, 303, 307, 308, 403, 404, 410, 500, 503])
    def test_any_other_status_is_a_reply_too(self, status: int) -> None:
        transport, _ = transport_for(http_response(status, body=b"no"))

        reply = transport.send(Request("GET", URL))

        assert (reply.status, reply.read(10)) == (status, b"no")
        reply.close()

    def test_closing_a_reply_closes_the_connection_body(self) -> None:
        answer = http_response(200, body=b"abc")
        transport, _ = transport_for(answer)

        transport.send(Request("GET", URL)).close()

        assert answer.isclosed()

    def test_repeated_headers_keep_the_last_value(self) -> None:
        raw = b"HTTP/1.1 200 OK\r\nX-Twice: a\r\nX-Twice: b\r\nContent-Length: 0\r\n\r\n"
        transport, _ = transport_for(canned_response(raw))

        assert transport.send(Request("GET", URL)).headers["x-twice"] == "b"


class TestNetworkFailures:
    @pytest.mark.parametrize(
        ("error", "shown"),
        [
            (
                urllib.error.URLError(socket.gaierror(-2, "Name or service not known")),
                "gaierror: Name or service not known",
            ),
            (
                urllib.error.URLError(ConnectionRefusedError(111, "Connection refused")),
                "ConnectionRefusedError: Connection refused",
            ),
            (urllib.error.URLError(TimeoutError("timed out")), "TimeoutError"),
            (TimeoutError("timed out"), "TimeoutError"),
            (
                ConnectionResetError(104, "Connection reset by peer"),
                "ConnectionResetError: Connection reset by peer",
            ),
            (
                ssl.SSLCertVerificationError(1, "certificate verify failed"),
                "SSLCertVerificationError: certificate verify failed",
            ),
            (http.client.RemoteDisconnected("Remote end closed connection"), "RemoteDisconnected"),
            (http.client.BadStatusLine("junk"), "BadStatusLine"),
            (
                http.client.InvalidURL(f"URL can't contain control characters. {SIGNED!r}"),
                "InvalidURL",
            ),
            (ValueError(f"unknown url type: {SIGNED}"), "ValueError"),
        ],
    )
    def test_a_failure_becomes_a_transport_error_that_names_the_cause_and_not_the_address(
        self, error: Exception, shown: str
    ) -> None:
        transport, _ = transport_for(error)

        with pytest.raises(TransportError) as caught:
            transport.send(Request("GET", SIGNED))

        assert str(caught.value) == f"the request failed: {shown}"
        assert caught.value.__cause__ is error

    def test_the_failure_is_logged_without_the_address(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.fetch_http")
        transport, _ = transport_for(http.client.InvalidURL(f"bad {SIGNED}"))

        with pytest.raises(TransportError):
            transport.send(Request("GET", SIGNED))

        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (logging.WARNING, "GET request failed: InvalidURL")
        ]

    def test_a_put_failure_says_so_in_the_log(
        self, clip: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.fetch_http")
        transport, _ = transport_for(BrokenPipeError(32, "Broken pipe"))

        with (
            clip.open("rb") as body,
            pytest.raises(TransportError, match="BrokenPipeError: Broken pipe"),
        ):
            transport.send(Request("PUT", SIGNED, body=body, length=10240))

        assert [r.getMessage() for r in caplog.records] == [
            "PUT request failed: BrokenPipeError: Broken pipe"
        ]

    def test_a_reason_that_is_only_text_is_shown_as_it_is(self) -> None:
        transport, _ = transport_for(urllib.error.URLError("no host given"))

        with pytest.raises(TransportError, match=r"^the request failed: no host given$"):
            transport.send(Request("GET", URL))

    def test_a_long_reason_that_is_only_text_is_cut(self) -> None:
        transport, _ = transport_for(urllib.error.URLError("y" * 500))

        with pytest.raises(TransportError) as caught:
            transport.send(Request("GET", URL))

        assert len(str(caught.value)) < 200
        assert str(caught.value).endswith("...")

    def test_a_long_reason_is_cut(self) -> None:
        transport, _ = transport_for(OSError(5, "x" * 500))

        with pytest.raises(TransportError) as caught:
            transport.send(Request("GET", URL))

        assert len(str(caught.value)) < 200
        assert str(caught.value).endswith("...")


class TestProxies:
    def test_a_proxy_of_the_environment_is_used_as_a_tunnel_to_the_real_host(self) -> None:
        handler = FakeHTTPS(http_response())
        transport = UrllibTransport(
            build_opener(handler, proxies={"https": "http://proxy.example:3128"})
        )

        transport.send(Request("GET", URL)).close()

        assert (handler.sent[0].host, handler.sent[0].tunnel) == (
            "proxy.example:3128",
            "v3b.fal.media",
        )

    def test_without_a_proxy_the_connection_goes_straight_to_the_host(self) -> None:
        transport, handler = transport_for(http_response())

        transport.send(Request("GET", URL)).close()

        assert (handler.sent[0].host, handler.sent[0].tunnel) == ("v3b.fal.media", None)


class TestReadingABody:
    def test_a_reset_while_reading_is_a_transport_error_too(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        answer = http_response(200, body=b"abc")

        def reset(size: int | None = None) -> bytes:
            raise ConnectionResetError(104, "Connection reset by peer")

        monkeypatch.setattr(answer, "read", reset)
        transport, _ = transport_for(answer)
        reply = transport.send(Request("GET", URL))

        with pytest.raises(
            TransportError, match="body broke off: ConnectionResetError: Connection"
        ):
            reply.read(10)
        reply.close()

    def test_a_connection_that_breaks_while_reading_is_a_transport_error(self) -> None:
        raw = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nabcde\r\n7\r\nab"
        transport, _ = transport_for(canned_response(raw))
        reply = transport.send(Request("GET", URL))

        assert reply.read(5) == b"abcde"
        with pytest.raises(TransportError, match="the body broke off: IncompleteRead"):
            reply.read(7)
        reply.close()

    def test_a_body_shorter_than_its_length_ends_early_without_an_error(self) -> None:
        raw = b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\nshort"
        transport, _ = transport_for(canned_response(raw))
        reply = transport.send(Request("GET", URL))

        assert read_all(reply) == b"short"
        assert reply.headers["content-length"] == "100"
        reply.close()


class TestTheOpener:
    @pytest.mark.parametrize(
        "url", ["file:///etc/hostname", "ftp://example.com/x", "data:text/plain,hi"]
    )
    def test_a_scheme_other_than_https_has_no_handler(self, url: str) -> None:
        opener = build_opener(FakeHTTPS(), proxies={})

        with pytest.raises(urllib.error.URLError, match="unknown url type"):
            opener.open(url)

    def test_the_default_transport_can_be_built_without_touching_the_network(self) -> None:
        assert isinstance(UrllibTransport(), UrllibTransport)

    def test_certificates_and_host_names_are_checked(self) -> None:
        context = tls_context()

        assert context.verify_mode == ssl.CERT_REQUIRED
        assert context.check_hostname is True
        assert context.minimum_version >= ssl.TLSVersion.TLSv1_2
