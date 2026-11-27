"""Timed words, the `ffkit-words/1` file that carries them, and the hand corrections applied to
them before cards are cut."""

from __future__ import annotations

import json
import logging
import re
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from ffkit.errors import FfkitError

LOG = logging.getLogger(__name__)

SCHEMA = "ffkit-words/1"
ARROW = "->"
_EDGE_PUNCTUATION = re.compile(r"^[^\w]+|[^\w]+$")
_TRAILING = re.compile(r"[^\w]+$")


class WordsError(FfkitError):
    """A words file or a corrections file that cannot be used; the message names it."""


@dataclass(frozen=True)
class Word:
    text: str
    start: float
    end: float
    probability: float = 1.0


def fold(text: str) -> str:
    """The form words are compared in: no edge punctuation, no case, no accents."""
    plain = unicodedata.normalize("NFKD", _EDGE_PUNCTUATION.sub("", text).casefold())
    return "".join(each for each in plain if not unicodedata.combining(each))


def trailing_punctuation(text: str) -> str:
    match = _TRAILING.search(text)
    return match.group(0) if match else ""


def load_words(path: Path) -> tuple[list[Word], dict[str, Any]]:
    """The words of an `ffkit-words/1` file and the rest of its header."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise WordsError(f"cannot read the words file {path}: {error}") from error
    if not isinstance(document, dict) or document.get("schema") != SCHEMA:
        raise WordsError(f"{path} is not {SCHEMA}; make it with `ffkit captions transcribe`")
    words = []
    for index, row in enumerate(document.get("words", [])):
        try:
            word = Word(
                str(row["text"]), float(row["start"]), float(row["end"]), float(row["probability"])
            )
        except (KeyError, TypeError, ValueError) as error:
            raise WordsError(
                f"{path}: word {index} lacks text, start, end or probability"
            ) from error
        if word.start < 0 or word.end < word.start:
            raise WordsError(
                f"{path}: word {index} ({word.text!r}) runs {word.start:g} to {word.end:g} s"
            )
        words.append(word)
    header = {key: value for key, value in document.items() if key != "words"}
    return words, header


def words_document(
    words: list[Word], *, language: str, model: str, device: str, compute_type: str, source: str
) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "language": language,
        "model": model,
        "device": device,
        "compute_type": compute_type,
        "source": source,
        "words": [
            {
                "text": word.text,
                "start": round(word.start, 3),
                "end": round(word.end, 3),
                "probability": round(word.probability, 3),
            }
            for word in words
        ],
    }


@dataclass(frozen=True)
class Rule:
    wrong: tuple[str, ...]
    right: tuple[str, ...]
    line: int


class Corrections:
    """`wrong -> right` lines, one per line; `#` starts a comment. A side may hold several words.
    Matching ignores case and punctuation at word edges; the punctuation after the last matched
    word stays on the last replacement word, so sentence ends survive."""

    def __init__(self, rules: list[Rule]) -> None:
        self._rules = rules

    @classmethod
    def read(cls, path: Path) -> Corrections:
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError as error:
            raise WordsError(f"cannot read the corrections file {path}: {error}") from error
        rules = []
        for number, line in enumerate(lines, start=1):
            body = line.split("#", 1)[0].strip()
            if not body:
                continue
            wrong, arrow, right = body.partition(ARROW)
            if not arrow or not wrong.strip() or not right.strip():
                raise WordsError(
                    f"{path} line {number}: expected `wrong {ARROW} right`, got {line.strip()!r}"
                )
            keys = tuple(fold(each) for each in wrong.split())
            rules.append(Rule(keys, tuple(right.split()), number))
        return cls(rules)

    def apply(self, words: list[Word]) -> tuple[list[Word], list[Rule]]:
        """The corrected words and the rules that matched nothing."""
        current = list(words)
        unmatched = []
        for rule in self._rules:
            current, hits = self._apply_rule(current, rule)
            if hits == 0:
                unmatched.append(rule)
        return current, unmatched

    @staticmethod
    def _apply_rule(words: list[Word], rule: Rule) -> tuple[list[Word], int]:
        span, hits, out, index = len(rule.wrong), 0, [], 0
        while index < len(words):
            window = words[index : index + span]
            if len(window) == span and tuple(fold(each.text) for each in window) == rule.wrong:
                out.extend(_replacement(window, rule.right))
                index += span
                hits += 1
            else:
                out.append(words[index])
                index += 1
        return out, hits


def _replacement(matched: list[Word], right: tuple[str, ...]) -> list[Word]:
    start, end = matched[0].start, matched[-1].end
    tail = trailing_punctuation(matched[-1].text)
    step = (end - start) / len(right)
    probability = min(each.probability for each in matched)
    shown = [*right[:-1], right[-1] + tail]
    return [
        replace(
            matched[0],
            text=text,
            start=start + i * step,
            end=start + (i + 1) * step,
            probability=probability,
        )
        for i, text in enumerate(shown)
    ]
