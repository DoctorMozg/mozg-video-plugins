"""dvr-manifest bind with inserts: each binds like its origin and keeps its place over the film."""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar

import pytest
from bind_docs import take_facts
from bind_rig import Rig
from dvrkit.manifest_bind_shot import SHOT_KEYS
from ledger_docs import ENDPOINT, Doc, delivered, ledger_document, ledger_entry
from manifest_docs import insert, manifest, reuse, shot

TEN_SECONDS = 240
ANCHOR = {"planned_s": 5}
OVER = {"insert_over": "a", "at_s": 1.0}


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def film(*extra: Doc, first: Doc | None = None) -> Doc:
    """A 1920x1080 skeleton at 24 fps of two shots of 5 s, with these shots beside them."""
    shots = [first or shot("a", 1, **ANCHOR), shot("b", 3, **ANCHOR), *extra]
    return manifest(shots, width=1920, height=1080, timeline_fps=24)


def long_take() -> Doc:
    """The first five seconds of a ten second take, which other shots may play more of."""
    return shot("a", 1, in_s=0, out_s=5, planned_s=5)


def fields_of_the_place(document: Doc) -> dict[str, object]:
    return {
        key: document[key] for key in ("insert_over", "at_s", "insert_sound") if key in document
    }


class TestGeneratedInsert:
    def made(self, rig: Rig, **fields: object) -> Doc:
        ledger = ledger_document(
            [
                ledger_entry("toolu_a", shot_id="a", files=[delivered(rig.clip("a.mp4"))]),
                ledger_entry("toolu_i", shot_id="i1", files=[delivered(rig.clip("g1.mp4"))]),
            ]
        )
        skeleton = film(insert("i1", 2, "a", 1.0, planned_s=5, insert_sound="add", **fields))
        rig.bind(skeleton=skeleton, ledger=ledger, folder=False)
        return rig.shots()["i1"]

    def test_it_takes_its_file_and_the_request_that_made_it_from_the_ledger(self, rig: Rig) -> None:
        written = self.made(rig)

        assert written["status"] == "ok"
        assert written["generation"] == {
            "provider": "fal",
            "model": ENDPOINT,
            "ledger_tool_use_id": "toolu_i",
        }
        assert rig.check_written() == []

    def test_it_keeps_where_it_lies_and_how_it_sounds(self, rig: Rig) -> None:
        written = self.made(rig)

        assert fields_of_the_place(written) == {
            "insert_over": "a",
            "at_s": 1.0,
            "insert_sound": "add",
        }

    def test_the_keys_of_the_written_insert_follow_the_schema(self, rig: Rig) -> None:
        keys = list(self.made(rig))

        assert keys == sorted(keys, key=SHOT_KEYS.index)


class TestReuseInsert:
    def test_it_plays_a_window_of_the_take_of_its_owner_and_keeps_its_place(self, rig: Rig) -> None:
        rig.clip("a.mp4")
        rig.prober.answer("a.mp4", take_facts(TEN_SECONDS))
        skeleton = film(
            reuse("i1", 2, "a", (6, 7), insert_over="a", at_s=2.0, insert_sound="own"),
            first=long_take(),
        )

        result = rig.bind(skeleton=skeleton)

        written = rig.shots()["i1"]
        assert (written["status"], written["file"], written["take_from"]) == (
            "ok",
            "clips/a.mp4",
            "a",
        )
        assert (written["source_in_frame"], written["source_out_frame"]) == (144, 168)
        assert fields_of_the_place(written) == {
            "insert_over": "a",
            "at_s": 2.0,
            "insert_sound": "own",
        }
        assert result.findings == ()
        assert rig.check_written() == []

    def test_a_window_past_the_end_of_the_take_refuses_the_insert_and_keeps_its_place(
        self, rig: Rig
    ) -> None:
        rig.clip("a.mp4")
        rig.prober.answer("a.mp4", take_facts(TEN_SECONDS))
        skeleton = film(
            reuse("i1", 2, "a", (9.5, 10.5), insert_over="a", at_s=0), first=long_take()
        )

        result = rig.bind(skeleton=skeleton)

        written = rig.shots()["i1"]
        assert written["status"] == "refused"
        assert written["insert_over"] == "a"
        assert [item.shot_id for item in result.attention] == ["i1"]


class TestFootageInsert:
    FOOTAGE: ClassVar[dict[str, object]] = {
        "origin": "footage",
        "clip_id": "cam1",
        "planned_s": 2,
    }

    def test_it_is_cut_by_its_range_and_keeps_its_place(self, rig: Rig) -> None:
        rig.clip("cam1.mov")
        skeleton = film(shot("f1", 2, in_s=1, out_s=3, **self.FOOTAGE, **OVER, insert_sound="own"))

        rig.bind(skeleton=skeleton)

        written = rig.shots()["f1"]
        assert (written["status"], written["source_in_frame"], written["source_out_frame"]) == (
            "ok",
            24,
            72,
        )
        assert fields_of_the_place(written) == {**OVER, "insert_sound": "own"}
        assert rig.check_written() == []

    def test_a_wrong_range_refuses_that_insert_and_not_the_main_line(self, rig: Rig) -> None:
        rig.add("cam1.mov", "a.mp4")
        skeleton = film(shot("f1", 2, in_s=5, out_s=2, **self.FOOTAGE, **OVER))

        rig.bind(skeleton=skeleton)

        shots = rig.shots()
        assert (shots["a"]["status"], shots["f1"]["status"]) == ("ok", "refused")
        assert fields_of_the_place(shots["f1"]) == OVER


class TestTheMainLineIsNotAssumed:
    def test_an_insert_before_its_anchor_in_the_skeleton_binds_all_the_same(self, rig: Rig) -> None:
        rig.add("a.mp4", "i1.mp4")
        shots = [
            insert("i1", 2, "a", 1.0, planned_s=5),
            shot("a", 1, **ANCHOR),
            shot("b", 3, **ANCHOR),
        ]
        skeleton = manifest(shots, width=1920, height=1080, timeline_fps=24)

        result = rig.bind(skeleton=skeleton)

        written = rig.shots()
        assert [written[name]["status"] for name in ("a", "i1")] == ["ok", "ok"]
        assert result.findings == ()
        assert rig.check_written() == []

    def test_an_insert_binds_to_the_file_named_for_it_in_the_folder(self, rig: Rig) -> None:
        rig.add("a.mp4", "i1.mp4")

        rig.bind(skeleton=film(insert("i1", 2, "a", 0.0, planned_s=5)))

        assert rig.shots()["i1"]["file"] == "clips/i1.mp4"
