"""The helpers that change one number of the shipped data for a test."""

from __future__ import annotations

import pytest
from catalog_edits import (
    SEEDANCE,
    with_generator,
    with_params,
    with_rate,
    with_template,
    with_tempo,
    with_voice,
    without_rate,
)
from dramakit.band import Band
from dramakit.catalog import Catalog
from dramakit.family_terms import Placement

TEMPO = "tempo.eleven_v3"


def catalyst_of(catalog: Catalog, template_id: str) -> Placement | None:
    [template] = [each for each in catalog.families.templates if each.id == template_id]
    return template.catalyst


class TestWithParams:
    def test_the_number_of_the_family_changes(self, shipped_catalog: Catalog) -> None:
        changed = with_params(shipped_catalog, "social", same_size_run=7)

        assert changed.families.params_of("social").same_size_run == 7

    def test_the_other_families_and_the_other_data_stay_as_shipped(
        self, shipped_catalog: Catalog
    ) -> None:
        changed = with_params(shipped_catalog, "social", same_size_run=7)

        others = [name for name in shipped_catalog.families.names if name != "social"]
        assert [changed.families.params_of(name) for name in others] == [
            shipped_catalog.families.params_of(name) for name in others
        ]
        assert (changed.rates, changed.profiles, changed.names) == (
            shipped_catalog.rates,
            shipped_catalog.profiles,
            shipped_catalog.names,
        )

    def test_the_shipped_catalog_itself_is_not_touched(self, shipped_catalog: Catalog) -> None:
        before = shipped_catalog.families.params_of("social").same_size_run

        with_params(shipped_catalog, "social", same_size_run=before + 5)

        assert shipped_catalog.families.params_of("social").same_size_run == before

    def test_a_number_the_family_cannot_have_is_refused_as_the_data_would_be(
        self, shipped_catalog: Catalog
    ) -> None:
        with pytest.raises(ValueError, match="the same-size run"):
            with_params(shipped_catalog, "social", same_size_run=0)

    def test_a_field_the_family_does_not_have_is_refused(self, shipped_catalog: Catalog) -> None:
        with pytest.raises(TypeError, match="no_such_number"):
            with_params(shipped_catalog, "social", no_such_number=1)

    def test_a_family_the_plugin_does_not_ship_is_refused(self, shipped_catalog: Catalog) -> None:
        with pytest.raises(ValueError, match="documentary"):
            with_params(shipped_catalog, "documentary", same_size_run=2)


class TestWithGenerator:
    def test_the_limit_of_the_seedance_generator_changes(self, shipped_catalog: Catalog) -> None:
        changed = with_generator(shipped_catalog, clip_window=Band(4, 20))

        assert changed.profiles.generator(SEEDANCE, 1).clip_window == Band(4, 20)

    def test_the_other_generator_profiles_stay_as_shipped(self, shipped_catalog: Catalog) -> None:
        changed = with_generator(shipped_catalog, clip_window=Band(4, 20))

        assert changed.profiles.generator("h3-max", 1) == shipped_catalog.profiles.generator(
            "h3-max", 1
        )

    def test_another_generator_can_be_named(self, shipped_catalog: Catalog) -> None:
        changed = with_generator(shipped_catalog, "h3-max", continuation_tail_s=2)

        assert changed.profiles.generator("h3-max", 1).continuation_tail_s == 2
        assert changed.profiles.generator(SEEDANCE, 1) == shipped_catalog.profiles.generator(
            SEEDANCE, 1
        )

    def test_a_generator_the_data_does_not_have_is_refused(self, shipped_catalog: Catalog) -> None:
        with pytest.raises(ValueError, match="no generator profile veo"):
            with_generator(shipped_catalog, "veo", clip_window=Band(4, 20))

    def test_the_other_limits_and_the_other_data_stay_as_shipped(
        self, shipped_catalog: Catalog
    ) -> None:
        changed = with_generator(shipped_catalog, clip_window=Band(4, 20))

        assert changed.profiles.generator(SEEDANCE, 1).lipsync_cap_s == (
            shipped_catalog.profiles.generator(SEEDANCE, 1).lipsync_cap_s
        )
        assert changed.profiles.voices == shipped_catalog.profiles.voices
        assert (changed.rates, changed.families, changed.names) == (
            shipped_catalog.rates,
            shipped_catalog.families,
            shipped_catalog.names,
        )

    def test_a_field_the_profile_does_not_have_is_refused(self, shipped_catalog: Catalog) -> None:
        with pytest.raises(TypeError, match="no_such_limit"):
            with_generator(shipped_catalog, no_such_limit=1)

    def test_a_window_that_leaves_out_the_internal_cut_is_refused_as_the_data_would_be(
        self, shipped_catalog: Catalog
    ) -> None:
        with pytest.raises(ValueError, match=r"internal_cut_min_s of seedance-2\.5"):
            with_generator(shipped_catalog, clip_window=Band(4, 10))

    def test_the_internal_cut_can_be_dropped_with_the_window_that_leaves_it_out(
        self, shipped_catalog: Catalog
    ) -> None:
        changed = with_generator(shipped_catalog, clip_window=Band(4, 10), internal_cut_min_s=None)

        assert changed.profiles.generator(SEEDANCE, 1).clip_window == Band(4, 10)


class TestWithVoice:
    def test_the_limit_of_the_first_voice_changes(self, shipped_catalog: Catalog) -> None:
        changed = with_voice(shipped_catalog, tags_per_segment=Band(0, 1))

        assert changed.profiles.voices[0].tags_per_segment == Band(0, 1)

    def test_the_generators_and_the_other_data_stay_as_shipped(
        self, shipped_catalog: Catalog
    ) -> None:
        changed = with_voice(shipped_catalog, tags_per_segment=Band(0, 1))

        assert changed.profiles.generators == shipped_catalog.profiles.generators
        assert (changed.rates, changed.families, changed.names) == (
            shipped_catalog.rates,
            shipped_catalog.families,
            shipped_catalog.names,
        )

    def test_a_field_the_profile_does_not_have_is_refused(self, shipped_catalog: Catalog) -> None:
        with pytest.raises(TypeError, match="no_such_limit"):
            with_voice(shipped_catalog, no_such_limit=1)


class TestWithTemplate:
    def test_the_field_of_the_named_template_changes(self, shipped_catalog: Catalog) -> None:
        placement = Placement("turn", Band(0.5, 0.6))

        changed = with_template(shipped_catalog, "one-act@1", catalyst=placement)

        assert catalyst_of(changed, "one-act") == placement

    def test_the_other_templates_and_the_other_data_stay_as_shipped(
        self, shipped_catalog: Catalog
    ) -> None:
        changed = with_template(shipped_catalog, "one-act@1", catalyst=None)

        others = [each for each in shipped_catalog.families.templates if each.id != "one-act"]
        assert [each for each in changed.families.templates if each.id != "one-act"] == others
        assert (changed.rates, changed.profiles, changed.names) == (
            shipped_catalog.rates,
            shipped_catalog.profiles,
            shipped_catalog.names,
        )

    @pytest.mark.parametrize("ref", ["no-such@1", "one-act@9"])
    def test_a_template_the_data_does_not_have_is_refused(
        self, shipped_catalog: Catalog, ref: str
    ) -> None:
        with pytest.raises(ValueError, match=f"the data has no template {ref}"):
            with_template(shipped_catalog, ref, catalyst=None)

    @pytest.mark.parametrize("ref", ["one-act", "one-act@", "one-act@latest", "one-act@-1"])
    def test_a_name_without_a_whole_revision_is_refused(
        self, shipped_catalog: Catalog, ref: str
    ) -> None:
        with pytest.raises(ValueError, match="a template is named as one-act@1"):
            with_template(shipped_catalog, ref, catalyst=None)


class TestWithRate:
    def test_the_numbers_of_the_rate_change(self, shipped_catalog: Catalog) -> None:
        changed = with_rate(shipped_catalog, TEMPO, value=3.0)

        assert changed.rates.get(TEMPO).value == 3.0

    def test_the_other_rates_and_the_other_data_stay_as_shipped(
        self, shipped_catalog: Catalog
    ) -> None:
        changed = with_rate(shipped_catalog, TEMPO, value=3.0)

        others = [rate for rate in shipped_catalog.rates.rates if rate.id != TEMPO]
        assert [changed.rates.get(rate.id) for rate in others] == others
        assert (changed.families, changed.profiles, changed.names) == (
            shipped_catalog.families,
            shipped_catalog.profiles,
            shipped_catalog.names,
        )

    def test_a_profile_keeps_the_rate_it_holds(self, shipped_catalog: Catalog) -> None:
        held = shipped_catalog.profiles.voices[0].tempo

        changed = with_rate(shipped_catalog, held.id, value=3.0)

        assert changed.rates.get(held.id).value == 3.0
        assert changed.profiles.voices[0].tempo == held

    def test_a_value_outside_the_band_is_refused_as_the_data_would_be(
        self, shipped_catalog: Catalog
    ) -> None:
        with pytest.raises(ValueError, match="outside its band"):
            with_rate(shipped_catalog, TEMPO, value=9.0)

    def test_a_rate_the_pack_does_not_have_is_refused(self, shipped_catalog: Catalog) -> None:
        with pytest.raises(ValueError, match=r"there is no rate 'tempo\.no_such'"):
            with_rate(shipped_catalog, "tempo.no_such", value=1.0)

    def test_a_number_the_rate_does_not_have_is_refused(self, shipped_catalog: Catalog) -> None:
        with pytest.raises(TypeError, match="no_such_number"):
            with_rate(shipped_catalog, TEMPO, no_such_number=1)


class TestWithoutRate:
    def test_the_rate_is_gone_and_the_others_stay_in_their_order(
        self, shipped_catalog: Catalog
    ) -> None:
        changed = without_rate(shipped_catalog, TEMPO)

        assert [rate.id for rate in changed.rates.rates] == [
            rate.id for rate in shipped_catalog.rates.rates if rate.id != TEMPO
        ]

    def test_the_other_data_stays_as_shipped(self, shipped_catalog: Catalog) -> None:
        changed = without_rate(shipped_catalog, TEMPO)

        assert (changed.families, changed.profiles, changed.names) == (
            shipped_catalog.families,
            shipped_catalog.profiles,
            shipped_catalog.names,
        )

    def test_a_rate_the_pack_does_not_have_is_refused(self, shipped_catalog: Catalog) -> None:
        with pytest.raises(ValueError, match=r"there is no rate 'tempo\.no_such'"):
            without_rate(shipped_catalog, "tempo.no_such")


class TestWithTempo:
    def test_the_first_voice_speaks_that_tempo(self, shipped_catalog: Catalog) -> None:
        changed = with_tempo(shipped_catalog, 2.0)

        assert changed.profiles.voices[0].tempo.number == 2.0

    def test_a_tempo_inside_the_band_leaves_the_band_as_shipped(
        self, shipped_catalog: Catalog
    ) -> None:
        changed = with_tempo(shipped_catalog, 2.0)

        assert (
            changed.profiles.voices[0].tempo.band == shipped_catalog.profiles.voices[0].tempo.band
        )

    def test_a_tempo_below_the_band_lowers_the_low_end_to_hold_it(
        self, shipped_catalog: Catalog
    ) -> None:
        _, high = shipped_catalog.profiles.voices[0].tempo.band

        changed = with_tempo(shipped_catalog, 0.5)

        assert changed.profiles.voices[0].tempo.band == (0.5, high)

    def test_a_tempo_above_the_band_raises_the_high_end_to_hold_it(
        self, shipped_catalog: Catalog
    ) -> None:
        low, _ = shipped_catalog.profiles.voices[0].tempo.band

        changed = with_tempo(shipped_catalog, 9.0)

        assert changed.profiles.voices[0].tempo.band == (low, 9.0)

    def test_another_change_to_the_voice_goes_with_the_tempo(
        self, shipped_catalog: Catalog
    ) -> None:
        changed = with_tempo(shipped_catalog, 2.0, speed=None)

        voice = changed.profiles.voices[0]
        assert (voice.tempo.number, voice.speed) == (2.0, None)

    def test_the_generators_and_the_other_data_stay_as_shipped(
        self, shipped_catalog: Catalog
    ) -> None:
        changed = with_tempo(shipped_catalog, 2.0)

        assert changed.profiles.generators == shipped_catalog.profiles.generators
        assert (changed.rates, changed.families, changed.names) == (
            shipped_catalog.rates,
            shipped_catalog.families,
            shipped_catalog.names,
        )

    @pytest.mark.parametrize("tempo", [0, -1.0])
    def test_a_tempo_that_is_not_positive_is_refused_as_the_data_would_be(
        self, shipped_catalog: Catalog, tempo: float
    ) -> None:
        with pytest.raises(ValueError, match="positive"):
            with_tempo(shipped_catalog, tempo)
