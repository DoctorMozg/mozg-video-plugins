"""The one door to the network: https only, no redirects followed, no credentials ever added."""

from __future__ import annotations

import http.client
import logging
import re
import ssl
import urllib.error
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal, Protocol

from falkit.config import HTTP_TIMEOUT_SECONDS
from falkit.errors import FalError
from falkit.text import clipped, quoted
from falkit.validate import is_whole, require_positive

LOG = logging.getLogger(__name__)

USER_AGENT = "falkit"
# The transport sets these itself, and a credential would leak the account to a CDN or a bucket.
FORBIDDEN_HEADERS = frozenset(
    {
        "authorization",
        "proxy-authorization",
        "cookie",
        "host",
        "content-length",
        "transfer-encoding",
        "connection",
    }
)
_HEADER_NAME = re.compile(r"[A-Za-z0-9-]+")
MAX_REASON_CHARS = 120
# A signed link that answers like this has most likely run out or never worked.
EXPIRED_STATUSES = frozenset({403, 404, 410})
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
# A longer Content-Length cannot be a real size; it is read as "far over any cap".
MAX_LENGTH_DIGITS = 18


class TransportError(FalError):
    """The network failed: no route, a bad certificate, a timeout or a connection that broke."""


class Reply(Protocol):
    """An answer with its body still unread; the caller closes it."""

    @property
    def status(self) -> int:
        """The HTTP status code."""
        ...

    @property
    def headers(self) -> Mapping[str, str]:
        """Header values by lower-case name."""
        ...

    def read(self, size: int) -> bytes:
        """Up to `size` bytes of the body; empty at the end."""
        ...

    def close(self) -> None: ...


class Readable(Protocol):
    """What a PUT streams its body from: a file, or a wrapper that counts what it hands out."""

    def read(self, size: int = -1, /) -> bytes: ...


@dataclass(frozen=True)
class Request:
    """A GET, or a PUT of `length` bytes read from `body`, to an https address."""

    method: Literal["GET", "PUT"]
    url: str
    headers: Mapping[str, str] = field(default_factory=dict)
    body: Readable | None = None
    length: int | None = None
    timeout: float = HTTP_TIMEOUT_SECONDS

    def __post_init__(self) -> None:
        # The address is never echoed: a signed one carries its permission in the text.
        if not isinstance(self.url, str) or not self.url.startswith("https://"):
            raise ValueError("url must be an https address")
        if not (self.url.isascii() and self.url.isprintable()) or " " in self.url:
            raise ValueError("url must be plain printable ASCII without blanks")
        if self.method not in ("GET", "PUT"):
            raise ValueError(f"method must be GET or PUT, got {self.method!r}")
        require_positive(self.timeout, "timeout")
        if not isinstance(self.headers, Mapping):
            raise ValueError("headers must be a mapping of names to values")
        for name, value in self.headers.items():
            check_header(name, value)
        if self.method == "GET" and (self.body is not None or self.length is not None):
            raise ValueError("a GET carries no body")
        if self.method == "PUT" and (self.body is None or not _is_size(self.length)):
            raise ValueError("a PUT needs a body and its length in bytes")


def _is_size(length: object) -> bool:
    return is_whole(length) and length >= 0


def check_header(name: object, value: object) -> None:
    """Refuses a header that is no plain ASCII line, or that the transport must set itself."""
    if not isinstance(name, str) or not _HEADER_NAME.fullmatch(name):
        raise ValueError(f"header name must be letters, digits and dashes, got {name!r}")
    if name.lower() in FORBIDDEN_HEADERS:
        raise ValueError(f"header {name} is set by the transport or would carry a credential")
    if not isinstance(value, str) or not (value.isascii() and value.isprintable()):
        raise ValueError(f"header {name} must have a printable ASCII value")


def status_message(status: int, wanted: str = "200") -> str:
    """What an unwanted status means to a person who holds a link, in a sentence."""
    if status in EXPIRED_STATUSES:
        return f"the server answered {status}; the link has probably expired or was never valid"
    if status == 429 or status >= 500:
        return f"the server answered {status}; try again later"
    return f"the server answered {status}, not {wanted}"


def declared_length(reply: Reply) -> int | None:
    """The announced size of the body; None when the header is missing or is no plain number."""
    text = reply.headers.get("content-length", "").strip()
    if text.isascii() and text.isdigit():
        return int(text) if len(text) <= MAX_LENGTH_DIGITS else 10**MAX_LENGTH_DIGITS
    if text:
        LOG.warning("ignoring a Content-Length of %s", quoted(text))
    return None


class Transport(Protocol):
    def send(self, request: Request) -> Reply:
        """Sends the request; any HTTP status is a reply, and only a network failure raises."""


class _Answer:
    """An urllib response seen as a Reply; a failure while reading becomes a TransportError."""

    def __init__(self, response: http.client.HTTPResponse) -> None:
        self._response = response
        self.status: int = response.status
        self.headers: dict[str, str] = {k.lower(): v for k, v in response.headers.items()}

    def read(self, size: int) -> bytes:
        try:
            return self._response.read(size)
        except (OSError, http.client.HTTPException) as error:
            raise TransportError(f"the body broke off: {_reason(error)}") from error

    def close(self) -> None:
        self._response.close()


class UrllibTransport:
    """The real transport. A redirect is an ordinary reply here, because no handler follows it."""

    def __init__(self, opener: urllib.request.OpenerDirector | None = None) -> None:
        self._opener = opener or build_opener(urllib.request.HTTPSHandler(context=tls_context()))

    def send(self, request: Request) -> Reply:
        headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "identity"}
        if request.method == "PUT":
            # urllib would otherwise label the bytes as a web form, which a signed URL may reject.
            headers["Content-Type"] = "application/octet-stream"
        headers.update(request.headers)
        if request.method == "PUT":
            headers["Content-Length"] = str(request.length)
        call = urllib.request.Request(
            request.url, data=request.body, headers=headers, method=request.method
        )
        try:
            return _Answer(self._opener.open(call, timeout=request.timeout))
        except (OSError, http.client.HTTPException, ValueError) as error:
            LOG.warning("%s request failed: %s", request.method, _reason(error))
            raise TransportError(f"the request failed: {_reason(error)}") from error


def build_opener(
    https: urllib.request.BaseHandler, proxies: dict[str, str] | None = None
) -> urllib.request.OpenerDirector:
    """An opener with a proxy handler, a handler for unknown schemes and `https`, and no more."""
    opener = urllib.request.OpenerDirector()
    for handler in (urllib.request.ProxyHandler(proxies), urllib.request.UnknownHandler(), https):
        opener.add_handler(handler)
    return opener


def tls_context() -> ssl.SSLContext:
    """The system's trust store with the certificate and the host name both checked."""
    return ssl.create_default_context()


def _reason(error: BaseException) -> str:
    """Why a request failed, without the address, which urllib sometimes puts in its messages."""
    inner = error.reason if isinstance(error, urllib.error.URLError) else error
    if isinstance(inner, str):
        return clipped(inner, MAX_REASON_CHARS)
    name = type(inner).__name__
    if isinstance(inner, OSError) and inner.strerror:
        return clipped(f"{name}: {inner.strerror}", MAX_REASON_CHARS)
    return name
