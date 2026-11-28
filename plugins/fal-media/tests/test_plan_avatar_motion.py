"""The up-front flag on a lip-sync avatar take whose `shows.motion` asks for an action."""

from __future__ import annotations

from collections.abc import Mapping

import pytest
from fal_plan_docs import parsed, plan, plate, request, shipped_checker, shipped_models, voice
from falkit.plan_avatar_motion import AVATAR_ENDPOINTS
from falkit.plan_model import Plan

AVATAR = "fal-ai/kling-video/ai-avatar/v2/pro"
H3_MAX = "minimax/h3-max/image-to-video"
WALK_IN = {"action": "strides in, points, spreads her hands", "end_state": "mouth closed"}


def take(
    endpoint: str = AVATAR, motion: Mapping[str, object] | None = WALK_IN
) -> dict[str, object]:
    inputs = {"prompt": "she says good morning", "image_url": "@ref:plate"}
    inputs |= {"audio_url": "@ref:line"} if endpoint == AVATAR else {"duration": "6"}
    shows: dict[str, object] = {"people": [{"name": "Mara", "speaks": True, "voice": "@ref:line"}]}
    if motion is not None:
        shows["motion"] = dict(motion)
    return request(
        id="shot", endpoint=endpoint, input=inputs, depends_on=["plate", "line"], shows=shows
    )


def plan_with(shot: dict[str, object]) -> Plan:
    return parsed(plan(plate(), voice(id="line"), shot, contract_version="0.8.0"))


def avatar_notes(shot: dict[str, object]) -> list[str]:
    notes = shipped_checker().review(plan_with(shot)).notes
    return [note for note in notes if "animates the still" in note]


class TestAvatarTakeWithAnAction:
    @pytest.mark.parametrize("motion", [WALK_IN, {"action": "turns away"}, {"end_state": "sits"}])
    def test_the_note_names_the_fields_the_judge_asks_from(
        self, motion: Mapping[str, object]
    ) -> None:
        [found] = avatar_notes(take(motion=motion))

        assert found.startswith("shot: ")
        assert "shows.motion" in found
        assert "action and end-state questions" in found
        assert "one production, three takes, 2026-11-28" in found

    def test_a_take_with_only_a_start_state_and_camera_has_no_note(self) -> None:
        motion: dict[str, object] = {
            "start_state": "faces the lens",
            "camera": {"size": "close-up"},
        }

        assert avatar_notes(take(motion=motion)) == []

    def test_a_take_without_motion_has_no_note(self) -> None:
        assert avatar_notes(take(motion=None)) == []

    def test_a_take_of_another_endpoint_has_no_note(self) -> None:
        assert avatar_notes(take(H3_MAX)) == []

    @pytest.mark.parametrize("endpoint", sorted(AVATAR_ENDPOINTS))
    def test_every_avatar_endpoint_is_a_priced_video_model(self, endpoint: str) -> None:
        assert shipped_models().model_for(endpoint).kind == "video"
