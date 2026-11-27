"""The shipped data/rates/en.json: what every release of the English rate pack has to keep true."""

from __future__ import annotations

import json
import re
import statistics
from datetime import date

import pytest
from dramakit.evidence import Evidence, EvidenceKind
from dramakit.pacing import LIPSYNC_WINDOW_S, capacity_words, words_per_minute
from dramakit.rates import GROUPS, RatePack, Unit
from dramakit.rules import RuleRegistry

PERSONAL = re.compile(r"\b(I|me|my|we|our|us)\b", re.IGNORECASE)
READING = re.compile(r"(\d+) words in ([\d.]+) s give ([\d.]+) words per second")

# Checks and skills read rates by id, so renaming one changes an interface and must show up here.
IDS = [
    "density.benchmark_films",
    "density.features",
    "density.fixtures_300s",
    "density.screenwriter_doctrine",
    "lipsync.words_per_15s",
    "script.fixtures_300s",
    "script.produced_shorts",
    "script.wordless_band",
    "script.wordless_feature",
    "speed.design_wall",
    "speed.elevenlabs_setting",
    "subtitles.characters_per_line",
    "subtitles.cps_adult",
    "subtitles.cps_children",
    "subtitles.lines",
    "supers.recognition_long_s",
    "supers.recognition_short_s",
    "supers.seconds_per_word",
    "tempo.eleven_v3",
    "tempo.human_audiobook",
    "tempo.qwen3_tts",
]

SPOKEN_SCRIPT_RATES = ["script.produced_shorts", "script.fixtures_300s"]

# Words and seconds of sound of the 14 eleven_v3 benchmark lines, measured 2026-10-24.
BENCH_LINES = [
    (6, 1.78),
    (9, 4.21),
    (5, 1.86),
    (13, 4.76),
    (12, 6.64),
    (7, 1.68),
    (11, 3.52),
    (6, 2.06),
    (12, 3.67),
    (4, 2.17),
    (8, 4.08),
    (5, 2.77),
    (10, 3.22),
    (8, 2.48),
]


class TestShape:
    def test_the_pack_is_english(self, shipped_pack: RatePack) -> None:
        assert shipped_pack.language == "en"

    def test_the_ids_are_the_ones_the_checks_read(self, shipped_pack: RatePack) -> None:
        assert [rate.id for rate in shipped_pack.rates] == IDS

    def test_every_group_has_a_rate(self, shipped_pack: RatePack) -> None:
        assert {rate.group for rate in shipped_pack.rates} == set(GROUPS)

    @pytest.mark.parametrize("field", ["voice", "model"])
    def test_a_bound_voice_or_model_is_one_the_rules_name(
        self, shipped_pack: RatePack, shipped_registry: RuleRegistry, field: str
    ) -> None:
        named = {getattr(rule.binds, field) for rule in shipped_registry.rules}
        bound = {getattr(rate.binds, field) for rate in shipped_pack.rates} - {None}

        assert bound
        assert bound <= named


# Words and seconds of the six narration takes of one cloned qwen3_tts voice, measured 2026-11-06.
QWEN_LINES = [(10, 5.0), (14, 6.1), (18, 7.6), (16, 6.6), (18, 7.1), (20, 7.0)]


class TestDerivedNumbers:
    def test_the_qwen_tempo_is_the_pooled_pace_of_six_takes_of_one_voice(
        self, shipped_pack: RatePack
    ) -> None:
        rate = shipped_pack.get("tempo.qwen3_tts")
        words, seconds = (sum(part) for part in zip(*QWEN_LINES, strict=True))

        assert rate.number == round(words / seconds, 3)
        assert (rate.low, rate.high) == (None, None)
        measured = rate.evidence[0]
        assert (measured.kind, measured.n, measured.verified_on) == (
            EvidenceKind.MEASURED,
            6,
            date(2026, 11, 6),
        )
        assert "one voice" in (measured.population + (measured.note or ""))

    """A number that is arithmetic on counts written in its own note is recomputed from them."""

    def test_the_benchmark_density_is_its_words_over_its_planned_seconds(
        self, shipped_pack: RatePack
    ) -> None:
        rate = shipped_pack.get("density.benchmark_films")

        assert round(words_per_minute(116, 163), 1) == rate.number

    @pytest.mark.parametrize(
        ("rate_id", "words"),
        [
            ("density.fixtures_300s", (434, 302, 362)),
            ("script.fixtures_300s", (1135, 1034, 1103)),
        ],
    )
    def test_a_fixture_rate_is_the_median_and_the_extremes_of_three_screenplays(
        self, shipped_pack: RatePack, rate_id: str, words: tuple[int, int, int]
    ) -> None:
        lowest, median, highest = sorted(round(words_per_minute(n, 300), 1) for n in words)
        rate = shipped_pack.get(rate_id)

        assert (rate.low, rate.number, rate.high) == (lowest, median, highest)

    def test_the_voice_tempo_is_the_pooled_pace_with_the_slowest_and_fastest_line(
        self, shipped_pack: RatePack
    ) -> None:
        paces = [words / seconds for words, seconds in BENCH_LINES]
        pooled = sum(words for words, _ in BENCH_LINES) / sum(sec for _, sec in BENCH_LINES)
        rate = shipped_pack.get("tempo.eleven_v3")

        assert (rate.band, rate.number) == (
            (round(min(paces), 2), round(max(paces), 2)),
            round(pooled, 3),
        )

    def test_the_produced_shorts_rate_is_their_median_and_extremes(
        self, shipped_pack: RatePack
    ) -> None:
        scripts = [(1771, 11), (2014, 11), (2752, 12), (3931, 15), (4810, 24)]
        per_minute = [round(words_per_minute(words, mins * 60), 1) for words, mins in scripts]
        rate = shipped_pack.get("script.produced_shorts")

        assert (rate.low, rate.number, rate.high) == (
            min(per_minute),
            statistics.median(per_minute),
            max(per_minute),
        )

    def test_the_wordless_feature_rate_is_its_words_over_its_minutes(
        self, shipped_pack: RatePack
    ) -> None:
        rate = shipped_pack.get("script.wordless_feature")

        assert round(words_per_minute(9051, 85 * 60), 1) == rate.number

    def test_the_wordless_band_is_the_wordless_pace_widened_as_the_produced_shorts_are(
        self, shipped_pack: RatePack
    ) -> None:
        wordless = shipped_pack.get("script.wordless_feature").number
        shorts = shipped_pack.get("script.produced_shorts")
        row = shipped_pack.get("script.wordless_band")
        low, high = shorts.band

        assert row.number == wordless
        assert row.band == (
            round(wordless * low / shorts.number, 1),
            round(wordless * high / shorts.number, 1),
        )

    def test_the_feature_band_is_the_average_words_over_two_assumed_runtimes(
        self, shipped_pack: RatePack
    ) -> None:
        band = (float(round(6697 / 110)), float(round(6697 / 100)))

        assert shipped_pack.get("density.features").band == band

    def test_the_audiobook_pace_is_the_words_per_hour_over_the_seconds_of_an_hour(
        self, shipped_pack: RatePack
    ) -> None:
        rate = shipped_pack.get("tempo.human_audiobook")

        assert rate.number == pytest.approx(9300 / 3600, abs=0.001)


class TestRelations:
    def test_the_speed_ceiling_is_the_vendors_and_not_the_wall_of_an_earlier_pipeline(
        self, shipped_pack: RatePack
    ) -> None:
        assert shipped_pack.get("speed.elevenlabs_setting").band == (0.7, 1.2)

    def test_a_voice_without_a_documented_speed_is_held_to_the_wall_of_the_design(
        self, shipped_pack: RatePack
    ) -> None:
        wall = shipped_pack.get("speed.design_wall")

        assert (wall.number, wall.unit) == (1.25, Unit.TIMES_NATURAL)

    def test_the_speed_setting_of_the_voice_model_stays_untested(
        self, shipped_pack: RatePack
    ) -> None:
        # The vendor page and an earlier pipeline disagree on eleven_v3; the API was never called.
        theory = [
            entry
            for entry in shipped_pack.get("speed.elevenlabs_setting").evidence
            if entry.kind is EvidenceKind.THEORY
        ]

        assert [entry.verified_on for entry in theory] == [None]

    def test_the_spread_of_a_wordless_piece_stays_untested(self, shipped_pack: RatePack) -> None:
        # One wordless feature has no spread of its own, so the spread of spoken shorts stands in.
        theory = [
            entry
            for entry in shipped_pack.get("script.wordless_band").evidence
            if entry.kind is EvidenceKind.THEORY
        ]

        assert [entry.verified_on for entry in theory] == [None]

    def test_a_wordless_piece_runs_under_every_spoken_screenplay_band(
        self, shipped_pack: RatePack
    ) -> None:
        spoken = [shipped_pack.get(rate_id).band[0] for rate_id in SPOKEN_SCRIPT_RATES]

        assert shipped_pack.get("script.wordless_band").band[1] < min(spoken)

    def test_the_lipsync_budget_fits_a_clip_even_at_the_slowest_measured_line(
        self, shipped_pack: RatePack
    ) -> None:
        slowest = shipped_pack.get("tempo.eleven_v3").band[0]
        budget = shipped_pack.get("lipsync.words_per_15s").band[1]

        assert budget <= capacity_words(LIPSYNC_WINDOW_S, slowest)

    def test_the_children_limit_is_stricter_than_the_adult_one(
        self, shipped_pack: RatePack
    ) -> None:
        children = shipped_pack.get("subtitles.cps_children").number
        adult = shipped_pack.get("subtitles.cps_adult").number

        assert children < adult


class TestTheTwoReadingsOfTheVoiceTempo:
    @pytest.fixture
    def second(self, shipped_pack: RatePack) -> Evidence:
        return shipped_pack.get("tempo.eleven_v3").evidence[1]

    @pytest.fixture
    def reading(self, second: Evidence) -> tuple[int, float, float]:
        found = READING.search(second.note or "")
        assert found is not None, "the note of the second reading states its words, seconds, pace"
        return int(found[1]), float(found[2]), float(found[3])

    def test_both_readings_of_the_row_are_checked_and_none_is_left_untested(
        self, shipped_pack: RatePack
    ) -> None:
        evidence = shipped_pack.get("tempo.eleven_v3").evidence

        assert [entry.verified_on is None for entry in evidence] == [False, False]

    def test_the_second_reading_is_of_the_lines_of_the_first(
        self, reading: tuple[int, float, float]
    ) -> None:
        words, _, _ = reading

        assert words == sum(count for count, _ in BENCH_LINES)

    def test_the_second_reading_gives_the_pace_of_its_own_words_and_seconds(
        self, reading: tuple[int, float, float]
    ) -> None:
        words, seconds, pace = reading

        assert round(words / seconds, 2) == pace

    def test_a_longer_minimum_silence_leaves_more_sound_in_the_same_lines(
        self, reading: tuple[int, float, float]
    ) -> None:
        _, seconds, _ = reading

        assert seconds > sum(sound for _, sound in BENCH_LINES)

    def test_the_row_keeps_the_trimmed_pace_that_is_the_faster_of_the_two(
        self, shipped_pack: RatePack, reading: tuple[int, float, float]
    ) -> None:
        _, _, pace = reading

        assert shipped_pack.get("tempo.eleven_v3").number > pace

    def test_the_note_names_both_values_and_says_why_one_stays(
        self, shipped_pack: RatePack, second: Evidence, reading: tuple[int, float, float]
    ) -> None:
        _, _, pace = reading
        note = second.note or ""
        values = (shipped_pack.get("tempo.eleven_v3").number, pace)

        assert [str(value) in note for value in values] == [True, True]
        assert "one measurement under two silence rules" in note


class TestEvidence:
    def test_every_web_page_is_dated_by_the_day_it_was_fetched(
        self, shipped_pack: RatePack
    ) -> None:
        pages = [e for _, e in shipped_pack.evidence_entries() if e.source.startswith("https://")]

        assert pages
        assert [e.source for e in pages if e.verified_on is None] == []
        assert [e.source for e in pages if "fetched" not in e.population] == []

    def test_untested_entries_exist_and_are_never_web_pages(self, shipped_pack: RatePack) -> None:
        untested = [e for _, e in shipped_pack.evidence_entries() if e.verified_on is None]

        assert untested
        assert [e.source for e in untested if e.source.startswith("https://")] == []

    def test_texts_are_impersonal(self, shipped_pack: RatePack) -> None:
        texts = [rate.what for rate in shipped_pack.rates] + [
            text
            for _, entry in shipped_pack.evidence_entries()
            for text in (entry.population, entry.note or "")
        ]

        assert [text[:60] for text in texts if PERSONAL.search(text)] == []


class TestFile:
    def test_the_file_is_the_canonical_dump_of_the_pack(
        self, shipped_pack: RatePack, shipped_rates_text: str
    ) -> None:
        dump = json.dumps(shipped_pack.as_dict(), indent=2, ensure_ascii=True) + "\n"

        assert shipped_rates_text == dump

    @pytest.mark.parametrize("fragment", ["/home/", "/Users/", "C:\\Users"])
    def test_the_file_names_no_machine_path_or_secret_file(
        self, shipped_rates_text: str, fragment: str
    ) -> None:
        assert fragment not in shipped_rates_text

    def test_the_file_is_ascii(self, shipped_rates_text: str) -> None:
        assert shipped_rates_text.isascii()
