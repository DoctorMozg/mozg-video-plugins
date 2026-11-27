"""`falkit fetch --plan PLAN --step ID` without `--out`: the files go where the plan says."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fal_fetch_docs import (
    CLIP_BODY,
    CLIP_URL,
    GOOD_PROBE,
    TOOL_VERSION,
    media_reply,
    names,
)
from fal_fetch_plan_docs import film_of, film_plan, plan_rig
from fal_fetch_run_docs import Result, Rig, run
from fal_ledger_docs import PutRows, entry_of
from fal_plan_docs import CLIP, CLIP_A1, Call, MakeFile, plan, request, write_plan
from falkit.command import EXIT_OK, EXIT_PENDING, EXIT_REFUSED, EXIT_USAGE
from falkit.ledger import Ledger

TAKES = "media/takes/clip"
MATCHING_THE_FILE = {"has_audio": True, "width": 128, "height": 72}
LONGER_THAN_THE_FILE = {"duration_s": 4}


@pytest.fixture
def rig(ledger: Ledger, tmp_path: Path) -> Rig:
    """The command on clips that ffprobe reads as one second, 128x72, with sound."""
    replies = [media_reply(CLIP_BODY) for _ in range(4)]
    return plan_rig(ledger, tmp_path / "unused", replies, *[GOOD_PROBE] * 4)


@pytest.fixture
def film_file(make_file: MakeFile) -> Path:
    """A plan whose one request, `clip`, has its files go to media/takes/clip of the film."""
    return film_plan(make_file, request(out=TAKES, expect=MATCHING_THE_FILE))


@pytest.fixture
def takes(film_file: Path) -> Path:
    """The folder that plan names for the files of `clip`."""
    return film_of(film_file) / "media" / "takes" / "clip"


def fetch_step(rig: Rig, plan_file: Path, *more: str) -> Result:
    """The command as a person types it to fetch the call of `clip`: no `--out` unless given."""
    return run(rig.command, "--plan", str(plan_file), "--step", "clip", *more)


def finished(tool_use_id: str, attempt: int, started: float, state: str = "completed") -> Call:
    """The `attempt`-th call at `clip`, begun at `started`."""
    sent = {**CLIP_A1, "end_user_id": f"clip-a{attempt}"}
    return Call(tool_use_id, CLIP, sent, state, started=started, url=CLIP_URL)


class TestFilesGoWhereThePlanSays:
    def test_the_files_go_to_the_folder_of_the_request_named_by_the_attempt(
        self, rig: Rig, put_rows: PutRows, film_file: Path, takes: Path
    ) -> None:
        put_rows(*finished("toolu_clip", 1, 100.0).rows())

        result = fetch_step(rig, film_file)

        assert (result.status, result.err) == (EXIT_OK, "")
        assert names(takes) == ["clip-t1.mp4"]

    def test_the_folder_is_made_when_it_is_missing(
        self, rig: Rig, put_rows: PutRows, film_file: Path, takes: Path
    ) -> None:
        put_rows(*finished("toolu_clip", 1, 100.0).rows())
        assert not takes.exists()

        fetch_step(rig, film_file)

        assert takes.is_dir()

    def test_the_report_names_the_path_that_was_written(
        self, rig: Rig, put_rows: PutRows, film_file: Path, takes: Path
    ) -> None:
        put_rows(*finished("toolu_clip", 1, 100.0).rows())

        result = fetch_step(rig, film_file, "--json")

        assert str(takes / "clip-t1.mp4") in result.out

    def test_the_call_is_recorded_with_the_path_in_the_film(
        self, rig: Rig, ledger: Ledger, put_rows: PutRows, film_file: Path, takes: Path
    ) -> None:
        put_rows(*finished("toolu_clip", 1, 100.0).rows())

        fetch_step(rig, film_file)

        recorded = entry_of(ledger.snapshot(), "toolu_clip")
        assert [file["path"] for file in recorded.files] == [str(takes / "clip-t1.mp4")]

    def test_the_folder_is_read_from_the_place_of_the_plan_not_from_where_the_command_runs(
        self,
        rig: Rig,
        put_rows: PutRows,
        film_file: Path,
        takes: Path,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        put_rows(*finished("toolu_clip", 1, 100.0).rows())
        elsewhere = tmp_path / "somewhere" / "else"
        elsewhere.mkdir(parents=True)
        monkeypatch.chdir(elsewhere)

        fetch_step(rig, film_file)

        assert names(takes) == ["clip-t1.mp4"]

    def test_a_name_asked_for_replaces_the_attempt_in_the_name_only(
        self, rig: Rig, put_rows: PutRows, film_file: Path, takes: Path
    ) -> None:
        put_rows(*finished("toolu_clip", 1, 100.0).rows())

        fetch_step(rig, film_file, "--name", "shot_03")

        assert names(takes) == ["shot_03.mp4"]

    def test_the_out_that_is_the_planned_folder_is_accepted(
        self, rig: Rig, put_rows: PutRows, film_file: Path, takes: Path
    ) -> None:
        put_rows(*finished("toolu_clip", 1, 100.0).rows())

        result = fetch_step(rig, film_file, "--out", str(takes))

        assert result.status == EXIT_OK
        assert names(takes) == ["clip-t1.mp4"]

    def test_the_out_is_the_planned_folder_whatever_dots_and_slashes_it_is_written_with(
        self, rig: Rig, put_rows: PutRows, film_file: Path, takes: Path
    ) -> None:
        put_rows(*finished("toolu_clip", 1, 100.0).rows())

        result = fetch_step(rig, film_file, "--out", f"{takes}/../clip//./")

        assert result.status == EXIT_OK
        assert names(takes) == ["clip-t1.mp4"]


class TestEveryCallOfTheRequest:
    def two_takes(self, put_rows: PutRows) -> None:
        put_rows(*finished("toolu_first", 1, 100.0).rows())
        put_rows(*finished("toolu_second", 2, 200.0).rows())

    def test_a_request_with_a_candidate_has_both_takes_fetched_in_one_run(
        self, rig: Rig, ledger: Ledger, put_rows: PutRows, film_file: Path, takes: Path
    ) -> None:
        self.two_takes(put_rows)

        result = fetch_step(rig, film_file)

        assert (result.status, result.err) == (EXIT_OK, "")
        assert names(takes) == ["clip-t1.mp4", "clip-t2.mp4"]
        state = ledger.snapshot()
        assert [entry_of(state, call).state for call in ("toolu_first", "toolu_second")] == [
            "verified",
            "verified",
        ]

    def test_the_report_names_each_call_in_text_and_in_json(
        self, rig: Rig, put_rows: PutRows, film_file: Path
    ) -> None:
        self.two_takes(put_rows)

        document = json.loads(fetch_step(rig, film_file, "--json").out)

        assert [call["call"] for call in document["calls"]] == ["toolu_first", "toolu_second"]

    def test_text_gives_each_call_its_own_heading(
        self, rig: Rig, put_rows: PutRows, film_file: Path
    ) -> None:
        self.two_takes(put_rows)

        lines = fetch_step(rig, film_file).out.splitlines()

        assert "toolu_first:" in lines
        assert "toolu_second:" in lines

    def test_a_call_asked_for_is_the_only_one_fetched(
        self, rig: Rig, put_rows: PutRows, film_file: Path, takes: Path
    ) -> None:
        self.two_takes(put_rows)

        result = fetch_step(rig, film_file, "--call", "toolu_second")

        assert result.status == EXIT_OK
        assert names(takes) == ["clip-t2.mp4"]

    def test_a_call_the_request_does_not_have_lists_the_calls_it_has(
        self, rig: Rig, put_rows: PutRows, film_file: Path, takes: Path
    ) -> None:
        self.two_takes(put_rows)

        result = fetch_step(rig, film_file, "--call", "toolu_nope")

        assert result.status == EXIT_USAGE
        assert "--call 'toolu_nope' is no call of the request; its calls are toolu_first, " in (
            result.err
        )
        assert not takes.exists()

    def test_one_name_cannot_serve_two_calls(
        self, rig: Rig, put_rows: PutRows, film_file: Path, takes: Path
    ) -> None:
        self.two_takes(put_rows)

        result = fetch_step(rig, film_file, "--name", "shot_03")

        assert result.status == EXIT_USAGE
        assert "the request has 2: add --call to pick one" in result.err
        assert not takes.exists()

    def test_a_take_fetched_before_is_left_alone_and_the_new_one_is_fetched(
        self, rig: Rig, put_rows: PutRows, film_file: Path, takes: Path
    ) -> None:
        put_rows(*finished("toolu_first", 1, 100.0, "verified").rows())
        put_rows(*finished("toolu_second", 2, 200.0).rows())

        result = fetch_step(rig, film_file)

        assert result.status == EXIT_OK
        assert names(takes) == ["clip-t2.mp4"]
        assert "not fetched, toolu_first: the call toolu_first is already verified" in result.err

    def test_a_failed_take_beside_a_finished_one_is_told_and_does_not_stop_the_fetch(
        self, rig: Rig, put_rows: PutRows, film_file: Path, takes: Path
    ) -> None:
        put_rows(*finished("toolu_first", 1, 100.0, "failed").rows())
        put_rows(*finished("toolu_second", 2, 200.0).rows())

        result = fetch_step(rig, film_file)

        assert result.status == EXIT_OK
        assert names(takes) == ["clip-t2.mp4"]
        assert "not fetched, toolu_first: " in result.err

    def test_a_take_still_out_beside_a_finished_one_is_told_and_does_not_stop_the_fetch(
        self, rig: Rig, put_rows: PutRows, film_file: Path, takes: Path
    ) -> None:
        put_rows(*finished("toolu_first", 1, 100.0).rows())
        put_rows(*finished("toolu_second", 2, 200.0, "pending").rows())

        result = fetch_step(rig, film_file)

        assert result.status == EXIT_OK
        assert names(takes) == ["clip-t1.mp4"]
        assert "it has no result yet" in result.err

    def test_when_no_call_can_be_fetched_the_one_that_stands_for_the_request_says_why(
        self, rig: Rig, put_rows: PutRows, film_file: Path
    ) -> None:
        put_rows(*finished("toolu_first", 1, 100.0, "failed").rows())
        put_rows(*finished("toolu_second", 2, 200.0, "pending").rows())

        result = fetch_step(rig, film_file)

        assert result.status == EXIT_PENDING
        assert "toolu_second is pending" in result.err


class TestTheNumberOfTheAttempt:
    def test_the_second_call_at_a_request_makes_the_second_attempt(
        self, rig: Rig, put_rows: PutRows, film_file: Path, takes: Path
    ) -> None:
        put_rows(*finished("toolu_first", 1, 100.0, "failed").rows())
        put_rows(*finished("toolu_second", 2, 200.0).rows())

        fetch_step(rig, film_file)

        assert names(takes) == ["clip-t2.mp4"]

    def test_a_call_the_hook_refused_still_took_a_number(
        self, rig: Rig, put_rows: PutRows, film_file: Path, takes: Path
    ) -> None:
        put_rows(*finished("toolu_first", 1, 100.0, "refused").rows())
        put_rows(*finished("toolu_second", 2, 200.0).rows())

        fetch_step(rig, film_file)

        assert names(takes) == ["clip-t2.mp4"]

    def test_a_file_already_under_the_name_is_never_replaced(
        self, rig: Rig, put_rows: PutRows, film_file: Path, takes: Path
    ) -> None:
        put_rows(*finished("toolu_clip", 1, 100.0).rows())
        takes.mkdir(parents=True)
        (takes / "clip-t1.mp4").write_bytes(b"a take that is already here")

        result = fetch_step(rig, film_file)

        assert result.status == EXIT_REFUSED
        assert "clip-t1.mp4 already exists and is never replaced" in result.out
        assert (takes / "clip-t1.mp4").read_bytes() == b"a take that is already here"
        assert names(takes) == ["clip-t1.mp4"]

    def test_a_second_fetch_of_the_same_call_does_not_make_a_new_attempt(
        self, rig: Rig, ledger: Ledger, put_rows: PutRows, film_file: Path, takes: Path
    ) -> None:
        put_rows(*finished("toolu_clip", 1, 100.0).rows())
        fetch_step(rig, film_file)

        second = fetch_step(rig, film_file)

        assert second.status == EXIT_REFUSED
        assert "already verified" in second.err
        assert names(takes) == ["clip-t1.mp4"]

    def test_a_fetch_that_was_set_aside_is_tried_again_under_the_same_attempt(
        self, ledger: Ledger, put_rows: PutRows, make_file: MakeFile, tmp_path: Path
    ) -> None:
        longer = film_plan(make_file, request(out=TAKES, expect=LONGER_THAN_THE_FILE))
        takes = film_of(longer) / "media" / "takes" / "clip"
        replies = [media_reply(CLIP_BODY) for _ in range(2)]
        # Each run checks the version of ffprobe first, then probes its file.
        rig = plan_rig(ledger, tmp_path / "unused", replies, GOOD_PROBE, TOOL_VERSION, GOOD_PROBE)
        put_rows(*finished("toolu_clip", 1, 100.0).rows())

        fetch_step(rig, longer)
        fetch_step(rig, longer)

        assert names(takes) == ["clip-t1.mp4.rejected", "clip-t1.mp4.rejected.2"]


class TestAnOutThePlanDoesNotName:
    def test_an_out_that_is_not_the_planned_folder_is_refused_with_both_folders(
        self, rig: Rig, ledger: Ledger, put_rows: PutRows, film_file: Path, tmp_path: Path
    ) -> None:
        put_rows(*finished("toolu_clip", 1, 100.0).rows())
        elsewhere = tmp_path / "elsewhere"

        result = fetch_step(rig, film_file, "--out", str(elsewhere))

        assert result.status == EXIT_USAGE
        assert str(elsewhere) in result.err
        assert TAKES in result.err
        assert "--outside" in result.err
        assert not elsewhere.exists()
        assert entry_of(ledger.snapshot(), "toolu_clip").state == "completed"

    def test_the_folder_above_the_planned_one_is_not_the_planned_one(
        self, rig: Rig, put_rows: PutRows, film_file: Path, takes: Path
    ) -> None:
        put_rows(*finished("toolu_clip", 1, 100.0).rows())

        result = fetch_step(rig, film_file, "--out", str(takes.parent))

        assert result.status == EXIT_USAGE
        assert not takes.exists()

    def test_with_outside_the_files_go_to_the_out_all_the_same(
        self, rig: Rig, put_rows: PutRows, film_file: Path, takes: Path, tmp_path: Path
    ) -> None:
        put_rows(*finished("toolu_clip", 1, 100.0).rows())
        elsewhere = tmp_path / "elsewhere"

        result = fetch_step(rig, film_file, "--out", str(elsewhere), "--outside")

        assert result.status == EXIT_OK
        assert names(elsewhere) == ["clip-t1.mp4"]
        assert not takes.exists()

    def test_outside_numbers_the_attempt_by_the_calls_of_the_ledger_all_the_same(
        self, rig: Rig, put_rows: PutRows, film_file: Path, tmp_path: Path
    ) -> None:
        put_rows(*finished("toolu_first", 1, 100.0, "failed").rows())
        put_rows(*finished("toolu_second", 2, 200.0).rows())
        elsewhere = tmp_path / "elsewhere"

        fetch_step(rig, film_file, "--out", str(elsewhere), "--outside")

        assert names(elsewhere) == ["clip-t2.mp4"]

    def test_outside_with_the_planned_folder_is_no_harm(
        self, rig: Rig, put_rows: PutRows, film_file: Path, takes: Path
    ) -> None:
        put_rows(*finished("toolu_clip", 1, 100.0).rows())

        result = fetch_step(rig, film_file, "--out", str(takes), "--outside")

        assert result.status == EXIT_OK
        assert names(takes) == ["clip-t1.mp4"]

    def test_outside_without_an_out_is_refused(
        self, rig: Rig, put_rows: PutRows, film_file: Path, takes: Path
    ) -> None:
        put_rows(*finished("toolu_clip", 1, 100.0).rows())

        result = fetch_step(rig, film_file, "--outside")

        assert result.status == EXIT_USAGE
        assert "--outside goes with --plan and --out" in result.err
        assert not takes.exists()

    def test_outside_without_a_plan_is_refused(
        self, rig: Rig, put_rows: PutRows, tmp_path: Path
    ) -> None:
        put_rows(*finished("toolu_clip", 1, 100.0).rows())

        result = run(rig.command, "toolu_clip", "--out", str(tmp_path / "x"), "--outside")

        assert result.status == EXIT_USAGE
        assert "--outside goes with --plan and --out" in result.err


class TestWhatThePlanDoesNotSay:
    def test_a_plan_of_the_first_minor_has_no_folder_and_keeps_the_naming_of_a_call(
        self, rig: Rig, put_rows: PutRows, make_file: MakeFile, tmp_path: Path
    ) -> None:
        old = write_plan(make_file, plan(request(expect=MATCHING_THE_FILE)))
        put_rows(*finished("toolu_clip", 1, 100.0).rows())
        out = tmp_path / "files"

        result = fetch_step(rig, old, "--out", str(out))

        assert result.status == EXIT_OK
        assert names(out) == ["toolu_clip.mp4"]

    def test_a_plan_of_the_first_minor_needs_an_out(
        self, rig: Rig, ledger: Ledger, put_rows: PutRows, make_file: MakeFile
    ) -> None:
        old = write_plan(make_file, plan(request(expect=MATCHING_THE_FILE)))
        put_rows(*finished("toolu_clip", 1, 100.0).rows())

        result = fetch_step(rig, old)

        assert result.status == EXIT_USAGE
        assert "--out is needed" in result.err
        assert entry_of(ledger.snapshot(), "toolu_clip").state == "completed"

    def test_a_request_without_an_out_needs_an_out_on_the_command_line(
        self, rig: Rig, put_rows: PutRows, make_file: MakeFile, tmp_path: Path
    ) -> None:
        bare = film_plan(make_file, request(expect=MATCHING_THE_FILE))
        put_rows(*finished("toolu_clip", 1, 100.0).rows())

        refused = fetch_step(rig, bare)
        out = tmp_path / "files"
        accepted = fetch_step(rig, bare, "--out", str(out))

        assert refused.status == EXIT_USAGE
        assert "the plan names no folder for the request 'clip'" in refused.err
        assert (accepted.status, names(out)) == (EXIT_OK, ["toolu_clip.mp4"])

    def test_the_other_requests_of_the_plan_keep_their_own_folders(
        self, rig: Rig, put_rows: PutRows, make_file: MakeFile
    ) -> None:
        two = film_plan(
            make_file,
            request(id="clip", out="media/takes/clip", expect=MATCHING_THE_FILE),
            request(id="reel", out="media/takes/reel", expect=MATCHING_THE_FILE),
        )
        put_rows(*finished("toolu_clip", 1, 100.0).rows())

        fetch_step(rig, two)

        assert names(film_of(two) / "media" / "takes" / "clip") == ["clip-t1.mp4"]
        assert not (film_of(two) / "media" / "takes" / "reel").exists()


class TestWhatThePlanMayNotSay:
    @pytest.mark.parametrize(
        ("out", "reason"),
        [
            pytest.param(
                "../escape", "must stay inside the film folder", id="a part with two dots"
            ),
            pytest.param("media/../../escape", "must stay inside the film folder", id="a way out"),
            pytest.param("/etc/elsewhere", "must be relative to the film folder", id="absolute"),
        ],
    )
    def test_an_out_that_leaves_the_film_is_refused_and_nothing_is_written(
        self,
        rig: Rig,
        ledger: Ledger,
        put_rows: PutRows,
        make_file: MakeFile,
        out: str,
        reason: str,
    ) -> None:
        leaving = film_plan(make_file, request(out=out))
        put_rows(*finished("toolu_clip", 1, 100.0).rows())

        result = fetch_step(rig, leaving)

        assert result.status == EXIT_USAGE
        assert reason in result.err
        assert entry_of(ledger.snapshot(), "toolu_clip").state == "completed"
        assert not (film_of(leaving) / "escape").exists()

    def test_an_out_needs_a_film_folder(
        self, rig: Rig, put_rows: PutRows, make_file: MakeFile
    ) -> None:
        homeless = write_plan(
            make_file, plan(request(out=TAKES), contract_version="0.2.0"), "plan.json"
        )
        put_rows(*finished("toolu_clip", 1, 100.0).rows())

        result = fetch_step(rig, homeless)

        assert result.status == EXIT_USAGE
        assert "needs film_folder" in result.err


class TestACallWithoutAPlan:
    def test_a_call_needs_an_out(self, rig: Rig, put_rows: PutRows) -> None:
        put_rows(*finished("toolu_clip", 1, 100.0).rows())

        result = run(rig.command, "toolu_clip")

        assert result.status == EXIT_USAGE
        assert "--out is needed" in result.err

    def test_a_link_needs_an_out(self, rig: Rig) -> None:
        result = run(rig.command, "--url", CLIP_URL)

        assert result.status == EXIT_USAGE
        assert "--out is needed" in result.err

    def test_a_call_is_named_by_its_id_as_before(
        self, rig: Rig, put_rows: PutRows, tmp_path: Path
    ) -> None:
        put_rows(*finished("toolu_clip", 1, 100.0).rows())
        out = tmp_path / "files"

        result = run(rig.command, "toolu_clip", "--out", str(out), "--json")

        assert json.loads(result.out)["call"] == "toolu_clip"
        assert names(out) == ["toolu_clip.mp4"]


def test_the_name_of_a_file_is_checked_before_anything_is_read(
    rig: Rig, put_rows: PutRows, film_file: Path, takes: Path
) -> None:
    put_rows(*finished("toolu_clip", 1, 100.0).rows())

    result = fetch_step(rig, film_file, "--name", "bad/name")

    assert result.status == EXIT_USAGE
    assert not takes.exists()
