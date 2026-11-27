"""Which urls a download may fetch, and what is shown of a url that is not allowed."""

from __future__ import annotations

import logging

import pytest
from falkit.fetch_policy import (
    MAX_HOST_CHARS,
    MAX_SHOWN_CHARS,
    MAX_URL_CHARS,
    UrlRefusedError,
    check_download_url,
    check_upload_url,
    display_url,
    require_host,
)

BUCKET = "https://storage.googleapis.com/falserverless"
UPLOAD_HOST = "uploads.example.com"
SIGNED_PUT = f"https://{UPLOAD_HOST}/put/obj?X-Signature=SECRETSIG"
NOT_LISTED = "is neither one of fal's hosts nor allowed by name"
SECRETS = ("SECRETPATH", "SECRETSIG", "SECRETFRAG", "SECRETPW")

ALLOWED = [
    "https://v3.fal.media/files/zebra/clip.mp4",
    "https://v3b.fal.media/files/b/clip.mp4",
    "https://fal.media/files/clip.mp4",
    "https://fal.ai/files/clip.mp4",
    "https://cdn.fal.ai/files/clip.mp4",
    f"{BUCKET}/example/clip.mp4",
    "https://V3.FAL.MEDIA/files/clip.mp4",
    "HTTPS://v3.fal.media/files/clip.mp4",
    "https://v3.fal.media:443/files/clip.mp4",
    "https://v3.fal.media/files/clip.mp4?token=abc",
    "https://v3.fal.media",
    "https://a.b.c.fal.media/x",
    "https://v3.fal.media/files/a%20b.mp4",
]
# (url, a part of the reason)
REFUSED = [
    ("http://v3.fal.media/x.mp4", "only https is allowed"),
    ("ftp://v3.fal.media/x.mp4", "only https is allowed"),
    ("file:///etc/passwd", "only https is allowed"),
    ("javascript:alert(1)", "only https is allowed"),
    ("//v3.fal.media/x.mp4", "only https is allowed"),
    ("v3.fal.media/x.mp4", "only https is allowed"),
    ("https://user:pw@v3.fal.media/x.mp4", "carries credentials"),
    ("https://v3.fal.media@evil.example/x.mp4", "carries credentials"),
    ("https://evil.example\\@v3.fal.media/x.mp4", "backslash"),
    ("https://evil.example/x.mp4", "not one of fal's download hosts"),
    ("https://evil.example/x?u=https://v3.fal.media/x.mp4", "not one of fal's download hosts"),
    ("https://evil.example#@v3.fal.media/x.mp4", "not one of fal's download hosts"),
    ("https://evilfal.media/x.mp4", "not one of fal's download hosts"),
    ("https://notfal.ai/x.mp4", "not one of fal's download hosts"),
    ("https://fal.media.evil.example/x.mp4", "not one of fal's download hosts"),
    ("https://fal.ai.evil.example/x.mp4", "not one of fal's download hosts"),
    ("https://v3.fal.media./x.mp4", "not one of fal's download hosts"),
    ("https://fal.run/x.mp4", "not one of fal's download hosts"),
    ("https://127.0.0.1/x.mp4", "not one of fal's download hosts"),
    ("https://[::1]/x.mp4", "not one of fal's download hosts"),
    ("https:///x.mp4", "not one of fal's download hosts"),
    ("https://storage.googleapis.com/other-bucket/x.mp4", "not one of fal's download hosts"),
    ("https://storage.googleapis.com/falserverless", "not one of fal's download hosts"),
    ("https://storage.googleapis.com/falserverless-prod/x.mp4", "not one of fal's download hosts"),
    ("https://storage.googleapis.com/", "not one of fal's download hosts"),
    ("https://sub.storage.googleapis.com/falserverless/x.mp4", "not one of fal's download hosts"),
    ("https://v3.fal.media:8443/x.mp4", "port 8443"),
    ("https://v3.fal.media:80/x.mp4", "port 80"),
    ("https://v3.fal.media:abc/x.mp4", "cannot be read as a url"),
    (f"{BUCKET}/../other-bucket/x.mp4", "dot segment"),
    (f"{BUCKET}/%2e%2e/other-bucket/x.mp4", "dot segment"),
    (f"{BUCKET}/%2E%2E/other-bucket/x.mp4", "dot segment"),
    (f"{BUCKET}/./x.mp4", "dot segment"),
    ("https://v3.fal.media/a/../b.mp4", "dot segment"),
    (f"{BUCKET}/a%2f..%2fb.mp4", "hides a separator"),
    (f"{BUCKET}/a%5cb.mp4", "hides a separator"),
    (f"{BUCKET}/a%00b.mp4", "hides a separator"),
    ("https://v3.fal.media/a b.mp4", "a blank"),
    ("https://v3.fal.media/a\tb.mp4", "a blank"),
    ("https://v3.fal.media/a\nb.mp4", "a blank"),
    (" https://v3.fal.media/x.mp4", "a blank"),
    ("https://v3.fal.media/x.mp4 ", "a blank"),
    ("https://v3.fal.media/\x00.mp4", "control character"),
    ("https://v3.fal.media/\x7f.mp4", "control character"),
    ("https://v3.fal.media/\N{CYRILLIC SMALL LETTER EF}.mp4", "outside ASCII"),
    ("https://v3.fal.m\N{CYRILLIC SMALL LETTER IE}dia/x.mp4", "outside ASCII"),
    ("https://v3.fal.media/" + "a" * MAX_URL_CHARS, "longer than 2048 characters"),
]


class TestAllowedUrls:
    @pytest.mark.parametrize("url", ALLOWED)
    def test_a_url_on_fals_hosts_comes_back_as_it_was_given(self, url: str) -> None:
        assert check_download_url(url) == url

    def test_the_longest_url_that_fits_is_still_allowed(self) -> None:
        url = "https://v3.fal.media/" + "a" * (MAX_URL_CHARS - len("https://v3.fal.media/"))

        assert check_download_url(url) == url


class TestRefusedUrls:
    @pytest.mark.parametrize(("url", "reason"), REFUSED)
    def test_a_url_that_breaks_a_rule_is_refused_with_that_rule(
        self, url: str, reason: str
    ) -> None:
        with pytest.raises(UrlRefusedError, match="is refused") as caught:
            check_download_url(url)

        assert reason in str(caught.value)

    @pytest.mark.parametrize("url", [None, 5, b"https://v3.fal.media/x", ["https://fal.media"], ""])
    def test_a_value_that_is_no_text_is_refused_by_its_kind(self, url: object) -> None:
        with pytest.raises(UrlRefusedError, match="must be a non-empty text"):
            check_download_url(url)

    def test_the_query_of_a_refused_url_is_not_in_the_message_or_the_log(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.fetch_policy")

        with pytest.raises(UrlRefusedError) as caught:
            check_download_url("https://user:hunter2@evil.example/x.mp4?sig=SECRETSIG#frag")

        shown = str(caught.value) + " ".join(r.getMessage() for r in caplog.records)
        assert "SECRETSIG" not in shown
        assert "hunter2" not in shown
        assert "frag" not in shown
        assert "https://evil.example/x.mp4" in shown

    def test_the_refusal_is_logged_once_as_a_warning(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="falkit.fetch_policy")

        with pytest.raises(UrlRefusedError):
            check_download_url("http://v3.fal.media/x.mp4")

        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (
                logging.WARNING,
                "download refused for http://v3.fal.media/x.mp4: only https is allowed",
            )
        ]

    def test_an_allowed_url_leaves_no_log(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.DEBUG, logger="falkit.fetch_policy")

        check_download_url(ALLOWED[0])

        assert caplog.records == []


class TestDisplayUrl:
    @pytest.mark.parametrize(
        ("url", "shown"),
        [
            ("https://v3.fal.media/files/a.mp4", "https://v3.fal.media/files/a.mp4"),
            ("https://v3.fal.media/files/a.mp4?sig=abc#top", "https://v3.fal.media/files/a.mp4"),
            ("https://user:pw@v3.fal.media:443/a.mp4", "https://v3.fal.media/a.mp4"),
            ("  https://v3.fal.media/a.mp4  ", "https://v3.fal.media/a.mp4"),
            ("HTTPS://V3.FAL.MEDIA/A.mp4", "https://v3.fal.media/A.mp4"),
            ("https://v3.fal.media", "https://v3.fal.media"),
        ],
    )
    def test_a_url_is_shown_without_credentials_port_query_and_fragment(
        self, url: str, shown: str
    ) -> None:
        assert display_url(url) == shown

    @pytest.mark.parametrize(
        "url",
        ["https://[bad/x.mp4?sig=abc", "https://[bad/x.mp4#top", "https://[bad/x.mp4?a=1#top"],
    )
    def test_a_url_that_cannot_be_split_is_shown_up_to_its_query_or_fragment(
        self, url: str
    ) -> None:
        assert display_url(url) == "https://[bad/x.mp4"

    def test_a_long_url_is_cut_to_the_length_of_a_message(self) -> None:
        shown = display_url("https://v3.fal.media/" + "a" * 1000)

        assert len(shown) == MAX_SHOWN_CHARS
        assert shown.endswith("...")

    def test_a_control_character_in_the_path_cannot_reach_a_terminal(self) -> None:
        assert "\x1b" not in display_url("https://v3.fal.media/\x1b[31mred")


def breaks_a_rule_other_than_the_host(case: tuple[str, str]) -> bool:
    return "not one of fal's download hosts" not in case[1]


# The rules of the address itself, shown on a host the caller has named.
NAMED_HOST_REFUSED = [
    (url.replace("v3.fal.media", UPLOAD_HOST).replace("evil.example", UPLOAD_HOST), reason)
    for url, reason in filter(breaks_a_rule_other_than_the_host, REFUSED)
    if "storage.googleapis.com" not in url
]


class TestUploadUrls:
    @pytest.mark.parametrize("url", ALLOWED)
    def test_an_address_on_fals_hosts_needs_no_name(self, url: str) -> None:
        assert check_upload_url(url) == url

    def test_an_address_on_a_host_the_caller_named_is_allowed_with_its_signature(self) -> None:
        assert check_upload_url(SIGNED_PUT, [UPLOAD_HOST]) == SIGNED_PUT

    @pytest.mark.parametrize(
        "names", [(UPLOAD_HOST,), {UPLOAD_HOST}, [UPLOAD_HOST, "b.example.org"]]
    )
    def test_the_names_may_come_in_any_collection(self, names: object) -> None:
        assert check_upload_url(SIGNED_PUT, names) == SIGNED_PUT  # type: ignore[arg-type]

    def test_the_same_address_is_refused_when_the_host_is_not_named(self) -> None:
        with pytest.raises(
            UrlRefusedError, match=f"^the upload address is refused: .*{NOT_LISTED}$"
        ):
            check_upload_url(SIGNED_PUT)

    @pytest.mark.parametrize(
        "url",
        [
            f"https://sub.{UPLOAD_HOST}/x",
            f"https://x{UPLOAD_HOST}/x",
            f"https://{UPLOAD_HOST}.evil.example/x",
            "https://example.com/x",
            f"https://{UPLOAD_HOST}./x",
        ],
    )
    def test_a_name_allows_that_host_alone_and_not_its_subdomains_or_lookalikes(
        self, url: str
    ) -> None:
        with pytest.raises(UrlRefusedError, match=NOT_LISTED):
            check_upload_url(url, [UPLOAD_HOST])

    def test_the_host_of_the_address_is_read_in_lower_case(self) -> None:
        url = f"https://{UPLOAD_HOST.upper()}/x"

        assert check_upload_url(url, [UPLOAD_HOST]) == url

    @pytest.mark.parametrize(("url", "reason"), NAMED_HOST_REFUSED)
    def test_a_named_host_does_not_excuse_the_other_rules_of_an_address(
        self, url: str, reason: str
    ) -> None:
        with pytest.raises(UrlRefusedError, match=r"^the upload address is refused") as caught:
            check_upload_url(url, [UPLOAD_HOST])

        assert reason in str(caught.value)

    def test_a_named_host_may_be_the_bucket_host_with_any_path(self) -> None:
        url = "https://storage.googleapis.com/other-bucket/x"

        assert check_upload_url(url, ["storage.googleapis.com"]) == url

    def test_the_bucket_host_still_needs_the_bucket_path_when_it_is_not_named(self) -> None:
        with pytest.raises(UrlRefusedError, match=NOT_LISTED):
            check_upload_url("https://storage.googleapis.com/other-bucket/x")

    @pytest.mark.parametrize("url", [None, 5, b"https://v3.fal.media/x", ["https://fal.media"], ""])
    def test_a_value_that_is_no_text_is_refused_by_its_kind(self, url: object) -> None:
        with pytest.raises(UrlRefusedError, match="an upload url must be a non-empty text"):
            check_upload_url(url)

    def test_names_given_as_one_text_are_a_mistake_and_not_a_list_of_letters(self) -> None:
        with pytest.raises(ValueError, match="allowed_hosts must be a list of host names"):
            check_upload_url(SIGNED_PUT, UPLOAD_HOST)

    @pytest.mark.parametrize("name", ["", "Uploads.Example.com", "localhost", "127.0.0.1", 5, None])
    def test_a_name_that_is_no_host_is_refused_before_the_address_is_looked_at(
        self, name: object
    ) -> None:
        with pytest.raises(ValueError, match="a host must be"):
            check_upload_url(SIGNED_PUT, [name])  # type: ignore[list-item]

    @pytest.mark.parametrize(
        "url",
        [
            "https://evil.example/SECRETPATH/obj?X-Signature=SECRETSIG#SECRETFRAG",
            "https://user:SECRETPW@evil.example/SECRETPATH/obj?X-Signature=SECRETSIG",
            f"https://{UPLOAD_HOST}:8443/SECRETPATH/obj?X-Signature=SECRETSIG",
            f"https://{UPLOAD_HOST}/SECRETPATH/../obj?X-Signature=SECRETSIG",
            f"http://{UPLOAD_HOST}/SECRETPATH/obj?X-Signature=SECRETSIG",
        ],
    )
    def test_nothing_of_the_path_the_query_or_the_credentials_is_shown_or_logged(
        self, url: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger="falkit.fetch_policy")

        with pytest.raises(UrlRefusedError) as caught:
            check_upload_url(url, [UPLOAD_HOST])

        everything = str(caught.value) + " ".join(r.getMessage() for r in caplog.records)
        assert [s for s in SECRETS if s in everything] == []

    def test_the_host_is_named_when_it_is_the_reason(self) -> None:
        with pytest.raises(UrlRefusedError, match=r"the host 'evil\.example' "):
            check_upload_url("https://evil.example/SECRETPATH/obj?X-Signature=SECRETSIG")

    def test_the_refusal_is_logged_once_as_a_warning_and_an_allowed_address_leaves_no_log(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger="falkit.fetch_policy")

        check_upload_url(SIGNED_PUT, [UPLOAD_HOST])
        assert caplog.records == []
        with pytest.raises(UrlRefusedError):
            check_upload_url("http://v3.fal.media/x")

        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (logging.WARNING, "upload refused: only https is allowed")
        ]

    def test_the_longest_address_that_fits_is_allowed_and_one_more_is_not(self) -> None:
        stem = f"https://{UPLOAD_HOST}/"
        longest = stem + "a" * (MAX_URL_CHARS - len(stem))

        assert check_upload_url(longest, [UPLOAD_HOST]) == longest
        with pytest.raises(UrlRefusedError, match="longer than 2048 characters"):
            check_upload_url(longest + "a", [UPLOAD_HOST])


LABEL_63 = "a" * 63


class TestHostNames:
    @pytest.mark.parametrize(
        "name",
        [
            "uploads.example.com",
            "a.b",
            "a-b.c-d.example.co.uk",
            "xn--bcher-kva.example",
            "x1.y2",
            "1.2.3.example",
            f"{LABEL_63}.com",
        ],
    )
    def test_a_lower_case_dns_name_with_two_labels_or_more_is_a_host(self, name: str) -> None:
        assert require_host(name) == name

    def test_the_longest_name_is_253_characters(self) -> None:
        name = ".".join([LABEL_63, LABEL_63, LABEL_63, "a" * 61])

        assert len(name) == MAX_HOST_CHARS == 253
        assert require_host(name) == name
        with pytest.raises(ValueError, match="a host must be"):
            require_host(name + "a")

    @pytest.mark.parametrize(
        "name",
        [
            "",
            "localhost",
            "UPLOADS.example.com",
            "uploads.example.com.",
            ".example.com",
            "example..com",
            "-a.example.com",
            "a-.example.com",
            "a_b.example.com",
            "*.example.com",
            "example.com:443",
            "https://example.com",
            "example.com/x",
            "a b.example.com",
            "uploads.example.com\n",
            "\u0444.example.com",
            f"{LABEL_63}a.com",
            None,
            5,
            b"a.example.com",
        ],
    )
    def test_anything_else_is_refused(self, name: object) -> None:
        with pytest.raises(ValueError, match="a host must be a lower-case DNS name"):
            require_host(name)

    @pytest.mark.parametrize(
        "name",
        [
            "127.0.0.1",
            "1.2",
            "10.0.0.1",
            "0.0.0.0",
            "127.1",
            "0177.0.0.1",
            "0x7f.0.0.1",
            "a.1",
            "a.0x1",
        ],
    )
    def test_a_name_that_ends_in_a_number_is_an_address_and_not_a_name(self, name: str) -> None:
        with pytest.raises(ValueError, match="a name and not an address"):
            require_host(name)
