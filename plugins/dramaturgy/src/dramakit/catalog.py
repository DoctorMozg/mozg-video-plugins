"""The data the plugin ships, loaded together: what a check holds a package against."""

from __future__ import annotations

from dataclasses import dataclass, field

from dramakit.families import Families
from dramakit.names import NameSet
from dramakit.premises import PremiseSet, shipped_premises
from dramakit.producibility_data import ProducibilityTable, shipped_producibility
from dramakit.profiles import Profiles
from dramakit.rates import RatePack


@dataclass(frozen=True)
class Catalog:
    rates: RatePack
    families: Families
    profiles: Profiles
    names: NameSet
    # The classes are the contract's closed list and link no rate, so the shipped file serves all.
    premises: PremiseSet = field(default_factory=shipped_premises)
    # How much a shot may ask of the video models; read by one check and one command.
    producibility: ProducibilityTable = field(default_factory=shipped_producibility)
