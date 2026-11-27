"""The datasets dvr-testmedia can write, looked up by name."""

from __future__ import annotations

import logging
from collections.abc import Sequence

from dvrkit.report import clipped
from dvrkit.testmedia_ai_batch import AiBatch
from dvrkit.testmedia_dataset import DatasetRecipe
from dvrkit.testmedia_footage import Footage
from dvrkit.testmedia_kinds import ClipError
from dvrkit.validate import require_text

LOG = logging.getLogger(__name__)

DATASETS: tuple[DatasetRecipe, ...] = (AiBatch(), Footage())


class UnknownDatasetError(ClipError):
    """The name is no dataset; the message lists the ones that exist."""

    def __init__(self, name: str, known: Sequence[str]) -> None:
        super().__init__(
            f"unknown dataset {clipped(repr(name))}; the datasets are: {', '.join(known)}"
        )
        self.name = name


def dataset_names() -> tuple[str, ...]:
    return tuple(recipe.name for recipe in DATASETS)


def dataset_named(name: str) -> DatasetRecipe:
    """The dataset of that name; an unknown one is refused with the list of the known ones."""
    require_text(name, "dataset")
    for recipe in DATASETS:
        if recipe.name == name:
            return recipe
    LOG.warning("no dataset named %s", clipped(repr(name)))
    raise UnknownDatasetError(name, dataset_names())
