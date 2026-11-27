"""The lip offset: the mouth on the envelope's grid, the offset found, and the bands it reads in."""

from __future__ import annotations

import copy
import json
import random
from dataclasses import replace
from typing import Any

import pytest
from falkit.audio_envelope import ENVELOPE_HZ, Envelope
from falkit.lip_offset import (
    CANNOT_TELL,
    LIP_SYNC_PATH,
    NOT_FOLLOWING,
    OUTSIDE,
    Band,
    LipOffset,
    LipSyncError,
    LipSyncRules,
    MouthTrack,
    NotFollowing,
    lip_offset,
    on_the_grid,
    shipped_lip_sync,
)

RULES = shipped_lip_sync()
FPS = 25
DOCUMENT: dict[str, Any] = json.loads(LIP_SYNC_PATH.read_text(encoding="utf-8"))


def speech(seconds: float, seed: int) -> list[float]:
    """An envelope of syllables: rounded bumps of 80 to 250 ms with pauses between."""
    chance = random.Random(seed)
    values: list[float] = []
    while len(values) < seconds * ENVELOPE_HZ:
        loud, length = chance.uniform(0.1, 0.6), chance.randint(8, 25)
        values += [loud * (1 - abs(2 * step / (length - 1) - 1)) for step in range(length)]
        values += [0.0] * chance.randint(5, 30)
    return values[: round(seconds * ENVELOPE_HZ)]


def at(values: list[float], seconds: float) -> float:
    """The envelope at a moment, from the middle of its steps, silent outside them."""
    place = seconds * ENVELOPE_HZ - 0.5
    low = int(place // 1)
    if low < 0 or low + 1 >= len(values):
        return 0.0
    return values[low] + (values[low + 1] - values[low]) * (place - low)


def mouth(values: list[float], late_s: float, seconds: float, seen: float = 1.0) -> MouthTrack:
    """A mouth that opens with the sound, `late_s` after it, read once per frame; it is found
    in the first `seen` share of the frames, and lost after."""
    frames = round(seconds * FPS)
    openings = [(n / FPS, 0.8 * at(values, n / FPS - late_s)) for n in range(frames)]
    return MouthTrack(openings[: round(frames * seen)], frames)


SPEECH = speech(6.0, seed=3)


class TestTheGrid:
    def test_the_openings_are_read_in_the_middle_of_each_step_they_span(self) -> None:
        first, values = on_the_grid([(0.0, 0.0), (0.04, 1.0), (0.08, 0.0)])

        assert first == 0
        assert values == pytest.approx([0.125, 0.375, 0.625, 0.875, 0.875, 0.625, 0.375, 0.125])

    def test_a_mouth_first_seen_later_starts_at_its_own_step(self) -> None:
        first, values = on_the_grid([(1.0, 0.2), (1.04, 0.2)])

        assert (first, values) == (100, [0.2] * 4)

    @pytest.mark.parametrize(
        "openings",
        [[(0.04, 0.1), (0.0, 0.2)], [(0.0, 0.1), (0.0, 0.2)], [(0.0, -0.1), (0.04, 0.2)]],
        ids=["backwards", "one time twice", "a negative opening"],
    )
    def test_openings_that_are_no_series_are_refused(
        self, openings: list[tuple[float, float]]
    ) -> None:
        with pytest.raises(ValueError, match="opening"):
            on_the_grid(openings)


class TestTheOffset:
    @pytest.mark.parametrize(
        ("late_s", "ms", "band"),
        [(0.0, 0, "undetectable"), (0.08, 80, "acceptable"), (-0.15, -150, "acceptable")],
    )
    def test_sound_first_is_positive(self, late_s: float, ms: int, band: str) -> None:
        found = lip_offset(Envelope(tuple(SPEECH)), mouth(SPEECH, late_s, 6.0), "Mara", RULES)

        assert (found.readable, found.ms, found.person) == (True, ms, "Mara")
        assert found.peak is not None
        assert found.peak > 0.9
        assert RULES.reading(found) == band

    def test_an_offset_past_every_band_is_outside(self) -> None:
        found = lip_offset(Envelope(tuple(SPEECH)), mouth(SPEECH, 0.25, 6.0), "Mara", RULES)

        assert found.ms == 250
        assert RULES.reading(found) == OUTSIDE

    def test_a_low_peak_never_reads_as_a_pass(self) -> None:
        synced = lip_offset(Envelope(tuple(SPEECH)), mouth(SPEECH, 0.0, 6.0), "Mara", RULES)
        assert synced.peak is not None
        strict = replace(RULES, peak_floor=synced.peak + 0.001)

        found = lip_offset(Envelope(tuple(SPEECH)), mouth(SPEECH, 0.0, 6.0), "Mara", strict)

        assert found == LipOffset(False, person="Mara")
        assert strict.reading(found) == CANNOT_TELL

    def test_another_speaker_s_mouth_does_not_follow_the_speech(self) -> None:
        other = speech(6.0, seed=4)

        found = lip_offset(Envelope(tuple(SPEECH)), mouth(other, 0.0, 6.0), "Mara", RULES)

        assert (found.readable, found.follows, found.ms) == (False, False, None)
        assert found.peak is not None
        assert found.peak < RULES.not_following.peak_below
        assert RULES.reading(found) == NOT_FOLLOWING

    def test_a_mouth_lost_in_too_many_frames_cannot_tell_rather_than_not_follow(self) -> None:
        other = speech(6.0, seed=4)

        found = lip_offset(
            Envelope(tuple(SPEECH)), mouth(other, 0.0, 6.0, seen=0.85), "Mara", RULES
        )

        assert found == LipOffset(False, person="Mara")

    def test_a_peak_between_the_two_floors_cannot_tell(self) -> None:
        other = speech(6.0, seed=4)
        lower = replace(RULES, not_following=NotFollowing(peak_below=0.1, seen_at_least=0.9))

        found = lip_offset(Envelope(tuple(SPEECH)), mouth(other, 0.0, 6.0), "Mara", lower)

        assert found == LipOffset(False, person="Mara")
        assert lower.reading(found) == CANNOT_TELL

    @pytest.mark.parametrize("seconds", [0.04, 0.5, 2.9])
    def test_too_little_mouth_cannot_tell(self, seconds: float) -> None:
        found = lip_offset(Envelope(tuple(SPEECH)), mouth(SPEECH, 0.0, seconds), "Mara", RULES)

        assert found == LipOffset(False, person="Mara")

    def test_a_reading_keeps_the_ledger_s_shape(self) -> None:
        assert LipOffset(True, -40, 0.712, "Mara").as_document() == {
            "readable": True,
            "ms": -40,
            "peak": 0.712,
            "person": "Mara",
        }
        assert LipOffset(False, person="Mara").as_document() == {
            "readable": False,
            "person": "Mara",
        }
        assert LipOffset(False, peak=0.09, person="Mara", follows=False).as_document() == {
            "readable": False,
            "person": "Mara",
            "peak": 0.09,
            "follows": False,
        }


class TestTheBands:
    @pytest.mark.parametrize(
        ("ms", "band"),
        [
            (45, "undetectable"),
            (-125, "undetectable"),
            (46, "acceptable"),
            (-185, "acceptable"),
            (91, OUTSIDE),
            (-186, OUTSIDE),
        ],
    )
    def test_the_narrowest_band_that_holds_the_offset(self, ms: int, band: str) -> None:
        assert RULES.reading(LipOffset(True, ms, 0.9, "Mara")) == band

    def test_an_unreadable_offset_is_in_no_band_whatever_its_number(self) -> None:
        assert RULES.reading(LipOffset(False, 0, 0.9, "Mara")) == CANNOT_TELL


def broken(**change: object) -> dict[str, Any]:
    document = copy.deepcopy(DOCUMENT)
    for path, value in change.items():
        *parents, key = path.split("__")
        place: Any = document
        for part in parents:
            place = place[int(part) if part.isdigit() else part]
        place[key] = value
    return document


class TestTheData:
    def test_the_shipped_bands_are_the_standard_s_pairs(self) -> None:
        assert RULES.bands == (Band("undetectable", 45, 125), Band("acceptable", 90, 185))
        assert RULES.peak_floor == 0.5

    def test_the_not_following_floor_names_its_takes_and_is_untested(self) -> None:
        assert RULES.not_following == NotFollowing(peak_below=0.3, seen_at_least=0.9)
        rule = DOCUMENT["not_following"]
        assert "UNTESTED" in rule["source"]
        assert "Four H3 Max takes of one ad" in rule["population"]
        assert rule["read_on"] == "2026-11-14"

    def test_the_floor_is_marked_untested_and_the_bands_carry_their_source(self) -> None:
        assert "UNTESTED" in DOCUMENT["source"]
        standard = DOCUMENT["standard"]
        assert "BT.1359-1" in standard["name"]
        assert "Japan, Switzerland and Australia" in standard["population"]
        assert standard["read_on"] == "2026-11-05"
        assert "sound is advanced" in standard["sign"]

    @pytest.mark.parametrize(
        ("change", "where"),
        [
            ({"peak_floor__value": 1.0}, "peak_floor/value"),
            ({"bands__0__lead_ms": 0}, "bands/0/lead_ms"),
            ({"bands__1__lag_ms": 125}, "bands/1: must hold the band before it"),
            ({"bands__1__name": "undetectable"}, "bands/1/name: is taken"),
            ({"bands__0__name": OUTSIDE}, "bands/0/name: is taken"),
            ({"standard__read_on": "yesterday"}, "standard/read_on"),
            ({"schema_version": 2}, "schema_version"),
            ({"not_following__peak_below": 0}, "not_following/peak_below"),
            ({"not_following__seen_at_least": 1.2}, "not_following/seen_at_least"),
            ({"not_following__read_on": "today"}, "not_following/read_on"),
        ],
        ids=[
            "floor",
            "no lead",
            "not nested",
            "a name twice",
            "a reserved name",
            "day",
            "schema",
            "no follow floor",
            "a share over one",
            "follow day",
        ],
    )
    def test_a_broken_file_names_the_place(self, change: dict[str, Any], where: str) -> None:
        with pytest.raises(LipSyncError, match=where):
            LipSyncRules.parse(broken(**change))

    def test_no_band_at_all_is_refused(self) -> None:
        with pytest.raises(LipSyncError, match="bands: must be a non-empty list"):
            LipSyncRules.parse(broken(bands=[]))
