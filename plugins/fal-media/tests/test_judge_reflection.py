"""The reflection question and the question of a frame the prompt keeps clear."""

from __future__ import annotations

import pytest
from fal_judge_docs import a_clip_request, person, place, prop, shows, still
from fal_motion_docs import scan_of, sheet_for
from fal_plan_docs import Json
from falkit.judge_questions import shipped_questions
from falkit.judge_reflection import (
    REFLECTION_KEY,
    STAYS_CLEAR_KEY,
    clear_clause,
    reflection_questions,
    stays_clear_questions,
)
from falkit.judge_sheet import Sheet
from falkit.judge_shows import Asked

MIRRORED = place("the roof", spec="a flat roof with a tall wall of mirrored panels along one edge")
KEPT_CLEAR = "Close on her hands. No head, shoulder or body comes into the frame. She waits."


def clip(prompt: str = "waves", **changes: object) -> Json:
    return a_clip_request(input={"duration": "4", "prompt": prompt}) | changes


def sheet(*requests: Json) -> Sheet:
    return sheet_for(*requests, scan=scan_of(48) if requests[-1]["kind"] == "video" else None)


def asked(found: Sheet, key: str) -> list[str]:
    return [question.look_for for question in found.questions if question.key == key]


def reflection(**parts: object) -> list[str]:
    return asked(sheet(clip(shows=shows(**parts))), REFLECTION_KEY)


class TestTheReflectionQuestion:
    @pytest.mark.parametrize(
        "parts",
        [
            {"place": MIRRORED},
            {"place": place("the hall of mirrors")},
            {"place": place("the underpass", spec="walled with tall glass panels")},
            {"props": [prop("hand mirror", 25)]},
        ],
        ids=["a mirrored wall", "a mirror in the name", "glass panels", "a mirror to hold"],
    )
    def test_it_is_asked_where_the_shows_name_a_mirror_or_glass(self, parts: Json) -> None:
        assert len(reflection(**parts)) == 1

    @pytest.mark.parametrize(
        "parts",
        [{"place": place("the pier")}, {"props": [prop("reading glasses", 14, "width")]}, {}],
        ids=["no glass", "glasses are no glass", "nothing shown"],
    )
    def test_it_is_not_asked_elsewhere(self, parts: Json) -> None:
        assert reflection(**parts) == []

    def test_it_is_critical_and_asked_of_a_picture_too(self) -> None:
        found = sheet(still(shows=shows(place=MIRRORED)))
        [question] = [q for q in found.questions if q.key == REFLECTION_KEY]

        assert (question.severity, question.tag) == ("critical", "artefact")
        assert question.ask == (
            "Does each mirror and glass in view show only what stands in front of it, "
            "with nobody inside it?"
        )
        assert "a figure inside the glass that copies nobody in front of it" in question.look_for

    def test_a_person_in_front_of_the_glass_drawn_inside_it_fails(self) -> None:
        """A reviewer named a take where she stands inside the mirror (real space and reflection
        confused, from 1.71 s); the question asked only about a figure that copies nobody, and
        judges passed it with both people at the glass.
        """
        found = sheet(still(shows=shows(place=MIRRORED)))
        [question] = [q for q in found.questions if q.key == REFLECTION_KEY]

        assert "a person who stands in front of the glass and is drawn inside it" in (
            question.look_for
        )
        assert "the pane then reads as an opening, not a surface" in question.look_for

    def test_a_person_meant_to_be_seen_in_the_glass_has_a_question_of_their_own(self) -> None:
        mara = person(seen_in="the shop window")
        found = sheet(clip(shows=shows(people=[mara])))

        [own] = [q for q in found.questions if q.key == f"{REFLECTION_KEY}_of:Mara"]

        assert own.severity == "critical"
        assert "the shop window" in own.ask
        assert "stands inside the glass" in own.look_for
        assert "Judge Mara only" in own.look_for

    def test_a_figure_planned_inside_the_glass_with_nobody_in_front_is_judged_not_skipped(
        self,
    ) -> None:
        """Every judge of a round answered unverified here, which only forced flags."""
        found = sheet(clip(shows=shows(people=[person("Mara", seen_in="the mirror")])))
        [own] = [q for q in found.questions if q.key == "reflection_of:Mara"]

        assert "Answer unverified" not in own.look_for
        assert "stands in front of the glass nowhere in the picture" in own.look_for
        assert "the figure seen in the glass is Mara" in own.look_for
        assert "any person who stands inside the glass and should not be there" in own.look_for
        assert "nobody in front" in own.ask

    def test_the_in_front_case_keeps_its_wording(self) -> None:
        found = sheet(clip(shows=shows(people=[person("Mara", seen_in="the mirror")])))
        [own] = [q for q in found.questions if q.key == "reflection_of:Mara"]

        assert "Pass only when the figure there copies Mara: the same clothes and pose" in (
            own.look_for
        )
        assert "Fail when a figure of Mara stands inside the glass, in a space behind the pane" in (
            own.look_for
        )

    def test_the_shared_question_leaves_that_person_to_their_own(self) -> None:
        mara = person(seen_in="the shop window")

        [look] = reflection(people=[mara])

        assert look.endswith(
            "Mara is meant to be seen in the shop window and has a question of their own: "
            "judge everyone else here."
        )
        assert "no fault" not in look

    def test_no_such_question_is_asked_for_a_person_with_no_glass(self) -> None:
        found = sheet(clip(shows=shows(people=[person()], place=MIRRORED)))

        assert [q.key for q in found.questions if q.key.startswith(REFLECTION_KEY)] == [
            REFLECTION_KEY
        ]

    def test_two_such_people_have_a_question_each(self) -> None:
        both = [person("Mara", seen_in="the mirror"), person("Ivo", seen_in="the mirror")]

        found = sheet(clip(shows=shows(people=both)))

        own = sorted(q.key for q in found.questions if q.key.startswith("reflection_of"))
        assert own == [
            "reflection_of:Ivo",
            "reflection_of:Mara",
        ]

    def test_a_premise_of_a_reflection_asks_it_and_spares_the_figure_it_asks_for(self) -> None:
        [look] = asked(sheet(clip(premise=["reflection"])), REFLECTION_KEY)

        assert look.endswith(
            "The shot's premise puts a figure in the glass on purpose: the one the prompt places "
            "inside it, with nobody in front, is no fault. Judge everyone else as above: a person "
            "the prompt stands in front of the glass must show on its face as a reflection, never "
            "inside it, and a reflection that breaks up or smears is a fault."
        )

    def test_another_premise_asks_nothing(self) -> None:
        assert asked(sheet(clip(premise=["strike_break"])), REFLECTION_KEY) == []

    def test_what_is_no_shows_is_refused(self) -> None:
        with pytest.raises(ValueError, match="shows must be RequestShows or None"):
            reflection_questions({"place": "a mirror"})  # type: ignore[arg-type]


class TestTheClearFrame:
    @pytest.mark.parametrize(
        ("prompt", "clause"),
        [
            (KEPT_CLEAR, "No head, shoulder or body comes into the frame"),
            ("A wide street at dawn; nobody enters.", "nobody enters"),
            ("She turns. No one else walks into the shot", "No one else walks into the shot"),
            (
                "He sits by the door, the frame stays empty behind him.",
                "He sits by the door, the frame stays empty behind him",
            ),
            (
                "Close on a glass panel: her hand comes in from the left; her head, her shoulders "
                "and her other hand stay out of the frame to the left. Her palm waves.",
                "her head, her shoulders and her other hand stay out of the frame to the left",
            ),
            ("His face stays out of shot.", "His face stays out of shot"),
        ],
    )
    def test_the_sentence_that_keeps_the_frame_clear_is_found(
        self, prompt: str, clause: str
    ) -> None:
        assert clear_clause(prompt) == clause

    @pytest.mark.parametrize(
        "prompt",
        [
            "She walks into the room.",
            "No rain falls on the pier.",
            "Nobody. The frame is wide and someone enters.",
            "He stays out of the rain under the arch.",
            "Her head stays level and her hand stays in the frame.",
            None,
        ],
    )
    def test_a_prompt_that_does_not_finds_none(self, prompt: str | None) -> None:
        assert clear_clause(prompt) is None
        assert stays_clear_questions(prompt) == []

    def test_its_question_is_critical_timed_and_quotes_the_prompt(self) -> None:
        [question] = stays_clear_questions(KEPT_CLEAR)

        assert question == Asked(
            STAYS_CLEAR_KEY,
            "critical",
            "extra_person",
            'Does the frame stay clear as the prompt says: "No head, shoulder or body comes into '
            'the frame"?',
            question.look_for,
            timed=True,
        )
        assert "even for one cell, and name the cells where it shows" in question.look_for

    def test_a_take_is_asked_it_and_a_picture_is_not(self) -> None:
        picture = still(input={"prompt": KEPT_CLEAR, "resolution": "2K"})

        assert len(asked(sheet(clip(KEPT_CLEAR)), STAYS_CLEAR_KEY)) == 1
        assert asked(sheet(picture), STAYS_CLEAR_KEY) == []

    def test_the_gaze_question_leaves_the_clear_frame_to_it(self) -> None:
        [gaze] = [q for q in shipped_questions().questions if q.id == "gaze_position"]

        assert gaze.severity == "minor"
        assert gaze.look_for.endswith(
            "Where the sheet asks whether the frame stays clear, a person who comes into it is "
            "judged there and not here."
        )

    def test_what_is_no_text_is_refused(self) -> None:
        with pytest.raises(ValueError, match="prompt must be a text or None, got 3"):
            clear_clause(3)  # type: ignore[arg-type]
