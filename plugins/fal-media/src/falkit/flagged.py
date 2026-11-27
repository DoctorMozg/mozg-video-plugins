"""What fal says when it flags an input: where the value sits, the labels it gives, whose filter."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from falkit.text import clipped, quoted

# fal adds this label when the moderation layer of the model itself refused the request.
MODEL_LABEL = "model_moderated"
MAX_PARTS = 8
MAX_LABELS = 8
MAX_CHARS = 60

Part = str | int
Record = dict[str, list[Part]]


def _parts(value: object) -> list[Part]:
    """The usable items of a list: names cut to a line, whole indexes; the rest is dropped."""
    if not isinstance(value, list):
        return []
    found: list[Part] = []
    for item in value:
        if isinstance(item, int) and not isinstance(item, bool) and item >= 0:
            found.append(item)
        elif isinstance(item, str) and (name := clipped(item, MAX_CHARS)):
            found.append(name)
    return found


@dataclass(frozen=True)
class Flagged:
    """The input a content filter flagged: its place in the request and the labels given."""

    loc: tuple[Part, ...] = ()
    categories: tuple[str, ...] = ()

    @classmethod
    def from_record(cls, record: Mapping[str, object]) -> Flagged | None:
        """Reads the `loc` and `categories` of an error of fal or of the ledger; None if bare."""
        if not isinstance(record, Mapping):
            raise ValueError(f"record must be a mapping, got {quoted(record)}")
        loc = tuple(_parts(record.get("loc"))[:MAX_PARTS])
        labels = (part for part in _parts(record.get("categories")) if isinstance(part, str))
        categories = tuple(dict.fromkeys(labels))[:MAX_LABELS]
        return cls(loc, categories) if loc or categories else None

    def as_record(self) -> Record:
        """The fields an `error` object of the ledger carries; one that is empty is left out."""
        record: Record = {}
        if self.loc:
            record["loc"] = list(self.loc)
        if self.categories:
            record["categories"] = [*self.categories]
        return record

    @property
    def place(self) -> str:
        """Where the value sits, as `body.image_urls.1`; empty when fal named no place."""
        return ".".join(str(part) for part in self.loc)

    def sentence(self, kind: str) -> str:
        """Whose filter flagged which input, in one sentence for a person."""
        if not isinstance(kind, str):
            raise ValueError(f"kind must be a text, got {quoted(kind)}")
        own = kind == MODEL_LABEL or MODEL_LABEL in self.categories
        who = "the model's own moderation" if own else "fal's safety check or a partner's filter"
        where = self.place or "an input that fal did not name"
        labels = ", ".join(self.categories) or "no label given"
        return f"{who} flagged {where} ({labels})"
