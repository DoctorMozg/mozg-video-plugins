"""Plan defaults by schema: where a default goes into a request, and the note where it does not."""

from __future__ import annotations

import logging
from dataclasses import replace
from pathlib import Path

import pytest
from fal_contract_docs import example_files, load_example
from fal_plan_docs import (
    CLIP,
    IMAGE_TO_VIDEO,
    Json,
    bed,
    parsed,
    plan,
    plan_of,
    plate,
    request,
    voice,
)
from fal_plan_schema_docs import MemorySchemas, object_schema, text_field
from falkit.plan_defaults import Resolved, resolve_plan
from falkit.plan_input import default_fields
from falkit.plan_model import Defaults
from falkit.plan_schema import PlanSchemas
from falkit.schemas import PinnedSchemas
from falkit.schemas_index import SchemaDataError

OPEN = "vendor/video-open"
AUTO_ONLY = "vendor/video-auto"
SILENT = "vendor/video-silent"
COUNTED = "vendor/video-counted"
UNDECLARED = "vendor/video-undeclared"
DAMAGED = "vendor/video-damaged"
GHOST = "vendor/video-ghost"
RESOLUTIONS = text_field("480p", "720p", "1080p")
RATIOS = text_field("auto", "16:9", "9:16")
AUDIO = {"type": "boolean"}
ALL: Json = {"resolution": "720p", "aspect_ratio": "9:16", "generate_audio": True}
EXAMPLES = example_files("generation-plan")


def video_schema(**changes: object) -> dict[str, object]:
    fields: dict[str, object] = {
        "prompt": text_field(),
        "resolution": RESOLUTIONS,
        "aspect_ratio": RATIOS,
        "generate_audio": AUDIO,
    }
    return object_schema({name: field for name, field in (fields | changes).items() if field})


@pytest.fixture
def schemas() -> PlanSchemas:
    return PlanSchemas(
        MemorySchemas(
            {
                OPEN: video_schema(),
                AUTO_ONLY: video_schema(aspect_ratio=text_field("auto")),
                SILENT: video_schema(generate_audio=None),
                COUNTED: video_schema(resolution={"type": "integer"}),
                UNDECLARED: object_schema(
                    {"prompt": text_field(), "resolution": RESOLUTIONS}, open_ended=True
                ),
            },
            broken={DAMAGED: SchemaDataError("the pinned file is not what index.json recorded")},
        )
    )


def clip(name: str, endpoint: str, **given: object) -> Json:
    """A video request on a toy endpoint, with this input."""
    return request(id=name, endpoint=endpoint, input=given)


def resolved(schemas: PlanSchemas, *requests: Json, **changes: object) -> Resolved:
    return resolve_plan(plan_of(*requests, **changes), schemas)


def inputs(done: Resolved) -> dict[str, Json]:
    return {step.id: dict(step.input) for step in done.plan.steps}


def resolved_example(name: str, defaults: Defaults | None = None) -> dict[str, Json]:
    """The inputs of a contract example once resolved, under `defaults` in place of its own."""
    path = next(p for p in EXAMPLES if p.stem == name)
    given = parsed(load_example(path))
    given = given if defaults is None else replace(given, defaults=defaults)
    return inputs(resolve_plan(given, PlanSchemas(PinnedSchemas())))


class TestEndpointsThatTakeTheDefault:
    def test_a_default_goes_into_the_request_of_an_endpoint_that_takes_it(
        self, schemas: PlanSchemas
    ) -> None:
        done = resolved(schemas, clip("a", OPEN, prompt="x"), defaults=ALL)

        assert inputs(done) == {"a": {"prompt": "x", **ALL}}
        assert done.notes == ()

    @pytest.mark.parametrize(
        ("endpoint", "defaults", "note"),
        [
            (
                AUTO_ONLY,
                {"aspect_ratio": "9:16"},
                'the plan default aspect_ratio "9:16" is left out; '
                'vendor/video-auto allows only "auto"',
            ),
            (
                OPEN,
                {"resolution": "4k"},
                'the plan default resolution "4k" is left out; '
                'vendor/video-open allows only "480p", "720p", "1080p"',
            ),
            (
                SILENT,
                {"generate_audio": True},
                "the plan default generate_audio true is left out; "
                "vendor/video-silent has no field generate_audio",
            ),
            (
                COUNTED,
                {"resolution": "720p"},
                'the plan default resolution "720p" is left out; '
                'vendor/video-counted does not take it: must be an integer, got "720p"',
            ),
        ],
        ids=["one value allowed", "a list of values", "no such field", "the wrong type"],
    )
    def test_a_default_the_endpoint_refuses_is_left_out_and_the_note_says_why(
        self, schemas: PlanSchemas, endpoint: str, defaults: Json, note: str
    ) -> None:
        done = resolved(schemas, clip("a", endpoint, prompt="x"), defaults=defaults)

        assert inputs(done) == {"a": {"prompt": "x"}}
        assert done.notes == (f"a: {note}",)

    def test_each_default_is_judged_on_its_own(self, schemas: PlanSchemas) -> None:
        done = resolved(schemas, clip("a", AUTO_ONLY, prompt="x"), defaults=ALL)

        assert inputs(done) == {"a": {"prompt": "x", "resolution": "720p", "generate_audio": True}}
        assert len(done.notes) == 1

    def test_a_field_an_open_schema_does_not_declare_is_no_field_it_takes(
        self, schemas: PlanSchemas
    ) -> None:
        done = resolved(schemas, clip("a", UNDECLARED, prompt="x"), defaults=ALL)

        assert inputs(done) == {"a": {"prompt": "x", "resolution": "720p"}}
        assert [note.split("; ")[1] for note in done.notes] == [
            "vendor/video-undeclared has no field aspect_ratio",
            "vendor/video-undeclared has no field generate_audio",
        ]

    def test_a_vertical_plan_gives_the_text_clip_a_ratio_and_the_image_clip_none(
        self, schemas: PlanSchemas
    ) -> None:
        done = resolved(
            schemas,
            clip("from-image", AUTO_ONLY, prompt="x"),
            clip("from-text", OPEN, prompt="y"),
            defaults={"aspect_ratio": "9:16"},
        )

        assert inputs(done) == {
            "from-image": {"prompt": "x"},
            "from-text": {"prompt": "y", "aspect_ratio": "9:16"},
        }
        assert [note.split(":")[0] for note in done.notes] == ["from-image"]

    def test_the_notes_follow_the_file_one_for_each_request_and_default(
        self, schemas: PlanSchemas
    ) -> None:
        done = resolved(
            schemas,
            clip("a", AUTO_ONLY, prompt="x"),
            clip("b", OPEN, prompt="y"),
            clip("c", SILENT, prompt="z"),
            defaults={"aspect_ratio": "9:16", "generate_audio": True},
        )

        assert [note.split(" is left out")[0] for note in done.notes] == [
            'a: the plan default aspect_ratio "9:16"',
            "c: the plan default generate_audio true",
        ]


class TestWhatTheRequestSaysItself:
    @pytest.mark.parametrize(
        "own", ["auto", "16:9"], ids=["a value it takes", "a value it refuses"]
    )
    def test_a_field_the_request_sets_keeps_its_value_and_gets_no_note(
        self, schemas: PlanSchemas, own: str
    ) -> None:
        done = resolved(
            schemas, clip("a", AUTO_ONLY, aspect_ratio=own), defaults={"aspect_ratio": "9:16"}
        )

        assert inputs(done) == {"a": {"aspect_ratio": own}}
        assert done.notes == ()

    def test_a_field_set_to_null_takes_the_default_where_the_endpoint_allows_it(
        self, schemas: PlanSchemas
    ) -> None:
        done = resolved(
            schemas, clip("a", OPEN, aspect_ratio=None), defaults={"aspect_ratio": "9:16"}
        )

        assert inputs(done) == {"a": {"aspect_ratio": "9:16"}}

    def test_a_field_set_to_null_stays_where_the_default_is_refused_and_a_note_says_so(
        self, schemas: PlanSchemas
    ) -> None:
        done = resolved(
            schemas, clip("a", AUTO_ONLY, aspect_ratio=None), defaults={"aspect_ratio": "9:16"}
        )

        assert inputs(done) == {"a": {"aspect_ratio": None}}
        assert len(done.notes) == 1


class TestNothingToPutIn:
    def test_a_default_that_is_not_set_puts_nothing_in(self, schemas: PlanSchemas) -> None:
        done = resolved(schemas, clip("a", AUTO_ONLY, prompt="x"), defaults={"resolution": "720p"})

        assert inputs(done) == {"a": {"prompt": "x", "resolution": "720p"}}
        assert done.notes == ()

    def test_a_plan_without_defaults_changes_no_input(self, schemas: PlanSchemas) -> None:
        done = resolved(schemas, clip("a", OPEN, prompt="x"))

        assert inputs(done) == {"a": {"prompt": "x"}}
        assert done.notes == ()

    @pytest.mark.parametrize("kind", ["image", "speech", "music"], ids=["image", "speech", "music"])
    def test_only_a_video_request_takes_defaults(self, schemas: PlanSchemas, kind: str) -> None:
        body = request(id="other", kind=kind, endpoint=AUTO_ONLY, input={"prompt": "x"})

        done = resolved(schemas, body, defaults=ALL)

        assert inputs(done) == {"other": {"prompt": "x"}}
        assert done.notes == ()


class TestEndpointsWithoutASchema:
    @pytest.mark.parametrize("endpoint", [GHOST, DAMAGED], ids=["not pinned", "unreadable"])
    def test_no_default_is_put_in_and_no_note_is_made(
        self, schemas: PlanSchemas, endpoint: str
    ) -> None:
        done = resolved(schemas, clip("a", endpoint, prompt="x"), defaults=ALL)

        assert inputs(done) == {"a": {"prompt": "x"}}
        assert done.notes == ()


class TestTheResolvedPlan:
    def test_the_defaults_are_in_the_inputs_so_none_are_left(self, schemas: PlanSchemas) -> None:
        done = resolved(schemas, clip("a", OPEN, prompt="x"), defaults=ALL)

        assert done.plan.defaults == Defaults()

    def test_the_requests_keep_their_order_and_all_their_other_fields(
        self, schemas: PlanSchemas
    ) -> None:
        first = clip("a", OPEN, prompt="x") | {"priority": 2, "links": {"shot_id": "s01"}}
        second = clip("b", AUTO_ONLY, prompt="y") | {"depends_on": ["a"], "est_usd": 1.5}
        before = plan_of(first, second, defaults=ALL)

        after = resolve_plan(before, schemas).plan

        assert [step.id for step in after.steps] == ["a", "b"]
        assert [replace(step, input={}) for step in after.steps] == [
            replace(step, input={}) for step in before.steps
        ]

    def test_the_folder_of_the_plan_file_is_kept(self, schemas: PlanSchemas) -> None:
        before = replace(plan_of(clip("a", OPEN, prompt="x"), defaults=ALL), folder=Path("/work"))

        assert resolve_plan(before, schemas).plan.folder == Path("/work")

    def test_a_plan_that_was_resolved_resolves_to_itself(self, schemas: PlanSchemas) -> None:
        once = resolved(
            schemas, clip("a", OPEN, prompt="x"), clip("b", AUTO_ONLY, prompt="y"), defaults=ALL
        )

        twice = resolve_plan(once.plan, schemas)

        assert twice.plan == once.plan
        assert twice.notes == ()

    def test_the_plan_that_was_given_is_left_as_it_was(self, schemas: PlanSchemas) -> None:
        document = plan(clip("a", OPEN, prompt="x"), defaults=ALL)
        given = parsed(document)

        resolve_plan(given, schemas)

        assert given == parsed(document)

    @pytest.mark.parametrize("document", [None, "plan.json", {"requests": []}])
    def test_what_is_no_plan_is_refused(self, schemas: PlanSchemas, document: object) -> None:
        with pytest.raises(ValueError, match="plan must be a Plan"):
            resolve_plan(document, schemas)  # type: ignore[arg-type]

    @pytest.mark.parametrize("source", [None, "schemas", MemorySchemas({})])
    def test_what_is_no_plan_schemas_is_refused(self, source: object) -> None:
        with pytest.raises(ValueError, match="schemas must be PlanSchemas"):
            resolve_plan(parsed(plan(clip("a", OPEN, prompt="x"))), source)  # type: ignore[arg-type]


class TestLogging:
    def test_a_default_that_is_left_out_is_logged_with_its_request_and_reason(
        self, schemas: PlanSchemas, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, logger="falkit.plan_defaults"):
            resolved(schemas, clip("a", AUTO_ONLY, prompt="x"), defaults={"aspect_ratio": "9:16"})

        assert (
            "request a: the plan default aspect_ratio is left out, "
            'vendor/video-auto allows only "auto"'
        ) in caplog.messages
        assert "plan demo: 1 plan default(s) left out of the requests" in caplog.messages

    def test_nothing_is_logged_where_every_default_goes_in(
        self, schemas: PlanSchemas, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, logger="falkit.plan_defaults"):
            resolved(schemas, clip("a", OPEN, prompt="x"), defaults=ALL)

        assert "left out of the requests" not in caplog.text

    def test_a_request_with_no_schema_is_logged(
        self, schemas: PlanSchemas, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, logger="falkit.plan_defaults"):
            resolved(schemas, clip("a", GHOST, prompt="x"), defaults=ALL)

        assert f"request a: no plan default is put in, {GHOST} has no schema" in caplog.messages


class TestShippedSchemas:
    def test_a_vertical_plan_gives_the_image_clip_no_ratio_and_the_text_clip_one(self) -> None:
        document = plan(
            plate(),
            request(
                id="shot",
                endpoint=IMAGE_TO_VIDEO,
                input={"image_url": "@ref:plate", "prompt": "waves"},
                depends_on=["plate"],
            ),
            request(id="wide", endpoint=CLIP, input={"prompt": "a harbour"}),
            defaults=ALL,
        )

        done = resolve_plan(parsed(document), PlanSchemas(PinnedSchemas()))

        assert inputs(done)["shot"] == {
            "image_url": "@ref:plate",
            "prompt": "waves",
            "resolution": "720p",
            "generate_audio": True,
        }
        assert inputs(done)["wide"] == {"prompt": "a harbour", **ALL}
        assert done.notes == (
            'shot: the plan default aspect_ratio "9:16" is left out; '
            'bytedance/seedance-2.5/image-to-video allows only "auto"',
        )

    @pytest.mark.parametrize("path", EXAMPLES, ids=lambda path: path.stem)
    def test_the_contract_examples_lose_no_default(self, path: Path) -> None:
        given = parsed(load_example(path))

        done = resolve_plan(given, PlanSchemas(PinnedSchemas()))

        assert done.notes == ()
        assert inputs(done) == {
            step.id: {**step.input, **default_fields(step, given.defaults)} for step in given.steps
        }

    @pytest.fixture
    def market(self) -> dict[str, Json]:
        return resolved_example("night-market")

    @pytest.fixture
    def harbour(self) -> dict[str, Json]:
        # The exported harbour plan states every field itself, so the defaults come from here.
        return resolved_example("harbour-morning", Defaults("720p", "9:16", True))

    def test_the_plan_default_reaches_the_clips_of_the_night_market_example(
        self, market: dict[str, Json]
    ) -> None:
        assert market["g01"]["resolution"] == "720p"
        assert market["g01"]["aspect_ratio"] == "9:16"
        assert market["g01"]["generate_audio"] is True

    def test_a_clip_of_the_harbour_example_keeps_the_audio_flag_it_names(
        self, harbour: dict[str, Json]
    ) -> None:
        assert harbour["s03"]["generate_audio"] is False

    def test_the_plate_keeps_its_own_tier_and_the_music_gets_nothing(
        self, harbour: dict[str, Json]
    ) -> None:
        assert harbour["harbour-plate"]["resolution"] == "2K"
        assert "resolution" not in harbour["cue_bed"]

    @pytest.mark.parametrize(
        "body",
        [plate(), voice(), bed()],
        ids=["image", "speech", "music"],
    )
    def test_requests_that_are_no_video_are_left_as_they_were(self, body: Json) -> None:
        given = plan_of(body, defaults=ALL)

        done = resolve_plan(given, PlanSchemas(PinnedSchemas()))

        assert inputs(done) == {step.id: dict(step.input) for step in given.steps}
