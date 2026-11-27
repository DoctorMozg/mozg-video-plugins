"""`falkit journal list` and `falkit journal stats`: the journal read per call and counted."""

from __future__ import annotations

import argparse
from pathlib import Path

import pytest
from fal_journal_docs import CALL, CUT_OFF, FILM, GARBAGE, JournalRig, put_raw
from fal_ledger_cli_docs import document_of, object_at, objects_at, run
from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_USAGE
from falkit.failure_registry import shipped_registry
from falkit.journal_cli import JournalCommand
from falkit.journal_prevention import HEADING
from falkit.journal_store import Journal

BLOCKED = {
    "kind": "content_policy_violation",
    "phase": "result",
    "message": "the prompt was refused",
    "flagged": "a crowd runs through the square",
}
SEEDANCE = "bytedance/seedance-2.5/text-to-video"


@pytest.fixture
def command(journal: Journal) -> JournalCommand:
    return JournalCommand(lambda: journal)


@pytest.fixture
def remade(journal_rig: JournalRig) -> None:
    """A take the agent passed and its redraw sent a second later, then the user's redo of it."""
    journal_rig.sent("first")
    journal_rig.outcome("first", film="/films/harbour", plan_id="demo", step_id="clip")
    journal_rig.verdict("first", "pass", by="agent")
    journal_rig.sent("second")
    journal_rig.outcome("second", film="/films/harbour", plan_id="demo", step_id="clip-redraw1")
    journal_rig.verdict("first", "redo", by="user")
    journal_rig.verdict("second", "redo", by="agent")


@pytest.fixture
def filled(journal_rig: JournalRig) -> None:
    """One call judged by the user, one passed by the agent, one refused, one not judged."""
    journal_rig.sent("redone", endpoint="fal-ai/video", prompt="a quiet street at dawn")
    journal_rig.outcome(
        "redone",
        endpoint="fal-ai/video",
        film="/films/harbour",
        plan_id="demo",
        step_id="clip",
        context={"size": "close", "on_frame": True},
    )
    journal_rig.verdict(
        "redone", "redo", by="user", tags=["framing"], reason="floating", endpoint="fal-ai/video"
    )
    journal_rig.sent("passed", endpoint="fal-ai/image")
    journal_rig.outcome("passed", endpoint="fal-ai/image", film="/films/orchard")
    journal_rig.verdict("passed", "pass", by="agent", endpoint="fal-ai/image")
    journal_rig.sent("refused", endpoint="fal-ai/video", asked=True)
    journal_rig.outcome("refused", "filtered", endpoint="fal-ai/video", error=BLOCKED)
    journal_rig.sent("silent", endpoint="fal-ai/image")


def listed(command: JournalCommand, *argv: str) -> list[str]:
    result = run(command, "list", "--json", *argv)
    assert result.status == EXIT_OK
    return [str(call["call"]) for call in objects_at(document_of(result), "calls")]


class TestListingText:
    def test_a_journal_that_was_never_written_lists_nothing_and_makes_no_file(
        self, command: JournalCommand, journal: Journal
    ) -> None:
        result = run(command, "list")

        assert (result.status, result.err) == (EXIT_OK, "")
        assert result.out == "no calls match: the journal holds 0 call(s)\n"
        assert not journal.path.exists()

    @pytest.mark.usefixtures("filled")
    def test_a_call_shows_its_place_input_outcome_and_verdict(
        self, command: JournalCommand
    ) -> None:
        result = run(command, "list", "--endpoint", "fal-ai/video", "--verdict", "redo")

        assert result.out.splitlines()[:4] == [
            "redone  fal-ai/video  film harbour  step clip  2026-10-24T12:00:01Z",
            '  sent     "a quiet street at dawn" (5 words)',
            "  outcome  verified, 0 file(s)",
            '  verdict  user redo [framing] "floating"',
        ]
        assert result.out.endswith("1 of 4 call(s)\n")

    @pytest.mark.usefixtures("filled")
    def test_a_refused_call_names_the_kind_the_phase_and_the_flagged_sentence(
        self, command: JournalCommand
    ) -> None:
        result = run(command, "list", "--tag", "filter")

        assert "(asked first)" in result.out
        assert (
            "outcome  filtered: content_policy_violation in the result phase; "
            "a crowd runs through the square: the prompt was refused"
        ) in result.out

    @pytest.mark.usefixtures("filled")
    def test_a_call_that_was_never_fetched_has_no_outcome_line(
        self, command: JournalCommand
    ) -> None:
        result = run(command, "list", "--verdict", "unjudged", "--endpoint", "fal-ai/image")

        assert "outcome" not in result.out
        assert "verdict" not in result.out.replace("--verdict", "")

    def test_a_verdict_with_no_sent_row_says_so(
        self, command: JournalCommand, journal_rig: JournalRig
    ) -> None:
        journal_rig.verdict("lone", "redo", reason="hands")

        result = run(command, "list")

        assert "(no sent row: the call was made before the journal, or elsewhere)" in result.out
        assert 'verdict  agent redo "hands"' in result.out

    def test_an_unplayable_file_names_its_problems(
        self, command: JournalCommand, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent()
        row = journal_rig.outcome(files=[{"name": "clip.mp4"}], result="unplayable")
        journal.add(
            "outcome", row.head, {"result": "unplayable", "problems": ["no video stream", "0 s"]}
        )

        result = run(command, "list")

        assert "outcome  unplayable, 0 file(s): no video stream; 0 s" in result.out

    def test_a_long_prompt_is_cut_in_the_listing(
        self, command: JournalCommand, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent(prompt="word " * 80)

        result = run(command, "list")

        sent = next(line for line in result.out.splitlines() if "sent" in line)
        assert "..." in sent
        assert "(80 words)" in sent

    def test_data_that_could_steer_a_terminal_is_made_printable(
        self, command: JournalCommand, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent(CALL, prompt="a street\x1b[31m in red\nand a second line")
        journal_rig.verdict(CALL, "redo", reason="bad\x1b[2J")

        result = run(command, "list")

        assert "\x1b" not in result.out
        assert "a street?[31m in red and a second line" in result.out

    def test_no_match_says_how_many_calls_there_are(
        self, command: JournalCommand, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent()

        result = run(command, "list", "--endpoint", "fal-ai/none")

        assert result.out == "no calls match: the journal holds 1 call(s)\n"


@pytest.mark.usefixtures("filled")
class TestListingFilters:
    def test_no_filter_lists_every_call(self, command: JournalCommand) -> None:
        assert listed(command) == ["redone", "passed", "refused", "silent"]

    def test_a_film_by_its_name(self, command: JournalCommand) -> None:
        assert listed(command, "--film", "harbour") == ["redone"]

    def test_a_film_by_its_path(self, command: JournalCommand) -> None:
        assert listed(command, "--film", FILM) == ["redone"]

    def test_an_endpoint(self, command: JournalCommand) -> None:
        assert listed(command, "--endpoint", "fal-ai/image") == ["passed", "silent"]

    @pytest.mark.parametrize(
        ("verdict", "expected"),
        [("pass", ["passed"]), ("redo", ["redone"]), ("unjudged", ["refused", "silent"])],
    )
    def test_a_verdict(self, command: JournalCommand, verdict: str, expected: list[str]) -> None:
        assert listed(command, "--verdict", verdict) == expected

    def test_a_tag_the_judge_named(self, command: JournalCommand) -> None:
        assert listed(command, "--tag", "framing") == ["redone"]

    def test_the_filter_tag_finds_the_refused_call_with_no_verdict(
        self, command: JournalCommand
    ) -> None:
        assert listed(command, "--tag", "filter") == ["refused"]

    def test_a_tag_repeated_asks_for_all_of_them(self, command: JournalCommand) -> None:
        assert listed(command, "--tag", "framing", "--tag", "lips") == []

    def test_by_user_keeps_the_calls_the_user_looked_at(self, command: JournalCommand) -> None:
        assert listed(command, "--by", "user") == ["redone"]
        assert listed(command, "--by", "agent") == ["passed"]

    def test_by_with_a_verdict_asks_what_that_judge_said(self, command: JournalCommand) -> None:
        assert listed(command, "--by", "agent", "--verdict", "pass") == ["passed"]
        assert listed(command, "--by", "agent", "--verdict", "redo") == []

    def test_filters_are_combined(self, command: JournalCommand) -> None:
        assert listed(command, "--endpoint", "fal-ai/video", "--verdict", "unjudged") == ["refused"]

    def test_a_step_keeps_the_calls_made_for_that_request(self, command: JournalCommand) -> None:
        assert listed(command, "--step", "clip") == ["redone"]
        assert listed(command, "--step", "plate") == []

    def test_a_step_and_its_film_quote_the_rows_behind_a_take_in_one_command(
        self, command: JournalCommand
    ) -> None:
        result = run(command, "list", "--film", "harbour", "--step", "clip")

        assert result.out.splitlines() == [
            "redone  fal-ai/video  film harbour  step clip  2026-10-24T12:00:01Z",
            '  sent     "a quiet street at dawn" (5 words)',
            "  outcome  verified, 0 file(s)",
            '  verdict  user redo [framing] "floating"',
            "",
            "1 of 4 call(s)",
        ]

    @pytest.mark.parametrize(
        "argv",
        [
            ["--tag", "blurry"],
            ["--verdict", "maybe"],
            ["--by", "nobody"],
            ["--step", "s 03"],
            ["--step", ""],
        ],
    )
    def test_a_wrong_value_is_a_usage_error_before_the_file_is_read(
        self, journal: Journal, argv: list[str], capsys: pytest.CaptureFixture[str]
    ) -> None:
        def unreadable() -> Journal:
            raise AssertionError("the journal was opened")

        with pytest.raises(SystemExit) as stop:
            run(JournalCommand(unreadable), "list", *argv)

        assert stop.value.code == EXIT_USAGE
        assert capsys.readouterr().err


@pytest.mark.usefixtures("filled")
class TestListingJson:
    def test_the_document_counts_what_it_shows_and_what_there_is(
        self, command: JournalCommand
    ) -> None:
        document = document_of(run(command, "list", "--json", "--endpoint", "fal-ai/image"))

        assert (document["shown"], document["total"]) == (2, 4)
        assert object_at(document, "journal") == {"damaged_lines": [], "cut_off_row": None}

    def test_a_call_holds_every_row_it_has_as_it_was_written(self, command: JournalCommand) -> None:
        document = document_of(run(command, "list", "--json", "--film", "harbour"))

        [call] = objects_at(document, "calls")
        assert (call["call"], call["film"], call["plan_id"], call["step_id"]) == (
            "redone",
            FILM,
            "demo",
            "clip",
        )
        assert (call["result"], call["verdict"], call["tags"]) == ("verified", "redo", ["framing"])
        assert object_at(object_at(call, "sent"), "input") == {"prompt": "a quiet street at dawn"}
        [outcome] = objects_at(call, "outcomes")
        assert object_at(outcome, "context") == {"size": "close", "on_frame": True}
        [verdict] = objects_at(call, "verdicts")
        assert (verdict["by"], verdict["verdict"], verdict["reason"]) == (
            "user",
            "redo",
            "floating",
        )

    def test_a_call_with_no_sent_row_has_null_for_it(
        self, command: JournalCommand, journal_rig: JournalRig
    ) -> None:
        journal_rig.verdict("lone")

        document = document_of(run(command, "list", "--json"))

        calls = {str(call["call"]): call for call in objects_at(document, "calls")}
        assert (calls["lone"]["sent"], calls["lone"]["result"]) == (None, None)


class TestTheSameFileHurt:
    def test_a_damaged_line_is_skipped_noted_on_stderr_and_ends_in_failure(
        self, command: JournalCommand, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent("before")
        with journal.path.open("ab") as handle:
            handle.write(GARBAGE)
        journal_rig.sent("after")

        result = run(command, "list", "--json")

        assert result.status == EXIT_FAILED
        document = document_of(result)
        assert [call["call"] for call in objects_at(document, "calls")] == ["before", "after"]
        assert object_at(document, "journal")["damaged_lines"] != []
        assert "1 damaged line(s)" in result.err
        assert "falkit never repairs the journal: run `falkit doctor`" in result.err

    def test_a_cut_off_last_row_is_noted_but_is_no_failure(
        self, command: JournalCommand, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent("whole")
        with journal.path.open("ab") as handle:
            handle.write(CUT_OFF)

        result = run(command, "list")

        assert result.status == EXIT_OK
        assert "a cut-off last row" in result.err
        assert "whole" in result.out

    def test_the_json_names_the_damaged_line_and_the_cut_off_row(
        self, command: JournalCommand, journal: Journal
    ) -> None:
        put_raw(journal, GARBAGE + CUT_OFF)

        document = document_of(run(command, "list", "--json"))

        damage = object_at(document, "journal")
        assert damage["damaged_lines"] == [
            "line 1: the line is not valid JSON: Expecting value: line 1 column 1 (char 0)"
        ]
        assert str(damage["cut_off_row"]).startswith("line 2: the line is not valid JSON")

    def test_a_journal_with_nothing_wrong_says_nothing_on_stderr(
        self, command: JournalCommand, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent()

        assert run(command, "list").err == ""

    def test_a_file_that_is_only_garbage_lists_nothing_and_fails(
        self, command: JournalCommand, journal: Journal
    ) -> None:
        put_raw(journal, GARBAGE)

        result = run(command, "list")

        assert result.status == EXIT_FAILED
        assert result.out.startswith("no calls match")

    def test_a_journal_that_is_a_folder_is_a_fault_the_runner_reports(
        self, command: JournalCommand, journal: Journal
    ) -> None:
        journal.path.mkdir(parents=True)

        result = run(command, "list")

        assert result.status == EXIT_FAILED
        assert result.out == ""
        assert "journal" in result.err


class TestStats:
    def test_an_empty_journal_has_nothing_to_count(self, command: JournalCommand) -> None:
        result = run(command, "stats")

        assert (result.status, result.out) == (EXIT_OK, "no calls to count\n")

    @pytest.mark.usefixtures("filled")
    def test_the_text_has_the_total_and_each_group(self, command: JournalCommand) -> None:
        result = run(command, "stats")

        lines = result.out.splitlines()
        assert lines[0] == "all calls"
        assert "calls    4  pass    1  redo    1  unjudged    2  failed    1" in lines[1]
        assert [line for line in lines if line.startswith("by ")] == [
            "by endpoint",
            "by tag",
            "by on_frame",
            "by size",
            "by prompt_length",
        ]

    @pytest.mark.usefixtures("filled")
    def test_the_json_has_a_row_for_each_value_of_each_group(self, command: JournalCommand) -> None:
        document = document_of(run(command, "stats", "--json"))

        assert document["total"] == {"calls": 4, "pass": 1, "redo": 1, "unjudged": 2, "failed": 1}
        groups = object_at(document, "groups")
        assert set(groups) == {"endpoint", "tag", "on_frame", "size", "prompt_length"}
        endpoints = {row["value"]: row["calls"] for row in objects_at(groups, "endpoint")}
        assert endpoints == {"fal-ai/video": 2, "fal-ai/image": 2}
        assert object_at(document, "journal") == {"damaged_lines": [], "cut_off_row": None}

    @pytest.mark.usefixtures("filled")
    def test_the_filters_narrow_what_is_counted(self, command: JournalCommand) -> None:
        document = document_of(run(command, "stats", "--json", "--endpoint", "fal-ai/image"))

        assert document["total"] == {"calls": 2, "pass": 1, "redo": 0, "unjudged": 1, "failed": 0}

    @pytest.mark.usefixtures("filled")
    def test_a_step_counts_only_the_calls_of_that_request(self, command: JournalCommand) -> None:
        document = document_of(run(command, "stats", "--json", "--step", "clip"))

        assert document["total"] == {"calls": 1, "pass": 0, "redo": 1, "unjudged": 0, "failed": 0}

    @pytest.mark.usefixtures("filled")
    def test_by_counts_only_what_that_judge_said(self, command: JournalCommand) -> None:
        document = document_of(run(command, "stats", "--json", "--by", "agent"))

        assert document["total"] == {"calls": 1, "pass": 1, "redo": 0, "unjudged": 0, "failed": 0}

    def test_by_leaves_out_the_verdict_of_the_other_judge(
        self, command: JournalCommand, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent("both")
        journal_rig.verdict("both", "pass", by="agent")
        journal_rig.verdict("both", "redo", by="user")

        agent = document_of(run(command, "stats", "--json", "--by", "agent"))
        user = document_of(run(command, "stats", "--json", "--by", "user"))

        assert (object_at(agent, "total")["pass"], object_at(agent, "total")["redo"]) == (1, 0)
        assert (object_at(user, "total")["pass"], object_at(user, "total")["redo"]) == (0, 1)

    def test_the_text_says_what_the_judges_did_after_the_groups(
        self, command: JournalCommand, remade: None
    ) -> None:
        lines = run(command, "stats").out.splitlines()
        start = lines.index("what the judges did")

        assert start > lines.index("by prompt_length")
        assert lines[start : start + 3] == [
            "what the judges did",
            f"  {'redo after pass'.ljust(28)}  1 call(s) passed and their shot was made again; "
            "from the pass to the redo: median 1 s, longest 1 s",
            f"  {'user overturned agent'.ljust(28)}  1 of 2 call(s) the agent judged (50%): "
            "1 to redo, 0 to pass",
        ]

    def test_the_json_says_what_the_judges_did(self, command: JournalCommand, remade: None) -> None:
        document = document_of(run(command, "stats", "--json"))

        assert document["behaviour"] == {
            "redo_after_pass": {
                "calls": 1,
                "median_delay_s": 1.0,
                "longest_delay_s": 1.0,
                "redos": [{"call": "first", "redo": "second", "delay_s": 1.0}],
            },
            "user_overturned_agent": {
                "agent_judged": 2,
                "overturned": 1,
                "to_redo": 1,
                "to_pass": 0,
                "rate": 0.5,
            },
        }

    @pytest.mark.usefixtures("filled")
    def test_with_no_remake_and_no_overturn_the_text_says_so(self, command: JournalCommand) -> None:
        lines = run(command, "stats").out.splitlines()
        start = lines.index("what the judges did") + 1

        assert lines[start : start + 2] == [
            f"  {'redo after pass'.ljust(28)}  no shot was made again after it passed",
            f"  {'user overturned agent'.ljust(28)}  0 of 1 call(s) the agent judged (0%): "
            "0 to redo, 0 to pass",
        ]

    def test_without_an_agent_verdict_there_is_no_rate(
        self, command: JournalCommand, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent("a")
        journal_rig.verdict("a", "redo", by="user")

        result = run(command, "stats")
        document = document_of(run(command, "stats", "--json"))

        assert f"  {'user overturned agent'.ljust(28)}  the agent judged no call" in result.out
        assert object_at(object_at(document, "behaviour"), "user_overturned_agent")["rate"] is None
        assert (
            object_at(object_at(document, "behaviour"), "redo_after_pass")["median_delay_s"] is None
        )

    def test_a_tag_that_came_back_often_enough_prints_its_prevention_last(
        self, command: JournalCommand, journal: Journal, journal_rig: JournalRig
    ) -> None:
        for call in ("a", "b", "c"):
            journal_rig.sent(call, endpoint=SEEDANCE)
            journal_rig.verdict(call, "redo", tags=["pull_out"], endpoint=SEEDANCE)
        before = journal.path.read_bytes()

        lines = run(command, "stats").out.splitlines()

        assert lines[-2:] == [
            HEADING,
            "  seedance-2.5: pull_out came back 3 time(s), due from 3: "
            + shipped_registry().records["pull_out"].prevention,
        ]
        assert journal.path.read_bytes() == before

    def test_the_json_lists_the_prevention_due(
        self, command: JournalCommand, journal_rig: JournalRig
    ) -> None:
        for call in ("a", "b"):
            journal_rig.sent(call, endpoint=SEEDANCE)
            journal_rig.verdict(call, "redo", tags=["colour"], endpoint=SEEDANCE)

        document = document_of(run(command, "stats", "--json"))

        assert document["prevention"] == [
            {
                "tag": "colour",
                "profile": "seedance-2.5",
                "hits": 2,
                "due_from": 2,
                "sentence": shipped_registry().records["colour"].prevention,
            }
        ]

    @pytest.mark.usefixtures("filled")
    def test_with_nothing_due_the_text_says_so(self, command: JournalCommand) -> None:
        result = run(command, "stats")

        assert result.out.splitlines()[-1] == "prevention due: none"
        assert document_of(run(command, "stats", "--json"))["prevention"] == []

    def test_the_filters_narrow_what_is_counted_toward_prevention(
        self, command: JournalCommand, journal_rig: JournalRig
    ) -> None:
        for call in ("a", "b", "c"):
            journal_rig.sent(call, endpoint=SEEDANCE)
            journal_rig.verdict(call, "redo", by="judge", tags=["pull_out"], endpoint=SEEDANCE)

        document = document_of(run(command, "stats", "--json", "--by", "user"))

        assert document["prevention"] == []

    @pytest.mark.usefixtures("filled")
    def test_a_filter_that_matches_nothing_counts_nothing(self, command: JournalCommand) -> None:
        result = run(command, "stats", "--endpoint", "fal-ai/none")

        assert result.out == "no calls to count\n"

    def test_a_call_with_a_verdict_and_no_sent_row_is_counted(
        self, command: JournalCommand, journal_rig: JournalRig
    ) -> None:
        journal_rig.verdict("lone", "redo", tags=["cut"])

        document = document_of(run(command, "stats", "--json"))

        assert document["total"] == {"calls": 1, "pass": 0, "redo": 1, "unjudged": 0, "failed": 0}

    def test_a_damaged_line_fails_the_run_but_the_rest_is_counted(
        self, command: JournalCommand, journal: Journal, journal_rig: JournalRig
    ) -> None:
        journal_rig.sent("a")
        with journal.path.open("ab") as handle:
            handle.write(GARBAGE)

        result = run(command, "stats", "--json")

        assert result.status == EXIT_FAILED
        assert object_at(document_of(result), "total")["calls"] == 1
        assert "damaged line(s)" in result.err


@pytest.fixture
def series(journal_rig: JournalRig) -> None:
    """Two episodes of one series, a film of another, and a call fetched without a plan."""
    for call, film in (
        ("e01", "/series/harbour/episodes/e01"),
        ("e02", "/series/harbour/episodes/e02"),
        ("other", "/series/orchard/episodes/e01"),
    ):
        journal_rig.sent(call)
        journal_rig.outcome(call, film=film, plan_id=call, step_id="clip")
        journal_rig.verdict(call, "pass", by="agent")
    journal_rig.sent("loose")
    journal_rig.outcome("loose")


@pytest.mark.usefixtures("series")
class TestASeries:
    def test_the_calls_of_its_episodes_are_listed_and_the_rest_left_out(
        self, command: JournalCommand
    ) -> None:
        assert listed(command, "--series", "/series/harbour") == ["e01", "e02"]

    def test_a_call_fetched_without_a_plan_is_counted_outside_and_said(
        self, command: JournalCommand
    ) -> None:
        result = run(command, "list", "--series", "/series/harbour")

        assert result.out.endswith("2 of 4 call(s)\n")
        assert result.err == (
            "falkit: 1 call(s) name no film, as they were fetched without --plan, "
            "so they are counted outside the series\n"
        )

    def test_the_count_of_calls_outside_follows_the_other_filters(
        self, command: JournalCommand
    ) -> None:
        result = run(command, "list", "--series", "/series/harbour", "--verdict", "pass")

        assert result.err == ""

    def test_without_a_series_nothing_is_said_of_the_calls_without_a_film(
        self, command: JournalCommand
    ) -> None:
        assert run(command, "list").err == ""

    def test_the_stats_count_only_its_episodes(self, command: JournalCommand) -> None:
        result = run(command, "stats", "--series", "/series/harbour", "--json")

        assert object_at(document_of(result), "total")["calls"] == 2
        assert "1 call(s) name no film" in result.err

    def test_a_relative_folder_counts_from_the_working_folder(
        self, command: JournalCommand, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir("/")

        assert listed(command, "--series", "series/orchard") == ["other"]


class TestTheCommandItself:
    def test_it_is_named_journal_and_says_what_it_reads(self) -> None:
        command = JournalCommand()

        assert command.name == "journal"
        assert "journal" in command.summary

    def test_the_help_lists_the_tags_the_judges_and_the_prompt_note(self) -> None:
        parser = argparse.ArgumentParser()
        JournalCommand().add_arguments(parser)
        listing = next(
            action for action in parser._actions if isinstance(action, argparse._SubParsersAction)
        ).choices["list"]

        text = listing.format_help()

        assert "pull_out" in text
        assert "plain text" in text
        assert "--step ID" in text
        assert "--series DIR" in text

    def test_an_action_is_required(self, capsys: pytest.CaptureFixture[str]) -> None:
        parser = argparse.ArgumentParser()
        JournalCommand().add_arguments(parser)

        with pytest.raises(SystemExit) as stop:
            parser.parse_args([])

        assert stop.value.code == EXIT_USAGE
        capsys.readouterr()

    def test_the_journal_is_opened_when_a_run_needs_it(self, journal: Journal) -> None:
        opened: list[Path] = []

        def factory() -> Journal:
            opened.append(journal.path)
            return journal

        command = JournalCommand(factory)
        assert opened == []

        run(command, "list")

        assert opened == [journal.path]
