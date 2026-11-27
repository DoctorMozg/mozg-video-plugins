"""Fixtures for the lists of names that models choose again and again."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from document_edits import Json
from dramakit.evidence import Evidence
from dramakit.facts import Fact
from dramakit.names import NameList, NameSet
from dramakit.names_loader import load_names, parse_names


@pytest.fixture
def make_name_list(make_evidence: Callable[..., Evidence]) -> Callable[..., NameList]:
    """A valid list of names called story_prompts; one name of each kind, one source."""

    def make(**changes: object) -> NameList:
        fields: dict[str, object] = {
            "id": "story_prompts",
            "fact": Fact("Names found in many stories.", (make_evidence(),)),
            "given": ("Elias", "Mara"),
            "family": ("Voss",),
            "full": ("Elara Voss",),
        }
        return NameList(**{**fields, **changes})  # type: ignore[arg-type]

    return make


@pytest.fixture
def make_name_set(make_name_list: Callable[..., NameList]) -> Callable[..., NameSet]:
    """A valid name set llm_defaults.en holding one list."""

    def make(**changes: object) -> NameSet:
        fields: dict[str, object] = {
            "name": "llm_defaults",
            "language": "en",
            "what": "Names that models choose again and again.",
            "lists": (make_name_list(),),
        }
        return NameSet(**{**fields, **changes})  # type: ignore[arg-type]

    return make


@pytest.fixture
def names_json() -> Callable[[], Json]:
    """Decoded JSON of a small valid names file with two lists; a test edits its copy."""

    def evidence() -> list[Json]:
        return [
            {
                "kind": "community",
                "source": "https://example.org/names",
                "population": "one essay",
                "n": None,
                "verified_on": "2026-10-19",
            }
        ]

    def make() -> Json:
        return {
            "name": "llm_defaults",
            "language": "en",
            "what": "Names that models choose again and again.",
            "lists": [
                {
                    "id": "story_prompts",
                    "what": "Names found in many stories.",
                    "given": ["Elias", "Mara"],
                    "family": ["Voss"],
                    "full": ["Elara Voss"],
                    "evidence": evidence(),
                },
                {
                    "id": "app_runs",
                    "what": "Names that an app kept returning.",
                    "given": ["Lyra"],
                    "evidence": evidence(),
                },
            ],
        }

    return make


@pytest.fixture
def small_names(names_json: Callable[[], Json]) -> NameSet:
    return parse_names(names_json(), "names.json")


@pytest.fixture(scope="session")
def shipped_names() -> NameSet:
    return load_names()
