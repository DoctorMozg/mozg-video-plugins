"""The guard prices a reference video by the length recorded when it went up through falkit."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from fal_hook_docs import fal_payload
from fal_ledger_cli_docs import GARBAGE
from fal_ledger_docs import PutRows, budget_row
from fal_main_docs import Hook, Ran
from fal_upload_records_docs import VIDEO_URL, a_tail, an_upload
from falkit.ledger import Ledger
from falkit.upload_records import UploadRecords

REFERENCE = "bytedance/seedance-2.5/reference-to-video"
OTHER_URL = "https://v3.fal.media/files/lion/other.mp4"
# Input and output seconds alike at 0.473 a second (720p) x 0.6 for video inputs, plus the margin.
PER_SECOND = 0.473 * 0.6 * 1.05
OUTPUT_SECONDS = 5

pytestmark = pytest.mark.usefixtures("frozen_calendar")


def submit(*videos: str, tool_use_id: str = "toolu_1") -> dict[str, object]:
    fields = {"prompt": "a street", "duration": OUTPUT_SECONDS, "video_urls": list(videos)}
    return fal_payload(
        "pre", "submit_job", {"endpoint_id": REFERENCE, "input": fields}, tool_use_id
    )


def decision(ran: Ran) -> str:
    return str(json.loads(ran.out)["hookSpecificOutput"]["permissionDecision"])


def reserved(ledger: Ledger, tool_use_id: str = "toolu_1") -> float:
    return ledger.snapshot().entries[tool_use_id].usd_reserved


@pytest.fixture
def roomy(put_rows: PutRows) -> None:
    """A budget that asks for a yes at no price a test makes, so the call is allowed."""
    put_rows(budget_row(50.0, confirm_above_usd=40.0))


@pytest.mark.usefixtures("roomy")
class TestWhatIsReserved:
    def test_a_video_that_went_up_is_reserved_by_its_measured_seconds(
        self, hook: Hook, ledger: Ledger, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_tail(), VIDEO_URL, duration_s=3.04))

        ran = hook(submit(VIDEO_URL))

        assert decision(ran) == "allow"
        assert reserved(ledger) == pytest.approx((OUTPUT_SECONDS + 3.04) * PER_SECOND)

    def test_every_video_of_the_request_adds_its_seconds(
        self, hook: Hook, ledger: Ledger, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_tail(), VIDEO_URL, duration_s=3.0))
        upload_records.add_upload(an_upload(a_tail("s03"), OTHER_URL, "other", duration_s=5.5))

        hook(submit(VIDEO_URL, OTHER_URL))

        assert reserved(ledger) == pytest.approx((OUTPUT_SECONDS + 3.0 + 5.5) * PER_SECOND)

    def test_a_video_with_no_record_is_reserved_at_the_limit(
        self, hook: Hook, ledger: Ledger
    ) -> None:
        hook(submit(VIDEO_URL))

        assert reserved(ledger) == pytest.approx((OUTPUT_SECONDS + 30.2) * PER_SECOND)

    def test_one_video_with_no_record_puts_the_whole_request_at_the_limit(
        self, hook: Hook, ledger: Ledger, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_tail(), VIDEO_URL, duration_s=3.0))

        hook(submit(VIDEO_URL, OTHER_URL))

        assert reserved(ledger) == pytest.approx((OUTPUT_SECONDS + 30.2) * PER_SECOND)

    def test_a_record_of_a_video_whose_length_was_not_measured_keeps_the_limit(
        self, hook: Hook, ledger: Ledger, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_tail(), VIDEO_URL, duration_s=None))

        hook(submit(VIDEO_URL))

        assert reserved(ledger) == pytest.approx((OUTPUT_SECONDS + 30.2) * PER_SECOND)

    def test_a_damaged_file_of_records_is_not_believed_and_the_limit_is_kept(
        self, hook: Hook, ledger: Ledger, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_tail(), VIDEO_URL, duration_s=3.0))
        with upload_records.path.open("ab") as handle:
            handle.write(GARBAGE)

        ran = hook(submit(VIDEO_URL))

        assert decision(ran) == "allow"
        assert reserved(ledger) == pytest.approx((OUTPUT_SECONDS + 30.2) * PER_SECOND)

    def test_a_file_of_records_that_cannot_be_read_keeps_the_limit_and_the_call_runs(
        self, hook: Hook, ledger: Ledger, upload_records: UploadRecords
    ) -> None:
        upload_records.path.mkdir(parents=True)

        ran = hook(submit(VIDEO_URL))

        assert (ran.code, decision(ran)) == (0, "allow")
        assert reserved(ledger) == pytest.approx((OUTPUT_SECONDS + 30.2) * PER_SECOND)


class TestWhatTheCapsDo:
    @pytest.fixture(autouse=True)
    def tight(self, put_rows: PutRows) -> None:
        # Room for a short tail and not for the limit, which is priced at $10.49 here.
        put_rows(budget_row(5.0, confirm_above_usd=40.0))

    def test_the_measured_seconds_fit_under_a_cap_that_the_limit_would_break(
        self, hook: Hook, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_tail(), VIDEO_URL, duration_s=3.04))

        assert decision(hook(submit(VIDEO_URL))) == "allow"

    def test_the_limit_does_not_fit_and_the_call_is_denied(self, hook: Hook) -> None:
        assert decision(hook(submit(VIDEO_URL))) == "deny"


@pytest.mark.usefixtures("roomy")
class TestTheRecordsAreOnlyRead:
    def test_a_file_that_is_there_is_left_as_it_is(
        self, hook: Hook, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_tail(), VIDEO_URL, duration_s=3.0))
        before = upload_records.path.read_bytes()

        hook(submit(VIDEO_URL))

        assert upload_records.path.read_bytes() == before

    def test_no_file_is_made_for_a_run_that_finds_none(
        self, hook: Hook, upload_records: UploadRecords
    ) -> None:
        hook(submit(VIDEO_URL))

        assert not upload_records.path.exists()
        assert not upload_records.path.with_suffix(".lock").exists()

    def test_a_request_without_video_inputs_does_not_open_them(
        self, hook: Hook, upload_records: UploadRecords
    ) -> None:
        upload_records.path.mkdir(parents=True)

        ran = hook(submit())

        assert (ran.code, decision(ran)) == (0, "allow")


@pytest.mark.usefixtures("roomy")
class TestTheHomeOfTheRecords:
    def test_they_come_from_the_home_the_hook_was_given_and_not_from_the_process(
        self,
        hook: Hook,
        ledger: Ledger,
        upload_records: UploadRecords,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        upload_records.add_upload(an_upload(a_tail(), VIDEO_URL, duration_s=3.0))
        given = dict(os.environ)
        monkeypatch.setenv("FAL_MEDIA_HOME", str(tmp_path / "elsewhere"))

        hook(submit(VIDEO_URL), env=given)

        assert reserved(ledger) == pytest.approx((OUTPUT_SECONDS + 3.0) * PER_SECOND)
