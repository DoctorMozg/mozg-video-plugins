"""The sentence that asks a video model for one shot, and the shots that are left without it."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import replace

import pytest
from dramakit.catalog import Catalog
from dramakit.export_video_prompt import ShotView, compose_video_prompt
from dramakit.package import Camera, Package
from dramakit.profile_values import VideoPart
from export_docs import LIP_SYNC, Json, MakeSubject, plan_of, request, with_profile
from vocab_docs import found

ONE_SHOT = "One continuous shot, no cuts."
HOLDS = "The camera stays locked off and the framing holds."
CUTS = "vocab.internal_cuts"
LOGGER = "dramakit.export_video_prompt"
# Words that ask for a better picture and say nothing about the shot.
QUALITY_WORDS = ("masterpiece", "quality", "detailed", "cinematic", "stunning", "beautiful", "4k")
# A digit, a reference marker or a snake_case field name: what a fixed sentence must not carry.
LEAKS = re.compile(r"[0-9@_]")
# The documented way to write an internal cut: the set-ups in order, each with its seconds.
INTERNAL_CUT = (
    "0 to 9 s: close-up of hands on a lock, light handheld. Cut at 9 s. "
    "9 to 16 s: wide from the doorway, low angle, slow push in."
)

MakePackage = Callable[..., Package]
MakeView = Callable[..., ShotView]


def prompt_of(
    make_subject: MakeSubject,
    shot_id: str,
    edits: Json | None = None,
    *,
    catalog: Catalog | None = None,
) -> str:
    export = plan_of(make_subject, edits, catalog=catalog)
    return str(request(export, shot_id)["input"]["prompt"])


def cutting(text: str) -> Json:
    """Edits that give shot s02 three causal beats in 10 s and a cut worded in its action."""
    return {
        "shots[1].planned_s": 10,
        "shots[1].causal_beats": ["he coils", "he turns", "he waves"],
        "shots[1].action": text,
    }


@pytest.fixture
def make_view(make_package: MakePackage) -> MakeView:
    """The view of shot s02 of the harbour package, with fields of the shot changed."""
    shot = make_package().shot("s02")
    assert shot is not None

    def make(**changes: object) -> ShotView:
        return ShotView(shot=replace(shot, **changes))  # type: ignore[arg-type]

    return make


class TestWhereTheSentenceStands:
    @pytest.mark.parametrize(
        ("shot_id", "edits", "closing"),
        [
            pytest.param(
                "s01",
                None,
                "Camera: wide shot, eye level, push in; slow, until the nearest boat fills the "
                f"lower third. {ONE_SHOT} Audio: the natural ambience of the setting, no music; "
                "nobody speaks and every mouth stays closed.",
                id="a shot with ambience",
            ),
            pytest.param(
                "s03",
                None,
                f"Camera: wide shot, eye level, static. {HOLDS} {ONE_SHOT} "
                "Ending state: the boat is a body length from the pier and he is seated.",
                id="a shot with no audio",
            ),
            pytest.param(
                "s02",
                LIP_SYNC,
                f"Camera: medium shot, eye level, static. {HOLDS} {ONE_SHOT} "
                "Audio: @Audio1 carries the voice of the fisherman;",
                id="a lip-sync shot",
            ),
        ],
    )
    def test_it_closes_the_camera_line_and_comes_once_before_what_follows(
        self, make_subject: MakeSubject, shot_id: str, edits: Json | None, closing: str
    ) -> None:
        prompt = prompt_of(make_subject, shot_id, edits)

        assert (closing in prompt, prompt.count(ONE_SHOT)) == (True, 1)

    @pytest.mark.parametrize("shot_id", ["s01", "s02", "s03", "s04"])
    def test_every_generated_shot_of_the_example_has_it_once(
        self, make_subject: MakeSubject, shot_id: str
    ) -> None:
        assert prompt_of(make_subject, shot_id).count(ONE_SHOT) == 1

    def test_a_continuous_shot_opens_with_its_tail_and_still_has_it(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, "s03")

        assert (
            prompt.startswith("Continue after the final moment of @Video1;"),
            ONE_SHOT in prompt,
        ) == (
            True,
            True,
        )

    def test_a_profile_that_puts_the_camera_first_moves_the_sentence_with_it(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        parts = (VideoPart.CAMERA, VideoPart.ACTION)
        catalog = with_profile(
            shipped_catalog, "generators", prompt_parts=parts, prompt_parts_on_frame=parts
        )

        assert prompt_of(make_subject, "s02", catalog=catalog) == (
            f"Camera: medium shot, eye level, static. {HOLDS} {ONE_SHOT} "
            "A fisherman in a yellow oilskin coat coils a wet rope on the pier."
        )

    def test_a_profile_without_the_camera_part_has_no_sentence(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        catalog = with_profile(
            shipped_catalog,
            "generators",
            prompt_parts=(VideoPart.ACTION,),
            prompt_parts_on_frame=(VideoPart.ACTION,),
        )

        assert prompt_of(make_subject, "s02", catalog=catalog) == (
            "A fisherman in a yellow oilskin coat coils a wet rope on the pier."
        )


class TestShotsThatNameACut:
    @pytest.mark.parametrize(
        ("field", "text"),
        [
            pytest.param("action", "Wide on the pier. Cut to a close-up of the rope.", id="action"),
            pytest.param("start_state", "the pier at dawn, then a jump cut", id="start state"),
            pytest.param("end_state", "the rope is coiled. Cut at 4 s", id="end state"),
            pytest.param("camera.note", "wide, then intercut with the dial", id="camera note"),
        ],
    )
    def test_a_cut_in_a_text_the_prompt_says_leaves_the_sentence_out(
        self, make_subject: MakeSubject, field: str, text: str
    ) -> None:
        assert ONE_SHOT not in prompt_of(make_subject, "s02", {f"shots[1].{field}": text})

    @pytest.mark.parametrize("other", ["s01", "s03", "s04"])
    def test_the_other_shots_keep_the_sentence(self, make_subject: MakeSubject, other: str) -> None:
        edits = {"shots[1].action": "Wide on the pier. Cut to a close-up of the rope."}

        assert ONE_SHOT in prompt_of(make_subject, other, edits)

    def test_an_internal_cut_written_second_by_second_is_left_as_it_is(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"shots[1].planned_s": 16, "shots[1].camera.note": INTERNAL_CUT}

        prompt = prompt_of(make_subject, "s02", edits)

        assert (INTERNAL_CUT in prompt, ONE_SHOT in prompt) == (True, False)

    def test_a_shot_as_long_as_that_but_with_no_cut_named_has_it(
        self, make_subject: MakeSubject
    ) -> None:
        assert ONE_SHOT in prompt_of(make_subject, "s02", {"shots[1].planned_s": 16})

    def test_a_cut_in_a_causal_beat_does_not_count_since_no_prompt_says_it(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"shots[1].causal_beats": ["Cut to the dial."]}

        assert ONE_SHOT in prompt_of(make_subject, "s02", edits)

    def test_the_words_of_the_cast_are_not_read(self, make_subject: MakeSubject) -> None:
        edits = {"characters[0].identity_anchors.outfit": "yellow oilskin coat cut to the knee"}

        prompt = prompt_of(make_subject, "s02", edits)

        assert ("cut to the knee" in prompt, ONE_SHOT in prompt) == (True, True)

    @pytest.mark.parametrize(
        "action",
        [
            pytest.param("He cuts the rope with a knife.", id="the verb"),
            pytest.param("A cut finger drips on the pier.", id="a wound"),
        ],
    )
    def test_the_plain_senses_of_the_verb_leave_it_in(
        self, make_subject: MakeSubject, action: str
    ) -> None:
        assert ONE_SHOT in prompt_of(make_subject, "s02", {"shots[1].action": action})


class TestTheListSht018Reads:
    @pytest.mark.parametrize(
        "phrase",
        [
            pytest.param("Cut to a close-up of the rope", id="a cut to"),
            pytest.param("A jump cut to the boat", id="a named kind of cut"),
            pytest.param("Intercut with the dial", id="intercut"),
            pytest.param("The pier. Cut at 4 s. The rope", id="a cut on a second"),
        ],
    )
    def test_a_wording_that_is_flagged_as_a_cut_is_left_without_the_sentence(
        self, make_subject: MakeSubject, phrase: str
    ) -> None:
        edits = cutting(phrase)

        flagged = found(CUTS, make_subject(edits))

        assert (len(flagged), ONE_SHOT in prompt_of(make_subject, "s02", edits)) == (1, False)

    @pytest.mark.parametrize(
        "phrase",
        [
            pytest.param("He cuts the rope with a knife", id="the verb"),
            pytest.param("A haircut for the fisherman", id="a haircut"),
        ],
    )
    def test_a_wording_that_is_not_flagged_keeps_the_sentence(
        self, make_subject: MakeSubject, phrase: str
    ) -> None:
        edits = cutting(phrase)

        flagged = found(CUTS, make_subject(edits))

        assert (len(flagged), ONE_SHOT in prompt_of(make_subject, "s02", edits)) == (0, True)


class TestTheSentenceItself:
    def test_it_carries_no_field_limit_or_link(self) -> None:
        assert LEAKS.search(ONE_SHOT) is None

    @pytest.mark.parametrize("word", QUALITY_WORDS)
    def test_it_holds_no_generic_word_of_quality(self, word: str) -> None:
        assert word not in ONE_SHOT.lower()

    @pytest.mark.parametrize("camera", [None, Camera(), Camera(note=" \n ")])
    def test_a_shot_that_says_nothing_of_its_camera_still_asks_for_one_shot(
        self, make_view: MakeView, camera: Camera | None
    ) -> None:
        assert compose_video_prompt(make_view(camera=camera), (VideoPart.CAMERA,)).text == ONE_SHOT


class TestWhatIsLogged:
    def test_a_cut_that_takes_the_sentence_away_is_told_at_debug(
        self, make_view: MakeView, caplog: pytest.LogCaptureFixture
    ) -> None:
        view = make_view(action="Wide on the pier. Cut to a close-up of the rope.")

        with caplog.at_level(logging.DEBUG, logger=LOGGER):
            compose_video_prompt(view, (VideoPart.CAMERA,))

        assert [record.getMessage() for record in caplog.records] == [
            "shot s02 names a cut ('Cut to'), so its prompt does not ask for one shot"
        ]

    def test_a_shot_that_keeps_the_sentence_says_nothing(
        self, make_view: MakeView, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.DEBUG, logger=LOGGER):
            compose_video_prompt(make_view(), (VideoPart.CAMERA,))

        assert caplog.records == []
