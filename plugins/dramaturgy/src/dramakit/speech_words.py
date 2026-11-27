"""Words and sentences of a spoken text, read the same way in any alphabet."""

from __future__ import annotations

import re

from dramakit.pacing import without_audio_tags
from dramakit.text import require_str, words

# A sentence ends at . ! ? or an ellipsis and the closing quotes or brackets after it.
_STOPS = ".!?\N{HORIZONTAL ELLIPSIS}"
_CLOSERS = (
    "\"')]"
    "\N{RIGHT DOUBLE QUOTATION MARK}"
    "\N{RIGHT SINGLE QUOTATION MARK}"
    "\N{RIGHT-POINTING DOUBLE ANGLE QUOTATION MARK}"
)
_SENTENCE = re.compile(
    rf"\S.*?(?:[{re.escape(_STOPS)}][{re.escape(_CLOSERS)}]*(?=\s)|$)", re.DOTALL
)


def tokens(text: str) -> tuple[str, ...]:
    """The words of a text as written, tags and punctuation left out, apostrophes straightened."""
    return tuple(words(without_audio_tags(require_str(text, "the text to split into words"))))


def sentences(text: str) -> list[str]:
    """The sentences of a text that hold a word, trimmed; a tag or a dash alone is no sentence."""
    found = _SENTENCE.findall(require_str(text, "the text to split into sentences"))
    return [sentence.strip() for sentence in found if tokens(sentence)]
