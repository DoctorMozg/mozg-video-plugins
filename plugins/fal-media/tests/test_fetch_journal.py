"""A fetch files how a call ended in the journal: verified, unplayable, failed or filtered."""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fal_fetch_cli_docs import finished
from fal_fetch_docs import (
    CLIP_BODY,
    CLIP_URL,
    GOOD_PROBE,
    NEXT_URL,
    STILL_PICTURE,
    TOOL_VERSION,
    FakeReply,
    FakeRunner,
    fetch_rig,
    media_reply,
    png_bytes,
)
from fal_fetch_plan_docs import film_of, film_plan, plan_rig
from fal_fetch_run_docs import Rig, make_rig
from fal_hook_docs import TODAY, VIDEO, toy_models
from fal_journal_docs import CALL, DiaryLock, JournalRig
from fal_ledger_docs import FakeClock, PutRows, event, make_entry, reserved, utc_day
from fal_plan_docs import CLIP, CLIP_A1, CLIP_A2, Call, MakeFile, request
from falkit.command import EXIT_OK, EXIT_PENDING, EXIT_REFUSED
from falkit.fetch import Rejected
from falkit.fetch_cli import FetchCommand, FetchSources
from falkit.fetch_journal import FetchJournal, Origin
from falkit.flagged import Flagged
from falkit.journal_rows import Row
from falkit.journal_store import Journal
from falkit.ledger import Ledger

PICTURE_URL = "https://v3.fal.media/files/abc/out.png"
CLIP_SHA = hashlib.sha256(CLIP_BODY).hexdigest()
CONTEXT = {
    "size": "wide",
    "angle": "low angle",
    "movement": "static",
    "on_frame": True,
    "last_frame": "next_shot",
    "prompt_parts": ["start state", "action", "camera"],
    "prompt_words": 41,
}


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "out"


def outcomes(journal: Journal) -> list[Row]:
    return [row for row in journal.read().rows if row.kind == "outcome"]


def only_outcome(journal: Journal) -> Row:
    [row] = outcomes(journal)
    return row


def files_of(row: Row) -> list[dict[str, Any]]:
    files = row.fields["files"]
    assert isinstance(files, list)
    return files


def problems_of(row: Row) -> list[str]:
    problems = row.fields["problems"]
    assert isinstance(problems, list)
    return problems


def failure_rows(call: str, kind: str, **fields: object) -> list[object]:
    """A reservation and the refusal or failure that ended it, as the hooks file them."""
    state = "refused" if kind in ("content_policy", "model_moderated") else "failed"
    error = {"kind": kind, "message_redacted": "the vendor said no", **fields}
    return [
        reserved(call, endpoint=VIDEO, request_id=None),
        event(state, tool_use_id=call, phase="result", error=error),
    ]


class TestAFileThatPassed:
    def test_the_call_is_journalled_as_verified_with_its_file(
        self, ledger: Ledger, journal: Journal, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))
        rig = make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE)

        result = rig.fetch("toolu_1")

        assert result.status == EXIT_OK
        row = only_outcome(journal)
        assert row.text("result") == "verified"
        assert (row.head.call, row.head.endpoint, row.head.request_id) == (
            "toolu_1",
            VIDEO,
            "req-1",
        )
        [file] = files_of(row)
        assert file["name"] == "toolu_1.mp4"
        assert file["path"] == str(folder / "toolu_1.mp4")
        assert (file["sha256"], file["bytes"]) == (CLIP_SHA, len(CLIP_BODY))
        assert file["probe"]["width"] == 128
        assert file["probe"]["has_audio"] is True

    def test_a_fetch_by_call_id_knows_no_plan_and_so_files_none(
        self, ledger: Ledger, journal: Journal, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))

        make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE).fetch("toolu_1")

        row = only_outcome(journal)
        assert (row.head.film, row.head.plan_id, row.head.step_id) == (None, None, None)
        assert "context" not in row.fields
        assert "take" not in row.fields

    def test_every_file_of_a_call_with_several_links_is_in_the_row(
        self, ledger: Ledger, journal: Journal, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, NEXT_URL, endpoint=VIDEO))
        replies = [media_reply(CLIP_BODY), media_reply(CLIP_BODY)]

        make_rig(ledger, folder, replies, GOOD_PROBE, GOOD_PROBE).fetch("toolu_1")

        files = files_of(only_outcome(journal))
        assert [file["name"] for file in files] == ["toolu_1-1.mp4", "toolu_1-2.mp4"]

    def test_fetching_a_verified_call_again_adds_no_row(
        self, ledger: Ledger, journal: Journal, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))
        make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE).fetch("toolu_1")

        again = make_rig(ledger, folder, []).fetch("toolu_1")

        assert again.status == EXIT_REFUSED
        assert len(outcomes(journal)) == 1

    def test_a_call_with_a_link_still_to_fetch_is_not_verified_in_the_journal(
        self, ledger: Ledger, journal: Journal, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, NEXT_URL, endpoint=VIDEO))
        rig = make_rig(ledger, folder, [media_reply(CLIP_BODY), FakeReply(404)], GOOD_PROBE)

        rig.fetch("toolu_1")

        assert ledger.snapshot().entries["toolu_1"].state == "fetched"
        assert outcomes(journal) == []


class TestAFileThatDidNotPass:
    def fetch_picture(self, ledger: Ledger, folder: Path, width: int = 128) -> Rig:
        body = png_bytes(width, width // 2)
        return make_rig(ledger, folder, [media_reply(body, "image/png")], STILL_PICTURE)

    def test_it_is_journalled_as_unplayable_with_its_problem_and_its_hash(
        self, ledger: Ledger, journal: Journal, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(PICTURE_URL, endpoint=VIDEO))

        result = self.fetch_picture(ledger, folder).fetch("toolu_1")

        assert result.status == EXIT_REFUSED
        row = only_outcome(journal)
        assert row.text("result") == "unplayable"
        [file] = files_of(row)
        assert file["sha256"] == hashlib.sha256(png_bytes(128, 64)).hexdigest()
        assert file["name"] == "toolu_1.png.rejected"
        assert file["path"] == str(folder / "toolu_1.png.rejected")
        assert file["bytes"] == len(png_bytes(128, 64))
        assert file["url"] == PICTURE_URL
        assert file["probe"]["width"] == 128
        assert any("video was asked for" in problem for problem in problems_of(row))

    def test_the_link_of_a_file_is_kept_without_its_signature(
        self, ledger: Ledger, journal: Journal, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(PICTURE_URL + "?X-Amz-Signature=deadbeefdeadbeef", endpoint=VIDEO))

        self.fetch_picture(ledger, folder).fetch("toolu_1")

        [file] = files_of(only_outcome(journal))
        assert file["url"] == PICTURE_URL

    def test_the_same_file_set_aside_twice_is_journalled_once(
        self, ledger: Ledger, journal: Journal, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(PICTURE_URL, endpoint=VIDEO))

        self.fetch_picture(ledger, folder).fetch("toolu_1")
        self.fetch_picture(ledger, folder).fetch("toolu_1")

        assert len(outcomes(journal)) == 1

    def test_another_file_set_aside_for_the_same_call_is_journalled_too(
        self, ledger: Ledger, journal: Journal, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(PICTURE_URL, endpoint=VIDEO))
        self.fetch_picture(ledger, folder).fetch("toolu_1")
        other = self.fetch_picture(ledger, folder, width=64)

        other.fetch("toolu_1")

        assert len(outcomes(journal)) == 2

    def test_a_file_that_misses_the_promise_is_unplayable_and_the_call_is_not_verified(
        self, ledger: Ledger, journal: Journal, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))
        rig = make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE)

        rig.fetch("toolu_1", "--expect-duration", "5")

        assert [row.text("result") for row in outcomes(journal)] == ["unplayable"]


class TestACallThatFailed:
    @pytest.mark.parametrize("kind", ["server", "timeout", "auth", "validation", "unclassified"])
    def test_an_error_of_any_other_kind_is_a_failure(
        self, ledger: Ledger, journal: Journal, put_rows: PutRows, folder: Path, kind: str
    ) -> None:
        put_rows(*failure_rows("toolu_1", kind))

        result = make_rig(ledger, folder, []).fetch("toolu_1")

        assert result.status == EXIT_REFUSED
        row = only_outcome(journal)
        assert row.text("result") == "failed"
        assert row.mapping("error") == {
            "kind": kind,
            "phase": "result",
            "message": "the vendor said no",
        }

    @pytest.mark.parametrize("kind", ["content_policy", "model_moderated"])
    def test_a_refusal_by_a_content_filter_is_recognizable(
        self, ledger: Ledger, journal: Journal, put_rows: PutRows, folder: Path, kind: str
    ) -> None:
        put_rows(*failure_rows("toolu_1", kind))

        make_rig(ledger, folder, []).fetch("toolu_1")

        row = only_outcome(journal)
        assert row.text("result") == "filtered"
        assert (row.mapping("error") or {})["kind"] == kind

    def test_what_fal_flagged_is_kept_with_the_error(
        self, ledger: Ledger, journal: Journal, put_rows: PutRows, folder: Path
    ) -> None:
        flagged = {"loc": ["body", "prompt"], "categories": ["violence"]}
        put_rows(*failure_rows("toolu_1", "content_policy", **flagged))

        make_rig(ledger, folder, []).fetch("toolu_1")

        error = only_outcome(journal).mapping("error") or {}
        assert error["categories"] == ["violence"]
        assert error["loc"] == ["body", "prompt"]
        assert "flagged" in str(error["flagged"])

    def test_a_failed_call_fetched_twice_is_journalled_once(
        self, ledger: Ledger, journal: Journal, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*failure_rows("toolu_1", "server"))

        first = make_rig(ledger, folder, []).fetch("toolu_1")
        second = make_rig(ledger, folder, []).fetch("toolu_1")

        assert (first.status, second.status) == (EXIT_REFUSED, EXIT_REFUSED)
        assert len(outcomes(journal)) == 1

    @pytest.mark.parametrize("state", ["cancelled", "released", "orphaned"])
    def test_a_call_that_ended_without_a_verdict_of_the_vendor_is_not_journalled(
        self, ledger: Ledger, journal: Journal, put_rows: PutRows, folder: Path, state: str
    ) -> None:
        put_rows(*Call("toolu_1", VIDEO, {"prompt": "x"}, state).rows())

        make_rig(ledger, folder, []).fetch("toolu_1")

        assert outcomes(journal) == []

    def test_a_call_that_still_runs_is_not_journalled(
        self, ledger: Ledger, journal: Journal, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*Call("toolu_1", VIDEO, {"prompt": "x"}, "pending").rows())

        result = make_rig(ledger, folder, []).fetch("toolu_1")

        assert result.status == EXIT_PENDING
        assert outcomes(journal) == []


class TestWhenAPlanNamedTheRequest:
    def planned(self, make_file: MakeFile, **changes: object) -> Path:
        return film_plan(make_file, request(**changes))

    def fetch_plan(self, rig: Rig, path: Path) -> int:
        return rig.fetch("--plan", str(path), "--step", "clip").status

    def test_the_row_names_the_plan_the_request_the_film_and_the_try(
        self,
        ledger: Ledger,
        journal: Journal,
        put_rows: PutRows,
        make_file: MakeFile,
        folder: Path,
    ) -> None:
        path = self.planned(make_file)
        put_rows(*Call("toolu_clip", CLIP, CLIP_A1, "completed", url=CLIP_URL).rows())
        rig = plan_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE)

        assert self.fetch_plan(rig, path) == EXIT_OK

        row = only_outcome(journal)
        assert (row.head.plan_id, row.head.step_id) == ("demo", "clip")
        assert row.head.film == str(film_of(path))
        assert row.fields["take"] == 1

    def test_the_context_of_the_request_is_copied_unchanged(
        self,
        ledger: Ledger,
        journal: Journal,
        put_rows: PutRows,
        make_file: MakeFile,
        folder: Path,
    ) -> None:
        path = self.planned(make_file, context=CONTEXT)
        put_rows(*Call("toolu_clip", CLIP, CLIP_A1, "completed", url=CLIP_URL).rows())
        rig = plan_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE)

        self.fetch_plan(rig, path)

        assert only_outcome(journal).mapping("context") == CONTEXT

    def test_a_request_with_a_context_of_one_key_files_that_key_only(
        self,
        ledger: Ledger,
        journal: Journal,
        put_rows: PutRows,
        make_file: MakeFile,
        folder: Path,
    ) -> None:
        path = self.planned(make_file, context={"on_frame": False})
        put_rows(*Call("toolu_clip", CLIP, CLIP_A1, "completed", url=CLIP_URL).rows())
        rig = plan_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE)

        self.fetch_plan(rig, path)

        assert only_outcome(journal).mapping("context") == {"on_frame": False}

    def test_a_request_without_a_context_files_none(
        self,
        ledger: Ledger,
        journal: Journal,
        put_rows: PutRows,
        make_file: MakeFile,
        folder: Path,
    ) -> None:
        path = self.planned(make_file)
        put_rows(*Call("toolu_clip", CLIP, CLIP_A1, "completed", url=CLIP_URL).rows())
        rig = plan_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE)

        self.fetch_plan(rig, path)

        assert "context" not in only_outcome(journal).fields

    def test_the_second_call_of_a_request_is_its_second_take(
        self,
        ledger: Ledger,
        journal: Journal,
        put_rows: PutRows,
        make_file: MakeFile,
        folder: Path,
    ) -> None:
        path = self.planned(make_file)
        put_rows(
            *Call("toolu_one", CLIP, CLIP_A1, "refused", started=100.0).rows(),
            *Call("toolu_two", CLIP, CLIP_A2, "completed", started=200.0, url=CLIP_URL).rows(),
        )
        rig = plan_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE)

        self.fetch_plan(rig, path)

        # The refused call is journaled too, now that the whole request is fetched.
        takes = {row.head.call: row.fields["take"] for row in outcomes(journal)}
        assert takes == {"toolu_one": 1, "toolu_two": 2}

    def test_a_refused_call_fetched_through_the_plan_carries_the_plan_too(
        self,
        ledger: Ledger,
        journal: Journal,
        put_rows: PutRows,
        make_file: MakeFile,
        folder: Path,
    ) -> None:
        path = self.planned(make_file, context=CONTEXT)
        put_rows(
            *Call(
                "toolu_clip",
                CLIP,
                CLIP_A1,
                "refused",
                error={"kind": "content_policy", "message_redacted": "refused"},
            ).rows()
        )
        rig = plan_rig(ledger, folder, [])

        status = self.fetch_plan(rig, path)

        row = only_outcome(journal)
        assert status == EXIT_REFUSED
        assert row.text("result") == "filtered"
        assert (row.head.plan_id, row.head.step_id) == ("demo", "clip")
        assert row.mapping("context") == CONTEXT

    def test_a_plan_that_names_no_film_files_no_film(
        self,
        ledger: Ledger,
        journal: Journal,
        put_rows: PutRows,
        make_file: MakeFile,
        folder: Path,
    ) -> None:
        from fal_plan_docs import plan as make_plan
        from fal_plan_docs import write_plan

        path = write_plan(make_file, make_plan(request()))
        put_rows(*Call("toolu_clip", CLIP, CLIP_A1, "completed", url=CLIP_URL).rows())
        rig = plan_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE)

        self.fetch_plan(rig, path)

        assert only_outcome(journal).head.film is None


class TestTheSinkOnItsOwn:
    """FetchJournal against entries made by hand, for what a fetch of the ledger cannot reach."""

    def sink(self, journal: Journal, origin: Origin | None = None) -> FetchJournal:
        return FetchJournal(lambda: journal, origin)

    def rejected(self, name: str = "a.mp4.rejected", sha: str = "a" * 64) -> Rejected:
        return Rejected(
            CLIP_URL, Path("/films/x") / name, 12, sha, "video/mp4", ("too short",), None
        )

    def test_a_failure_with_no_kind_is_called_unclassified(self, journal: Journal) -> None:
        self.sink(journal).ended(make_entry(state="failed", error_kind=None))

        assert (only_outcome(journal).mapping("error") or {})["kind"] == "unclassified"

    def test_what_was_flagged_is_named_only_for_a_refusal(self, journal: Journal) -> None:
        flagged = Flagged(("body", "prompt"), ("violence",))

        self.sink(journal).ended(
            make_entry(state="failed", error_kind="server", error_flagged=flagged)
        )

        error = only_outcome(journal).mapping("error") or {}
        assert "flagged" not in error
        assert error["categories"] == ["violence"]

    def test_the_outcome_of_one_call_does_not_hide_that_of_another(self, journal: Journal) -> None:
        sink = self.sink(journal)

        sink.ended(make_entry(tool_use_id="toolu_a", state="failed", error_kind="server"))
        sink.ended(make_entry(tool_use_id="toolu_b", state="failed", error_kind="server"))

        assert [row.head.call for row in outcomes(journal)] == ["toolu_a", "toolu_b"]

    def test_a_failure_does_not_hide_a_later_refusal_of_a_call(self, journal: Journal) -> None:
        sink = self.sink(journal)

        sink.ended(make_entry(state="failed", error_kind="server"))
        sink.ended(make_entry(state="refused", error_kind="content_policy"))

        assert [row.text("result") for row in outcomes(journal)] == ["failed", "filtered"]

    def test_a_file_set_aside_is_not_taken_for_one_whose_row_names_no_file(
        self, journal: Journal
    ) -> None:
        JournalRig(journal, FakeClock()).outcome(CALL, "unplayable")

        self.sink(journal).rejected(make_entry(tool_use_id=CALL), self.rejected())

        assert len(outcomes(journal)) == 2

    def test_a_file_with_other_bytes_is_not_the_one_set_aside(self, journal: Journal) -> None:
        sink = self.sink(journal)

        sink.rejected(make_entry(), self.rejected(sha="a" * 64))
        sink.rejected(make_entry(), self.rejected(sha="b" * 64))
        sink.rejected(make_entry(), self.rejected(sha="b" * 64))

        assert len(outcomes(journal)) == 2

    def test_a_credential_in_the_context_of_a_plan_is_masked(self, journal: Journal) -> None:
        origin = Origin(
            "demo", "clip", None, 1, {"prompt_parts": ["Authorization: Bearer abcdef0123456789xyz"]}
        )

        self.sink(journal, origin).ended(make_entry(state="failed", error_kind="server"))

        assert "abcdef0123456789xyz" not in journal.path.read_text(encoding="utf-8")


JournalFactoryOf = Callable[[], Journal]


def rig_with_journal(
    ledger: Ledger, folder: Path, journal: JournalFactoryOf, *steps: object
) -> Rig:
    fetching = fetch_rig([media_reply(CLIP_BODY)], FakeRunner(TOOL_VERSION, *steps))  # type: ignore[arg-type]
    sources = FetchSources(
        ledger=lambda: ledger, models=toy_models, today=lambda: TODAY, journal=journal
    )
    command = FetchCommand(sources, lambda: fetching.fetcher)
    return Rig(command, fetching.transport, fetching.runner, folder)


class TestAJournalThatBreaks:
    def broken_open(self) -> Journal:
        raise OSError("the data folder is read-only")

    def test_a_journal_that_cannot_be_opened_does_not_fail_the_fetch(
        self,
        ledger: Ledger,
        put_rows: PutRows,
        folder: Path,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))
        rig = rig_with_journal(ledger, folder, self.broken_open, GOOD_PROBE)

        with caplog.at_level(logging.WARNING, logger="falkit.fetch_journal"):
            result = rig.fetch("toolu_1")

        assert (result.status, result.err) == (EXIT_OK, "")
        assert ledger.snapshot().entries["toolu_1"].state == "verified"
        assert "the journal did not take the verified outcome of toolu_1" in caplog.text

    def test_a_journal_that_is_a_folder_does_not_fail_the_fetch(
        self, ledger: Ledger, journal: Journal, put_rows: PutRows, folder: Path
    ) -> None:
        journal.path.mkdir(parents=True)
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))
        rig = rig_with_journal(ledger, folder, lambda: journal, GOOD_PROBE)

        result = rig.fetch("toolu_1")

        assert result.status == EXIT_OK
        assert ledger.snapshot().entries["toolu_1"].state == "verified"

    def test_a_failed_call_is_still_reported_when_the_journal_breaks(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*failure_rows("toolu_1", "server"))
        rig = rig_with_journal(ledger, folder, self.broken_open)

        result = rig.fetch("toolu_1")

        assert result.status == EXIT_REFUSED
        assert "made no file" in result.err

    def test_a_damaged_journal_is_read_past_and_the_row_is_added(
        self, ledger: Ledger, journal: Journal, put_rows: PutRows, folder: Path
    ) -> None:
        journal.path.parent.mkdir(parents=True, exist_ok=True)
        journal.path.write_bytes(b"this is not a row\n")
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))

        make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE).fetch("toolu_1")

        assert [row.text("result") for row in outcomes(journal)] == ["verified"]


class TestLocks:
    def test_the_journal_is_written_after_the_ledger_is_let_go(
        self,
        ledger: Ledger,
        fal_home: Path,
        clock: FakeClock,
        put_rows: PutRows,
        folder: Path,
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))
        diary: list[str] = []
        watched = Ledger(fal_home, clock=clock, lock=DiaryLock("ledger", diary), day_of=utc_day)
        journal = Journal(fal_home, clock=clock, lock=DiaryLock("journal", diary))
        rig = rig_with_journal(watched, folder, lambda: journal, GOOD_PROBE)

        rig.fetch("toolu_1")

        before = diary[: diary.index("journal taken")]
        assert before.count("ledger taken") == before.count("ledger given back") > 0


class TestNoCredentialReachesTheRow:
    def test_a_signed_link_of_a_file_is_stored_without_its_query(
        self, ledger: Ledger, journal: Journal, put_rows: PutRows, folder: Path
    ) -> None:
        signed = CLIP_URL + "?X-Amz-Signature=deadbeefdeadbeef"
        put_rows(*finished(signed, endpoint=VIDEO))

        make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE).fetch("toolu_1")

        text = journal.path.read_text(encoding="utf-8")
        assert "deadbeefdeadbeef" not in text
