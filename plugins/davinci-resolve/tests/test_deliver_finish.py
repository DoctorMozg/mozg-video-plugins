"""The finishing chain and the search for the gain that brings a master to the target."""

from __future__ import annotations

import logging
import math
from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest
from deliver_docs import GAIN_IN_CHAIN, LIMITED_PEAK, NON_NUMBERS, SPEC, exactly, rule
from dvrkit.deliver import MIN_LIMITER_CEILING_DB, DeliverySpec, Finish, Loudness
from dvrkit.deliver_finish import Measure, choose_finish, finish_chain
from dvrkit.validate import require_number

# The shipped spec limits at 192 kHz; these tests read the plain 48 kHz chain.
PLAIN = replace(SPEC, oversampled_limiter=False)


class TestFinishChain:
    def test_the_chain_is_a_gain_and_then_a_limiter_under_the_ceiling(self) -> None:
        assert finish_chain(PLAIN, 5.5) == (
            "volume=5.50dB,alimiter=limit=0.7943:attack=5:release=50:level=disabled:latency=1"
        )

    @pytest.mark.parametrize(
        ("ceiling", "limit"),
        [(-2.0, "0.7943"), (-1.0, "0.8913"), (0.0, "1.0000"), (-6.0, "0.5012"), (-20.0, "0.1000")],
    )
    def test_the_limit_follows_the_ceiling_in_the_spec(self, ceiling: float, limit: str) -> None:
        chain = finish_chain(replace(SPEC, limiter_ceiling_db=ceiling), 0.0)

        assert f"alimiter=limit={limit}:" in chain

    def test_the_lowest_ceiling_gives_the_lowest_limit_the_limiter_takes(self) -> None:
        chain = finish_chain(replace(SPEC, limiter_ceiling_db=MIN_LIMITER_CEILING_DB), 0.0)

        assert "alimiter=limit=0.0625:" in chain

    @pytest.mark.parametrize(
        ("gain", "text"),
        [
            (0.0, "0.00"),
            (-3.5, "-3.50"),
            (7.126, "7.13"),
            (5.504, "5.50"),
            (12, "12.00"),
            (-12, "-12.00"),
        ],
    )
    def test_the_gain_is_written_with_two_decimals(self, gain: float, text: str) -> None:
        assert finish_chain(PLAIN, gain).startswith(f"volume={text}dB,alimiter=")

    def test_the_sound_is_not_held_back_by_the_limiters_lookahead(self) -> None:
        assert finish_chain(PLAIN, 1.0).endswith(":latency=1")

    @pytest.mark.parametrize("over", [0.001, 0.5, -0.001, -0.5])
    def test_a_gain_outside_the_cap_is_refused(self, over: float) -> None:
        cap = SPEC.max_finish_gain_db
        gain = cap + over if over > 0 else -cap + over
        message = f"finish gain {gain!r} dB is outside ±{cap:g} dB"

        with pytest.raises(ValueError, match=exactly(message)):
            finish_chain(SPEC, gain)

    @pytest.mark.parametrize("gain", NON_NUMBERS)
    def test_a_gain_that_is_no_number_is_refused(self, gain: object) -> None:
        message = rule(require_number, "finish gain", gain)

        with pytest.raises(ValueError, match=exactly(message)):
            finish_chain(SPEC, cast("float", gain))

    @pytest.mark.parametrize("sign", [1, -1])
    def test_the_cap_itself_is_allowed(self, sign: int) -> None:
        gain = sign * SPEC.max_finish_gain_db
        assert f"volume={gain:.2f}dB" in finish_chain(SPEC, gain)

    def test_the_cap_comes_from_the_spec(self) -> None:
        spec = replace(SPEC, max_finish_gain_db=6.5)

        assert "volume=6.50dB" in finish_chain(spec, 6.5)
        with pytest.raises(ValueError, match=exactly("finish gain 7.0 dB is outside ±6.5 dB")):
            finish_chain(spec, 7.0)


def limiter_model(master_lufs: float, slope: float, calls: list[str]) -> Measure:
    def measure(_: Path, chain: str | None) -> Loudness:
        assert chain is not None
        found = GAIN_IN_CHAIN.search(chain)
        assert found is not None, f"no gain in {chain}"
        calls.append(chain)
        return Loudness(master_lufs + slope * float(found.group(1)), LIMITED_PEAK)

    return measure


def choose(master_lufs: float, slope: float, spec: DeliverySpec = SPEC) -> tuple[Finish, list[str]]:
    calls: list[str] = []
    start = Loudness(master_lufs, LIMITED_PEAK)
    measure = limiter_model(master_lufs, slope, calls)
    return choose_finish(spec, Path("master.mov"), start, measure), calls


class TestChooseFinish:
    def test_a_master_that_gains_linearly_needs_one_pass(self) -> None:
        finish, calls = choose(master_lufs=-19.0, slope=1.0)

        assert finish.gain_db == pytest.approx(5.0)
        assert len(calls) == 1

    def test_limiter_losses_are_corrected_with_a_few_more_passes(self) -> None:
        finish, calls = choose(master_lufs=-19.0, slope=0.8)

        assert abs(finish.result.integrated - SPEC.target_lufs) <= SPEC.finish_tolerance_lu
        assert 1 < len(calls) <= SPEC.max_finish_passes

    def test_a_faint_master_under_a_hard_limiter_still_reaches_the_target(self) -> None:
        # Two pilot masters at -25.8 and -21.8 LUFS gained about half a LU per dB; four passes
        # stopped 0.3 and 1.1 LU short of the target.
        finish, _ = choose(master_lufs=-25.8, slope=0.5)

        assert abs(finish.result.integrated - SPEC.target_lufs) <= SPEC.finish_tolerance_lu

    def test_a_master_on_target_gets_no_gain(self) -> None:
        finish, calls = choose(master_lufs=-14.0, slope=1.0)

        assert finish.gain_db == pytest.approx(0.0)
        assert len(calls) == 1

    def test_a_master_over_the_target_is_turned_down(self) -> None:
        finish, _ = choose(master_lufs=-8.0, slope=1.0)

        assert finish.gain_db == pytest.approx(-6.0)

    def test_a_very_quiet_master_stops_at_the_cap_in_one_pass(self) -> None:
        finish, calls = choose(master_lufs=-60.0, slope=1.0)

        assert finish.gain_db == SPEC.max_finish_gain_db
        assert len(calls) == 1

    def test_a_very_loud_master_stops_at_the_negative_cap_in_one_pass(self) -> None:
        louder = SPEC.target_lufs + SPEC.max_finish_gain_db + 1.0
        finish, calls = choose(master_lufs=louder, slope=1.0)

        assert finish.gain_db == -SPEC.max_finish_gain_db
        assert len(calls) == 1

    @pytest.mark.parametrize("sign", [1, -1])
    def test_a_master_exactly_a_cap_away_reaches_the_target_at_the_cap(self, sign: int) -> None:
        gain = sign * SPEC.max_finish_gain_db

        finish, calls = choose(master_lufs=SPEC.target_lufs - gain, slope=1.0)

        assert finish.gain_db == gain
        assert finish.result.integrated == pytest.approx(-14.0)
        assert len(calls) == 1

    def test_silence_neither_loops_nor_raises(self) -> None:
        finish, calls = choose(master_lufs=-70.0, slope=0.0)

        assert finish.gain_db == SPEC.max_finish_gain_db
        assert len(calls) == 1

    def test_infinitely_quiet_sound_is_lifted_to_the_cap_too(self) -> None:
        silent = Loudness(-math.inf, -math.inf)

        finish = choose_finish(
            SPEC, Path("m"), silent, lambda _path, _chain: Loudness(-70.0, -math.inf)
        )

        assert finish.gain_db == SPEC.max_finish_gain_db

    def test_it_gives_up_after_the_pass_limit_and_returns_the_last_try(self) -> None:
        finish, calls = choose(master_lufs=-14.6, slope=0.0)

        assert len(calls) == SPEC.max_finish_passes
        assert finish.chain == calls[-1]
        # The sound does not move, so each pass adds the same 0.6 dB miss.
        assert finish.gain_db == pytest.approx(0.6 * SPEC.max_finish_passes)

    @pytest.mark.parametrize("passes", [1, 2, 3, 6])
    def test_the_pass_limit_comes_from_the_spec(self, passes: int) -> None:
        spec = replace(SPEC, max_finish_passes=passes)

        _, calls = choose(master_lufs=-14.6, slope=0.0, spec=spec)

        assert len(calls) == passes

    def test_each_pass_corrects_by_what_the_last_one_missed(self) -> None:
        _, calls = choose(master_lufs=-19.0, slope=0.5)

        assert calls[:3] == [finish_chain(SPEC, gain) for gain in (5.0, 7.5, 8.75)]

    def test_an_error_exactly_at_the_tolerance_counts_as_reached(self) -> None:
        # Half the gain reaches the loudness, so the first pass misses by exactly 2.5 LU.
        exact = replace(SPEC, finish_tolerance_lu=2.5)
        tighter = replace(SPEC, finish_tolerance_lu=2.25)

        assert len(choose(master_lufs=-19.0, slope=0.5, spec=exact)[1]) == 1
        assert len(choose(master_lufs=-19.0, slope=0.5, spec=tighter)[1]) > 1

    def test_a_try_that_comes_out_too_loud_is_turned_down(self) -> None:
        results = iter([Loudness(-11.0, -3.0), Loudness(-14.0, -3.0)])
        chains: list[str | None] = []

        def measure(_: Path, chain: str | None) -> Loudness:
            chains.append(chain)
            return next(results)

        finish = choose_finish(SPEC, Path("master.mov"), Loudness(-19.0, -3.0), measure)

        assert chains == [finish_chain(SPEC, 5.0), finish_chain(SPEC, 2.0)]
        assert finish.gain_db == 2.0

    def test_the_gain_is_rounded_to_what_the_filter_will_use(self) -> None:
        finish, calls = choose(master_lufs=-19.33333, slope=1.0)

        assert finish.gain_db == 5.33
        assert calls == [finish_chain(SPEC, 5.33)]

    def test_the_target_comes_from_the_spec(self) -> None:
        finish, _ = choose(master_lufs=-19.0, slope=1.0, spec=replace(SPEC, target_lufs=-16.0))

        assert finish.gain_db == pytest.approx(3.0)

    def test_the_cap_comes_from_the_spec(self) -> None:
        finish, _ = choose(master_lufs=-30.0, slope=1.0, spec=replace(SPEC, max_finish_gain_db=6.0))

        assert finish.gain_db == 6.0

    def test_the_measure_is_given_the_master_and_the_chain_of_each_try(self) -> None:
        seen: list[tuple[Path, str | None]] = []

        def measure(path: Path, chain: str | None) -> Loudness:
            seen.append((path, chain))
            return Loudness(-14.0, -3.0)

        choose_finish(SPEC, Path("a.mov"), Loudness(-19.0, -3.0), measure)

        assert seen == [(Path("a.mov"), finish_chain(SPEC, 5.0))]

    def test_the_result_is_the_measurement_of_the_chain_that_is_returned(self) -> None:
        finish = choose_finish(
            SPEC, Path("a.mov"), Loudness(-19.0, -3.0), lambda _p, _c: Loudness(-14.1, -1.7)
        )

        assert finish == Finish(5.0, finish_chain(SPEC, 5.0), Loudness(-14.1, -1.7))

    def test_every_pass_is_logged_with_its_gain_and_result(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, logger="dvrkit.deliver_finish"):
            choose(master_lufs=-19.0, slope=0.8)

        passes = [r.getMessage() for r in caplog.records]
        assert passes[0] == "finish pass 1: +5.00 dB gives -15.0 LUFS, true peak -1.4 dBTP"
        assert passes[1].startswith("finish pass 2: +6.00 dB gives -14.2 LUFS")

    def test_a_finish_that_reached_the_target_logs_no_warning(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING, logger="dvrkit.deliver_finish"):
            choose(master_lufs=-19.0, slope=1.0)

        assert caplog.records == []

    def test_a_gain_past_the_noise_note_says_the_noise_floor_rose(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING, logger="dvrkit.deliver_finish"):
            finish, _ = choose(master_lufs=-27.8, slope=1.0)

        assert finish.gain_db == pytest.approx(13.8)
        assert [r.getMessage() for r in caplog.records] == [
            "finish gain +13.80 dB lifts the noise floor by as much"
        ]

    @pytest.mark.parametrize(
        ("master_lufs", "slope", "message"),
        [
            (
                -60.0,
                1.0,
                "finish stops at +24.00 dB after 1 pass(es), 22.0 LU from the -14.0 LUFS target",
            ),
            (
                -14.6,
                0.0,
                f"finish stops at +{0.6 * SPEC.max_finish_passes:.2f} dB after "
                f"{SPEC.max_finish_passes} pass(es), 0.6 LU from the -14.0 LUFS target",
            ),
        ],
    )
    def test_a_finish_that_stops_short_of_the_target_says_so(
        self, caplog: pytest.LogCaptureFixture, master_lufs: float, slope: float, message: str
    ) -> None:
        with caplog.at_level(logging.WARNING, logger="dvrkit.deliver_finish"):
            choose(master_lufs=master_lufs, slope=slope)

        stops = [r for r in caplog.records if r.getMessage().startswith("finish stops")]
        assert [r.getMessage() for r in stops] == [message]
        assert stops[0].levelno == logging.WARNING
