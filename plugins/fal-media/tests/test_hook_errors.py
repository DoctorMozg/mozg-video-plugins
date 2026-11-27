"""The classifier of failed fal calls, and the removal of secrets from the text it keeps."""

from __future__ import annotations

import dataclasses
import time

import pytest
from falkit.hook_errors import MAX_MESSAGE, Failure, classify, describe, redacted
from falkit.ledger_events import ERROR_KINDS, REFUSAL_KINDS

# Typed in from the Errors page of the fal docs (read 2026-10-24), not taken from the code.
DOCUMENTED_VALIDATION = [
    "value_error",
    "input_value_error",
    "missing",
    "image_too_small",
    "image_too_large",
    "image_load_error",
    "file_download_error",
    "face_detection_error",
    "file_too_large",
    "greater_than",
    "greater_than_equal",
    "less_than",
    "less_than_equal",
    "multiple_of",
    "sequence_too_short",
    "sequence_too_long",
    "one_of",
    "feature_not_supported",
    "invalid_archive",
    "archive_file_count_below_minimum",
    "archive_file_count_exceeds_maximum",
    "audio_duration_too_long",
    "audio_duration_too_short",
    "unsupported_audio_format",
    "unsupported_image_format",
    "unsupported_video_format",
    "video_duration_too_long",
    "video_duration_too_short",
    "bad_request",
]
DOCUMENTED_SERVER = [
    "internal_server_error",
    "downstream_service_error",
    "downstream_service_unavailable",
    "internal_error",
    "runner_scheduling_failure",
    "runner_disconnected",
    "runner_connection_refused",
    "runner_connection_error",
    "runner_incomplete_response",
    "runner_server_error",
]
DOCUMENTED_TIMEOUT = [
    "generation_timeout",
    "request_timeout",
    "startup_timeout",
    "runner_connection_timeout",
    "client_disconnected",
    "client_cancelled",
]
UUID = "1a2b3c4d-1111-2222-3333-444455556666"
SECRET = "0123456789abcdef0123456789abcdef"
# Below the size at which a bare run of characters is taken for a secret.
SHORT = "s3cr3t-value-42"
FAL_KEY = f"{UUID}:{SECRET}"


class TestDocumentedTypes:
    @pytest.mark.parametrize("name", DOCUMENTED_VALIDATION)
    def test_every_validation_type_of_the_fal_docs_is_a_validation_error(self, name: str) -> None:
        assert classify(name) == "validation"

    @pytest.mark.parametrize("name", DOCUMENTED_VALIDATION)
    def test_a_validation_type_is_found_inside_a_typed_error_line(self, name: str) -> None:
        assert classify(f"{name} at body.prompt: Something was wrong with the input") == (
            "validation"
        )

    @pytest.mark.parametrize("name", DOCUMENTED_SERVER)
    def test_every_server_type_of_the_fal_docs_is_a_server_error(self, name: str) -> None:
        assert classify(name) == "server"

    @pytest.mark.parametrize("name", DOCUMENTED_TIMEOUT)
    def test_every_timeout_type_of_the_fal_docs_is_a_timeout(self, name: str) -> None:
        assert classify(name) == "timeout"

    @pytest.mark.parametrize(
        ("text", "kind"),
        [
            ("content_policy_violation", "content_policy"),
            ("model_moderated", "model_moderated"),
            ("no_media_generated", "no_media_generated"),
        ],
    )
    def test_the_refusals_and_the_empty_result_have_their_own_kinds(
        self, text: str, kind: str
    ) -> None:
        assert classify(text) == kind

    def test_a_typed_line_such_as_the_reader_writes_it_is_a_refusal(self) -> None:
        line = "content_policy_violation at body.prompt: The content could not be processed"

        assert classify(line) == "content_policy"

    def test_every_answer_is_a_kind_the_ledger_knows(self) -> None:
        texts = DOCUMENTED_VALIDATION + DOCUMENTED_SERVER + DOCUMENTED_TIMEOUT + ["", "boom"]

        assert {classify(text) for text in texts} <= set(ERROR_KINDS)


class TestWords:
    @pytest.mark.parametrize(
        ("text", "kind"),
        [
            ("HTTP 401", "auth"),
            ("status 403", "auth"),
            ("Request failed with status 403.", "auth"),
            ("[403]", "auth"),
            ("HTTP/1.1 403 Forbidden", "auth"),
            ("Unauthorized", "auth"),
            ("Forbidden", "auth"),
            ("unauthorised request", "auth"),
            ("Authentication required", "auth"),
            ("User is locked. Reason: Exhausted balance.", "lock"),
            ("insufficient credits", "lock"),
            ("Exhausted balance", "lock"),
            ("Request timed out", "timeout"),
            ("the call timed out after 60 s", "timeout"),
            ("timeout", "timeout"),
            ("Time out", "timeout"),
            ("deadline exceeded", "timeout"),
            ("HTTP 504", "timeout"),
            ("status 499", "timeout"),
            ("500 Internal Server Error", "server"),
            ("Internal Server Error", "server"),
            ("Bad Gateway", "server"),
            ("Service Unavailable", "server"),
            ("HTTP 500", "server"),
            ("HTTP 502", "server"),
            ("HTTP 503", "server"),
            ("HTTP 429", "server"),
            ("Too Many Requests", "server"),
            ("rate limit exceeded", "server"),
            ("422", "validation"),
            ("HTTP 400", "validation"),
            ("HTTP 404", "validation"),
            ("Not Found", "validation"),
            ("Validation error", "validation"),
            ("Unprocessable Entity", "validation"),
            ("Field 'prompt' is missing", "validation"),
        ],
    )
    def test_plain_words_and_status_codes_are_read_as_the_design_lists_them(
        self, text: str, kind: str
    ) -> None:
        assert classify(text) == kind

    @pytest.mark.parametrize(
        "text",
        [
            "",
            "boom",
            "something went wrong",
            "MCP error -32603: Internal",
            "port 4033",
            "x403",
            "403x",
            "v1.403",
            "403.1",
            "-403",
            "403-1",
            "build 5000",
            "my_content_policy_violation_check",
            "my_content_policy_violation",
            "xcontent_policy_violation",
            "content_policy_violations",
            "greater_than_or_so",
            "xmodel_moderatedx",
            "unlocked",
            "lockedown",
        ],
    )
    def test_text_that_only_looks_like_a_code_or_a_word_is_left_unclassified(
        self, text: str
    ) -> None:
        assert classify(text) == "unclassified"

    def test_case_does_not_matter(self) -> None:
        assert classify("CONTENT_POLICY_VIOLATION") == "content_policy"
        assert classify("Http 403 FORBIDDEN") == "auth"


class TestPrecedence:
    @pytest.mark.parametrize(
        ("text", "kind"),
        [
            ("403 Forbidden: User is locked", "lock"),
            ("content_policy_violation and missing", "content_policy"),
            ("missing, then model_moderated", "model_moderated"),
            ("content_policy_violation and model_moderated", "content_policy"),
            ("model_moderated and no_media_generated", "model_moderated"),
            ("no_media_generated with 422", "no_media_generated"),
            ("422 request_timeout", "timeout"),
            ("504 internal server error", "timeout"),
            ("500 file_download_error", "server"),
            ("401 missing key", "auth"),
            ("locked after a 401", "lock"),
        ],
    )
    def test_the_more_specific_or_the_more_cautious_word_decides(
        self, text: str, kind: str
    ) -> None:
        assert classify(text) == kind


class TestFailure:
    def test_describe_pairs_the_kind_with_a_clean_one_line_message(self) -> None:
        failure = describe("content_policy_violation\nat body.prompt")

        assert failure == Failure("content_policy", "content_policy_violation at body.prompt")

    def test_only_the_two_refusal_kinds_count_as_refused(self) -> None:
        refused = {kind for kind in ERROR_KINDS if Failure(kind, "x").refused}

        assert refused == set(REFUSAL_KINDS)

    def test_a_failure_cannot_be_changed_after_it_was_made(self) -> None:
        failure = describe("boom")

        with pytest.raises(dataclasses.FrozenInstanceError):
            failure.kind = "server"  # type: ignore[misc]

    def test_an_empty_text_is_unclassified_with_an_empty_message(self) -> None:
        assert describe("") == Failure("unclassified", "")


class TestCostOfRedaction:
    def test_a_long_chain_of_labels_does_not_make_the_masking_crawl(self) -> None:
        started = time.perf_counter()

        shown = redacted("Authorization: " + "Bearer " * 20_000)

        assert shown.endswith("...")
        assert time.perf_counter() - started < 1.0

    def test_a_long_run_of_hex_digits_and_dashes_does_not_make_the_masking_crawl(self) -> None:
        started = time.perf_counter()

        shown = redacted("0123456789abcdef-" * 6_000)

        assert shown == "***"
        assert time.perf_counter() - started < 1.0


class TestRedaction:
    @pytest.mark.parametrize(
        "text",
        [
            f"Authorization: Key {SHORT}",
            f"Authorization: {SHORT}",
            f"Key {SHORT}",
            f"Key\n\n   {SHORT}",
            f"key={SHORT}",
            f"FAL_KEY={SHORT}",
            f"FAL-KEY: {SHORT}",
            f"fal_key {SHORT}",
            f"Bearer {SHORT}",
            f"bearer: {SHORT}",
            f"Authorization: Bearer {SHORT}",
            f"authorization: BEARER {SHORT}",
            f"token={SHORT}",
            f"api_key = {SHORT}",
            f"api-key: {SHORT}",
            f"apikey {SHORT}",
            f"secret: {SHORT}",
            f"password={SHORT}",
            f'{{"token":"{SHORT}"}}',
        ],
    )
    def test_a_secret_after_a_label_is_masked_even_when_it_is_short(self, text: str) -> None:
        shown = redacted(text)

        assert SHORT not in shown
        assert "***" in shown

    def test_the_token_behind_a_bearer_scheme_is_masked_and_the_scheme_stays(self) -> None:
        assert redacted("Authorization: Bearer abc123") == "Authorization: Bearer ***"
        assert redacted(f"sent Bearer {SHORT} twice") == "sent Bearer *** twice"

    def test_a_bearer_scheme_without_a_token_behind_it_is_masked_as_the_value(self) -> None:
        assert redacted("Authorization: Bearer") == "Authorization: ***"
        assert redacted("Authorization: Bearer abc") == "Authorization: *** abc"

    def test_a_secret_of_six_characters_is_masked_and_one_of_five_is_left(self) -> None:
        assert redacted("token abcdef") == "token ***"
        assert redacted("token abcde") == "token abcde"

    def test_up_to_three_marks_may_stand_between_the_label_and_the_secret(self) -> None:
        assert redacted(f"token = {SHORT}") == "token = ***"
        assert redacted(f"token == {SHORT}") == f"token == {SHORT}"

    @pytest.mark.parametrize(
        "pair",
        [
            FAL_KEY,
            "deadbeef:0123456789abcdef",
            "DEADBEEF:0123456789ABCDEF",
            "deadbeef:ZZZZyyyyXXXXwwww",
            f"{UUID}:{SECRET[:16]}",
        ],
    )
    def test_an_id_and_secret_pair_is_masked_without_any_label(self, pair: str) -> None:
        assert redacted(f"echoed {pair} back") == "echoed *** back"

    @pytest.mark.parametrize(
        ("text", "shown"),
        [
            ("id=deadbeef:0123456789abcdef", "id=***"),
            ("x-deadbeef:0123456789abcdef", "x***"),
            ("0123456789abcdef-deadbeef:0123456789abcdef", "***"),
        ],
    )
    def test_a_pair_is_masked_right_after_a_mark_and_inside_a_longer_run(
        self, text: str, shown: str
    ) -> None:
        assert redacted(text) == shown

    @pytest.mark.parametrize(
        "pair",
        [
            "deadbee:0123456789abcdef",
            "deadbeef:0123456789abcde",
            "ghijklmn:0123456789abcdef",
            "xyz:abc",
        ],
    )
    def test_a_pair_too_small_to_be_a_key_is_kept(self, pair: str) -> None:
        assert redacted(f"echoed {pair} back") == f"echoed {pair} back"

    def test_the_word_before_the_key_stays_so_that_the_message_still_reads(self) -> None:
        assert redacted(f"Authorization: Key {FAL_KEY} was refused") == (
            "Authorization: Key *** was refused"
        )

    @pytest.mark.parametrize("token", [SECRET, "A" * 32, "ab_cd-" * 6 + "ef", SECRET + SECRET])
    def test_a_long_run_of_id_characters_is_masked_even_without_a_label(self, token: str) -> None:
        assert redacted(f"upstream said {token} twice") == "upstream said *** twice"

    def test_a_run_one_character_short_of_the_limit_is_kept(self) -> None:
        shown = redacted("id " + "a" * 31)

        assert shown == "id " + "a" * 31

    @pytest.mark.parametrize("request_id", [UUID, UUID.upper()])
    def test_a_request_id_in_the_shape_of_a_uuid_is_kept(self, request_id: str) -> None:
        assert redacted(f"request {request_id} failed") == f"request {request_id} failed"

    def test_a_word_that_only_starts_with_a_label_is_not_a_label(self) -> None:
        assert redacted("the keyboards and tokenizers are fine") == (
            "the keyboards and tokenizers are fine"
        )

    def test_a_uuid_followed_by_more_id_characters_is_not_a_request_id_any_more(self) -> None:
        assert redacted(f"{UUID}{SECRET}") == "***"

    def test_a_url_in_capital_letters_loses_its_query_too(self) -> None:
        assert redacted("see HTTPS://EXAMPLE.COM/A?token=abc1234") == "see HTTPS://EXAMPLE.COM/A"

    def test_the_query_of_a_url_is_dropped_and_the_rest_of_it_stays(self) -> None:
        shown = redacted("see https://docs.fal.ai/errors?token=abc123&x=1#content_policy_violation")

        assert shown == "see https://docs.fal.ai/errors"

    def test_a_fragment_without_a_query_stays(self) -> None:
        shown = redacted("see https://docs.fal.ai/errors#content_policy_violation now")

        assert shown == "see https://docs.fal.ai/errors#content_policy_violation now"

    def test_the_user_and_password_of_a_url_are_dropped(self) -> None:
        shown = redacted("fetch https://user:hunter2@files.example.com/a/b.mp4 failed")

        assert shown == "fetch https://files.example.com/a/b.mp4 failed"

    def test_a_path_that_only_has_an_at_sign_in_it_is_kept(self) -> None:
        shown = redacted("see https://example.com/path@2x.png")

        assert shown == "see https://example.com/path@2x.png"

    def test_text_without_secrets_is_only_folded_to_one_line(self) -> None:
        assert redacted("a  b\n\tc\x07d") == "a b c?d"

    def test_the_result_is_cut_to_the_length_of_a_ledger_message(self) -> None:
        shown = redacted("word " * 200)

        assert len(shown) == MAX_MESSAGE == 240
        assert shown.endswith("...")

    def test_a_longer_limit_can_be_asked_for(self) -> None:
        assert len(redacted("x " * 3000, limit=500)) == 500

    def test_a_secret_is_masked_before_the_cut_so_that_no_half_of_it_survives(self) -> None:
        text = "x " * 115 + f"Key {SECRET[:16]} then more words"

        assert SECRET[:8] not in redacted(text)

    def test_an_empty_text_stays_empty(self) -> None:
        assert redacted("") == ""

    def test_the_kind_is_read_from_the_text_as_it_came_and_not_from_the_masked_one(self) -> None:
        failure = describe("failed: https://api.example.com/e?status=403")

        assert failure.kind == "auth"
        assert failure.message == "failed: https://api.example.com/e"

    def test_describe_masks_what_it_keeps_but_classifies_the_whole_text(self) -> None:
        failure = describe(f"403 Forbidden: Key {FAL_KEY} is locked")

        assert failure.kind == "lock"
        assert failure.message == "403 Forbidden: Key *** is locked"
