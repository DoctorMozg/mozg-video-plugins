"""Where the shots of a package start, and how long its overlays show."""

from __future__ import annotations

from collections.abc import Callable, Mapping

import pytest
from dramakit.audio_timing import Placed, Timeline, shown_seconds
from dramakit.package import AudioCue, Overlay, Package, TimeRange
from dramakit.package_terms import OverlayKind
from fixtures_package import MakePackage

Edits = Mapping[str, object]
MakeTimeline = Callable[..., Timeline]

WORDS = "The harbour wakes before the town does."


def window(start_s: float, end_s: float) -> TimeRange:
    return TimeRange(start_s=start_s, end_s=end_s)


def overlay(
    *,
    kind: OverlayKind = OverlayKind.CAPTION,
    text: str = WORDS,
    shot_id: str | None = None,
    range_s: TimeRange | None = None,
) -> Overlay:
    return Overlay(id="line_x", kind=kind, text=text, shot_id=shot_id, range_s=range_s)


@pytest.fixture
def make_timeline(make_package: MakePackage) -> MakeTimeline:
    def make(edits: Edits | None = None) -> Timeline:
        return Timeline(make_package(edits))

    return make


def shot_ids(placed: Placed | None) -> str | None:
    return None if placed is None else placed.shot.id


class TestTimeline:
    def test_each_shot_starts_where_the_ones_before_it_end(
        self, make_timeline: MakeTimeline
    ) -> None:
        timeline = make_timeline()

        assert [(each.shot.id, each.start_s, each.end_s) for each in timeline.placed] == [
            ("s01", 0, 4),
            ("s02", 4, 8),
            ("s03", 8, 12),
            ("s04", 12, 16),
        ]

    def test_the_shots_are_placed_in_the_order_they_play(self, make_timeline: MakeTimeline) -> None:
        timeline = make_timeline(
            {"shots[0].order": 2, "shots[1].order": 1, "shots[1].planned_s": 6}
        )

        assert [(each.shot.id, each.start_s) for each in timeline.placed] == [
            ("s02", 0),
            ("s01", 6),
            ("s03", 10),
            ("s04", 14),
        ]

    def test_a_package_with_no_shot_has_an_empty_timeline(
        self, make_timeline: MakeTimeline
    ) -> None:
        assert make_timeline({"shots": []}).placed == ()


class TestHolds:
    @pytest.mark.parametrize(
        ("first", "last", "held"),
        [
            pytest.param(4, 8, True, id="the whole shot"),
            pytest.param(5, 7, True, id="a part of it"),
            pytest.param(3.9995, 8.0005, True, id="inside the slack of the export"),
            pytest.param(3.998, 8, False, id="starting past the slack"),
            pytest.param(4, 8.002, False, id="ending past the slack"),
            pytest.param(3, 6, False, id="starting in the shot before"),
            pytest.param(6, 9, False, id="ending in the shot after"),
            pytest.param(0.5, 2, False, id="counted from the start of the shot"),
        ],
    )
    def test_a_range_is_held_when_the_shot_covers_all_of_it_give_or_take_the_slack(
        self, make_timeline: MakeTimeline, first: float, last: float, held: bool
    ) -> None:
        second = make_timeline().placed[1]

        assert second.holds(window(first, last)) is held


class TestPlace:
    def test_a_cue_sits_on_the_shot_it_names(self, make_timeline: MakeTimeline) -> None:
        assert shot_ids(make_timeline().place("s03", None)) == "s03"

    def test_the_shot_it_names_wins_over_its_range(self, make_timeline: MakeTimeline) -> None:
        assert shot_ids(make_timeline().place("s03", window(0, 16))) == "s03"

    def test_a_shot_that_does_not_exist_is_no_place_and_the_range_is_not_tried(
        self, make_timeline: MakeTimeline
    ) -> None:
        assert make_timeline().place("s99", window(0, 16)) is None

    @pytest.mark.parametrize(
        ("start_s", "shot"),
        [(0, "s01"), (3.9, "s01"), (4, "s02"), (11.5, "s03"), (15.9, "s04")],
    )
    def test_a_range_sits_on_the_shot_that_is_playing_when_it_starts(
        self, make_timeline: MakeTimeline, start_s: float, shot: str
    ) -> None:
        assert shot_ids(make_timeline().place(None, window(start_s, 16))) == shot

    @pytest.mark.parametrize("start_s", [16, 20, -1])
    def test_a_range_that_starts_outside_the_piece_sits_nowhere(
        self, make_timeline: MakeTimeline, start_s: float
    ) -> None:
        assert make_timeline().place(None, window(start_s, 30)) is None

    def test_neither_a_shot_nor_a_range_sits_nowhere(self, make_timeline: MakeTimeline) -> None:
        assert make_timeline().place(None, None) is None


class TestOn:
    @pytest.fixture
    def package(self, make_package: MakePackage) -> Package:
        """The harbour package with its one cue placed by its range alone."""
        return make_package({"audio_cues[0].shot_id": None})

    def test_a_cue_with_a_range_is_on_the_shot_that_plays_when_it_starts(
        self, package: Package
    ) -> None:
        timeline = Timeline(package)

        found = [
            [cue.id for cue in timeline.on(each, package.audio_cues)] for each in timeline.placed
        ]

        assert found == [["cue_bed"], [], [], []]

    def test_the_items_come_in_the_order_they_are_given(self, package: Package) -> None:
        timeline = Timeline(package)
        cue = package.audio_cues[0]
        later = AudioCue(id="cue_later", kind=cue.kind, range_s=window(1, 2))

        found = timeline.on(timeline.placed[0], [later, cue])

        assert [each.id for each in found] == ["cue_later", "cue_bed"]

    def test_an_item_that_sits_nowhere_is_on_no_shot(self, package: Package) -> None:
        timeline = Timeline(package)
        lost = AudioCue(id="cue_lost", kind=package.audio_cues[0].kind, shot_id="s99")

        assert [timeline.on(each, [lost]) for each in timeline.placed] == [[], [], [], []]


class TestShownSeconds:
    @pytest.fixture
    def package(self, make_package: MakePackage) -> Package:
        return make_package()

    @staticmethod
    def show(package: Package, item: Overlay) -> float | None:
        placed = Timeline(package).place(item.shot_id, item.range_s)
        return shown_seconds(item, placed, package.narration)

    def test_a_caption_of_a_line_on_its_shot_shows_as_long_as_the_voice(
        self, package: Package
    ) -> None:
        assert package.narration[0].est_duration_s == 3.2
        assert self.show(package, overlay(shot_id="s01")) == 3.2

    def test_the_voice_cannot_keep_a_caption_beyond_the_shot(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({"narration[0].est_duration_s": 5.5})

        assert self.show(package, overlay(shot_id="s01")) == 4

    def test_the_words_are_compared_as_the_checks_compare_text(self, package: Package) -> None:
        assert self.show(package, overlay(shot_id="s01", text=f"  {WORDS.upper()} ")) == 3.2

    def test_a_caption_of_other_words_shows_as_long_as_its_shot(self, package: Package) -> None:
        assert self.show(package, overlay(shot_id="s01", text="Mist.")) == 4

    def test_a_caption_of_a_line_on_another_shot_shows_as_long_as_its_own_shot(
        self, package: Package
    ) -> None:
        assert self.show(package, overlay(shot_id="s02")) == 4

    def test_a_line_with_no_written_seconds_leaves_the_caption_its_shot(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({"narration[0].est_duration_s": None})

        assert self.show(package, overlay(shot_id="s01")) == 4

    def test_a_title_is_not_timed_by_the_voice(self, package: Package) -> None:
        assert self.show(package, overlay(shot_id="s01", kind=OverlayKind.TITLE)) == 4

    def test_an_overlay_with_a_range_shows_for_the_range(self, package: Package) -> None:
        item = overlay(kind=OverlayKind.TITLE, range_s=window(13, 15))

        assert self.show(package, item) == 2

    def test_the_range_is_cleared_of_float_noise(self, package: Package) -> None:
        item = overlay(kind=OverlayKind.TITLE, range_s=window(0.1, 0.4))

        assert self.show(package, item) == 0.3

    def test_the_range_wins_over_the_shot_for_an_overlay_that_names_both(
        self, package: Package
    ) -> None:
        item = overlay(kind=OverlayKind.TITLE, shot_id="s01", range_s=window(1, 2))

        assert self.show(package, item) == 1

    @pytest.mark.parametrize("shot_id", [None, "s99"])
    def test_an_overlay_with_no_place_and_no_range_has_no_time(
        self, package: Package, shot_id: str | None
    ) -> None:
        assert self.show(package, overlay(kind=OverlayKind.TITLE, shot_id=shot_id)) is None
