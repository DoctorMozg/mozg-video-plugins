"""The price data file: dated facts that name their source, read strictly, with the stale check."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from types import MappingProxyType
from typing import Final, Literal, cast, get_args

from falkit.config import MODELS_PATH, STALE_AFTER_DAYS
from falkit.data_reader import DataReader
from falkit.errors import FalError
from falkit.schemas_index import ENDPOINT_ID
from falkit.strict_json import StrictJsonError, read_json_file
from falkit.text import quoted
from falkit.validate import is_number, is_whole, require_day

LOG = logging.getLogger(__name__)
_FAL_PREFIX: Final = "fal-ai/"

SCHEMA_VERSION = 1
CURRENCY = "USD"

Basis = Literal["page", "derived", "assumed"]
Kind = Literal["video", "image", "speech", "music", "sound"]
# A plan can request only a Kind; a mesh endpoint is priced for a submit made outside a plan.
ModelKind = Kind | Literal["mesh"]
Pricing = Literal[
    "seedance",
    "h3",
    "recast",
    "image_tiers",
    "image_table",
    "per_1000_chars",
    "per_minute",
    "per_request",
    "per_reference_minute",
    "lipsync",
    "h3_insert",
    "h3_extend",
    "image_area",
    "hunyuan_3d",
    "meshy_mesh",
    "meshy_rigging",
    "tripo_mesh",
    "trellis_mesh",
    "per_unit",
    "motion_control",
    "per_input_second",
    "per_output_second",
    "audio_blocks",
    "video_upscaler",
]

BASES: tuple[str, ...] = get_args(Basis)
KINDS: tuple[str, ...] = get_args(Kind)
MODEL_KINDS: tuple[str, ...] = (*get_args(Kind), "mesh")
PRICINGS: tuple[str, ...] = get_args(Pricing)

# A table is size -> quality -> number at most; deeper nesting would be a mistake in the file.
_MAX_TABLE_DEPTH = 2


class ModelDataError(FalError):
    """The price data file breaks a rule of its own format; the message names the place."""


class UnpricedError(FalError):
    """The guard cannot rely on a price for this request, so it must not run unasked."""


class UnknownEndpointError(UnpricedError):
    """No rule prices this endpoint; version 1 prices the listed ones and denies the rest."""


@dataclass(frozen=True)
class Fact:
    """One number or text of the data with where it was read, what it covers and when."""

    id: str
    value: object
    unit: str
    population: str
    basis: Basis
    source_url: str
    verified_on: date
    quote: str = ""
    note: str = ""

    def age_days(self, today: date) -> int:
        return (require_day(today, "today") - self.verified_on).days

    def is_stale(self, today: date) -> bool:
        return self.age_days(today) > STALE_AFTER_DAYS

    def number(self) -> float:
        if not is_number(self.value):
            raise self._wrong("a number")
        return float(self.value)

    def text(self) -> str:
        if not isinstance(self.value, str):
            raise self._wrong("a text")
        return self.value

    def numbers(self) -> dict[str, float]:
        return self._numbers_of(self.value)

    def number_tables(self) -> dict[str, dict[str, float]]:
        if not isinstance(self.value, Mapping):
            raise self._wrong("a table of tables of numbers")
        return {name: self._numbers_of(row) for name, row in self.value.items()}

    def texts(self) -> dict[str, str]:
        if not isinstance(self.value, Mapping) or not all(
            isinstance(item, str) for item in self.value.values()
        ):
            raise self._wrong("a table of texts")
        return {name: str(item) for name, item in self.value.items()}

    def _numbers_of(self, table: object) -> dict[str, float]:
        if not isinstance(table, Mapping):
            raise self._wrong("a table of numbers")
        row: dict[str, float] = {}
        for name, item in table.items():
            if not is_number(item):
                raise self._wrong("a table of numbers")
            row[name] = float(item)
        return row

    def _wrong(self, wanted: str) -> ModelDataError:
        return ModelDataError(f"the fact {self.id} must hold {wanted}, not {quoted(self.value)}")


@dataclass(frozen=True)
class Endpoint:
    id: str
    sync_ok: bool


@dataclass(frozen=True)
class Model:
    """The endpoints that share one price rule, and the facts the rule reads."""

    id: str
    kind: ModelKind
    pricing: Pricing
    endpoints: Mapping[str, Endpoint]
    facts: Mapping[str, Fact]

    def fact(self, name: str) -> Fact:
        found = self.facts.get(name)
        if found is None:
            raise ModelDataError(f"the model {self.id} has no fact {name!r}")
        return found

    def optional_fact(self, name: str) -> Fact | None:
        return self.facts.get(name)

    def facts_under(self, prefix: str) -> dict[str, Fact]:
        """The facts named `<prefix><suffix>`, keyed by the suffix."""
        return {
            name.removeprefix(prefix): fact
            for name, fact in self.facts.items()
            if name.startswith(prefix)
        }


class _Reader(DataReader):
    """Turns the parsed JSON into typed objects; every refusal names the place in the file."""

    def __init__(self, origin: str) -> None:
        super().__init__(origin, ModelDataError)

    def models(self, document: object) -> dict[str, Model]:
        top = self.as_object(document, "the file")
        self.require_keys(top, "the file", ("schema_version", "currency", "models"))
        version = top["schema_version"]
        if not is_whole(version) or version != SCHEMA_VERSION:
            raise self.failure("schema_version", f"must be {SCHEMA_VERSION}, got {quoted(version)}")
        if top["currency"] != CURRENCY:
            raise self.failure("currency", f"must be {CURRENCY!r}, got {quoted(top['currency'])}")
        table = self.as_object(top["models"], "models")
        if not table:
            raise self.failure("models", "must name at least one model")
        return {name: self._model(name, raw) for name, raw in table.items()}

    def _model(self, name: str, raw: object) -> Model:
        where = f"models/{name}"
        body = self.as_object(raw, where)
        self.require_keys(body, where, ("kind", "pricing", "endpoints", "facts"))
        return Model(
            id=name,
            kind=cast(ModelKind, self.require_choice(body, "kind", MODEL_KINDS, where)),
            pricing=cast(Pricing, self.require_choice(body, "pricing", PRICINGS, where)),
            endpoints=MappingProxyType(self._endpoints(body["endpoints"], where)),
            facts=MappingProxyType(self._facts(name, body["facts"], where)),
        )

    def _endpoints(self, raw: object, parent: str) -> dict[str, Endpoint]:
        where = f"{parent}/endpoints"
        table = self.as_object(raw, where)
        if not table:
            raise self.failure(where, "must name at least one endpoint")
        found: dict[str, Endpoint] = {}
        for endpoint_id, entry in table.items():
            at = f"{where}/{endpoint_id}"
            if not ENDPOINT_ID.fullmatch(endpoint_id):
                raise self.failure(at, "is not a usable endpoint id")
            body = self.as_object(entry, at)
            self.require_keys(body, at, ("sync_ok",))
            flag = body["sync_ok"]
            if not isinstance(flag, bool):
                raise self.failure(f"{at}/sync_ok", f"must be true or false, got {quoted(flag)}")
            found[endpoint_id] = Endpoint(endpoint_id, flag)
        return found

    def _facts(self, model: str, raw: object, parent: str) -> dict[str, Fact]:
        where = f"{parent}/facts"
        table = self.as_object(raw, where)
        if not table:
            raise self.failure(where, "must hold at least one fact")
        return {name: self._fact(model, name, entry, where) for name, entry in table.items()}

    def _fact(self, model: str, name: str, raw: object, parent: str) -> Fact:
        where = f"{parent}/{name}"
        body = self.as_object(raw, where)
        self.require_keys(
            body,
            where,
            ("value", "unit", "population", "basis", "source_url", "verified_on"),
            ("quote", "note"),
        )
        basis = self.require_choice(body, "basis", BASES, where)
        quote = self.optional_text(body, "quote", where)
        note = self.optional_text(body, "note", where)
        if basis == "page" and not quote:
            raise self.failure(where, "a fact read from a page must carry the quote")
        if basis != "page" and not note:
            raise self.failure(where, f"a fact with basis {basis} must carry a note that says how")
        return Fact(
            id=f"{model}:{name}",
            value=self._value(body["value"], f"{where}/value"),
            unit=self.require_text(body, "unit", where),
            population=self.require_text(body, "population", where),
            basis=cast(Basis, basis),
            source_url=self.require_url(body, "source_url", where),
            verified_on=self.require_day(body, "verified_on", where),
            quote=quote,
            note=note,
        )

    def _value(self, value: object, where: str, depth: int = 0) -> object:
        if isinstance(value, str) and value.strip():
            return value
        if is_number(value) and value >= 0:
            return value
        if isinstance(value, Mapping) and value and depth < _MAX_TABLE_DEPTH:
            for key, item in value.items():
                if not key.strip():
                    raise self.failure(where, "has a table key that is blank")
                self._value(item, f"{where}/{key}", depth + 1)
            return value
        raise self.failure(
            where, f"must be a text, a number of 0 or more, or a table of them, got {quoted(value)}"
        )


class Models:
    """Every model rule of the data file, found by the endpoint it prices."""

    def __init__(self, models: Mapping[str, Model]) -> None:
        owners: dict[str, str] = {}
        for model in models.values():
            for endpoint in model.endpoints:
                if endpoint in owners:
                    raise ModelDataError(
                        f"the endpoint {endpoint!r} is priced by both {owners[endpoint]} "
                        f"and {model.id}"
                    )
                owners[endpoint] = model.id
        self._models = MappingProxyType(dict(models))
        self._owners = MappingProxyType(owners)

    @classmethod
    def parse(cls, document: object, origin: str = "price data") -> Models:
        return cls(_Reader(origin).models(document))

    @classmethod
    def load(cls, path: Path = MODELS_PATH) -> Models:
        try:
            document = read_json_file(path, "price data")
        except StrictJsonError as error:
            LOG.warning("price data %s cannot be read: %s", path, error)
            raise ModelDataError(str(error)) from error
        models = cls.parse(document, str(path))
        LOG.debug(
            "price data %s: %d models, %d endpoints, %d facts",
            path,
            len(models.models),
            len(models.endpoints()),
            len(models.facts()),
        )
        return models

    @property
    def models(self) -> Mapping[str, Model]:
        return self._models

    def endpoints(self) -> tuple[str, ...]:
        return tuple(sorted(self._owners))

    def model_for(self, endpoint: str) -> Model:
        owner = self._owners.get(endpoint)
        if owner is None:
            LOG.warning("no price rule for the endpoint %s", quoted(endpoint))
            message = f"no price rule for the endpoint {quoted(endpoint)}"
            twin = self._prefix_twin(endpoint)
            if twin is not None:
                message += f"; the priced endpoint is {quoted(twin)}"
            raise UnknownEndpointError(message)
        return self._models[owner]

    def _prefix_twin(self, endpoint: object) -> str | None:
        # A schema listing may show an id with or without the fal-ai/ prefix of the one priced.
        if not isinstance(endpoint, str):
            return None
        bare = endpoint.removeprefix(_FAL_PREFIX)
        twin = bare if bare != endpoint else _FAL_PREFIX + endpoint
        return twin if twin in self._owners else None

    def facts(self) -> tuple[Fact, ...]:
        return tuple(fact for model in self._models.values() for fact in model.facts.values())

    def stale_facts(self, today: date) -> tuple[Fact, ...]:
        return tuple(fact for fact in self.facts() if fact.is_stale(today))


# A command takes this instead of the data, so a missing file fails after the options are read.
ModelsFactory = Callable[[], Models]
