"""Stand-ins: the held frames and title cards dvr-prepare makes, read from its report and placed."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from conform_docs import (
    Rig,
    clip_of,
    finding_codes,
    finding_of,
    reasons,
    report_item,
    segment_of,
)
from dvrkit.conform_inputs import STAND_IN_ACTIONS, read_report
from dvrkit.conform_model import ConformPlan
from dvrkit.conform_plan import PlanRefused
from dvrkit.prepare_model import HOLD_CLIP, TITLE_CARD
from manifest_docs import Doc, manifest, shot

HELD = shot("s2", 2, status="missing", fallback="hold")
CARD = shot("t1", 2, origin="title", status="ok", planned_s=2)


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def action(code: object) -> dict[str, object]:
    return {"code": code, "reasons": ["hold_fallback"], "detail": "a frame held"}


def listed(**fields: object) -> list[dict[str, object]]:
    """One report item for shot s2; refused, so that it needs no prepared file to be read."""
    return [report_item("shot", "s2", status="refused", reason="a test", **fields)]


class TestReading:
    def test_the_conform_knows_the_stand_in_codes_dvr_prepare_writes(self) -> None:
        assert {HOLD_CLIP, TITLE_CARD} == STAND_IN_ACTIONS

    @pytest.mark.parametrize(
        ("actions", "stands_in"),
        [
            pytest.param([action("hold_clip")], True, id="hold"),
            pytest.param([action("silence_add"), action("title_card")], True, id="card"),
            pytest.param([action("still_clip")], False, id="still"),
            pytest.param([action("video_copy")], False, id="copy"),
            pytest.param([], False, id="nothing-done"),
        ],
    )
    def test_an_item_stands_in_when_it_was_made_as_a_hold_or_a_card(
        self, rig: Rig, actions: list[object], stands_in: bool
    ) -> None:
        report = read_report(rig.write_report(listed(actions=actions)))

        item = report.item("shot", "s2")

        assert item is not None
        assert item.stands_in is stands_in

    def test_an_item_that_lists_no_actions_stands_in_for_nothing(self, rig: Rig) -> None:
        item = read_report(rig.write_report(listed())).item("shot", "s2")

        assert item is not None
        assert not item.stands_in

    @pytest.mark.parametrize(
        ("actions", "problem"),
        [
            pytest.param("hold_clip", "actions must be a list", id="not-a-list"),
            pytest.param([action("")], "every action needs a code", id="blank-code"),
            pytest.param([action(None)], "every action needs a code", id="no-code"),
            pytest.param(["hold_clip"], "every action needs a code", id="bare-text"),
        ],
    )
    def test_actions_that_are_not_understood_refuse_the_report(
        self, rig: Rig, actions: object, problem: str
    ) -> None:
        path = rig.write_report(listed(actions=actions))

        with pytest.raises(PlanRefused, match=problem):
            read_report(path)


def made_in_place(rig: Rig, entry: Doc, code: str, frames: int, **changes: object) -> Doc:
    """The report item of a clip dvr-prepare made in place of a shot, of `frames` frames."""
    return rig.prepared("shot", entry, clip=clip_of(frames, **changes), actions=[action(code)])


def plan_after(rig: Rig, entry: Doc, item: Doc | None) -> ConformPlan:
    """A plan of one shown shot and then `entry`, with the report item made for it if any."""
    first = rig.ok_shot("s1", 1, frames=96)
    items = [rig.prepared("shot", first, clip=clip_of(96))]
    return rig.plan_with_report(manifest([first, entry]), items if item is None else [*items, item])


class TestPlacing:
    @pytest.mark.parametrize(
        ("entry", "code", "frames"),
        [
            pytest.param(HELD, "hold_clip", 96, id="held-frame"),
            pytest.param(CARD, "title_card", 48, id="title-card"),
            pytest.param({**CARD, "criticality": "must"}, "title_card", 48, id="title-that-must"),
            pytest.param({**HELD, "fallback": "title"}, "title_card", 96, id="card-as-fallback"),
        ],
    )
    def test_the_clip_made_in_place_of_a_shot_is_placed_whole(
        self, rig: Rig, entry: Doc, code: str, frames: int
    ) -> None:
        item = made_in_place(rig, entry, code, frames)

        plan = plan_after(rig, entry, item)

        placed = segment_of(plan, str(entry["shot_id"]))
        assert (placed.reason, placed.source_in, placed.source_out) == (None, 0, frames)
        assert placed.media_key is not None
        assert plan.media[1].path == item["prepared"]
        assert not plan.blocked

    def test_a_stand_in_needs_no_hash_of_the_manifest_to_match(self, rig: Rig) -> None:
        item = {**made_in_place(rig, HELD, "hold_clip", 96), "source_sha256": "f" * 64}

        plan = plan_after(rig, HELD, item)

        assert reasons(plan) == {"s1": None, "s2": None}

    def test_a_stand_in_carries_none_of_the_sound_the_shot_expects(self, rig: Rig) -> None:
        entry = {**HELD, "audio_content": "speech_lipsync"}

        plan = plan_after(rig, entry, made_in_place(rig, entry, "hold_clip", 96, sound=False))

        assert reasons(plan) == {"s1": None, "s2": None}

    def test_a_title_card_of_a_stale_title_is_placed_without_a_stale_warning(
        self, rig: Rig
    ) -> None:
        entry = {**CARD, "status": "stale"}

        plan = plan_after(rig, entry, made_in_place(rig, entry, "title_card", 48))

        assert reasons(plan) == {"s1": None, "t1": None}
        assert "stale_used" not in finding_codes(plan)


class TestNotPlaced:
    @pytest.mark.parametrize(
        ("entry", "item_codes"),
        [
            pytest.param(HELD, ["still_clip"], id="made-as-something-else"),
            pytest.param(HELD, [], id="nothing-done"),
            pytest.param({**HELD, "criticality": "must"}, ["hold_clip"], id="must-be-in-the-film"),
            pytest.param({**HELD, "fallback": "black"}, ["hold_clip"], id="fallback-black"),
        ],
    )
    def test_a_shot_without_a_picture_stays_a_gap_without_a_stand_in_it_may_use(
        self, rig: Rig, entry: Doc, item_codes: list[str]
    ) -> None:
        item = rig.prepared(
            "shot", entry, clip=clip_of(96), actions=[action(code) for code in item_codes]
        )

        plan = plan_after(rig, entry, item)

        assert reasons(plan)["s2"] == "status_missing"
        assert "stand_in_unusable" not in finding_codes(plan)

    def test_without_a_report_a_shot_without_a_picture_is_a_gap(self, rig: Rig) -> None:
        plan = rig.plan(manifest([rig.ok_shot("s1", 1, frames=96), HELD]))

        assert reasons(plan) == {"s1": None, "s2": "status_missing"}

    def test_a_title_shot_whose_card_is_missing_from_the_report_is_a_gap(self, rig: Rig) -> None:
        plan = plan_after(rig, CARD, None)

        assert reasons(plan)["t1"] == "no_file"

    @pytest.mark.parametrize(
        ("item", "why"),
        [
            pytest.param(
                lambda rig: made_in_place(rig, HELD, "hold_clip", 30),
                "30 frames where 4 s at 24 fps is 96: 66 fewer",
                id="wrong-length",
            ),
            pytest.param(
                lambda rig: report_item(
                    "shot", "s2", status="refused", reason="no frame", actions=[action("hold_clip")]
                ),
                "dvr-prepare refused it: no frame",
                id="refused",
            ),
        ],
    )
    def test_a_stand_in_that_cannot_be_used_is_named_and_the_shot_is_a_gap(
        self, rig: Rig, item: Callable[[Rig], Doc], why: str
    ) -> None:
        plan = plan_after(rig, HELD, item(rig))

        assert reasons(plan)["s2"] == "status_missing"
        message = finding_of(plan, "stand_in_unusable").message
        assert f"in place of shot s2 is not used: {why}" in message
