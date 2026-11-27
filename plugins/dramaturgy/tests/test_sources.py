"""The data sources of the program: the shipped files, read when a command asks for them."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from dramakit.catalog import Catalog
from dramakit.errors import DataFileError
from dramakit.families import Families
from dramakit.names import NameSet
from dramakit.profiles import Profiles
from dramakit.rates import RatePack
from dramakit.rules import RuleRegistry
from dramakit.sources import Sources, shipped_sources

MakeSources = Callable[..., Sources]


class TestShippedSources:
    def test_they_read_the_registry_and_the_rate_pack_of_the_plugin(self) -> None:
        sources = shipped_sources()

        assert isinstance(sources.registry(), RuleRegistry)
        assert isinstance(sources.rates(), RatePack)

    def test_they_read_the_family_table_the_profiles_and_the_names_of_the_plugin(self) -> None:
        sources = shipped_sources()
        rates = sources.rates()

        assert isinstance(sources.families(rates), Families)
        assert isinstance(sources.profiles(rates), Profiles)
        assert isinstance(sources.names(), NameSet)

    def test_a_test_can_serve_its_own_data(
        self, make_sources: MakeSources, small_registry: RuleRegistry
    ) -> None:
        sources = make_sources(rates=shipped_sources().rates)

        assert sources.registry() is small_registry
        assert sources.rates() is not None


class TestCatalog:
    def test_it_holds_the_four_data_files_a_check_reads(
        self,
        make_sources: MakeSources,
        small_pack: RatePack,
        small_families: Families,
        small_profiles: Profiles,
        small_names: NameSet,
    ) -> None:
        catalog = make_sources().catalog()

        assert catalog == Catalog(small_pack, small_families, small_profiles, small_names)

    def test_the_shipped_catalog_loads(self) -> None:
        catalog = shipped_sources().catalog()

        assert catalog.families.names == ("narrative", "social", "ad", "explainer", "music-video")

    def test_the_rates_are_read_once_and_handed_to_the_files_that_link_them(
        self, make_sources: MakeSources, small_pack: RatePack
    ) -> None:
        reads: list[str] = []
        handed: list[RatePack] = []

        def rates() -> RatePack:
            reads.append("rates")
            return small_pack

        def families(pack: RatePack) -> Families:
            handed.append(pack)
            return make_sources().families(pack)

        def profiles(pack: RatePack) -> Profiles:
            handed.append(pack)
            return make_sources().profiles(pack)

        make_sources(rates=rates, families=families, profiles=profiles).catalog()

        assert (reads, handed) == (["rates"], [small_pack, small_pack])

    @pytest.mark.parametrize("name", ["rates", "families", "profiles", "names"])
    def test_a_file_that_does_not_load_ends_the_catalog_with_its_own_error(
        self, make_sources: MakeSources, name: str
    ) -> None:
        def broken(*rates: object) -> Families:
            raise DataFileError(f"the {name} file is broken")

        with pytest.raises(DataFileError, match=f"the {name} file is broken"):
            make_sources(**{name: broken}).catalog()
