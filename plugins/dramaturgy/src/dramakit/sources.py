"""Where the commands read the data files from; a test hands them small ones instead."""

from __future__ import annotations

from dataclasses import dataclass

from dramakit.catalog import Catalog
from dramakit.families_loader import FamiliesSource, load_families
from dramakit.gates import GatePlan
from dramakit.gates_loader import GatesSource, load_gates
from dramakit.names_loader import NamesSource, load_names
from dramakit.profiles_loader import ProfilesSource, load_profiles
from dramakit.rates_loader import RatePackSource, load_rates
from dramakit.review_loader import ReviewSource, load_review
from dramakit.rules_loader import RegistrySource, load_registry


@dataclass(frozen=True)
class Sources:
    registry: RegistrySource
    rates: RatePackSource
    families: FamiliesSource
    profiles: ProfilesSource
    names: NamesSource
    review: ReviewSource = load_review
    gates: GatesSource = load_gates

    def catalog(self) -> Catalog:
        """Loads the rates first, since the family table and the profiles link some of them."""
        rates = self.rates()
        return Catalog(
            rates=rates,
            families=self.families(rates),
            profiles=self.profiles(rates),
            names=self.names(),
        )

    def gate_plan(self) -> GatePlan:
        """The gate table, whose rows are the runtime classes the review data holds."""
        return self.gates(self.review())


def shipped_sources() -> Sources:
    return Sources(
        registry=load_registry,
        rates=load_rates,
        families=load_families,
        profiles=load_profiles,
        names=load_names,
        review=load_review,
        gates=load_gates,
    )
