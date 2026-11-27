"""How the files of a judge write a value of the package: as written, so a quote of it greps."""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping

_ABSENT = "-"


def objects_of(value: object) -> Iterator[Mapping[str, object]]:
    """The objects of a list, skipping anything else; nothing for what is not a list."""
    if isinstance(value, list):
        yield from (each for each in value if isinstance(each, Mapping))


def field_text(value: object) -> str:
    """A value as a judge reads it: text as written, null as a dash, anything else as JSON."""
    if value is None:
        return _ABSENT
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def leaf_lines(path: str, value: object, indent: str = "") -> Iterator[str]:
    """One line per value that holds no other, under its path, such as `camera.note` or
    `causal_beats[0]`, so a judge finds a field by its path and quotes it without JSON escapes.
    """
    if isinstance(value, Mapping) and value:
        for key, each in value.items():
            yield from leaf_lines(f"{path}.{key}", each, indent)
    elif isinstance(value, list) and value:
        for place, each in enumerate(value):
            yield from leaf_lines(f"{path}[{place}]", each, indent)
    else:
        yield f"{indent}{path}: {field_text(value)}"
