"""dvr-manifest bind with a fill: its take is a shot of its own and never a newer attempt of the
shot it follows."""

from __future__ import annotations

from pathlib import Path

import pytest
from bind_docs import take_facts
from bind_rig import Rig
from ledger_docs import Doc, delivered, ledger_document, ledger_entry
from manifest_docs import manifest, shot

PASSED: Doc = {"verdict": "pass"}


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    rig = Rig(tmp_path)
    rig.prober.answer("a.mp4", take_facts(96))
    rig.prober.answer("fill.mp4", take_facts(96))
    return rig


def film() -> Doc:
    parent = shot("a", 1, planned_s=4)
    fill = shot("a-fill", 2, planned_s=2, fills="a")
    return manifest([parent, fill], width=1920, height=1080, timeline_fps=24)


def ledger(rig: Rig, fill_shot: str) -> Doc:
    def file(name: str) -> Doc:
        found = delivered(rig.clip(name))
        found["review"] = PASSED
        return found

    return ledger_document(
        [
            ledger_entry("toolu_a", shot_id="a", files=[file("a.mp4")]),
            ledger_entry("toolu_f", shot_id=fill_shot, files=[file("fill.mp4")]),
        ]
    )


class TestAFillIsAShotOfItsOwn:
    def test_the_take_of_the_fill_does_not_replace_the_take_of_its_parent(self, rig: Rig) -> None:
        rig.bind(skeleton=film(), ledger=ledger(rig, "a-fill"), folder=False)

        rows = rig.shots()
        assert str(rows["a"]["file"]).endswith("a.mp4")
        assert rows["a"]["attempt"] == 1
        assert str(rows["a-fill"]["file"]).endswith("fill.mp4")

    def test_a_take_linked_to_the_parent_is_a_newer_attempt_of_it(self, rig: Rig) -> None:
        rig.bind(skeleton=film(), ledger=ledger(rig, "a"), folder=False)

        row = rig.shots()["a"]
        assert str(row["file"]).endswith("fill.mp4")
        assert row["attempt"] == 2
