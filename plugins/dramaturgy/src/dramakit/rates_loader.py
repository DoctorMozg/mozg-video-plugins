"""Reads data/rates/en.json into a RatePack and reports every faulty rate, not just the first."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from dramakit.errors import DataFileError
from dramakit.jsondata import (
    as_choice,
    as_list,
    as_object,
    as_text,
    broken,
    guarded,
    optional_number,
    read_binds,
    read_each,
    read_evidence_list,
)
from dramakit.rates import Rate, RatePack, Unit
from dramakit.strict_json import read_json_file

LOG = logging.getLogger(__name__)

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "data" / "rates" / "en.json"

_RATE_KEYS = ("id", "what", "unit", "evidence")
_RATE_OPTIONAL_KEYS = ("value", "low", "high", "binds")

# Commands take the loader as an argument, so a test can serve a small pack.
RatePackSource = Callable[[], RatePack]


def load_rates(path: Path | None = None) -> RatePack:
    """Loads the shipped English pack, or the file at `path`; a broken file raises DataFileError."""
    target = DEFAULT_PATH if path is None else path
    try:
        data = read_json_file(target, "the rates file")
    except (OSError, ValueError) as error:
        raise DataFileError(str(error)) from error
    pack = parse_rates(data, str(target))
    LOG.info("loaded %d rates for %s from %s", len(pack.rates), pack.language, target)
    return pack


def parse_rates(data: object, source: str) -> RatePack:
    """Builds the pack from decoded JSON; `source` only names the file in messages."""
    try:
        top = as_object(data, "the file", ("language", "rates"))
    except ValueError as error:
        raise broken(source, [str(error)]) from error
    problems: list[str] = []
    language = guarded(problems, lambda: as_text(top["language"], "language"), "")
    raw_rates: list[object] = guarded(problems, lambda: as_list(top["rates"], "rates"), [])
    rates = read_each(problems, "rates", raw_rates, _rate)
    if problems:
        raise broken(source, problems)
    try:
        return RatePack(language, tuple(rates))
    except ValueError as error:
        raise broken(source, [str(error)]) from error


def _rate(value: object) -> Rate:
    obj = as_object(value, "the rate", _RATE_KEYS, _RATE_OPTIONAL_KEYS)
    return Rate(
        id=as_text(obj["id"], "id"),
        what=as_text(obj["what"], "what"),
        unit=as_choice(obj["unit"], "unit", Unit),
        evidence=read_evidence_list(obj["evidence"], "evidence"),
        value=optional_number(obj, "value", "the rate"),
        low=optional_number(obj, "low", "the rate"),
        high=optional_number(obj, "high", "the rate"),
        binds=read_binds(obj.get("binds")),
    )
