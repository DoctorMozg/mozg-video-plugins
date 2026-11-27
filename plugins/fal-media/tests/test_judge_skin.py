"""A still's skin colour against the face references, less those whose own colour was lost."""

from __future__ import annotations

import pytest
from fal_judge_docs import a_clip_request, answer_of, fixable, person, refs, shows, still, toy_plan
from fal_plan_docs import Json, parsed
from falkit.judge_decision import Faults, Standing, decide
from falkit.judge_sheet import Sheet, SheetQuestion, build_sheet
from falkit.judge_skin import (
    COLOUR_HOLDS_KEY,
    COLOUR_TAG,
    SKIN_KEY,
    ReferenceColours,
    skin_questions,
    take_colour_questions,
)
from falkit.plan_shows import RequestShows

TOM = person("Tom")
TOM_TWICE = person("Tom", references=["@ref:tom-sheet", "@ref:tom-side"])
PLATES = (
    still("tom-sheet", shows=shows(people=[TOM])),
    still("tom-side", shows=shows(people=[TOM])),
    still("mara-sheet", shows=shows(people=[person("Mara")])),
)


def scene(*sources: str, people: list[Json] | None = None, **parts: object) -> Json:
    """A still drawn from the plates named, showing Tom or the people given."""
    return still(
        "scene",
        input={"prompt": "Tom on the pier", **refs(*sources)},
        depends_on=list(sources),
        shows=shows(people=people or [TOM], **parts),
    )


TWICE = scene("tom-sheet", "tom-side", people=[TOM_TWICE])


def sheet(request: Json, colours: ReferenceColours | None = None) -> Sheet:
    plan = parsed(toy_plan(*PLATES, request))
    step = plan.step(str(request["id"]))
    assert step is not None
    return build_sheet(plan, step, reference_colours=colours)


def skin(of: Sheet) -> dict[str, SheetQuestion]:
    return {q.key: q for q in of.questions if q.key.startswith(SKIN_KEY)}


def skin_notes(of: Sheet) -> list[str]:
    return [note for note in of.notes if "skin colour" in note]


def lost(*labels: str) -> ReferenceColours:
    return ReferenceColours(lost=frozenset(labels))


class TestTheSkinQuestion:
    def test_a_person_with_a_reference_is_asked_the_skin_colour_of_it(self) -> None:
        [question] = skin(sheet(scene("tom-sheet"))).values()

        assert (question.key, question.severity, question.tag) == (
            f"{SKIN_KEY}:Tom",
            "major",
            COLOUR_TAG,
        )
        assert question.labels == ("R1",)
        assert (
            question.ask == "Does the skin of Tom have the colour it has in reference picture R1?"
        )
        assert "grey, ashen, washed out" in question.look_for

    def test_several_references_are_each_compared(self) -> None:
        question = skin(sheet(TWICE))[f"{SKIN_KEY}:Tom"]

        assert question.labels == ("R1", "R2")
        assert "reference pictures R1, R2?" in question.ask
        assert "with each of them" in question.look_for

    def test_each_person_is_held_against_their_own_picture(self) -> None:
        both = scene("tom-sheet", "mara-sheet", people=[TOM, person("Mara")])

        found = skin(sheet(both))

        assert {key: q.labels for key, q in found.items()} == {
            f"{SKIN_KEY}:Tom": ("R1",),
            f"{SKIN_KEY}:Mara": ("R2",),
        }

    def test_it_comes_after_every_critical_question_and_before_the_minor_ones(self) -> None:
        questions = sheet(scene("tom-sheet")).questions
        place = [q.key for q in questions].index(f"{SKIN_KEY}:Tom")

        assert "critical" not in {q.severity for q in questions[place:]}
        assert "minor" not in {q.severity for q in questions[:place]}

    def test_a_grey_skin_buys_the_still_a_fix_filed_under_colour(self) -> None:
        grey = fixable("the face and hands of Tom are grey, where R1 shows warm skin")

        answer = answer_of(sheet(scene("tom-sheet")), **{f"{SKIN_KEY}:Tom": grey})

        assert answer.tags() == (COLOUR_TAG,)
        assert decide(Faults.of(answer), Standing("image", 0, False, ())).decision == "fix"

    @pytest.mark.parametrize(
        "request_",
        [
            scene("tom-sheet", people=[person("Tom", face="hidden")]),
            scene("tom-sheet", people=[person("Tom", face="out_of_frame")]),
            scene(),
            scene("tom-sheet", palette="monochrome"),
        ],
        ids=["hidden face", "face out of frame", "no reference", "monochrome palette"],
    )
    def test_no_skin_to_compare_asks_nothing_and_says_nothing(self, request_: Json) -> None:
        found = sheet(request_)

        assert skin(found) == {}
        assert skin_notes(found) == []

    def test_a_take_is_not_asked_its_first_frame_is(self) -> None:
        take = a_clip_request(
            "shot",
            input={"duration": "4", "prompt": "Tom", "reference_image_urls": ["@ref:tom-sheet"]},
            depends_on=["tom-sheet"],
            shows=shows(people=[TOM]),
        )

        found = sheet(take)

        assert "face_unlike:Tom" in {q.key for q in found.questions}
        assert skin(found) == {}


class TestTheReferencesOwnColour:
    def test_with_nothing_found_every_reference_is_compared_without_a_note(self) -> None:
        found = sheet(TWICE)

        assert skin(found)[f"{SKIN_KEY}:Tom"].labels == ("R1", "R2")
        assert skin_notes(found) == []

    def test_a_reference_that_lost_its_colour_is_left_out_and_named(self) -> None:
        found = sheet(TWICE, lost("R1"))

        assert skin(found)[f"{SKIN_KEY}:Tom"].labels == ("R2",)
        assert "reference picture R2?" in skin(found)[f"{SKIN_KEY}:Tom"].ask
        assert skin_notes(found) == [
            "skin colour of Tom leaves out R1: found to have lost colour when judged"
        ]

    def test_when_every_reference_lost_its_colour_nothing_is_asked(self) -> None:
        found = sheet(TWICE, lost("R1", "R2"))

        assert skin(found) == {}
        assert skin_notes(found) == [
            "no skin colour question for Tom: every reference (R1, R2) was found to have lost "
            "colour when judged"
        ]

    def test_a_reference_never_measured_is_compared_and_named(self) -> None:
        found = sheet(TWICE, ReferenceColours(unmeasured=frozenset({"R2"})))

        assert skin(found)[f"{SKIN_KEY}:Tom"].labels == ("R1", "R2")
        assert skin_notes(found) == [
            "skin colour of Tom: the colour of R2 was not measured, so a grey reference is not "
            "ruled out"
        ]

    def test_a_lost_and_an_unmeasured_reference_are_named_apart(self) -> None:
        colours = ReferenceColours(lost=frozenset({"R1"}), unmeasured=frozenset({"R2"}))

        found = sheet(TWICE, colours)

        assert skin(found)[f"{SKIN_KEY}:Tom"].labels == ("R2",)
        assert skin_notes(found) == [
            "skin colour of Tom leaves out R1: found to have lost colour when judged",
            "skin colour of Tom: the colour of R2 was not measured, so a grey reference is not "
            "ruled out",
        ]

    def test_the_colour_of_a_picture_no_face_is_held_against_changes_nothing(self) -> None:
        assert sheet(TWICE, lost("R5")) == sheet(TWICE)

    def test_a_lost_reference_moves_the_fingerprint(self) -> None:
        assert sheet(TWICE, lost("R1")).fingerprint != sheet(TWICE).fingerprint


class TestTheInputs:
    def test_a_picture_cannot_be_lost_and_not_measured_at_once(self) -> None:
        with pytest.raises(ValueError, match="R1 cannot be lost and not measured at once"):
            ReferenceColours(lost=frozenset({"R1", "R2"}), unmeasured=frozenset({"R1"}))

    def test_the_colours_of_the_references_sort_into_lost_and_not_measured(self) -> None:
        found = ReferenceColours.of({"R1": "lost", "R2": "unmeasured", "R3": "kept"})

        assert found == ReferenceColours(frozenset({"R1"}), frozenset({"R2"}))

    def test_a_take_is_refused_reference_colours(self) -> None:
        plan = parsed(toy_plan(a_clip_request("shot")))
        step = plan.step("shot")
        assert step is not None

        with pytest.raises(ValueError, match="skin colour is asked of a picture, and shot makes"):
            build_sheet(plan, step, reference_colours=ReferenceColours())

    @pytest.mark.parametrize(
        ("shown", "colours", "message"),
        [
            (RequestShows(), "lost", "colours must be ReferenceColours"),
            ({"people": []}, ReferenceColours(), "shows must be RequestShows"),
        ],
        ids=["colours", "shows"],
    )
    def test_skin_questions_refuses_what_is_not_its_type(
        self, shown: object, colours: object, message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            skin_questions(shown, {}, colours)  # type: ignore[arg-type]


class TestTheColourOfATake:
    """A take drifts from the colour of its first frame, which the still's skin question never
    sees: reviewed takes turned the whole frame, or one figure, grey from about 1.3 s on.
    """

    def test_it_compares_every_cell_with_the_first_and_names_the_light_colours_of_the_place(
        self,
    ) -> None:
        found = shows(
            people=[TOM],
            place={"name": "pier", "lighting": "amber tower lights, a blue-black sky"},
        )

        [question] = take_colour_questions(RequestShows.read(found, "shows"))

        assert (question.key, question.severity, question.tag) == (
            COLOUR_HOLDS_KEY,
            "major",
            "colour",
        )
        assert question.timed
        assert question.evidence_required
        assert "first cell" in question.look_for
        assert "amber tower lights, a blue-black sky" in question.look_for
        assert "one person or one part of the picture is grey" in question.look_for
        assert "their references" in question.look_for

    def test_a_place_without_lighting_still_gets_the_question_without_a_light_clause(self) -> None:
        [question] = take_colour_questions(RequestShows.read(shows(people=[TOM]), "shows"))

        assert "names:" not in question.look_for

    def test_a_drain_is_a_fail_by_default_and_a_declared_look_exempts_it_only_with_references(
        self,
    ) -> None:
        [question] = take_colour_questions(None)
        text = question.look_for

        assert text.index("fail by default") < text.index("only when both hold")
        assert "references that hold colour exempts nothing" in text

    def test_a_picture_drawn_without_colour_on_purpose_is_not_asked(self) -> None:
        assert take_colour_questions(RequestShows.read(shows(palette="monochrome"), "shows")) == []

    def test_a_request_that_says_nothing_of_what_it_shows_is_asked_too(self) -> None:
        [question] = take_colour_questions(None)

        assert question.key == COLOUR_HOLDS_KEY

    def test_what_is_no_shows_is_refused(self) -> None:
        with pytest.raises(ValueError, match="shows must be RequestShows or None"):
            take_colour_questions({"palette": "full"})  # type: ignore[arg-type]
