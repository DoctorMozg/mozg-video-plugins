"""A download: the bytes, the redirects, the statuses and the url policy."""

from __future__ import annotations

import hashlib
import logging
import os
import re
from dataclasses import replace
from pathlib import Path

import pytest
from fal_fetch_docs import (
    CLIP_BODY,
    CLIP_URL,
    MIB,
    NEXT_URL,
    SECRET,
    SIGNED_URL,
    SMALL_LIMITS,
    FakeReply,
    FakeTransport,
    RecordingReply,
    download_rig,
    folder_listing,
    length_header,
    log_messages,
    new_slot,
    ok_reply,
    redirect_chain,
    redirect_reply,
)
from falkit.errors import FalError
from falkit.fetch_download import (
    Downloaded,
    Downloader,
    DownloadError,
    Limits,
    SizeError,
)
from falkit.fetch_files import Slot
from falkit.fetch_http import Request
from falkit.fetch_policy import DownloadHosts, UrlRefusedError


@pytest.fixture
def slot(tmp_path: Path) -> Slot:
    return new_slot(tmp_path)


class TestADownload:
    def test_the_bytes_land_in_the_part_and_the_result_describes_them(self, slot: Slot) -> None:
        headers = {"Content-Type": "video/mp4", **length_header(CLIP_BODY)}

        result = download_rig(ok_reply(CLIP_BODY, headers=headers)).download(slot)

        assert result == Downloaded(
            slot, len(CLIP_BODY), hashlib.sha256(CLIP_BODY).hexdigest(), "video/mp4"
        )
        assert slot.part.read_bytes() == CLIP_BODY
        assert not slot.final.exists()

    def test_chunks_are_joined_and_hashed_as_one_body(self, slot: Slot) -> None:
        result = download_rig(ok_reply(b"abc", b"def", b"ghi")).download(slot)

        assert (result.size, result.sha256) == (9, hashlib.sha256(b"abcdefghi").hexdigest())
        assert slot.part.read_bytes() == b"abcdefghi"

    def test_a_body_is_read_in_pieces_of_one_mebibyte(self, slot: Slot) -> None:
        big = bytes(range(256)) * (2 * MIB // 256 + 1)
        reply = RecordingReply(200, None, big)
        limits = Limits(max_bytes=4 * MIB, margin_bytes=0, unknown_bytes=0)

        result = download_rig(reply, limits=limits).download(slot)

        assert result.sha256 == hashlib.sha256(big).hexdigest()
        assert reply.sizes == [1024 * 1024] * 4

    def test_a_missing_content_type_stays_missing(self, slot: Slot) -> None:
        assert download_rig(ok_reply(CLIP_BODY)).download(slot).content_type is None

    def test_the_request_is_a_plain_get_without_headers_or_body(self, slot: Slot) -> None:
        current = download_rig(ok_reply(CLIP_BODY))

        current.download(slot)

        assert current.transport.requests == [Request("GET", CLIP_URL)]

    def test_the_reply_is_closed(self, slot: Slot) -> None:
        current = download_rig(ok_reply(CLIP_BODY))

        current.download(slot)

        assert len(current.transport.replies) == 1
        assert current.transport.all_closed

    def test_the_data_is_flushed_to_disk_before_the_download_is_reported(
        self, slot: Slot, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        sizes: list[int] = []
        monkeypatch.setattr(os, "fsync", lambda fd: sizes.append(os.fstat(fd).st_size))

        download_rig(ok_reply(CLIP_BODY)).download(slot)

        assert sizes == [len(CLIP_BODY)]

    def test_start_and_end_are_logged_without_the_query(
        self, slot: Slot, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="falkit")

        download_rig(ok_reply(CLIP_BODY)).download(slot, SIGNED_URL)

        digest = hashlib.sha256(CLIP_BODY).hexdigest()[:12]
        assert log_messages(caplog) == [
            f"downloading {CLIP_URL} into clip.mp4.part",
            f"downloaded {len(CLIP_BODY)} bytes from {CLIP_URL}, sha256 {digest}",
        ]


class TestRedirects:
    def test_a_redirect_to_another_fal_host_is_followed(self, slot: Slot) -> None:
        current = download_rig(redirect_reply(NEXT_URL), ok_reply(CLIP_BODY))

        result = current.download(slot)

        assert [request.url for request in current.transport.requests] == [CLIP_URL, NEXT_URL]
        assert result.size == len(CLIP_BODY)

    @pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
    def test_every_redirect_status_is_followed(self, slot: Slot, status: int) -> None:
        current = download_rig(redirect_reply(NEXT_URL, status), ok_reply(CLIP_BODY))

        current.download(slot)

        assert len(current.transport.requests) == 2

    @pytest.mark.parametrize("status", [300, 304, 305, 306, 309])
    def test_other_statuses_are_not_redirects_even_with_a_location(
        self, slot: Slot, status: int
    ) -> None:
        current = download_rig(redirect_reply(NEXT_URL, status))

        with pytest.raises(DownloadError, match=f"answered {status}, not 200"):
            current.download(slot)

        assert len(current.transport.requests) == 1

    def test_each_hop_is_logged_without_its_query(
        self, slot: Slot, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="falkit.fetch_download")

        download_rig(redirect_reply(f"{NEXT_URL}?sig=abc"), ok_reply(CLIP_BODY)).download(slot)

        assert log_messages(caplog)[0] == f"redirected to {NEXT_URL}"

    def test_a_target_keeps_its_own_query_for_the_request(self, slot: Slot) -> None:
        current = download_rig(redirect_reply(f"{NEXT_URL}?sig=abc"), ok_reply(CLIP_BODY))

        current.download(slot)

        assert current.transport.requests[1].url == f"{NEXT_URL}?sig=abc"

    @pytest.mark.parametrize(
        ("location", "target"),
        [
            ("/other/file.mp4?sig=1", "https://v3.fal.media/other/file.mp4?sig=1"),
            ("sibling.mp4", "https://v3.fal.media/files/abc/sibling.mp4"),
            ("//cdn.fal.media/x.mp4", "https://cdn.fal.media/x.mp4"),
            (
                "https://storage.googleapis.com/falserverless/abc/out.mp4",
                "https://storage.googleapis.com/falserverless/abc/out.mp4",
            ),
        ],
    )
    def test_a_location_is_resolved_against_the_current_url(
        self, slot: Slot, location: str, target: str
    ) -> None:
        current = download_rig(redirect_reply(location), ok_reply(CLIP_BODY))

        current.download(slot)

        assert current.transport.requests[1].url == target

    @pytest.mark.parametrize(
        ("location", "why"),
        [
            ("https://evil.example/out.mp4", "not one of fal's download hosts"),
            ("//evil.example/out.mp4", "not one of fal's download hosts"),
            ("https://v3.fal.media.evil.example/out.mp4", "not one of fal's download hosts"),
            ("https://storage.googleapis.com/other-bucket/out.mp4", "not one of fal's"),
            ("http://v3.fal.media/files/abc/out.mp4", "only https is allowed"),
            ("file:///etc/passwd", "only https is allowed"),
            ("https://user:pw@v3.fal.media/out.mp4", "it carries credentials"),
            ("https://v3.fal.media/é.mp4", "letter outside ASCII"),
        ],
    )
    def test_a_redirect_off_the_policy_is_refused_and_nothing_else_is_asked(
        self, slot: Slot, location: str, why: str
    ) -> None:
        current = download_rig(redirect_reply(location))

        with pytest.raises(UrlRefusedError, match=why):
            current.download(slot)

        assert len(current.transport.requests) == 1
        assert current.transport.all_closed
        assert folder_listing(slot) == []

    def test_a_target_that_is_not_a_url_is_refused_without_echoing_it(self, slot: Slot) -> None:
        with pytest.raises(UrlRefusedError, match="redirect target cannot be read as a url"):
            download_rig(redirect_reply("https://[::1")).download(slot)

    def test_three_redirects_are_followed(self, slot: Slot) -> None:
        current = download_rig(*redirect_chain(3), ok_reply(CLIP_BODY))

        result = current.download(slot)

        assert len(current.transport.requests) == 4
        assert result.size == len(CLIP_BODY)

    def test_a_fourth_redirect_is_refused_and_not_followed(self, slot: Slot) -> None:
        current = download_rig(*redirect_chain(4))

        with pytest.raises(
            DownloadError, match=re.escape(f"more than 3 redirects from {CLIP_URL}")
        ):
            current.download(slot)

        assert len(current.transport.requests) == 4
        assert current.transport.all_closed

    @pytest.mark.parametrize("location", [None, "", "   "])
    def test_a_redirect_without_a_target_is_an_error(
        self, slot: Slot, location: str | None
    ) -> None:
        with pytest.raises(
            DownloadError, match=re.escape(f"redirected from {CLIP_URL} to nowhere")
        ):
            download_rig(redirect_reply(location)).download(slot)


class TestStatuses:
    @pytest.mark.parametrize("status", [403, 404, 410])
    def test_a_gone_link_is_said_to_have_expired(self, slot: Slot, status: int) -> None:
        with pytest.raises(
            DownloadError, match=f"answered {status}; the link has probably expired"
        ):
            download_rig(FakeReply(status)).download(slot)

    @pytest.mark.parametrize("status", [429, 500, 502, 503, 599])
    def test_a_server_that_struggles_is_said_to_be_worth_a_retry(
        self, slot: Slot, status: int
    ) -> None:
        with pytest.raises(DownloadError, match=f"answered {status}; try again later"):
            download_rig(FakeReply(status)).download(slot)

    @pytest.mark.parametrize("status", [201, 204, 206, 400, 401, 405, 418, 499])
    def test_any_other_status_is_not_a_download(self, slot: Slot, status: int) -> None:
        with pytest.raises(DownloadError, match=f"answered {status}, not 200"):
            download_rig(FakeReply(status)).download(slot)

    def test_a_failed_status_closes_the_reply_and_writes_nothing(self, slot: Slot) -> None:
        current = download_rig(FakeReply(404, None, CLIP_BODY))

        with pytest.raises(DownloadError):
            current.download(slot)

        assert current.transport.all_closed
        assert folder_listing(slot) == []
        assert current.disk.asked == []


class TestThePolicyIsApplied:
    @pytest.mark.parametrize(
        "url",
        [
            "https://example.com/out.mp4",
            "http://v3.fal.media/out.mp4",
            "ftp://v3.fal.media/out.mp4",
            "https://user@v3.fal.media/out.mp4",
            "",
            None,
            5,
        ],
    )
    def test_a_url_off_the_policy_is_refused_before_any_request(
        self, slot: Slot, url: object
    ) -> None:
        current = download_rig(ok_reply(CLIP_BODY))

        with pytest.raises(UrlRefusedError):
            current.download(slot, url)

        assert current.transport.requests == []
        assert folder_listing(slot) == []

    def test_a_slot_that_is_not_a_slot_is_a_programming_error(self) -> None:
        with pytest.raises(ValueError, match="slot must be a Slot"):
            Downloader(FakeTransport([ok_reply(CLIP_BODY)])).download(CLIP_URL, "clip.mp4")  # type: ignore[arg-type]

    def test_a_signed_url_is_never_shown_anywhere(
        self, slot: Slot, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG)
        wrong_size = ok_reply(CLIP_BODY, headers={"Content-Length": "5000"})

        with pytest.raises(SizeError) as caught:
            download_rig(wrong_size).download(slot, SIGNED_URL)

        assert SECRET not in str(caught.value)
        assert SECRET not in caplog.text
        assert CLIP_URL in str(caught.value)

    @pytest.mark.parametrize(
        "script",
        [
            [FakeReply(404)],
            [redirect_reply(None)],
            redirect_chain(4, f"?token={SECRET}"),
            [redirect_reply(f"https://evil.example/x?token={SECRET}")],
            [ok_reply(CLIP_BODY, headers={"Content-Encoding": "gzip"})],
            [ok_reply(CLIP_BODY, headers={"Content-Length": "999"})],
        ],
        ids=["status", "no target", "too many", "off policy", "compressed", "short body"],
    )
    def test_no_failure_leaks_the_query_into_a_message_or_a_log(
        self, slot: Slot, caplog: pytest.LogCaptureFixture, script: list[FakeReply]
    ) -> None:
        caplog.set_level(logging.DEBUG)

        with pytest.raises(FalError) as caught:
            download_rig(*script).download(slot, SIGNED_URL)

        assert SECRET not in str(caught.value)
        assert SECRET not in caplog.text


MIRROR = DownloadHosts(("mirror.example.org",), (), "the test's mirror")
MIRROR_URL = "https://mirror.example.org/files/out.mp4"


class TestAHostListPassedIn:
    def test_by_default_only_fal_hosts_are_fetched(self, slot: Slot) -> None:
        current = download_rig(ok_reply(CLIP_BODY))

        with pytest.raises(UrlRefusedError, match="is not one of fal's download hosts"):
            current.download(slot, "https://huggingface.co/acme/toy/resolve/0123/toy.onnx")

        assert current.transport.requests == []

    def test_the_list_in_the_limits_decides_the_first_url(self, slot: Slot) -> None:
        limits = replace(SMALL_LIMITS, hosts=MIRROR)
        assert download_rig(ok_reply(CLIP_BODY), limits=limits).download(slot, MIRROR_URL).size

    def test_the_list_in_the_limits_decides_every_redirect(self, slot: Slot) -> None:
        current = download_rig(redirect_reply(CLIP_URL), limits=replace(SMALL_LIMITS, hosts=MIRROR))

        with pytest.raises(UrlRefusedError, match="is not the test's mirror"):
            current.download(slot, MIRROR_URL)

        assert [request.url for request in current.transport.requests] == [MIRROR_URL]
        assert folder_listing(slot) == []

    def test_a_list_that_is_not_a_host_list_is_a_programming_error(self) -> None:
        with pytest.raises(ValueError, match="hosts must be a DownloadHosts"):
            Limits(hosts=("huggingface.co",))  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("domains", "paths", "named", "problem"),
        [
            (("Mirror.example.org",), (), "a mirror", "lower-case DNS name"),
            (("10.0.0.1",), (), "a mirror", "not an address"),
            ((), (("bucket.example.org", "/models"),), "a mirror", "start and end with a slash"),
            ((), (("bucket.example.org", "/"),), "a mirror", "start and end with a slash"),
            (("mirror.example.org",), (), " ", "named must say"),
        ],
    )
    def test_a_host_list_holds_only_names_and_closed_paths(
        self,
        domains: tuple[str, ...],
        paths: tuple[tuple[str, str], ...],
        named: str,
        problem: str,
    ) -> None:
        with pytest.raises(ValueError, match=problem):
            DownloadHosts(domains, paths, named)
