"""Reading the endpoint, the input and the marker out of the input of a billable call."""

from __future__ import annotations

import pytest
from falkit.billable_request import MAX_MARKER_CHARS, BadRequestError, read_marker, read_request
from falkit.errors import FalError
from falkit.request_hash import input_sha256


def call(**fields: object) -> dict[str, object]:
    return {"endpoint_id": "fal-ai/test/video", "input": {"prompt": "a quiet street"}, **fields}


class TestReadRequest:
    def test_the_endpoint_the_input_and_its_hash_are_read(self) -> None:
        request = read_request(call())

        assert request.endpoint == "fal-ai/test/video"
        assert request.payload == {"prompt": "a quiet street"}
        assert request.input_sha256 == input_sha256({"prompt": "a quiet street"})
        assert request.marker is None

    def test_the_endpoint_is_kept_exactly_as_the_call_gave_it(self) -> None:
        assert read_request(call(endpoint_id=" fal-ai/x ")).endpoint == " fal-ai/x "

    def test_other_fields_of_the_call_do_not_change_the_hash(self) -> None:
        plain = read_request(call())
        extended = read_request(call(expiration_seconds=60, store_payload=False))

        assert extended.input_sha256 == plain.input_sha256

    def test_the_order_of_the_input_fields_does_not_change_the_hash(self) -> None:
        one = read_request(call(input={"a": 1, "b": 2}))
        two = read_request(call(input={"b": 2, "a": 1}))

        assert one.input_sha256 == two.input_sha256

    def test_a_different_input_has_a_different_hash(self) -> None:
        one = read_request(call(input={"a": 1}))
        two = read_request(call(input={"a": 2}))

        assert one.input_sha256 != two.input_sha256

    def test_an_empty_input_is_still_an_input(self) -> None:
        assert read_request(call(input={})).payload == {}

    def test_the_end_user_id_becomes_the_marker(self) -> None:
        request = read_request(call(input={"prompt": "p", "end_user_id": "step-3-attempt-1"}))

        assert request.marker == "step-3-attempt-1"

    def test_a_long_marker_is_cut(self) -> None:
        marker = read_request(call(input={"end_user_id": "m" * 500})).marker

        assert marker is not None
        assert len(marker) == 120
        assert MAX_MARKER_CHARS == 120
        assert marker.endswith("...")

    @pytest.mark.parametrize("marker", ["", "   ", 5, None, ["x"], {"a": 1}, True])
    def test_a_marker_that_is_not_a_real_text_is_ignored(self, marker: object) -> None:
        assert read_request(call(input={"end_user_id": marker})).marker is None


class TestSeedMarker:
    """H3 and nano-banana have no `end_user_id`, so a plan marks their takes with the seed."""

    @pytest.mark.parametrize("seed", [0, 1561522259, 2**31 - 1, 2**63, -7])
    def test_a_whole_number_seed_becomes_the_marker_as_text(self, seed: int) -> None:
        assert read_request(call(input={"prompt": "p", "seed": seed})).marker == str(seed)

    def test_the_end_user_id_wins_over_the_seed(self) -> None:
        assert read_marker({"end_user_id": "s01-a2", "seed": 42}) == "s01-a2"

    @pytest.mark.parametrize("text", ["", "   ", 5, None, True])
    def test_an_end_user_id_that_is_no_text_leaves_the_seed(self, text: object) -> None:
        assert read_marker({"end_user_id": text, "seed": 42}) == "42"

    @pytest.mark.parametrize("seed", [True, False, 4.0, "42", None, [1], 2**64, -(2**64)])
    def test_a_seed_that_is_no_whole_number_of_a_seed_field_is_ignored(self, seed: object) -> None:
        assert read_marker({"seed": seed}) is None

    @pytest.mark.parametrize("seed", [2**64 - 1, -(2**64) + 1])
    def test_the_widest_seed_a_field_could_hold_is_still_read(self, seed: int) -> None:
        assert read_marker({"seed": seed}) == str(seed)

    def test_an_input_with_neither_has_no_marker(self) -> None:
        assert read_marker({"prompt": "p"}) is None


class TestRefusals:
    @pytest.mark.parametrize("endpoint", [None, "", "  ", 5, ["x"], {"a": 1}])
    def test_a_call_without_a_usable_endpoint_is_refused(self, endpoint: object) -> None:
        with pytest.raises(BadRequestError, match=r"endpoint_id must be a non-empty text"):
            read_request(call(endpoint_id=endpoint))

    def test_a_call_with_no_endpoint_key_is_refused(self) -> None:
        with pytest.raises(
            BadRequestError, match=r"endpoint_id must be a non-empty text, got None"
        ):
            read_request({"input": {}})

    @pytest.mark.parametrize("payload", [None, "a prompt", '{"a": 1}', 5, ["x"], True])
    def test_an_input_that_is_no_object_is_refused(self, payload: object) -> None:
        with pytest.raises(BadRequestError, match=r"input must be a JSON object, got "):
            read_request(call(input=payload))

    def test_a_call_with_no_input_key_is_refused(self) -> None:
        with pytest.raises(BadRequestError, match=r"input must be a JSON object, got None"):
            read_request({"endpoint_id": "e"})

    def test_an_input_that_cannot_be_written_as_json_is_refused(self) -> None:
        with pytest.raises(BadRequestError, match=r"the input cannot be written as JSON"):
            read_request(call(input={"a": float("nan")}))

    def test_the_refusal_is_a_fal_error_with_the_cause_kept(self) -> None:
        with pytest.raises(BadRequestError) as caught:
            read_request(call(input={"a": object()}))

        assert isinstance(caught.value, FalError)
        assert isinstance(caught.value.__cause__, ValueError)
