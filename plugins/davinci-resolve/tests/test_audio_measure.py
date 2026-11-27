"""Reading renders, adding components up, and judging a render against what was expected."""

from __future__ import annotations

import dataclasses
import logging
import re
from pathlib import Path
from typing import NoReturn

import numpy as np
import pytest
import soundfile
from dvrkit.audio_measure import (
    CHANNELS,
    SILENCE_DB,
    Audio,
    Component,
    mix_down,
    read_wav,
    residual_db,
)

RATE = 48_000
LOGGER = "dvrkit.audio_measure"


def noise(length: int, seed: int = 0) -> Audio:
    return np.random.default_rng(seed).uniform(-0.5, 0.5, size=(length, 2))


def component(label: str, start: int, length: int, seed: int) -> Component:
    return Component(label, start, noise(length, seed))


def write_wav(path: Path, samples: Audio, rate: int = RATE, subtype: str = "PCM_24") -> Path:
    soundfile.write(path, samples, rate, subtype=subtype)
    return path


@pytest.fixture
def original() -> Audio:
    return noise(500)


@pytest.fixture
def wav_path(tmp_path: Path, original: Audio) -> Path:
    return write_wav(tmp_path / "render.wav", original)


class TestReadWav:
    def test_gives_floats_in_full_scale_units(self, wav_path: Path, original: Audio) -> None:
        samples = read_wav(wav_path, RATE)

        assert samples.dtype == np.float64
        assert samples.shape == (500, 2)
        assert np.allclose(samples, original, atol=1e-6)

    @pytest.mark.parametrize(
        ("subtype", "resolution"),
        [
            ("PCM_16", 2**-15),
            ("PCM_24", 2**-23),
            ("PCM_32", 2**-31),
            ("FLOAT", 1e-7),
            ("DOUBLE", 0.0),
        ],
    )
    def test_reads_every_sample_format_to_within_its_resolution(
        self, tmp_path: Path, original: Audio, subtype: str, resolution: float
    ) -> None:
        path = write_wav(tmp_path / "render.wav", original, subtype=subtype)

        assert np.abs(read_wav(path, RATE) - original).max() <= resolution

    @pytest.mark.parametrize("rate", [1, 44_100, 48_000, 96_000])
    def test_reads_a_file_at_the_rate_asked_for(
        self, tmp_path: Path, original: Audio, rate: int
    ) -> None:
        path = write_wav(tmp_path / "render.wav", original, rate=rate)

        assert read_wav(path, rate).shape == original.shape

    @pytest.mark.parametrize(
        ("file_rate", "asked_rate"), [(44_100, 48_000), (48_000, 96_000), (96_000, 44_100)]
    )
    def test_refuses_a_file_of_another_sample_rate(
        self, tmp_path: Path, original: Audio, file_rate: int, asked_rate: int
    ) -> None:
        path = write_wav(tmp_path / "render.wav", original, rate=file_rate)

        with pytest.raises(ValueError, match=rf"{file_rate} Hz.*expected {asked_rate} Hz"):
            read_wav(path, asked_rate)

    @pytest.mark.parametrize("channels", [1, 3, 6])
    def test_refuses_a_file_that_is_not_stereo(self, tmp_path: Path, channels: int) -> None:
        path = write_wav(tmp_path / "render.wav", noise(100).repeat(channels, axis=1)[:, :channels])

        with pytest.raises(ValueError, match=rf"with {channels} channel\(s\); expected 48000 Hz"):
            read_wav(path, RATE)

    def test_stereo_is_the_only_layout_this_tool_judges(self) -> None:
        assert CHANNELS == 2

    @pytest.mark.parametrize(
        "content",
        [b"not a wav at all", b"", b"hello\n" * 50, b"RIFF\x00\x00"],
        ids=["garbage", "empty file", "text", "cut header"],
    )
    def test_names_a_file_that_is_not_sound(self, tmp_path: Path, content: bytes) -> None:
        path = tmp_path / "broken.wav"
        path.write_bytes(content)

        with pytest.raises(ValueError, match=r"broken\.wav cannot be read as sound"):
            read_wav(path, RATE)

    def test_passes_on_the_reason_the_decoder_gave(
        self, wav_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def refuse(*args: object, **kwargs: object) -> NoReturn:
            raise soundfile.SoundFileError("Unsupported encoding")

        monkeypatch.setattr(soundfile, "read", refuse)

        with pytest.raises(ValueError, match=r"render\.wav cannot be read as sound: Unsupported"):
            read_wav(wav_path, RATE)

    def test_names_a_file_that_is_missing(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match=r"missing\.wav cannot be read as sound: it is not"):
            read_wav(tmp_path / "missing.wav", RATE)

    def test_names_a_folder_that_stands_in_for_a_file(self, tmp_path: Path) -> None:
        folder = tmp_path / "render.wav"
        folder.mkdir()

        with pytest.raises(ValueError, match=r"render\.wav cannot be read as sound: it is not an"):
            read_wav(folder, RATE)

    def test_a_file_cut_short_reads_as_the_sound_that_is_left(
        self, tmp_path: Path, original: Audio
    ) -> None:
        # Measured with libsndfile 1.2.2: it reads what is there, so a cut file shows by its length.
        whole = write_wav(tmp_path / "whole.wav", original, subtype="PCM_16").read_bytes()
        cut = tmp_path / "cut.wav"
        cut.write_bytes(whole[: len(whole) // 2])

        samples = read_wav(cut, RATE)

        assert 0 < len(samples) < len(original)
        assert np.allclose(samples, original[: len(samples)], atol=2**-15)

    def test_a_file_without_samples_reads_as_zero_samples(self, tmp_path: Path) -> None:
        path = write_wav(tmp_path / "silent.wav", np.zeros((0, 2)))

        assert read_wav(path, RATE).shape == (0, 2)

    def test_keeps_what_lies_beyond_full_scale_in_a_float_file(self, tmp_path: Path) -> None:
        loud = noise(100) * 4
        path = write_wav(tmp_path / "loud.wav", loud, subtype="FLOAT")

        samples = read_wav(path, RATE)

        assert samples.max() > 1.0
        assert np.allclose(samples, loud, atol=1e-6)

    @pytest.mark.parametrize("bad", [np.nan, np.inf, -np.inf])
    def test_refuses_a_render_with_values_that_are_not_numbers(
        self, tmp_path: Path, original: Audio, bad: float
    ) -> None:
        damaged = original.copy()
        damaged[10, 1] = bad
        path = write_wav(tmp_path / "damaged.wav", damaged, subtype="FLOAT")

        with pytest.raises(ValueError, match=r"damaged.wav holds 1 value\(s\).*first at sample 10"):
            read_wav(path, RATE)

    @pytest.mark.parametrize("rate", [0, -48_000, 48_000.0, "48000", None, True])
    def test_refuses_a_nonsense_sample_rate_and_shows_it(
        self, wav_path: Path, rate: object
    ) -> None:
        message = (
            rf"the sample rate must be a whole number, 1 or more, got {re.escape(repr(rate))}$"
        )

        with pytest.raises(ValueError, match=message):
            read_wav(wav_path, rate)  # type: ignore[arg-type]

    def test_takes_the_sample_rate_as_a_numpy_integer(self, wav_path: Path) -> None:
        assert read_wav(wav_path, np.int64(RATE)).shape == (500, 2)  # type: ignore[arg-type]

    def test_checks_the_sample_rate_before_it_looks_at_the_file(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="sample rate"):
            read_wav(tmp_path / "missing.wav", 0)

    def test_the_sample_rate_has_no_default(self, wav_path: Path) -> None:
        with pytest.raises(TypeError):
            read_wav(wav_path)  # type: ignore[call-arg]

    def test_logs_what_it_read(self, wav_path: Path, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.INFO, logger=LOGGER):
            read_wav(wav_path, RATE)

        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (logging.INFO, f"read {wav_path}: 500 samples at 48000 Hz")
        ]

    def test_logs_a_refusal_as_an_error(
        self, wav_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, logger=LOGGER), pytest.raises(ValueError, match="Hz"):
            read_wav(wav_path, 96_000)

        assert [r.levelno for r in caplog.records] == [logging.ERROR]
        assert "render.wav is 48000 Hz" in caplog.records[0].getMessage()


class TestComponent:
    def test_ends_where_its_samples_end(self) -> None:
        assert component("x", 100, 40, 1).end == 140

    def test_may_start_on_the_first_sample(self) -> None:
        assert component("x", 0, 10, 1).end == 10

    def test_refuses_a_start_before_the_render(self) -> None:
        with pytest.raises(ValueError, match="slam starts before the render, at sample -1"):
            Component("slam", -1, noise(10))

    @pytest.mark.parametrize("start", [1.5, 2.0, "3", None, True])
    def test_refuses_a_start_that_is_not_a_whole_sample(self, start: object) -> None:
        with pytest.raises(ValueError, match="slam must start on a whole sample"):
            Component("slam", start, noise(10))  # type: ignore[arg-type]

    def test_takes_a_start_counted_by_numpy(self) -> None:
        assert Component("x", np.int64(5), noise(10)).end == 15  # type: ignore[arg-type]

    @pytest.mark.parametrize("label", ["", " ", "\t\n", None, 5])
    def test_refuses_a_label_that_names_nothing(self, label: object) -> None:
        message = rf"the component label must be a non-empty text, got {re.escape(repr(label))}$"

        with pytest.raises(ValueError, match=message):
            Component(label, 0, noise(10))  # type: ignore[arg-type]

    def test_a_label_in_any_script_leads_the_message(self) -> None:
        with pytest.raises(ValueError, match="хлопок starts before the render"):
            Component("хлопок", -5, noise(10))

    @pytest.mark.parametrize("columns", [1, 3, 6])
    def test_refuses_samples_that_are_not_stereo(self, columns: int) -> None:
        with pytest.raises(ValueError, match="slam must hold 2 channels"):
            Component("slam", 0, np.zeros((10, columns)))

    def test_refuses_a_flat_array(self) -> None:
        with pytest.raises(ValueError, match="slam must hold 2 channels"):
            Component("slam", 0, noise(10)[:, 0])

    def test_refuses_a_cube_of_samples(self) -> None:
        with pytest.raises(ValueError, match="slam must hold 2 channels"):
            Component("slam", 0, np.zeros((10, 2, 1)))

    @pytest.mark.parametrize("dtype", [np.int16, np.float32])
    def test_refuses_samples_that_are_not_float64_and_names_what_they_are(
        self, dtype: type[np.generic]
    ) -> None:
        message = rf"slam must be a float64 array in full-scale units, got {np.dtype(dtype)}$"

        with pytest.raises(ValueError, match=message):
            Component("slam", 0, np.zeros((10, 2), dtype=dtype))

    def test_refuses_samples_that_are_not_an_array(self) -> None:
        with pytest.raises(ValueError, match=r"slam must be a float64 array.*got list"):
            Component("slam", 0, [[0.0, 0.0]])  # type: ignore[arg-type]

    @pytest.mark.parametrize("bad", [np.nan, np.inf, -np.inf])
    def test_refuses_values_that_are_not_numbers(self, bad: float) -> None:
        samples = noise(10)
        samples[3, 0] = bad

        with pytest.raises(
            ValueError, match=r"slam holds 1 value\(s\) that are not finite.*sample 3"
        ):
            Component("slam", 0, samples)

    def test_counts_every_value_that_is_not_finite_and_finds_the_first_sample(self) -> None:
        samples = noise(50)
        samples[30, 1] = np.inf
        samples[12, 0] = np.nan
        samples[12, 1] = -np.inf
        message = r"slam holds 3 value\(s\) that are not finite, the first at sample 12"

        with pytest.raises(ValueError, match=message):
            Component("slam", 0, samples)

    def test_refuses_a_component_with_nothing_to_add(self) -> None:
        with pytest.raises(ValueError, match="slam has no samples to add"):
            Component("slam", 0, np.zeros((0, 2)))

    def test_is_compared_by_identity_so_arrays_never_raise_in_an_equality(self) -> None:
        samples = noise(10)
        first, twin = Component("x", 0, samples), Component("x", 0, samples)

        assert first == first
        assert (first == twin) is False
        assert len({first, twin}) == 2
        assert twin in [first, twin]

    def test_cannot_be_changed_once_it_has_passed_the_checks(self) -> None:
        with pytest.raises(dataclasses.FrozenInstanceError):
            component("x", 0, 10, 1).start = -4  # type: ignore[misc]


class TestMixDown:
    def test_adds_components_where_they_overlap(self) -> None:
        first, second = component("a", 0, 600, 1), component("b", 400, 600, 2)

        mixed = mix_down(1000, [first, second])

        assert np.array_equal(mixed[:400], first.samples[:400])
        assert np.allclose(mixed[400:600], first.samples[400:] + second.samples[:200])
        assert np.array_equal(mixed[600:], second.samples[200:])

    def test_scales_each_component_by_its_own_factor(self) -> None:
        first, second = component("a", 0, 100, 1), component("b", 100, 100, 2)

        mixed = mix_down(200, [first, second], scales=[0.5, 2.0])

        assert np.allclose(mixed[:100], 0.5 * first.samples)
        assert np.allclose(mixed[100:], 2.0 * second.samples)

    def test_a_zero_scale_silences_a_component_and_a_negative_one_turns_it_over(self) -> None:
        first, second = component("a", 0, 100, 1), component("b", 100, 100, 2)

        mixed = mix_down(200, [first, second], scales=[0.0, -1.0])

        assert not mixed[:100].any()
        assert np.allclose(mixed[100:], -second.samples)

    @pytest.mark.parametrize(
        "scale",
        [2, 2.0, np.int32(2), np.float32(2.0), np.float64(2.0)],
        ids=lambda scale: type(scale).__name__,
    )
    def test_takes_scales_of_any_numeric_kind(self, scale: float) -> None:
        first = component("a", 0, 10, 1)

        mixed = mix_down(10, [first], scales=(scale,))

        assert np.array_equal(mixed, 2.0 * first.samples)

    def test_stays_silent_where_nothing_plays(self) -> None:
        mixed = mix_down(300, [component("a", 100, 50, 1)])

        assert not mixed[:100].any()
        assert not mixed[150:].any()

    def test_components_that_touch_do_not_add_up(self) -> None:
        first, second = component("a", 0, 50, 1), component("b", 50, 50, 2)

        mixed = mix_down(100, [first, second])

        assert np.array_equal(mixed[:50], first.samples)
        assert np.array_equal(mixed[50:], second.samples)

    def test_the_order_of_the_components_makes_no_difference(self) -> None:
        parts = [component("a", 0, 80, 1), component("b", 40, 80, 2), component("c", 60, 40, 3)]

        assert np.allclose(mix_down(120, parts), mix_down(120, parts[::-1]))

    def test_a_component_may_fill_the_whole_render(self) -> None:
        only = component("a", 0, 100, 1)

        assert np.array_equal(mix_down(100, [only]), only.samples)

    def test_takes_a_component_that_ends_on_the_last_sample(self) -> None:
        assert mix_down(100, [component("a", 50, 50, 1)]).shape == (100, 2)

    def test_names_the_component_that_runs_past_the_end(self) -> None:
        with pytest.raises(ValueError, match="riser runs to sample 101, past the 100 samples"):
            mix_down(100, [component("riser", 51, 50, 1)])

    def test_leaves_the_components_untouched_and_gives_a_new_array_each_time(self) -> None:
        first = component("a", 0, 100, 1)
        before = first.samples.copy()

        mixed = mix_down(100, [first], scales=[2.0])
        mixed += 1.0

        assert np.array_equal(first.samples, before)
        assert np.array_equal(mix_down(100, [first]), before)

    def test_refuses_a_count_of_scales_that_does_not_match(self) -> None:
        with pytest.raises(ValueError, match="1 scales for 2 components"):
            mix_down(100, [component("a", 0, 10, 1), component("b", 0, 10, 2)], [1.0])

    def test_refuses_scales_for_no_components(self) -> None:
        with pytest.raises(ValueError, match="2 scales for 0 components"):
            mix_down(100, [], [1.0, 1.0])

    @pytest.mark.parametrize("scale", [np.nan, np.inf, -np.inf, "2", None, True])
    def test_refuses_a_scale_that_is_not_a_finite_number_and_shows_it(self, scale: object) -> None:
        message = rf"a scale must be a finite number, got {re.escape(repr(scale))}$"

        with pytest.raises(ValueError, match=message):
            mix_down(100, [component("a", 0, 10, 1)], [scale])  # type: ignore[list-item]

    def test_without_components_is_silence(self) -> None:
        silence = mix_down(10, [])

        assert silence.shape == (10, 2)
        assert not silence.any()

    def test_a_render_of_no_samples_is_allowed_when_nothing_plays(self) -> None:
        assert mix_down(0, []).shape == (0, 2)

    @pytest.mark.parametrize("length", [-1, 10.0, 2.5, "10", None, True])
    def test_refuses_a_render_length_that_is_not_a_count_of_samples(self, length: object) -> None:
        message = (
            rf"the render length must be a whole number, 0 or more, got {re.escape(repr(length))}$"
        )

        with pytest.raises(ValueError, match=message):
            mix_down(length, [])  # type: ignore[arg-type]

    def test_takes_a_render_length_counted_by_numpy(self) -> None:
        assert mix_down(np.int64(10), []).shape == (10, 2)  # type: ignore[arg-type]


class TestResidual:
    def test_a_match_sits_on_the_floor(self) -> None:
        sound = noise(1000)

        assert residual_db(sound.copy(), sound) == SILENCE_DB

    def test_silence_where_sound_was_expected_is_a_total_miss(self) -> None:
        sound = noise(1000)

        assert residual_db(np.zeros_like(sound), sound) == pytest.approx(0.0)

    @pytest.mark.parametrize(
        ("factor", "expected_db"),
        [(1.000001, -120.0), (1.001, -60.0), (1.5, -6.0206), (0.5, -6.0206), (3.0, 6.0206)],
    )
    def test_follows_the_size_of_the_error(self, factor: float, expected_db: float) -> None:
        sound = noise(1000)

        assert residual_db(sound * factor, sound) == pytest.approx(expected_db, abs=1e-3)

    @pytest.mark.parametrize("gain", [0.01, 1.0, 100.0])
    def test_does_not_depend_on_how_loud_both_sounds_are(self, gain: float) -> None:
        sound = noise(1000)
        wrong = sound + noise(1000, seed=4) * 0.01

        assert residual_db(wrong * gain, sound * gain) == pytest.approx(
            residual_db(wrong, sound), abs=1e-6
        )

    @pytest.mark.parametrize(("offset", "level"), [(3e-10, -190.46), (3e-11, SILENCE_DB)])
    def test_an_error_this_small_is_the_floor_and_a_slightly_larger_one_is_not(
        self, offset: float, level: float
    ) -> None:
        sound = np.ones((1000, 2))

        assert residual_db(sound + offset, sound) == pytest.approx(level, abs=0.01)

    @pytest.mark.parametrize("offset", [1e-300, 1e-12])
    def test_an_error_beneath_the_floor_is_the_floor(self, offset: float) -> None:
        # 1e-300 squared underflows to zero; 1e-12 squared is a real number far under -200 dB.
        sound = noise(1000)

        assert residual_db(sound + offset, sound) == SILENCE_DB

    def test_gives_a_plain_float(self) -> None:
        assert type(residual_db(noise(10) * 2, noise(10))) is float

    @pytest.mark.parametrize("other", [noise(11), noise(9)])
    def test_refuses_sound_of_another_length(self, other: Audio) -> None:
        with pytest.raises(ValueError, match=r"cannot compare sound of shape \(10, 2\) with"):
            residual_db(noise(10), other)

    def test_refuses_sound_that_is_not_stereo(self) -> None:
        with pytest.raises(ValueError, match="expected must hold 2 channels"):
            residual_db(noise(10), noise(10)[:, :1])
        with pytest.raises(ValueError, match="actual must hold 2 channels"):
            residual_db(noise(10)[:, 0], noise(10))

    def test_refuses_to_compare_with_silence(self) -> None:
        with pytest.raises(ValueError, match="the expected sound is silent"):
            residual_db(noise(10), np.zeros((10, 2)))

    def test_two_silences_are_not_a_match_either(self) -> None:
        with pytest.raises(ValueError, match="silent"):
            residual_db(np.zeros((10, 2)), np.zeros((10, 2)))

    @pytest.mark.parametrize("bad", [np.nan, np.inf, -np.inf])
    def test_a_broken_render_is_refused_and_not_read_as_a_match(self, bad: float) -> None:
        # max(-200, nan) would be -200: a render full of NaN would report as perfect.
        expected, actual = noise(100), noise(100)
        actual[40, 0] = bad

        with pytest.raises(ValueError, match=r"actual holds 1 value\(s\) that are not finite"):
            residual_db(actual, expected)

    def test_a_broken_plan_is_refused_too(self) -> None:
        expected = noise(100)
        expected[7, 1] = np.nan

        with pytest.raises(ValueError, match=r"expected holds 1 value\(s\) that are not finite"):
            residual_db(noise(100), expected)

    @pytest.mark.parametrize("dtype", [np.int16, np.float32])
    def test_refuses_sound_that_is_not_float64(self, dtype: type[np.generic]) -> None:
        pcm = np.ones((10, 2), dtype=dtype)

        with pytest.raises(ValueError, match="actual must be a float64 array in full-scale units"):
            residual_db(pcm, noise(10))
