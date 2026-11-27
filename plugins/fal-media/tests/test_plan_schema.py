"""The schemas a plan run reads: one lookup per endpoint, and which endpoints take the marker."""

from __future__ import annotations

import logging

import pytest
from fal_plan_docs import (
    CLIP,
    DEMO_SCOPE,
    FROM_IMAGES,
    IMAGE_TO_VIDEO,
    plan_of,
    request,
    shipped_models,
)
from fal_plan_schema_docs import MemorySchemas, object_schema, text_field
from falkit.plan_input import MIN_SEEDS, SEED_FIELD, SEED_HIGH, TEXT_SLOT, MarkerSlot, SeedRange
from falkit.plan_schema import PlanSchemas
from falkit.schemas import PinnedSchemas
from falkit.schemas_index import NotPinnedError, SchemaDataError

MARKED = "vendor/marked"
PLAIN = "vendor/plain"
NESTED = "vendor/nested"
DAMAGED = "vendor/damaged"
UNSPELLABLE = "vendor/unspellable"
NULLABLE_TEXT = {"anyOf": [{"type": "string"}, {"type": "null"}]}
SEEDED = "vendor/seeded"
NULLABLE_SEED = {"anyOf": [{"type": "integer"}, {"type": "null"}]}


@pytest.fixture
def source() -> MemorySchemas:
    return MemorySchemas(
        {
            MARKED: object_schema({"prompt": text_field(), "end_user_id": NULLABLE_TEXT}),
            PLAIN: object_schema({"prompt": text_field()}),
            NESTED: object_schema({"options": object_schema({"end_user_id": NULLABLE_TEXT})}),
            CLIP: object_schema({"prompt": text_field()}),
            SEEDED: object_schema({"prompt": text_field(), "seed": NULLABLE_SEED}),
        },
        broken={
            DAMAGED: SchemaDataError(
                "the pinned file damaged.json is not what index.json recorded"
            ),
            UNSPELLABLE: ValueError("endpoint must be a path like vendor/model"),
        },
    )


@pytest.fixture
def schemas(source: MemorySchemas) -> PlanSchemas:
    return PlanSchemas(source)


class TestSchemaOfAnEndpoint:
    def test_it_is_the_schema_the_source_gives(self, schemas: PlanSchemas) -> None:
        found = schemas.schema(PLAIN)

        assert found.endpoint == PLAIN
        assert found.has_field("prompt")

    def test_an_endpoint_is_asked_for_once_however_often_it_is_needed(
        self, source: MemorySchemas, schemas: PlanSchemas
    ) -> None:
        schemas.schema(PLAIN)
        schemas.find(PLAIN)
        schemas.marker_slot(PLAIN)

        assert source.asked == [PLAIN]

    def test_an_endpoint_nobody_pinned_raises_the_reason(self, schemas: PlanSchemas) -> None:
        with pytest.raises(NotPinnedError, match="no schema is pinned for 'vendor/ghost'"):
            schemas.schema("vendor/ghost")

    def test_a_pinned_file_that_cannot_be_trusted_raises_the_reason(
        self, schemas: PlanSchemas
    ) -> None:
        with pytest.raises(SchemaDataError, match=r"is not what index\.json recorded"):
            schemas.schema(DAMAGED)

    def test_a_failure_is_remembered_and_raised_again(
        self, source: MemorySchemas, schemas: PlanSchemas
    ) -> None:
        with pytest.raises(SchemaDataError):
            schemas.schema(DAMAGED)
        with pytest.raises(SchemaDataError, match=r"damaged\.json"):
            schemas.schema(DAMAGED)

        assert source.asked == [DAMAGED]

    def test_an_id_the_source_cannot_spell_is_a_schema_that_cannot_be_read(
        self, schemas: PlanSchemas
    ) -> None:
        with pytest.raises(SchemaDataError, match="endpoint must be a path like vendor/model"):
            schemas.schema(UNSPELLABLE)

    @pytest.mark.parametrize("endpoint", ["", "   ", None, 7])
    def test_an_endpoint_that_is_no_text_is_refused_before_anything_is_asked(
        self, source: MemorySchemas, schemas: PlanSchemas, endpoint: object
    ) -> None:
        with pytest.raises(ValueError, match="endpoint"):
            schemas.schema(endpoint)  # type: ignore[arg-type]

        assert source.asked == []


class TestFind:
    def test_it_gives_the_schema_of_a_pinned_endpoint(self, schemas: PlanSchemas) -> None:
        found = schemas.find(PLAIN)

        assert found is not None
        assert found.endpoint == PLAIN

    @pytest.mark.parametrize("endpoint", ["vendor/ghost", DAMAGED, UNSPELLABLE])
    def test_it_gives_nothing_where_the_schema_cannot_be_had(
        self, schemas: PlanSchemas, endpoint: str
    ) -> None:
        assert schemas.find(endpoint) is None


class TestMarker:
    def test_an_endpoint_whose_schema_has_the_field_takes_it_whatever_it_is_called(
        self, schemas: PlanSchemas
    ) -> None:
        assert schemas.marker_slot(MARKED) == TEXT_SLOT

    def test_a_seedance_endpoint_whose_schema_lacks_the_field_does_not(
        self, schemas: PlanSchemas
    ) -> None:
        assert schemas.marker_slot(CLIP) is None

    def test_a_field_of_that_name_inside_another_field_is_not_the_marker(
        self, schemas: PlanSchemas
    ) -> None:
        assert schemas.marker_slot(NESTED) is None

    @pytest.mark.parametrize("endpoint", ["vendor/ghost", DAMAGED, UNSPELLABLE])
    def test_an_endpoint_without_a_schema_takes_none(
        self, schemas: PlanSchemas, endpoint: str
    ) -> None:
        assert schemas.marker_slot(endpoint) is None

    def test_the_marked_endpoints_of_a_plan_are_those_of_its_requests_that_take_it(
        self, schemas: PlanSchemas
    ) -> None:
        document = plan_of(
            request(id="a", endpoint=MARKED),
            request(id="b", endpoint=PLAIN),
            request(id="c", endpoint=MARKED),
            request(id="d", endpoint="vendor/ghost"),
            request(id="e", endpoint=SEEDED),
        )

        assert schemas.marked(document) == {
            MARKED: TEXT_SLOT.scoped(DEMO_SCOPE),
            SEEDED: MarkerSlot(SEED_FIELD, SeedRange(), DEMO_SCOPE),
        }

    def test_an_endpoint_outside_the_plan_is_not_asked_about(
        self, source: MemorySchemas, schemas: PlanSchemas
    ) -> None:
        schemas.marked(plan_of(request(endpoint=PLAIN)))

        assert source.asked == [PLAIN]

    @pytest.mark.parametrize("document", [None, {"requests": []}, "plan.json"])
    def test_what_is_no_plan_is_refused(self, schemas: PlanSchemas, document: object) -> None:
        with pytest.raises(ValueError, match="plan must be a Plan"):
            schemas.marked(document)  # type: ignore[arg-type]


def seed_slot(seed: dict[str, object]) -> MarkerSlot | None:
    endpoint = "vendor/one"
    source = MemorySchemas({endpoint: object_schema({"seed": seed})})
    return PlanSchemas(source).marker_slot(endpoint)


class TestMarkerSlot:
    def test_an_end_user_id_takes_the_text_marker(self, schemas: PlanSchemas) -> None:
        assert schemas.marker_slot(MARKED) == TEXT_SLOT

    def test_an_end_user_id_wins_over_a_seed(self) -> None:
        both = {"end_user_id": NULLABLE_TEXT, "seed": NULLABLE_SEED}
        source = MemorySchemas({"vendor/both": object_schema(both)})

        assert PlanSchemas(source).marker_slot("vendor/both") == TEXT_SLOT

    def test_without_one_a_whole_number_seed_takes_the_marker(self, schemas: PlanSchemas) -> None:
        assert schemas.marker_slot(SEEDED) == MarkerSlot(SEED_FIELD, SeedRange())

    @pytest.mark.parametrize("endpoint", [PLAIN, NESTED, "vendor/ghost", DAMAGED, UNSPELLABLE])
    def test_an_endpoint_with_neither_takes_none(self, schemas: PlanSchemas, endpoint: str) -> None:
        assert schemas.marker_slot(endpoint) is None

    @pytest.mark.parametrize(
        "seed", [{"type": "string"}, {"type": "number"}, {"anyOf": [{"type": "null"}]}]
    )
    def test_a_seed_that_is_no_whole_number_takes_none(self, seed: dict[str, object]) -> None:
        assert seed_slot(seed) is None

    @pytest.mark.parametrize(
        ("seed", "low", "high"),
        [
            ({"type": "integer", "minimum": 0, "maximum": 4294967295}, 0, SEED_HIGH),
            ({"type": "integer", "minimum": -1}, 0, SEED_HIGH),
            ({"type": "integer", "minimum": 5, "maximum": 100000}, 5, 100000),
            ({"type": "integer", "minimum": 0.5, "maximum": 99999.5}, 1, 99999),
            ({"type": "integer", "exclusiveMinimum": 0, "exclusiveMaximum": 70000}, 1, 69999),
            ({"anyOf": [{"type": "integer", "maximum": 2**40}, {"type": "null"}]}, 0, SEED_HIGH),
        ],
    )
    def test_the_seed_stays_inside_what_the_schema_allows(
        self, seed: dict[str, object], low: int, high: int
    ) -> None:
        assert seed_slot(seed) == MarkerSlot(SEED_FIELD, SeedRange(low, high))

    @pytest.mark.parametrize(
        "seed",
        [
            {"type": "integer", "maximum": MIN_SEEDS - 2},
            {"type": "integer", "minimum": 0, "exclusiveMaximum": MIN_SEEDS - 1},
            {"type": "integer", "maximum": -1},
        ],
    )
    def test_a_seed_with_too_few_values_takes_none(self, seed: dict[str, object]) -> None:
        assert seed_slot(seed) is None

    def test_a_seed_taken_only_beside_another_field_takes_none(self) -> None:
        seed = {"type": "integer", "description": "Can only be used with composition_plan."}
        source = MemorySchemas(
            {"vendor/one": object_schema({"seed": seed, "composition_plan": {"type": "object"}})}
        )

        assert PlanSchemas(source).marker_slot("vendor/one") is None

    def test_the_narrowest_seed_that_still_holds_the_takes_takes_them(self) -> None:
        seed = {"type": "integer", "minimum": 0, "maximum": MIN_SEEDS - 1}

        assert seed_slot(seed) == MarkerSlot(SEED_FIELD, SeedRange(0, MIN_SEEDS - 1))


class TestShippedSchemas:
    def test_exactly_the_three_seedance_documents_take_the_text_marker(self) -> None:
        schemas = PlanSchemas(PinnedSchemas())
        endpoints = shipped_models().endpoints()

        taking = {endpoint for endpoint in endpoints if schemas.marker_slot(endpoint) == TEXT_SLOT}

        assert taking == {CLIP, FROM_IMAGES, IMAGE_TO_VIDEO}

    def test_the_h3_max_and_nano_banana_documents_take_the_seed_marker(self) -> None:
        schemas = PlanSchemas(PinnedSchemas())
        models = shipped_models().models
        endpoints = [
            *models["h3-max"].endpoints,
            *(e for name, m in models.items() if "nano-banana" in name for e in m.endpoints),
        ]

        assert len(endpoints) >= 5
        assert {schemas.marker_slot(endpoint) for endpoint in endpoints} == {
            MarkerSlot(SEED_FIELD, SeedRange())
        }

    def test_the_seedance_documents_keep_the_text_marker(self) -> None:
        schemas = PlanSchemas(PinnedSchemas())

        assert {schemas.marker_slot(e) for e in (CLIP, FROM_IMAGES, IMAGE_TO_VIDEO)} == {TEXT_SLOT}

    def test_music_v2_5_takes_no_seed_marker_as_its_seed_needs_a_composition_plan(self) -> None:
        assert PlanSchemas(PinnedSchemas()).marker_slot("elevenlabs/music/v2.5") is None

    def test_every_priced_endpoint_has_a_schema_to_read(self) -> None:
        schemas = PlanSchemas(PinnedSchemas())

        missing = [e for e in shipped_models().endpoints() if schemas.find(e) is None]

        assert missing == []


class TestLogging:
    def test_a_schema_that_cannot_be_read_is_warned_about_once(
        self, schemas: PlanSchemas, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING, logger="falkit.plan_schema"):
            schemas.find(DAMAGED)
            schemas.find(DAMAGED)

        warnings = [r.getMessage() for r in caplog.records if r.name == "falkit.plan_schema"]
        assert len(warnings) == 1
        assert warnings[0].startswith(f"no pinned schema of {DAMAGED} can be read: ")
