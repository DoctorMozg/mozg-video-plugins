"""One profile file being read: a fault is recorded and the reading goes on, so all show."""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

from dramakit.facts import Fact
from dramakit.jsondata import as_object, as_text, as_whole, guarded, read_fact
from dramakit.rates import Rate, RatePack

T = TypeVar("T")
Reader = Callable[[object, str], T]


def optional(read: Reader[T]) -> Reader[T | None]:
    def read_or_none(value: object, what: str) -> T | None:
        return None if value is None else read(value, what)

    return read_or_none


class Reading:
    """The rows, the notes and the linked rates of one file; faults pile up in `problems`."""

    def __init__(self, top: dict[str, object], row_ids: tuple[str, ...], rates: RatePack) -> None:
        self.problems: list[str] = []
        self.facts: dict[str, Fact] = {}
        self._top = top
        self._row_ids = row_ids
        self._rates = rates
        no_rows: dict[str, object] = {}
        self._rows = guarded(
            self.problems, lambda: as_object(top["facts"], "facts", row_ids), no_rows
        )

    def header(self) -> tuple[str, int, str]:
        top = self._top
        return (
            guarded(self.problems, lambda: as_text(top["name"], "name"), ""),
            guarded(self.problems, lambda: as_whole(top["revision"], "revision"), 1),
            guarded(self.problems, lambda: as_text(top["what"], "what"), ""),
        )

    def value(self, row_id: str, read: Reader[T], fallback: T) -> T:
        """The value of a row; the fallback stands in when the row is faulty or missing."""
        if row_id not in self._rows:
            return fallback
        what = f"facts.{row_id}"
        try:
            obj = as_object(self._rows[row_id], what, ("what", "value", "evidence"))
            fact = read_fact(obj, what)
            value = read(obj["value"], f"{what}.value")
        except ValueError as error:
            self.problems.append(str(error))
            return fallback
        self.facts[row_id] = fact
        return value

    def notes(self) -> None:
        """Reads the rows that carry no value; they stand beside the value rows, id for id."""
        raw = self._top.get("notes", {})
        try:
            items = as_object(raw, "notes", (), raw if isinstance(raw, dict) else ())
        except ValueError as error:
            self.problems.append(str(error))
            return
        for note_id, item in items.items():
            what = f"notes.{note_id}"
            if note_id in self._row_ids:
                self.problems.append(f"{what} has the id of a value row; a row is one or the other")
                continue
            try:
                self.facts[note_id] = read_fact(as_object(item, what, ("what", "evidence")), what)
            except ValueError as error:
                self.problems.append(str(error))

    def links(self, required: tuple[str, ...], optional: tuple[str, ...] = ()) -> dict[str, Rate]:
        """The rates the profile is tied to, looked up in the pack by the ids the file gives."""
        if "rates" not in self._top:
            if required:
                self.problems.append("the file is missing ['rates']")
            return {}
        try:
            obj = as_object(self._top["rates"], "rates", required, optional)
            return {key: self._rate(obj[key], f"rates.{key}") for key in obj}
        except ValueError as error:
            self.problems.append(str(error))
            return {}

    def _rate(self, value: object, what: str) -> Rate:
        rate_id = as_text(value, what)
        try:
            return self._rates.get(rate_id)
        except ValueError as error:
            raise ValueError(f"{what}: {error}") from None

    def built(self, make: Callable[[], T]) -> T | None:
        """Builds the profile; its own checks refuse what no single row shows."""
        try:
            return make()
        except ValueError as error:
            self.problems.append(str(error))
            return None
