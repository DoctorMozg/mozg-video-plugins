"""A download is bounded: room first, the body checked, a deadline, no `.part` left."""

from __future__ import annotations

import errno
import inspect
import logging
import os
import shutil
import time
from pathlib import Path

import pytest
from fal_fetch_docs import (
    CLIP_BODY,
    CLIP_URL,
    FULLWIDTH_TWELVE,
    MIB,
    NEXT_URL,
    SMALL_LIMITS,
    DiskUsage,
    FailingFile,
    FakeDisk,
    FakeReply,
    FakeTransport,
    InterruptingClock,
    ManualClock,
    RecordingReply,
    TickingReply,
    download_rig,
    folder_listing,
    length_header,
    log_messages,
    new_slot,
    ok_reply,
    redirect_reply,
)
from falkit import fetch_download
from falkit.fetch_download import (
    Downloader,
    DownloadError,
    Limits,
    SizeError,
    free_bytes,
)
from falkit.fetch_files import PathTakenError, Slot, open_part
from falkit.fetch_http import TransportError


@pytest.fixture
def slot(tmp_path: Path) -> Slot:
    return new_slot(tmp_path)


class TestRoomIsCheckedFirst:
    def test_a_declared_size_over_the_cap_is_refused_before_the_body_is_read(
        self, slot: Slot
    ) -> None:
        reply = RecordingReply(200, {"Content-Length": "1001"}, CLIP_BODY)
        current = download_rig(reply)

        with pytest.raises(SizeError, match="announces 1001 B, over the cap of 1000 B"):
            current.download(slot)

        assert reply.sizes == []
        assert reply.closed
        assert folder_listing(slot) == []
        assert current.disk.asked == []

    def test_a_declared_size_exactly_at_the_cap_is_accepted(self, slot: Slot) -> None:
        body = b"x" * 1000

        result = download_rig(ok_reply(body, headers=length_header(body))).download(slot)

        assert result.size == 1000

    def test_big_sizes_are_shown_in_mebibytes(self, slot: Slot) -> None:
        limits = Limits(max_bytes=2 * MIB, margin_bytes=0, unknown_bytes=0)
        reply = ok_reply(headers={"Content-Length": str(3 * MIB)})

        with pytest.raises(SizeError, match=r"announces 3\.0 MiB, over the cap of 2\.0 MiB"):
            download_rig(reply, limits=limits).download(slot)

    @pytest.mark.parametrize(
        ("digits", "shown"),
        [
            ("1" * 18, "105963812934.0"),
            ("1" * 19, "953674316406.2"),
            ("9" * 5000, "953674316406.2"),
        ],
    )
    def test_a_length_of_absurd_size_is_over_any_cap(
        self, slot: Slot, digits: str, shown: str
    ) -> None:
        reply = ok_reply(headers={"Content-Length": digits})

        with pytest.raises(SizeError, match=rf"announces {shown} MiB, over the cap of 1000 B"):
            download_rig(reply).download(slot)

    @pytest.mark.parametrize(
        ("announced", "shown"),
        [(MIB - 1, "1048575 B"), (MIB, "1.0 MiB"), (MIB + MIB // 2, "1.5 MiB")],
    )
    def test_sizes_switch_to_mebibytes_at_exactly_one_mebibyte(
        self, slot: Slot, announced: int, shown: str
    ) -> None:
        limits = Limits(max_bytes=1000, margin_bytes=0, unknown_bytes=0)
        reply = ok_reply(headers={"Content-Length": str(announced)})

        with pytest.raises(SizeError, match=rf"announces {shown}, over the cap of 1000 B"):
            download_rig(reply, limits=limits).download(slot)

    def test_a_failure_of_size_is_logged_like_any_other(
        self, slot: Slot, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.fetch_download")
        reply = ok_reply(headers={"Content-Length": "1001"})

        with pytest.raises(SizeError):
            download_rig(reply).download(slot)

        assert log_messages(caplog) == [
            f"download of {CLIP_URL} failed: {CLIP_URL} announces 1001 B, over the cap of 1000 B"
        ]

    def test_the_folder_of_the_part_is_the_one_asked_about(self, slot: Slot) -> None:
        current = download_rig(ok_reply(CLIP_BODY, headers=length_header(CLIP_BODY)))

        current.download(slot)

        assert current.disk.asked == [slot.part.parent]

    @pytest.mark.parametrize("free", [0, 219])
    def test_a_known_size_needs_the_size_plus_the_margin(self, slot: Slot, free: int) -> None:
        current = download_rig(
            ok_reply(CLIP_BODY, headers=length_header(CLIP_BODY)), disk=FakeDisk(free)
        )

        with pytest.raises(SizeError, match=rf"only {free} B free in .*, but the file needs 220 B"):
            current.download(slot)

        assert current.transport.all_closed
        assert folder_listing(slot) == []

    @pytest.mark.parametrize("free", [220, 221, 10**12])
    def test_exactly_enough_room_is_enough(self, slot: Slot, free: int) -> None:
        result = download_rig(
            ok_reply(CLIP_BODY, headers=length_header(CLIP_BODY)), disk=FakeDisk(free)
        ).download(slot)

        assert result.size == len(CLIP_BODY)

    def test_the_message_names_the_margin(self, slot: Slot) -> None:
        current = download_rig(
            ok_reply(CLIP_BODY, headers=length_header(CLIP_BODY)), disk=FakeDisk(0)
        )

        with pytest.raises(SizeError, match="including a margin of 100 B"):
            current.download(slot)

    def test_an_unknown_size_is_assumed_to_need_the_allowance_plus_the_margin(
        self, slot: Slot
    ) -> None:
        with pytest.raises(SizeError, match="a file of unknown size needs 400 B"):
            download_rig(ok_reply(CLIP_BODY), disk=FakeDisk(399)).download(slot)

    def test_an_unknown_size_with_exactly_enough_room_is_accepted(self, slot: Slot) -> None:
        assert download_rig(ok_reply(CLIP_BODY), disk=FakeDisk(400)).download(slot).size == len(
            CLIP_BODY
        )

    def test_without_limits_the_documented_ones_apply(self, slot: Slot) -> None:
        transport = FakeTransport([ok_reply(CLIP_BODY), ok_reply(CLIP_BODY)])
        wanted = (256 + 1024) * MIB

        refused = Downloader(transport, free_space=FakeDisk(wanted - 1))
        enough = Downloader(transport, free_space=FakeDisk(wanted))

        with pytest.raises(SizeError, match=r"needs 1280\.0 MiB including a margin of 1024\.0 MiB"):
            refused.download(CLIP_URL, slot)
        assert enough.download(CLIP_URL, slot).size == len(CLIP_BODY)


class TestTheBodyIsChecked:
    def test_a_body_over_the_cap_without_a_declared_size_is_cut_off(self, slot: Slot) -> None:
        current = download_rig(ok_reply(b"x" * 600, b"x" * 401))

        with pytest.raises(SizeError, match="the body is over the cap of 1000 B"):
            current.download(slot)

        assert folder_listing(slot) == []
        assert current.transport.all_closed

    def test_a_body_of_exactly_the_cap_is_kept(self, slot: Slot) -> None:
        assert download_rig(ok_reply(b"x" * 600, b"x" * 400)).download(slot).size == 1000

    def test_fewer_bytes_than_announced_is_a_broken_download(self, slot: Slot) -> None:
        reply = ok_reply(CLIP_BODY, headers={"Content-Length": "130"})

        with pytest.raises(DownloadError, match="ended after 120 of 130 bytes"):
            download_rig(reply).download(slot)

        assert folder_listing(slot) == []

    def test_more_bytes_than_announced_is_refused(self, slot: Slot) -> None:
        reply = ok_reply(CLIP_BODY, headers={"Content-Length": "100"})

        with pytest.raises(DownloadError, match="more than the 100 bytes it announced"):
            download_rig(reply).download(slot)

        assert folder_listing(slot) == []

    @pytest.mark.parametrize("headers", [{}, {"Content-Length": "0"}])
    def test_an_empty_body_is_an_error(self, slot: Slot, headers: dict[str, str]) -> None:
        with pytest.raises(DownloadError, match="sent an empty body"):
            download_rig(ok_reply(headers=headers)).download(slot)

        assert folder_listing(slot) == []

    @pytest.mark.parametrize("value", ["abc", "-5", "12.5", "1e3", FULLWIDTH_TWELVE, "5, 5"])
    def test_a_length_that_is_not_a_number_is_ignored_with_a_warning(
        self, slot: Slot, caplog: pytest.LogCaptureFixture, value: str
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit")

        result = download_rig(ok_reply(CLIP_BODY, headers={"Content-Length": value})).download(slot)

        assert result.size == len(CLIP_BODY)
        assert log_messages(caplog) == [f"ignoring a Content-Length of {value!r}"]

    def test_a_blank_length_is_ignored_quietly(
        self, slot: Slot, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit")

        download_rig(ok_reply(CLIP_BODY, headers={"Content-Length": "  "})).download(slot)

        assert caplog.records == []

    def test_spaces_around_a_length_are_ignored(self, slot: Slot) -> None:
        reply = ok_reply(CLIP_BODY, headers={"Content-Length": " 121 "})

        with pytest.raises(DownloadError, match="ended after 120 of 121 bytes"):
            download_rig(reply).download(slot)


class TestEncoding:
    @pytest.mark.parametrize("encoding", ["gzip", "GZIP", " br ", "deflate", "gzip, br", "zstd"])
    def test_a_compressed_body_is_refused_before_anything_else_happens(
        self, slot: Slot, encoding: str
    ) -> None:
        current = download_rig(ok_reply(CLIP_BODY, headers={"Content-Encoding": encoding}))

        with pytest.raises(DownloadError, match="compressed the body"):
            current.download(slot)

        assert current.disk.asked == []
        assert current.transport.all_closed
        assert folder_listing(slot) == []

    @pytest.mark.parametrize("encoding", ["", "identity", "IDENTITY", "  identity "])
    def test_a_plain_body_is_accepted(self, slot: Slot, encoding: str) -> None:
        reply = ok_reply(CLIP_BODY, headers={"Content-Encoding": encoding})

        assert download_rig(reply).download(slot).size == len(CLIP_BODY)


class TestDeadline:
    def test_a_download_that_runs_past_the_deadline_is_stopped(self, slot: Slot) -> None:
        clock = ManualClock()
        reply = TickingReply(clock, 6.0, b"abc", b"def", b"ghi")

        with pytest.raises(DownloadError, match="did not finish within 10 s"):
            download_rig(reply, clock=clock).download(slot)

        assert folder_listing(slot) == []

    def test_a_download_exactly_at_the_deadline_is_still_fine(self, slot: Slot) -> None:
        clock = ManualClock()
        reply = TickingReply(clock, 5.0, b"abc", b"def")

        result = download_rig(reply, clock=clock).download(slot)

        assert result.size == 6

    def test_the_time_spent_on_redirects_counts_too(self, slot: Slot) -> None:
        clock = ManualClock()
        reply = TickingReply(clock, 0.0, b"abc", b"def")

        with pytest.raises(DownloadError, match="did not finish within 10 s"):
            download_rig(redirect_reply(NEXT_URL), reply, clock=clock, hop_seconds=6.0).download(
                slot
            )

    def test_the_deadline_is_the_one_given(self, slot: Slot) -> None:
        clock = ManualClock()
        limits = Limits(max_bytes=1000, margin_bytes=0, unknown_bytes=0, deadline_s=2.5)
        reply = TickingReply(clock, 2.0, b"abc", b"def")

        with pytest.raises(DownloadError, match=r"within 2\.5 s"):
            download_rig(reply, clock=clock, limits=limits).download(slot)


class TestAFailureLeavesNoPartBehind:
    def test_a_body_that_breaks_off_removes_the_part_and_keeps_the_cause(self, slot: Slot) -> None:
        current = download_rig(
            ok_reply(b"abc", TransportError("the body broke off: reset by peer"))
        )

        with pytest.raises(TransportError, match="body broke off"):
            current.download(slot)

        assert folder_listing(slot) == []
        assert current.transport.all_closed

    def test_a_failure_to_connect_leaves_nothing(self, slot: Slot) -> None:
        with pytest.raises(TransportError, match="the request failed"):
            download_rig(TransportError("the request failed: timed out")).download(slot)

        assert folder_listing(slot) == []

    def test_a_part_that_someone_else_made_is_not_touched(self, slot: Slot) -> None:
        slot.part.write_bytes(b"foreign")
        current = download_rig(ok_reply(CLIP_BODY))

        with pytest.raises(PathTakenError):
            current.download(slot)

        assert slot.part.read_bytes() == b"foreign"
        assert current.transport.all_closed

    def test_a_full_disk_is_reported_in_words_and_the_part_removed(
        self, slot: Slot, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(fetch_download, "open_part", lambda s: FailingFile(open_part(s)))

        with pytest.raises(DownloadError, match="could not be written: No space left on device"):
            download_rig(ok_reply(CLIP_BODY)).download(slot)

        assert folder_listing(slot) == []

    def test_a_failing_sync_is_reported_in_words_and_the_part_removed(
        self, slot: Slot, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def broken(fd: int) -> None:
            raise OSError(errno.EIO, os.strerror(errno.EIO))

        monkeypatch.setattr(os, "fsync", broken)

        with pytest.raises(DownloadError, match="could not be written: Input/output error"):
            download_rig(ok_reply(CLIP_BODY)).download(slot)

        assert folder_listing(slot) == []

    def test_an_interrupt_removes_the_part_and_goes_on_up(self, slot: Slot) -> None:
        current = Downloader(
            FakeTransport([ok_reply(b"abc", b"def")]),
            clock=InterruptingClock(),
            free_space=FakeDisk(),
            limits=SMALL_LIMITS,
        )

        with pytest.raises(KeyboardInterrupt):
            current.download(CLIP_URL, slot)

        assert folder_listing(slot) == []

    def test_a_failure_is_logged_once_with_its_reason(
        self, slot: Slot, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.fetch_download")

        with pytest.raises(DownloadError):
            download_rig(FakeReply(404)).download(slot)

        assert log_messages(caplog) == [
            f"download of {CLIP_URL} failed: the server answered 404; "
            "the link has probably expired or was never valid"
        ]


class TestLimits:
    def test_the_defaults_are_the_documented_numbers(self) -> None:
        limits = Limits()

        assert limits.max_bytes == 512 * MIB
        assert limits.margin_bytes == 1024 * MIB
        assert limits.unknown_bytes == 256 * MIB
        assert limits.deadline_s == 900.0

    @pytest.mark.parametrize(
        ("name", "value"),
        [
            ("max_bytes", 0),
            ("max_bytes", -1),
            ("max_bytes", 1.5),
            ("max_bytes", True),
            ("margin_bytes", -1),
            ("margin_bytes", None),
            ("unknown_bytes", -1),
            ("unknown_bytes", "5"),
            ("deadline_s", 0),
            ("deadline_s", -1.0),
            ("deadline_s", float("nan")),
            ("deadline_s", True),
        ],
    )
    def test_nonsense_is_refused_by_name(self, name: str, value: object) -> None:
        with pytest.raises(ValueError, match=name):
            Limits(**{name: value})  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "changes",
        [{"max_bytes": 1}, {"margin_bytes": 0}, {"unknown_bytes": 0}, {"deadline_s": 0.001}],
    )
    def test_the_smallest_sensible_values_are_accepted(self, changes: dict[str, float]) -> None:
        assert Limits(**changes)  # type: ignore[arg-type]


class TestTheDefaultCollaborators:
    def test_the_default_clock_is_the_monotonic_one(self) -> None:
        parameter = inspect.signature(Downloader.__init__).parameters["clock"]

        assert parameter.default is time.monotonic

    def test_the_default_disk_probe_looks_at_the_real_disk(self, slot: Slot) -> None:
        limits = Limits(max_bytes=1000, margin_bytes=10**18, unknown_bytes=0)
        downloader = Downloader(FakeTransport([ok_reply(CLIP_BODY)]), limits=limits)

        with pytest.raises(SizeError, match="free in"):
            downloader.download(CLIP_URL, slot)

    def test_the_real_disk_has_room_for_a_small_file(self, slot: Slot) -> None:
        limits = Limits(max_bytes=1000, margin_bytes=1, unknown_bytes=0)
        downloader = Downloader(FakeTransport([ok_reply(CLIP_BODY)]), limits=limits)

        assert downloader.download(CLIP_URL, slot).size == len(CLIP_BODY)


class TestFreeBytes:
    def test_it_reports_the_free_bytes_of_the_given_folder(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        asked: list[Path] = []

        def usage(folder: Path) -> DiskUsage:
            asked.append(folder)
            return DiskUsage(total=100, used=40, free=60)

        monkeypatch.setattr(shutil, "disk_usage", usage)

        assert free_bytes(tmp_path) == 60
        assert asked == [tmp_path]
