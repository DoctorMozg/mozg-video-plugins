"""The word lists the listing checks hold a text against, in English and Russian.

Every list below is the author's judgement from the platforms' published guidance and
common machine-writing tells; on 2026-11-19 the lists fired 0 times on 30 generated English, Arabic
and German listings (no false positive from a word list). Their misses on human or unrepaired
model text, and the whole Russian list, stay UNTESTED. A phrase is a stem, matched in lower case.
"""

from __future__ import annotations

from typing import Final

# Asks of the viewer that the platforms rank down or name as engagement bait.
BAIT: Final = (
    "like and subscribe",
    "subscribe",
    "follow for",
    "follow me",
    "follow us",
    "comment below",
    "comment your",
    "comment if",
    "tag a friend",
    "tag someone",
    "share this",
    "share with",
    "hit the bell",
    "turn on notifications",
    "smash that",
    "drop a",
    "let me know in the comments",
    "double tap",
    "repost",
    "подписывай",
    "подпишись",
    "подпишитесь",
    "ставь лайк",
    "ставьте лайк",
    "жми лайк",
    "пиши в комментар",
    "пишите в комментар",
    "напиши в комментар",
    "напишите в комментар",
    "отметь друга",
    "отметьте друга",
    "поделись",
    "поделитесь",
    "колокольчик",
)

# Turns of phrase that read as machine-written, matched as stems.
TONE: Final = (
    "dive into",
    "delve",
    "tapestry",
    "testament to",
    "game-changer",
    "game changer",
    "unleash",
    "unlock the",
    "buckle up",
    "in a world where",
    "embark on",
    "journey through",
    "look no further",
    "погрузитесь",
    "погрузись",
    "в мире, где",
    "откройте для себя",
    "захватывающее путешествие",
    "уникальн",
    "незабываем",
)

# Hype words that promise more than a text can show; each is fine when the film itself says it.
HYPE: Final = (
    "shocking",
    "unbelievable",
    "incredible",
    "insane",
    "mind-blowing",
    "blow your mind",
    "you won't believe",
    "you will not believe",
    "what happens next",
    "ultimate",
    "greatest",
    "best ever",
    "worst",
    "never before",
    "шок",
    "невероятн",
    "не поверите",
    "такого вы ещё не видели",
    "такого вы еще не видели",
    "лучший в мире",
    "самый лучший",
    "потрясающ",
)

# A pattern of denial and correction ("not just a, but b") that machine writing leans on.
DENIAL: Final = (
    r"\bnot (?:just|only|merely|simply)\b[^.!?\n]{0,60}\b(?:but|it's|it is)\b",
    r"\bне (?:просто|только)\b[^.!?\n]{0,60}\b(?:а|но)\b",  # noqa: RUF001
)

# Languages written in Cyrillic, in which a Latin word is out of place unless it is a name.
CYRILLIC_LANGUAGES: Final = frozenset({"ru", "uk", "be", "bg", "sr", "kk"})
