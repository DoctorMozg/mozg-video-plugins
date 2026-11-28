"""The up-front flag on a speaking H3 take whose voice goes in as target audio."""

from __future__ import annotations

import pytest
from fal_plan_docs import parsed, plan, plate, request, shipped_checker, voice
from falkit.plan_model import Plan

H3_MAX = "minimax/h3-max/image-to-video"
H3 = "minimax/h3/image-to-video"
SEEDANCE = "bytedance/seedance-2.5/image-to-video"
LINE = "@ref:line"


def take(endpoint: str = H3_MAX, *, speaks: bool = True, **inputs: object) -> dict[str, object]:
    body = {"prompt": "she says good morning", "image_url": "@ref:plate", "target_audio_url": LINE}
    return request(
        id="shot",
        endpoint=endpoint,
        input={key: value for key, value in (body | inputs).items() if value is not None},
        depends_on=["plate", "line"],
        shows={"people": [{"name": "Mara", "speaks": speaks, "voice": LINE}]},
    )


def plan_with(shot: dict[str, object]) -> Plan:
    return parsed(plan(plate(), voice(id="line"), shot, contract_version="0.8.0"))


def lip_notes(shot: dict[str, object]) -> list[str]:
    notes = shipped_checker().review(plan_with(shot)).notes
    return [note for note in notes if "lips" in note]


class TestSpeakingTakeWithVoiceAsTargetAudio:
    @pytest.mark.parametrize("endpoint", [H3_MAX, H3])
    def test_the_note_says_the_voice_is_a_soundtrack_and_names_the_routes(
        self, endpoint: str
    ) -> None:
        found = lip_notes(take(endpoint))

        assert len(found) == 1
        assert found[0].startswith("shot: ")
        assert "soundtrack only" in found[0]
        assert "one production, three takes, 2026-11-28" in found[0]
        assert "Kling AI Avatar v2 Pro" in found[0]
        assert "relip" in found[0]

    def test_a_take_that_is_not_speaking_has_no_note(self) -> None:
        assert lip_notes(take(speaks=False)) == []

    def test_a_take_without_a_voice_as_target_audio_has_no_note(self) -> None:
        assert lip_notes(take(target_audio_url=None)) == []

    def test_an_endpoint_that_is_not_h3_has_no_note(self) -> None:
        assert lip_notes(take(SEEDANCE, target_audio_url=None)) == []
