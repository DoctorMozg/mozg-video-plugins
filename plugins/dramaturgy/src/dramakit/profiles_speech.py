"""How the exporter asks a voice endpoint to speak: the fields of its request, its language names
and the limit on the sound a request may return."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import TypeVar

from dramakit.jsondata import as_number, as_object, as_text, as_whole
from dramakit.profile_values import require_input_field
from dramakit.validate import require_positive, require_text, require_whole

T = TypeVar("T")

# The sound of a request stops short of its words once the limit is spent, so the plan asks for
# half as much again as the line is estimated to need.
TOKEN_MARGIN = 1.5


@dataclass(frozen=True)
class TokenLimit:
    """A speech endpoint that stops at a number of codec tokens: how many make a second of sound,
    and how many a request gets where it asks for none."""

    per_second: float
    default: int
    maximum: int

    def __post_init__(self) -> None:
        require_positive(self.per_second, "the codec tokens per second of a token limit")
        require_whole(self.default, "the default of a token limit", 1)
        require_whole(self.maximum, "the maximum of a token limit", self.default)

    def needed(self, seconds: float) -> int:
        """The limit for a line of `seconds` of sound: at least the default, at most the maximum."""
        wanted = math.ceil(require_positive(seconds, "seconds") * self.per_second * TOKEN_MARGIN)
        return min(self.maximum, max(self.default, wanted))


@dataclass(frozen=True)
class SpeechRequest:
    """The input fields a speech request fills. `embedding_field` is None where the endpoint takes
    a voice by name only; `language_names` is None where it takes the two-letter code."""

    voice_field: str
    embedding_field: str | None
    language_field: str
    language_names: Mapping[str, str] | None
    tokens: TokenLimit | None

    def __post_init__(self) -> None:
        require_input_field(self.voice_field, "the voice field of a speech request")
        require_input_field(self.language_field, "the language field of a speech request")
        if self.embedding_field is not None:
            require_input_field(self.embedding_field, "the embedding field of a speech request")
        if self.language_names is not None:
            for code, name in self.language_names.items():
                require_text(code, "a language code of a speech request")
                require_text(name, f"the name of the language {code}")
            object.__setattr__(self, "language_names", MappingProxyType(dict(self.language_names)))

    def language(self, code: str) -> str | None:
        """What the endpoint calls the language of a two-letter code; None where it names none."""
        return code if self.language_names is None else self.language_names.get(code)


def read_speech_request(value: object, what: str) -> SpeechRequest:
    obj = as_object(
        value,
        what,
        ("voice_field", "embedding_field", "language_field", "language_names", "tokens"),
    )
    names, tokens, embedding = obj["language_names"], obj["tokens"], obj["embedding_field"]
    limit = None if tokens is None else _tokens(tokens, f"{what}.tokens")
    return _built(
        what,
        lambda: SpeechRequest(
            voice_field=as_text(obj["voice_field"], f"{what}.voice_field"),
            embedding_field=None
            if embedding is None
            else as_text(embedding, f"{what}.embedding_field"),
            language_field=as_text(obj["language_field"], f"{what}.language_field"),
            language_names=None if names is None else _names(names, f"{what}.language_names"),
            tokens=limit,
        ),
    )


def _names(value: object, what: str) -> dict[str, str]:
    found = as_object(value, what, (), value if isinstance(value, dict) else ())
    return {code: as_text(name, f"{what}.{code}") for code, name in found.items()}


def _tokens(value: object, what: str) -> TokenLimit:
    obj = as_object(value, what, ("per_second", "default", "maximum"))
    return _built(
        what,
        lambda: TokenLimit(
            as_number(obj["per_second"], f"{what}.per_second"),
            as_whole(obj["default"], f"{what}.default"),
            as_whole(obj["maximum"], f"{what}.maximum"),
        ),
    )


def _built(what: str, make: Callable[[], T]) -> T:
    """Builds a value; what its own checks refuse is reported with the place of the row."""
    try:
        return make()
    except ValueError as error:
        raise ValueError(f"{what}: {error}") from None
