"""The export of a refusal: the flagged input and the labels travel with the kind, nothing else."""

from __future__ import annotations

from fal_ledger_docs import OTHER_SHA, event, reserved
from fal_ledger_export_docs import (
    PLAN,
    START,
    after_reserving,
    contract_errors,
    entry_after,
    entry_in,
    export_of,
    failure,
    row,
)
from falkit.flagged import MAX_PARTS
from falkit.ledger_export import ORPHAN_ERROR_KIND, SESSION_END_ERROR_KIND

LOC = ["body", "image_urls", 1]
FIELDS = {"loc": LOC, "categories": ["violence", "model_moderated"]}


class TestTheFlaggedInputInTheExport:
    def test_a_refusal_exports_the_place_and_the_labels_beside_its_kind(self) -> None:
        refusal = failure("refused", 1, "result", "content_policy", **FIELDS)

        entry = entry_after(refusal)

        assert entry["error"] == {"kind": "content_policy", **FIELDS}

    def test_a_refusal_with_a_place_alone_exports_only_the_place(self) -> None:
        entry = entry_after(failure("refused", 1, "result", "content_policy", loc=LOC))

        assert entry["error"] == {"kind": "content_policy", "loc": LOC}

    def test_a_refusal_with_labels_alone_exports_only_the_labels(self) -> None:
        refusal = failure("refused", 1, "result", "content_policy", categories=["hate"])

        assert entry_after(refusal)["error"] == {"kind": "content_policy", "categories": ["hate"]}

    def test_a_refusal_without_either_is_exported_as_it_always_was(self) -> None:
        refusal = failure("refused", 1, "result", "content_policy", message_redacted="refused")

        entry = entry_after(refusal)

        assert entry["error"] == {"kind": "content_policy", "message_redacted": "refused"}

    def test_the_message_and_the_fields_are_exported_together(self) -> None:
        refusal = failure(
            "refused", 1, "result", "content_policy", message_redacted="at body.prompt", **FIELDS
        )

        assert entry_after(refusal)["error"] == {
            "kind": "content_policy",
            "message_redacted": "at body.prompt",
            **FIELDS,
        }

    def test_a_failure_row_that_holds_them_passes_them_on_as_it_holds_them(self) -> None:
        entry = entry_after(failure("failed", 1, "result", "server", **FIELDS))

        assert entry["error"] == {"kind": "server", **FIELDS}

    def test_names_that_are_not_ascii_reach_the_document_as_they_are(self) -> None:
        refusal = failure(
            "refused", 1, "result", "content_policy", loc=["тело", 0], categories=["насилие"]
        )

        assert entry_after(refusal)["error"] == {
            "kind": "content_policy",
            "loc": ["тело", 0],
            "categories": ["насилие"],
        }

    def test_a_place_longer_than_the_replay_keeps_is_exported_cut(self) -> None:
        names = [f"n{number}" for number in range(MAX_PARTS + 4)]

        entry = entry_after(failure("refused", 1, "result", "content_policy", loc=names))

        assert entry["error"] == {"kind": "content_policy", "loc": names[:MAX_PARTS]}

    def test_the_document_fits_the_schema_with_and_without_them(self) -> None:
        with_fields = failure("refused", 1, "result", "content_policy", **FIELDS)
        without = failure("refused", 1, "result", "content_policy")

        assert contract_errors(export_of(PLAN, *after_reserving(with_fields))) == []
        assert contract_errors(export_of(PLAN, *after_reserving(without))) == []


class TestWhereTheyAreNotExported:
    def test_a_refusal_that_a_later_result_overtook_leaves_no_error_at_all(self) -> None:
        entry = entry_after(
            failure("refused", 1, "result", "content_policy", **FIELDS), row("completed", 2)
        )

        assert entry["state"] == "completed"
        assert "error" not in entry

    def test_an_orphan_exports_the_silence_it_met_and_nothing_more(self) -> None:
        entry = entry_after(row("orphaned", 1, reason="no reply was recorded"))

        assert entry["error"] == {
            "kind": ORPHAN_ERROR_KIND,
            "message_redacted": "no reply was recorded",
        }

    def test_a_hold_freed_at_the_end_of_a_session_exports_its_guess_and_nothing_more(self) -> None:
        freed = row("released", 1, reason="released at session end", at_session_end=True)

        assert entry_after(freed)["error"] == {
            "kind": SESSION_END_ERROR_KIND,
            "message_redacted": "released at session end",
        }

    def test_a_hold_freed_after_a_refusal_exports_the_release_and_not_the_refusal(self) -> None:
        refusal = failure("refused", 1, "result", "content_policy", **FIELDS)
        freed = row("released", 2, reason="released at session end", at_session_end=True)

        assert entry_after(refusal, freed)["error"] == {
            "kind": SESSION_END_ERROR_KIND,
            "message_redacted": "released at session end",
        }

    def test_a_second_call_does_not_borrow_the_fields_of_the_first(self) -> None:
        first = after_reserving(failure("refused", 1, "result", "content_policy", **FIELDS))
        second_error = {"kind": "content_policy"}
        second = [
            reserved("c2", START + 5, input_sha256=OTHER_SHA),
            event("refused", START + 6, tool_use_id="c2", phase="result", error=second_error),
        ]

        export = export_of(PLAN, *first, *second)

        assert entry_in(export, "c1")["error"] == {"kind": "content_policy", **FIELDS}
        assert entry_in(export, "c2")["error"] == second_error
