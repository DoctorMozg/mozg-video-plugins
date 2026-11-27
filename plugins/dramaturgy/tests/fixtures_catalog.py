"""Fixtures for the catalog of data that the checks read."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from dramakit.catalog import Catalog
from dramakit.families import Families
from dramakit.names import NameSet
from dramakit.profiles import Profiles
from dramakit.rates import RatePack


@pytest.fixture(scope="session")
def shipped_catalog(
    shipped_pack: RatePack,
    shipped_families: Families,
    shipped_profiles: Profiles,
    shipped_names: NameSet,
) -> Catalog:
    return Catalog(
        rates=shipped_pack,
        families=shipped_families,
        profiles=shipped_profiles,
        names=shipped_names,
    )


@pytest.fixture
def make_catalog(shipped_catalog: Catalog) -> Callable[..., Catalog]:
    """The shipped data with some of it swapped, such as `make_catalog(families=my_families)`."""

    def make(
        *,
        rates: RatePack | None = None,
        families: Families | None = None,
        profiles: Profiles | None = None,
        names: NameSet | None = None,
    ) -> Catalog:
        return Catalog(
            rates=rates or shipped_catalog.rates,
            families=families or shipped_catalog.families,
            profiles=profiles or shipped_catalog.profiles,
            names=names or shipped_catalog.names,
        )

    return make
