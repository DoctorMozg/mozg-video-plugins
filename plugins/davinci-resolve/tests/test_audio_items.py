"""Audio items: what is written is read back, and the audit names whatever drifted from the plan."""

from __future__ import annotations

import logging
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import FrozenInstanceError, replace
from typing import Any, NamedTuple

import pytest
from dvrkit.audio_items import (
    VOLUME_TOLERANCE_DB,
    ExpectedItem,
    ExpectedTrack,
    Fades,
    audio_problems,
    check_subtype,
    has_fades,
    has_volume,
    set_audio_key,
    set_fades,
    set_volume,
    shared_gain,
    switch_off,
    voice_items,
    volume_of,
)
from dvrkit.errors import ResolveError
from resolve_fakes import FakeItem, FakeTimeline, StaleHandle, as_api, project_at
from resolve_fakes.timeline import NORMALIZE_RELATIVE

# A miniature edit: dialogue, room tone and effects, then a music bed; frames count from the start.
DIALOGUE, TONE, EFFECTS, MUSIC = 1, 2, 3, 4
LENGTH = 410
VOICE_GAIN = 5.8
MUSIC_GAIN = -5.0
FADES = {DIALOGUE: 2, TONE: 3}
RATES = (24.0, 25.0, 30.0)
JUST_ABOVE = math.nextafter(VOLUME_TOLERANCE_DB, math.inf)
# The one normaliser setting the fake knows: relative True Peak.
NORMALISER_OPTIONS = {
    "normalizationMode": "True Peak",
    "targetLevel": -1.5,
    "setLevelMode": NORMALIZE_RELATIVE,
}
NO_BREAK_SPACE = chr(0xA0)
ZERO_WIDTH_SPACE = chr(0x200B)
LOGGER = "dvrkit.audio_items"


class Placed(NamedTuple):
    """Where a build stage leaves one audio item: its track, start, length and level if set."""

    track: int
    start: int
    length: int
    level: float | None = None


CUT_ITEMS = (
    Placed(DIALOGUE, 0, 120),
    Placed(DIALOGUE, 120, 90),
    Placed(DIALOGUE, 260, 150),
    Placed(TONE, 210, 50),
    Placed(EFFECTS, 9, 30, -4.0),
    Placed(EFFECTS, 118, 20, -9.0),
    Placed(EFFECTS, 395, 40, -7.0),
)

# The plan is written out apart from CUT_ITEMS, so the audit is judged against numbers, not itself.
CUT = (
    ExpectedTrack(
        DIALOGUE,
        "dialogue",
        (ExpectedItem(0, 120), ExpectedItem(120, 90), ExpectedItem(260, 150)),
    ),
    ExpectedTrack(TONE, "tone", (ExpectedItem(210, 50),)),
    ExpectedTrack(
        EFFECTS,
        "effects",
        (
            ExpectedItem(9, gain_db=-4.0),
            ExpectedItem(118, gain_db=-9.0),
            ExpectedItem(395, gain_db=-7.0),
        ),
    ),
)


def voiced(track: ExpectedTrack) -> ExpectedTrack:
    """The track once mixed: voices and tone carry the shared gain and their fades."""
    frames = FADES.get(track.index)
    if frames is None:
        return track
    items = tuple(replace(i, gain_db=VOICE_GAIN, fades=Fades.both(frames)) for i in track.items)
    return replace(track, items=items)


MIXED = tuple(voiced(track) for track in CUT)
MUSIC_TRACK = ExpectedTrack(MUSIC, "music", (ExpectedItem(0, LENGTH, MUSIC_GAIN),))
SCORED = (*MIXED, MUSIC_TRACK)


class ScriptedItem:
    """An item that answers what it is told to, for readings the fake never gives."""

    def __init__(self, kind: str = "audio") -> None:
        self.kind = kind
        self.start: object = 100.0
        self.duration: object = 10.0
        self.properties: object = {"AudioVolume": 0.0}
        self.fades: object = {"FadeIn": 0, "FadeOut": 0}
        self.enabled: object = True
        self.write_answer: object = True
        self.writes = 0

    def GetType(self) -> str:
        return self.kind

    def GetStart(self, subframePrecision: bool = False) -> object:
        return self.start

    def GetDuration(self, subframePrecision: bool = False) -> object:
        return self.duration

    def GetProperties(self) -> object:
        return self.properties

    def GetFades(self) -> object:
        return self.fades

    def GetClipEnabled(self) -> object:
        return self.enabled

    def SetProperties(self, properties: dict[str, object]) -> object:
        return self._write()

    def SetFades(self, fades: dict[str, int]) -> object:
        return self._write()

    def _write(self) -> object:
        self.writes += 1
        if isinstance(self.write_answer, BaseException):
            raise self.write_answer
        return self.write_answer


class ScriptedTimeline:
    """Audio tracks that answer from a table; a track not in it answers None, as Resolve does."""

    def __init__(self, tracks: Mapping[int, Sequence[object]]) -> None:
        self.tracks = tracks
        self.count: object = max(tracks, default=0)
        self.calls: list[str] = []

    def GetItemListInTrack(self, kind: str, index: int) -> Sequence[object] | None:
        self.calls.append(f"items {kind} {index}")
        return self.tracks.get(index)

    def GetTrackCount(self, kind: str) -> object:
        self.calls.append(f"count {kind}")
        return self.count


def new_timeline(rate: float = 30.0) -> FakeTimeline:
    return project_at(rate).pool.CreateEmptyTimeline("audio")


def add_tracks(timeline: FakeTimeline, count: int) -> None:
    while timeline.GetTrackCount("audio") < count:
        timeline.AddTrack("audio", "stereo")


def place(timeline: FakeTimeline, spot: Placed) -> FakeItem:
    first = timeline.GetStartFrame() + spot.start
    last = first + spot.length
    item = FakeItem(timeline, "audio", spot.track, first, last, (0, spot.length), "take.wav")
    if spot.level is not None:
        item.props["AudioVolume"] = spot.level
    timeline.add(item)
    return item


def build_cut(timeline: FakeTimeline) -> None:
    add_tracks(timeline, EFFECTS)
    for spot in CUT_ITEMS:
        place(timeline, spot)


def items_on(timeline: FakeTimeline, track: int) -> list[FakeItem]:
    return timeline.GetItemListInTrack("audio", track)


def listed(timeline: FakeTimeline, *tracks: int) -> list[Any]:
    """The items of the tracks as code typed against Resolve's stubs sees them."""
    return [item for track in tracks for item in items_on(timeline, track)]


def start_of(timeline: FakeTimeline, item: FakeItem) -> int:
    return item.start - timeline.GetStartFrame()


def mix_voices(timeline: FakeTimeline) -> None:
    """What a mix stage leaves on the voices and the tone, written straight into the fake."""
    for track, frames in FADES.items():
        for item in items_on(timeline, track):
            item.props["AudioVolume"] = VOICE_GAIN
            item.fades.update({"FadeIn": frames, "FadeOut": frames})


def add_music(
    timeline: FakeTimeline, gain_db: float = MUSIC_GAIN, start: int = 0, length: int = LENGTH
) -> FakeItem:
    add_tracks(timeline, MUSIC)
    return place(timeline, Placed(MUSIC, start, length, gain_db))


def normalise(timeline: FakeTimeline) -> list[Any]:
    """Runs the normaliser over the voices and the tone the way a mix stage does."""
    group = voice_items(as_api(timeline), [DIALOGUE, TONE])
    assert timeline.NormalizeAudioLevel(as_api(group), NORMALISER_OPTIONS) is True
    return group


def problems_of(
    timeline: FakeTimeline,
    plan: Sequence[ExpectedTrack] = CUT,
    max_tracks: int | None = EFFECTS,
) -> list[str]:
    return audio_problems(as_api(timeline), timeline.GetStartFrame(), plan, max_tracks)


def view_of(timeline: FakeTimeline, reverse: bool = False) -> ScriptedTimeline:
    """The timeline's audio tracks as a table, with each track's items listed backwards if asked."""
    found = {
        number: list(items_on(timeline, number))
        for number in range(1, timeline.GetTrackCount("audio") + 1)
    }
    if reverse:
        found = {number: items[::-1] for number, items in found.items()}
    return ScriptedTimeline(found)


@pytest.fixture
def item() -> FakeItem:
    return place(new_timeline(), Placed(1, 0, 30))


@pytest.fixture
def scripted() -> ScriptedItem:
    return ScriptedItem()


@pytest.fixture(params=RATES, ids=lambda rate: f"{rate:g}fps")
def timeline(request: pytest.FixtureRequest) -> FakeTimeline:
    """The cut as a build stage leaves it, at each frame rate: nothing mixed, no music."""
    made = project_at(request.param).pool.CreateEmptyTimeline("cut")
    build_cut(made)
    return made


@pytest.fixture
def mixed(timeline: FakeTimeline) -> FakeTimeline:
    mix_voices(timeline)
    return timeline


@pytest.fixture
def scored(mixed: FakeTimeline) -> FakeTimeline:
    add_music(mixed)
    return mixed


@pytest.fixture
def voices(mixed: FakeTimeline) -> list[FakeItem]:
    return [*items_on(mixed, DIALOGUE), *items_on(mixed, TONE)]


class TestExpectedItem:
    def test_a_bare_start_checks_nothing_else(self) -> None:
        planned = ExpectedItem(10)
        assert (planned.length, planned.gain_db, planned.fades) == (None, None, None)

    @pytest.mark.parametrize("start", [-1, 1.5, "0", None, True])
    def test_a_start_that_is_no_count_of_frames_is_refused(self, start: object) -> None:
        message = f"ExpectedItem.start must be a whole number, 0 or more, got {start!r}"
        with pytest.raises(ValueError, match=re.escape(message)):
            ExpectedItem(start)  # type: ignore[arg-type]

    @pytest.mark.parametrize("length", [0, -1, 2.5, "9", True])
    def test_a_length_must_be_a_whole_number_of_at_least_one_frame(self, length: object) -> None:
        with pytest.raises(
            ValueError, match=r"ExpectedItem\.length must be a whole number, 1 or more"
        ):
            ExpectedItem(0, length=length)  # type: ignore[arg-type]

    @pytest.mark.parametrize("gain", [math.nan, math.inf, -math.inf, "5", True, [1.0]])
    def test_a_gain_that_is_no_finite_number_is_refused(self, gain: object) -> None:
        message = f"ExpectedItem.gain_db must be a finite number of dB, got {gain!r}"
        with pytest.raises(ValueError, match=re.escape(message)):
            ExpectedItem(0, gain_db=gain)  # type: ignore[arg-type]

    @pytest.mark.parametrize("fades", [2, (2, 2), {"FadeIn": 2}, "2", True])
    def test_fades_must_be_fades(self, fades: object) -> None:
        message = f"ExpectedItem.fades must be Fades, got {fades!r}"
        with pytest.raises(ValueError, match=re.escape(message)):
            ExpectedItem(0, fades=fades)  # type: ignore[arg-type]

    def test_the_edges_of_every_range_are_accepted(self) -> None:
        planned = ExpectedItem(0, length=1, gain_db=0.0, fades=Fades())
        assert (planned.start, planned.length, planned.gain_db, planned.fades) == (
            0,
            1,
            0,
            Fades(0, 0),
        )

    @pytest.mark.parametrize("gain", [-96.5, -0.0, 6, 1e-9])
    def test_any_finite_gain_is_a_gain(self, gain: float) -> None:
        assert ExpectedItem(0, gain_db=gain).gain_db == gain

    def test_a_planned_item_cannot_be_changed_afterwards(self) -> None:
        planned = ExpectedItem(5)
        with pytest.raises(FrozenInstanceError):
            planned.start = 6  # type: ignore[misc]

    def test_a_copy_with_a_new_field_is_checked_again(self) -> None:
        with pytest.raises(ValueError, match=r"ExpectedItem\.fades"):
            replace(ExpectedItem(5), fades=-2)  # type: ignore[arg-type]


class TestExpectedTrack:
    def test_holds_the_index_the_name_and_the_items_it_was_given(self) -> None:
        planned = (ExpectedItem(0), ExpectedItem(9))
        track = ExpectedTrack(3, "effects", planned)
        assert (track.index, track.name, track.items) == (3, "effects", planned)

    @pytest.mark.parametrize("index", [0, -1, 1.0, "1", None, True])
    def test_a_track_number_starts_at_one(self, index: object) -> None:
        with pytest.raises(
            ValueError, match=r"ExpectedTrack\.index must be a whole number, 1 or more"
        ):
            ExpectedTrack(index, "x", ())  # type: ignore[arg-type]

    @pytest.mark.parametrize("name", ["", " ", "\n\t", NO_BREAK_SPACE, None, 3])
    def test_a_track_needs_a_name_for_the_messages(self, name: object) -> None:
        message = f"track 1 needs a name for the messages, got {name!r}"
        with pytest.raises(ValueError, match=re.escape(message)):
            ExpectedTrack(1, name, ())  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "name", ["FX bus 2", "  padded  ", "голос", f"tone{ZERO_WIDTH_SPACE}", f"{NO_BREAK_SPACE}x"]
    )
    def test_a_name_is_kept_exactly_as_given(self, name: str) -> None:
        assert ExpectedTrack(1, name, ()).name == name

    @pytest.mark.parametrize("items", [("a",), (ExpectedItem(0), None), ({"start": 0},)])
    def test_only_expected_items_can_be_listed(self, items: tuple[object, ...]) -> None:
        message = f"track 'x' must list ExpectedItem objects: {items!r}"
        with pytest.raises(ValueError, match=re.escape(message)):
            ExpectedTrack(1, "x", items)  # type: ignore[arg-type]

    def test_two_items_starting_on_one_frame_cannot_both_be_planned(self) -> None:
        items = (ExpectedItem(5), ExpectedItem(9, length=3), ExpectedItem(5, length=2))
        with pytest.raises(ValueError, match="track 'hits' lists two items starting at frame 5"):
            ExpectedTrack(3, "hits", items)

    def test_the_same_frame_on_two_tracks_is_no_clash(self) -> None:
        ExpectedTrack(3, "hits", (ExpectedItem(5),))
        ExpectedTrack(4, "whooshes", (ExpectedItem(5),))

    def test_a_track_may_be_planned_without_items(self) -> None:
        assert ExpectedTrack(2, "silent", ()).items == ()

    def test_items_need_not_come_in_order(self) -> None:
        late_first = (ExpectedItem(90), ExpectedItem(0))
        assert ExpectedTrack(1, "x", late_first).items == late_first

    def test_a_planned_track_cannot_be_changed_afterwards(self) -> None:
        track = ExpectedTrack(1, "x", ())
        with pytest.raises(FrozenInstanceError):
            track.name = "y"  # type: ignore[misc]


class TestVolumeOf:
    def test_is_the_gain_the_item_reports(self, item: FakeItem) -> None:
        item.props["AudioVolume"] = -4.5
        assert volume_of(as_api(item)) == -4.5

    def test_an_item_nobody_touched_reports_zero_dB(self, item: FakeItem) -> None:
        assert volume_of(as_api(item)) == 0.0

    def test_a_whole_number_comes_back_as_a_float(self, item: FakeItem) -> None:
        item.props["AudioVolume"] = 6
        reading = volume_of(as_api(item))
        assert reading == 6.0
        assert isinstance(reading, float)

    @pytest.mark.parametrize(
        "reading",
        [None, "loud", "5.8", [5.8], math.nan, math.inf, -math.inf, True, False],
        ids=repr,
    )
    def test_a_reading_that_is_no_number_is_none(self, item: FakeItem, reading: object) -> None:
        item.props["AudioVolume"] = reading
        assert volume_of(as_api(item)) is None

    @pytest.mark.parametrize("properties", [None, {}, {"Pan": 1.0}], ids=repr)
    def test_properties_without_a_volume_read_as_none(
        self, scripted: ScriptedItem, properties: object
    ) -> None:
        scripted.properties = properties
        assert volume_of(as_api(scripted)) is None


class TestHasVolume:
    @pytest.mark.parametrize(
        ("stored", "matches"),
        [
            (0.0, True),
            (VOLUME_TOLERANCE_DB, True),
            (-VOLUME_TOLERANCE_DB, True),
            (JUST_ABOVE, False),
            (-JUST_ABOVE, False),
            (0.02, False),
        ],
    )
    def test_a_reading_matches_up_to_the_tolerance_and_not_beyond(
        self, item: FakeItem, stored: float, matches: bool
    ) -> None:
        item.props["AudioVolume"] = stored
        assert has_volume(as_api(item), 0.0) is matches

    @pytest.mark.parametrize(
        ("stored", "matches"),
        [
            (5.8, True),
            (5.800000000000001, True),
            (5.805, True),
            (5.795, True),
            (5.815, False),
            (5.785, False),
            (6.8, False),
            (-5.8, False),
        ],
    )
    def test_float_noise_is_no_difference_but_a_hundredth_and_a_half_is(
        self, item: FakeItem, stored: float, matches: bool
    ) -> None:
        # Clear of the 0.01 edge on both sides: the edge itself is pinned at zero dB above.
        item.props["AudioVolume"] = stored
        assert has_volume(as_api(item), 5.8) is matches

    @pytest.mark.parametrize("reading", [None, "loud", math.nan, True], ids=repr)
    def test_a_reading_that_is_no_number_matches_nothing(
        self, item: FakeItem, reading: object
    ) -> None:
        item.props["AudioVolume"] = reading
        assert not has_volume(as_api(item), 0.0)
        assert not has_volume(as_api(item), 1.0)

    @pytest.mark.parametrize("gain", [math.nan, math.inf, "5", None, True])
    def test_a_gain_that_is_no_finite_number_is_refused(self, item: FakeItem, gain: object) -> None:
        with pytest.raises(ValueError, match="gain_db must be a finite number of dB"):
            has_volume(as_api(item), gain)  # type: ignore[arg-type]


class TestFades:
    def test_no_fade_is_the_default_at_both_ends(self) -> None:
        assert (Fades().fade_in, Fades().fade_out) == (0, 0)

    def test_both_gives_the_same_fade_at_each_end(self) -> None:
        assert Fades.both(3) == Fades(3, 3)

    @pytest.mark.parametrize(
        ("fade_in", "fade_out", "name"),
        [
            (-1, 0, "fade_in"),
            (2.0, 0, "fade_in"),
            ("2", 0, "fade_in"),
            (True, 0, "fade_in"),
            (0, -1, "fade_out"),
            (0, 2.5, "fade_out"),
            (0, None, "fade_out"),
        ],
    )
    def test_a_length_that_is_no_count_of_frames_is_refused(
        self, fade_in: object, fade_out: object, name: str
    ) -> None:
        with pytest.raises(ValueError, match=f"{name} must be a whole number, 0 or more"):
            Fades(fade_in, fade_out)  # type: ignore[arg-type]

    def test_fades_cannot_be_changed_afterwards(self) -> None:
        with pytest.raises(FrozenInstanceError):
            Fades().fade_in = 2  # type: ignore[misc]


class TestHasFades:
    @pytest.mark.parametrize("fades", [(3, 3), (6, 0), (0, 2), (2, 9)])
    def test_each_end_must_fade_by_its_own_length(
        self, item: FakeItem, fades: tuple[int, int]
    ) -> None:
        item.fades.update({"FadeIn": fades[0], "FadeOut": fades[1]})
        assert has_fades(as_api(item), Fades(*fades))

    @pytest.mark.parametrize("fades", [(3, 0), (0, 3), (3, 2), (2, 3), (4, 4)])
    def test_another_length_at_either_end_is_no_match(
        self, item: FakeItem, fades: tuple[int, int]
    ) -> None:
        item.fades.update({"FadeIn": fades[0], "FadeOut": fades[1]})
        assert not has_fades(as_api(item), Fades.both(3))

    def test_no_fades_at_all_match_no_fade_and_nothing_else(self, item: FakeItem) -> None:
        assert has_fades(as_api(item), Fades())
        assert not has_fades(as_api(item), Fades(1, 0))

    def test_a_reading_in_floats_matches_the_same_whole_frames(
        self, scripted: ScriptedItem
    ) -> None:
        # Measured: GetFades answers floats (9/9 read back 9.0/9.0).
        scripted.fades = {"FadeIn": 9.0, "FadeOut": 0.0}
        assert has_fades(as_api(scripted), Fades(9, 0))

    @pytest.mark.parametrize("fades", [None, {}, {"FadeIn": 3}, {"FadeOut": 3}], ids=repr)
    def test_a_missing_fade_is_unknown_so_it_matches_no_length(
        self, scripted: ScriptedItem, fades: object
    ) -> None:
        scripted.fades = fades
        assert not has_fades(as_api(scripted), Fades.both(3))
        assert not has_fades(as_api(scripted), Fades())

    @pytest.mark.parametrize("fades", [3, -1, (3, 3), None, True], ids=repr)
    def test_anything_but_fades_is_refused(self, item: FakeItem, fades: object) -> None:
        with pytest.raises(ValueError, match=re.escape(f"fades must be Fades, got {fades!r}")):
            has_fades(as_api(item), fades)  # type: ignore[arg-type]


class TestSetVolume:
    def test_the_gain_is_written_and_read_back(self, item: FakeItem) -> None:
        set_volume(as_api(item), VOICE_GAIN, "voice")
        assert volume_of(as_api(item)) == VOICE_GAIN

    @pytest.mark.parametrize("gain", [-96.0, -0.5, 0.0, 6])
    def test_a_negative_gain_and_zero_are_written_like_any_other(
        self, item: FakeItem, gain: float
    ) -> None:
        item.props["AudioVolume"] = 3.0
        set_volume(as_api(item), gain, "voice")
        assert volume_of(as_api(item)) == gain

    def test_setting_the_same_gain_again_is_harmless(self, item: FakeItem) -> None:
        set_volume(as_api(item), -4.0, "voice")
        set_volume(as_api(item), -4.0, "voice")
        assert volume_of(as_api(item)) == -4.0

    def test_a_refused_write_names_what_was_being_set(self, item: FakeItem) -> None:
        item.refuse.add("AudioVolume")
        with pytest.raises(ResolveError, match="refused to set the volume of the slam"):
            set_volume(as_api(item), -4.0, "the slam")

    @pytest.mark.parametrize("answer", [False, None, 0], ids=repr)
    def test_any_answer_that_is_not_true_is_a_refusal(
        self, scripted: ScriptedItem, answer: object
    ) -> None:
        scripted.write_answer = answer
        with pytest.raises(ResolveError, match="Resolve refused to set the volume of the slam"):
            set_volume(as_api(scripted), -4.0, "the slam")

    def test_a_write_answered_true_that_did_not_stick_is_caught(self, item: FakeItem) -> None:
        item.ignore.add("AudioVolume")
        message = "the slam: volume -3.0 dB was not taken, the item reads 0.0"
        with pytest.raises(ResolveError, match=re.escape(message)):
            set_volume(as_api(item), -3.0, "the slam")

    def test_a_value_that_reads_back_as_no_number_is_reported_as_that(
        self, scripted: ScriptedItem
    ) -> None:
        scripted.properties = None
        with pytest.raises(
            ResolveError, match="the slam: volume -3 dB was not taken, the item reads None"
        ):
            set_volume(as_api(scripted), -3, "the slam")

    def test_a_setter_that_raises_is_a_resolve_error_that_names_the_item_and_keeps_the_cause(
        self, item: FakeItem
    ) -> None:
        item.stale = True
        with pytest.raises(ResolveError) as raised:
            set_volume(as_api(item), -4.0, "the slam")
        cause = raised.value.__cause__
        assert isinstance(cause, StaleHandle)
        assert str(raised.value) == f"Resolve failed to set the volume of the slam: {cause}"

    def test_an_interrupt_is_not_a_failure_of_resolve_and_passes_through(
        self, scripted: ScriptedItem
    ) -> None:
        scripted.write_answer = KeyboardInterrupt()
        with pytest.raises(KeyboardInterrupt):
            set_volume(as_api(scripted), -4.0, "the slam")

    @pytest.mark.parametrize("gain", [math.nan, math.inf, -math.inf, "5.8", None, True])
    def test_a_gain_that_is_no_finite_number_never_reaches_resolve(
        self, scripted: ScriptedItem, gain: object
    ) -> None:
        with pytest.raises(ValueError, match="gain_db must be a finite number of dB"):
            set_volume(as_api(scripted), gain, "voice")  # type: ignore[arg-type]
        assert scripted.writes == 0

    @pytest.mark.parametrize("what", ["", "  ", "\n", None])
    def test_a_blank_description_never_reaches_resolve(
        self, scripted: ScriptedItem, what: object
    ) -> None:
        message = f"what must name the item being set, got {what!r}"
        with pytest.raises(ValueError, match=re.escape(message)):
            set_volume(as_api(scripted), -4.0, what)  # type: ignore[arg-type]
        assert scripted.writes == 0


class TestSetAudioKey:
    @pytest.mark.parametrize(
        ("key", "value"),
        [
            ("AudioPan", -100),
            ("AudioPan", 100),
            ("AudioPitchSemiTones", -24),
            ("AudioPitchCents", 50.5),
        ],
    )
    def test_a_measured_key_is_written_and_read_back(
        self, item: FakeItem, key: str, value: float
    ) -> None:
        set_audio_key(as_api(item), key, value, "voice 1")

        assert item.props[key] == value

    def test_a_key_without_a_range_here_is_refused_before_resolve_is_asked(
        self, item: FakeItem
    ) -> None:
        with pytest.raises(
            ValueError,
            match=r"^set_audio_key sets only \[.*\], not 'AudioVolume'; AudioVolume goes through "
            r"set_volume$",
        ):
            set_audio_key(as_api(item), "AudioVolume", 3, "voice 1")
        assert item.props == {}

    @pytest.mark.parametrize("value", [-100.5, 100.5, math.nan, True])
    def test_a_value_outside_the_stub_range_is_refused(self, item: FakeItem, value: float) -> None:
        with pytest.raises(ValueError, match="AudioPan must be a number from -100 to 100"):
            set_audio_key(as_api(item), "AudioPan", value, "voice 1")

    def test_a_refused_write_names_its_key(self, item: FakeItem) -> None:
        item.refuse.add("AudioPan")
        with pytest.raises(ResolveError, match="refused to set AudioPan of voice 1"):
            set_audio_key(as_api(item), "AudioPan", 50, "voice 1")

    def test_a_write_answered_true_that_did_not_stick_is_caught(self, item: FakeItem) -> None:
        item.ignore.add("AudioPan")
        with pytest.raises(
            ResolveError, match="voice 1: AudioPan 50 was not taken, the item reads None"
        ):
            set_audio_key(as_api(item), "AudioPan", 50, "voice 1")

    def test_a_blank_label_is_refused(self, item: FakeItem) -> None:
        with pytest.raises(ValueError, match="what"):
            set_audio_key(as_api(item), "AudioPan", 50, " ")


class TestSwitchOff:
    def test_the_item_reads_switched_off(self, item: FakeItem) -> None:
        switch_off(as_api(item), "the take's sound")

        assert item.enabled is False

    @pytest.mark.parametrize(("deaf", "answer"), [("refuse", "False"), ("ignore", "True")])
    def test_a_switch_that_does_not_read_back_off_is_an_error(
        self, item: FakeItem, deaf: str, answer: str
    ) -> None:
        getattr(item, deaf).add("Enabled")
        with pytest.raises(ResolveError) as raised:
            switch_off(as_api(item), "the take's sound")
        assert str(raised.value) == (
            f"the take's sound was to be muted: Resolve answered {answer} to switching it off "
            "and reads it as enabled True"
        )


class TestCheckSubtype:
    @pytest.mark.parametrize("subtype", ["mono", "stereo"])
    def test_a_track_that_reads_its_layout_passes(self, subtype: str) -> None:
        timeline = new_timeline()
        timeline.AddTrack("audio", subtype)

        check_subtype(as_api(timeline), timeline.GetTrackCount("audio"), subtype)

    def test_a_track_that_reads_another_layout_is_an_error(self) -> None:
        timeline = new_timeline()
        timeline.AddTrack("audio")
        count = timeline.GetTrackCount("audio")
        with pytest.raises(ResolveError, match=f"A{count} was added as stereo, but Resolve reads"):
            check_subtype(as_api(timeline), count, "stereo")

    @pytest.mark.parametrize(
        ("index", "subtype", "message"),
        [(0, "mono", "audio track number"), (1, "5.1", "subtype must be one of")],
    )
    def test_a_track_number_or_layout_it_cannot_check_is_refused(
        self, index: int, subtype: str, message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            check_subtype(as_api(new_timeline()), index, subtype)


class TestSetFades:
    @pytest.mark.parametrize("fades", [Fades.both(3), Fades(6, 0), Fades(0, 2), Fades(2, 9)])
    def test_each_end_is_written_and_read_back(self, item: FakeItem, fades: Fades) -> None:
        set_fades(as_api(item), fades, "tone")
        assert item.fades == {"FadeIn": fades.fade_in, "FadeOut": fades.fade_out}

    def test_no_fade_clears_the_fades(self, item: FakeItem) -> None:
        item.fades.update({"FadeIn": 3, "FadeOut": 3})
        set_fades(as_api(item), Fades(), "tone")
        assert has_fades(as_api(item), Fades())

    @pytest.mark.parametrize(
        ("fades", "noted"), [(Fades.both(3), False), (Fades(6, 0), False), (Fades(2, 9), True)]
    )
    def test_the_fake_notes_a_fade_on_an_audio_item_that_no_sweep_measured(
        self, item: FakeItem, fades: Fades, noted: bool
    ) -> None:
        set_fades(as_api(item), fades, "tone")
        assert bool(item.untested) is noted

    def test_a_refused_write_names_what_was_being_set(self, item: FakeItem) -> None:
        item.refuse.add("Fades")
        with pytest.raises(ResolveError, match="refused to set the fades of the tone"):
            set_fades(as_api(item), Fades.both(3), "the tone")

    @pytest.mark.parametrize("answer", [False, None, 0], ids=repr)
    def test_any_answer_that_is_not_true_is_a_refusal(
        self, scripted: ScriptedItem, answer: object
    ) -> None:
        scripted.write_answer = answer
        with pytest.raises(ResolveError, match="Resolve refused to set the fades of the tone"):
            set_fades(as_api(scripted), Fades.both(3), "the tone")

    def test_fades_that_were_answered_true_and_lost_are_caught(self, item: FakeItem) -> None:
        item.ignore.add("Fades")
        message = (
            "the tone: fades of 6 frames in and 0 out were not taken, "
            "the item reads {'FadeIn': 0, 'FadeOut': 0}"
        )
        with pytest.raises(ResolveError, match=re.escape(message)):
            set_fades(as_api(item), Fades(6, 0), "the tone")

    def test_one_end_taken_and_the_other_lost_is_caught(self, scripted: ScriptedItem) -> None:
        scripted.fades = {"FadeIn": 6.0, "FadeOut": 1.0}
        with pytest.raises(ResolveError, match=re.escape("the item reads {'FadeIn': 6.0, 'Fad")):
            set_fades(as_api(scripted), Fades(6, 0), "the tone")

    def test_fades_that_read_back_as_nothing_are_reported_as_that(
        self, scripted: ScriptedItem
    ) -> None:
        scripted.fades = None
        with pytest.raises(ResolveError, match=re.escape("were not taken, the item reads {}")):
            set_fades(as_api(scripted), Fades.both(3), "the tone")

    def test_a_setter_that_raises_is_a_resolve_error_that_names_the_item_and_keeps_the_cause(
        self, scripted: ScriptedItem
    ) -> None:
        failure = TypeError("'NoneType' object is not callable")
        scripted.write_answer = failure
        with pytest.raises(ResolveError) as raised:
            set_fades(as_api(scripted), Fades.both(3), "the tone")
        message = "Resolve failed to set the fades of the tone: 'NoneType' object is not callable"
        assert str(raised.value) == message
        assert raised.value.__cause__ is failure

    @pytest.mark.parametrize("fades", [3, -1, (3, 3), {"FadeIn": 3}, None, True], ids=repr)
    def test_anything_but_fades_never_reaches_resolve(
        self, scripted: ScriptedItem, fades: object
    ) -> None:
        with pytest.raises(ValueError, match=re.escape(f"fades must be Fades, got {fades!r}")):
            set_fades(as_api(scripted), fades, "tone")  # type: ignore[arg-type]
        assert scripted.writes == 0

    @pytest.mark.parametrize("what", ["", " \t", None])
    def test_a_blank_description_never_reaches_resolve(
        self, scripted: ScriptedItem, what: object
    ) -> None:
        message = f"what must name the item being set, got {what!r}"
        with pytest.raises(ValueError, match=re.escape(message)):
            set_fades(as_api(scripted), Fades.both(3), what)  # type: ignore[arg-type]
        assert scripted.writes == 0


class TestVoiceItems:
    def test_are_the_items_of_the_given_tracks_in_that_order_and_nothing_else(
        self, timeline: FakeTimeline
    ) -> None:
        found = voice_items(as_api(timeline), [DIALOGUE, TONE])
        assert found == listed(timeline, DIALOGUE, TONE)

    def test_the_order_of_the_tracks_is_the_order_of_the_items(
        self, timeline: FakeTimeline
    ) -> None:
        found = voice_items(as_api(timeline), [TONE, DIALOGUE])
        assert found == listed(timeline, TONE, DIALOGUE)

    def test_leave_out_the_effects(self, timeline: FakeTimeline) -> None:
        effects = items_on(timeline, EFFECTS)
        assert effects
        assert not set(map(id, effects)) & set(
            map(id, voice_items(as_api(timeline), [DIALOGUE, TONE]))
        )

    def test_one_track_is_enough(self, timeline: FakeTimeline) -> None:
        assert voice_items(as_api(timeline), (TONE,)) == listed(timeline, TONE)

    def test_a_track_the_timeline_does_not_have_adds_nothing(self, timeline: FakeTimeline) -> None:
        assert timeline.GetItemListInTrack("audio", 9) is None
        assert voice_items(as_api(timeline), [9, TONE]) == listed(timeline, TONE)

    def test_transitions_on_a_track_are_not_voices(self) -> None:
        first, cross, second = ScriptedItem(), ScriptedItem("transition"), ScriptedItem()
        table = ScriptedTimeline({1: [first, cross, second]})
        assert voice_items(as_api(table), [1]) == as_api([first, second])

    def test_no_track_numbers_are_refused(self, timeline: FakeTimeline) -> None:
        with pytest.raises(ValueError, match="needs at least one audio track number"):
            voice_items(as_api(timeline), [])

    @pytest.mark.parametrize("number", [0, -1, 1.0, "1", None, True])
    def test_a_track_number_is_a_whole_number_from_one(
        self, timeline: FakeTimeline, number: object
    ) -> None:
        with pytest.raises(
            ValueError, match="an audio track number must be a whole number, 1 or more"
        ):
            voice_items(as_api(timeline), [DIALOGUE, number])  # type: ignore[list-item]

    def test_a_track_listed_twice_would_count_its_items_twice_and_is_refused(
        self, timeline: FakeTimeline
    ) -> None:
        with pytest.raises(ValueError, match=r"audio track number 2 is listed twice: \[2, 1, 2\]"):
            voice_items(as_api(timeline), [TONE, DIALOGUE, TONE])

    def test_nothing_is_read_from_resolve_when_the_numbers_are_refused(self) -> None:
        table = ScriptedTimeline({1: []})
        with pytest.raises(ValueError, match="listed twice"):
            voice_items(as_api(table), [1, 1])
        assert table.calls == []


class TestSharedGain:
    @staticmethod
    def gain_of(items: Sequence[FakeItem]) -> float:
        return shared_gain([as_api(item) for item in items])

    def test_is_the_one_gain_the_items_carry(self, voices: list[FakeItem]) -> None:
        assert self.gain_of(voices) == VOICE_GAIN

    def test_one_item_is_enough(self, voices: list[FakeItem]) -> None:
        assert self.gain_of(voices[:1]) == VOICE_GAIN

    def test_a_negative_gain_is_a_gain_too(self, voices: list[FakeItem]) -> None:
        for item in voices:
            item.props["AudioVolume"] = -3.0
        assert self.gain_of(voices) == -3.0

    def test_float_noise_between_items_is_one_gain_and_the_first_is_taken(
        self, voices: list[FakeItem]
    ) -> None:
        voices[-1].props["AudioVolume"] = VOICE_GAIN + 0.005
        assert self.gain_of(voices) == VOICE_GAIN

    def test_the_first_item_decides_which_of_two_close_gains_is_returned(
        self, voices: list[FakeItem]
    ) -> None:
        voices[0].props["AudioVolume"] = VOICE_GAIN + 0.005
        assert self.gain_of(voices) == VOICE_GAIN + 0.005

    def test_items_further_apart_than_that_are_named_with_the_spread(
        self, voices: list[FakeItem]
    ) -> None:
        voices[-1].props["AudioVolume"] = VOICE_GAIN + 0.2
        message = "the normaliser gave the items different gains, +5.80 to +6.00 dB"
        with pytest.raises(ResolveError, match=re.escape(message)):
            self.gain_of(voices)

    @pytest.mark.parametrize("odd", range(4))
    @pytest.mark.parametrize("offset", [0.2, -0.2])
    def test_the_odd_one_out_is_found_wherever_it_stands_and_whichever_way_it_differs(
        self, voices: list[FakeItem], odd: int, offset: float
    ) -> None:
        voices[odd].props["AudioVolume"] = VOICE_GAIN + offset
        low, high = sorted((VOICE_GAIN, VOICE_GAIN + offset))
        message = f"different gains, {low:+.2f} to {high:+.2f} dB"
        with pytest.raises(ResolveError, match=re.escape(message)):
            self.gain_of(voices)

    def test_a_spread_of_exactly_the_tolerance_is_still_one_gain(
        self, voices: list[FakeItem]
    ) -> None:
        voices[0].props["AudioVolume"] = -0.02
        voices[1].props["AudioVolume"] = -0.02 + VOLUME_TOLERANCE_DB
        for item in voices[2:]:
            item.props["AudioVolume"] = -0.02
        assert self.gain_of(voices) == -0.02

    def test_a_spread_just_above_the_tolerance_is_two_gains(self, voices: list[FakeItem]) -> None:
        for item in voices:
            item.props["AudioVolume"] = -0.02
        voices[1].props["AudioVolume"] = -0.02 + JUST_ABOVE
        with pytest.raises(ResolveError, match="different gains"):
            self.gain_of(voices)

    @pytest.mark.parametrize("reading", ["loud", None, math.nan, math.inf, True], ids=repr)
    def test_an_item_with_no_readable_gain_is_named(
        self, voices: list[FakeItem], reading: object
    ) -> None:
        voices[0].props["AudioVolume"] = reading
        with pytest.raises(ResolveError, match="without a readable gain"):
            self.gain_of(voices)

    def test_a_single_unreadable_item_is_no_gain(self, voices: list[FakeItem]) -> None:
        voices[0].props["AudioVolume"] = None
        with pytest.raises(ResolveError, match="without a readable gain"):
            self.gain_of(voices[:1])

    @pytest.mark.parametrize("unchanged", [0.0, -0.0, 0.005, -0.005, 1e-9, VOLUME_TOLERANCE_DB])
    def test_items_still_at_zero_mean_the_normaliser_did_nothing(
        self, voices: list[FakeItem], unchanged: float
    ) -> None:
        for item in voices:
            item.props["AudioVolume"] = unchanged
        with pytest.raises(ResolveError, match="changed nothing: the items still read 0 dB"):
            self.gain_of(voices)

    def test_a_single_item_at_zero_means_the_normaliser_did_nothing(
        self, voices: list[FakeItem]
    ) -> None:
        voices[0].props["AudioVolume"] = 0.0
        with pytest.raises(ResolveError, match="changed nothing"):
            self.gain_of(voices[:1])

    @pytest.mark.parametrize("gain", [0.02, -0.02, JUST_ABOVE, -JUST_ABOVE])
    def test_a_gain_just_beyond_the_zero_tolerance_is_a_gain(
        self, voices: list[FakeItem], gain: float
    ) -> None:
        for item in voices:
            item.props["AudioVolume"] = gain
        assert self.gain_of(voices) == gain

    def test_no_items_have_no_gain(self) -> None:
        with pytest.raises(ResolveError, match="no items to read a gain from"):
            shared_gain([])

    def test_a_tuple_of_items_serves_as_well_as_a_list(self, voices: list[FakeItem]) -> None:
        assert shared_gain(tuple(as_api(item) for item in voices)) == VOICE_GAIN

    def test_is_what_the_normaliser_left_when_it_ran_on_the_open_timeline(
        self, timeline: FakeTimeline
    ) -> None:
        group = normalise(timeline)
        assert shared_gain(group) == timeline.project.normalise_gain

    def test_says_the_normaliser_changed_nothing_on_a_timeline_that_is_not_open(
        self, timeline: FakeTimeline
    ) -> None:
        timeline.project.pool.CreateEmptyTimeline("another")
        group = normalise(timeline)
        with pytest.raises(ResolveError, match=r"changed nothing: .*not open"):
            shared_gain(group)


class TestAuditOfACut:
    def test_a_cut_built_to_the_plan_has_no_problems(self, timeline: FakeTimeline) -> None:
        assert problems_of(timeline) == []

    @pytest.mark.parametrize("track", CUT, ids=lambda track: track.name)
    def test_an_item_that_moved_names_its_track(
        self, timeline: FakeTimeline, track: ExpectedTrack
    ) -> None:
        item = items_on(timeline, track.index)[0]
        item.start += 1
        item.end += 1
        assert problems_of(timeline) == [f"{track.name} items differ from the plan"]

    @pytest.mark.parametrize("track", CUT, ids=lambda track: track.name)
    def test_a_missing_item_names_its_track(
        self, timeline: FakeTimeline, track: ExpectedTrack
    ) -> None:
        timeline.items.remove(items_on(timeline, track.index)[-1])
        assert problems_of(timeline) == [f"{track.name} items differ from the plan"]

    @pytest.mark.parametrize("track", CUT, ids=lambda track: track.name)
    def test_an_extra_item_names_its_track(
        self, timeline: FakeTimeline, track: ExpectedTrack
    ) -> None:
        last = items_on(timeline, track.index)[-1]
        place(timeline, Placed(track.index, start_of(timeline, last) + 100, 10))
        assert problems_of(timeline) == [f"{track.name} items differ from the plan"]

    @pytest.mark.parametrize(("track", "which"), [(DIALOGUE, 1), (TONE, 0)])
    def test_a_voice_or_tone_item_of_the_wrong_length_is_named_with_its_start(
        self, timeline: FakeTimeline, track: int, which: int
    ) -> None:
        item = items_on(timeline, track)[which]
        start = start_of(timeline, item)
        item.end -= 1
        name = {DIALOGUE: "dialogue", TONE: "tone"}[track]
        assert problems_of(timeline) == [f"{name} item at {start} length"]

    def test_an_item_one_frame_too_long_is_named_too(self, timeline: FakeTimeline) -> None:
        items_on(timeline, DIALOGUE)[0].end += 1
        assert problems_of(timeline) == ["dialogue item at 0 length"]

    def test_the_problems_of_one_track_run_from_its_first_item_to_its_last(
        self, timeline: FakeTimeline
    ) -> None:
        first, _, last = items_on(timeline, DIALOGUE)
        first.end -= 1
        last.end -= 1
        assert problems_of(timeline) == ["dialogue item at 0 length", "dialogue item at 260 length"]

    def test_an_effect_keeps_the_length_of_its_file_and_the_plan_does_not_dictate_it(
        self, timeline: FakeTimeline
    ) -> None:
        items_on(timeline, EFFECTS)[0].end += 7
        assert problems_of(timeline) == []

    def test_an_effect_with_the_wrong_level_is_named_with_its_start(
        self, timeline: FakeTimeline
    ) -> None:
        items_on(timeline, EFFECTS)[1].props["AudioVolume"] = -3.0
        assert problems_of(timeline) == ["effects item at 118 volume"]

    @pytest.mark.parametrize("reading", [None, "loud", math.nan], ids=repr)
    def test_an_effect_whose_level_is_no_number_has_the_wrong_level(
        self, timeline: FakeTimeline, reading: object
    ) -> None:
        items_on(timeline, EFFECTS)[0].props["AudioVolume"] = reading
        assert problems_of(timeline) == ["effects item at 9 volume"]

    def test_the_voices_are_not_held_to_a_level_before_the_mix(
        self, timeline: FakeTimeline
    ) -> None:
        for item in items_on(timeline, DIALOGUE):
            item.props["AudioVolume"] = VOICE_GAIN
        assert problems_of(timeline) == []

    def test_an_item_with_several_things_wrong_lists_them_in_a_fixed_order(
        self, mixed: FakeTimeline
    ) -> None:
        item = items_on(mixed, DIALOGUE)[1]
        item.end -= 2
        item.props["AudioVolume"] = 0.0
        item.fades.update({"FadeIn": 0})
        assert problems_of(mixed, MIXED) == [
            "dialogue item at 120 length",
            "dialogue item at 120 volume",
            "dialogue item at 120 fades",
        ]


class TestAuditOfAMix:
    def test_a_mixed_timeline_without_music_has_no_problems(self, mixed: FakeTimeline) -> None:
        assert problems_of(mixed, MIXED) == []

    def test_a_voice_off_the_shared_gain_is_named(self, mixed: FakeTimeline) -> None:
        items_on(mixed, DIALOGUE)[2].props["AudioVolume"] = VOICE_GAIN - 1
        assert problems_of(mixed, MIXED) == ["dialogue item at 260 volume"]

    def test_room_tone_off_the_shared_gain_is_named(self, mixed: FakeTimeline) -> None:
        items_on(mixed, TONE)[0].props["AudioVolume"] = 0.0
        assert problems_of(mixed, MIXED) == ["tone item at 210 volume"]

    @pytest.mark.parametrize(
        ("track", "name", "start"), [(DIALOGUE, "dialogue", 0), (TONE, "tone", 210)]
    )
    def test_an_item_without_its_fades_is_named(
        self, mixed: FakeTimeline, track: int, name: str, start: int
    ) -> None:
        items_on(mixed, track)[0].fades.update({"FadeIn": 0, "FadeOut": 0})
        assert problems_of(mixed, MIXED) == [f"{name} item at {start} fades"]

    @pytest.mark.parametrize("side", ["FadeIn", "FadeOut"])
    def test_an_item_with_only_one_fade_missing_is_named(
        self, mixed: FakeTimeline, side: str
    ) -> None:
        items_on(mixed, DIALOGUE)[1].fades[side] = 0
        assert problems_of(mixed, MIXED) == ["dialogue item at 120 fades"]

    def test_the_voices_and_the_tone_have_fades_of_their_own_length(
        self, mixed: FakeTimeline
    ) -> None:
        items_on(mixed, DIALOGUE)[0].fades.update({"FadeIn": 3, "FadeOut": 3})
        assert problems_of(mixed, MIXED) == ["dialogue item at 0 fades"]

    def test_effects_are_not_expected_to_fade(self, mixed: FakeTimeline) -> None:
        assert all(
            not item.fades["FadeIn"] and not item.fades["FadeOut"]
            for item in items_on(mixed, EFFECTS)
        )
        assert problems_of(mixed, MIXED) == []

    def test_an_effect_that_does_fade_is_not_held_against_it(self, mixed: FakeTimeline) -> None:
        items_on(mixed, EFFECTS)[0].fades.update({"FadeIn": 4, "FadeOut": 4})
        assert problems_of(mixed, MIXED) == []

    def test_an_unmixed_timeline_fails_the_mix_audit_everywhere_the_mix_works(
        self, timeline: FakeTimeline
    ) -> None:
        voices = len(items_on(timeline, DIALOGUE)) + len(items_on(timeline, TONE))
        found = problems_of(timeline, MIXED)
        assert len(found) == 2 * voices
        assert "dialogue item at 0 volume" in found
        assert "tone item at 210 fades" in found

    def test_items_planned_with_no_fade_must_have_no_fades(self, mixed: FakeTimeline) -> None:
        bare = (replace(MIXED[2], items=tuple(replace(i, fades=Fades()) for i in MIXED[2].items)),)
        assert problems_of(mixed, bare, max_tracks=None) == []
        items_on(mixed, EFFECTS)[0].fades.update({"FadeIn": 1})
        assert problems_of(mixed, bare, max_tracks=None) == ["effects item at 9 fades"]


class TestAuditOfAnAddedTrack:
    """The music of the example sits on the one track the cut has no use for."""

    def test_a_timeline_with_music_and_a_mix_has_no_problems(self, scored: FakeTimeline) -> None:
        assert problems_of(scored, SCORED, max_tracks=MUSIC) == []

    def test_a_track_on_a_timeline_that_should_have_none_is_named(
        self, timeline: FakeTimeline
    ) -> None:
        timeline.AddTrack("audio", "stereo")
        assert problems_of(timeline) == ["audio tracks above 3 exist, the timeline has 4"]

    def test_music_where_none_was_meant_is_named(self, scored: FakeTimeline) -> None:
        assert problems_of(scored, MIXED) == ["audio tracks above 3 exist, the timeline has 4"]

    def test_the_limit_counts_every_track_above_it(self, scored: FakeTimeline) -> None:
        scored.AddTrack("audio", "stereo")
        assert problems_of(scored, SCORED, max_tracks=MUSIC) == [
            "audio tracks above 4 exist, the timeline has 5"
        ]

    def test_exactly_as_many_tracks_as_the_limit_is_fine(self, timeline: FakeTimeline) -> None:
        assert timeline.GetTrackCount("audio") == EFFECTS
        assert problems_of(timeline, max_tracks=EFFECTS) == []

    def test_without_a_limit_a_track_the_plan_does_not_list_goes_unread(
        self, scored: FakeTimeline
    ) -> None:
        assert problems_of(scored, MIXED, max_tracks=None) == []

    def test_a_limit_of_zero_means_no_audio_tracks_at_all(self, timeline: FakeTimeline) -> None:
        assert problems_of(timeline, [], max_tracks=0) == [
            "audio tracks above 0 exist, the timeline has 3"
        ]

    def test_a_limit_alone_is_an_audit(self, timeline: FakeTimeline) -> None:
        assert problems_of(timeline, [], max_tracks=EFFECTS) == []

    def test_music_that_is_missing_is_named(self, mixed: FakeTimeline) -> None:
        assert problems_of(mixed, SCORED, max_tracks=MUSIC) == ["music items differ from the plan"]

    def test_an_empty_music_track_is_named(self, mixed: FakeTimeline) -> None:
        mixed.AddTrack("audio", "stereo")
        assert problems_of(mixed, SCORED, max_tracks=MUSIC) == ["music items differ from the plan"]

    def test_two_music_items_are_named(self, scored: FakeTimeline) -> None:
        add_music(scored, start=LENGTH + 10, length=5)
        assert problems_of(scored, SCORED, max_tracks=MUSIC) == ["music items differ from the plan"]

    @pytest.mark.parametrize("start", [3, -3])
    def test_music_that_starts_late_or_early_is_named(
        self, mixed: FakeTimeline, start: int
    ) -> None:
        add_music(mixed, start=start)
        assert problems_of(mixed, SCORED, max_tracks=MUSIC) == ["music items differ from the plan"]

    def test_music_of_the_wrong_length_is_named(self, mixed: FakeTimeline) -> None:
        add_music(mixed, length=LENGTH - 1)
        assert problems_of(mixed, SCORED, max_tracks=MUSIC) == ["music item at 0 length"]

    def test_music_at_the_wrong_level_is_named(self, mixed: FakeTimeline) -> None:
        add_music(mixed, gain_db=MUSIC_GAIN + 3)
        assert problems_of(mixed, SCORED, max_tracks=MUSIC) == ["music item at 0 volume"]

    def test_everything_wrong_at_once_is_listed_together_in_the_order_of_the_plan(
        self, scored: FakeTimeline
    ) -> None:
        items_on(scored, EFFECTS)[0].props["AudioVolume"] = 0.0
        items_on(scored, DIALOGUE)[0].props["AudioVolume"] = 0.0
        items_on(scored, TONE)[0].fades.update({"FadeIn": 0})
        items_on(scored, MUSIC)[0].props["AudioVolume"] = 0.0
        scored.AddTrack("audio", "stereo")
        assert problems_of(scored, SCORED, max_tracks=MUSIC) == [
            "dialogue item at 0 volume",
            "tone item at 210 fades",
            "effects item at 9 volume",
            "music item at 0 volume",
            "audio tracks above 4 exist, the timeline has 5",
        ]


class TestAuditOfAwkwardTimelines:
    def test_the_track_with_the_right_count_but_an_item_a_frame_early_differs(
        self, timeline: FakeTimeline
    ) -> None:
        item = items_on(timeline, DIALOGUE)[1]
        item.start -= 1
        item.end -= 1
        assert len(items_on(timeline, DIALOGUE)) == len(CUT[0].items)
        assert problems_of(timeline) == ["dialogue items differ from the plan"]

    def test_an_item_that_starts_early_and_keeps_its_end_differs_too(
        self, timeline: FakeTimeline
    ) -> None:
        items_on(timeline, TONE)[0].start -= 1
        assert problems_of(timeline) == ["tone items differ from the plan"]

    def test_two_items_starting_on_one_frame_differ_from_one(self, timeline: FakeTimeline) -> None:
        place(timeline, Placed(DIALOGUE, 120, 40))
        assert problems_of(timeline) == ["dialogue items differ from the plan"]

    def test_two_items_on_one_frame_cannot_stand_in_for_two_planned_apart(
        self, timeline: FakeTimeline
    ) -> None:
        last = items_on(timeline, DIALOGUE)[-1]
        timeline.items.remove(last)
        place(timeline, Placed(DIALOGUE, 120, 150))
        assert len(items_on(timeline, DIALOGUE)) == len(CUT[0].items)
        assert problems_of(timeline) == ["dialogue items differ from the plan"]

    def test_items_listed_out_of_order_are_matched_by_where_they_start(
        self, timeline: FakeTimeline
    ) -> None:
        backwards = view_of(timeline, reverse=True)
        assert audio_problems(as_api(backwards), timeline.GetStartFrame(), CUT, EFFECTS) == []

    def test_items_listed_out_of_order_are_still_judged_one_by_one(
        self, timeline: FakeTimeline
    ) -> None:
        items_on(timeline, EFFECTS)[1].props["AudioVolume"] = 0.0
        backwards = view_of(timeline, reverse=True)
        found = audio_problems(as_api(backwards), timeline.GetStartFrame(), CUT, EFFECTS)
        assert found == ["effects item at 118 volume"]

    def test_a_plan_whose_items_are_not_in_order_is_the_same_plan(
        self, timeline: FakeTimeline
    ) -> None:
        scrambled = replace(CUT[0], items=CUT[0].items[::-1])
        items_on(timeline, DIALOGUE)[1].end -= 1
        assert problems_of(timeline, [scrambled], max_tracks=None) == [
            "dialogue item at 120 length"
        ]

    def test_a_track_that_does_not_exist_holds_no_items(self, timeline: FakeTimeline) -> None:
        assert timeline.GetItemListInTrack("audio", 7) is None
        ghost = ExpectedTrack(7, "ghost", (ExpectedItem(0),))
        assert problems_of(timeline, [ghost], max_tracks=None) == [
            "ghost items differ from the plan"
        ]

    def test_a_track_that_does_not_exist_satisfies_a_plan_without_items(
        self, timeline: FakeTimeline
    ) -> None:
        assert problems_of(timeline, [ExpectedTrack(7, "ghost", ())], max_tracks=None) == []

    def test_a_track_planned_empty_that_has_items_differs(self, timeline: FakeTimeline) -> None:
        bare = ExpectedTrack(DIALOGUE, "dialogue", ())
        assert problems_of(timeline, [bare], max_tracks=None) == [
            "dialogue items differ from the plan"
        ]

    def test_a_track_planned_empty_and_empty_is_fine(self, timeline: FakeTimeline) -> None:
        add_tracks(timeline, MUSIC)
        spare = ExpectedTrack(MUSIC, "spare", ())
        assert problems_of(timeline, [spare], max_tracks=None) == []

    def test_the_track_name_is_used_exactly_as_given(self, timeline: FakeTimeline) -> None:
        shouting = replace(CUT[1], name="Room Tone #2")
        items_on(timeline, TONE)[0].end += 3
        assert problems_of(timeline, [shouting], max_tracks=None) == [
            "Room Tone #2 item at 210 length"
        ]

    def test_transitions_between_clips_are_not_items_of_the_plan(
        self, timeline: FakeTimeline
    ) -> None:
        crossfade = ScriptedItem("transition")
        table = view_of(timeline)
        table.tracks = {n: [*items, crossfade] for n, items in table.tracks.items()}
        assert audio_problems(as_api(table), timeline.GetStartFrame(), CUT, EFFECTS) == []

    def test_the_audit_changes_nothing_on_the_timeline(self, mixed: FakeTimeline) -> None:
        def facts() -> list[tuple[int, int, int, dict[str, object], dict[str, int]]]:
            return [(i.track, i.start, i.end, dict(i.props), dict(i.fades)) for i in mixed.items]

        before = facts()
        items_on(mixed, DIALOGUE)[0].props["AudioVolume"] = 1.0
        drifted = facts()
        assert problems_of(mixed, MIXED)
        assert facts() == drifted != before

    def test_auditing_twice_gives_the_same_answer(self, mixed: FakeTimeline) -> None:
        items_on(mixed, TONE)[0].fades.update({"FadeOut": 0})
        assert problems_of(mixed, MIXED) == problems_of(mixed, MIXED) == ["tone item at 210 fades"]

    def test_the_problems_follow_the_order_of_the_tracks_in_the_plan(
        self, timeline: FakeTimeline
    ) -> None:
        items_on(timeline, DIALOGUE)[0].end -= 1
        items_on(timeline, EFFECTS)[0].props["AudioVolume"] = 0.0
        forwards = problems_of(timeline)
        backwards = problems_of(timeline, CUT[::-1])
        assert forwards == ["dialogue item at 0 length", "effects item at 9 volume"]
        assert backwards == forwards[::-1]


class TestAuditOfReadingsResolveGaveUp:
    @pytest.mark.parametrize("start", [None, "12", math.nan, math.inf, True, 100.5], ids=repr)
    def test_a_start_that_is_no_frame_is_a_resolve_error_not_a_type_error(
        self, scripted: ScriptedItem, start: object
    ) -> None:
        scripted.start = start
        table = ScriptedTimeline({1: [scripted]})
        planned = [ExpectedTrack(1, "dialogue", (ExpectedItem(0),))]
        message = f"Resolve reported {start!r} for the start of an item on audio track 1 (dialogue)"
        with pytest.raises(ResolveError, match=re.escape(message)):
            audio_problems(as_api(table), 0, planned)

    @pytest.mark.parametrize("duration", [None, "10", math.nan, 10.5], ids=repr)
    def test_a_length_that_is_no_frame_count_is_a_resolve_error_when_the_plan_asks_for_it(
        self, scripted: ScriptedItem, duration: object
    ) -> None:
        scripted.start = 5.0
        scripted.duration = duration
        table = ScriptedTimeline({1: [scripted]})
        planned = [ExpectedTrack(1, "dialogue", (ExpectedItem(5, length=10),))]
        with pytest.raises(ResolveError, match="for the length of dialogue item at 5"):
            audio_problems(as_api(table), 0, planned)

    @pytest.mark.parametrize("start", [100, 100.0], ids=repr)
    def test_a_start_read_as_a_whole_number_of_either_type_is_a_frame(
        self, scripted: ScriptedItem, start: object
    ) -> None:
        scripted.start = start
        table = ScriptedTimeline({1: [scripted]})
        planned = [ExpectedTrack(1, "dialogue", (ExpectedItem(100),))]
        assert audio_problems(as_api(table), 0, planned) == []

    def test_a_length_nobody_asked_for_is_not_read(self, scripted: ScriptedItem) -> None:
        scripted.duration = None
        table = ScriptedTimeline({1: [scripted]})
        planned = [ExpectedTrack(1, "dialogue", (ExpectedItem(100),))]
        assert audio_problems(as_api(table), 0, planned) == []

    def test_a_volume_and_fades_that_read_as_nothing_are_problems_not_errors(
        self, scripted: ScriptedItem
    ) -> None:
        scripted.properties = None
        scripted.fades = None
        table = ScriptedTimeline({1: [scripted]})
        planned = [ExpectedTrack(1, "dialogue", (ExpectedItem(100, gain_db=0.0, fades=Fades()),))]
        assert audio_problems(as_api(table), 0, planned) == [
            "dialogue item at 100 volume",
            "dialogue item at 100 fades",
        ]

    @pytest.mark.parametrize(
        ("muted", "enabled", "found"),
        [
            pytest.param(False, True, [], id="plays-as-planned"),
            pytest.param(False, None, [], id="plays-unread"),
            pytest.param(False, False, ["is switched off, the plan plays it"], id="switched-off"),
            pytest.param(True, False, [], id="muted-as-planned"),
            pytest.param(True, True, ["plays, the plan mutes it"], id="plays-where-muted"),
            pytest.param(True, None, ["plays, the plan mutes it"], id="muted-unread"),
        ],
    )
    def test_only_a_reading_of_false_proves_an_item_switched_off(
        self, scripted: ScriptedItem, muted: bool, enabled: object, found: list[str]
    ) -> None:
        scripted.enabled = enabled
        planned = [ExpectedTrack(1, "dialogue", (ExpectedItem(100, muted=muted),))]

        problems = audio_problems(as_api(ScriptedTimeline({1: [scripted]})), 0, planned)

        assert problems == [f"dialogue item at 100 {each}" for each in found]

    @pytest.mark.parametrize("count", [None, "2", 2.5], ids=repr)
    def test_a_track_count_that_is_no_count_is_a_resolve_error_when_a_limit_is_set(
        self, count: object
    ) -> None:
        table = ScriptedTimeline({})
        table.count = count
        message = f"Resolve reported {count!r} for the number of audio tracks"
        with pytest.raises(ResolveError, match=re.escape(message)):
            audio_problems(as_api(table), 0, [], max_tracks=2)

    def test_the_track_count_is_not_read_when_no_limit_is_set(self) -> None:
        table = ScriptedTimeline({1: []})
        table.count = None
        assert audio_problems(as_api(table), 0, [ExpectedTrack(1, "dialogue", ())]) == []
        assert table.calls == ["items audio 1"]


class TestAuditOrigin:
    @pytest.mark.parametrize(
        ("rate", "origin"),
        [(24.0, 86400), (25.0, 90000), (30.0, 108000), (23.976, 86400), (29.97, 108000)],
    )
    def test_the_origin_is_where_the_timeline_starts_at_its_frame_rate(
        self, rate: float, origin: int
    ) -> None:
        made = new_timeline(rate)
        build_cut(made)
        assert made.GetStartFrame() == origin
        assert audio_problems(as_api(made), origin, CUT, EFFECTS) == []

    @pytest.mark.parametrize("wrong", [86400, 108000, 0])
    def test_the_origin_of_another_frame_rate_makes_every_track_differ(self, wrong: int) -> None:
        made = new_timeline(25.0)
        build_cut(made)
        found = audio_problems(as_api(made), wrong, CUT, EFFECTS)
        assert found == [f"{track.name} items differ from the plan" for track in CUT]

    @pytest.mark.parametrize("shift", [-1, 1])
    def test_an_origin_one_frame_off_makes_every_track_differ(
        self, timeline: FakeTimeline, shift: int
    ) -> None:
        found = audio_problems(as_api(timeline), timeline.GetStartFrame() + shift, CUT, EFFECTS)
        assert found == [f"{track.name} items differ from the plan" for track in CUT]

    def test_an_item_before_the_origin_is_never_mistaken_for_one_at_the_start(
        self, timeline: FakeTimeline
    ) -> None:
        item = items_on(timeline, DIALOGUE)[0]
        item.start -= 120
        item.end -= 120
        assert problems_of(timeline) == ["dialogue items differ from the plan"]


class TestAuditInputs:
    @pytest.fixture
    def table(self) -> ScriptedTimeline:
        return ScriptedTimeline({1: []})

    @pytest.mark.parametrize("origin", [-1, 1.5, "0", None, True])
    def test_an_origin_that_is_no_frame_is_refused(
        self, table: ScriptedTimeline, origin: object
    ) -> None:
        with pytest.raises(ValueError, match="origin must be a whole number, 0 or more"):
            audio_problems(as_api(table), origin, CUT)  # type: ignore[arg-type]

    @pytest.mark.parametrize("limit", [-1, 2.5, "3", True])
    def test_a_limit_that_is_no_count_of_tracks_is_refused(
        self, table: ScriptedTimeline, limit: object
    ) -> None:
        with pytest.raises(ValueError, match="max_tracks must be a whole number, 0 or more"):
            audio_problems(as_api(table), 0, CUT, max_tracks=limit)  # type: ignore[arg-type]

    def test_an_audit_that_would_check_nothing_is_refused(self, table: ScriptedTimeline) -> None:
        with pytest.raises(ValueError, match="checks nothing"):
            audio_problems(as_api(table), 0, [])

    def test_a_track_listed_twice_is_refused_by_its_number(self, table: ScriptedTimeline) -> None:
        again = ExpectedTrack(DIALOGUE, "dialogue again", ())
        with pytest.raises(
            ValueError, match="audio track 1 is listed twice in the expected tracks"
        ):
            audio_problems(as_api(table), 0, [CUT[0], CUT[1], again])

    def test_a_track_above_the_limit_is_refused_by_its_name(self, table: ScriptedTimeline) -> None:
        with pytest.raises(
            ValueError, match="track 'effects' is audio track 3, above max_tracks 2"
        ):
            audio_problems(as_api(table), 0, CUT, max_tracks=2)

    def test_a_limit_of_zero_refuses_every_planned_track(self, table: ScriptedTimeline) -> None:
        with pytest.raises(
            ValueError, match="track 'dialogue' is audio track 1, above max_tracks 0"
        ):
            audio_problems(as_api(table), 0, [CUT[0]], max_tracks=0)

    def test_a_track_at_the_limit_is_accepted(self, table: ScriptedTimeline) -> None:
        assert audio_problems(as_api(table), 0, [ExpectedTrack(1, "only", ())], max_tracks=1) == []

    def test_nothing_is_read_from_resolve_when_the_inputs_are_refused(
        self, table: ScriptedTimeline
    ) -> None:
        with pytest.raises(ValueError, match="listed twice"):
            audio_problems(as_api(table), 0, [CUT[0], CUT[0]], max_tracks=3)
        assert table.calls == []


class TestLogging:
    def test_a_clean_audit_is_logged_as_information(
        self, timeline: FakeTimeline, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger=LOGGER)
        problems_of(timeline)
        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (logging.INFO, "audio audit of 3 expected track(s) found no problems")
        ]

    def test_problems_are_logged_as_a_warning_with_every_message(
        self, timeline: FakeTimeline, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger=LOGGER)
        items_on(timeline, DIALOGUE)[0].end -= 1
        items_on(timeline, EFFECTS)[0].props["AudioVolume"] = 0.0
        problems_of(timeline)
        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (
                logging.WARNING,
                "audio audit found 2 problem(s): "
                "dialogue item at 0 length; effects item at 9 volume",
            )
        ]

    def test_a_setter_that_raises_is_logged_as_an_error(
        self, item: FakeItem, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger=LOGGER)
        item.stale = True
        with pytest.raises(ResolveError):
            set_volume(as_api(item), -4.0, "the slam")
        assert [r.levelno for r in caplog.records] == [logging.ERROR]
        assert "set the volume of the slam" in caplog.records[0].getMessage()

    def test_the_gain_the_normaliser_left_is_logged_as_information(
        self, voices: list[FakeItem], caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger=LOGGER)
        shared_gain([as_api(item) for item in voices])
        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (logging.INFO, "4 items share +5.80 dB")
        ]

    def test_a_write_that_works_is_not_logged(
        self, item: FakeItem, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger=LOGGER)
        set_volume(as_api(item), -4.0, "the slam")
        set_fades(as_api(item), Fades.both(2), "the slam")
        assert caplog.records == []
