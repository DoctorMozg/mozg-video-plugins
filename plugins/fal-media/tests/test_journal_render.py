"""How a call and the counts are written for a person and as a JSON document."""

from __future__ import annotations

from fal_journal_docs import CALL, FILM, JournalRig
from fal_ledger_cli_docs import object_at, objects_at
from fal_ledger_docs import ENDPOINT, SHA
from falkit.journal_calls import JournalCall, join
from falkit.journal_render import call_document, call_text, stats_text
from falkit.journal_rows import Head
from falkit.journal_stats import stats_of
from falkit.journal_store import Journal
from falkit.moments import ledger_time


def only_call(journal: Journal) -> JournalCall:
    [call] = join(journal.read().rows)
    return call


def lines_of(journal: Journal) -> list[str]:
    return call_text(only_call(journal)).splitlines()


class TestTheDocumentOfACall:
    def test_every_row_keeps_the_moment_it_was_written(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent()
        journal_rig.outcome()
        journal_rig.verdict()
        rows = journal.read().rows

        document = call_document(only_call(journal))

        assert document["started"] == ledger_time(rows[0].t)
        assert object_at(document, "sent")["t"] == rows[0].t
        assert objects_at(document, "outcomes")[0]["t"] == rows[1].t
        assert objects_at(document, "verdicts")[0]["t"] == rows[2].t

    def test_the_request_id_is_the_one_a_row_names(self, journal: Journal) -> None:
        journal.add("outcome", Head(CALL, ENDPOINT, request_id="req-7"), {"result": "verified"})

        assert call_document(only_call(journal))["request_id"] == "req-7"

    def test_a_call_with_no_outcome_has_an_empty_list_of_them(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent()

        document = call_document(only_call(journal))

        assert (document["outcomes"], document["verdicts"]) == ([], [])


class TestTheTextOfACall:
    def test_the_take_is_the_latest_an_outcome_names(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent()
        journal.add("outcome", Head(CALL, ENDPOINT, film=FILM), {"result": "unplayable", "take": 2})
        journal.add("outcome", Head(CALL, ENDPOINT, film=FILM), {"result": "verified", "take": 3})

        assert "  take 3  " in lines_of(journal)[0]
        assert "take 2" not in lines_of(journal)[0]

    def test_the_head_line_has_the_call_the_endpoint_the_film_the_step_and_the_time(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent()
        journal_rig.outcome(film=FILM, plan_id="demo", step_id="clip")

        assert lines_of(journal)[0] == (
            f"{CALL}  {ENDPOINT}  film harbour  step clip  {ledger_time(journal.read().rows[0].t)}"
        )

    def test_a_call_id_that_could_steer_a_terminal_is_made_printable(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent("tool\x1b[2Ju_9")

        assert lines_of(journal)[0].startswith("tool?[2Ju_9  ")

    def test_an_input_with_no_prompt_says_so(self, journal: Journal) -> None:
        sent = {"tool": "submit_job", "input": {"seed": 4}, "input_sha256": SHA}
        journal.add("sent", Head(CALL, ENDPOINT), sent)

        assert lines_of(journal)[1] == "  sent     no prompt in the input"

    def test_an_outcome_counts_its_files(self, journal: Journal, journal_rig: JournalRig) -> None:
        journal_rig.sent()
        journal_rig.outcome(files=[{"name": "a.mp4"}, {"name": "b.mp4"}])

        assert lines_of(journal)[2] == "  outcome  verified, 2 file(s)"


class TestTheTextOfTheCounts:
    def test_a_group_with_no_rows_says_none(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent()

        text = stats_text(stats_of(join(journal.read().rows)))

        assert "by tag: none\n" in text
        assert "by endpoint\n" in text

    def test_no_calls_have_nothing_to_count(self) -> None:
        assert stats_text(stats_of(())) == "no calls to count\n"
