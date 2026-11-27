"""The pin script's door to fal.ai: fal.ai only, no credentials, bounded in size and time."""

from __future__ import annotations

import http.client
import logging
from contextlib import closing
from urllib.parse import urljoin, urlsplit

from falkit.config import HTTP_TIMEOUT_SECONDS, MAX_REDIRECTS
from falkit.errors import FalError
from falkit.fetch_http import (
    REDIRECT_STATUSES,
    Reply,
    Request,
    Transport,
    TransportError,
    UrllibTransport,
    declared_length,
)
from falkit.schemas_index import FAL_HOST
from falkit.text import MAX_MESSAGE, quoted
from falkit.validate import require_positive, require_whole

LOG = logging.getLogger(__name__)

# A queue document is a few dozen kilobytes; a body far past this is not the document asked for.
MAX_BODY_BYTES = 2 * 1024 * 1024
USER_AGENT = "falkit-pin-schemas (mozg-video-plugins; documentation only, no credentials)"
# The transport asks for an identity encoding itself: a compressed body would need a second cap.
_HEADERS = {"Accept": "application/json", "User-Agent": USER_AGENT}
_HTTPS_PORT = 443
_UNSAFE = " \\"


class FetchError(FalError):
    """The document could not be fetched, or the answer is not the plain document asked for."""


def _plain(char: str) -> bool:
    # Spaces, control characters and backslashes are read differently by different URL parsers.
    return char.isascii() and char.isprintable() and char not in _UNSAFE


def is_fal_url(url: str) -> bool:
    """An https address on fal.ai or a subdomain, with no user, no odd port, no odd characters."""
    # The transport takes no other spelling of the scheme, so this check must not accept one.
    if not isinstance(url, str) or not url.startswith("https://"):
        return False
    if not all(_plain(char) for char in url):
        return False
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    host = parts.hostname or ""
    # urlsplit reports a username, maybe empty, for any userinfo, so a bare password fails too.
    return (
        parts.username is None
        and port in (None, _HTTPS_PORT)
        and (host == FAL_HOST or host.endswith(f".{FAL_HOST}"))
    )


class HttpsTransport:
    """Reads one document from fal.ai per call; only a plain GET with fixed headers leaves."""

    def __init__(
        self,
        transport: Transport | None = None,
        timeout: float = HTTP_TIMEOUT_SECONDS,
        max_bytes: int = MAX_BODY_BYTES,
    ) -> None:
        self._transport = UrllibTransport() if transport is None else transport
        self._timeout = require_positive(timeout, "timeout")
        self._max_bytes = require_whole(max_bytes, "max_bytes", 1)

    def get(self, url: str) -> bytes:
        """The body of the answer; anything but a complete 200 answer of plain bytes raises."""
        if not is_fal_url(url):
            LOG.warning("refusing to fetch %s", quoted(url))
            raise FetchError(f"only https addresses on {FAL_HOST} are fetched, not {_shown(url)}")
        LOG.info("fetching %s", url)
        try:
            with closing(self._open(url)) as reply:
                body = self._body(reply, url)
        except TransportError as error:
            raise FetchError(f"cannot reach {_shown(url)}: {error}") from error
        LOG.info("fetched %d bytes from %s", len(body), url)
        return body

    def _open(self, url: str) -> Reply:
        """The first reply that is no redirect, after at most MAX_REDIRECTS hops within fal.ai."""
        current = url
        hops = 0
        while True:
            reply = self._transport.send(Request("GET", current, _HEADERS, timeout=self._timeout))
            if reply.status not in REDIRECT_STATUSES:
                return reply
            with closing(reply):
                hops += 1
                if hops > MAX_REDIRECTS:
                    raise FetchError(f"{_shown(url)} redirects more than {MAX_REDIRECTS} times")
                current = _redirect_target(reply, current)
            LOG.info("redirected to %s", current)

    def _body(self, reply: Reply, url: str) -> bytes:
        shown = _shown(url)
        if reply.status != 200:
            raise FetchError(_refusal(shown, reply.status))
        encoding = reply.headers.get("content-encoding", "").strip().lower()
        if encoding not in ("", "identity"):
            raise FetchError(f"{shown} answered with a {quoted(encoding)} encoded body")
        declared = declared_length(reply)
        if declared is not None and declared > self._max_bytes:
            raise FetchError(f"{shown} declares {declared} bytes, over the cap")
        body = self._read(reply, shown)
        if not body:
            raise FetchError(f"{shown} answered with an empty body")
        # The standard library does not notice a connection that closed before the declared length.
        if declared is not None and declared != len(body):
            raise FetchError(f"{shown} declared {declared} bytes but sent {len(body)}")
        return body

    def _read(self, reply: Reply, shown: str) -> bytes:
        chunks: list[bytes] = []
        size = 0
        # Asking for one byte more than the cap shows a body is too big without reading all of it.
        while chunk := reply.read(self._max_bytes + 1 - size):
            chunks.append(chunk)
            size += len(chunk)
            if size > self._max_bytes:
                raise FetchError(f"{shown} answered with more than {self._max_bytes} bytes")
        return b"".join(chunks)


def _redirect_target(reply: Reply, current: str) -> str:
    """Where a redirect leads, if that is still fal.ai; the fetch cannot be led elsewhere."""
    location = reply.headers.get("location", "").strip()
    if not location:
        raise FetchError(f"{_shown(current)} answered HTTP {reply.status} without a Location")
    try:
        target = urljoin(current, location)
    except ValueError:
        target = location
    if not is_fal_url(target):
        LOG.warning("refusing a redirect to %s", quoted(target))
        raise FetchError(
            f"the answer redirects to {quoted(target)}, which is not an https address on {FAL_HOST}"
        )
    return target


def _shown(url: str) -> str:
    # The address is ours and its endpoint id is what tells the reader which fetch failed.
    return quoted(url, MAX_MESSAGE)


def _refusal(shown: str, status: int) -> str:
    if status == 404:
        return f"{shown} answered HTTP 404: fal.ai knows no such endpoint id"
    if 200 <= status < 300:
        return f"{shown} answered HTTP {status}, not 200"
    return f"{shown} answered HTTP {status} {http.client.responses.get(status, '')}".rstrip()
