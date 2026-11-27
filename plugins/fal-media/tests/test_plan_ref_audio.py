"""A sound passed by `@ref:` whose fetched file is shorter than the endpoint takes."""

from __future__ import annotations

import pytest
from fal_plan_docs import VOICE, Call, plan_of, request, shipped_models, status_for, voice
from falkit.plan_ref_audio import ShortRefAudio
from falkit.plan_status import PlanStatus

H3_REFS = "minimax/h3/reference-to-video"
H3_TEXT = "minimax/h3/text-to-video"
SEEDANCE_REFS = "bytedance/seedance-2.5/reference-to-video"


def shot_taking(field: str, endpoint: str = H3_REFS) -> dict[str, object]:
    """A shot that takes the output of `voice` in `field`, a list or one link."""
    value: object = ["@ref:voice"] if field.endswith("urls") else "@ref:voice"
    return request(
        id="shot",
        endpoint=endpoint,
        input={"prompt": "she answers", field: value},
        depends_on=["voice"],
    )


def line(seconds: float | None) -> Call:
    probe = None if seconds is None else {"duration_s": seconds, "has_audio": True}
    return Call("toolu_1", VOICE, {"text": "Good morning"}, probe=probe)


def status_with(shot: dict[str, object], *calls: Call) -> PlanStatus:
    return status_for(plan_of(voice(), shot), *calls)


@pytest.fixture
def finder() -> ShortRefAudio:
    return ShortRefAudio(shipped_models())


class TestShortFetchedSound:
    def test_a_reference_voice_under_two_seconds_is_a_problem_of_the_request(
        self, finder: ShortRefAudio
    ) -> None:
        status = status_with(shot_taking("reference_audio_urls"), line(1.567))

        assert finder.problems(status) == {
            "shot": (
                "input/reference_audio_urls[0] holds @ref:voice, whose fetched sound lasts 1.567 s,"
                f" and {H3_REFS} takes at least 2 s; draw voice again longer, or pad its file to"
                " 2 s and pass it as a @file:",
            )
        }

    def test_a_target_audio_is_held_to_its_own_minimum(self, finder: ShortRefAudio) -> None:
        status = status_with(shot_taking("target_audio_url", H3_TEXT), line(1.9))

        [problem] = finder.problems(status)["shot"]

        assert f"{H3_TEXT} takes at least 2 s" in problem

    @pytest.mark.parametrize(
        ("shot", "seconds"),
        [
            pytest.param(shot_taking("reference_audio_urls"), 2.0, id="exactly the minimum"),
            pytest.param(shot_taking("reference_audio_urls"), None, id="a file never measured"),
            pytest.param(
                shot_taking("reference_audio_urls", SEEDANCE_REFS),
                1.0,
                id="a model with no minimum",
            ),
            pytest.param(shot_taking("image_urls"), 1.0, id="a field that is not sound"),
        ],
    )
    def test_nothing_is_found_where_no_minimum_is_broken(
        self, finder: ShortRefAudio, shot: dict[str, object], seconds: float | None
    ) -> None:
        assert finder.problems(status_with(shot, line(seconds))) == {}

    def test_a_line_not_drawn_yet_is_no_problem(self, finder: ShortRefAudio) -> None:
        assert finder.problems(status_with(shot_taking("reference_audio_urls"))) == {}

    def test_the_arguments_must_be_what_they_are_named(self) -> None:
        with pytest.raises(ValueError, match="models must be Models"):
            ShortRefAudio("models")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="status must be a PlanStatus"):
            ShortRefAudio(shipped_models()).problems("status")  # type: ignore[arg-type]
