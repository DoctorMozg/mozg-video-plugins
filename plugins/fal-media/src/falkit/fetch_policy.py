"""Which urls a download may fetch or an upload may go to: https, listed hosts, no credentials."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Collection
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit

from falkit.config import DOWNLOAD_BUCKET_HOST, DOWNLOAD_BUCKET_PATH, DOWNLOAD_DOMAINS
from falkit.errors import FalError
from falkit.text import clipped, quoted

LOG = logging.getLogger(__name__)

MAX_URL_CHARS = 2_048
# What a url shown in a message or a row is cut to.
MAX_SHOWN_CHARS = 200
HTTPS_PORT = 443

# Visible ASCII without the backslash, which some parsers read as a slash and others do not.
_PLAIN = re.compile(r"[\x21-\x5b\x5d-\x7e]+")
_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST_NAME = re.compile(rf"{_LABEL}(?:\.{_LABEL})+")
MAX_HOST_CHARS = 253


class UrlRefusedError(FalError):
    """A url that the policy does not allow; the message names the rule it breaks."""


def require_host(value: object) -> str:
    """A lower-case DNS name with at least two labels, which keeps wildcards and numbers out."""
    if not isinstance(value, str) or len(value) > MAX_HOST_CHARS or not _HOST_NAME.fullmatch(value):
        raise ValueError(
            f"a host must be a lower-case DNS name such as a.example.com, got {quoted(value)}"
        )
    # Short and hex forms such as 127.1 or 0x7f.1 are addresses too,
    # and the last label of a real name starts with a letter.
    if not value.rsplit(".", 1)[-1][0].isalpha():
        raise ValueError(f"a host must be a name and not an address, got {quoted(value)}")
    return value


@dataclass(frozen=True)
class DownloadHosts:
    """Where a download may come from: whole domains, and single hosts under one path each."""

    domains: tuple[str, ...]
    paths: tuple[tuple[str, str], ...]
    named: str

    def __post_init__(self) -> None:
        for domain in self.domains:
            require_host(domain)
        for host, prefix in self.paths:
            require_host(host)
            # Without the closing slash, /bucket would also let /bucket-of-someone-else through.
            if not (prefix.startswith("/") and prefix.endswith("/") and len(prefix) > 1):
                raise ValueError(f"a path must start and end with a slash, got {quoted(prefix)}")
        if not self.named.strip():
            raise ValueError("named must say what the list is, for a refusal to name it")

    def allows(self, host: str, path: str) -> bool:
        if any(host == domain or host.endswith("." + domain) for domain in self.domains):
            return True
        return any(host == listed and path.startswith(prefix) for listed, prefix in self.paths)


# A domain stands for itself and its subdomains; the bucket host only for the path of fal's bucket.
FAL_DOWNLOAD_HOSTS = DownloadHosts(
    DOWNLOAD_DOMAINS, ((DOWNLOAD_BUCKET_HOST, DOWNLOAD_BUCKET_PATH),), "one of fal's download hosts"
)


def display_url(url: str) -> str:
    """The url as it may be shown and stored: no credentials, port, query or fragment."""
    text = url.strip()
    try:
        parts = urlsplit(text)
        host = parts.hostname or ""
    except ValueError:
        return clipped(text.split("?", 1)[0].split("#", 1)[0], MAX_SHOWN_CHARS)
    return clipped(f"{parts.scheme}://{host}{parts.path}", MAX_SHOWN_CHARS)


def check_download_url(url: object, hosts: DownloadHosts = FAL_DOWNLOAD_HOSTS) -> str:
    """Gives the url back when a download may fetch it; otherwise says which rule it breaks."""
    if not isinstance(url, str) or not url:
        raise UrlRefusedError(f"a download url must be a non-empty text, got {quoted(url)}")
    shown = display_url(url)
    problem = _problem(url, hosts.allows, f"is not {hosts.named}")
    if problem is not None:
        LOG.warning("download refused for %s: %s", shown, problem)
        raise UrlRefusedError(f"{shown} is refused: {problem}")
    return url


def check_upload_url(url: object, allowed_hosts: Collection[str] = ()) -> str:
    """Gives a signed address back when a PUT may go there; a message shows no more than a host."""
    if not isinstance(url, str) or not url:
        raise UrlRefusedError(f"an upload url must be a non-empty text, got {quoted(url)}")
    if isinstance(allowed_hosts, str):
        raise ValueError(f"allowed_hosts must be a list of host names, got {quoted(allowed_hosts)}")
    named = frozenset(require_host(host) for host in allowed_hosts)

    def allowed(host: str, path: str) -> bool:
        return host in named or FAL_DOWNLOAD_HOSTS.allows(host, path)

    problem = _problem(url, allowed, "is neither one of fal's hosts nor allowed by name")
    if problem is not None:
        LOG.warning("upload refused: %s", problem)
        raise UrlRefusedError(f"the upload address is refused: {problem}")
    return url


def _problem(url: str, allowed: Callable[[str, str], bool], unlisted: str) -> str | None:
    """The first rule the url breaks, or None. `allowed` judges a host and path against the list."""
    if len(url) > MAX_URL_CHARS:
        return f"it is longer than {MAX_URL_CHARS} characters"
    if not _PLAIN.fullmatch(url):
        return "it holds a blank, a control character, a backslash or a letter outside ASCII"
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as error:
        return f"it cannot be read as a url ({error})"
    if parts.scheme != "https":
        return "only https is allowed"
    if "@" in parts.netloc:
        return "it carries credentials"
    host = parts.hostname or ""
    if port not in (None, HTTPS_PORT):
        return f"port {port} is not the https port"
    if not allowed(host, parts.path):
        return f"the host {host!r} {unlisted}"
    return _bad_path(parts.path)


def _bad_path(path: str) -> str | None:
    """A path that climbs out of a folder, or hides a separator, could leave the bucket path."""
    for segment in path.split("/"):
        decoded = unquote(segment)
        if decoded in (".", ".."):
            return "its path climbs with a dot segment"
        if "/" in decoded or "\\" in decoded or not decoded.isprintable():
            return "its path hides a separator or a control character in an escape"
    return None
