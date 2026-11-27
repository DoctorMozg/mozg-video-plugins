"""The input check: whether the input of a request fits the pinned schema of its endpoint."""

from __future__ import annotations

import difflib
import logging
from collections.abc import Mapping
from dataclasses import dataclass

from falkit.inputs_limits import limit_problems
from falkit.inputs_refs import is_reference, reference_problem, takes_url
from falkit.inputs_values import json_equal, shown, type_matches, type_words, values_text
from falkit.schemas_input import InputSchema, Node, as_list, branches, leaves, type_names
from falkit.text import QUOTE_LIMIT, clipped, quoted

LOG = logging.getLogger(__name__)

# Where every path starts: the same word the plan layer uses for the input of a request.
ROOT = "input"


@dataclass(frozen=True)
class InputProblem:
    """One thing wrong with an input: where it is, and the rule broken with the value found."""

    path: str
    message: str

    def __str__(self) -> str:
        return f"{self.path} {self.message}"


def _wrong_type(shape: Node, value: object) -> str | None:
    declared = type_names(shape)
    if declared and not any(type_matches(value, name) for name in declared):
        return f"must be {type_words(declared)}, got {shown(value)}"
    return None


def _not_allowed(shape: Node, value: object) -> list[str]:
    found: list[str] = []
    listed = as_list(shape.get("enum"))
    if listed and not any(json_equal(value, item) for item in listed):
        found.append(_must_be(listed, value))
    if "const" in shape and not json_equal(value, shape["const"]):
        found.append(_must_be([shape["const"]], value))
    return found


def _must_be(allowed: list[object], value: object) -> str:
    wanted = shown(allowed[0]) if len(allowed) == 1 else f"one of {values_text(allowed)}"
    return f"must be {wanted}, got {shown(value)}"


def _accepts_kind(shape: Node, value: object) -> bool:
    """Whether some shape inside this one takes a value of this JSON type."""
    for leaf in leaves(shape):
        declared = type_names(leaf)
        if not declared or any(type_matches(value, name) for name in declared):
            return True
    return False


def _kind_problem(options: list[Node], value: object) -> str:
    declared = [name for option in options for leaf in leaves(option) for name in type_names(leaf)]
    return f"must be {type_words(declared)}, got {shown(value)}"


class _Walk:
    """One pass over a payload; it carries the endpoint only to name it in a message."""

    def __init__(self, endpoint: str) -> None:
        self._endpoint = endpoint

    def check(self, shape: Node, value: object, path: str, owner: str | None) -> list[InputProblem]:
        """The problems of one value against one shape; `owner` is the field that holds it."""
        if is_reference(value) and not takes_url(owner):
            return [InputProblem(path, reference_problem(value))]
        wrong = _wrong_type(shape, value)
        if wrong is not None:
            return [InputProblem(path, wrong)]
        texts = [*_not_allowed(shape, value), *limit_problems(shape, value)]
        found = [InputProblem(path, text) for text in texts]
        found += self._inside(shape, value, path, owner)
        options = branches(shape)
        if options:
            found += self._choice(options, value, path, owner)
        return found

    def _inside(
        self, shape: Node, value: object, path: str, owner: str | None
    ) -> list[InputProblem]:
        if isinstance(value, Mapping):
            return self._members(shape, value, path)
        items = shape.get("items")
        if isinstance(value, list | tuple) and isinstance(items, Mapping):
            return [
                problem
                for index, item in enumerate(value)
                for problem in self.check(items, item, f"{path}[{index}]", owner)
            ]
        return []

    def _members(self, shape: Node, value: Mapping[str, object], path: str) -> list[InputProblem]:
        found = [
            InputProblem(f"{path}/{name}", "is required, but missing")
            for name in as_list(shape.get("required"))
            if isinstance(name, str) and name not in value
        ]
        properties = shape.get("properties")
        if not isinstance(properties, Mapping):
            return found
        extra = shape.get("additionalProperties")
        open_ended = extra is True or isinstance(extra, Mapping)
        for key, member in value.items():
            at = f"{path}/{clipped(str(key), QUOTE_LIMIT)}"
            declared = properties.get(key)
            if isinstance(declared, Mapping):
                found += self.check(declared, member, at, str(key))
            elif key not in properties and not open_ended:
                found.append(InputProblem(at, self._unknown(path, str(key), properties)))
        return found

    def _unknown(self, path: str, key: str, properties: Mapping[str, object]) -> str:
        where = self._endpoint if path == ROOT else path
        close = difflib.get_close_matches(key, list(properties), n=1)
        hint = f"; did you mean {quoted(close[0])}?" if close else ""
        return f"is not a field of {where}{hint}"

    def _choice(
        self, options: list[Node], value: object, path: str, owner: str | None
    ) -> list[InputProblem]:
        trials = [self.check(option, value, path, owner) for option in options]
        # A shape that takes the value has no complaints and wins; else the shapes that could
        # take its kind explain, and the one with the fewest complaints speaks.
        fitting = [
            trial
            for option, trial in zip(options, trials, strict=True)
            if _accepts_kind(option, value)
        ]
        if not fitting:
            return [InputProblem(path, _kind_problem(options, value))]
        return min(fitting, key=len)


def _unpaired(schema: InputSchema, payload: Mapping[str, object]) -> list[InputProblem]:
    """Fields set without the field the schema says they are only taken with; fal answers 422."""
    found: list[InputProblem] = []
    for name, value in payload.items():
        known = value is not None and name in schema.properties
        partner = schema.needs(name) if known else None
        if partner is not None and payload.get(partner) is None:
            found.append(
                InputProblem(
                    f"{ROOT}/{name}",
                    f"is only taken with {partner}, which is not set; "
                    f"set {partner} or leave {name} out",
                )
            )
    return found


def check_input(schema: InputSchema, payload: Mapping[str, object]) -> tuple[InputProblem, ...]:
    """Every way the payload breaks the pinned schema of its endpoint, in the order found."""
    if not isinstance(schema, InputSchema):
        raise ValueError(f"schema must be an InputSchema, got {quoted(schema)}")
    if not isinstance(payload, Mapping):
        raise ValueError(f"payload must be a JSON object, got {quoted(payload)}")
    problems = (
        *_Walk(schema.endpoint).check(schema.schema, payload, ROOT, None),
        *_unpaired(schema, payload),
    )
    if problems:
        LOG.info(
            "the input for %s has %d problem(s), the first: %s",
            schema.endpoint,
            len(problems),
            problems[0],
        )
    else:
        LOG.debug("the input for %s fits its pinned schema", schema.endpoint)
    return problems
