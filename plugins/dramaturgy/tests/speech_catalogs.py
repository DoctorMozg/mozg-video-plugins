"""The shipped data with one speech number changed, for tests that need a different limit."""

from __future__ import annotations

from dataclasses import replace

from catalog_edits import SEEDANCE, with_generator, with_params
from catalog_edits import with_rate as with_rate  # test_speech_captions.py still reads it here
from dramakit.band import Band
from dramakit.catalog import Catalog
from dramakit.family_terms import SpeakerLimit, SpeakerLimits
from dramakit.package_terms import TextMode


def with_lipsync_band(catalog: Catalog, low: float, high: float) -> Catalog:
    """The Seedance profile syncing `low` to `high` words per 15 s."""
    rate = catalog.profiles.generator(SEEDANCE, 1).lipsync_words
    return with_generator(catalog, lipsync_words=replace(rate, low=low, high=high))


def with_speech_band(
    catalog: Catalog, family: str, mode: TextMode, low: float, high: float
) -> Catalog:
    """The family reading `low` to `high` words a minute as the speech band of one text mode."""
    bands = {**catalog.families.params_of(family).speech_bands, mode: Band(low, high)}
    return with_params(catalog, family, speech_bands=bands)


def with_speaker_limits(catalog: Catalog, family: str, *rows: tuple[float, int]) -> Catalog:
    """The family letting `speakers` characters speak up to `up_to_s` seconds, for each row."""
    limits = SpeakerLimits(tuple(SpeakerLimit(up_to_s, speakers) for up_to_s, speakers in rows))
    return with_params(catalog, family, speaker_limits=limits)
