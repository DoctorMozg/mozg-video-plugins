"""Uploading a media file to a signed address: what is checked first, what is sent, what is said."""

from __future__ import annotations

import hashlib
import logging
import os
import re
from pathlib import Path

import pytest
from fal_fetch_docs import FakeReply, FakeRunner, probe_document, probed
from fal_upload_docs import (
    CLIP_AND_SOUND,
    CONTENT,
    FAL_URL,
    HOST,
    NAMED_URL,
    NO_STREAMS,
    SECRET,
    SOUND_ONLY,
    UNREADABLE,
    PuttingTransport,
    a_file,
    a_job,
    putting,
    uploader_for,
)
from falkit.config import UPLOAD_MAX_BYTES
from falkit.fetch_http import TransportError
from falkit.fetch_policy import UrlRefusedError
from falkit.fetch_probe import ProbeError
from falkit.fetch_process import ToolError, ToolMissingError
from falkit.upload import (
    Uploader,
    UploadFailedError,
    UploadJob,
    UploadRefusedError,
)

HEADER_SECRET = "SECRETHEADER"
RETURNED_HEADERS = (("Content-Type", "video/mp4"), ("X-Goog-Meta-Note", HEADER_SECRET))


@pytest.fixture
def clip(tmp_path: Path) -> Path:
    return a_file(tmp_path / "in")


def everything_said(
    caught: pytest.ExceptionInfo[Exception], caplog: pytest.LogCaptureFixture
) -> str:
    return str(caught.value) + " ".join(record.getMessage() for record in caplog.records)


class TestASuccessfulUpload:
    def test_the_file_goes_whole_to_the_address_with_its_length_and_the_headers_given(
        self, clip: Path
    ) -> None:
        transport = putting(FakeReply(200))
        uploader, _ = uploader_for(transport, CLIP_AND_SOUND)

        uploader.upload(a_job(clip, headers=RETURNED_HEADERS))

        (put,) = transport.puts
        assert (put.url, put.headers, put.length) == (
            FAL_URL,
            dict(RETURNED_HEADERS),
            len(CONTENT),
        )
        assert put.body == CONTENT

    def test_the_result_tells_what_was_sent_and_what_the_file_holds(self, clip: Path) -> None:
        uploader, _ = uploader_for(putting(FakeReply(200)), CLIP_AND_SOUND)

        uploaded = uploader.upload(a_job(clip))

        assert uploaded.path == clip
        assert uploaded.size == len(CONTENT)
        assert uploaded.sha256 == hashlib.sha256(CONTENT).hexdigest()
        assert (uploaded.status, uploaded.host) == (200, "v3.fal.media")
        assert (uploaded.probe.has_video, uploaded.probe.has_audio) == (True, True)
        assert (uploaded.probe.width, uploaded.probe.height) == (128, 72)

    @pytest.mark.parametrize("status", [200, 201, 202, 204, 299])
    def test_any_success_status_is_an_upload(self, clip: Path, status: int) -> None:
        uploader, _ = uploader_for(putting(FakeReply(status)), CLIP_AND_SOUND)

        assert uploader.upload(a_job(clip)).status == status

    def test_a_host_the_caller_named_is_used_and_reported(self, clip: Path) -> None:
        transport = putting(FakeReply(200))
        uploader, _ = uploader_for(transport, CLIP_AND_SOUND)

        uploaded = uploader.upload(a_job(clip, NAMED_URL, allowed_hosts=(HOST,)))

        assert (transport.puts[0].url, uploaded.host) == (NAMED_URL, HOST)

    def test_a_sound_without_a_picture_is_media_too(self, clip: Path) -> None:
        uploader, _ = uploader_for(putting(FakeReply(200)), SOUND_ONLY)

        uploaded = uploader.upload(a_job(clip))

        assert (uploaded.probe.has_video, uploaded.probe.has_audio) == (False, True)

    def test_ffprobe_is_asked_for_its_version_and_then_for_the_file(self, clip: Path) -> None:
        uploader, runner = uploader_for(putting(FakeReply(200)), CLIP_AND_SOUND)

        uploader.upload(a_job(clip))

        assert [call[0][:2] for call in runner.calls] == [
            ("ffprobe", "-version"),
            ("ffprobe", "-v"),
        ]
        assert runner.calls[1][0][-1] == str(clip)

    def test_the_reply_is_closed(self, clip: Path) -> None:
        transport = putting(FakeReply(200))
        uploader, _ = uploader_for(transport, CLIP_AND_SOUND)

        uploader.upload(a_job(clip))

        assert transport.all_closed

    def test_a_file_of_the_limit_size_is_sent_and_one_byte_more_is_not(self, clip: Path) -> None:
        transport = putting(FakeReply(200))
        exact, _ = uploader_for(transport, CLIP_AND_SOUND, max_bytes=len(CONTENT))
        smaller, runner = uploader_for(putting(), max_bytes=len(CONTENT) - 1)

        assert exact.upload(a_job(clip)).size == len(CONTENT)
        with pytest.raises(
            UploadRefusedError, match=rf"is {len(CONTENT)} bytes, over the limit of"
        ):
            smaller.upload(a_job(clip))
        assert runner.calls == []


class TestWhatIsRefusedBeforeAnythingIsSent:
    @pytest.mark.parametrize(
        ("url", "reason"),
        [
            (FAL_URL.replace("https", "http"), "only https is allowed"),
            (f"https://user:pw@v3.fal.media/put?sig={SECRET}", "carries credentials"),
            (f"https://v3.fal.media:8443/put?sig={SECRET}", "port 8443"),
            (f"https://evil.example/put?sig={SECRET}", "nor allowed by name"),
            (f"https://{HOST}/put?sig={SECRET}", "nor allowed by name"),
            (f"https://v3.fal.media/a/../b?sig={SECRET}", "dot segment"),
        ],
    )
    def test_an_address_the_policy_does_not_allow_ends_it_before_the_file_is_looked_at(
        self, tmp_path: Path, url: str, reason: str
    ) -> None:
        transport = putting()
        uploader, runner = uploader_for(transport)

        with pytest.raises(UrlRefusedError, match=re.escape(reason)):
            uploader.upload(a_job(tmp_path / "does-not-exist.mp4", url))

        assert (transport.puts, runner.calls) == ([], [])

    def test_a_directory_is_not_a_file(self, tmp_path: Path) -> None:
        transport = putting()
        uploader, runner = uploader_for(transport)

        with pytest.raises(UploadRefusedError) as caught:
            uploader.upload(a_job(tmp_path))

        assert str(caught.value) == f"{tmp_path} is not a regular file"

        assert (transport.puts, runner.calls) == ([], [])

    def test_a_pipe_is_not_a_file_and_is_never_opened(self, tmp_path: Path) -> None:
        pipe = tmp_path / "pipe.mp4"
        os.mkfifo(pipe)
        uploader, runner = uploader_for(putting())

        with pytest.raises(UploadRefusedError) as caught:
            uploader.upload(a_job(pipe))

        assert str(caught.value) == f"{pipe} is not a regular file"
        assert runner.calls == []

    def test_an_empty_file_is_refused_because_fal_takes_one_byte_or_more(
        self, tmp_path: Path
    ) -> None:
        empty = a_file(tmp_path, b"")
        uploader, runner = uploader_for(putting())

        with pytest.raises(UploadRefusedError, match=r"is empty, and fal takes a file of 1 byte"):
            uploader.upload(a_job(empty))

        assert runner.calls == []

    def test_a_file_over_the_limit_is_refused_with_both_sizes_and_before_ffprobe(
        self, clip: Path
    ) -> None:
        transport = putting()
        uploader, runner = uploader_for(transport, max_bytes=1000)

        with pytest.raises(UploadRefusedError) as caught:
            uploader.upload(a_job(clip))

        assert str(caught.value) == (
            f"{clip} is {len(CONTENT)} bytes, over the limit of 1000 bytes for a prepared upload"
        )
        assert (transport.puts, runner.calls) == ([], [])

    def test_the_documented_limit_of_90_mb_is_the_default(self, tmp_path: Path) -> None:
        assert UPLOAD_MAX_BYTES == 90_000_000
        edge, over = tmp_path / "edge.mp4", tmp_path / "over.mp4"
        edge.touch()
        over.touch()
        os.truncate(edge, 90_000_000)
        os.truncate(over, 90_000_001)
        transport = putting()
        uploader = Uploader(transport, FakeRunner(probed("", 0), UNREADABLE))

        with pytest.raises(
            UploadRefusedError, match=r"is 90000001 bytes, over the limit of 90000000"
        ):
            uploader.upload(a_job(over))
        with pytest.raises(
            UploadRefusedError, match=r"^only a picture, a video or a sound is uploaded"
        ):
            uploader.upload(a_job(edge))

        assert transport.puts == []

    def test_a_file_that_is_not_media_is_refused_with_what_ffprobe_said(
        self, tmp_path: Path
    ) -> None:
        notes = a_file(tmp_path, b"private notes", "notes.txt")
        transport = putting()
        uploader, _ = uploader_for(transport, UNREADABLE)

        with pytest.raises(UploadRefusedError) as caught:
            uploader.upload(a_job(notes))

        assert str(caught.value) == (
            "only a picture, a video or a sound is uploaded, and ffprobe cannot read "
            "'notes.txt': Invalid data found when processing input"
        )
        assert isinstance(caught.value.__cause__, ProbeError)
        assert transport.puts == []

    @pytest.mark.parametrize(
        ("step", "reason"),
        [
            (NO_STREAMS, "holds no picture and no sound"),
            (probed(probe_document(format_name="hls,applehttp")), "points at other files"),
            (probed("not json"), "printed no JSON"),
        ],
    )
    def test_a_file_that_ffprobe_cannot_make_media_of_is_refused(
        self, clip: Path, step: object, reason: str
    ) -> None:
        transport = putting()
        uploader, _ = uploader_for(transport, step)  # type: ignore[arg-type]

        with pytest.raises(UploadRefusedError, match=re.escape(reason)):
            uploader.upload(a_job(clip))

        assert transport.puts == []

    def test_a_file_that_is_missing_is_an_os_error_and_nothing_else_runs(
        self, tmp_path: Path
    ) -> None:
        transport = putting()
        uploader, runner = uploader_for(transport)

        with pytest.raises(FileNotFoundError):
            uploader.upload(a_job(tmp_path / "gone.mp4"))

        assert (transport.puts, runner.calls) == ([], [])


class TestPathsInMessages:
    def test_a_file_name_cannot_steer_a_terminal(self, tmp_path: Path) -> None:
        odd = a_file(tmp_path, b"", "evil\n\x1b[31mred.mp4")
        uploader, _ = uploader_for(putting())

        with pytest.raises(UploadRefusedError) as caught:
            uploader.upload(a_job(odd))

        assert "\n" not in str(caught.value)
        assert "\x1b" not in str(caught.value)
        assert "red.mp4 is empty" in str(caught.value)

    def test_a_long_path_is_cut_to_the_length_of_a_message(self, tmp_path: Path) -> None:
        deep = tmp_path / ("d" * 100) / ("e" * 100) / ("f" * 100)
        empty = a_file(deep, b"")
        uploader, _ = uploader_for(putting())

        with pytest.raises(UploadRefusedError) as caught:
            uploader.upload(a_job(empty))

        message = str(caught.value)
        assert message.startswith(str(empty)[:100])
        assert str(empty) not in message
        assert "...  is empty" not in message
        assert "... is empty" in message


class TestMissingTools:
    def test_a_machine_without_ffprobe_is_told_so_and_sends_nothing(self, clip: Path) -> None:
        transport = putting()
        uploader, _ = uploader_for(
            transport, tools=ToolMissingError("ffprobe is not installed or is not on PATH")
        )

        with pytest.raises(ToolMissingError, match="ffprobe is not installed"):
            uploader.upload(a_job(clip))

        assert transport.puts == []

    def test_an_ffprobe_that_does_not_run_is_not_mistaken_for_a_file_that_is_no_media(
        self, clip: Path
    ) -> None:
        transport = putting()
        uploader, runner = uploader_for(
            transport, tools=probed("", 127, "error while loading libx")
        )

        with pytest.raises(ToolError, match=r"^ffprobe does not run: error while loading libx$"):
            uploader.upload(a_job(clip))

        assert (transport.puts, len(runner.calls)) == ([], 1)

    def test_an_ffprobe_that_does_not_finish_is_a_tool_error(self, clip: Path) -> None:
        transport = putting()
        uploader, _ = uploader_for(transport, ToolError("ffprobe did not finish within 30 s"))

        with pytest.raises(ToolError, match="did not finish"):
            uploader.upload(a_job(clip))

        assert transport.puts == []


class TestWhenTheServerSaysNo:
    @pytest.mark.parametrize(
        ("status", "message"),
        [
            (300, "the server answered 300, not 2xx"),
            (301, "the server answered 301, not 2xx"),
            (307, "the server answered 307, not 2xx"),
            (400, "the server answered 400, not 2xx"),
            (401, "the server answered 401, not 2xx"),
            (403, "the server answered 403; the link has probably expired or was never valid"),
            (404, "the server answered 404; the link has probably expired or was never valid"),
            (410, "the server answered 410; the link has probably expired or was never valid"),
            (429, "the server answered 429; try again later"),
            (500, "the server answered 500; try again later"),
            (503, "the server answered 503; try again later"),
            (199, "the server answered 199, not 2xx"),
        ],
    )
    def test_a_status_that_is_not_a_success_is_an_error_that_says_what_to_do(
        self, clip: Path, status: int, message: str
    ) -> None:
        transport = putting(FakeReply(status))
        uploader, _ = uploader_for(transport, CLIP_AND_SOUND)

        with pytest.raises(UploadFailedError) as caught:
            uploader.upload(a_job(clip))

        assert str(caught.value) == message
        assert transport.all_closed

    def test_a_redirect_is_not_followed(self, clip: Path) -> None:
        transport = putting(FakeReply(307, {"location": "https://v3.fal.media/elsewhere"}))
        uploader, _ = uploader_for(transport, CLIP_AND_SOUND)

        with pytest.raises(UploadFailedError, match="307"):
            uploader.upload(a_job(clip))

        assert len(transport.puts) == 1

    def test_a_network_failure_comes_through_as_it_is(self, clip: Path) -> None:
        failure = TransportError("the request failed: TimeoutError: timed out")
        uploader, _ = uploader_for(putting(failure), CLIP_AND_SOUND)

        with pytest.raises(TransportError, match=r"^the request failed: TimeoutError"):
            uploader.upload(a_job(clip))

    def test_the_file_is_only_sent_once_whatever_the_answer(self, clip: Path) -> None:
        transport = putting(FakeReply(503), FakeReply(200))
        uploader, _ = uploader_for(transport, CLIP_AND_SOUND)

        with pytest.raises(UploadFailedError):
            uploader.upload(a_job(clip))

        assert len(transport.puts) == 1


class TestAFileThatChangesWhileItIsSent:
    def grow(self, clip: Path) -> None:
        clip.write_bytes(CONTENT + b"more bytes")

    def shrink(self, clip: Path) -> None:
        os.truncate(clip, 6000)

    def restore(self, clip: Path) -> None:
        clip.write_bytes(CONTENT)

    def test_a_file_that_grows_is_cut_at_its_announced_size_and_the_upload_is_an_error(
        self, clip: Path
    ) -> None:
        transport = putting(FakeReply(200), during=lambda: self.grow(clip))
        uploader, _ = uploader_for(transport, CLIP_AND_SOUND)

        with pytest.raises(UploadFailedError) as caught:
            uploader.upload(a_job(clip))

        assert transport.puts[0].body == CONTENT
        assert str(caught.value) == (
            f"{clip} changed while it was sent ({len(CONTENT)} bytes at the start, "
            f"{len(CONTENT)} sent, {len(CONTENT) + 10} after); "
            "the server holds an earlier state of it"
        )

    def test_a_file_that_shrinks_is_an_error_even_if_the_server_answers_200(
        self, clip: Path
    ) -> None:
        transport = putting(FakeReply(200), during=lambda: self.shrink(clip))
        uploader, _ = uploader_for(transport, CLIP_AND_SOUND)

        with pytest.raises(
            UploadFailedError, match=r"\(20480 bytes at the start, 6000 sent, 6000 after\)"
        ):
            uploader.upload(a_job(clip))

    def test_a_file_cut_short_while_it_is_sent_and_whole_again_afterwards_is_still_an_error(
        self, clip: Path
    ) -> None:
        transport = putting(
            FakeReply(200),
            during=lambda: self.shrink(clip),
            after=lambda: self.restore(clip),
        )
        uploader, _ = uploader_for(transport, CLIP_AND_SOUND)

        with pytest.raises(
            UploadFailedError, match=r"\(20480 bytes at the start, 6000 sent, 20480 after\)"
        ):
            uploader.upload(a_job(clip))

    def test_equal_size_rewrite_is_detected(self, clip: Path) -> None:
        def rewrite() -> None:
            clip.write_bytes(b"x" * len(CONTENT))
            os.utime(clip, (1, 1))

        uploader, _ = uploader_for(putting(FakeReply(200), during=rewrite), CLIP_AND_SOUND)
        with pytest.raises(UploadFailedError, match="changed while it was sent"):
            uploader.upload(a_job(clip))

    def test_a_body_read_without_a_size_is_still_cut_at_the_announced_size(
        self, clip: Path
    ) -> None:
        transport = putting(FakeReply(200), during=lambda: self.grow(clip), whole=True)
        uploader, _ = uploader_for(transport, CLIP_AND_SOUND)

        with pytest.raises(UploadFailedError, match="changed while it was sent"):
            uploader.upload(a_job(clip))

        assert transport.puts[0].body == CONTENT

    def test_a_broken_line_after_the_file_shrank_is_blamed_on_the_file(self, clip: Path) -> None:
        failure = TransportError("the request failed: RemoteDisconnected")
        transport = putting(failure, during=lambda: self.shrink(clip))
        uploader, _ = uploader_for(transport, CLIP_AND_SOUND)

        with pytest.raises(
            UploadFailedError, match=r"\(20480 bytes at the start, 6000 sent, 6000 after\)"
        ) as caught:
            uploader.upload(a_job(clip))

        assert caught.value.__cause__ is failure

    def test_a_broken_line_after_the_file_grew_is_blamed_on_the_file_too(self, clip: Path) -> None:
        failure = TransportError("the request failed: TimeoutError")
        transport = putting(failure, during=lambda: self.grow(clip))
        uploader, _ = uploader_for(transport, CLIP_AND_SOUND)

        with pytest.raises(
            UploadFailedError, match=r"\(20480 bytes at the start, 20480 sent, 20490 after\)"
        ):
            uploader.upload(a_job(clip))

    def test_a_broken_line_with_the_file_as_it_was_stays_the_error_of_the_network(
        self, clip: Path
    ) -> None:
        failure = TransportError("the request failed: TimeoutError")
        uploader, _ = uploader_for(putting(failure), CLIP_AND_SOUND)

        with pytest.raises(TransportError) as caught:
            uploader.upload(a_job(clip))

        assert caught.value is failure

    def test_a_changed_file_is_one_warning_that_gives_the_three_sizes(
        self, clip: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger="falkit")
        uploader, _ = uploader_for(
            putting(FakeReply(200), during=lambda: self.grow(clip)), CLIP_AND_SOUND
        )

        with pytest.raises(UploadFailedError):
            uploader.upload(a_job(clip))

        warnings = [r for r in caplog.records if r.levelno >= logging.WARNING]
        assert [(r.name, r.getMessage()) for r in warnings] == [
            (
                "falkit.upload",
                "clip.mp4 changed while it was sent: 20480 at the start, 20480 sent, 20490 after",
            )
        ]

    def test_a_bad_status_is_reported_before_a_change_of_the_file(self, clip: Path) -> None:
        transport = putting(FakeReply(403), during=lambda: self.grow(clip))
        uploader, _ = uploader_for(transport, CLIP_AND_SOUND)

        with pytest.raises(UploadFailedError, match="the server answered 403"):
            uploader.upload(a_job(clip))


class TestTheInputs:
    def test_a_job_needs_a_path(self) -> None:
        with pytest.raises(ValueError, match="path must be a Path"):
            UploadJob("clip.mp4", FAL_URL)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "headers",
        [
            {"Content-Type": "video/mp4"},
            [("Content-Type", "video/mp4")],
            "Content-Type: video/mp4",
            (["Content-Type", "video/mp4"],),
            (("Content-Type",),),
            (("Content-Type", "video/mp4", "extra"),),
            ("Content-Type", "video/mp4"),
            None,
        ],
    )
    def test_headers_are_a_tuple_of_name_and_value_pairs(self, clip: Path, headers: object) -> None:
        with pytest.raises(ValueError, match=r"headers must be a tuple of \(name, value\) pairs"):
            UploadJob(clip, FAL_URL, headers)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "name",
        [
            "Authorization",
            "authorization",
            "Proxy-Authorization",
            "Cookie",
            "Host",
            "Content-Length",
        ],
    )
    def test_a_credential_or_a_header_the_transport_sets_is_refused_without_its_value(
        self, clip: Path, name: str
    ) -> None:
        with pytest.raises(ValueError, match="is set by the transport") as caught:
            UploadJob(clip, FAL_URL, ((name, HEADER_SECRET),))

        assert HEADER_SECRET not in str(caught.value)

    @pytest.mark.parametrize(
        ("first", "second"),
        [
            ("Content-Type", "Content-Type"),
            ("Content-Type", "content-type"),
            ("content-type", "CONTENT-TYPE"),
        ],
    )
    def test_a_header_given_twice_in_other_cases_is_refused_by_name(
        self, clip: Path, first: str, second: str
    ) -> None:
        with pytest.raises(ValueError, match=rf"^the header {second} is given twice$"):
            UploadJob(clip, FAL_URL, ((first, "a/b"), (second, HEADER_SECRET)))

    def test_headers_with_different_names_are_kept_as_they_are(self, clip: Path) -> None:
        job = UploadJob(clip, FAL_URL, (("Content-Type", "a/b"), ("X-Other", "c")))

        assert job.headers == (("Content-Type", "a/b"), ("X-Other", "c"))

    @pytest.mark.parametrize("hosts", [[HOST], HOST, {HOST}, None])
    def test_the_allowed_hosts_are_a_tuple(self, clip: Path, hosts: object) -> None:
        with pytest.raises(ValueError, match="allowed_hosts must be a tuple of host names"):
            UploadJob(clip, FAL_URL, allowed_hosts=hosts)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "host", ["", "Uploads.Example.com", "localhost", "127.0.0.1", "a b.example.com"]
    )
    def test_a_name_that_is_not_a_host_is_refused(self, clip: Path, host: str) -> None:
        with pytest.raises(ValueError, match="a host must be"):
            UploadJob(clip, FAL_URL, allowed_hosts=(host,))

    @pytest.mark.parametrize("job", [None, "clip.mp4", {"path": "clip.mp4"}])
    def test_the_uploader_takes_a_job_and_nothing_else(self, job: object) -> None:
        uploader, runner = uploader_for(putting())

        with pytest.raises(ValueError, match="job must be an UploadJob"):
            uploader.upload(job)  # type: ignore[arg-type]

        assert runner.calls == []

    @pytest.mark.parametrize("limit", [0, -1, 1.5, "90", None, True])
    def test_the_size_limit_is_a_whole_number_of_bytes_above_zero(self, limit: object) -> None:
        with pytest.raises(ValueError, match="max_bytes must be a whole number"):
            Uploader(PuttingTransport(), FakeRunner(), limit)  # type: ignore[arg-type]

    @pytest.mark.parametrize("url", [None, 5, b"https://v3.fal.media/x", ""])
    def test_an_address_that_is_no_text_is_refused_by_its_kind(
        self, clip: Path, url: object
    ) -> None:
        uploader, runner = uploader_for(putting())

        with pytest.raises(UrlRefusedError, match="an upload url must be a non-empty text"):
            uploader.upload(UploadJob(clip, url))  # type: ignore[arg-type]

        assert runner.calls == []


class TestWhatIsLogged:
    def test_a_good_upload_is_logged_as_two_decisions_without_the_address_or_the_headers(
        self, clip: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger="falkit")
        uploader, _ = uploader_for(putting(FakeReply(200)), CLIP_AND_SOUND)

        uploader.upload(a_job(clip, headers=RETURNED_HEADERS))

        ours = [r for r in caplog.records if r.name == "falkit.upload"]
        assert [r.levelno for r in ours] == [logging.INFO, logging.INFO]
        assert ours[0].getMessage() == f"uploading clip.mp4 ({len(CONTENT)} bytes) to v3.fal.media"
        digest = hashlib.sha256(CONTENT).hexdigest()[:12]
        assert (
            ours[1].getMessage() == f"uploaded clip.mp4 to v3.fal.media: HTTP 200, sha256 {digest}"
        )
        said = " ".join(r.getMessage() for r in caplog.records)
        assert [s for s in (SECRET, HEADER_SECRET, "X-Signature") if s in said] == []

    def test_a_refusal_is_one_warning(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger="falkit")
        uploader, _ = uploader_for(putting())

        with pytest.raises(UploadRefusedError):
            uploader.upload(a_job(a_file(tmp_path, b""), headers=RETURNED_HEADERS))

        ours = [r for r in caplog.records if r.name == "falkit.upload"]
        assert [(r.levelno, r.getMessage()) for r in ours] == [
            (
                logging.WARNING,
                f"upload refused: {tmp_path / 'clip.mp4'} is empty, "
                "and fal takes a file of 1 byte or more",
            )
        ]

    @pytest.mark.parametrize("status", [403, 500, 301])
    def test_a_server_that_says_no_is_one_warning_with_the_status(
        self, clip: Path, caplog: pytest.LogCaptureFixture, status: int
    ) -> None:
        caplog.set_level(logging.DEBUG, logger="falkit")
        uploader, _ = uploader_for(putting(FakeReply(status)), CLIP_AND_SOUND)

        with pytest.raises(UploadFailedError) as caught:
            uploader.upload(a_job(clip, headers=RETURNED_HEADERS))

        warnings = [r for r in caplog.records if r.levelno >= logging.WARNING]
        assert [r.getMessage() for r in warnings] == [
            f"the server answered {status} to the upload of clip.mp4"
        ]
        assert [s for s in (SECRET, HEADER_SECRET) if s in everything_said(caught, caplog)] == []
