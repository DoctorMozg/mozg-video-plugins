"""The registry of datasets: what exists, how one is found and how a wrong name is refused."""

from __future__ import annotations

import logging
import re

import pytest
from dvrkit.errors import ResolveError
from dvrkit.testmedia_ai_batch import AiBatch
from dvrkit.testmedia_dataset import DatasetRecipe
from dvrkit.testmedia_footage import Footage
from dvrkit.testmedia_kinds import ClipError
from dvrkit.testmedia_registry import DATASETS, UnknownDatasetError, dataset_named, dataset_names

LOGGER = "dvrkit.testmedia_registry"
NAMES = ("ai-batch", "footage")


class TestTheDatasets:
    def test_there_are_two_in_the_order_the_list_shows_them(self) -> None:
        assert dataset_names() == NAMES
        assert tuple(recipe.name for recipe in DATASETS) == NAMES

    @pytest.mark.parametrize("name", NAMES)
    def test_each_is_a_dataset_recipe(self, name: str) -> None:
        assert isinstance(dataset_named(name), DatasetRecipe)

    @pytest.mark.parametrize("name", NAMES)
    def test_a_name_is_what_the_command_line_can_type_without_quoting(self, name: str) -> None:
        assert re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name)

    @pytest.mark.parametrize("name", NAMES)
    def test_each_has_a_summary_a_person_can_read(self, name: str) -> None:
        assert dataset_named(name).summary.endswith(".")


class TestFindingOne:
    def test_the_ai_batch_is_found_by_its_name(self) -> None:
        assert isinstance(dataset_named("ai-batch"), AiBatch)

    def test_the_footage_is_found_by_its_name(self) -> None:
        assert isinstance(dataset_named("footage"), Footage)

    def test_an_unknown_name_is_refused_with_the_list_of_the_known_ones(self) -> None:
        with pytest.raises(UnknownDatasetError) as caught:
            dataset_named("batch")

        assert str(caught.value) == "unknown dataset 'batch'; the datasets are: ai-batch, footage"
        assert caught.value.name == "batch"

    def test_the_refusal_is_a_clip_error_and_so_a_resolve_error(self) -> None:
        with pytest.raises(ClipError) as caught:
            dataset_named("batch")

        assert isinstance(caught.value, ResolveError)

    @pytest.mark.parametrize(
        "name", ["AI-BATCH", "ai_batch", "ai-batch ", "../ai-batch", "ai-batch/", "ai", "foot"]
    )
    def test_a_name_that_only_looks_like_one_is_unknown(self, name: str) -> None:
        with pytest.raises(UnknownDatasetError):
            dataset_named(name)

    def test_a_name_with_a_line_break_is_shown_on_one_line(self) -> None:
        with pytest.raises(UnknownDatasetError) as caught:
            dataset_named("x\ny")

        assert "'x\\ny'" in str(caught.value)
        assert "\n" not in str(caught.value)

    def test_a_very_long_name_is_cut(self) -> None:
        with pytest.raises(UnknownDatasetError) as caught:
            dataset_named("d" * 5000)

        assert len(str(caught.value)) < 400

    @pytest.mark.parametrize("name", ["", "   ", None, 3])
    def test_a_name_that_is_no_text_is_refused(self, name: object) -> None:
        with pytest.raises(ValueError, match="dataset must be a non-empty text"):
            dataset_named(name)  # type: ignore[arg-type]

    def test_an_unknown_name_is_logged_as_a_warning(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.WARNING, logger=LOGGER)

        with pytest.raises(UnknownDatasetError):
            dataset_named("nope")

        assert [record.getMessage() for record in caplog.records] == ["no dataset named 'nope'"]

    def test_a_very_long_name_is_cut_in_the_log_too(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.WARNING, logger=LOGGER)

        with pytest.raises(UnknownDatasetError):
            dataset_named("d" * 5000)

        assert len(caplog.records[0].getMessage()) < 400
