"""How the rows of one call are folded into one entry: money, times, links, files and failures."""

from __future__ import annotations

import pytest
from fal_ledger_docs import ENDPOINT, OTHER_SHA, make_entry, reserved
from fal_ledger_export_docs import (
    HASH,
    PLAN,
    PROBE,
    SIGNED_QUERY,
    START,
    contract_errors,
    entry_after,
    entry_in,
    export_of,
    failure,
    file_record,
    row,
    with_files,
)
from fal_plan_docs import CALL_STATES, PIER, Call
from falkit.ledger_events import Event
from falkit.ledger_export import (
    ORPHAN_ERROR_KIND,
    SESSION_END_ERROR_KIND,
    charged_usd,
    entry_document,
)

QUEUE = "https://queue.fal.run/fal-ai/test/video/requests/req-1"


# Every state a call can be in, with what the call of 2.0 reserved and 1.5 measured is charged.
CHARGED_BY_STATE = [
    ("reserved", 0.0),
    ("pending", 0.0),
    ("completed", 2.0),
    ("fetched", 2.0),
    ("verified", 1.5),
    ("cancelled", 2.0),
    ("orphaned", 2.0),
    ("released", 0.0),
    ("failed", 0.0),
    ("refused", 2.0),
]


class TestWhatIsCharged:
    @pytest.mark.parametrize(("state", "charged"), CHARGED_BY_STATE)
    def test_each_state_is_charged_as_the_ledger_counts_it(
        self, state: str, charged: float
    ) -> None:
        call = Call("c1", ENDPOINT, PIER, state, reserved_usd=2.0, charged_usd=1.5)

        entry = entry_in(export_of(PLAN, *call.rows()), "c1")

        assert (entry["usd_reserved"], entry["usd_charged"]) == (2.0, charged)

    def test_the_table_leaves_no_state_out(self) -> None:
        assert [state for state, _ in CHARGED_BY_STATE] == list(CALL_STATES)

    @pytest.mark.parametrize(
        ("rows", "charged"),
        [
            ([failure("failed", 1, "result", "server")], 2.0),
            ([failure("failed", 1, "call", "timeout")], 2.0),
            ([failure("failed", 1, "call", "server")], 0.0),
            ([failure("failed", 1, "call", "validation")], 0.0),
            ([failure("refused", 1, "call", "content_policy")], 0.0),
            ([failure("refused", 1, "result", "content_policy")], 2.0),
        ],
        ids=[
            "failed after the job began",
            "timeout on the call: it may have been queued",
            "server error on the call",
            "validation error on the call",
            "refused on the call",
            "refused on the result: the job ran",
        ],
    )
    def test_a_failure_is_free_only_when_it_stopped_the_call_before_any_work(
        self, rows: list[Event], charged: float
    ) -> None:
        assert entry_after(*rows)["usd_charged"] == charged

    @pytest.mark.parametrize(
        ("error_kind", "charged"),
        [("validation", 0.0), ("server", 2.0), ("timeout", 2.0), ("auth", 2.0)],
    )
    def test_a_synchronous_run_has_done_its_work_before_it_answers_so_only_a_bad_request_is_free(
        self, error_kind: str, charged: float
    ) -> None:
        entry = entry_after(failure("failed", 1, "call", error_kind), tool="run_model")

        assert entry["usd_charged"] == charged

    @pytest.mark.parametrize(
        ("rows", "figure"),
        [
            ([row("pending", 1)], 0.5),
            ([row("orphaned", 1, reason="no reply")], 1.2),
            ([row("completed", 1)], 0.0),
            ([row("verified", 1, usd_charged=1.5)], 3.0),
            ([row("released", 1, reason="not on the dashboard")], 1.0),
        ],
    )
    def test_a_figure_a_person_settled_wins_over_everything_else(
        self, rows: list[Event], figure: float
    ) -> None:
        entry = entry_after(*rows, row("settled", 9, usd=figure))

        assert entry["usd_charged"] == figure

    def test_the_figures_carry_no_float_noise(self) -> None:
        entry = entry_after(row("settled", 1, usd=0.1 + 0.2), reserve=0.1 + 0.7)

        assert (entry["usd_reserved"], entry["usd_charged"]) == (0.8, 0.3)

    def test_the_figure_is_the_one_the_guard_counts_for_a_call_that_is_not_waiting(self) -> None:
        held = make_entry(state="cancelled", usd_reserved=2.0)

        assert charged_usd(held) == 2.0

    def test_a_waiting_job_is_charged_nothing_even_though_the_guard_holds_its_reserve(self) -> None:
        waiting = make_entry(state="pending", usd_reserved=2.0)

        assert charged_usd(waiting) == 0.0


class TestTheTimes:
    def test_a_call_that_began_and_ended_has_both_moments_in_utc(self) -> None:
        entry = entry_after(row("pending", 1), row("completed", 61), row("verified", 62))

        assert entry["started_at"] == "2026-10-24T11:50:00Z"
        assert entry["ended_at"] == "2026-10-24T11:51:01Z"

    @pytest.mark.parametrize(
        "rows",
        [[], [row("pending", 1)], [row("orphaned", 1, reason="no reply")]],
        ids=["reserved", "pending", "orphaned"],
    )
    def test_a_call_still_out_has_no_end(self, rows: list[Event]) -> None:
        assert "ended_at" not in entry_after(*rows)

    def test_the_end_is_the_first_one_the_ledger_saw(self) -> None:
        entry = entry_after(row("completed", 10), row("fetched", 99, files=[]))

        assert entry["ended_at"] == "2026-10-24T11:50:10Z"


class TestTheAddressesOfTheJob:
    def test_the_request_id_and_the_three_queue_addresses_are_kept(self) -> None:
        pending = row(
            "pending",
            1,
            request_id="req-1",
            status_url=f"{QUEUE}/status",
            response_url=QUEUE,
            cancel_url=f"{QUEUE}/cancel",
        )

        entry = entry_after(pending)

        assert entry["request_id"] == "req-1"
        assert entry["status_url"] == f"{QUEUE}/status"
        assert entry["response_url"] == QUEUE
        assert entry["cancel_url"] == f"{QUEUE}/cancel"

    def test_a_call_with_no_job_yet_has_none_of_them(self) -> None:
        entry = entry_after()

        assert not {"request_id", "status_url", "response_url", "cancel_url"} & set(entry)

    def test_a_query_or_a_login_in_an_address_is_not_exported(self) -> None:
        pending = row(
            "pending",
            1,
            request_id="req-1",
            status_url=f"https://user:pw@queue.fal.run:8443/x/requests/req-1/status?{SIGNED_QUERY}",
            response_url=f"{QUEUE}?{SIGNED_QUERY}#top",
            cancel_url=f"{QUEUE}/cancel?{SIGNED_QUERY}",
        )

        entry = entry_after(pending)

        assert entry["status_url"] == "https://queue.fal.run/x/requests/req-1/status"
        assert entry["response_url"] == QUEUE
        assert entry["cancel_url"] == f"{QUEUE}/cancel"
        assert "SECRETSIG" not in str(entry)

    def test_the_output_addresses_of_a_result_that_expires_are_not_part_of_the_entry(self) -> None:
        completed = row("completed", 1, urls=[{"path": "out", "url": "https://v3.fal.media/f.mp4"}])

        assert "f.mp4" not in str(entry_after(completed))

    def test_the_directory_of_the_call_and_its_marker_are_kept(self) -> None:
        first = reserved("c1", START, cwd="/srv/video/harbour", marker="adhoc-1")

        entry = entry_in(export_of(PLAN, first), "c1")

        assert entry["cwd"] == "/srv/video/harbour"
        assert entry["marker"] == "adhoc-1"


class TestTheFiles:
    def call_rows(self, *files: dict[str, object]) -> list[Event]:
        call = Call("c1", ENDPOINT, PIER, "verified", started=START)
        return with_files(call.rows(), files)

    def files_of(self, *files: dict[str, object]) -> list[dict[str, object]]:
        entry = entry_in(export_of(PLAN, *self.call_rows(*files)), "c1")
        found = entry.get("files", [])
        assert isinstance(found, list)
        return found

    def test_a_fetched_file_is_exported_with_its_hash_size_address_and_probe(self) -> None:
        assert self.files_of(file_record()) == [
            {
                "path": "/srv/out/clip.mp4",
                "name": "clip.mp4",
                "bytes": 1234567,
                "sha256": HASH,
                "url": "https://v3.fal.media/files/zebra/clip.mp4",
                "probe": PROBE,
            }
        ]

    def test_files_keep_the_order_they_were_fetched_in(self) -> None:
        found = self.files_of(file_record(path="/a/1.mp4"), file_record(path="/a/2.mp4"))

        assert [file["path"] for file in found] == ["/a/1.mp4", "/a/2.mp4"]

    def test_a_call_that_fetched_nothing_has_no_files_key(self) -> None:
        assert "files" not in entry_in(export_of(PLAN, *self.call_rows()), "c1")

    def test_a_file_needs_only_a_path_a_size_and_a_hash(self) -> None:
        bare = {"path": "/a/1.mp4", "bytes": 0, "sha256": HASH}

        assert self.files_of(bare) == [bare]

    def test_the_query_of_a_file_address_is_not_exported(self) -> None:
        signed = file_record(url=f"https://v3.fal.media/files/zebra/clip.mp4?{SIGNED_QUERY}")

        found = self.files_of(signed)

        assert found[0]["url"] == "https://v3.fal.media/files/zebra/clip.mp4"
        assert "SECRETSIG" not in str(found)

    @pytest.mark.parametrize(
        "broken",
        [
            {"path": None},
            {"path": ""},
            {"path": 7},
            {"bytes": None},
            {"bytes": -1},
            {"bytes": 1.5},
            {"bytes": True},
            {"bytes": "12"},
            {"sha256": None},
            {"sha256": "abc"},
            {"sha256": "C" * 64},
            {"sha256": "c" * 65},
            {"sha256": f" {HASH}"},
            {"sha256": "g" * 64},
            {"sha256": 5},
        ],
        ids=[
            "no path",
            "empty path",
            "path not text",
            "no size",
            "negative size",
            "fractional size",
            "size is a flag",
            "size is text",
            "no hash",
            "short hash",
            "capital hash",
            "long hash",
            "hash with a blank",
            "non-hex hash",
            "hash not text",
        ],
    )
    def test_a_file_the_contract_cannot_hold_is_left_out_and_counted(
        self, broken: dict[str, object]
    ) -> None:
        rows = self.call_rows(file_record(**broken), file_record(path="/a/ok"))

        export = export_of(PLAN, *rows)

        files = entry_in(export, "c1")["files"]
        assert isinstance(files, list)
        assert [file["path"] for file in files] == ["/a/ok"]
        assert export.files_left_out == 1
        assert contract_errors(export) == []

    def test_a_file_missing_a_field_is_not_made_up(self) -> None:
        export = export_of(PLAN, *self.call_rows({"path": "/a/1.mp4", "bytes": 5}))

        assert export.files_left_out == 1
        assert "files" not in entry_in(export, "c1")

    @pytest.mark.parametrize("field", ["name", "url"])
    @pytest.mark.parametrize("value", [None, "", 5])
    def test_a_name_or_an_address_that_cannot_be_used_is_dropped_and_the_file_stays(
        self, field: str, value: object
    ) -> None:
        found = self.files_of(file_record(**{field: value}))

        assert len(found) == 1
        assert field not in found[0]

    @pytest.mark.parametrize(
        "probe",
        [5, "text", [1], {"has_audio": "yes"}, {"width": 0}, {"duration_s": -1}, {"fps": 0}],
        ids=["number", "text", "list", "audio flag", "zero width", "negative length", "zero fps"],
    )
    def test_a_probe_that_cannot_be_read_is_dropped_and_the_file_stays(self, probe: object) -> None:
        found = self.files_of(file_record(probe=probe))

        assert len(found) == 1
        assert "probe" not in found[0]

    def test_a_probe_keeps_only_what_the_contract_names_under_its_names(self) -> None:
        found = self.files_of(file_record(probe={"width": 720, "height": 1280, "extra": 1}))

        assert found[0]["probe"] == {"width": 720, "height": 1280, "has_audio": False}

    def test_the_files_count_across_calls(self) -> None:
        other = Call("c2", ENDPOINT, {"prompt": "b"}, "verified", started=START + 5)
        rows = [
            *self.call_rows(file_record(bytes=-1)),
            *with_files(other.rows(), [file_record(sha256="x")]),
        ]

        assert export_of(PLAN, *rows).files_left_out == 2


class TestTheFailure:
    def test_a_failure_gives_its_kind_and_its_message(self) -> None:
        entry = entry_after(failure("failed", 1, "result", "timeout", message_redacted="HTTP 504"))

        assert entry["error"] == {"kind": "timeout", "message_redacted": "HTTP 504"}

    def test_a_refusal_is_exported_as_an_entry_with_its_kind(self) -> None:
        entry = entry_after(failure("refused", 1, "result", "content_policy"))

        assert entry["state"] == "refused"
        assert entry["error"] == {"kind": "content_policy"}

    def test_a_message_is_masked_again_on_the_way_out(self) -> None:
        secret = "11111111-2222-3333-4444-555555555555:abcdef0123456789abcdef0123456789"
        message = f"HTTP 401 for key {secret} at https://x.example/a?{SIGNED_QUERY}"

        entry = entry_after(failure("failed", 1, "call", "auth", message_redacted=message))

        assert "abcdef0123456789" not in str(entry)
        assert "SECRETSIG" not in str(entry)

    def test_an_orphan_has_the_silence_it_met_as_its_error(self) -> None:
        entry = entry_after(row("orphaned", 1, reason="no reply from the hooks within 180 s"))

        assert entry["error"] == {
            "kind": ORPHAN_ERROR_KIND,
            "message_redacted": "no reply from the hooks within 180 s",
        }

    def test_the_kind_of_an_orphan_is_the_one_the_contract_examples_use(self) -> None:
        assert ORPHAN_ERROR_KIND == "no_reply_recorded"

    def test_a_hold_freed_at_session_end_says_that_its_zero_is_a_guess(self) -> None:
        reason = "released at session end (other): the question put to the person got no answer"

        entry = entry_after(row("released", 1, reason=reason, at_session_end=True))

        assert (entry["state"], entry["usd_reserved"], entry["usd_charged"]) == (
            "released",
            2.0,
            0.0,
        )
        assert entry["error"] == {"kind": SESSION_END_ERROR_KIND, "message_redacted": reason}

    def test_the_kind_of_a_freed_hold_is_one_word_for_the_contract(self) -> None:
        assert SESSION_END_ERROR_KIND == "released_at_session_end"

    def test_a_figure_from_a_person_ends_the_guess_and_the_error_with_it(self) -> None:
        freed = row("released", 1, reason="released at session end", at_session_end=True)

        entry = entry_after(freed, row("settled", 2, usd=1.2))

        assert (entry["state"], entry["usd_charged"]) == ("released", 1.2)
        assert "error" not in entry

    def test_a_result_that_arrives_after_the_release_ends_the_guess_too(self) -> None:
        freed = row("released", 1, reason="released at session end", at_session_end=True)

        entry = entry_after(freed, row("completed", 2))

        assert (entry["state"], entry["usd_charged"]) == ("completed", 2.0)
        assert "error" not in entry

    def test_a_release_by_hand_keeps_its_silence_about_the_error(self) -> None:
        entry = entry_after(row("released", 1, reason="not on the dashboard", at_session_end=False))

        assert "error" not in entry

    @pytest.mark.parametrize(
        "other_input", [{}, {"input_sha256": OTHER_SHA}], ids=["a step of the plan", "ad hoc"]
    )
    def test_a_freed_hold_fits_the_schema_whether_the_plan_took_it_or_not(
        self, other_input: dict[str, object]
    ) -> None:
        freed = row("released", 1, reason="released at session end", at_session_end=True)
        rows = [reserved("c1", START, usd_reserved=2.0, **other_input), freed]

        export = export_of(PLAN, *rows)

        assert contract_errors(export) == []
        assert entry_in(export, "c1")["error"] == {
            "kind": SESSION_END_ERROR_KIND,
            "message_redacted": "released at session end",
        }

    @pytest.mark.parametrize(
        "rows",
        [
            [],
            [row("pending", 1)],
            [row("released", 1, reason="not on the dashboard")],
            [row("cancelled", 1)],
            [row("completed", 1), row("verified", 2)],
        ],
        ids=["reserved", "pending", "released", "cancelled", "verified"],
    )
    def test_a_call_that_did_not_fail_has_no_error(self, rows: list[Event]) -> None:
        assert "error" not in entry_after(*rows)

    @pytest.mark.parametrize("state", ["failed", "refused"])
    def test_a_failed_call_whose_kind_was_never_read_has_no_error_rather_than_a_blank_one(
        self, state: str
    ) -> None:
        document = entry_document(make_entry(state=state), None, [])

        assert "error" not in document

    def test_a_failure_that_a_later_result_overtook_is_not_exported(self) -> None:
        entry = entry_after(
            failure("failed", 1, "result", "timeout", message_redacted="HTTP 504"),
            row("completed", 2),
        )

        assert entry["state"] == "completed"
        assert "error" not in entry


class TestTheContract:
    @pytest.mark.parametrize("state", CALL_STATES)
    def test_a_call_in_every_state_fits_the_schema(self, state: str) -> None:
        call = Call("c1", ENDPOINT, PIER, state, started=START)

        assert contract_errors(export_of(PLAN, *call.rows())) == []

    def test_a_call_with_everything_filled_in_fits_the_schema(self) -> None:
        pending = row(
            "pending",
            1,
            request_id="req-1",
            status_url=f"{QUEUE}/status",
            response_url=QUEUE,
            cancel_url=f"{QUEUE}/cancel",
        )
        rows = [
            reserved("c1", START, cwd="/srv/video", marker="s01-a1"),
            pending,
            row("completed", 2),
            *with_files([row("fetched", 3, files=[])], [file_record()]),
            row("verified", 4, usd_charged=1.2),
        ]

        assert contract_errors(export_of(PLAN, *rows)) == []
