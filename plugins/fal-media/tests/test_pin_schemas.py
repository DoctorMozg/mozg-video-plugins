"""The pin logic: what is fetched, what is written, what the index records, what is reported."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path

import pytest
from fal_schema_docs import (
    BODY_ONE,
    BODY_TWO,
    DAY,
    DOC_ONE,
    DOC_TWO,
    FIRST,
    SECOND,
    FakeTransport,
    compact,
    files_of,
    index_of,
    pinned_document,
    pretty,
    sha256,
    snapshot,
    stamps,
    statuses,
)
from falkit.schemas_http import FetchError
from falkit.schemas_index import (
    INDEX_NAME,
    SchemaDataError,
    canonical_text,
    file_name,
    read_index,
    schema_url,
)
from falkit.schemas_pin import PinOutcome, SchemaPinner, write_new

LATER = date(2026, 12, 1)


class WriteFailing:
    """Stands in for write_new: one file name fails as a full disk would, the others are written."""

    def __init__(self, name: str) -> None:
        self._name = name

    def __call__(self, path: Path, data: bytes) -> None:
        if path.name == self._name:
            raise OSError(28, "No space left on device")
        write_new(path, data)


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "data" / "schemas"


@pytest.fixture
def transport() -> FakeTransport:
    return FakeTransport({FIRST: BODY_ONE, SECOND: BODY_TWO})


def pinner(
    transport: FakeTransport,
    folder: Path,
    day: date = DAY,
    check: Callable[[str, object], None] | None = None,
) -> SchemaPinner:
    return SchemaPinner(transport, folder, today=lambda: day, check=check)


class TestFirstPin:
    def test_a_document_is_written_in_the_form_the_json_hook_keeps(
        self, transport: FakeTransport, folder: Path
    ) -> None:
        pinner(transport, folder).pin([FIRST])

        written = (folder / file_name(FIRST)).read_text()
        assert written == canonical_text(DOC_ONE)
        assert written != BODY_ONE.decode()

    def test_the_outcome_says_new_with_the_size_and_a_digest_prefix(
        self, transport: FakeTransport, folder: Path
    ) -> None:
        [outcome] = pinner(transport, folder).pin([FIRST])

        size = len(canonical_text(DOC_ONE))
        digest = sha256(canonical_text(DOC_ONE).encode())[:12]
        assert outcome == PinOutcome(FIRST, "new", f"{size} bytes, sha256 {digest}")

    def test_the_index_records_what_was_fetched_and_what_was_stored(
        self, transport: FakeTransport, folder: Path
    ) -> None:
        pinner(transport, folder).pin([FIRST])

        stored = canonical_text(DOC_ONE).encode()
        assert index_of(folder) == {
            FIRST: {
                "url": schema_url(FIRST),
                "fetched_on": "2026-10-24",
                "body_bytes": len(BODY_ONE),
                "body_sha256": sha256(BODY_ONE),
                "file_bytes": len(stored),
                "file_sha256": sha256(stored),
            }
        }

    def test_a_body_already_in_the_pinned_form_has_equal_digests(self, folder: Path) -> None:
        body = pretty(DOC_ONE)

        pinner(FakeTransport({FIRST: body}), folder).pin([FIRST])

        entry = index_of(folder)[FIRST]
        assert entry["body_sha256"] == entry["file_sha256"]
        assert entry["body_bytes"] == entry["file_bytes"]

    def test_the_file_digest_is_that_of_the_file_on_disk(
        self, transport: FakeTransport, folder: Path
    ) -> None:
        pinner(transport, folder).pin([FIRST])

        assert index_of(folder)[FIRST]["file_sha256"] == sha256(
            (folder / file_name(FIRST)).read_bytes()
        )

    def test_several_endpoints_are_fetched_in_the_order_given_and_listed_sorted(
        self, transport: FakeTransport, folder: Path
    ) -> None:
        outcomes = pinner(transport, folder).pin([SECOND, FIRST])

        assert statuses(outcomes) == [(SECOND, "new"), (FIRST, "new")]
        assert transport.requested == [schema_url(SECOND), schema_url(FIRST)]
        assert list(index_of(folder)) == [FIRST, SECOND]

    def test_only_the_documents_and_the_index_are_left_in_the_folder(
        self, transport: FakeTransport, folder: Path
    ) -> None:
        pinner(transport, folder).pin([FIRST, SECOND])

        assert files_of(folder) == sorted([file_name(FIRST), file_name(SECOND), INDEX_NAME])

    def test_a_folder_that_does_not_exist_yet_is_made(
        self, transport: FakeTransport, tmp_path: Path
    ) -> None:
        deep = tmp_path / "a" / "b" / "c"

        pinner(transport, deep).pin([FIRST])

        assert (deep / INDEX_NAME).is_file()

    def test_text_beyond_ascii_is_escaped_so_the_hook_keeps_the_file(self, folder: Path) -> None:
        body = json.dumps({"title": "café 😀"}, ensure_ascii=False).encode("utf-8")

        pinner(FakeTransport({FIRST: body}), folder).pin([FIRST])

        assert "\\u00e9" in (folder / file_name(FIRST)).read_text()
        assert (folder / file_name(FIRST)).read_bytes().isascii()

    def test_the_index_is_in_the_pinned_form_itself(
        self, transport: FakeTransport, folder: Path
    ) -> None:
        pinner(transport, folder).pin([FIRST, SECOND])

        text = (folder / INDEX_NAME).read_text()
        assert text == canonical_text(json.loads(text))

    def test_every_address_asked_for_is_the_keyless_page_on_fal_ai(
        self, transport: FakeTransport, folder: Path
    ) -> None:
        pinner(transport, folder).pin([FIRST, SECOND])

        assert transport.requested == [
            "https://fal.ai/api/openapi/queue/openapi.json?endpoint_id=vendor/model",
            "https://fal.ai/api/openapi/queue/openapi.json?endpoint_id=vendor/model/edit",
        ]

    def test_the_day_of_the_index_is_the_day_the_clock_gave(
        self, transport: FakeTransport, folder: Path
    ) -> None:
        pinner(transport, folder, day=date(2027, 1, 31)).pin([FIRST])

        assert index_of(folder)[FIRST]["fetched_on"] == "2027-01-31"

    def test_a_written_index_reads_back(self, transport: FakeTransport, folder: Path) -> None:
        pinner(transport, folder).pin([FIRST, SECOND])

        assert list(read_index(folder / INDEX_NAME)) == [FIRST, SECOND]

    def test_each_decision_is_logged(
        self, transport: FakeTransport, folder: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO):
            pinner(transport, folder).pin([FIRST])

        assert f"{FIRST}: new" in caplog.text


class TestKeptWithoutFetching:
    def test_a_pinned_document_is_not_fetched_again(
        self, transport: FakeTransport, folder: Path
    ) -> None:
        pinner(transport, folder).pin([FIRST, SECOND])
        transport.requested.clear()

        outcomes = pinner(transport, folder, day=LATER).pin([FIRST, SECOND])

        assert statuses(outcomes) == [(FIRST, "kept"), (SECOND, "kept")]
        assert transport.requested == []

    def test_a_kept_document_is_logged(
        self, transport: FakeTransport, folder: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        pinner(transport, folder).pin([FIRST])

        with caplog.at_level(logging.INFO):
            pinner(transport, folder).pin([FIRST])

        assert f"{FIRST} is already pinned; no fetch" in caplog.text

    def test_the_outcome_names_the_day_it_was_pinned(
        self, transport: FakeTransport, folder: Path
    ) -> None:
        pinner(transport, folder).pin([FIRST])

        [outcome] = pinner(transport, folder, day=LATER).pin([FIRST])

        assert outcome.detail == "pinned on 2026-10-24"

    def test_files_and_index_stay_byte_for_byte_the_same(
        self, transport: FakeTransport, folder: Path
    ) -> None:
        pinner(transport, folder).pin([FIRST, SECOND])
        before, written = snapshot(folder), stamps(folder)

        pinner(transport, folder, day=LATER).pin([FIRST, SECOND])

        assert snapshot(folder) == before
        assert stamps(folder) == written

    def test_new_and_kept_documents_can_share_a_run(
        self, transport: FakeTransport, folder: Path
    ) -> None:
        pinner(transport, folder).pin([FIRST])
        transport.requested.clear()

        outcomes = pinner(transport, folder, day=LATER).pin([FIRST, SECOND])

        assert statuses(outcomes) == [(FIRST, "kept"), (SECOND, "new")]
        assert transport.requested == [schema_url(SECOND)]
        assert index_of(folder)[FIRST]["fetched_on"] == "2026-10-24"
        assert index_of(folder)[SECOND]["fetched_on"] == "2026-12-01"

    def test_a_file_that_the_index_does_not_list_is_neither_kept_nor_overwritten(
        self, transport: FakeTransport, folder: Path
    ) -> None:
        pinner(transport, folder).pin([FIRST])
        (folder / file_name(SECOND)).write_text("something else")
        transport.requested.clear()

        [outcome] = pinner(transport, folder).pin([SECOND])

        assert outcome.status == "failed"
        assert outcome.detail == (
            f"{file_name(SECOND)} exists but index.json has no entry for it; "
            "run with --refresh to fetch it again"
        )
        assert (folder / file_name(SECOND)).read_text() == "something else"
        assert transport.requested == []

    def test_a_file_that_differs_from_the_index_is_reported_with_both_digests(
        self, transport: FakeTransport, folder: Path
    ) -> None:
        pinner(transport, folder).pin([FIRST])
        recorded = str(index_of(folder)[FIRST]["file_sha256"])
        (folder / file_name(FIRST)).write_text('{"tampered": true}\n')

        [outcome] = pinner(transport, folder).pin([FIRST])

        tampered = sha256(b'{"tampered": true}\n')
        assert outcome.status == "failed"
        assert outcome.detail == (
            f"{file_name(FIRST)} (sha256 {tampered[:12]}) differs from index.json "
            f"(sha256 {recorded[:12]}); run with --refresh to pin it again"
        )

    def test_a_listed_document_whose_file_went_missing_is_fetched_again(
        self, transport: FakeTransport, folder: Path
    ) -> None:
        pinner(transport, folder).pin([FIRST])
        (folder / file_name(FIRST)).unlink()
        transport.requested.clear()

        [outcome] = pinner(transport, folder, day=LATER).pin([FIRST])

        assert outcome.status == "new"
        assert (folder / file_name(FIRST)).read_text() == canonical_text(DOC_ONE)
        assert index_of(folder)[FIRST]["fetched_on"] == "2026-12-01"

    def test_entries_of_other_endpoints_survive_a_run_on_one(
        self, transport: FakeTransport, folder: Path
    ) -> None:
        pinner(transport, folder).pin([FIRST])
        first_entry = index_of(folder)[FIRST]

        pinner(transport, folder, day=LATER).pin([SECOND])

        assert index_of(folder)[FIRST] == first_entry
        assert list(index_of(folder)) == [FIRST, SECOND]


class TestRefresh:
    def pinned(self, transport: FakeTransport, folder: Path) -> None:
        pinner(transport, folder).pin([FIRST, SECOND])
        transport.requested.clear()

    def test_every_document_is_fetched_again(self, transport: FakeTransport, folder: Path) -> None:
        self.pinned(transport, folder)

        pinner(transport, folder, day=LATER).pin([FIRST, SECOND], refresh=True)

        assert transport.requested == [schema_url(FIRST), schema_url(SECOND)]

    def test_the_same_content_is_unchanged_and_the_file_is_not_touched(
        self, transport: FakeTransport, folder: Path
    ) -> None:
        self.pinned(transport, folder)
        path = folder / file_name(FIRST)
        before = (path.stat().st_ino, path.stat().st_mtime_ns)

        [outcome] = pinner(transport, folder, day=LATER).pin([FIRST], refresh=True)

        assert outcome == PinOutcome(FIRST, "unchanged", "same content, dated 2026-12-01 again")
        assert (path.stat().st_ino, path.stat().st_mtime_ns) == before

    def test_the_index_is_dated_again_when_the_content_is_the_same(
        self, transport: FakeTransport, folder: Path
    ) -> None:
        self.pinned(transport, folder)

        pinner(transport, folder, day=LATER).pin([FIRST], refresh=True)

        assert index_of(folder)[FIRST]["fetched_on"] == "2026-12-01"
        assert index_of(folder)[SECOND]["fetched_on"] == "2026-10-24"

    def test_the_body_digest_of_the_newest_fetch_is_recorded(self, folder: Path) -> None:
        spaced = json.dumps(DOC_ONE, indent=4).encode()
        transport = FakeTransport({FIRST: BODY_ONE})
        pinner(transport, folder).pin([FIRST])

        pinner(FakeTransport({FIRST: spaced}), folder, day=LATER).pin([FIRST], refresh=True)

        entry = index_of(folder)[FIRST]
        assert entry["body_sha256"] == sha256(spaced)
        assert entry["body_bytes"] == len(spaced)
        assert entry["file_sha256"] == sha256(canonical_text(DOC_ONE).encode())

    def test_other_content_is_changed_and_the_file_is_replaced(self, folder: Path) -> None:
        pinner(FakeTransport({FIRST: BODY_ONE}), folder).pin([FIRST])
        old = index_of(folder)[FIRST]
        newer = pinned_document(FIRST, paths={"/one": {}, "/added": {}})

        [outcome] = pinner(FakeTransport({FIRST: compact(newer)}), folder, day=LATER).pin(
            [FIRST], refresh=True
        )

        fresh = index_of(folder)[FIRST]
        assert (folder / file_name(FIRST)).read_text() == canonical_text(newer)
        assert outcome.status == "changed"
        assert outcome.detail == (
            f"sha256 {str(old['file_sha256'])[:12]} -> {str(fresh['file_sha256'])[:12]}, "
            f"{old['file_bytes']} -> {fresh['file_bytes']} bytes"
        )
        assert fresh["file_sha256"] == sha256(canonical_text(newer).encode())

    def test_a_failed_fetch_leaves_the_old_file_and_entry(
        self, transport: FakeTransport, folder: Path
    ) -> None:
        self.pinned(transport, folder)
        before = snapshot(folder)
        broken = FakeTransport({FIRST: FetchError("HTTP 500"), SECOND: FetchError("HTTP 500")})

        outcomes = pinner(broken, folder, day=LATER).pin([FIRST, SECOND], refresh=True)

        assert statuses(outcomes) == [(FIRST, "failed"), (SECOND, "failed")]
        assert snapshot(folder) == before

    def test_a_document_the_check_refuses_leaves_the_old_file_and_entry(
        self, transport: FakeTransport, folder: Path
    ) -> None:
        self.pinned(transport, folder)
        before = snapshot(folder)

        def refuse(endpoint: str, document: object) -> None:
            raise SchemaDataError("not the document")

        outcomes = pinner(transport, folder, day=LATER, check=refuse).pin([FIRST], refresh=True)

        assert outcomes == (PinOutcome(FIRST, "failed", "not the document"),)
        assert snapshot(folder) == before

    def test_a_file_the_index_did_not_list_is_replaced_and_listed(
        self, transport: FakeTransport, folder: Path
    ) -> None:
        folder.mkdir(parents=True)
        (folder / file_name(FIRST)).write_text("stray")

        [outcome] = pinner(transport, folder).pin([FIRST], refresh=True)

        assert outcome.status == "changed"
        assert outcome.detail.startswith("replaces a file the index did not list, sha256 ")
        assert (folder / file_name(FIRST)).read_text() == canonical_text(DOC_ONE)
        assert list(index_of(folder)) == [FIRST]

    def test_an_unlisted_file_with_the_same_content_is_only_listed(
        self, transport: FakeTransport, folder: Path
    ) -> None:
        folder.mkdir(parents=True)
        (folder / file_name(FIRST)).write_text(canonical_text(DOC_ONE))

        [outcome] = pinner(transport, folder).pin([FIRST], refresh=True)

        assert outcome.status == "unchanged"
        assert list(index_of(folder)) == [FIRST]

    def test_no_part_file_is_left_behind(self, transport: FakeTransport, folder: Path) -> None:
        self.pinned(transport, folder)
        newer = FakeTransport({FIRST: compact(pinned_document(FIRST, paths={"/x": {}}))})

        pinner(newer, folder, day=LATER).pin([FIRST], refresh=True)

        assert files_of(folder) == sorted([file_name(FIRST), file_name(SECOND), INDEX_NAME])


class TestFailures:
    def test_a_failed_endpoint_does_not_stop_the_others(self, folder: Path) -> None:
        transport = FakeTransport({FIRST: FetchError("HTTP 500"), SECOND: BODY_TWO})

        outcomes = pinner(transport, folder).pin([FIRST, SECOND])

        assert statuses(outcomes) == [(FIRST, "failed"), (SECOND, "new")]
        assert list(index_of(folder)) == [SECOND]
        assert files_of(folder) == sorted([file_name(SECOND), INDEX_NAME])

    def test_the_reason_is_the_message_of_the_error(self, folder: Path) -> None:
        transport = FakeTransport({FIRST: FetchError("fal.ai knows no such endpoint id")})

        [outcome] = pinner(transport, folder).pin([FIRST])

        assert outcome == PinOutcome(FIRST, "failed", "fal.ai knows no such endpoint id")

    def test_a_reason_over_several_lines_is_folded_into_one(self, folder: Path) -> None:
        transport = FakeTransport({FIRST: FetchError("line one\nline  two\r\n\tline three")})

        [outcome] = pinner(transport, folder).pin([FIRST])

        assert outcome.detail == "line one line two line three"

    def test_a_failure_is_logged_with_the_endpoint(
        self, folder: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        transport = FakeTransport({FIRST: FetchError("HTTP 500")})

        with caplog.at_level(logging.WARNING):
            pinner(transport, folder).pin([FIRST])

        assert f"{FIRST} was not pinned: HTTP 500" in caplog.text

    @pytest.mark.parametrize(
        ("body", "message"),
        [
            (b"", f"the answer for {FIRST} is not valid JSON"),
            (b"<html>moved</html>", f"the answer for {FIRST} is not valid JSON"),
            (b'{"a": 1, "a": 2}', "the key 'a' appears twice"),
            (b'{"a": NaN}', "NaN is not a finite JSON number"),
            (b"\xef\xbb\xbf{}", "is not valid JSON"),
            (b"\xff", "is not valid JSON"),
            (b"[1, 2]", f"the answer for {FIRST} must be a JSON object"),
            (b"null", f"the answer for {FIRST} must be a JSON object"),
        ],
    )
    def test_an_answer_that_is_no_strict_json_object_is_not_pinned(
        self, folder: Path, body: bytes, message: str
    ) -> None:
        [outcome] = pinner(FakeTransport({FIRST: body}), folder).pin([FIRST])

        assert outcome.status == "failed"
        assert message in outcome.detail
        assert files_of(folder) == []

    def test_the_check_sees_each_fetched_document_and_not_the_kept_ones(
        self, transport: FakeTransport, folder: Path
    ) -> None:
        pinner(transport, folder).pin([FIRST])
        seen: list[tuple[str, object]] = []

        def look(endpoint: str, document: object) -> None:
            seen.append((endpoint, document))

        pinner(transport, folder, check=look).pin([FIRST, SECOND])

        assert seen == [(SECOND, DOC_TWO)]

    def test_a_document_the_check_refuses_is_not_written_or_listed(
        self, transport: FakeTransport, folder: Path
    ) -> None:
        def refuse(endpoint: str, document: object) -> None:
            raise SchemaDataError(f"{endpoint} has no submit path")

        outcomes = pinner(transport, folder, check=refuse).pin([FIRST])

        assert outcomes == (PinOutcome(FIRST, "failed", f"{FIRST} has no submit path"),)
        assert files_of(folder) == []

    def test_a_write_that_fails_is_a_failed_endpoint_and_the_run_goes_on(
        self, transport: FakeTransport, folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("falkit.schemas_pin.write_new", WriteFailing(file_name(FIRST)))

        outcomes = pinner(transport, folder).pin([FIRST, SECOND])

        assert statuses(outcomes) == [(FIRST, "failed"), (SECOND, "new")]
        assert "No space left on device" in outcomes[0].detail
        assert list(index_of(folder)) == [SECOND]

    def test_an_index_that_cannot_be_written_is_a_failed_endpoint(
        self, transport: FakeTransport, folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def refuse(path: Path, data: bytes) -> None:
            raise OSError(13, "Permission denied")

        monkeypatch.setattr("falkit.schemas_pin.replace_file", refuse)

        [outcome] = pinner(transport, folder).pin([FIRST])

        assert outcome.status == "failed"
        assert "Permission denied" in outcome.detail

    def test_a_bug_in_the_transport_is_not_hidden_as_a_failed_endpoint(self, folder: Path) -> None:
        transport = FakeTransport({FIRST: RuntimeError("a bug")})

        with pytest.raises(RuntimeError, match="a bug"):
            pinner(transport, folder).pin([FIRST])

    @pytest.mark.parametrize(
        "content",
        [
            b"",
            b"{",
            b'{"schema_version": 1, "schemas": {}}',
            b'{"schema_version": 2, "schemas": {}}',
        ],
    )
    def test_a_damaged_index_stops_the_whole_run_before_any_fetch(
        self, transport: FakeTransport, folder: Path, content: bytes
    ) -> None:
        folder.mkdir(parents=True)
        (folder / INDEX_NAME).write_bytes(content)

        with pytest.raises(SchemaDataError):
            pinner(transport, folder).pin([FIRST])

        assert transport.requested == []
        assert (folder / INDEX_NAME).read_bytes() == content


class TestInputs:
    @pytest.mark.parametrize(
        ("endpoints", "message"),
        [
            ([], "endpoints must name at least one endpoint"),
            ([FIRST, FIRST], "endpoints must not repeat"),
            (["bad_id"], "endpoint must be an id like vendor/model/name"),
            ([""], "endpoint must be an id"),
            ([FIRST, 5], "endpoint must be an id"),
            (["../escape"], "endpoint must be an id"),
        ],
    )
    def test_a_call_that_names_no_usable_endpoints_is_refused(
        self, transport: FakeTransport, folder: Path, endpoints: list[object], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            pinner(transport, folder).pin(endpoints)  # type: ignore[arg-type]

        assert transport.requested == []
        assert not folder.exists()

    @pytest.mark.parametrize("day", [datetime(2026, 10, 24, 12, 0), "2026-10-24", None])
    def test_a_clock_that_gives_no_plain_date_is_refused(
        self, transport: FakeTransport, folder: Path, day: object
    ) -> None:
        with pytest.raises(ValueError, match="today must be a date without a time"):
            SchemaPinner(transport, folder, today=lambda: day).pin([FIRST])  # type: ignore[arg-type, return-value]

        assert transport.requested == []

    def test_the_clock_is_read_once_for_a_run(self, transport: FakeTransport, folder: Path) -> None:
        reads: list[int] = []

        def clock() -> date:
            reads.append(1)
            return DAY

        SchemaPinner(transport, folder, today=clock).pin([FIRST, SECOND])

        assert len(reads) == 1

    def test_the_real_calendar_is_the_default_clock(
        self, transport: FakeTransport, folder: Path
    ) -> None:
        before = date.today()
        SchemaPinner(transport, folder).pin([FIRST])
        after = date.today()

        # A run that crosses midnight may legitimately be stamped with either day.
        stamped = date.fromisoformat(str(index_of(folder)[FIRST]["fetched_on"]))
        assert before <= stamped <= after
