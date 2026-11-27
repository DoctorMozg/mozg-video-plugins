"""The question sheet of one request: what is asked, in which order, and when it has changed."""

from __future__ import annotations

from dataclasses import replace

import pytest
from fal_judge_docs import (
    everything_passes,
    person,
    place,
    prop,
    refs,
    sheet_in,
    sheet_of,
    shows,
    still,
    toy_plan,
)
from fal_plan_docs import CLIP, Json, parsed, plan, request
from fal_plan_docs import voice as speech
from falkit.judge_answer import check_answer
from falkit.judge_colour import ColourKept
from falkit.judge_fix_prompt import fix_prompt
from falkit.judge_questions import shipped_questions
from falkit.judge_sheet import (
    COLOUR_FIX,
    COLOUR_KEY,
    ColourLoss,
    Sheet,
    SheetQuestion,
    build_sheet,
    colour_loss,
    person_references,
)
from falkit.ledger_cli_write import Refusal


def keys(sheet: Sheet) -> list[str]:
    return [q.key for q in sheet.questions]


def general(kind: str) -> list[str]:
    return [q.id for q in shipped_questions().for_kind(kind)]


class TestWhichQuestions:
    def test_a_request_without_shows_gets_the_general_questions_of_its_kind(self) -> None:
        sheet = sheet_of(still("scene"))

        assert sorted(keys(sheet)) == sorted(general("image"))
        assert sheet.notes == ()

    def test_a_take_is_asked_what_a_picture_is_not(self) -> None:
        clip = request(id="shot", endpoint=CLIP, input={"duration": "4", "prompt": "waves"})

        video, picture = keys(sheet_of(clip)), keys(sheet_of(still("scene")))

        assert {"morphing", "scene_flash"} <= set(video)
        assert not {"morphing", "scene_flash"} & set(picture)

    def test_a_request_that_makes_sound_cannot_be_judged(self) -> None:
        plan = parsed(toy_plan(speech(id="v")))
        step = plan.step("v")
        assert step is not None

        with pytest.raises(ValueError, match="the judge looks at pictures and videos"):
            build_sheet(plan, step)

    def test_shows_add_their_questions_to_the_general_ones(self) -> None:
        sheet = sheet_of(still("scene", shows=shows(people=[person()], place=place())))

        assert {"extra_person", "wardrobe:Mara", "location"} <= set(keys(sheet))
        assert set(general("image")) <= set(keys(sheet))

    def test_a_position_in_a_plan_of_0_11_is_asked_of_the_picture_and_the_take(self) -> None:
        clerk = person("The Clerk", placed="inside the booth")
        lamp = prop("the lamp", 30) | {"placed": "on the desk"}
        for step in (
            still("scene", shows=shows(people=[clerk], props=[lamp])),
            request(id="scene", kind="video", shows=shows(people=[clerk], props=[lamp])),
        ):
            read = parsed(plan(step, contract_version="0.11.0"))

            sheet = build_sheet(read, read.steps[0])

            asks = {q.key: q.ask for q in sheet.questions}
            assert asks["placement:The Clerk"] == "Is The Clerk inside the booth?"
            assert asks["placement:the lamp"] == "Is the lamp on the desk?"

    def test_a_plan_without_positions_asks_none(self) -> None:
        sheet = sheet_of(still("scene", shows=shows(people=[person()], props=[prop("rope", 30)])))

        assert not [key for key in keys(sheet) if key.startswith("placement")]


class TestSizePairs:
    def test_a_sheet_asks_at_most_six_size_questions_and_says_what_it_left_out(self) -> None:
        props = [prop(f"prop{n}", 10 + n) for n in range(5)]
        sheet = sheet_of(still("scene", shows=shows(people=[], props=props)))

        scale = [q for q in sheet.questions if q.scale is not None]

        assert len(scale) == 6
        assert any("4 more size pair(s) are not asked" in note for note in sheet.notes)

    def test_props_beside_a_person_are_measured_against_the_person_only(self) -> None:
        props = [prop("shard", 60), prop("bat", 84, "length")]
        sheet = sheet_of(still("scene", shows=shows(people=[person("Mara")], props=props)))

        assert [q.key for q in sheet.questions if q.scale is not None] == [
            "scale:shard/Mara",
            "scale:bat/Mara",
        ]

    def test_props_with_no_person_to_measure_against_are_measured_against_each_other(self) -> None:
        props = [prop("shard", 60), prop("bat", 84, "length")]
        sheet = sheet_of(still("scene", shows=shows(people=[], props=props)))

        assert [q.key for q in sheet.questions if q.scale is not None] == ["scale:shard/bat"]


def scale_keys(sheet: Sheet) -> list[str]:
    return [q.key for q in sheet.questions if q.scale is not None]


def a_take(**changes: object) -> Json:
    shown = shows(people=[person("Mara", height_cm=170)], props=[prop("sedan", 520, "length")])
    prompt = "Mara beside the sedan on the lot."
    return (
        request(id="shot", endpoint=CLIP, input={"duration": "4", "prompt": prompt}, shows=shown)
        | changes
    )


class TestSizePairsWhereBothCanBeSeen:
    def test_a_plate_that_does_not_name_the_second_subject_gets_no_size_question(self) -> None:
        shown = shows(people=[person("Mara", height_cm=170)], props=[prop("sedan", 520, "length")])
        sheet = sheet_of(still("plate", shows=shown, input={"prompt": "Mara, full figure."}))

        assert scale_keys(sheet) == []
        assert any("the sedan is not on this plate" in note for note in sheet.notes)

    def test_a_plate_that_names_both_is_asked_the_size_pair(self) -> None:
        shown = shows(people=[person("Mara", height_cm=170)], props=[prop("sedan", 520, "length")])
        prompt = "Mara, full figure, beside the sedan."
        sheet = sheet_of(still("plate", shows=shown, input={"prompt": prompt}))

        assert scale_keys(sheet) == ["scale:sedan/Mara"]

    def test_a_person_named_only_as_the_owner_of_a_prop_is_not_on_the_plate(self) -> None:
        shown = shows(people=[person("Mara", height_cm=170)], props=[prop("Mara's sedan", 520)])
        sheet = sheet_of(still("plate", shows=shown, input={"prompt": "Mara's sedan, parked."}))

        assert scale_keys(sheet) == []

    @pytest.mark.parametrize("size", ["close-up", "medium close-up", "extreme close-up"])
    def test_a_take_whose_planned_framing_cuts_the_prop_off_gets_no_size_question(
        self, size: str
    ) -> None:
        sheet = sheet_of(a_take(context={"size": size}))

        assert scale_keys(sheet) == []
        assert any(f"a {size} shot, cuts the sedan off" in note for note in sheet.notes)

    @pytest.mark.parametrize("size", ["close-up", "medium close-up"])
    def test_a_close_take_keeps_a_hand_held_prop_against_the_person(self, size: str) -> None:
        shown = shows(
            people=[person("Mara", height_cm=165)],
            props=[prop("sedan", 520, "length"), prop("lunchbox", 25, "length")],
        )
        sheet = sheet_of(a_take(shows=shown, context={"size": size}))

        assert scale_keys(sheet) == ["scale:lunchbox/Mara"]

    def test_an_insert_with_no_stated_size_is_read_as_close(self) -> None:
        over = a_take(id="base")
        sheet = sheet_of(over, a_take(insert={"over": "base", "at_s": 1, "seconds": 1.5}))

        assert scale_keys(sheet) == []

    @pytest.mark.parametrize("size", ["wide", "medium", "full shot"])
    def test_a_wide_enough_take_is_asked_as_before(self, size: str) -> None:
        sheet = sheet_of(a_take(context={"size": size}))

        assert scale_keys(sheet) == ["scale:sedan/Mara"]

    def test_a_close_take_keeps_a_pair_whose_subjects_both_fit(self) -> None:
        shown = shows(props=[prop("licence", 9, "length"), prop("coin", 2, "length")])
        sheet = sheet_of(a_take(shows=shown, context={"size": "extreme close-up"}))

        assert scale_keys(sheet) == ["scale:coin/licence"]


class TestOrder:
    def test_critical_questions_come_first_then_sizes_then_major_then_minor(self) -> None:
        sheet = sheet_of(
            still(
                "scene",
                shows=shows(people=[person()], props=[prop("shard", 40)], place=place("pier")),
            )
        )

        ranks = [q.severity or "scale" for q in sheet.questions]
        order = ["critical", "scale", "major", "minor"]
        assert ranks == sorted(ranks, key=order.index)

    def test_questions_are_numbered_in_that_order_from_one(self) -> None:
        sheet = sheet_of(still("scene", shows=shows(people=[person()])))

        assert [q.id for q in sheet.questions] == [
            f"Q{n}" for n in range(1, len(sheet.questions) + 1)
        ]

    def test_a_general_question_comes_before_one_of_the_same_weight_from_the_shows(self) -> None:
        sheet = sheet_of(still("scene", shows=shows(people=[person()])))

        critical = [q.key for q in sheet.questions if q.severity == "critical"]
        assert critical.index("anatomy") < critical.index("extra_person")

    def test_the_same_plan_always_gives_the_same_sheet(self) -> None:
        one = sheet_of(still("scene", shows=shows(people=[person()], props=[prop("shard", 40)])))
        two = sheet_of(still("scene", shows=shows(people=[person()], props=[prop("shard", 40)])))

        assert [q.id for q in one.questions] == [q.id for q in two.questions]
        assert one.fingerprint == two.fingerprint


class TestFingerprint:
    def test_a_sheet_with_other_questions_has_another_code(self) -> None:
        plain = sheet_of(still("scene"))
        with_people = sheet_of(still("scene", shows=shows(people=[person()])))

        assert plain.fingerprint != with_people.fingerprint

    def test_a_changed_size_changes_the_code_because_the_question_says_it(self) -> None:
        small = sheet_of(still("scene", shows=shows(people=[person()], props=[prop("shard", 40)])))
        large = sheet_of(still("scene", shows=shows(people=[person()], props=[prop("shard", 80)])))

        assert small.fingerprint != large.fingerprint

    def test_two_requests_that_ask_the_same_questions_get_different_codes(self) -> None:
        same = shows(people=[person()], props=[prop("shard", 40)])
        one = sheet_of(still("scene-a", shows=same))
        other = sheet_of(still("scene-b", shows=same))

        assert [(q.key, q.ask) for q in one.questions] == [(q.key, q.ask) for q in other.questions]
        assert one.fingerprint != other.fingerprint

    def test_the_same_request_in_two_plans_gets_different_codes(self) -> None:
        request = still("scene", shows=shows(people=[person()]))
        one = sheet_in(toy_plan(request, plan_id="film-a"), "scene")
        other = sheet_in(toy_plan(request, plan_id="film-b"), "scene")

        assert [(q.key, q.ask) for q in one.questions] == [(q.key, q.ask) for q in other.questions]
        assert one.fingerprint != other.fingerprint

    def test_a_request_whose_prompt_changed_gets_another_code(self) -> None:
        before = sheet_of(still("scene", input={"prompt": "Mara on the pier"}))
        after = sheet_of(still("scene", input={"prompt": "Mara on the quay"}))

        assert before.fingerprint != after.fingerprint

    def test_a_request_without_a_prompt_has_a_code_too(self) -> None:
        sheet = sheet_of(still("scene", input={"resolution": "2K"}))

        assert len(sheet.fingerprint) == 12

    def test_the_code_is_twelve_hex_digits(self) -> None:
        code = sheet_of(still("scene")).fingerprint

        assert len(code) == 12
        assert int(code, 16) >= 0


class TestLookup:
    def test_a_question_is_found_by_its_id(self) -> None:
        sheet = sheet_of(still("scene"))

        assert sheet.by_id("Q1") is sheet.questions[0]
        assert sheet.by_id("Q999") is None


def taking(*inputs: str, people: list[Json] | None = None) -> Json:
    """A request that sends the given reference strings and shows Tom, or the people given."""
    return still(
        "take",
        input={"prompt": "Tom walks", "image_urls": list(inputs)},
        depends_on=[text.removeprefix("@ref:") for text in inputs if text.startswith("@ref:")],
        shows=shows(people=people or [person("Tom")]),
    )


def face_of(sheet: Sheet) -> SheetQuestion:
    [face] = [q for q in sheet.questions if q.key == "face_unlike:Tom"]
    return face


class TestFaceReferencesFromTheFallback:
    def sheet(self, source: Json, *extra: Json) -> Sheet:
        taker = still(
            "take",
            input={"prompt": "Tom walks", **refs("tom-sheet")},
            depends_on=["tom-sheet"],
            shows=shows(people=[person("Tom")]),
        )
        return sheet_of(source, *extra, taker)

    def test_the_picture_of_one_person_is_the_reference_for_that_person(self) -> None:
        source = still("tom-sheet", shows=shows(people=[person("Tom")]))

        sheet = self.sheet(source)

        assert "reference picture R1?" in face_of(sheet).ask

    def test_the_label_is_the_place_of_the_picture_among_the_inputs(self) -> None:
        plan = parsed(
            toy_plan(
                still("other"),
                still("tom-sheet", shows=shows(people=[person("Tom")])),
                taking("@ref:other", "@file:p/x.png", "@ref:tom-sheet"),
            )
        )
        step = plan.step("take")
        assert step is not None

        assert person_references(plan, step) == {"tom": ("R3",)}

    def test_a_picture_of_two_people_is_no_reference_for_either(self) -> None:
        source = still("tom-sheet", shows=shows(people=[person("Tom"), person("Mara")]))

        sheet = self.sheet(source)

        assert "face_unlike:Tom" not in keys(sheet)
        assert sheet.notes == ("no face question for Tom: no reference among the inputs",)

    def test_a_picture_that_states_no_people_is_no_reference(self) -> None:
        sheet = self.sheet(still("tom-sheet"))

        assert "face_unlike:Tom" not in keys(sheet)

    def test_the_picture_a_fix_repairs_is_not_a_reference(self) -> None:
        plan = parsed(
            toy_plan(
                still("scene", shows=shows(people=[person("Tom")])),
                still(
                    "scene-fix1",
                    input={"prompt": "repair", **refs("scene")},
                    depends_on=["scene"],
                    fixes="scene",
                    shows=shows(people=[person("Tom")]),
                ),
            )
        )
        step = plan.step("scene-fix1")
        assert step is not None

        assert person_references(plan, step) == {}

    def test_the_first_picture_of_a_person_is_the_reference(self) -> None:
        plan = parsed(
            toy_plan(
                still("a", shows=shows(people=[person("Tom")])),
                still("b", shows=shows(people=[person("Tom")])),
                still(
                    "take",
                    input={"prompt": "Tom", **refs("a", "b")},
                    depends_on=["a", "b"],
                    shows=shows(people=[person("Tom")]),
                ),
            )
        )
        step = plan.step("take")
        assert step is not None

        assert person_references(plan, step) == {"tom": ("R1",)}


class TestFaceReferencesTheFieldListsThem:
    def test_a_local_file_the_plan_lists_is_the_reference(self) -> None:
        face = person("Tom", references=["@file:plates/tom.png"])

        sheet = sheet_of(taking("@file:plates/tom.png", people=[face]))

        assert "reference picture R1?" in face_of(sheet).ask
        assert sheet.notes == ()

    def test_a_listed_request_picture_is_the_reference_though_it_shows_two_people(self) -> None:
        both = still("pair", shows=shows(people=[person("Tom"), person("Mara")]))
        face = person("Tom", references=["@ref:pair"])

        sheet = sheet_of(both, taking("@ref:pair", people=[face]))

        assert "reference picture R1?" in face_of(sheet).ask

    def test_several_listed_pictures_are_all_named_in_the_order_of_the_sheet(self) -> None:
        face = person("Tom", references=["@ref:tom-view", "@file:plates/tom.png"])
        plate = still("tom-view", shows=shows(people=[person("Tom")]))

        sheet = sheet_of(plate, taking("@file:plates/tom.png", "@ref:tom-view", people=[face]))

        question = face_of(sheet)
        assert "reference pictures R1 and R2?" in question.ask
        assert question.look_for.startswith("Open R1 and R2 ")

    def test_a_picture_among_the_inputs_that_is_not_listed_is_not_named(self) -> None:
        face = person("Tom", references=["@file:plates/tom.png"])

        sheet = sheet_of(taking("@file:place.png", "@file:plates/tom.png", people=[face]))

        assert "reference picture R2?" in face_of(sheet).ask

    def test_the_list_wins_over_the_picture_the_fallback_would_have_found(self) -> None:
        own = still("tom-sheet", shows=shows(people=[person("Tom")]))
        face = person("Tom", references=["@file:plates/tom.png"])

        sheet = sheet_of(own, taking("@ref:tom-sheet", "@file:plates/tom.png", people=[face]))

        assert "reference picture R2?" in face_of(sheet).ask

    def test_a_listed_picture_the_input_lacks_gets_a_number_after_the_inputs(self) -> None:
        face = person("Tom", references=["@file:plates/tom.png", "@file:plates/side.png"])

        sheet = sheet_of(taking("@file:plates/side.png", people=[face]))

        question = face_of(sheet)
        assert "reference pictures R1 and R2?" in question.ask
        assert question.labels == ("R1", "R2")
        assert sheet.notes == ()

    def test_a_take_on_a_first_frame_compares_the_face_with_the_pictures_the_frame_came_from(
        self,
    ) -> None:
        look = still("tom-look", shows=shows(people=[person("Tom"), person("Mara")]))
        frame = still("first-frame", shows=shows(people=[person("Tom")]))
        face = person("Tom", references=["@file:plates/tom.png", "@ref:tom-look"])
        take = request(
            id="take",
            endpoint=CLIP,
            input={"duration": "4", "prompt": "Tom walks", "image_url": "@ref:first-frame"},
            depends_on=["first-frame"],
            shows=shows(people=[face]),
        )

        sheet = sheet_of(look, frame, take)

        question = face_of(sheet)
        assert "reference pictures R2 and R3?" in question.ask
        assert question.look_for.startswith("Open R2 and R3 ")
        assert question.labels == ("R2", "R3")

    def test_a_listed_picture_is_numbered_once_though_two_people_list_it(self) -> None:
        both = "@file:plates/group.png"
        people = [person("Tom", references=[both]), person("Mara", references=[both])]
        plan = parsed(toy_plan(taking(people=people)))
        step = plan.step("take")
        assert step is not None

        assert person_references(plan, step) == {"tom": ("R1",), "mara": ("R1",)}

    def test_an_empty_list_says_there_is_none_even_where_the_fallback_would_find_one(self) -> None:
        own = still("tom-sheet", shows=shows(people=[person("Tom")]))
        face = person("Tom", references=[])

        sheet = sheet_of(own, taking("@ref:tom-sheet", people=[face]))

        assert "face_unlike:Tom" not in keys(sheet)
        assert sheet.notes == ("no face question for Tom: no reference among the inputs",)

    def test_the_picture_a_fix_repairs_is_left_out_of_a_list_too(self) -> None:
        face = person("Tom", references=["@ref:scene", "@file:plates/tom.png"])
        fix = still(
            "scene-fix1",
            input={"prompt": "repair", "image_urls": ["@ref:scene", "@file:plates/tom.png"]},
            depends_on=["scene"],
            fixes="scene",
            shows=shows(people=[face]),
        )

        sheet = sheet_of(still("scene", shows=shows(people=[face])), fix)

        assert "reference picture R2?" in face_of(sheet).ask

    def test_a_person_the_plan_lists_nothing_for_still_gets_the_fallback(self) -> None:
        own = still("tom-sheet", shows=shows(people=[person("Tom")]))
        listed = person("Mara", references=["@file:plates/mara.png"])

        plan = parsed(
            toy_plan(
                own,
                taking(
                    "@ref:tom-sheet",
                    "@file:plates/mara.png",
                    people=[person("Tom"), listed],
                ),
            )
        )
        step = plan.step("take")
        assert step is not None

        assert person_references(plan, step) == {"tom": ("R1",), "mara": ("R2",)}

    def test_the_sheet_changes_with_the_pictures_it_names(self) -> None:
        one = sheet_of(taking("@file:a.png", people=[person("Tom", references=["@file:a.png"])]))
        other = sheet_of(
            taking("@file:b.png", "@file:a.png", people=[person("Tom", references=["@file:a.png"])])
        )

        assert one.fingerprint != other.fingerprint


class TestInputs:
    def test_something_that_is_not_a_plan_is_refused(self) -> None:
        plan = parsed(toy_plan(still("scene")))
        step = plan.step("scene")

        with pytest.raises(ValueError, match="plan must be a Plan"):
            build_sheet({"requests": []}, step)  # type: ignore[arg-type]

    def test_something_that_is_not_a_step_is_refused(self) -> None:
        plan = parsed(toy_plan(still("scene")))

        with pytest.raises(ValueError, match="step must be a Step"):
            build_sheet(plan, "scene")  # type: ignore[arg-type]


# The one loss measured by hand: 0.31 kept of 3.85.
LOSS = ColourLoss("R1", ColourKept(0.31, 3.85, 0.5))


def coloured(colour: ColourLoss | None = LOSS) -> Sheet:
    plan = parsed(toy_plan(still("sheet"), still("plate", input={"prompt": "x", **refs("sheet")})))
    step = plan.step("plate")
    assert step is not None
    return build_sheet(plan, step, colour=colour)


def loss_of(**parts: object) -> ColourLoss:
    """The loss as `judge` words it for a picture that shows `parts`, from its one source R1."""
    plan = parsed(
        toy_plan(
            still("sheet"),
            still("plate", shows=shows(**parts), input={"prompt": "x", **refs("sheet")}),
        )
    )
    step = plan.step("plate")
    assert step is not None
    return colour_loss("R1", LOSS.kept, step)


class TestTheColourFixByWhatIsShown:
    def test_a_person_keeps_skin_hair_eyes_and_clothes(self) -> None:
        assert loss_of(people=[person()]).fix == COLOUR_FIX

    def test_a_person_with_a_prop_in_hand_still_keeps_the_plain_words(self) -> None:
        assert loss_of(people=[person()], props=[prop("key", 6)]).fix == COLOUR_FIX

    def test_a_request_that_shows_nothing_keeps_the_plain_words(self) -> None:
        plan = parsed(
            toy_plan(still("sheet"), still("plate", input={"prompt": "x", **refs("sheet")}))
        )
        step = plan.step("plate")
        assert step is not None

        assert colour_loss("R1", LOSS.kept, step).fix == COLOUR_FIX

    def test_a_prop_gets_its_material_and_finish(self) -> None:
        fix = loss_of(people=[], props=[prop("brass key", 6)]).fix

        assert fix.startswith(
            "Bring back the colours of the brass key in R1: its material and finish"
        )
        assert "skin" not in fix

    def test_a_printed_thing_gets_ink_paper_and_print(self) -> None:
        fix = loss_of(people=[], props=[prop("concert ticket", 9)]).fix

        assert "its ink, paper and print colours" in fix
        assert "skin" not in fix
        assert "eyes" not in fix

    def test_a_leading_article_of_a_prop_is_not_said_twice(self) -> None:
        assert "colours of the key in R1" in loss_of(people=[], props=[prop("The key", 6)]).fix

    def test_a_magazine_is_printed_too(self) -> None:
        assert "ink, paper and print" in loss_of(people=[], props=[prop("glossy magazine", 30)]).fix

    def test_several_props_are_the_objects_of_the_picture(self) -> None:
        fix = loss_of(people=[], props=[prop("key", 6), prop("cup", 9)]).fix

        assert "the colours of the objects in R1" in fix

    def test_a_place_gets_walls_surfaces_light_and_sky(self) -> None:
        fix = loss_of(people=[], place=place("the harbour")).fix

        assert "the colours of the harbour in R1" in fix
        assert "walls, surfaces, light and sky" in fix

    @pytest.mark.parametrize(
        "parts",
        [{"people": [], "props": [{"name": "key"}]}, {"people": [], "place": {"name": "yard"}}],
    )
    def test_a_fix_for_a_thing_or_a_place_never_asks_the_scene_of_the_reference_back(
        self, parts: dict[str, object]
    ) -> None:
        fix = loss_of(**parts).fix

        assert "take only the colours from it and keep this picture's own scene and layout" in fix

    def test_a_person_in_the_face_is_worded_for_a_person_whatever_else_is_shown(self) -> None:
        loss = ColourLoss("R1", LOSS.kept, face="Mara", prop="key")

        assert loss.fix == COLOUR_FIX

    def test_the_sheet_carries_the_worded_fix_and_the_edit_is_told_it(self) -> None:
        plan = parsed(
            toy_plan(
                still("sheet"),
                still(
                    "plate",
                    shows=shows(people=[], props=[prop("concert ticket", 9)]),
                    input={"prompt": "x", **refs("sheet")},
                ),
            )
        )
        step = plan.step("plate")
        assert step is not None
        loss = colour_loss("R1", LOSS.kept, step)
        sheet = build_sheet(plan, step, colour=loss)
        answer = check_answer(sheet, everything_passes(sheet), fixable=True)

        assert loss.fix in fix_prompt(answer, ["a face picture, used only for the face"])


class TestAColourLoss:
    def test_it_is_told_apart_from_the_questions_and_carries_its_own_fix(self) -> None:
        [told] = coloured().presets

        assert (told.id, told.key, told.severity) == ("S1", COLOUR_KEY, "major")
        assert told.fix == COLOUR_FIX
        assert told.preset is None
        assert COLOUR_KEY not in [q.key for q in coloured().questions]

    def test_its_words_give_the_share_the_values_and_the_source(self) -> None:
        assert LOSS.text == (
            "the picture keeps 8% of the colour of R1, the one picture it was made from "
            "(mean saturation 0.31 against 3.85); under 50% the colour counts as lost "
            "(a share not yet calibrated)"
        )

    def test_it_changes_the_sheet_code_so_that_an_older_answer_is_refused(self) -> None:
        assert coloured().fingerprint != coloured(None).fingerprint

    def test_an_answer_that_passes_everything_still_fails_it_with_the_fix_sentence(self) -> None:
        sheet = coloured()

        answer = check_answer(sheet, everything_passes(sheet), fixable=True)

        [acting] = answer.acting
        assert (acting.question.key, acting.result, acting.severity) == (
            COLOUR_KEY,
            "fail",
            "major",
        )
        assert (acting.from_s, acting.to_s, acting.fix) == (None, None, COLOUR_FIX)
        assert fix_prompt(answer, ["a face picture, used only for the face"]).count(COLOUR_FIX) == 1

    def test_an_answer_may_not_answer_it(self) -> None:
        sheet = coloured()
        document = everything_passes(sheet)
        document["answers"]["S1"] = {"result": "pass"}  # type: ignore[index]

        with pytest.raises(Refusal, match="S1 was found by a measure, and takes no answer"):
            check_answer(sheet, document, fixable=True)

    def test_a_take_cannot_carry_one(self) -> None:
        plan = parsed(toy_plan(request(id="shot", endpoint=CLIP, input={"duration": "4"})))
        step = plan.step("shot")
        assert step is not None

        with pytest.raises(ValueError, match="a colour loss belongs to a picture"):
            build_sheet(plan, step, colour=LOSS)

    def test_a_told_finding_with_neither_a_place_nor_a_fix_is_refused(self) -> None:
        sheet = coloured()
        [told] = sheet.presets
        broken = replace(sheet, presets=(replace(told, fix=None),))

        with pytest.raises(ValueError, match="S1 is no finding of the scan or of a measure"):
            check_answer(broken, everything_passes(broken), fixable=True)
