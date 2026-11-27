"""The runtime model: how many words a voice says per second and what that does to a slot."""

from __future__ import annotations

import re

from dramakit.text import require_str
from dramakit.validate import require_non_negative, require_positive, require_whole

# The lip-sync budget is stated for one 15 s clip, the longest the generator takes.
LIPSYNC_WINDOW_S = 15.0

# A tag is the innermost bracket pair that holds a letter or digit, so "[...]" is none; the
# lookahead stops an unclosed bracket from being rescanned once for every character after it.
_AUDIO_TAG = re.compile(r"\[(?=[^\[\]]*[^\W_])[^\[\]]*\]")


def audio_tags(text: str) -> list[str]:
    """The bracketed tags of a voice text with their brackets, in order; empty brackets are none.
    ElevenLabs reads a tag as direction, so it takes time but is not a spoken word.
    """
    return _AUDIO_TAG.findall(require_str(text, "the text to look for audio tags in"))


def without_audio_tags(text: str) -> str:
    """The text with each audio tag turned into a space, so the words around it stay apart."""
    return _AUDIO_TAG.sub(" ", require_str(text, "the text to strip audio tags from"))


def spoken_words(text: str) -> int:
    """Whitespace-separated words a voice says; audio tags and bare punctuation do not count."""
    plain = without_audio_tags(require_str(text, "the text to count"))
    return sum(1 for token in plain.split() if any(c.isalnum() for c in token))


def speaking_seconds(words: int, tempo: float) -> float:
    """Seconds a voice needs for `words` at `tempo` words per second; pauses are in the tempo."""
    return require_whole(words, "words") / require_positive(tempo, "tempo")


def capacity_words(seconds: float, tempo: float) -> float:
    """Words that fill `seconds` of sound wall to wall; a line should stay well below this."""
    return require_non_negative(seconds, "seconds") * require_positive(tempo, "tempo")


def words_per_minute(words: int, seconds: float) -> float:
    return require_whole(words, "words") * 60.0 / require_positive(seconds, "seconds")


def slot_ratio(words: int, slot_s: float, tempo: float) -> float:
    """Speaking time over the time of the slot; one or less fits, above one needs a faster voice."""
    return speaking_seconds(words, tempo) / require_positive(slot_s, "slot_s")


def lipsync_words(per_window: float, seconds: float) -> float:
    """The words-per-window budget of a lip-sync clip scaled to a clip of `seconds`."""
    return (
        require_non_negative(per_window, "per_window")
        * require_non_negative(seconds, "seconds")
        / LIPSYNC_WINDOW_S
    )
