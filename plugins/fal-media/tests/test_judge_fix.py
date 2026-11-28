"""A fix as an edit of the plan document: the new request, and which requests move onto it."""

from __future__ import annotations

import copy

import pytest
from fal_judge_docs import (
    a_clip_request,
    answer_of,
    fixable,
    person,
    refs,
    sheet_in,
    shows,
    still,
    take_answer_of,
    toy_plan,
)
from fal_plan_docs import FILE_URL, PLATE, Call, Json, parsed, shipped_schemas, status_for
from falkit.judge_edit import EDIT_ENDPOINT, EDIT_MAX_IMAGES
from falkit.judge_fix import FIX_CONTRACT, FixEdit, plan_fix, plan_user_fix
from falkit.judge_fix_prompt import OPENING
from falkit.ledger_cli_write import Refusal
from falkit.plan_model import MAX_ID_CHARS

SHOWS = shows(people=[person()])
EXTRA = {"extra_person": fixable()}


def scene(**changes: object) -> Json:
    return still("scene", shows=SHOWS, **changes)


def editor(step_id: str, of: str, **changes: object) -> Json:
    """A picture made by editing another one, which it waits for."""
    body = {"depends_on": [of], **changes}
    return still(
        step_id, endpoint=EDIT_ENDPOINT, input={"prompt": f"{step_id}, closer", **refs(of)}, **body
    )


def fix_in(document: Json, step_id: str = "scene", *calls: Call, **entries: object) -> FixEdit:
    plan = parsed(document)
    answer = answer_of(sheet_in(document, step_id), **(entries or EXTRA))
    return plan_fix(document, status_for(plan, *calls), answer, shipped_schemas())


def requests_of(edit: FixEdit) -> list[Json]:
    found = edit.document["requests"]
    assert isinstance(found, list)
    return found


def request_in(edit: FixEdit, step_id: str) -> Json:
    return next(each for each in requests_of(edit) if each["id"] == step_id)


def ids_in(edit: FixEdit) -> list[object]:
    return [each["id"] for each in requests_of(edit)]


class TestTheDocument:
    def test_the_document_given_is_not_changed(self) -> None:
        document = toy_plan(scene(), editor("take", "scene"))
        before = copy.deepcopy(document)

        fix_in(document)

        assert document == before

    def test_the_fix_comes_right_after_the_picture_and_the_rest_keep_their_order(self) -> None:
        edit = fix_in(toy_plan(still("first"), scene(), editor("take", "scene"), still("last")))

        assert ids_in(edit) == ["first", "scene", "scene-fix1", "take", "last"]

    def test_everything_but_the_requests_stays(self) -> None:
        document = toy_plan(scene(), defaults={"aspect_ratio": "16:9"})

        edit = fix_in(document)

        assert {k: v for k, v in edit.document.items() if k != "requests"} == {
            k: v for k, v in document.items() if k != "requests"
        }

    def test_a_document_without_requests_is_refused(self) -> None:
        document = toy_plan(scene())
        plan = parsed(document)
        answer = answer_of(sheet_in(document, "scene"), **EXTRA)

        with pytest.raises(Refusal, match="no list of requests to edit"):
            plan_fix({"plan_id": "demo"}, status_for(plan), answer, shipped_schemas())

    def test_a_document_that_lost_the_request_is_refused(self) -> None:
        document = toy_plan(scene())
        plan = parsed(document)
        answer = answer_of(sheet_in(document, "scene"), **EXTRA)
        gone = toy_plan(still("other"))

        with pytest.raises(Refusal, match="changed since it was read"):
            plan_fix(gone, status_for(plan), answer, shipped_schemas())


class TestTheRequest:
    def test_it_is_an_edit_that_waits_for_the_picture_and_says_which_it_repairs(self) -> None:
        edit = fix_in(toy_plan(scene()))

        assert edit.request == request_in(edit, "scene-fix1")
        assert edit.request["kind"] == "image"
        assert edit.request["endpoint"] == EDIT_ENDPOINT
        assert edit.request["fixes"] == "scene"
        assert edit.request["depends_on"] == ["scene"]

    def test_the_input_holds_the_picture_first_and_asks_for_one_image(self) -> None:
        edit = fix_in(toy_plan(scene()))

        assert edit.fields["image_urls"] == ["@ref:scene"]
        assert edit.fields["num_images"] == 1
        assert edit.pictures == 1
        assert edit.fields["prompt"] == edit.prompt
        assert edit.prompt.startswith(OPENING)

    def test_the_references_of_the_picture_follow_it(self) -> None:
        document = toy_plan(still("sheet"), scene(**editing("sheet")))

        edit = fix_in(document)

        assert edit.fields["image_urls"] == ["@ref:scene", "@ref:sheet"]
        assert edit.request["depends_on"] == ["scene", "sheet"]
        assert edit.pictures == 2

    def test_a_local_reference_is_kept_and_adds_no_wait(self) -> None:
        document = toy_plan(
            scene(
                endpoint=EDIT_ENDPOINT,
                input={"prompt": "Mara on the pier", "image_urls": ["@file:/film/refs/mara.png"]},
            )
        )

        edit = fix_in(document)

        assert edit.fields["image_urls"] == ["@ref:scene", "@file:/film/refs/mara.png"]
        assert edit.request["depends_on"] == ["scene"]

    def test_the_size_of_the_picture_is_asked_again(self) -> None:
        edit = fix_in(toy_plan(scene()))

        assert edit.fields["resolution"] == "2K"

    def test_a_size_the_edit_does_not_offer_is_left_out_and_said(self) -> None:
        document = toy_plan(
            scene(input={"prompt": "Mara on the pier", "aspect_ratio": "7:5"}),
        )

        edit = fix_in(document)

        assert "aspect_ratio" not in edit.fields
        assert any("aspect_ratio" in note and "does not offer" in note for note in edit.notes)

    def test_what_the_picture_shows_goes_with_it_and_is_a_copy(self) -> None:
        document = toy_plan(scene(out="media/scene", priority=3), film_folder="film")

        edit = fix_in(document)

        assert edit.request["shows"] == SHOWS
        assert edit.request["out"] == "media/scene"
        assert edit.request["priority"] == 3
        assert edit.request["shows"] is not request_in(edit, "scene")["shows"]

    def test_the_sheet_of_the_fix_asks_about_the_same_people(self) -> None:
        edit = fix_in(toy_plan(scene()))

        again = sheet_in(edit.document, "scene-fix1")

        assert [q.key for q in again.questions if q.key.startswith("wardrobe")] == ["wardrobe:Mara"]


def editing(*targets: str) -> Json:
    """Changes that make a request an edit of the pictures named."""
    return {
        "endpoint": EDIT_ENDPOINT,
        "input": {"prompt": "Mara on the pier", **refs(*targets)},
        "depends_on": list(targets),
    }


class TestTheNumberOfPictures:
    def test_a_fix_takes_at_most_the_pictures_an_edit_accepts_and_says_what_it_dropped(
        self,
    ) -> None:
        sources = [f"ref{number}" for number in range(EDIT_MAX_IMAGES + 1)]
        document = toy_plan(*[still(name) for name in sources], scene(**editing(*sources)))

        edit = fix_in(document)

        assert edit.pictures == EDIT_MAX_IMAGES
        assert edit.fields["image_urls"][0] == "@ref:scene"  # type: ignore[index]
        assert edit.fields["image_urls"][-1] == f"@ref:{sources[EDIT_MAX_IMAGES - 2]}"  # type: ignore[index]
        assert any("2 reference picture(s) left out" in note for note in edit.notes)

    def test_exactly_the_most_is_kept_whole(self) -> None:
        sources = [f"ref{number}" for number in range(EDIT_MAX_IMAGES - 1)]
        document = toy_plan(*[still(name) for name in sources], scene(**editing(*sources)))

        edit = fix_in(document)

        assert edit.pictures == EDIT_MAX_IMAGES
        assert not any("left out" in note for note in edit.notes)


class TestChains:
    def chain(self) -> Json:
        return toy_plan(scene(), editor("scene-fix1", "scene", fixes="scene", shows=SHOWS))

    def test_the_second_fix_repairs_the_first_and_is_numbered_from_the_first_request(self) -> None:
        edit = fix_in(self.chain(), "scene-fix1")

        assert edit.request_id == "scene-fix2"
        assert edit.request["fixes"] == "scene-fix1"
        assert edit.fields["image_urls"] == ["@ref:scene-fix1"]
        assert edit.request["depends_on"] == ["scene-fix1"]
        assert ids_in(edit) == ["scene", "scene-fix1", "scene-fix2"]

    def test_the_picture_a_fix_repaired_is_not_a_reference_of_the_next_one(self) -> None:
        edit = fix_in(self.chain(), "scene-fix1")

        assert "@ref:scene" not in edit.fields["image_urls"]  # type: ignore[operator]

    def test_another_request_holding_the_name_is_skipped(self) -> None:
        document = toy_plan(scene(), still("scene-fix1"))

        assert fix_in(document).request_id == "scene-fix2"

    def test_a_name_that_would_be_too_long_is_refused(self) -> None:
        name = "s" * (MAX_ID_CHARS - 4)
        document = toy_plan(still(name, shows=SHOWS))

        with pytest.raises(Refusal, match="of the fix must be at most"):
            fix_in(document, name)


class TestWhoMovesOntoTheFix:
    def test_a_request_that_took_the_picture_takes_the_fix_in_its_input_and_its_waits(self) -> None:
        edit = fix_in(toy_plan(scene(), editor("take", "scene")))

        take = request_in(edit, "take")
        assert take["input"]["image_urls"] == ["@ref:scene-fix1"]  # type: ignore[index]
        assert take["depends_on"] == ["scene-fix1"]
        assert edit.repointed == ("take",)

    def test_the_wait_keeps_its_place_among_the_others(self) -> None:
        document = toy_plan(
            still("a"),
            scene(),
            still("b"),
            editor("take", "scene", depends_on=["a", "scene", "b"]),
        )

        edit = fix_in(document)

        assert request_in(edit, "take")["depends_on"] == ["a", "scene-fix1", "b"]

    def test_every_holder_is_moved_in_file_order(self) -> None:
        document = toy_plan(scene(), editor("one", "scene"), editor("two", "scene"))

        edit = fix_in(document)

        assert edit.repointed == ("one", "two")
        assert request_in(edit, "two")["input"]["image_urls"] == ["@ref:scene-fix1"]  # type: ignore[index]

    def test_a_holder_of_another_picture_is_left_as_it_is(self) -> None:
        document = toy_plan(scene(), still("other"), editor("take", "other"))

        edit = fix_in(document)

        assert request_in(edit, "take") == request_in(edit_of(document), "take")
        assert edit.repointed == ()

    def test_a_tail_that_a_holder_cuts_from_the_picture_follows_it_to_the_fix(self) -> None:
        document = toy_plan(
            scene(),
            a_clip_request("shot", depends_on=["scene"])
            | {"input": {"duration": "4", "prompt": "waves", "image_url": "@ref:scene"}},
            a_clip_request("later", depends_on=["scene"])
            | {
                "input": {
                    "duration": "4",
                    "prompt": "more",
                    "image_url": "@ref:scene",
                    "video_url": "@tail:scene:1.5",
                },
            },
        )

        edit = fix_in(document)

        later = request_in(edit, "later")
        assert later["input"]["image_url"] == "@ref:scene-fix1"  # type: ignore[index]
        assert later["input"]["video_url"] == "@tail:scene-fix1:1.5"  # type: ignore[index]
        assert later["depends_on"] == ["scene-fix1"]
        assert request_in(edit, "shot")["depends_on"] == ["scene-fix1"]

    def test_a_holder_that_never_listed_the_wait_is_made_to_wait_for_the_fix(self) -> None:
        holder = still(
            "take",
            endpoint=EDIT_ENDPOINT,
            input={"prompt": "take, closer", **refs("scene")},
        )

        edit = fix_in(toy_plan(scene(), holder))

        assert request_in(edit, "take")["depends_on"] == ["scene-fix1"]

    def test_a_holder_with_a_call_stops_the_fix(self) -> None:
        document = toy_plan(scene(), editor("take", "scene"))
        scene_call = Call("s1", PLATE, {"prompt": "Mara on the pier at dawn", "resolution": "2K"})
        take_call = Call("t1", EDIT_ENDPOINT, {"prompt": "take, closer", "image_urls": [FILE_URL]})
        plan = parsed(document)
        status = status_for(plan, scene_call, take_call)
        held = status.status_of("take")
        assert held is not None
        assert held.entries
        answer = answer_of(sheet_in(document, "scene"), **EXTRA)

        with pytest.raises(Refusal, match="take took the picture of scene and already has a call"):
            plan_fix(document, status, answer, shipped_schemas())


class TestTheUsersFixOverCalledHolders:
    SCENE_CALL = Call("s1", PLATE, {"prompt": "Mara on the pier at dawn", "resolution": "2K"})
    TAKE_CALL = Call("t1", EDIT_ENDPOINT, {"prompt": "take, closer", "image_urls": [FILE_URL]})

    def fix(self, document: Json, *calls: Call) -> FixEdit:
        status = status_for(parsed(document), *calls)
        return plan_user_fix(
            document, status, status.plan.steps[0], "fewer fingers", shipped_schemas()
        )

    def test_the_fix_is_filed_and_the_called_holder_stays_on_the_old_picture(self) -> None:
        document = toy_plan(scene(), editor("take", "scene"))

        edit = self.fix(document, self.SCENE_CALL, self.TAKE_CALL)

        assert edit.request_id == "scene-fix1"
        assert edit.kept == ("take",)
        assert edit.repointed == ()
        assert request_in(edit, "take")["input"]["image_urls"] == ["@ref:scene"]  # type: ignore[index]

    def test_a_holder_without_a_call_still_moves_beside_a_called_one(self) -> None:
        document = toy_plan(scene(), editor("take", "scene"), editor("fresh", "scene"))

        edit = self.fix(document, self.SCENE_CALL, self.TAKE_CALL)

        assert edit.kept == ("take",)
        assert edit.repointed == ("fresh",)
        assert request_in(edit, "fresh")["input"]["image_urls"] == ["@ref:scene-fix1"]  # type: ignore[index]


def edit_of(document: Json) -> FixEdit:
    return FixEdit(document, {}, "", {}, "", 0, (), ())


class TestOnlyStillsAreFixed:
    def test_a_take_is_refused(self) -> None:
        document = toy_plan(a_clip_request("shot", shows=SHOWS))
        plan = parsed(document)
        melted = {"result": "fail", "evidence": "the face melts in frame 6"}
        answer = take_answer_of(sheet_in(document, "shot"), morphing=melted)

        with pytest.raises(Refusal, match="shot makes video; only a picture is fixed"):
            plan_fix(document, status_for(plan), answer, shipped_schemas())


class TestTheContractVersion:
    @pytest.mark.parametrize("old", ["0.1.0", "0.2.0", "0.3.0"])
    def test_a_version_before_fixes_is_raised_and_said(self, old: str) -> None:
        document = toy_plan(scene())
        document["contract_version"] = old

        edit = fix_in(document)

        assert edit.document["contract_version"] == FIX_CONTRACT == "0.4.0"
        assert any(f"contract_version was {old}" in note for note in edit.notes)

    @pytest.mark.parametrize("current", ["0.4.0", "0.4.1"])
    def test_a_version_that_has_fixes_is_not_touched(self, current: str) -> None:
        document = toy_plan(scene())
        document["contract_version"] = current

        edit = fix_in(document)

        assert edit.document["contract_version"] == current
        assert not any("contract_version" in note for note in edit.notes)
