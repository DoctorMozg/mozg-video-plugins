"""The audio price rules: speech by the character, music by the minute, a sound by the call."""

from __future__ import annotations

import logging
import math
from collections.abc import Mapping

from falkit.estimate_core import (
    Fields,
    NoLengths,
    Quote,
    QuoteBuilder,
    ReferenceLengths,
    UnpriceableInputError,
    measured_seconds,
    plain,
    usd,
)
from falkit.models import Fact, Model, ModelDataError
from falkit.text import quoted

LOG = logging.getLogger(__name__)

MS_PER_MINUTE = 60_000
SECONDS_PER_MINUTE = 60


class PerCharacterRule:
    """Prices a speech endpoint by the characters sent: `text` and every `inputs[].text`.

    A `counted_fields` row names other fields instead, and a `usd_per_call` row adds a flat fee.
    """

    def __init__(self, model: Model) -> None:
        self._rate_fact = model.fact("usd_per_1000_chars")
        self._limit_fact = model.optional_fact("max_chars")
        self._fields_fact = model.optional_fact("counted_fields")
        self._fee_fact = model.optional_fact("usd_per_call")
        # Read once now, so a wrong value fails when the rules are built and not at the first quote.
        self._rate_fact.number()
        if self._limit_fact is not None:
            self._limit_fact.number()
        if self._fee_fact is not None:
            self._fee_fact.number()
        self._names = None if self._fields_fact is None else _field_names(self._fields_fact)

    def quote(self, payload: Mapping[str, object]) -> Quote:
        fields = Fields(payload)
        notes = QuoteBuilder()
        characters, shown = self._characters(fields, notes)
        self._check_limit(characters, notes)
        rate = self._rate_fact.number()
        notes.use(self._rate_fact)
        expected = characters / 1000 * rate
        notes.line(f"{characters} characters{shown} x {usd(rate)} per 1,000 = {usd(expected)}")
        if self._fee_fact is not None:
            notes.use(self._fee_fact)
            fee = self._fee_fact.number()
            expected += fee
            notes.line(f"plus {usd(fee)} for the call = {usd(expected)}")
        return notes.build(expected)

    def _characters(self, fields: Fields, notes: QuoteBuilder) -> tuple[int, str]:
        """The characters to price, and a note of how they split over the fields that were named."""
        if self._names is None or self._fields_fact is None:
            return self._text_and_blocks(fields), ""
        notes.use(self._fields_fact)
        counts = {
            name: len(text) for name in self._names if (text := fields.text(name)) is not None
        }
        if counts:
            return sum(counts.values()), f" ({', '.join(f'{n} {c}' for n, c in counts.items())})"
        if self._limit_fact is None:
            raise UnpriceableInputError(f"the request has {_none_of(self._names)} to count")
        # A required field that is missing fails at the vendor, so the dearest request is held.
        longest = int(self._limit_fact.number())
        notes.line(f"no {' or '.join(self._names)}: counted as the longest, {longest} characters")
        return longest, ""

    def _text_and_blocks(self, fields: Fields) -> int:
        text = fields.text("text")
        blocks = fields.items("inputs")
        if text is None and not blocks:
            raise UnpriceableInputError("the request has neither text nor inputs[].text to count")
        total = 0 if text is None else len(text)
        for index, block in enumerate(blocks):
            if not isinstance(block, Mapping) or not isinstance(block.get("text"), str):
                raise UnpriceableInputError(
                    f"inputs[{index}] must be an object with a text, got {quoted(block)}"
                )
            total += len(block["text"])
        return total

    def _check_limit(self, characters: int, notes: QuoteBuilder) -> None:
        if self._limit_fact is None:
            return
        notes.use(self._limit_fact)
        limit = self._limit_fact.number()
        if characters > limit:
            LOG.warning(
                "%d characters are over the limit of %s for one call", characters, plain(limit)
            )
            raise UnpriceableInputError(
                f"the request has {characters} characters, more than the {plain(limit)} "
                "this endpoint takes in one call"
            )


def _field_names(fact: Fact) -> tuple[str, ...]:
    names = tuple(name.strip() for name in fact.text().split(","))
    if not all(names):
        raise ModelDataError(
            f"the fact {fact.id} must name fields separated by commas, not {quoted(fact.value)}"
        )
    return names


def _none_of(names: tuple[str, ...]) -> str:
    return f"no {names[0]}" if len(names) == 1 else f"neither {' nor '.join(names)}"


class PerMinuteRule:
    """Prices music by the started minute: the length asked for or planned, the longer if both."""

    def __init__(self, model: Model) -> None:
        self._rate_fact = model.fact("usd_per_minute")
        self._longest_fact = model.fact("max_length_ms")
        # Read once now, so a wrong value fails when the rules are built and not at the first quote.
        self._rate_fact.number()
        self._longest_fact.number()

    def quote(self, payload: Mapping[str, object]) -> Quote:
        fields = Fields(payload)
        notes = QuoteBuilder()
        milliseconds = self._length(fields, notes)
        minutes = math.ceil(milliseconds / MS_PER_MINUTE)
        rate = self._rate_fact.number()
        notes.use(self._rate_fact)
        expected = minutes * rate
        notes.line(
            f"{plain(milliseconds / 1000)} s rounds up to {minutes} "
            f"{'minute' if minutes == 1 else 'minutes'} x {usd(rate)} = {usd(expected)}"
        )
        return notes.build(expected)

    def _length(self, fields: Fields, notes: QuoteBuilder) -> int:
        asked = fields.count("music_length_ms")
        planned = self._planned_length(fields, notes)
        if asked is not None and planned is not None:
            # The schemas use music_length_ms only beside a prompt, so a plan can set the length.
            notes.line(
                f"music_length_ms {asked} ms and a composition plan of {planned} ms: "
                "the longer is counted"
            )
            return max(asked, planned)
        if asked is not None:
            return asked
        if planned is not None:
            notes.line(f"no music_length_ms; the composition plan adds up to {planned} ms")
            return planned
        notes.use(self._longest_fact)
        longest = int(self._longest_fact.number())
        LOG.info("no music length given; counted as the longest piece, %d ms", longest)
        notes.line(f"no length given: counted as the longest piece, {longest} ms")
        return longest

    @staticmethod
    def _planned_length(fields: Fields, notes: QuoteBuilder) -> int | None:
        plan = fields.value("composition_plan")
        if plan is None:
            return None
        if not isinstance(plan, Mapping):
            raise UnpriceableInputError(f"composition_plan must be an object, got {quoted(plan)}")
        parts = Fields(plan)
        # Music v1 plans in sections and v2.5 in chunks; a plan holding both counts the longer.
        sections = _added_up("sections", parts.items("sections"))
        chunks = _added_up("chunks", parts.items("chunks"))
        if sections and chunks:
            notes.line(
                f"the composition plan has {sections} ms of sections and {chunks} ms of chunks: "
                "the longer is counted"
            )
        return max(sections, chunks) or None


def _added_up(name: str, pieces: list[object]) -> int:
    total = 0
    for index, piece in enumerate(pieces):
        if not isinstance(piece, Mapping):
            raise UnpriceableInputError(
                f"composition_plan {name}[{index}] must be an object, got {quoted(piece)}"
            )
        length = Fields(piece).count("duration_ms")
        if length is None:
            raise UnpriceableInputError(f"composition_plan {name}[{index}] has no duration_ms")
        total += length
    return total


class PerRequestRule:
    """Prices a sound at one flat rate a call, whatever length it asks for up to the longest."""

    def __init__(self, model: Model) -> None:
        self._rate_fact = model.fact("usd_per_request")
        self._longest_fact = model.fact("max_seconds_total")
        # Read once now, so a wrong value fails when the rules are built and not at the first quote.
        self._rate_fact.number()
        self._longest_fact.number()

    def quote(self, payload: Mapping[str, object]) -> Quote:
        fields = Fields(payload)
        notes = QuoteBuilder()
        self._check_length(fields, notes)
        rate = self._rate_fact.number()
        notes.use(self._rate_fact)
        notes.line(f"one call at {usd(rate)}, whatever its length")
        return notes.build(rate)

    def _check_length(self, fields: Fields, notes: QuoteBuilder) -> None:
        asked = fields.count("seconds_total")
        if asked is None:
            return
        notes.use(self._longest_fact)
        longest = self._longest_fact.number()
        if asked > longest:
            LOG.warning("%d s is over the longest sound of %s s a call", asked, plain(longest))
            raise UnpriceableInputError(
                f"seconds_total asks for {asked} s, more than the {plain(longest)} s "
                "this endpoint makes in one call"
            )


class ReferenceMinuteRule:
    """Prices a voice clone by the started minutes of its reference audio, up to the longest.

    The vendor states no rounding, so a started minute counts. A length nobody measured counts
    as the longest reference the endpoint takes."""

    def __init__(self, model: Model, lengths: ReferenceLengths | None = None) -> None:
        self._lengths = NoLengths() if lengths is None else lengths
        self._rate_fact = model.fact("usd_per_minute")
        self._longest_fact = model.fact("max_seconds")
        # Read once now, so a wrong value fails when the rules are built and not at the first quote.
        self._rate_fact.number()
        self._longest_fact.number()

    def quote(self, payload: Mapping[str, object]) -> Quote:
        fields = Fields(payload)
        notes = QuoteBuilder()
        url = fields.text("audio_url")
        if url is None:
            raise UnpriceableInputError("the request has no audio_url, so no reference to price")
        seconds = self._seconds(url, notes)
        minutes = math.ceil(seconds / SECONDS_PER_MINUTE)
        rate = self._rate_fact.number()
        notes.use(self._rate_fact)
        expected = minutes * rate
        notes.line(
            f"{plain(seconds)} s = {minutes} {'minute' if minutes == 1 else 'minutes'} "
            f"x {usd(rate)} = {usd(expected)}"
        )
        return notes.build(expected)

    def _seconds(self, url: str, notes: QuoteBuilder) -> float:
        notes.use(self._longest_fact)
        longest = self._longest_fact.number()
        measured = measured_seconds(self._lengths, url, "reference audio")
        if measured is None:
            LOG.info("reference audio %s is not measured; held at the longest, %s s", url, longest)
            notes.line(
                "the length of the reference audio is not known beforehand: counted as the "
                f"longest, {plain(longest)} s"
            )
            return longest
        if measured > longest:
            LOG.warning("reference audio of %s s is over the longest of %s s", measured, longest)
            raise UnpriceableInputError(
                f"the reference audio is {plain(measured)} s, more than the {plain(longest)} s "
                "this endpoint takes"
            )
        return measured
