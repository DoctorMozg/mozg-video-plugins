"""The export of a verdict: it rides on the file it was given for; the schema keeps its rules."""

from __future__ import annotations

import copy

import pytest
from fal_contract_docs import schema_errors
from fal_ledger_cli_docs import objects_at
from fal_ledger_docs import OTHER_SHA, event, reserved
from fal_ledger_export_docs import (
    HASH,
    PLAN,
    START,
    after_reserving,
    contract_errors,
    entry_after,
    entry_in,
    export_of,
    fetched,
    file_record,
    reviewed,
)
from falkit.ledger_events import Event

OTHER_HASH = "d" * 64
SIX_FINGERS = "the left hand has six fingers"
SECOND_FILE = file_record(sha256=OTHER_HASH, path="/srv/out/b.png", name="b.png")


class TestTheVerdictInTheExport:
    def test_a_redo_is_exported_with_its_reason_inside_the_file_it_judged(self) -> None:
        entry = entry_after(fetched(file_record()), reviewed(HASH, "redo", reason=SIX_FINGERS))

        [file] = objects_at(entry, "files")

        assert file["review"] == {"verdict": "redo", "reason": SIX_FINGERS}

    def test_a_pass_is_exported_as_the_verdict_alone(self) -> None:
        entry = entry_after(fetched(file_record()), reviewed(HASH))

        [file] = objects_at(entry, "files")

        assert file["review"] == {"verdict": "pass"}

    def test_a_remark_on_a_pass_is_exported_beside_it(self) -> None:
        entry = entry_after(fetched(file_record()), reviewed(HASH, reason="hands out of frame"))

        [file] = objects_at(entry, "files")

        assert file["review"] == {"verdict": "pass", "reason": "hands out of frame"}

    def test_a_file_nobody_judged_is_exported_without_the_field(self) -> None:
        [file] = objects_at(entry_after(fetched(file_record())), "files")

        assert "review" not in file

    def test_the_rest_of_the_file_is_as_it_was_without_the_verdict(self) -> None:
        [plain] = objects_at(entry_after(fetched(file_record())), "files")

        [judged] = objects_at(entry_after(fetched(file_record()), reviewed(HASH)), "files")

        assert {key: value for key, value in judged.items() if key != "review"} == plain

    def test_each_file_of_a_call_carries_its_own_verdict(self) -> None:
        entry = entry_after(
            fetched(file_record(), SECOND_FILE),
            reviewed(HASH, "pass"),
            reviewed(OTHER_HASH, "redo", 4, reason="a wheel floats"),
        )

        first, second = objects_at(entry, "files")

        assert first["review"] == {"verdict": "pass"}
        assert second["review"] == {"verdict": "redo", "reason": "a wheel floats"}

    def test_a_file_beside_a_judged_one_stays_without_the_field(self) -> None:
        entry = entry_after(
            fetched(file_record(), SECOND_FILE), reviewed(OTHER_HASH, "redo", reason=SIX_FINGERS)
        )

        first, second = objects_at(entry, "files")

        assert "review" not in first
        assert second["review"] == {"verdict": "redo", "reason": SIX_FINGERS}

    def test_only_the_latest_verdict_of_a_file_is_exported(self) -> None:
        entry = entry_after(
            fetched(file_record()),
            reviewed(HASH, "redo", 3, reason=SIX_FINGERS),
            reviewed(HASH, "pass", 4),
        )

        [file] = objects_at(entry, "files")

        assert file["review"] == {"verdict": "pass"}

    def test_the_verdict_stays_when_the_files_are_listed_again(self) -> None:
        entry = entry_after(
            fetched(file_record()),
            reviewed(HASH, "redo", 3, reason=SIX_FINGERS),
            fetched(file_record(), after=5),
        )

        [file] = objects_at(entry, "files")

        assert file["review"] == {"verdict": "redo", "reason": SIX_FINGERS}

    def test_a_reason_that_is_not_ascii_reaches_the_document_as_written(self) -> None:
        entry = entry_after(fetched(file_record()), reviewed(HASH, "redo", reason="дым и ключ"))

        [file] = objects_at(entry, "files")

        assert file["review"] == {"verdict": "redo", "reason": "дым и ключ"}


class TestWhoseVerdictItIs:
    def test_a_call_that_made_the_same_bytes_does_not_borrow_the_verdict(self) -> None:
        retake = [
            reserved("c2", START + 5, input_sha256=OTHER_SHA),
            event("fetched", START + 6, tool_use_id="c2", files=[file_record()]),
        ]
        first = after_reserving(fetched(file_record()), reviewed(HASH, "redo", reason=SIX_FINGERS))

        export = export_of(PLAN, *first, *retake)

        [judged] = objects_at(entry_in(export, "c1"), "files")
        [retaken] = objects_at(entry_in(export, "c2"), "files")
        assert judged["review"] == {"verdict": "redo", "reason": SIX_FINGERS}
        assert "review" not in retaken

    def test_a_file_the_export_cannot_use_takes_no_verdict_into_the_document(self) -> None:
        unusable = file_record(bytes=-1)

        entry = entry_after(fetched(unusable), reviewed(HASH))

        assert "files" not in entry


class TestTheDocumentWithVerdicts:
    @pytest.mark.parametrize(
        "judged",
        [
            [],
            [reviewed(HASH)],
            [reviewed(HASH, reason="hands out of frame")],
            [reviewed(HASH, "redo", reason=SIX_FINGERS)],
        ],
        ids=["none", "pass", "pass with a remark", "redo"],
    )
    def test_the_document_fits_the_schema_with_each_kind_of_verdict(
        self, judged: list[Event]
    ) -> None:
        rows = after_reserving(fetched(file_record()), *judged)

        assert contract_errors(export_of(PLAN, *rows)) == []

    def test_a_new_verdict_gives_the_ledger_a_new_id(self) -> None:
        plain = export_of(PLAN, *after_reserving(fetched(file_record())))
        judged = export_of(PLAN, *after_reserving(fetched(file_record()), reviewed(HASH)))

        assert plain.document["ledger_id"] != judged.document["ledger_id"]

    def test_the_same_verdict_gives_the_same_id(self) -> None:
        rows = [fetched(file_record()), reviewed(HASH, "redo", reason=SIX_FINGERS)]

        first = export_of(PLAN, *after_reserving(*rows))
        second = export_of(PLAN, *after_reserving(*rows))

        assert first.document["ledger_id"] == second.document["ledger_id"]


def document_with(review: object) -> dict[str, object]:
    """A good export whose one file carries this `review`, whatever it is."""
    document = copy.deepcopy(export_of(PLAN, *after_reserving(fetched(file_record()))).document)
    [entry] = objects_at(document, "entries")
    [file] = objects_at(entry, "files")
    file["review"] = review
    return document


class TestTheSchemaOfAVerdict:
    @pytest.mark.parametrize(
        "review",
        [
            {"verdict": "pass"},
            {"verdict": "pass", "reason": "hands out of frame"},
            {"verdict": "redo", "reason": SIX_FINGERS},
            {"verdict": "redo", "reason": "x"},
            {"verdict": "redo", "reason": "дым и ключ"},
        ],
        ids=["pass", "pass with a remark", "redo", "one-letter reason", "unicode reason"],
    )
    def test_a_verdict_the_ledger_can_write_fits(self, review: object) -> None:
        assert schema_errors("generation-ledger", document_with(review)) == []

    @pytest.mark.parametrize(
        "review",
        [
            {"verdict": "redo"},
            {"verdict": "maybe", "reason": "x"},
            {"verdict": "PASS"},
            {"reason": "x"},
            {},
            {"verdict": "pass", "reason": ""},
            {"verdict": "redo", "reason": ""},
            {"verdict": "redo", "reason": 5},
            {"verdict": "pass", "mood": "dark"},
            "pass",
            None,
            ["pass"],
        ],
        ids=[
            "redo without a reason",
            "a word that is no verdict",
            "the wrong case",
            "no verdict",
            "empty object",
            "empty remark",
            "empty reason",
            "reason that is no text",
            "extra field",
            "text instead of an object",
            "null",
            "list",
        ],
    )
    def test_a_verdict_the_ledger_cannot_write_is_caught_at_the_review(
        self, review: object
    ) -> None:
        errors = schema_errors("generation-ledger", document_with(review))

        assert errors
        assert all(error.startswith("entries/0/files/0/review") for error in errors)
