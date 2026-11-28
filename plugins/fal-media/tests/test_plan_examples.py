"""The generation-plan examples fit the contract's schema and pass `falkit plan check`."""

from __future__ import annotations

import copy
import io
import json
from collections.abc import Callable
from datetime import date
from pathlib import Path

import pytest
from fal_contract_docs import (
    Json,
    as_list,
    as_object,
    contract_schema,
    document_property_paths,
    example_files,
    load_example,
    schema_errors,
    schema_property_paths,
)
from fal_plan_docs import EXAMPLE_NOTES, parsed, problems_in, shipped_models
from falkit.cli import build_parser, execute
from falkit.command import EXIT_OK
from falkit.ledger import Ledger
from falkit.plan_cli import PlanCommand
from falkit.plan_context import RequestContext
from falkit.plan_input import references_in
from falkit.plan_joins import Join, joint_of, joints
from falkit.plan_shows import (
    RequestShows,
    ShownBlockouts,
    ShownCover,
    ShownExtras,
    ShownLight,
    ShownMedium,
    ShownPerson,
    ShownPlace,
    ShownProp,
    ShownView,
)
from falkit.plan_sources import PlanSources
from falkit.request_hash import input_sha256

CONTRACT = "generation-plan"
EXAMPLES = example_files(CONTRACT)
DENIED = "the guard denies a call it cannot price"
# Nothing reads it since film_folder and the out of a request took over, so no example shows it.
SUPERSEDED = {"output_dir"}
# No example has a take that ends on a picture, so none says how that picture was made, and no
# example holds a fix, a redraw or a repair: the tools that mend a picture or a take, or draw it
# again, write them into a plan that already ran. No hand-written take shows a person speaking.
UNWRITTEN = {
    "requests[].context.last_frame",
    "requests[].fixes",
    "requests[].redraws",
    "requests[].repairs",
    "requests[].repairs.kind",
    "requests[].repairs.of",
    "requests[].shows.people[].speaks",
    "requests[].shows.people[].voice",
}


def stem(path: Path) -> str:
    return path.stem


def example_named(name: str) -> Json:
    return load_example(next(path for path in EXAMPLES if path.stem == name))


def requests_of(plan: Json) -> list[Json]:
    return [as_object(item, "a request") for item in as_list(plan["requests"], "requests")]


def request_named(plan: Json, name: str) -> Json:
    return next(request for request in requests_of(plan) if request["id"] == name)


def input_of(plan: Json, name: str) -> Json:
    return as_object(request_named(plan, name)["input"], f"the input of {name}")


def problems_of(plan: Json) -> tuple[str, ...]:
    """What `falkit plan check` is to say about a plan that fits the schema."""
    return problems_in(parsed(plan))


def loaded_examples() -> list[Json]:
    return [load_example(path) for path in EXAMPLES]


def schema_kinds() -> set[str]:
    schema = contract_schema(CONTRACT)
    request = as_object(as_object(schema["$defs"], "$defs")["request"], "the request schema")
    kind = as_object(as_object(request["properties"], "properties")["kind"], "the kind schema")
    return {str(value) for value in as_list(kind["enum"], "the kinds")}


def kinds_used() -> set[str]:
    return {str(request["kind"]) for plan in loaded_examples() for request in requests_of(plan)}


def reference_forms() -> set[str]:
    forms: set[str] = set()
    for plan in loaded_examples():
        for step in parsed(plan).steps:
            forms |= {
                "in a list" if "[" in ref.path else "alone" for ref in references_in(step.input)
            }
    return forms


def unused_schema_paths() -> set[str]:
    used: set[str] = set()
    for plan in loaded_examples():
        used |= document_property_paths(plan)
    return schema_property_paths(contract_schema(CONTRACT)) - used - SUPERSEDED - UNWRITTEN


def _duplicate_an_id(plan: Json) -> None:
    request_named(plan, "fisherman-ref")["id"] = "harbour-plate"


def _depend_on_an_unknown_request(plan: Json) -> None:
    request_named(plan, "s01")["depends_on"] = ["ghost"]


def _depend_on_a_later_request(plan: Json) -> None:
    request_named(plan, "s01")["depends_on"] = ["harbour-plate", "s04"]


def _depend_on_a_request_that_depends_back(plan: Json) -> None:
    request_named(plan, "harbour-plate")["depends_on"] = ["s01"]


def _depend_on_itself(plan: Json) -> None:
    request_named(plan, "harbour-plate")["depends_on"] = ["harbour-plate"]


def _refer_to_an_unknown_request(plan: Json) -> None:
    input_of(plan, "s01")["image_urls"] = ["@ref:ghost"]


def _refer_to_a_later_request(plan: Json) -> None:
    input_of(plan, "s01")["note"] = "@ref:s04"


def _refer_to_a_request_that_waits_for_it(plan: Json) -> None:
    input_of(plan, "harbour-plate")["note"] = "@ref:s01"


def _refer_without_depending(plan: Json) -> None:
    del request_named(plan, "s01")["depends_on"]


def _refer_deep_inside_an_input(plan: Json) -> None:
    input_of(plan, "s01")["extra"] = {"deep": ["@ref:ghost"]}


def _use_an_endpoint_without_a_price(plan: Json) -> None:
    request_named(plan, "s01")["endpoint"] = "vendor/model"


def _name_the_wrong_kind(plan: Json) -> None:
    request_named(plan, "harbour-plate")["kind"] = "video"


def _price_a_resolution_that_has_none(plan: Json) -> None:
    input_of(plan, "s01")["resolution"] = "8k"


def _set_the_marker_by_hand(plan: Json) -> None:
    input_of(plan, "s01")["end_user_id"] = "me"


def _name_a_shot_on_an_image(plan: Json) -> None:
    request_named(plan, "harbour-plate")["links"] = {"shot_id": "s01"}


def _promise_another_length(plan: Json) -> None:
    as_object(request_named(plan, "s01")["expect"], "expect")["duration_s"] = 9


def _promise_sound_that_is_switched_off(plan: Json) -> None:
    as_object(request_named(plan, "s03")["expect"], "expect")["has_audio"] = True


def _promise_a_wide_frame_for_a_tall_ratio(plan: Json) -> None:
    expect = as_object(request_named(plan, "s01")["expect"], "expect")
    expect["width"], expect["height"] = 1280, 720


def _promise_another_music_length(plan: Json) -> None:
    as_object(request_named(plan, "cue_bed")["expect"], "expect")["duration_s"] = 30


def _promise_a_frame_rate_for_an_image(plan: Json) -> None:
    request_named(plan, "harbour-plate")["expect"] = {"fps": 24}


def _ask_for_the_same_image_twice(plan: Json) -> None:
    twin = copy.deepcopy(request_named(plan, "harbour-plate"))
    twin["id"] = "harbour-plate-again"
    as_list(plan["requests"], "requests").insert(1, twin)


BREAKS = [
    pytest.param(
        _duplicate_an_id,
        "harbour-plate: the id is used by requests[0] and requests[1]",
        id="a request id used twice",
    ),
    pytest.param(
        _depend_on_an_unknown_request,
        "s01: depends_on names ghost, but no request has that id",
        id="a dependency that does not exist",
    ),
    pytest.param(
        _depend_on_a_later_request,
        "s01: depends_on names s04, which comes later in the plan; move s04 before s01",
        id="a dependency on a later request",
    ),
    pytest.param(
        _depend_on_a_request_that_depends_back,
        "dependency cycle: harbour-plate depends on s01, s01 depends on harbour-plate",
        id="a dependency that depends back",
    ),
    pytest.param(
        _depend_on_itself,
        "dependency cycle: harbour-plate depends on harbour-plate",
        id="a dependency on itself",
    ),
    pytest.param(
        _refer_to_an_unknown_request,
        "s01: input/image_urls[0] refers to ghost, but no request has that id",
        id="a reference to a request that does not exist",
    ),
    pytest.param(
        _refer_to_a_later_request,
        "s01: input/note refers to s04, which comes later in the plan; move s04 before s01",
        id="a reference to a later request",
    ),
    pytest.param(
        _refer_to_a_request_that_waits_for_it,
        "dependency cycle: harbour-plate depends on s01, s01 depends on harbour-plate",
        id="a reference to a request that waits for it",
    ),
    pytest.param(
        _refer_without_depending,
        "s01: input/image_urls[0] refers to harbour-plate, "
        "but depends_on does not list harbour-plate",
        id="a reference that depends_on does not list",
    ),
    pytest.param(
        _refer_deep_inside_an_input,
        "s01: input/extra/deep[0] refers to ghost, but no request has that id",
        id="a reference nested in an object and a list",
    ),
    pytest.param(
        _use_an_endpoint_without_a_price,
        f"s01: no price rule for the endpoint 'vendor/model'; {DENIED}",
        id="an endpoint the models data does not know",
    ),
    pytest.param(
        _name_the_wrong_kind,
        "harbour-plate: the endpoint fal-ai/nano-banana-pro makes image, "
        "but the kind of the request is video",
        id="a kind the endpoint does not make",
    ),
    pytest.param(
        _price_a_resolution_that_has_none,
        "s01: resolution '8k' has no price; the priced ones are 480p, 720p, 1080p; " + DENIED,
        id="an input no price rule reads",
    ),
    pytest.param(
        _set_the_marker_by_hand,
        "s01: input/end_user_id is set, but falkit sets it from the id and the take of the request",
        id="a marker set in the plan",
    ),
    pytest.param(
        _name_a_shot_on_an_image,
        "harbour-plate: links.shot_id is set, but only a video request makes a take of a shot",
        id="a shot named by an image request",
    ),
    pytest.param(
        _promise_another_length,
        "s01: expect/duration_s is 9, but duration asks for 6 s",
        id="a length the duration contradicts",
    ),
    pytest.param(
        _promise_sound_that_is_switched_off,
        "s03: expect/has_audio is true, but generate_audio is false",
        id="sound that generate_audio switches off",
    ),
    pytest.param(
        _promise_a_wide_frame_for_a_tall_ratio,
        "s01: expect/width and expect/height make 1280x720, but aspect_ratio is 9:16",
        id="a frame the aspect ratio contradicts",
    ),
    pytest.param(
        _promise_another_music_length,
        "cue_bed: expect/duration_s is 30, but music_length_ms asks for 16 s",
        id="a music length that music_length_ms contradicts",
    ),
    pytest.param(
        _promise_a_frame_rate_for_an_image,
        "harbour-plate: expect/fps is 24, but an image has no frame rate",
        id="a frame rate promised for an image",
    ),
    pytest.param(
        _ask_for_the_same_image_twice,
        "harbour-plate-again: the endpoint and input are those of harbour-plate, so the ledger "
        "could not tell the two requests apart; change one of the inputs",
        id="two requests the ledger cannot tell apart",
    ),
]


@pytest.fixture
def harbour() -> Json:
    return copy.deepcopy(example_named("harbour-morning"))


class TestExampleSet:
    def test_the_folder_holds_the_documented_examples(self) -> None:
        assert [path.stem for path in EXAMPLES] == [
            "harbour-morning",
            "minimal-clip",
            "night-market",
        ]


class TestSchemaFit:
    @pytest.mark.parametrize("path", EXAMPLES, ids=stem)
    def test_an_example_fits_the_schema_the_plugin_ships(self, path: Path) -> None:
        assert schema_errors(CONTRACT, load_example(path)) == []

    def test_the_check_sees_a_plan_that_broke_the_schema(self, harbour: Json) -> None:
        del harbour["plan_id"]

        assert schema_errors(CONTRACT, harbour) == ["<root>: 'plan_id' is a required property"]


class TestChecks:
    @pytest.mark.parametrize("path", EXAMPLES, ids=stem)
    def test_an_example_has_no_problem_for_falkit_plan_check(self, path: Path) -> None:
        assert problems_of(load_example(path)) == ()

    @pytest.mark.parametrize(("break_it", "problem"), BREAKS)
    def test_each_check_catches_the_fault_it_describes(
        self, harbour: Json, break_it: Callable[[Json], None], problem: str
    ) -> None:
        break_it(harbour)

        assert problem in problems_of(harbour)

    @pytest.mark.parametrize(("break_it", "problem"), BREAKS)
    def test_a_break_still_fits_the_schema_so_only_the_checks_see_it(
        self, harbour: Json, break_it: Callable[[Json], None], problem: str
    ) -> None:
        break_it(harbour)

        assert schema_errors(CONTRACT, harbour) == []


def run_json(ledger: Ledger, *argv: str) -> tuple[int, Json]:
    """Runs `falkit plan ...` on the shipped prices and an empty ledger; returns status and JSON."""
    sources = PlanSources(
        models=shipped_models, ledger=lambda: ledger, today=lambda: date(2026, 10, 24)
    )
    command = PlanCommand(sources)
    args = build_parser([command]).parse_args(["plan", *argv, "--json"])
    out = io.StringIO()
    status = execute(command, args, out, io.StringIO())
    return status, as_object(json.loads(out.getvalue()), "the command output")


class TestCommands:
    @pytest.mark.parametrize("path", EXAMPLES, ids=stem)
    def test_falkit_plan_check_passes_an_example(self, path: Path, ledger: Ledger) -> None:
        status, document = run_json(ledger, "check", str(path))

        assert (status, document["ok"], document["problems"]) == (EXIT_OK, True, [])
        assert document["notes"] == list(EXAMPLE_NOTES.get(path.stem, ()))
        assert document["requests"] == len(requests_of(load_example(path)))

    @pytest.mark.parametrize("path", EXAMPLES, ids=stem)
    def test_falkit_plan_next_offers_a_request_of_an_example(
        self, path: Path, ledger: Ledger
    ) -> None:
        status, document = run_json(ledger, "next", str(path))

        offered = as_object(document["request"], "the offered request")
        names = [request["id"] for request in requests_of(load_example(path))]
        assert (status, document["verdict"]) == (EXIT_OK, "offer")
        assert offered["id"] in names
        assert offered["input_sha256"] == input_sha256(as_object(offered["input"], "the input"))

    @pytest.mark.parametrize("path", EXAMPLES, ids=stem)
    def test_falkit_plan_status_shows_every_request_of_an_example_as_planned(
        self, path: Path, ledger: Ledger
    ) -> None:
        status, document = run_json(ledger, "status", str(path))

        shown = [as_object(row, "a request") for row in as_list(document["requests"], "requests")]
        assert status == EXIT_OK
        assert [row["id"] for row in shown] == [r["id"] for r in requests_of(load_example(path))]
        assert {row["state"] for row in shown} == {"planned"}


class TestCoverage:
    def test_every_request_kind_has_an_example(self) -> None:
        assert kinds_used() == schema_kinds()

    def test_every_property_of_the_schema_is_shown_by_some_example(self) -> None:
        assert unused_schema_paths() == set()

    def test_a_context_is_shown_on_one_take_and_read_as_typed(self) -> None:
        plan = parsed(example_named("night-market"))

        assert {step.id: step.context for step in plan.steps if step.context is not None} == {
            "g03": RequestContext(
                size="wide",
                angle="eye level",
                movement="slow push",
                on_frame=True,
                prompt_parts=("camera", "action"),
                prompt_words=10,
                prompt_literals=("Slow push along the alley, steam drifting between the stalls.",),
            )
        }

    def test_the_prompt_words_of_the_context_are_those_of_the_prompt(self) -> None:
        plan = parsed(example_named("night-market"))
        step = plan.step("g03")

        assert step is not None
        assert step.context is not None
        assert step.context.prompt_words == len(str(step.input["prompt"]).split())

    def test_the_literals_of_the_context_stand_in_the_prompt_as_written(self) -> None:
        plan = parsed(example_named("night-market"))
        step = plan.step("g03")

        assert step is not None
        assert step.context is not None
        assert step.context.prompt_literals is not None
        (literal,) = step.context.prompt_literals
        assert literal in str(step.input["prompt"])

    def test_shows_are_written_on_a_plate_and_on_a_take_and_read_as_typed(self) -> None:
        plan = parsed(example_named("night-market"))

        assert {step.id: step.shows for step in plan.steps if step.shows is not None} == {
            "market-plate": RequestShows(
                people=(),
                props=(),
                place=ShownPlace(
                    "Night market alley",
                    "narrow, wet cobbles, food stalls",
                    "night",
                    "strings of paper lanterns",
                ),
                palette="colour",
            ),
            "g02": RequestShows(
                people=(
                    ShownPerson(
                        "The fruit vendor",
                        172,
                        "a striped apron",
                        "out_of_frame",
                        build="stocky, broad shoulders, about 85 kg",
                    ),
                    ShownPerson(
                        "The buyer",
                        identity="@file:media/images/buyer-faces.png",
                        face="in_frame",
                        eyes="off_lens",
                        seen_in="the polished pan of the scale",
                        placed="behind the scale, at the counter",
                    ),
                ),
                extras=(ShownExtras(6, "along the stalls behind the counter", "shoppers"),),
                props=(
                    ShownProp("The brass scale", 45, "height", placed="on the counter"),
                    ShownProp("The oranges", held_by="The fruit vendor"),
                ),
                place=ShownPlace(
                    "Night market alley",
                    time_of_day="night",
                    view=ShownView("a", "medium", "eye"),
                    blockouts=ShownBlockouts(
                        "@file:blockouts/alley/iso.png", "@file:blockouts/alley/stall-front.png"
                    ),
                ),
                light=(ShownLight("strings of paper lanterns", "above"),),
                medium=ShownMedium("live_action"),
            ),
            "cover-1": RequestShows(
                people=(),
                place=ShownPlace("Night market alley"),
                cover=ShownCover("Night Market"),
            ),
        }

    def test_the_close_shot_of_a_hand_names_both_of_its_premise_classes(self) -> None:
        plan = parsed(example_named("night-market"))

        assert {step.id: step.premise for step in plan.steps if step.premise} == {
            "g02": ("body_part_closeup", "reflection")
        }

    def test_a_cut_and_a_continuous_joint_are_each_written_on_both_takes(self) -> None:
        plan = parsed(example_named("night-market"))

        assert [
            (joint.id, joint.kind, joint.earlier_request, joint.later_request)
            for joint in joints(plan)
        ] == [("alley-cut", "cut", "g01", "g02"), ("stage-glide", "continuous", "g04", "g05")]

    def test_the_later_side_of_a_joint_is_read_as_typed(self) -> None:
        joint = joint_of(parsed(example_named("night-market")), "alley-cut")

        assert joint is not None
        assert joint.after == Join(
            id="alley-cut",
            with_request="g01",
            shot="g02",
            with_shot="g01",
            side="after",
            kind="cut",
            at_s=0,
            scene="alley",
            carried=("the striped apron of the fruit vendor", "the oranges on the stall"),
            axis="a",
            light=(ShownLight("strings of paper lanterns", "above"),),
        )

    def test_the_earlier_side_of_a_joint_ends_where_its_take_ends(self) -> None:
        document = example_named("night-market")

        found = {joint.earlier_request: joint.before.at_s for joint in joints(parsed(document))}

        assert found == {
            name: float(str(input_of(document, name)["duration"])) for name in ("g01", "g04")
        }

    def test_a_reference_is_shown_alone_and_inside_a_list(self) -> None:
        assert reference_forms() == {"alone", "in a list"}

    def test_the_smallest_plan_has_only_the_required_fields(self) -> None:
        plan = example_named("minimal-clip")

        assert set(plan) == {"contract_version", "plan_id", "project", "requests"}
        assert [set(request) for request in requests_of(plan)] == [
            {"id", "kind", "endpoint", "input"}
        ]
