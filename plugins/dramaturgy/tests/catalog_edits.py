"""Changes to the shipped data for a test that needs one number to be different."""

from __future__ import annotations

from dataclasses import replace

from dramakit.catalog import Catalog
from dramakit.rates import RatePack


def with_params(catalog: Catalog, family: str, **changes: object) -> Catalog:
    """The catalog with some numbers of one family changed, such as `same_size_run=2`."""
    families = catalog.families
    changed = replace(families.params_of(family), **changes)  # type: ignore[arg-type]
    return replace(catalog, families=replace(families, params={**families.params, family: changed}))


def with_template(catalog: Catalog, ref: str, **changes: object) -> Catalog:
    """The catalog with some fields of one structure template changed, named as `one-act@1`."""
    families = catalog.families
    name, at, revision = ref.partition("@")
    if not at or not revision.isdigit():
        raise ValueError(f"a template is named as one-act@1, got {ref!r}")
    chosen = families.template(name, int(revision))
    if chosen is None:
        raise ValueError(f"the data has no template {ref}")
    changed = tuple(
        replace(each, **changes) if each is chosen else each  # type: ignore[arg-type]
        for each in families.templates
    )
    return replace(catalog, families=replace(families, templates=changed))


def with_still_movements(catalog: Catalog, *words: str) -> Catalog:
    """The catalog whose camera counts only these movements as still, such as `static`."""
    families = catalog.families
    camera = replace(families.camera, still_movements=frozenset(words))
    return replace(catalog, families=replace(families, camera=camera))


# Most tests are written against this profile; a second one ships and sorts before it.
SEEDANCE = "seedance-2.5"


def with_generator(catalog: Catalog, name: str = SEEDANCE, /, **changes: object) -> Catalog:
    """The catalog with some limits of the generator profile called `name` changed."""
    profiles = catalog.profiles
    chosen = next((each for each in profiles.generators if each.name == name), None)
    if chosen is None:
        raise ValueError(f"the data has no generator profile {name}")
    changed = tuple(
        replace(each, **changes) if each is chosen else each  # type: ignore[arg-type]
        for each in profiles.generators
    )
    return replace(catalog, profiles=replace(profiles, generators=changed))


def with_voice(catalog: Catalog, **changes: object) -> Catalog:
    """The catalog with some limits of its first voice profile changed."""
    profiles = catalog.profiles
    first, *rest = profiles.voices
    changed = replace(first, **changes)  # type: ignore[arg-type]
    return replace(catalog, profiles=replace(profiles, voices=(changed, *rest)))


def with_tempo(catalog: Catalog, tempo: float, **changes: object) -> Catalog:
    """The first voice speaking `tempo` words per second, with any other change to the voice.
    The band of the rate widens to hold the tempo, because a value outside its band is refused.
    """
    rate = catalog.profiles.voices[0].tempo
    low, high = rate.band
    spoken = replace(rate, value=tempo, low=min(low, tempo), high=max(high, tempo))
    return with_voice(catalog, tempo=spoken, **changes)


def with_rate(catalog: Catalog, rate_id: str, **changes: object) -> Catalog:
    """The rate pack with some numbers of one rate changed, such as `low=100` or `value=10`.
    A profile holds its own rate, so this leaves the tempo of a voice to `with_tempo`.
    """
    pack = catalog.rates
    _require_rate(pack, rate_id)
    changed = tuple(
        replace(rate, **changes) if rate.id == rate_id else rate  # type: ignore[arg-type]
        for rate in pack.rates
    )
    return replace(catalog, rates=replace(pack, rates=changed))


def without_rate(catalog: Catalog, rate_id: str) -> Catalog:
    """The catalog with one rate taken out."""
    pack = catalog.rates
    _require_rate(pack, rate_id)
    kept = tuple(rate for rate in pack.rates if rate.id != rate_id)
    return replace(catalog, rates=replace(pack, rates=kept))


def _require_rate(pack: RatePack, rate_id: str) -> None:
    """A misspelt id would change nothing, and the test would pass without testing anything."""
    pack.get(rate_id)
