"""How a quote is held against the text it quotes, and which text a decision stands on."""

from __future__ import annotations

import hashlib
import re
import unicodedata

from dramakit.text import require_str

# Shorter pieces match almost any text, so they prove nothing about the artifact.
MIN_EXCERPT = 3
_QUOTED = re.compile(r'"([^"]+)"')
_ELLIPSIS = re.compile(r"\.\.\.|\N{HORIZONTAL ELLIPSIS}")
# A judge types straight marks where the artifact has curly ones and long dashes.
_STRAIGHT = str.maketrans(
    {
        0x2018: "'",
        0x2019: "'",
        0x201C: '"',
        0x201D: '"',
        0x2013: "-",
        0x2014: "-",
    }
)


def quote_form(text: str) -> str:
    """The form a quote and the text it quotes are compared in: straight marks, lower case, one
    space between words.
    """
    normal = unicodedata.normalize("NFKC", require_str(text, "the text to compare"))
    return " ".join(normal.translate(_STRAIGHT).casefold().split())


def quoted_pieces(quote: str) -> list[str]:
    """Every double-quoted piece of a quote in `quote_form`, split at ellipses, of any length."""
    quoted = _QUOTED.findall(require_str(quote, "the quote").translate(_STRAIGHT))
    return [quote_form(part) for text in quoted for part in _ELLIPSIS.split(text)]


def excerpts(quote: str) -> list[str]:
    """The double-quoted pieces of a quote in `quote_form`, split at ellipses; a piece shorter
    than `MIN_EXCERPT` characters is left out.
    """
    return [piece for piece in quoted_pieces(quote) if len(piece) >= MIN_EXCERPT]


def quoted_text(quote: str) -> str:
    """The text that a decision stands on: the excerpts of the quote, one to a line. A quote with
    none, such as the one a script writes, stands on the whole of it.
    """
    found = excerpts(quote)
    return "\n".join(found) if found else quote_form(quote)


def quoted_digest(quote: str) -> str:
    """The sha256 of `quoted_text`, which names the text a decision was given for."""
    # JSON can carry a lone surrogate, which strict UTF-8 refuses to encode.
    return hashlib.sha256(quoted_text(quote).encode("utf-8", "surrogatepass")).hexdigest()
