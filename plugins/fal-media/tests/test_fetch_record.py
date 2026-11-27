"""What a fetch writes into the ledger: which links are left, each file, and the final check."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
from fal_fetch_cli_docs import OTHER_SHA, SHA, entry_of, fetched_file, finished, kinds, link
from fal_fetch_docs import (
    CLIP_PROBE,
    CLIP_URL,
    NEXT_URL,
    SECRET,
    SIGNED_URL,
    FakePricer,
)
from fal_hook_docs import SPEECH, VIDEO, toy_models
from fal_ledger_docs import ENDPOINT, FakeClock, event, failed_call, refused_call, reserved, rows_of
from falkit.fetch import Failed, Rejected
from falkit.fetch_record import (
    FetchRecorder,
    NotFetchableError,
    StillRunningError,
    Wanted,
)
from falkit.ledger import Ledger
from falkit.ledger_events import Event
from falkit.ledger_money import charge_of
from falkit.settle import Settlement, Settler
from falkit.settle_cli import Settlement as Dashboard
from falkit.settle_cli import settle_call

PRICED = Settlement(0.75, "estimated from the files: 3 s at $0.25 a second")
UNPRICED = Settlement(None, "the worst case stays: speech is not priced from a file")
# A completion the hook stored before it skipped the preview fal's MCP server adds.
PREVIEWED = [
    link(CLIP_URL, "result.images[0].url"),
    link("https://refinery.fal.media/url/x/tr:w-768/preview.webp", "previews[0].preview_url"),
]


@pytest.fixture
def pricer() -> FakePricer:
    return FakePricer(PRICED)


@pytest.fixture
def recorder(ledger: Ledger, pricer: FakePricer) -> FetchRecorder:
    return FetchRecorder(ledger, pricer)


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "out"


class TestWhatIsLeftToFetch:
    def test_a_finished_call_wants_all_its_links_in_order(
        self, put_rows: Callable[..., None], recorder: FetchRecorder
    ) -> None:
        put_rows(*finished(CLIP_URL, NEXT_URL))

        plan = recorder.plan("toolu_1")

        assert plan.links == (CLIP_URL, NEXT_URL)
        assert plan.wanted == (Wanted(1, CLIP_URL), Wanted(2, NEXT_URL))
        assert plan.entry.tool_use_id == "toolu_1"

    def test_the_call_is_found_by_its_request_id_too(
        self, put_rows: Callable[..., None], recorder: FetchRecorder
    ) -> None:
        put_rows(*finished(CLIP_URL))

        assert recorder.plan("req-1").entry.tool_use_id == "toolu_1"

    def test_a_file_that_is_already_recorded_is_not_wanted_again_and_numbers_stay(
        self,
        put_rows: Callable[..., None],
        recorder: FetchRecorder,
        folder: Path,
    ) -> None:
        put_rows(*finished(CLIP_URL, NEXT_URL))
        recorder.record(recorder.plan("toolu_1"), fetched_file(folder))

        plan = recorder.plan("toolu_1")

        assert plan.links == (CLIP_URL, NEXT_URL)
        assert plan.wanted == (Wanted(2, NEXT_URL),)

    def test_a_file_named_twice_in_the_reply_is_one_link(
        self, put_rows: Callable[..., None], recorder: FetchRecorder
    ) -> None:
        put_rows(
            reserved("toolu_1"),
            event(
                "completed",
                tool_use_id="toolu_1",
                urls=[link(CLIP_URL), link(CLIP_URL + "?again=1", "files[0].url"), link(NEXT_URL)],
            ),
        )

        plan = recorder.plan("toolu_1")

        assert plan.links == (CLIP_URL, NEXT_URL)
        assert [wanted.number for wanted in plan.wanted] == [1, 2]

    def test_a_signed_link_is_kept_as_the_hook_stored_it_but_compared_without_its_query(
        self,
        put_rows: Callable[..., None],
        recorder: FetchRecorder,
        folder: Path,
    ) -> None:
        put_rows(*finished(SIGNED_URL))
        plan = recorder.plan("toolu_1")

        recorder.record(plan, fetched_file(folder))

        assert plan.wanted == (Wanted(1, SIGNED_URL),)
        assert recorder.plan("toolu_1").wanted == ()

    def test_a_call_that_is_half_fetched_can_be_asked_again(
        self, put_rows: Callable[..., None], recorder: FetchRecorder, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, NEXT_URL))
        recorder.record(recorder.plan("toolu_1"), fetched_file(folder))

        assert recorder.plan("toolu_1").entry.state == "fetched"


class TestCallsThatCannotBeFetched:
    @pytest.mark.parametrize(
        "rows",
        [[reserved()], [reserved(), event("pending")], [reserved(), event("orphaned")]],
        ids=["reserved", "pending", "orphaned"],
    )
    def test_a_call_in_flight_is_not_finished_yet(
        self, put_rows: Callable[..., None], recorder: FetchRecorder, rows: list[Event]
    ) -> None:
        put_rows(*rows)

        with pytest.raises(StillRunningError, match=r"toolu_1 is \w+: it has no result yet"):
            recorder.plan("toolu_1")

    @pytest.mark.parametrize(
        ("rows", "state"),
        [
            (refused_call("toolu_1", 100.0), "refused"),
            (failed_call("toolu_1", 100.0), "failed"),
            ([reserved(), event("cancelled")], "cancelled"),
            ([reserved(), event("released")], "released"),
        ],
    )
    def test_a_call_that_ended_without_a_result_made_no_file(
        self, put_rows: Callable[..., None], recorder: FetchRecorder, rows: list[Event], state: str
    ) -> None:
        put_rows(*rows)

        with pytest.raises(NotFetchableError, match=f"ended as {state} and made no file") as caught:
            recorder.plan("toolu_1")

        assert not isinstance(caught.value, StillRunningError)

    def test_a_preview_link_stored_before_previews_were_skipped_is_not_wanted(
        self, put_rows: Callable[..., None], recorder: FetchRecorder
    ) -> None:
        put_rows(reserved("toolu_1"), event("completed", tool_use_id="toolu_1", urls=PREVIEWED))

        plan = recorder.plan("toolu_1")

        assert (plan.links, plan.wanted) == ((CLIP_URL,), (Wanted(1, CLIP_URL),))

    def test_a_call_stalled_on_a_stored_preview_is_verified_by_its_file_with_no_new_call(
        self, ledger: Ledger, put_rows: Callable[..., None], recorder: FetchRecorder, folder: Path
    ) -> None:
        put_rows(reserved("toolu_1"), event("completed", tool_use_id="toolu_1", urls=PREVIEWED))
        recorder.record(recorder.plan("toolu_1"), fetched_file(folder))

        plan = recorder.plan("toolu_1")

        assert plan.wanted == ()
        assert recorder.finish(plan) == PRICED
        assert entry_of(ledger).state == "verified"

    def test_a_verified_call_names_its_files(
        self, put_rows: Callable[..., None], recorder: FetchRecorder, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL))
        recorder.record(recorder.plan("toolu_1"), fetched_file(folder))
        recorder.finish(recorder.plan("toolu_1"))

        with pytest.raises(
            NotFetchableError,
            match=f"toolu_1 is already verified: {re.escape(str(folder / 'call.mp4'))}$",
        ):
            recorder.plan("toolu_1")

    def test_a_verified_call_with_several_files_names_them_all(
        self, put_rows: Callable[..., None], recorder: FetchRecorder, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, NEXT_URL))
        plan = recorder.plan("toolu_1")
        recorder.record(plan, fetched_file(folder))
        recorder.record(plan, fetched_file(folder, NEXT_URL, "call-2.mp4", OTHER_SHA))
        recorder.finish(plan)

        first, second = re.escape(str(folder / "call.mp4")), re.escape(str(folder / "call-2.mp4"))
        with pytest.raises(NotFetchableError, match=f"already verified: {first}, {second}$"):
            recorder.plan("toolu_1")

    def test_a_finished_call_without_links_has_nothing_to_fetch(
        self, put_rows: Callable[..., None], recorder: FetchRecorder
    ) -> None:
        put_rows(reserved(), event("completed"))

        with pytest.raises(NotFetchableError, match="finished, but its reply holds no file links"):
            recorder.plan("toolu_1")

    def test_an_unknown_id_is_named(self, recorder: FetchRecorder) -> None:
        with pytest.raises(NotFetchableError, match="no call with the id 'toolu_9'"):
            recorder.plan("toolu_9")

    @pytest.mark.parametrize("call", ["", "  ", None, 5])
    def test_the_id_must_be_a_text(self, recorder: FetchRecorder, call: object) -> None:
        with pytest.raises(ValueError, match="call must be a non-empty text"):
            recorder.plan(call)  # type: ignore[arg-type]


class TestWritingDownAFile:
    def test_a_file_that_passed_becomes_a_row_with_the_contract_fields(
        self, ledger: Ledger, put_rows: Callable[..., None], recorder: FetchRecorder, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL))

        recorder.record(recorder.plan("toolu_1"), fetched_file(folder))

        (file,) = entry_of(ledger).files
        assert file == {
            "path": str(folder / "call.mp4"),
            "name": "call.mp4",
            "bytes": 1234,
            "sha256": SHA,
            "url": CLIP_URL,
            "probe": CLIP_PROBE.as_record(),
        }
        assert entry_of(ledger).state == "fetched"
        assert kinds(ledger)[-1] == "fetched"

    def test_each_file_adds_to_the_files_already_recorded(
        self, ledger: Ledger, put_rows: Callable[..., None], recorder: FetchRecorder, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, NEXT_URL))
        plan = recorder.plan("toolu_1")

        recorder.record(plan, fetched_file(folder))
        recorder.record(plan, fetched_file(folder, NEXT_URL, "call-2.mp4", OTHER_SHA))

        assert [file["name"] for file in entry_of(ledger).files] == ["call.mp4", "call-2.mp4"]
        assert [file["sha256"] for file in entry_of(ledger).files] == [SHA, OTHER_SHA]

    def test_the_same_link_is_not_written_down_twice(
        self,
        ledger: Ledger,
        put_rows: Callable[..., None],
        recorder: FetchRecorder,
        folder: Path,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        put_rows(*finished(CLIP_URL))
        plan = recorder.plan("toolu_1")
        recorder.record(plan, fetched_file(folder))
        caplog.set_level(logging.WARNING)

        recorder.record(plan, fetched_file(folder, name="again.mp4"))

        assert [file["name"] for file in entry_of(ledger).files] == ["call.mp4"]
        assert kinds(ledger).count("fetched") == 1
        assert "already has a file for" in caplog.text

    def test_a_file_set_aside_is_a_note_and_leaves_the_call_as_it_was(
        self, ledger: Ledger, put_rows: Callable[..., None], recorder: FetchRecorder, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL))
        rejected = Rejected(
            CLIP_URL,
            folder / "call.mp4.rejected",
            99,
            SHA,
            "video/mp4",
            ("length is 1.00 s, the plan expects 8 s", "width is 128, the plan expects 1280"),
            CLIP_PROBE,
        )

        recorder.record(recorder.plan("toolu_1"), rejected)

        (note,) = [row for row in rows_of(ledger.path) if row.kind == "note"]
        assert note.fields == {
            "topic": "fetch_rejected",
            "entry": "toolu_1",
            "text": (
                f"{CLIP_URL} was set aside as {folder / 'call.mp4.rejected'} (99 bytes, "
                f"sha256 {SHA}): length is 1.00 s, the plan expects 8 s; "
                "width is 128, the plan expects 1280"
            ),
        }
        assert entry_of(ledger).state == "completed"
        assert entry_of(ledger).files == ()

    def test_a_failure_is_a_note_with_its_reason(
        self, ledger: Ledger, put_rows: Callable[..., None], recorder: FetchRecorder
    ) -> None:
        put_rows(*finished(CLIP_URL))
        failure = Failed(CLIP_URL, "the link has probably expired", refused=False)

        recorder.record(recorder.plan("toolu_1"), failure)

        (note,) = [row for row in rows_of(ledger.path) if row.kind == "note"]
        assert note.fields == {
            "topic": "fetch_failed",
            "entry": "toolu_1",
            "text": f"{CLIP_URL}: the link has probably expired",
        }
        assert entry_of(ledger).state == "completed"

    def test_a_failure_that_left_a_part_says_where_it_is(
        self, ledger: Ledger, put_rows: Callable[..., None], recorder: FetchRecorder, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL))
        part = folder / "call.mp4.part"
        failure = Failed(CLIP_URL, "it could not be named", refused=True, kept=part)

        recorder.record(recorder.plan("toolu_1"), failure)

        (note,) = [row for row in rows_of(ledger.path) if row.kind == "note"]
        assert note.text("text") == f"{CLIP_URL}: it could not be named; the file stays as {part}"

    def test_no_secret_of_a_signed_link_reaches_the_ledger(
        self, ledger: Ledger, put_rows: Callable[..., None], recorder: FetchRecorder, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL))
        plan = recorder.plan("toolu_1")

        recorder.record(plan, fetched_file(folder, url=CLIP_URL))
        recorder.record(plan, Failed(CLIP_URL, "gone", refused=False))

        assert SECRET not in ledger.path.read_text(encoding="utf-8")

    def test_a_plan_of_another_ledger_is_refused(
        self,
        put_rows: Callable[..., None],
        recorder: FetchRecorder,
        pricer: FakePricer,
        clock: FakeClock,
        tmp_path: Path,
        folder: Path,
    ) -> None:
        put_rows(*finished(CLIP_URL))
        plan = recorder.plan("toolu_1")
        elsewhere = FetchRecorder(Ledger(tmp_path / "elsewhere", clock=clock), pricer)

        with pytest.raises(NotFetchableError, match="'toolu_1' is no longer in the ledger"):
            elsewhere.record(plan, fetched_file(folder))
        with pytest.raises(NotFetchableError, match="'toolu_1' is no longer in the ledger"):
            elsewhere.finish(plan)

    @pytest.mark.parametrize("plan", [None, "toolu_1", {}])
    def test_recording_needs_a_plan(
        self, recorder: FetchRecorder, folder: Path, plan: object
    ) -> None:
        with pytest.raises(ValueError, match="plan must be a Plan"):
            recorder.record(plan, fetched_file(folder))  # type: ignore[arg-type]

    @pytest.mark.parametrize("outcome", [None, "fetched", CLIP_PROBE])
    def test_recording_needs_an_outcome(
        self, put_rows: Callable[..., None], recorder: FetchRecorder, outcome: object
    ) -> None:
        put_rows(*finished(CLIP_URL))

        with pytest.raises(ValueError, match="outcome must be Fetched, Rejected or Failed"):
            recorder.record(recorder.plan("toolu_1"), outcome)  # type: ignore[arg-type]


class TestSettlingTheCall:
    def test_a_call_with_all_its_files_is_verified_and_charged_by_the_estimate(
        self,
        ledger: Ledger,
        put_rows: Callable[..., None],
        recorder: FetchRecorder,
        pricer: FakePricer,
        folder: Path,
    ) -> None:
        put_rows(*finished(CLIP_URL))
        plan = recorder.plan("toolu_1")
        recorder.record(plan, fetched_file(folder))

        settlement = recorder.finish(plan)

        assert settlement == PRICED
        found = entry_of(ledger)
        assert found.state == "verified"
        assert found.verified_usd == 0.75
        assert pricer.calls == [(ENDPOINT, (replace(CLIP_PROBE, format_name=""),), 1.5)]
        assert kinds(ledger)[-2:] == ["verified", "note"]
        note = rows_of(ledger.path)[-1]
        assert note.fields == {
            "topic": "estimated_actual",
            "entry": "toolu_1",
            "text": PRICED.explanation,
        }

    def test_all_the_files_of_the_call_are_priced_together_in_the_order_recorded(
        self,
        put_rows: Callable[..., None],
        recorder: FetchRecorder,
        pricer: FakePricer,
        folder: Path,
    ) -> None:
        put_rows(*finished(CLIP_URL, NEXT_URL))
        plan = recorder.plan("toolu_1")
        recorder.record(plan, fetched_file(folder))
        recorder.record(plan, fetched_file(folder, NEXT_URL, "call-2.mp4", OTHER_SHA))

        recorder.finish(plan)

        (_, probes, _) = pricer.calls[0]
        assert len(probes) == 2

    def test_a_call_that_cannot_be_priced_is_verified_and_stays_at_its_worst_case(
        self, ledger: Ledger, put_rows: Callable[..., None], folder: Path
    ) -> None:
        recorder = FetchRecorder(ledger, FakePricer(UNPRICED))
        put_rows(*finished(CLIP_URL))
        plan = recorder.plan("toolu_1")
        recorder.record(plan, fetched_file(folder))

        assert recorder.finish(plan) == UNPRICED

        found = entry_of(ledger)
        assert found.state == "verified"
        assert found.verified_usd is None
        assert rows_of(ledger.path)[-2].fields == {"tool_use_id": "toolu_1"}
        assert rows_of(ledger.path)[-1].text("text") == UNPRICED.explanation

    def test_a_call_with_a_link_still_missing_is_not_verified(
        self,
        ledger: Ledger,
        put_rows: Callable[..., None],
        recorder: FetchRecorder,
        pricer: FakePricer,
        folder: Path,
    ) -> None:
        put_rows(*finished(CLIP_URL, NEXT_URL))
        plan = recorder.plan("toolu_1")
        recorder.record(plan, fetched_file(folder))
        before = ledger.path.read_bytes()

        assert recorder.finish(plan) is None

        assert ledger.path.read_bytes() == before
        assert entry_of(ledger).state == "fetched"
        assert pricer.calls == []

    def test_a_call_that_is_already_verified_is_left_alone(
        self,
        ledger: Ledger,
        put_rows: Callable[..., None],
        recorder: FetchRecorder,
        pricer: FakePricer,
        folder: Path,
    ) -> None:
        put_rows(*finished(CLIP_URL))
        plan = recorder.plan("toolu_1")
        recorder.record(plan, fetched_file(folder))
        recorder.finish(plan)
        before = ledger.path.read_bytes()

        assert recorder.finish(plan) is None

        assert ledger.path.read_bytes() == before
        assert len(pricer.calls) == 1

    def test_a_recorded_file_without_a_probe_keeps_the_worst_case_and_does_not_ask_the_pricer(
        self,
        ledger: Ledger,
        put_rows: Callable[..., None],
        recorder: FetchRecorder,
        pricer: FakePricer,
    ) -> None:
        bare = {"path": "/x/call.mp4", "bytes": 1, "sha256": SHA, "url": CLIP_URL}
        put_rows(*finished(CLIP_URL), event("fetched", tool_use_id="toolu_1", files=[bare]))

        settlement = recorder.finish(recorder.plan("toolu_1"))

        assert settlement == Settlement(
            None,
            "the worst case stays: a recorded probe is unreadable "
            "(probe must be an object, got None)",
        )
        assert pricer.calls == []
        assert entry_of(ledger).state == "verified"

    def test_finishing_needs_a_plan(self, recorder: FetchRecorder) -> None:
        with pytest.raises(ValueError, match="plan must be a Plan"):
            recorder.finish(None)  # type: ignore[arg-type]


class TestWithTheRealSettler:
    def test_the_estimate_of_the_settler_becomes_the_charge_of_the_call(
        self, ledger: Ledger, put_rows: Callable[..., None], folder: Path
    ) -> None:
        settler = Settler(toy_models(), today=lambda: date(2026, 10, 24))
        recorder = FetchRecorder(ledger, settler)
        put_rows(
            reserved("toolu_1", endpoint=VIDEO),
            event("completed", tool_use_id="toolu_1", urls=[link(CLIP_URL)]),
        )
        plan = recorder.plan("toolu_1")
        recorder.record(plan, fetched_file(folder))

        settlement = recorder.finish(plan)

        assert settlement == settler.settle(VIDEO, [replace(CLIP_PROBE, format_name="")], 1.5)
        assert settlement is not None
        assert settlement.usd is not None
        assert settlement.usd > 0
        assert charge_of(entry_of(ledger)) == settlement.usd


class TestASpeechCallWithTheRealSettler:
    def test_it_is_charged_by_its_count_and_a_dashboard_figure_still_wins(
        self, ledger: Ledger, put_rows: Callable[..., None], folder: Path
    ) -> None:
        recorder = FetchRecorder(ledger, Settler(toy_models(), today=lambda: date(2026, 10, 24)))
        put_rows(
            reserved("toolu_1", endpoint=SPEECH, usd_reserved=0.105),
            event("completed", tool_use_id="toolu_1", urls=[link(CLIP_URL)]),
        )
        plan = recorder.plan("toolu_1")
        recorder.record(plan, fetched_file(folder))

        settlement = recorder.finish(plan)

        assert settlement is not None
        assert settlement.usd == 0.1
        assert charge_of(entry_of(ledger)) == 0.1
        [note] = [row for row in rows_of(ledger.path) if row.kind == "note"]
        assert note.fields["topic"] == "estimated_actual"
        assert "not read off the dashboard" in str(note.fields["text"])
        with ledger.locked() as session:
            settle_call(session, Dashboard(call="toolu_1", usd=0.2, reason="dashboard"))
        assert charge_of(entry_of(ledger)) == 0.2


class TestTheLog:
    def test_what_is_written_down_is_logged_without_the_query(
        self,
        put_rows: Callable[..., None],
        recorder: FetchRecorder,
        folder: Path,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        caplog.set_level(logging.INFO, logger="falkit.fetch_record")
        put_rows(*finished(SIGNED_URL))
        plan = recorder.plan("toolu_1")

        recorder.record(plan, fetched_file(folder))
        recorder.record(plan, Failed(CLIP_URL, "gone", refused=False))
        recorder.finish(plan)

        assert [record.getMessage() for record in caplog.records] == [
            "toolu_1: 1 of 1 link(s) have no file yet",
            f"toolu_1: {CLIP_URL} written down as call.mp4",
            "toolu_1: fetch_failed noted",
            f"toolu_1 verified; {PRICED.explanation}",
        ]
        assert SECRET not in caplog.text

    def test_a_plan_says_how_many_of_the_links_still_have_no_file(
        self,
        put_rows: Callable[..., None],
        recorder: FetchRecorder,
        folder: Path,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        put_rows(*finished(CLIP_URL, NEXT_URL))
        recorder.record(recorder.plan("toolu_1"), fetched_file(folder))
        caplog.set_level(logging.INFO, logger="falkit.fetch_record")

        recorder.plan("toolu_1")

        assert [record.getMessage() for record in caplog.records] == [
            "toolu_1: 1 of 2 link(s) have no file yet"
        ]
