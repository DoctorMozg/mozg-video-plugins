"""Stock lines with no new information, by kind (DLG-004); hand-picked.

Run on 42 dialogue blocks of 8 kept scripts, 2026-11-19: none flagged; recall UNTESTED.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from types import MappingProxyType

from dramakit.speech_words import tokens
from dramakit.validate import require_text

# What stands for a capitalised word in the middle of a sentence, which is taken for a name.
NAME = "<name>"

# Up to two names after the words, a short address, and a short time to spend.
_NAME = rf"(?: {NAME}){{0,2}}"
_CROWD = r"(?: (?:there|again|back|everyone|everybody|all|folks|guys|friends?))?"
_WHILE = r"(?: (?:now|later|tonight|for a (?:minute|moment|second)))?"

# Greetings are cut, as in the speech rules of the screenwriter prompt of an earlier pipeline.
GREETING = (
    rf"(?:hello|hi|hey|hiya|howdy|greetings|welcome){_CROWD}{_NAME}",
    rf"good (?:morning|afternoon|evening|night|day){_CROWD}{_NAME}",
    rf"(?:goodbye|bye|farewell|see you(?: (?:later|soon|tomorrow))?|take care){_NAME}",
    r"how are you(?: (?:doing|today))?",
    rf"nice to meet you{_NAME}",
)

# "What is happening?" and "I do not understand", cut by the same speech rules.
REQUEST_TO_EXPLAIN = (
    r"what(?:'s| is) (?:happening|going on)",
    r"what happened(?: here)?",
    r"what do you mean",
    r"what are you talking about",
    r"i (?:do not|don't) (?:understand|get it)",
    r"(?:please )?(?:can|could) you explain(?: (?:that|this|it))?",
    r"(?:please )?explain(?: (?:that|this|it|yourself))?",
    r"tell me what(?:'s| is) (?:happening|going on)",
)

# "We need to talk" is cut as an empty line by the same speech rules.
ANNOUNCEMENT_OF_A_TALK = (
    rf"we (?:(?:need|have|ought) to|should|must) talk(?: about (?:this|it|that|us))?{_WHILE}",
    rf"(?:can|could) we talk{_WHILE}",
    rf"i (?:need|have|want|would like) to (?:talk|speak) (?:to|with) you{_WHILE}",
    r"let me explain",
    r"i have something to (?:tell|say to) you",
    r"there(?:'s| is) something (?:i|we) (?:(?:need|have) to|must) (?:tell|discuss|say)(?: you)?",
)

# From the "empty phrases to avoid" list of a serial micro-drama prompt library of the author.
NEEDS_THE_PICTURE = (
    r"still here",
    r"i remember",
    r"not again",
    r"keep moving",
    r"one more day",
    r"that's it",
    r"the place",
    r"his voice",
)

# Each kind as a message names it, with the patterns that a whole sentence must match.
STOCK: Mapping[str, tuple[re.Pattern[str], ...]] = MappingProxyType(
    {
        kind: tuple(re.compile(pattern) for pattern in patterns)
        for kind, patterns in {
            "a greeting": GREETING,
            "a request to explain": REQUEST_TO_EXPLAIN,
            "an announcement of a talk": ANNOUNCEMENT_OF_A_TALK,
            "a line that works only with the picture": NEEDS_THE_PICTURE,
        }.items()
    }
)


def form_of(sentence: str) -> str:
    """The words of a sentence in lower case; a capitalised one after the first is a name."""
    return " ".join(
        NAME if _is_name(place, word) else word.casefold()
        for place, word in enumerate(tokens(sentence))
    )


def _is_name(place: int, word: str) -> bool:
    """A word that begins with a capital and goes on in lower case, anywhere but first; not I."""
    return place > 0 and word[0].isupper() and word[1:].islower() and not word.startswith("I'")


def kind_of(sentence: str) -> str | None:
    """What kind of stock line the whole sentence is, or None."""
    form = form_of(require_text(sentence, "the sentence to look up in the stock lines"))
    for kind, patterns in STOCK.items():
        if any(pattern.fullmatch(form) for pattern in patterns):
            return kind
    return None
