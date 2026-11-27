"""Mouth timing on synthetic Rhubarb cues: frames, lead, the 2-frame floor and what it spares."""

from __future__ import annotations

from typing import Any

import pytest
from animkit.scene import SceneReader
from animkit.scene_model import SceneError

DRAWN = ("A", "B", "C", "D", "E", "F", "X")


@pytest.fixture
def talker(pendulum: dict[str, Any]) -> dict[str, Any]:
    """The pendulum with a mouth part drawn in A-F and X, two seconds long."""
    pendulum["duration_s"] = 2
    pendulum["parts"].append({"id": "mouth", "swaps": {m: "<rect/>" for m in DRAWN}})
    return pendulum


def cues(*spans: tuple[float, float, str]) -> list[dict[str, object]]:
    return [{"start": s, "end": e, "value": v} for s, e, v in spans]


def frames(
    scene: dict[str, Any], spoken: list[dict[str, object]], **fields: object
) -> list[tuple[int, str]]:
    """The mouth's keys as (frame, drawing) pairs at 24 fps."""
    scene["actions"] = [{"do": "lipsync", "part": "mouth", "cues": spoken, **fields}]
    track = next(t for t in SceneReader().parse(scene).tracks if t.part == "mouth")
    assert track.stepping == 1
    return [(round(key.t * 24), str(key.v)) for key in track.keys]


SPEECH = cues((0, 0.25, "X"), (0.25, 0.5, "D"), (0.5, 1.0, "B"), (1.0, 1.2, "X"))


class TestFramesAndLead:
    def test_cues_land_on_frames_one_frame_ahead_of_the_sound(self, talker: dict[str, Any]) -> None:
        assert frames(talker, SPEECH) == [(0, "X"), (5, "D"), (11, "B"), (23, "X")]

    @pytest.mark.parametrize(("lead", "shift"), [(0, 1), (2, -1)])
    def test_the_lead_moves_every_mouth_by_whole_frames(
        self, talker: dict[str, Any], lead: int, shift: int
    ) -> None:
        moved = [(f + shift, m) for f, m in [(5, "D"), (11, "B"), (23, "X")]]
        assert frames(talker, SPEECH, lead_frames=lead) == [(0, "X"), *moved]

    def test_a_line_spoken_later_rests_until_it_starts(self, talker: dict[str, Any]) -> None:
        assert frames(talker, cues((0, 0.25, "D"), (0.25, 0.5, "X")), at=0.5) == [
            (0, "X"), (11, "D"), (17, "X")
        ]  # fmt: skip

    def test_without_an_x_drawing_the_mouth_rests_closed(self, talker: dict[str, Any]) -> None:
        del talker["parts"][-1]["swaps"]["X"]
        assert frames(talker, cues((0.25, 0.5, "D")))[-1] == (11, "A")


class TestFloor:
    def test_a_one_frame_mouth_is_dropped_and_the_one_before_holds(
        self, talker: dict[str, Any]
    ) -> None:
        spoken = cues((0, 0.25, "X"), (0.25, 0.5, "D"), (0.5, 0.54, "B"), (0.54, 1, "F"))
        assert frames(talker, spoken) == [(0, "X"), (5, "D"), (12, "F"), (23, "X")]

    def test_a_closed_mouth_keeps_its_one_frame(self, talker: dict[str, Any]) -> None:
        spoken = cues((0, 0.25, "X"), (0.25, 0.5, "D"), (0.5, 0.54, "A"), (0.54, 1, "F"))
        assert frames(talker, spoken) == [(0, "X"), (5, "D"), (11, "A"), (12, "F"), (23, "X")]

    def test_an_in_between_next_to_d_keeps_its_one_frame(self, talker: dict[str, Any]) -> None:
        spoken = cues((0, 0.5, "D"), (0.5, 0.54, "C"), (0.54, 1, "A"))
        assert frames(talker, spoken) == [(0, "D"), (11, "C"), (12, "A"), (23, "X")]

    def test_a_closed_mouth_that_rounds_to_nothing_borrows_a_frame(
        self, talker: dict[str, Any]
    ) -> None:
        spoken = cues((0, 0.5, "D"), (0.5, 0.51, "A"), (0.51, 1, "F"))
        assert frames(talker, spoken) == [(0, "D"), (11, "A"), (12, "F"), (23, "X")]

    def test_a_short_first_mouth_gives_its_frame_to_the_next(self, talker: dict[str, Any]) -> None:
        assert frames(talker, cues((0, 0.06, "B"), (0.06, 0.5, "F"))) == [(0, "F"), (11, "X")]


class TestRefusals:
    @pytest.mark.parametrize(
        ("spoken", "fields", "message"),
        [
            (cues((0, 0.5, "G")), {}, "part mouth has no mouth drawing G"),
            (cues((0, 0.5, "D"), (0.6, 1, "X")), {}, "not at the end of the cue before"),
            (cues((0, 0.5, "Q")), {}, r"value must be one of A, B"),
            (cues((0.5, 0.5, "D")), {}, "not after its start"),
            (SPEECH, {"lead_frames": 3}, "lead_frames must be 0 to 2"),
            (SPEECH, {"at": 1.5}, "the last cue falls at 2.7 s"),
            ([], {}, "non-empty list of Rhubarb mouth cues"),
        ],
        ids=["undrawn", "gap", "unknown", "empty cue", "lead", "late", "none"],
    )
    def test_a_bad_lipsync_names_the_fault(
        self,
        talker: dict[str, Any],
        spoken: list[dict[str, object]],
        fields: dict[str, object],
        message: str,
    ) -> None:
        with pytest.raises(SceneError, match=message):
            frames(talker, spoken, **fields)

    def test_a_mouth_without_the_basic_six_is_refused(self, talker: dict[str, Any]) -> None:
        del talker["parts"][-1]["swaps"]["E"]
        with pytest.raises(SceneError, match="no mouth drawing E"):
            frames(talker, SPEECH)
