"""The mix residual: a master compared block by block with the expected mix, and its findings."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest
from dvrkit.audio_measure import SILENCE_DB, residual_db
from dvrkit.mix_residual import (
    LIMIT_NOTE,
    ResidualReading,
    ResidualSink,
    SpanResidual,
    residual_findings,
)
from dvrkit.mix_sum import NotModelled, SumItem, Summed, summed
from mix_fakes import ArrayDecoder, Samples, steady

RATE = 1000


def item(label: str, start: int, length: int) -> SumItem:
    return SumItem(label, Path(f"{label}.wav"), start, 0, length, 2, "stereo")


@pytest.fixture
def expected() -> Iterator[Summed]:
    """Two items a quarter of full scale, one after the other with a silent stretch between."""
    decoder = ArrayDecoder({"a.wav": steady(0.25, 1000), "b.wav": steady(0.25, 1000)})
    with summed([item("a", 0, 1000), item("b", 1500, 1000)], RATE, decoder) as found:
        yield found


def fed(sink: ResidualSink, master: Samples, size: int) -> ResidualReading:
    for offset in range(0, len(master), size):
        sink.feed(master[offset : offset + size], offset)
    return sink.reading()


def whole(expected: Summed) -> Samples:
    return expected.block(0, expected.length)


class TestSink:
    def test_a_master_that_plays_the_expected_mix_nulls_everywhere(self, expected: Summed) -> None:
        reading = fed(ResidualSink(expected), whole(expected), 700)

        assert reading == ResidualReading(
            2500,
            SILENCE_DB,
            (SpanResidual("a", 0, 1000, SILENCE_DB), SpanResidual("b", 1500, 2500, SILENCE_DB)),
        )

    def test_blocks_of_any_size_sum_to_the_residual_of_the_whole(self, expected: Summed) -> None:
        wanted = whole(expected)
        noise = np.random.default_rng(7).normal(0.0, 0.01, wanted.shape)
        master = wanted * 0.9 + noise

        found = [fed(ResidualSink(expected), master, size).whole_db for size in (1, 333, 4096)]

        assert found == pytest.approx([residual_db(master, wanted)] * 3)

    def test_a_difference_inside_one_item_shows_in_its_span_only(self, expected: Summed) -> None:
        master = whole(expected)
        master[1500:2500] *= 0.5

        spans = fed(ResidualSink(expected), master, 700).spans

        assert [span.residual_db for span in spans] == pytest.approx(
            [SILENCE_DB, -6.0206], abs=1e-3
        )

    def test_where_nothing_was_expected_there_is_no_residual(self) -> None:
        with summed([], RATE, ArrayDecoder({})) as silent:
            reading = fed(ResidualSink(silent), np.full((100, 2), 0.1), 50)

        assert (reading.compared, reading.whole_db, reading.spans) == (100, None, ())

    def test_a_block_must_be_stereo(self, expected: Summed) -> None:
        with pytest.raises(ValueError, match="a block must hold 2 channels"):
            ResidualSink(expected).feed(np.zeros((10, 1)), 0)

    def test_only_a_summed_mix_is_expected(self) -> None:
        with pytest.raises(ValueError, match="expected must be a Summed mix"):
            ResidualSink("mix.wav")  # type: ignore[arg-type]


def reading_of(whole_db: float | None, *spans: tuple[str, float | None]) -> ResidualReading:
    return ResidualReading(
        1000, whole_db, tuple(SpanResidual(label, 0, 10, db) for label, db in spans)
    )


class TestFindings:
    def test_a_residual_under_the_limit_says_nothing(self) -> None:
        assert residual_findings(reading_of(-81.5, ("a", -90.0)), [], []) == []

    def test_a_residual_past_the_limit_warns_with_the_spans_and_the_untested_limit(self) -> None:
        found = residual_findings(reading_of(-25.0, ("a", -90.0), ("b", -12.4)), [], [])

        assert [(each.level, each.code, each.message) for each in found] == [
            (
                "warn",
                "mix_residual",
                "the master differs from the expected mix by -25.0 dB over the whole, and past "
                f"the limit while b -12.4 dB ({LIMIT_NOTE})",
            )
        ]

    def test_one_loud_span_warns_when_the_whole_is_under_the_limit(self) -> None:
        found = residual_findings(reading_of(-40.0, ("b", -20.0)), [], [])

        assert [each.code for each in found] == ["mix_residual"]

    def test_what_the_expectation_left_out_is_named_and_never_fails(self) -> None:
        left_out = [NotModelled("A2@5:v", "its volume reads no number")]

        found = residual_findings(
            reading_of(None), left_out, ["A4@0: an item the plan does not place"]
        )

        assert [(each.level, each.code, each.message) for each in found] == [
            (
                "warn",
                "mix_not_modelled",
                "the expected mix leaves out A2@5:v (its volume reads no number); A4@0: an item "
                "the plan does not place; the residual counts their sound as a difference",
            )
        ]

    def test_only_a_reading_is_judged(self) -> None:
        with pytest.raises(ValueError, match="reading must be a ResidualReading"):
            residual_findings(-25.0, [], [])  # type: ignore[arg-type]
