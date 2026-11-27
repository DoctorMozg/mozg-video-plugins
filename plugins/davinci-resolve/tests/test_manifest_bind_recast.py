"""dvr-manifest bind picks the newest delivered take of a shot, a recast of it included."""

from __future__ import annotations

from pathlib import Path
from typing import cast

import pytest
from bind_rig import Rig
from dvrkit.manifest_bind import BindResult
from ledger_docs import Doc, delivered, ledger_document, ledger_entry
from manifest_docs import manifest, shot
from probe_docs import healthy_media

NO_PICTURE = healthy_media(kind="audio", video=None, video_streams=0)
SHOT = "s09"
TAKE = "s09-t1.mp4"
RECAST = "s09-recast-t1.mp4"
REDRAW = "s09-t2.mp4"


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def film_file(rig: Rig, name: str) -> Path:
    """A file where a film keeps the takes of a shot: a folder of the shot under the clips."""
    return rig.clip(f"{SHOT}/{name}")


def call(rig: Rig, name: str, tool_use_id: str, state: str = "verified", **fields: object) -> Doc:
    """A call of the shot that delivered the file `name`, with no attempt unless one is given."""
    entry = ledger_entry(tool_use_id, state, SHOT, files=[delivered(film_file(rig, name))])
    entry.update(fields)
    return entry


def bound(rig: Rig, *entries: Doc, folder: bool = False) -> BindResult:
    skeleton = manifest([shot(SHOT, 1, planned_s=5)], width=1920, height=1080, timeline_fps=24)
    return rig.bind(skeleton=skeleton, ledger=ledger_document(list(entries)), folder=folder)


def bound_shot(rig: Rig) -> Doc:
    return rig.shots()[SHOT]


class TestARecastIsTheNewestTake:
    def test_the_recast_counts_over_the_take_it_was_made_from(self, rig: Rig) -> None:
        bound(rig, call(rig, TAKE, "take"), call(rig, RECAST, "recast"))

        written = bound_shot(rig)
        assert (written["status"], written["file"], written["attempt"]) == (
            "ok",
            f"clips/{SHOT}/{RECAST}",
            2,
        )
        assert cast("Doc", written["generation"])["ledger_tool_use_id"] == "recast"
        assert "note" not in written
        assert rig.check_written() == []

    def test_the_take_still_counts_where_the_ledger_lists_the_recast_first(self, rig: Rig) -> None:
        bound(rig, call(rig, RECAST, "recast"), call(rig, TAKE, "take"))

        assert bound_shot(rig)["file"] == f"clips/{SHOT}/{TAKE}"

    def test_a_second_recast_counts_over_the_first(self, rig: Rig) -> None:
        again = "s09-recast-t2.mp4"

        bound(rig, call(rig, TAKE, "take"), call(rig, RECAST, "one"), call(rig, again, "two"))

        written = bound_shot(rig)
        assert (written["file"], written["attempt"]) == (f"clips/{SHOT}/{again}", 3)

    def test_a_recast_counts_over_numbered_takes_of_the_export(self, rig: Rig) -> None:
        entries = [
            call(rig, TAKE, "first", attempt=1),
            call(rig, REDRAW, "second", attempt=2),
            call(rig, RECAST, "recast"),
        ]

        bound(rig, *entries)

        written = bound_shot(rig)
        assert (written["file"], written["attempt"]) == (f"clips/{SHOT}/{RECAST}", 3)

    def test_a_redraw_made_after_a_recast_counts_over_it(self, rig: Rig) -> None:
        entries = [
            call(rig, TAKE, "first", attempt=1),
            call(rig, RECAST, "recast"),
            call(rig, REDRAW, "redraw", attempt=2),
        ]

        bound(rig, *entries)

        written = bound_shot(rig)
        assert (written["file"], written["attempt"]) == (f"clips/{SHOT}/{REDRAW}", 3)
        assert rig.check_written() == []

    def test_the_manifest_is_the_same_with_the_folder_of_the_takes_given_too(
        self, rig: Rig
    ) -> None:
        entries = [call(rig, TAKE, "take"), call(rig, RECAST, "recast")]

        result = bound(rig, *entries, folder=True)

        assert bound_shot(rig)["file"] == f"clips/{SHOT}/{RECAST}"
        assert rig.check_written() == []
        assert result.written


class TestARecastThatIsNoUse:
    def test_a_recast_that_failed_leaves_the_take_with_a_note(self, rig: Rig) -> None:
        failed = ledger_entry("recast", "failed", SHOT)

        bound(rig, call(rig, TAKE, "take"), failed)

        written = bound_shot(rig)
        assert (written["status"], written["file"], written["attempt"]) == (
            "ok",
            f"clips/{SHOT}/{TAKE}",
            1,
        )
        assert written["note"] == "Attempt 2 was passed over: the ledger says failed."

    def test_a_recast_still_running_leaves_the_take(self, rig: Rig) -> None:
        pending = ledger_entry("recast", "pending", SHOT)

        bound(rig, call(rig, TAKE, "take"), pending)

        written = bound_shot(rig)
        assert (written["file"], written["attempt"]) == (f"clips/{SHOT}/{TAKE}", 1)
        assert "passed over" in str(written["note"])

    def test_a_recast_file_the_probe_fails_leaves_the_take(self, rig: Rig) -> None:
        entries = [call(rig, TAKE, "take"), call(rig, RECAST, "recast")]
        rig.prober.answer(RECAST, NO_PICTURE)

        bound(rig, *entries)

        written = bound_shot(rig)
        assert (written["status"], written["attempt"]) == ("ok", 1)
        assert str(written["note"]).startswith("Attempt 2 was passed over: the probe fails")

    def test_a_recast_whose_file_is_gone_leaves_the_take(self, rig: Rig) -> None:
        entries = [call(rig, TAKE, "take"), call(rig, RECAST, "recast")]
        (rig.clips / SHOT / RECAST).unlink()

        bound(rig, *entries)

        written = bound_shot(rig)
        assert (written["file"], written["attempt"]) == (f"clips/{SHOT}/{TAKE}", 1)
        assert "passed over" in str(written["note"])

    def test_a_recast_with_no_take_before_it_is_the_only_take(self, rig: Rig) -> None:
        bound(rig, call(rig, RECAST, "recast"))

        written = bound_shot(rig)
        assert (written["status"], written["file"], written["attempt"]) == (
            "ok",
            f"clips/{SHOT}/{RECAST}",
            1,
        )


class TestTheFolderOfTheTakesAndTheNamesOfAFilm:
    """A film keeps `s09-t1.mp4` and `s09-recast-t1.mp4` in the folder of the shot."""

    def test_the_names_claim_no_shot_so_the_ledger_alone_decides(self, rig: Rig) -> None:
        for name in (TAKE, RECAST):
            rig.clip(name)
        entries = [
            ledger_entry("take", "verified", SHOT, files=[delivered(rig.clips / TAKE)]),
            ledger_entry("recast", "verified", SHOT, files=[delivered(rig.clips / RECAST)]),
        ]

        result = bound(rig, *entries, folder=True)

        assert list(rig.shots()) == [SHOT]
        assert bound_shot(rig)["file"] == f"clips/{RECAST}"
        assert sorted(item.name for item in result.ignored if item.source == "folder") == [
            RECAST,
            TAKE,
        ]
        assert rig.check_written() == []

    def test_a_folder_alone_binds_neither_and_says_why(self, rig: Rig) -> None:
        rig.add(TAKE, RECAST)
        skeleton = manifest([shot(SHOT, 1, planned_s=5)], width=1920, height=1080, timeline_fps=24)

        result = rig.bind(skeleton=skeleton, folder=True)

        assert (bound_shot(rig)["status"], "file" in bound_shot(rig)) == ("planned", False)
        assert sorted((item.name, item.reason) for item in result.ignored) == [
            (RECAST, "names no shot or clip of the skeleton"),
            (TAKE, "names no shot or clip of the skeleton"),
        ]
