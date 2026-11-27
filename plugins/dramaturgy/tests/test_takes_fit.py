"""Windows fitted to the usable stretches of their kept takes, within the length asked of each
take; synced and anchored windows never move, and inserts lock to the onsets of their anchors."""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from pathlib import Path

import pytest
from document_edits import Json, edited
from dramakit.take_record import TakeRecord, read_take_record
from dramakit.takes_fit import FitKind, OnsetLock, TakesFit, WindowFit, fit_takes
from dramakit.takes_sync import EventKind
from fixtures_package import MakePackage, SuiteExample

# In the harbour-morning export these are the kept files of s02 and s03; the package plays
# s01 to s04, each a whole take of 4 s.
S02_KEPT = "entries[5].files[0]"
S03_KEPT = "entries[7].files[0]"
LONGER_S03 = {"shots[2].take_s": 6}
SPEECH_S03 = {"shots[2].audio_content": "speech_lipsync"}
# s03 sounds its event 0.4 s before the impact onset its kept take shows at 1.42 s.
SYNC_S03 = {"shots[2].audio_content": "sync_sfx", "shots[2].event_s": 1.02}
# s04 shows the second half of an 8 s take of s02.
SHARED_TAKE = {
    "shots[1].take_s": 8,
    "shots[3].take_from": "s02",
    "shots[3].in_s": 4.0,
    "shots[3].out_s": 8.0,
}


def usable(*spans: tuple[float, float]) -> list[Json]:
    return [{"from_s": low, "to_s": high, "source": "judge"} for low, high in spans]


def with_insert(over: str, at_s: float) -> Mapping[str, object]:
    """The package edit that adds the insert i01 of 1 s over a shot, made like s04."""

    def add(shots: list[Json]) -> list[Json]:
        made = {**shots[3], "id": "i01", "order": 5, "planned_s": 1, "insert_over": over}
        return [*shots, {**made, "at_s": at_s}]

    return {"shots": add}


class Fitter:
    def __init__(
        self, make_package: MakePackage, suite_example: SuiteExample, folder: Path
    ) -> None:
        self._make_package = make_package
        self._suite_example = suite_example
        self._folder = folder

    def __call__(
        self,
        package: Mapping[str, object] | None = None,
        export: Mapping[str, object] | None = None,
    ) -> TakesFit:
        document = edited(self._suite_example("generation-ledger", "harbour-morning"), export or {})
        path = self._folder / "ledger-export.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        return fit_takes(self._make_package(package), read_take_record(path))


@pytest.fixture
def fitted(make_package: MakePackage, suite_example: SuiteExample, tmp_path: Path) -> Fitter:
    """The fit of the harbour package and its export, each edited by paths."""
    return Fitter(make_package, suite_example, tmp_path)


def window(found: TakesFit, shot_id: str) -> WindowFit:
    matches = [each for each in found.windows if each.shot_id == shot_id]
    assert len(matches) == 1
    return matches[0]


class TestAWindowThatFits:
    def test_one_inside_a_usable_stretch_stays(self, fitted: Fitter) -> None:
        found = window(fitted(), "s02")

        assert (found.kind, found.moved_to) == (FitKind.FITS, None)

    def test_each_window_of_a_package_is_told_in_play_order(self, fitted: Fitter) -> None:
        assert [each.shot_id for each in fitted().windows] == ["s01", "s02", "s03", "s04"]

    def test_a_take_nobody_set_stretches_for_is_left_as_it_is(self, fitted: Fitter) -> None:
        found = window(fitted(), "s01")

        assert found.kind is FitKind.UNSET
        assert found.reason == "nobody set the usable stretches of generated/s01.mp4"

    def test_a_shot_without_a_kept_take_is_named(self, fitted: Fitter) -> None:
        found = window(fitted(export={f"{S02_KEPT}.kept": False}), "s02")

        assert (found.kind, found.reason) == (FitKind.NO_TAKE, "the export keeps no take of s02")


class TestAWindowThatMoves:
    def test_it_moves_the_least_into_a_usable_stretch_and_keeps_its_length(
        self, fitted: Fitter
    ) -> None:
        found = window(fitted(LONGER_S03, {f"{S03_KEPT}.usable": usable((1.0, 6.0))}), "s03")

        assert (found.kind, found.in_s, found.out_s) == (FitKind.MOVE, 0.0, 4.0)
        assert found.moved_to == (1.0, 5.0)
        assert found.reason == "moved inside a usable stretch, 1 to 5 s"

    def test_it_moves_back_from_an_unusable_end(self, fitted: Fitter) -> None:
        edits = {**LONGER_S03, "shots[2].in_s": 2.0, "shots[2].out_s": 6.0}

        found = window(fitted(edits, {f"{S03_KEPT}.usable": usable((0.0, 5.5))}), "s03")

        assert found.moved_to == (1.5, 5.5)

    def test_the_nearer_of_two_stretches_wins(self, fitted: Fitter) -> None:
        edits = {"shots[2].take_s": 10, "shots[2].in_s": 3.0, "shots[2].out_s": 7.0}
        spans = usable((0.0, 5.5), (4.0, 10.0))

        found = window(fitted(edits, {f"{S03_KEPT}.usable": spans}), "s03")

        assert found.moved_to == (4.0, 8.0)

    def test_a_stretch_past_the_length_asked_is_cut_to_it(self, fitted: Fitter) -> None:
        found = window(fitted(LONGER_S03, {f"{S03_KEPT}.usable": usable((1.0, 9.0))}), "s03")

        assert found.moved_to == (1.0, 5.0)


class TestNoRoom:
    @pytest.mark.parametrize(
        ("edits", "spans"),
        [
            ({}, [(1.0, 4.0)]),
            (LONGER_S03, [(1.0, 4.0)]),
            (LONGER_S03, [(0.0, 2.0), (3.0, 6.0)]),
            (LONGER_S03, []),
        ],
        ids=["a whole take with no slack", "a stretch shorter", "two short stretches", "none"],
    )
    def test_a_window_no_usable_stretch_holds_is_told_and_not_moved(
        self, fitted: Fitter, edits: Mapping[str, object], spans: list[tuple[float, float]]
    ) -> None:
        found = window(fitted(edits, {f"{S03_KEPT}.usable": usable(*spans)}), "s03")

        assert (found.kind, found.moved_to) == (FitKind.NO_ROOM, None)
        assert found.reason.endswith("holds its 4 s; a longer take would be a new request")

    def test_the_length_asked_bounds_the_fit_not_the_file(self, fitted: Fitter) -> None:
        found = window(fitted(export={f"{S03_KEPT}.usable": usable((1.0, 5.0))}), "s03")

        assert found.kind is FitKind.NO_ROOM
        assert found.reason.startswith("no usable stretch of the 4 s asked of s03 ")


class TestTwoWindowsOfOneTake:
    def test_a_window_does_not_move_onto_one_that_stays(self, fitted: Fitter) -> None:
        found = fitted(SHARED_TAKE, {f"{S02_KEPT}.usable": usable((2.0, 8.0))})

        assert window(found, "s04").kind is FitKind.FITS
        assert window(found, "s02").kind is FitKind.NO_ROOM

    def test_two_that_would_land_on_one_stretch_take_stretches_of_their_own(
        self, fitted: Fitter
    ) -> None:
        edits = {**SHARED_TAKE, "shots[1].take_s": 10, "shots[3].in_s": 0.0, "shots[3].out_s": 4.0}

        found = fitted(edits, {f"{S02_KEPT}.usable": usable((1.0, 10.0))})

        assert window(found, "s02").moved_to == (1.0, 5.0)
        assert window(found, "s04").moved_to == (5.0, 9.0)


class TestAWindowThatNeverMoves:
    @pytest.mark.parametrize(
        ("edits", "against"),
        [(SPEECH_S03, "its lip-synced line"), ({"shots[2].song_sync": True}, "the song")],
        ids=["lip-sync", "song"],
    )
    def test_a_synced_window_stays_even_outside_the_usable_stretches(
        self, fitted: Fitter, edits: Mapping[str, object], against: str
    ) -> None:
        found = window(fitted(edits), "s03")

        assert (found.kind, found.moved_to) == (FitKind.FIXED, None)
        assert found.reason == (
            f"it plays against {against}, though part of it lies outside the usable stretches, "
            "so it is never moved"
        )

    def test_a_reuse_of_a_synced_take_stays_too(self, fitted: Fitter) -> None:
        edits = {**SHARED_TAKE, "shots[1].audio_content": "speech_lipsync"}

        found = fitted(edits, {f"{S02_KEPT}.usable": usable((0.0, 8.0))})

        assert (
            window(found, "s04").reason
            == "it plays against its lip-synced line, so it is never moved"
        )

    def test_a_window_an_insert_hangs_on_stays(self, fitted: Fitter) -> None:
        found = window(fitted(with_insert("s03", 1.42)), "s03")

        assert found.kind is FitKind.FIXED
        assert found.reason.startswith("i01 hangs on it, though part of it lies outside")


class TestAnInsertLockedToAnOnset:
    def test_its_start_is_proposed_at_the_onset_inside_its_anchor(self, fitted: Fitter) -> None:
        found = fitted(with_insert("s03", 1.0))

        assert found.locks == (OnsetLock("i01", "s03", 1.0, 1.42, 1.42),)

    def test_the_onset_is_counted_from_the_start_of_the_window(self, fitted: Fitter) -> None:
        edits = {
            **with_insert("s03", 0.5),
            **LONGER_S03,
            "shots[2].in_s": 1.0,
            "shots[2].out_s": 5.0,
        }

        assert fitted(edits).locks == (OnsetLock("i01", "s03", 0.5, 1.42, 0.42),)

    def test_of_two_onsets_the_nearer_one_is_taken(self, fitted: Fitter) -> None:
        onsets = [{"at_s": 1.42}, {"at_s": 3.1}]

        found = fitted(with_insert("s03", 2.9), {f"{S03_KEPT}.impacts": onsets})

        assert [lock.onset_s for lock in found.locks] == [3.1]

    @pytest.mark.parametrize(
        ("at_s", "export"),
        [
            (1.42, {}),
            (1.4205, {}),
            (1.0, {f"{S03_KEPT}.impacts": []}),
            (1.0, {f"{S03_KEPT}.impacts": [{"at_s": 4.0}]}),
        ],
        ids=["already there", "within a millisecond", "no onset", "an onset past the window"],
    )
    def test_no_lock_is_proposed_without_an_onset_to_move_to(
        self, fitted: Fitter, at_s: float, export: Mapping[str, object]
    ) -> None:
        assert fitted(with_insert("s03", at_s), export).locks == ()

    def test_an_anchor_without_a_kept_take_locks_nothing(self, fitted: Fitter) -> None:
        assert fitted(with_insert("s03", 1.0), {f"{S03_KEPT}.kept": False}).locks == ()


class TestSyncEvents:
    def test_the_fit_holds_each_sync_event_against_its_take(self, fitted: Fitter) -> None:
        found = fitted(SYNC_S03)

        assert [(each.shot_id, each.kind, each.onset_s) for each in found.events] == [
            ("s03", EventKind.MOVE, 1.42)
        ]

    def test_a_package_without_sync_sound_has_none(self, fitted: Fitter) -> None:
        assert fitted().events == ()


class TestWhatTheFitIsGiven:
    def test_what_is_no_package_is_refused(self, fitted: Fitter) -> None:
        with pytest.raises(ValueError, match=r"^package must be a Package, got "):
            fit_takes("package", TakeRecord("x", {}))  # type: ignore[arg-type]

    def test_what_is_no_record_is_refused(self, make_package: MakePackage) -> None:
        with pytest.raises(ValueError, match=r"^record must be a TakeRecord, got "):
            fit_takes(make_package(), {})  # type: ignore[arg-type]

    def test_the_moves_and_locks_are_logged(
        self, fitted: Fitter, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, logger="dramakit.takes_fit"):
            fitted({**with_insert("s03", 1.0), **SYNC_S03})

        assert "0 window(s) to move, 1 insert(s) to lock, 1 event(s) to move" in caplog.text
