"""What a journal never keeps: a key, an Authorization header, a signed link, inline pixels."""

from __future__ import annotations

import json

import pytest
from falkit.journal_scrub import MASK, MAX_TEXT_CHARS, is_secret_name, scrub, scrub_text

FAL_KEY = "11111111-2222-3333-4444-555555555555:abcdef0123456789abcdef0123456789"
PROMPT = "A woman in a green coat opens the door of a bakery at dawn. Key light from the left."


class TestAnInputThatNeedsNothingRemoved:
    def test_a_prompt_and_its_settings_come_through_unchanged(self) -> None:
        payload = {
            "prompt": PROMPT,
            "duration": 4,
            "resolution": "720p",
            "generate_audio": False,
            "seed": None,
            "image_urls": ["https://v3.fal.media/files/zebra/plate.png"],
            "nested": {"loras": [{"path": "style-a", "scale": 0.5}]},
        }

        assert scrub(payload) == payload

    def test_a_copy_is_returned_and_the_input_stays_as_it_was(self) -> None:
        payload = {"prompt": PROMPT, "headers": {"Authorization": "Bearer abcdefgh12345678"}}
        before = json.dumps(payload)

        scrub(payload)

        assert json.dumps(payload) == before

    def test_the_word_key_in_a_prompt_is_not_taken_for_a_credential(self) -> None:
        text = "the key moment, a token gesture, a secret garden, password protected"

        assert scrub_text(text) == text

    def test_a_field_named_for_tokens_in_the_plural_is_a_setting_and_stays(self) -> None:
        assert scrub({"max_tokens": 200}) == {"max_tokens": 200}


class TestFieldsNamedLikeACredential:
    @pytest.mark.parametrize(
        "name",
        [
            "Authorization",
            "authorization",
            "Proxy-Authorization",
            "X-Api-Key",
            "api_key",
            "apiKey",
            "fal_key",
            "FAL-KEY",
            "key",
            "token",
            "access_token",
            "client_secret",
            "password",
            "Cookie",
            "Set-Cookie",
            "credentials",
        ],
    )
    def test_the_value_is_masked_whatever_it_is(self, name: str) -> None:
        assert scrub({name: "anything at all"}) == {name: MASK}

    def test_a_whole_object_under_such_a_name_is_masked(self) -> None:
        assert scrub({"credentials": {"id": "a", "secret": "b"}}) == {"credentials": MASK}

    def test_a_header_inside_a_nested_object_or_list_is_found(self) -> None:
        payload = {"webhook": {"headers": {"Authorization": "Key abcdef"}}, "calls": [{"key": "k"}]}

        assert scrub(payload) == {
            "webhook": {"headers": {"Authorization": MASK}},
            "calls": [{"key": MASK}],
        }

    @pytest.mark.parametrize("name", ["prompt", "keyframe", "monkey", "tokens", "secrets_of_x"])
    def test_a_name_that_only_contains_the_word_is_not_masked(self, name: str) -> None:
        assert is_secret_name(name) is False


class TestCredentialsInsideText:
    def test_an_authorization_header_pasted_into_a_prompt_is_masked(self) -> None:
        text = "see the request: Authorization: Bearer abcdef0123456789 and go on"

        found = scrub_text(text)

        assert "abcdef0123456789" not in found
        assert found == f"see the request: Authorization: {MASK} and go on"

    @pytest.mark.parametrize("scheme", ["Bearer ", "Basic ", "Key ", "bearer ", ""])
    def test_whatever_scheme_the_header_names_the_credential_is_masked(self, scheme: str) -> None:
        header = f"Proxy-Authorization: {scheme}dXNlcjpwYXNzd29yZA== done"

        found = scrub_text(header)

        assert "dXNlcjpwYXNzd29yZA" not in found
        assert found.endswith("done")

    def test_a_bare_bearer_token_is_masked(self) -> None:
        assert scrub_text("sent with Bearer abcdef0123456789xyz") == f"sent with Bearer {MASK}"

    def test_a_fal_key_is_masked_wherever_it_stands(self) -> None:
        found = scrub_text(f"use {FAL_KEY} for the call")

        assert FAL_KEY not in found
        assert MASK in found

    def test_a_key_in_a_value_deep_in_the_input_is_masked(self) -> None:
        found = scrub({"extra": [{"note": f"key={FAL_KEY}"}]})

        assert FAL_KEY not in json.dumps(found)

    def test_a_request_id_is_not_a_secret(self) -> None:
        text = "request 11111111-2222-3333-4444-555555555555 finished"

        assert scrub_text(text) == text


class TestLinks:
    def test_a_link_to_a_file_keeps_its_host_and_path(self) -> None:
        link = "https://v3.fal.media/files/zebra/AbCdEfGhIjKlMnOpQrStUvWxYz0123456789.png"

        assert scrub_text(link) == link

    def test_the_query_of_a_signed_link_goes_and_a_mark_says_so(self) -> None:
        link = "https://bucket.example.com/up/a.png?X-Amz-Signature=deadbeef&X-Amz-Expires=60"

        assert scrub_text(link) == f"https://bucket.example.com/up/a.png?{MASK}"

    def test_a_user_and_a_password_in_a_link_go(self) -> None:
        found = scrub_text("https://name:hunter2@host.example.com:8443/a/b.mp4")

        assert found == "https://host.example.com:8443/a/b.mp4"
        assert "hunter2" not in found

    def test_a_fragment_goes_too(self) -> None:
        assert scrub_text("https://host.example.com/a.png#token=abc") == (
            f"https://host.example.com/a.png?{MASK}"
        )

    def test_every_link_of_a_list_is_cleaned(self) -> None:
        links = ["https://a.example.com/1.png?sig=1", "https://a.example.com/2.png"]

        assert scrub({"image_urls": links}) == {
            "image_urls": [f"https://a.example.com/1.png?{MASK}", "https://a.example.com/2.png"]
        }

    def test_a_link_in_the_middle_of_a_sentence_leaves_the_sentence_alone(self) -> None:
        found = scrub_text("match the plate https://a.example.com/p.png?s=1 exactly")

        assert found == f"match the plate https://a.example.com/p.png?{MASK} exactly"

    def test_a_link_that_cannot_be_read_is_masked_whole(self) -> None:
        assert scrub_text("https://[broken/path") == MASK

    def test_a_link_with_no_host_is_masked_whole(self) -> None:
        assert scrub_text("https:///etc/passwd") == MASK


class TestWhatIsTooBig:
    def test_an_inline_picture_is_replaced_by_its_size(self) -> None:
        data = "data:image/png;base64," + "A" * 5000

        found = scrub({"image_url": data})

        assert found == {"image_url": "data:image/png;[5022 characters not kept]"}

    def test_a_text_far_longer_than_a_prompt_is_cut_and_says_by_how_much(self) -> None:
        found = scrub_text("w" * (MAX_TEXT_CHARS + 7))

        assert isinstance(found, str)
        assert found == "w" * MAX_TEXT_CHARS + "[7 more characters not kept]"

    def test_a_text_of_exactly_the_limit_is_kept_whole(self) -> None:
        text = "w" * MAX_TEXT_CHARS

        assert scrub_text(text) == text

    def test_a_prompt_of_the_largest_size_a_model_takes_is_kept_whole(self) -> None:
        text = " ".join(["word"] * 2000)

        assert scrub_text(text) == text

    def test_the_word_data_inside_another_word_is_no_picture(self) -> None:
        text = "the metadata:x,y of the clip"

        assert scrub_text(text) == text
