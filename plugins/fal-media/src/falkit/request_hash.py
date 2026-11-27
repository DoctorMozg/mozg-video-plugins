"""The identity of a request input: the same fields in any order give the same hash."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping

from falkit.text import quoted


def canonical_input(value: Mapping[str, object]) -> str:
    """The input as compact JSON with sorted keys; NaN, infinity and non-JSON values are refused."""
    if not isinstance(value, Mapping):
        raise ValueError(f"the input must be an object, got {quoted(value)}")
    try:
        # Escaping every non-ASCII character keeps the text encodable, even with a lone surrogate.
        return json.dumps(dict(value), sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as error:
        raise ValueError(f"the input cannot be written as JSON: {error}") from error


def input_sha256(value: Mapping[str, object]) -> str:
    """The key by which a plan step and a ledger row are matched, and duplicates are found."""
    return hashlib.sha256(canonical_input(value).encode("ascii")).hexdigest()
