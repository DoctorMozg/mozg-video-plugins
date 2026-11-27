"""The pin script's way to fetch: which addresses it reads, what it sends, what it accepts."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from contextlib import suppress

import pytest
from fal_fetch_docs import (
    FakeHTTPS,
    FakeReply,
    FakeTransport,
    canned_response,
    http_response,
)
from falkit.config import HTTP_TIMEOUT_SECONDS, MAX_REDIRECTS
from falkit.errors import FalError
from falkit.fetch_http import TransportError, UrllibTransport, build_opener
from falkit.schemas_http import MAX_BODY_BYTES, USER_AGENT, FetchError, HttpsTransport, is_fal_url
from falkit.schemas_index import schema_url

URL = schema_url("vendor/model")
OTHER = "https://fal.ai/other"
MIB = 1024 * 1024


class ReadLog(FakeReply):
    """A reply that remembers how much each read asked for."""

    def __init__(
        self,
        status: int = 200,
        headers: Mapping[str, str] | None = None,
        *chunks: bytes | Exception,
    ) -> None:
        super().__init__(status, headers, *chunks)
        self.asked: list[int] = []

    def read(self, size: int) -> bytes:
        self.asked.append(size)
        return super().read(size)


def ok(body: bytes = b'{"openapi": "3.0.4"}', headers: Mapping[str, str] | None = None) -> ReadLog:
    return ReadLog(200, headers, body)


def redirect(location: str, status: int = 302) -> ReadLog:
    return ReadLog(status, {"Location": location})


class Rig:
    """A pin transport on a scripted network: each request is answered by the next reply."""

    def __init__(
        self,
        *script: FakeReply | Exception,
        timeout: float = HTTP_TIMEOUT_SECONDS,
        max_bytes: int = MAX_BODY_BYTES,
    ) -> None:
        self.network = FakeTransport(list(script))
        self.transport = HttpsTransport(self.network, timeout, max_bytes)

    def get(self, url: str = URL) -> bytes:
        return self.transport.get(url)

    @property
    def urls(self) -> list[str]:
        return [request.url for request in self.network.requests]


def over_the_real_transport(*answers: object) -> tuple[HttpsTransport, FakeHTTPS]:
    """A pin transport on the urllib one, with the network replaced below the opener."""
    handler = FakeHTTPS(*answers)  # type: ignore[arg-type]
    return HttpsTransport(UrllibTransport(build_opener(handler, proxies={}))), handler


class TestIsFalUrl:
    @pytest.mark.parametrize(
        "url",
        [
            URL,
            "https://fal.ai",
            "https://fal.ai/",
            "https://FAL.AI/x",
            "https://fal.ai:443/x",
            "https://www.fal.ai/x",
            "https://a.b.fal.ai/x?y=1#z",
        ],
    )
    def test_https_on_fal_ai_and_its_subdomains_is_fal(self, url: str) -> None:
        assert is_fal_url(url) is True

    @pytest.mark.parametrize(
        "url",
        [
            "http://fal.ai/x",
            "HTTP://fal.ai/x",
            "HTTPS://fal.ai/x",
            "Https://fal.ai/x",
            "https://fal.ai:8443/x",
            "https://fal.ai:80/",
            "https://fal.ai:abc/",
            "https://user@fal.ai/",
            "https://user:pass@fal.ai/",
            "https://evil.com@fal.ai/",
            "https://fal.ai@evil.com/",
            "https://fal.ai:443@evil.com/",
            "https://fal.ai\\@evil.com/",
            "https://fal.ai/a\\b",
            "https://:secret@fal.ai/",
            "https:///x",
            "https://",
            "https:fal.ai/x",
            "https://fal.ai.evil.com/",
            "https://fal.ai./",
            "https://evilfal.ai/",
            "https://notfal.ai/x",
            "https://evil.com/fal.ai",
            "https://evil.com/?u=https://fal.ai/",
            "https://fal.run/x",
            "ftp://fal.ai/x",
            "file:///etc/passwd",
            "//fal.ai/x",
            "fal.ai/x",
            "",
            " https://fal.ai/x",
            "https://fal.ai/x ",
            "https://fal.ai/a b",
            "https://fal.ai/\n",
            "https://fal.ai/\r\nHost: evil.com",
            "https://fal.ai/\x00",
            "https://fal.ai/\x7f",
            "https://fal.ai/ü",
            "https://fal.ai/\u2028",
        ],
    )
    def test_everything_else_is_not(self, url: str) -> None:
        assert is_fal_url(url) is False

    @pytest.mark.parametrize("url", [None, 5, b"https://fal.ai/", ["https://fal.ai/"]])
    def test_a_value_that_is_no_text_is_not(self, url: object) -> None:
        assert is_fal_url(url) is False  # type: ignore[arg-type]


class TestRequest:
    def test_the_body_is_returned(self) -> None:
        assert Rig(ok(b'{"a": 1}')).get() == b'{"a": 1}'

    def test_one_plain_get_with_fixed_headers_and_nothing_else_leaves(self) -> None:
        rig = Rig(ok())

        rig.get()

        [request] = rig.network.requests
        assert (request.method, request.url) == ("GET", URL)
        assert (request.body, request.length) == (None, None)
        assert dict(request.headers) == {"Accept": "application/json", "User-Agent": USER_AGENT}

    def test_no_credential_is_sent_even_when_the_environment_holds_one(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("FAL_KEY", "id:secret")
        monkeypatch.setenv("HTTPS_PROXY_AUTHORIZATION", "Basic c2VjcmV0")
        rig = Rig(ok())

        rig.get()

        [request] = rig.network.requests
        assert "secret" not in repr(request).lower()
        assert {name.lower() for name in request.headers}.isdisjoint({"authorization", "cookie"})

    def test_the_user_agent_says_what_the_script_is(self) -> None:
        assert "falkit" in USER_AGENT
        assert "no credentials" in USER_AGENT

    def test_the_wait_for_the_server_is_limited_to_thirty_seconds(self) -> None:
        rig = Rig(ok())

        rig.get()

        assert rig.network.requests[0].timeout == HTTP_TIMEOUT_SECONDS == 30.0

    def test_another_wait_can_be_chosen(self) -> None:
        rig = Rig(ok(), timeout=2.5)

        rig.get()

        assert rig.network.requests[0].timeout == 2.5

    @pytest.mark.parametrize(
        "url",
        [
            "http://fal.ai/x",
            "HTTPS://fal.ai/x",
            "https://example.com/x",
            "https://fal.ai.example.com/x",
            "file:///etc/passwd",
            "https://user@fal.ai/x",
            "",
            "https://fal.ai/a b",
        ],
    )
    def test_an_address_off_fal_ai_is_refused_before_anything_is_sent(self, url: str) -> None:
        rig = Rig()

        with pytest.raises(FetchError, match=r"only https addresses on fal\.ai are fetched"):
            rig.get(url)

        assert rig.network.requests == []

    def test_the_refusal_is_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.WARNING), pytest.raises(FetchError):
            Rig().get("http://fal.ai/x")

        assert "refusing to fetch 'http://fal.ai/x'" in caplog.text

    def test_a_fetch_is_logged_with_its_size(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.INFO):
            Rig(ok(b"{}")).get()

        assert f"fetching {URL}" in caplog.text
        assert f"fetched 2 bytes from {URL}" in caplog.text

    def test_the_errors_are_fal_errors(self) -> None:
        assert issubclass(FetchError, FalError)

    @pytest.mark.parametrize(
        ("status", "headers", "body"),
        [
            pytest.param(200, {}, b"{}", id="taken"),
            pytest.param(404, {}, b"", id="not found"),
            pytest.param(200, {}, b"", id="empty"),
            pytest.param(200, {"Content-Encoding": "gzip"}, b"{}", id="compressed"),
            pytest.param(200, {"Content-Length": "999"}, b"{}", id="cut short"),
            pytest.param(200, {"Content-Length": "1"}, b"{}", id="too long"),
        ],
    )
    def test_every_reply_is_closed_whether_the_body_is_taken_or_refused(
        self, status: int, headers: dict[str, str], body: bytes
    ) -> None:
        rig = Rig(ReadLog(status, headers, body))

        with suppress(FetchError):
            rig.get()

        assert len(rig.network.replies) == 1
        assert rig.network.all_closed


class TestAnswer:
    @pytest.mark.parametrize("status", [201, 202, 204, 206])
    def test_only_a_plain_200_is_taken(self, status: int) -> None:
        with pytest.raises(FetchError, match=f"answered HTTP {status}, not 200$"):
            Rig(ReadLog(status, None, b"{}")).get()

    @pytest.mark.parametrize(
        ("encoding", "shown"),
        [
            ("gzip", "gzip"),
            ("br", "br"),
            ("deflate", "deflate"),
            ("GZIP", "gzip"),
            (" gzip ", "gzip"),
            ("identity, gzip", "identity, gzip"),
        ],
    )
    def test_a_compressed_body_is_refused_and_its_encoding_named(
        self, encoding: str, shown: str
    ) -> None:
        with pytest.raises(FetchError, match=f"answered with a '{shown}' encoded body"):
            Rig(ok(headers={"Content-Encoding": encoding})).get()

    @pytest.mark.parametrize("encoding", ["identity", "Identity", " identity ", "", "  "])
    def test_an_identity_encoding_or_none_is_plain(self, encoding: str) -> None:
        assert Rig(ok(b"{}", {"Content-Encoding": encoding})).get() == b"{}"

    def test_a_body_with_no_encoding_header_is_plain(self) -> None:
        assert Rig(ok(b"{}")).get() == b"{}"

    def test_an_empty_body_is_refused(self) -> None:
        with pytest.raises(FetchError, match="empty body"):
            Rig(ok(b"")).get()

    def test_the_default_cap_is_two_mebibytes(self) -> None:
        assert MAX_BODY_BYTES == 2 * MIB

    def test_a_body_at_the_cap_is_taken(self) -> None:
        body = b"x" * 100

        assert Rig(ok(body), max_bytes=100).get() == body

    def test_a_body_one_byte_over_the_cap_is_refused(self) -> None:
        with pytest.raises(FetchError, match="more than 100 bytes"):
            Rig(ok(b"x" * 101), max_bytes=100).get()

    def test_the_default_cap_lets_two_mebibytes_through_and_stops_the_next_byte(self) -> None:
        assert len(Rig(ok(b"x" * (2 * MIB))).get()) == 2 * MIB
        with pytest.raises(FetchError, match=f"more than {2 * MIB} bytes"):
            Rig(ok(b"x" * (2 * MIB + 1))).get()

    def test_a_huge_body_is_never_read_in_full(self) -> None:
        reply = ok(b"x" * (3 * MIB))

        with pytest.raises(FetchError):
            Rig(reply, max_bytes=1000).get()

        assert reply.asked == [1001]

    def test_a_body_that_comes_in_pieces_is_put_together(self) -> None:
        reply = ReadLog(200, None, b"ab", b"cd", b"ef")

        assert Rig(reply).get() == b"abcdef"

    def test_pieces_that_add_up_to_more_than_the_cap_are_refused(self) -> None:
        reply = ReadLog(200, None, b"abc", b"def", b"ghi")

        with pytest.raises(FetchError, match="more than 5 bytes"):
            Rig(reply, max_bytes=5).get()

        assert reply.asked == [6, 3]

    def test_the_read_goes_on_to_the_end_and_never_asks_for_more_than_the_cap_and_a_byte(
        self,
    ) -> None:
        reply = ok(b"{}")

        Rig(reply, max_bytes=100).get()

        assert reply.asked == [101, 99]

    def test_a_declared_length_over_the_cap_is_refused_without_reading(self) -> None:
        reply = ok(b"{}", {"Content-Length": "101"})

        with pytest.raises(FetchError, match="declares 101 bytes, over the cap"):
            Rig(reply, max_bytes=100).get()

        assert reply.asked == []

    def test_a_length_of_countless_digits_is_over_any_cap_and_refused_without_reading(self) -> None:
        reply = ok(b"{}", {"Content-Length": "9" * 5000})

        with pytest.raises(FetchError, match="declares 1000000000000000000 bytes, over the cap"):
            Rig(reply).get()

        assert reply.asked == []

    @pytest.mark.parametrize(("declared", "sent"), [(10, 3), (2, 5), (1, 2)])
    def test_a_body_that_is_not_as_long_as_declared_is_refused(
        self, declared: int, sent: int
    ) -> None:
        reply = ok(b"x" * sent, {"Content-Length": str(declared)})

        with pytest.raises(FetchError, match=f"declared {declared} bytes but sent {sent}"):
            Rig(reply).get()

    def test_a_declared_length_at_the_cap_is_fine(self) -> None:
        body = b"x" * 100

        assert Rig(ok(body, {"Content-Length": "100"}), max_bytes=100).get() == body

    @pytest.mark.parametrize("declared", ["abc", "", "-5", "1e9", "0x10"])
    def test_a_garbled_length_does_not_stop_the_read_and_the_cap_still_holds(
        self, declared: str
    ) -> None:
        reply = ok(b"x" * 101, {"Content-Length": declared})

        with pytest.raises(FetchError, match="more than 100 bytes"):
            Rig(reply, max_bytes=100).get()


class TestHttpFailures:
    def test_an_unknown_endpoint_is_named_as_such(self) -> None:
        with pytest.raises(
            FetchError, match=r"HTTP 404: fal\.ai knows no such endpoint id"
        ) as caught:
            Rig(ReadLog(404, None, b"not found")).get()

        assert URL in str(caught.value)

    @pytest.mark.parametrize(
        ("status", "reason"),
        [
            (300, "Multiple Choices"),
            (304, "Not Modified"),
            (400, "Bad Request"),
            (403, "Forbidden"),
            (429, "Too Many Requests"),
            (500, "Internal Server Error"),
            (503, "Service Unavailable"),
        ],
    )
    def test_other_http_errors_carry_their_code_and_reason(self, status: int, reason: str) -> None:
        with pytest.raises(FetchError, match=rf"answered HTTP {status} {reason}$"):
            Rig(ReadLog(status, None, b"")).get()

    def test_a_status_with_no_known_reason_is_given_by_its_code_alone(self) -> None:
        with pytest.raises(FetchError) as caught:
            Rig(ReadLog(599, None, b"")).get()

        assert str(caught.value).endswith("answered HTTP 599")

    @pytest.mark.parametrize(
        "failure",
        [
            "the request failed: gaierror: Name or service not known",
            "the request failed: TimeoutError",
            "the request failed: SSLCertVerificationError: certificate verify failed",
            "the body broke off: IncompleteRead",
        ],
    )
    def test_a_failure_to_reach_the_server_says_why(self, failure: str) -> None:
        cause = TransportError(failure)

        with pytest.raises(FetchError) as caught:
            Rig(cause).get()

        assert str(caught.value) == f"cannot reach {URL!r}: {failure}"
        assert caught.value.__cause__ is cause

    def test_a_connection_that_breaks_while_the_body_is_read_is_the_same_failure(self) -> None:
        rig = Rig(ReadLog(200, None, b"ab", TransportError("the body broke off: IncompleteRead")))

        with pytest.raises(FetchError, match=r"cannot reach .*: the body broke off"):
            rig.get()

        assert rig.network.all_closed


class TestRedirects:
    def test_a_redirect_on_fal_ai_is_followed(self) -> None:
        rig = Rig(redirect(OTHER), ok(b'{"moved": true}'))

        assert rig.get() == b'{"moved": true}'
        assert rig.urls == [URL, OTHER]

    def test_a_relative_redirect_stays_on_the_same_host(self) -> None:
        rig = Rig(redirect("/other"), ok())

        rig.get()

        assert rig.urls == [URL, OTHER]

    def test_a_relative_redirect_is_read_against_the_address_that_sent_it(self) -> None:
        rig = Rig(redirect("https://www.fal.ai/a/b"), redirect("c"), ok())

        rig.get()

        assert rig.urls == [URL, "https://www.fal.ai/a/b", "https://www.fal.ai/a/c"]

    def test_a_redirect_to_a_subdomain_of_fal_ai_is_followed(self) -> None:
        rig = Rig(redirect("https://www.fal.ai/other"), ok())

        rig.get()

        assert rig.urls == [URL, "https://www.fal.ai/other"]

    def test_a_scheme_in_capitals_is_written_in_lower_case_by_the_join_and_followed(self) -> None:
        rig = Rig(redirect("HTTPS://fal.ai/other"), ok())

        rig.get()

        assert rig.urls == [URL, OTHER]

    @pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
    def test_every_kind_of_redirect_is_handled(self, status: int) -> None:
        rig = Rig(redirect(OTHER, status), ok())

        assert rig.get() == b'{"openapi": "3.0.4"}'

    @pytest.mark.parametrize(
        "target",
        [
            "https://example.com/stolen",
            "https://fal.ai.example.com/x",
            "https://fal.run/x",
            "http://fal.ai/downgraded",
            "https://user@fal.ai/x",
            "https://fal.ai:8443/x",
            "https://fal.ai/a b",
            "ftp://fal.ai/x",
            "file:///etc/passwd",
            "//example.com/x",
            "//[broken",
        ],
    )
    def test_a_redirect_off_fal_ai_is_refused_and_not_followed(self, target: str) -> None:
        rig = Rig(redirect(target), ok())

        with pytest.raises(
            FetchError, match=r"redirects to .* which is not an https address on fal\.ai"
        ):
            rig.get()

        assert rig.urls == [URL]
        assert rig.network.all_closed

    def test_the_refusal_names_the_target_and_is_logged(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        rig = Rig(redirect("https://example.com/stolen"))

        with (
            caplog.at_level(logging.WARNING),
            pytest.raises(FetchError, match=r"example\.com/stolen"),
        ):
            rig.get()

        assert "refusing a redirect to 'https://example.com/stolen'" in caplog.text

    def test_a_redirect_is_logged_with_its_target(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.INFO):
            Rig(redirect(OTHER), ok()).get()

        assert f"redirected to {OTHER}" in caplog.text

    @pytest.mark.parametrize("headers", [{}, {"Location": ""}, {"Location": "   "}])
    def test_a_redirect_that_says_nowhere_is_refused(self, headers: dict[str, str]) -> None:
        rig = Rig(ReadLog(302, headers))

        with pytest.raises(FetchError, match="answered HTTP 302 without a Location"):
            rig.get()

        assert rig.urls == [URL]

    def test_the_limit_of_redirects_is_followed(self) -> None:
        hops = [f"https://fal.ai/hop{index}" for index in range(1, MAX_REDIRECTS + 1)]
        rig = Rig(*[redirect(hop) for hop in hops], ok())

        rig.get()

        assert rig.urls == [URL, *hops]

    def test_one_redirect_more_than_the_limit_is_refused(self) -> None:
        hops = [f"https://fal.ai/hop{index}" for index in range(1, MAX_REDIRECTS + 2)]
        rig = Rig(*[redirect(hop) for hop in hops], ok())

        with pytest.raises(FetchError, match=f"redirects more than {MAX_REDIRECTS} times"):
            rig.get()

        assert rig.urls == [URL, *hops[:MAX_REDIRECTS]]
        assert rig.network.all_closed

    def test_a_redirect_loop_ends(self) -> None:
        rig = Rig(*[redirect(URL) for _ in range(MAX_REDIRECTS + 1)])

        with pytest.raises(FetchError, match="redirects more than"):
            rig.get()

        assert rig.urls == [URL] * (MAX_REDIRECTS + 1)

    def test_the_request_stays_the_same_after_a_redirect(self) -> None:
        rig = Rig(redirect(OTHER), ok())

        rig.get()

        first, second = rig.network.requests
        assert (first.method, first.headers, first.timeout) == (
            second.method,
            second.headers,
            second.timeout,
        )

    def test_the_reply_of_every_hop_is_closed(self) -> None:
        rig = Rig(redirect(OTHER), redirect(URL), ok())

        rig.get()

        assert len(rig.network.replies) == 3
        assert rig.network.all_closed


class TestConstruction:
    def test_the_defaults_are_a_thirty_second_wait_and_two_mebibytes(self) -> None:
        assert (HTTP_TIMEOUT_SECONDS, MAX_BODY_BYTES) == (30.0, 2 * MIB)

    @pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf"), "30", None, True])
    def test_a_wait_must_be_a_positive_number(self, timeout: object) -> None:
        with pytest.raises(ValueError, match="timeout must be a positive number"):
            HttpsTransport(FakeTransport(), timeout=timeout)  # type: ignore[arg-type]

    @pytest.mark.parametrize("cap", [0, -1, 1.5, "100", None, True])
    def test_a_cap_must_be_a_whole_count_of_bytes(self, cap: object) -> None:
        with pytest.raises(ValueError, match="max_bytes must be a whole number, 1 or more"):
            HttpsTransport(FakeTransport(), max_bytes=cap)  # type: ignore[arg-type]

    def test_a_cap_of_one_byte_is_allowed(self) -> None:
        assert Rig(ok(b"x"), max_bytes=1).get() == b"x"

    def test_with_no_transport_the_one_of_the_downloads_is_built(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        built: list[FakeTransport] = []

        def make() -> FakeTransport:
            built.append(FakeTransport([ok()]))
            return built[0]

        monkeypatch.setattr("falkit.schemas_http.UrllibTransport", make)

        assert HttpsTransport().get(URL) == b'{"openapi": "3.0.4"}'
        assert len(built) == 1


class TestOverTheRealTransport:
    def test_a_document_comes_through_with_the_headers_of_the_pin_script_alone(self) -> None:
        pin, handler = over_the_real_transport(http_response(200, body=b'{"a": 1}'))

        assert pin.get(URL) == b'{"a": 1}'

        (sent,) = handler.sent
        assert (sent.method, sent.host, sent.timeout) == ("GET", "fal.ai", HTTP_TIMEOUT_SECONDS)
        assert sent.headers == {
            "Accept": "application/json",
            "Accept-Encoding": "identity",
            "User-Agent": USER_AGENT,
            "Host": "fal.ai",
            "Connection": "close",
        }

    def test_a_body_that_ends_before_its_declared_length_is_refused(self) -> None:
        raw = b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\nshort"
        pin, _ = over_the_real_transport(canned_response(raw))

        with pytest.raises(FetchError, match="declared 100 bytes but sent 5"):
            pin.get(URL)

    def test_a_redirect_is_followed_by_the_script_and_not_by_the_library(self) -> None:
        moved = http_response(302, {"Location": OTHER})
        pin, handler = over_the_real_transport(moved, http_response(200, body=b"{}"))

        assert pin.get(URL) == b"{}"
        assert [sent.selector for sent in handler.sent] == [
            URL.removeprefix("https://fal.ai"),
            "/other",
        ]

    def test_a_redirect_off_fal_ai_never_leaves(self) -> None:
        moved = http_response(302, {"Location": "https://example.com/stolen"})
        pin, handler = over_the_real_transport(moved, http_response(200, body=b"stolen"))

        with pytest.raises(FetchError, match="not an https address on fal"):
            pin.get(URL)

        assert len(handler.sent) == 1

    def test_a_network_failure_is_a_fetch_error(self) -> None:
        pin, _ = over_the_real_transport(ConnectionResetError(104, "Connection reset by peer"))

        with pytest.raises(
            FetchError, match=r"cannot reach .*: the request failed: ConnectionResetError"
        ):
            pin.get(URL)
