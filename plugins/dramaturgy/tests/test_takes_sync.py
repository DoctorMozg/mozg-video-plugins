"""The event of a sync_sfx shot held against the impact onsets measured in its kept take."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

import pytest
from document_edits import edited
from dramakit.take_record import read_take_record
from dramakit.takes_sync import EventKind, EventSync, sync_events
from fixtures_package import MakePackage, SuiteExample

# In the harbour-morning export the kept file of s03 has one impact onset, at 1.42 s; the kept
# file of s02 was never scanned for onsets.
S03_KEPT = "entries[7].files[0]"
S03_FILE = "generated/s03.mp4"


def sync_at(event_s: float, shot: int = 2) -> dict[str, object]:
    """The package edit that writes a shot of the harbour package for sync sound at event_s."""
    return {f"shots[{shot}].audio_content": "sync_sfx", f"shots[{shot}].event_s": event_s}


class Syncer:
    def __init__(
        self, make_package: MakePackage, suite_example: SuiteExample, folder: Path
    ) -> None:
        self._make_package = make_package
        self._suite_example = suite_example
        self._folder = folder

    def __call__(
        self, package: Mapping[str, object], export: Mapping[str, object] | None = None
    ) -> tuple[EventSync, ...]:
        document = edited(self._suite_example("generation-ledger", "harbour-morning"), export or {})
        path = self._folder / "ledger-export.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        return sync_events(self._make_package(package), read_take_record(path))


@pytest.fixture
def synced(make_package: MakePackage, suite_example: SuiteExample, tmp_path: Path) -> Syncer:
    return Syncer(make_package, suite_example, tmp_path)


def kinds(found: tuple[EventSync, ...]) -> list[EventKind]:
    return [each.kind for each in found]


class TestAnEventOffItsOnset:
    def test_an_onset_late_by_more_than_the_tolerance_is_one_proposal(self, synced: Syncer) -> None:
        assert synced(sync_at(1.02)) == (
            EventSync(
                "s03",
                "s03",
                1.02,
                EventKind.MOVE,
                f"the impact onset at 1.42 s of {S03_FILE} is 0.4 s late",
                1.42,
            ),
        )

    def test_an_early_onset_says_so(self, synced: Syncer) -> None:
        (found,) = synced(sync_at(1.9))

        assert (found.kind, found.reason) == (
            EventKind.MOVE,
            f"the impact onset at 1.42 s of {S03_FILE} is 0.48 s early",
        )

    @pytest.mark.parametrize(
        ("event_s", "kind"),
        [(1.42, EventKind.ON_TIME), (1.32, EventKind.ON_TIME), (1.31, EventKind.MOVE)],
        ids=["on the onset", "at the tolerance", "past the tolerance"],
    )
    def test_the_tolerance_is_a_tenth_of_a_second_either_way(
        self, synced: Syncer, event_s: float, kind: EventKind
    ) -> None:
        assert kinds(synced(sync_at(event_s))) == [kind]

    def test_an_event_on_time_names_its_onset_and_proposes_nothing(self, synced: Syncer) -> None:
        (found,) = synced(sync_at(1.4))

        assert (found.onset_s, found.reason) == (
            1.42,
            "the impact onset at 1.42 s lies within 0.1 s of it",
        )

    def test_of_two_onsets_the_nearer_one_counts(self, synced: Syncer) -> None:
        onsets = {f"{S03_KEPT}.impacts": [{"at_s": 1.42}, {"at_s": 3.0}]}

        (found,) = synced(sync_at(2.5), onsets)

        assert (found.kind, found.onset_s) == (EventKind.MOVE, 3.0)


class TestAnEventThatCannotBeHeld:
    def test_a_take_the_scan_never_looked_at_reads_not_measured(self, synced: Syncer) -> None:
        (found,) = synced(sync_at(1.0, shot=1))

        assert (found.shot_id, found.kind, found.reason) == (
            "s02",
            EventKind.NOT_MEASURED,
            "not measured: the scan did not look for impact onsets in generated/s02_a2.mp4",
        )

    def test_a_scan_that_found_no_onset_says_so(self, synced: Syncer) -> None:
        (found,) = synced(sync_at(1.0), {f"{S03_KEPT}.impacts": []})

        assert (found.kind, found.onset_s) == (EventKind.NO_ONSET, None)

    def test_an_onset_outside_the_window_the_shot_shows_does_not_count(
        self, synced: Syncer
    ) -> None:
        edits = {**sync_at(3.0), "shots[2].take_s": 6, "shots[2].in_s": 2, "shots[2].out_s": 6}

        (found,) = synced(edits)

        assert (found.kind, found.reason) == (
            EventKind.NO_ONSET,
            f"the scan found no impact onset in 2 to 6 s of {S03_FILE}, the part of it the shot "
            "shows",
        )

    def test_a_shot_without_a_kept_take_is_named(self, synced: Syncer) -> None:
        (found,) = synced(sync_at(1.0), {f"{S03_KEPT}.kept": False})

        assert (found.kind, found.reason) == (EventKind.NO_TAKE, "the export keeps no take of s03")


class TestWhichShotsAreHeld:
    def test_only_a_sync_sfx_shot_with_an_event_second(self, synced: Syncer) -> None:
        edits = {
            "shots[1].audio_content": "sync_sfx",
            "shots[3].event_s": 1.0,
            **sync_at(1.42),
        }

        assert [each.shot_id for each in synced(edits)] == ["s03"]

    def test_a_package_without_sync_sound_holds_nothing(self, synced: Syncer) -> None:
        assert synced({}) == ()
