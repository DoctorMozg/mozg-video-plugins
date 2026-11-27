"""The input check against the 21 pinned documents: each field, each limit, the plan examples."""

from __future__ import annotations

from collections.abc import Mapping

import pytest
from fal_contract_docs import example_files, load_example
from fal_inputs_docs import (
    FIELDS,
    LIMITED,
    LISTED,
    PRICED,
    limit_values,
    lines,
    member_shape,
    nest,
    paired,
    params,
    payload_with,
    problem_path,
    problems_at,
    required_payload,
    sample,
    shipped_schema,
    wrong_value,
)
from fal_plan_docs import parsed
from fal_rule_gaps import KNOWN_GAPS
from falkit.inputs import check_input
from falkit.inputs_refs import reference_problem, takes_url
from falkit.inputs_values import shown, type_words
from falkit.plan_defaults import resolve_plan
from falkit.plan_schema import PlanSchemas
from falkit.schemas import PinnedSchemas

REQUESTS = [
    (path.stem, step.id, step.endpoint, step.input)
    for path in example_files("generation-plan")
    for plan in [resolve_plan(parsed(load_example(path)), PlanSchemas(PinnedSchemas())).plan]
    for step in plan.steps
]
URL_FIELDS = [row for row in FIELDS if takes_url(row[1])]
TEXT_FIELDS = [
    row
    for row in FIELDS
    if not takes_url(row[1]) and "string" in shipped_schema(row[0]).types(row[1])
]
REF = "@ref:plate"
ANYTHING_UNKNOWN = "~~~"


def holder_of(endpoint: str, path: str) -> str:
    """What the check names as the holder of the field at the path: the endpoint or the parent."""
    parent = path.rpartition(".")[0]
    return problem_path(parent) if parent else endpoint


def reference_for(types: tuple[str, ...]) -> object:
    """A reference in the shape the field takes: a list of one when the field is a list."""
    return [REF] if "array" in types else REF


def problems_on(endpoint: str, path: str, value: object) -> list[str]:
    """What the check says about the one field at the path when a plain payload holds the value."""
    schema = shipped_schema(endpoint)
    found = check_input(schema, payload_with(schema, path, value))
    return [str(problem) for problem in found if problem.path == problem_path(path)]


class TestPlanExamples:
    @pytest.mark.parametrize(
        ("endpoint", "payload"),
        params((endpoint, payload) for _, _, endpoint, payload in REQUESTS),
    )
    def test_the_input_of_every_request_of_the_examples_fits_its_endpoint(
        self, endpoint: str, payload: Mapping[str, object]
    ) -> None:
        assert lines(shipped_schema(endpoint), payload) == []

    def test_every_example_file_has_requests_among_the_cases(self) -> None:
        files = example_files("generation-plan")

        assert len(files) >= 3
        assert {stem for stem, *_ in REQUESTS} == {path.stem for path in files}

    def test_a_reference_in_the_prompt_is_refused_on_a_real_endpoint(self) -> None:
        schema = shipped_schema("bytedance/seedance-2.5/text-to-video")

        assert lines(schema, {"prompt": REF}) == [f"input/prompt {reference_problem(REF)}"]

    def test_the_default_aspect_ratio_of_a_plan_does_not_fit_image_to_video(self) -> None:
        schema = shipped_schema("bytedance/seedance-2.5/image-to-video")
        payload = {"prompt": "A quiet street", "image_url": REF, "aspect_ratio": "9:16"}

        assert lines(schema, payload) == ['input/aspect_ratio must be "auto", got "9:16"']


class TestEveryEndpoint:
    @pytest.mark.parametrize("endpoint", PRICED)
    def test_the_required_fields_alone_fit(self, endpoint: str) -> None:
        schema = shipped_schema(endpoint)

        assert lines(schema, required_payload(schema)) == []

    @pytest.mark.parametrize("endpoint", PRICED)
    def test_a_field_the_document_lacks_is_refused_naming_the_endpoint(self, endpoint: str) -> None:
        schema = shipped_schema(endpoint)
        payload = {**required_payload(schema), ANYTHING_UNKNOWN: 1}

        assert lines(schema, payload) == [f"input/{ANYTHING_UNKNOWN} is not a field of {endpoint}"]

    @pytest.mark.parametrize(("endpoint", "name"), params(FIELDS))
    def test_a_field_takes_a_plain_value_of_its_own_type(self, endpoint: str, name: str) -> None:
        schema = shipped_schema(endpoint)
        value = sample(member_shape(schema.schema, name))
        payload = paired(schema, {**required_payload(schema), name: value})

        assert problems_at(schema, payload, name) == []

    @pytest.mark.parametrize(("endpoint", "name"), params(FIELDS))
    def test_a_value_of_none_of_its_types_is_refused(self, endpoint: str, name: str) -> None:
        schema = shipped_schema(endpoint)
        types = schema.types(name)
        value = wrong_value(types)
        payload = paired(schema, {**required_payload(schema), name: value})

        assert problems_at(schema, payload, name) == [
            f"input/{name} must be {type_words(types)}, got {shown(value)}"
        ]

    @pytest.mark.parametrize(("endpoint", "name"), params(LISTED))
    def test_every_value_a_field_lists_is_taken(self, endpoint: str, name: str) -> None:
        schema = shipped_schema(endpoint)
        base = required_payload(schema)

        assert [
            line
            for value in schema.values(name)
            for line in problems_at(schema, {**base, name: value}, name)
        ] == []

    @pytest.mark.parametrize(("endpoint", "name"), params(LISTED))
    def test_a_value_a_field_does_not_list_is_refused(self, endpoint: str, name: str) -> None:
        schema = shipped_schema(endpoint)
        payload = {**required_payload(schema), name: "not-listed"}
        found = problems_at(schema, payload, name)

        assert [line.startswith(f"input/{name} must be") for line in found] == [True]

    def test_there_are_fields_that_list_their_values(self) -> None:
        assert len(LISTED) >= 40


class TestLimitsOfTheDocuments:
    @pytest.mark.parametrize(("endpoint", "path", "keyword", "bound"), params(LIMITED))
    def test_a_value_that_meets_the_limit_is_taken(
        self, endpoint: str, path: str, keyword: str, bound: float
    ) -> None:
        meets, _ = limit_values(keyword, bound)

        assert problems_on(endpoint, path, meets) == []

    @pytest.mark.parametrize(("endpoint", "path", "keyword", "bound"), params(LIMITED))
    def test_a_value_just_past_the_limit_is_refused_once(
        self, endpoint: str, path: str, keyword: str, bound: float
    ) -> None:
        _, past = limit_values(keyword, bound)

        assert len(problems_on(endpoint, path, past)) == 1

    def test_there_are_limits_to_test(self) -> None:
        assert len(LIMITED) >= 100

    def test_some_of_the_limits_are_inside_objects_and_lists(self) -> None:
        assert any("." in path or "[" in path for _, path, _, _ in LIMITED)


class TestFieldsOnlySomeEndpointsTake:
    @pytest.mark.parametrize(("endpoint", "path"), params(sorted(KNOWN_GAPS)))
    def test_a_field_a_rule_reads_but_the_endpoint_lacks_is_refused(
        self, endpoint: str, path: str
    ) -> None:
        schema = shipped_schema(endpoint)
        payload = {**required_payload(schema), **nest(path, [])}
        found = check_input(schema, payload)

        assert [p.message.partition(";")[0] for p in found if p.path == problem_path(path)] == [
            f"is not a field of {holder_of(endpoint, path)}"
        ]

    def test_there_are_such_fields_to_test(self) -> None:
        assert len(KNOWN_GAPS) > 0


class TestFieldsTakenOnlyWithAnother:
    MUSIC = "elevenlabs/music/v2.5"

    def test_a_seed_beside_a_prompt_is_refused_as_fal_refuses_it(self) -> None:
        schema = shipped_schema(self.MUSIC)

        assert lines(schema, {"prompt": "a calm piano bed", "seed": 7}) == [
            "input/seed is only taken with composition_plan, which is not set; "
            "set composition_plan or leave seed out"
        ]

    def test_a_seed_beside_a_composition_plan_is_taken(self) -> None:
        schema = shipped_schema(self.MUSIC)
        plan = sample(member_shape(schema.schema, "composition_plan"))

        assert problems_at(schema, {"composition_plan": plan, "seed": 7}, "seed") == []

    def test_a_length_without_a_prompt_is_refused(self) -> None:
        schema = shipped_schema(self.MUSIC)

        assert problems_at(schema, {"music_length_ms": 16000}, "music_length_ms") == [
            "input/music_length_ms is only taken with prompt, which is not set; "
            "set prompt or leave music_length_ms out"
        ]

    def test_only_the_music_documents_pair_fields(self) -> None:
        pairing = {endpoint for endpoint, name in FIELDS if shipped_schema(endpoint).needs(name)}

        assert pairing == {self.MUSIC, "fal-ai/elevenlabs/music"}


class TestReferencesInTheDocuments:
    @pytest.mark.parametrize(("endpoint", "name"), params(URL_FIELDS))
    def test_a_field_named_for_a_url_takes_a_reference(self, endpoint: str, name: str) -> None:
        schema = shipped_schema(endpoint)
        payload = {**required_payload(schema), name: reference_for(schema.types(name))}

        assert problems_at(schema, payload, name) == []

    @pytest.mark.parametrize(("endpoint", "name"), params(TEXT_FIELDS))
    def test_a_text_field_that_is_no_url_refuses_a_reference(
        self, endpoint: str, name: str
    ) -> None:
        schema = shipped_schema(endpoint)

        assert problems_at(schema, {**required_payload(schema), name: REF}, name) == [
            f"input/{name} {reference_problem(REF)}"
        ]

    def test_there_are_fields_that_take_a_url(self) -> None:
        assert len(URL_FIELDS) >= 10

    def test_there_are_text_fields_that_take_none(self) -> None:
        assert len(TEXT_FIELDS) >= 40
