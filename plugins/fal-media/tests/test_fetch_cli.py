"""The fetch command on a call of the ledger: names, checks, records, retries and the charge."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path

import pytest
from fal_fetch_cli_docs import entry_of, finished, kinds
from fal_fetch_docs import (
    CLIP_BODY,
    CLIP_PROBE,
    CLIP_URL,
    GOOD_PROBE,
    NEXT_URL,
    SECRET,
    SIGNED_URL,
    STILL_PICTURE,
    FakeReply,
    media_reply,
    names,
    png_bytes,
    probe_document,
    probed,
)
from fal_fetch_run_docs import Result, make_rig, run
from fal_hook_docs import TODAY, VIDEO
from fal_ledger_docs import encoded, event, rows_of
from fal_model_docs import document, fact_entry, model_entry
from fal_price_docs import seedance_facts
from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_REFUSED
from falkit.config import STALE_AFTER_DAYS
from falkit.fetch_process import ProcessResult
from falkit.ledger import Ledger
from falkit.ledger_money import charge_of
from falkit.models import Models

PutRows = Callable[..., None]
PICTURE_URL = "https://v3.fal.media/files/abc/out.png"
SHA12 = hashlib.sha256(CLIP_BODY).hexdigest()[:12]
CLIP_LINE = f"1.00 s, 128x72, 24 fps, with sound, {len(CLIP_BODY)} bytes, sha256 {SHA12}"
PRICED_LINE = (
    "verified; the charge is $0.20 "
    "(estimated from the files: 1 s x $0.20 per second (480p) = $0.20)"
)
EXPIRED = FakeReply(404)
ACCENTED = "caf\N{LATIN SMALL LETTER E WITH ACUTE}"


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "out"


class TestOneFile:
    def test_the_file_is_named_after_the_call_and_the_call_is_priced_from_it(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))
        rig = make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE)

        result = rig.fetch("toolu_1", "--expect-duration", "1")

        assert result == Result(
            EXIT_OK,
            f"fetched   {folder / 'toolu_1.mp4'}\n          {CLIP_LINE}\n{PRICED_LINE}\n",
            "",
        )
        assert (folder / "toolu_1.mp4").read_bytes() == CLIP_BODY
        assert names(folder) == ["toolu_1.mp4"]

    def test_the_ledger_gets_the_file_with_its_probe_and_the_estimated_charge(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))
        rig = make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE)

        rig.fetch("toolu_1")

        found = entry_of(ledger)
        assert found.state == "verified"
        assert found.files == (
            {
                "path": str(folder / "toolu_1.mp4"),
                "name": "toolu_1.mp4",
                "bytes": len(CLIP_BODY),
                "sha256": hashlib.sha256(CLIP_BODY).hexdigest(),
                "url": CLIP_URL,
                "probe": {**CLIP_PROBE.as_record(), "video_codec": "h264", "audio_codec": "aac"},
            },
        )
        assert (found.verified_usd, charge_of(found)) == (0.2, 0.2)
        assert kinds(ledger)[-3:] == ["fetched", "verified", "note"]

    def test_the_call_can_be_named_by_its_request_id(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=VIDEO, request_id="req-77"))
        rig = make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE)

        result = rig.fetch("req-77", "--json")

        assert result.status == EXIT_OK
        assert json.loads(result.out)["call"] == "toolu_1"
        assert names(folder) == ["toolu_1.mp4"]

    def test_a_path_outside_ascii_is_escaped_in_the_document_and_reads_back(
        self, ledger: Ledger, put_rows: PutRows, tmp_path: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))
        folder = tmp_path / ACCENTED
        rig = make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE)

        result = rig.fetch("toolu_1", "--json")

        assert result.out.isascii()
        assert json.loads(result.out)["files"][0]["path"] == str(folder / "toolu_1.mp4")

    def test_the_name_is_the_one_asked_for(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))
        rig = make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE)

        rig.fetch("toolu_1", "--name", "shot_03")

        assert names(folder) == ["shot_03.mp4"]
        assert entry_of(ledger).files[0]["name"] == "shot_03.mp4"

    def test_a_relative_folder_is_taken_from_where_the_command_runs(
        self,
        ledger: Ledger,
        put_rows: PutRows,
        folder: Path,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))
        rig = make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE)
        monkeypatch.chdir(tmp_path)

        result = run(rig.command, "toolu_1", "--out", "made/here/../there")

        assert result.status == EXIT_OK
        assert names(tmp_path / "made" / "there") == ["toolu_1.mp4"]
        assert str(tmp_path / "made" / "there" / "toolu_1.mp4") in result.out

    def test_a_signed_link_is_used_whole_and_shown_without_its_query(
        self, ledger: Ledger, put_rows: PutRows, folder: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(0)
        put_rows(*finished(SIGNED_URL, endpoint=VIDEO))
        before = ledger.path.read_bytes()
        rig = make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE)

        result = rig.fetch("toolu_1")

        assert [request.url for request in rig.transport.requests] == [SIGNED_URL]
        assert SECRET not in result.out + result.err + caplog.text
        assert SECRET not in ledger.path.read_bytes()[len(before) :].decode()

    def test_the_json_document_has_the_files_and_the_charge(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))
        rig = make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE)

        result = rig.fetch("toolu_1", "--json")

        document = json.loads(result.out)
        assert (result.status, result.err) == (EXIT_OK, "")
        assert document["call"] == "toolu_1"
        assert document["directory"] == str(folder)
        assert [file["status"] for file in document["files"]] == ["fetched"]
        assert document["files"][0]["path"] == str(folder / "toolu_1.mp4")
        assert document["settlement"]["usd"] == 0.2
        assert (document["earlier"], document["missing"]) == (0, 0)


class TestSeveralFiles:
    def test_each_file_gets_a_number_and_the_call_stays_at_its_worst_case(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, NEXT_URL, endpoint=VIDEO))
        replies = [media_reply(CLIP_BODY), media_reply(CLIP_BODY)]
        rig = make_rig(ledger, folder, replies, GOOD_PROBE, GOOD_PROBE)

        result = rig.fetch("toolu_1")

        assert result.status == EXIT_OK
        assert names(folder) == ["toolu_1-1.mp4", "toolu_1-2.mp4"]
        assert result.out.splitlines()[-1] == (
            "verified; the worst case stays: expected one video file for this call, found 2"
        )
        found = entry_of(ledger)
        assert (found.state, found.verified_usd) == ("verified", None)
        assert [file["name"] for file in found.files] == ["toolu_1-1.mp4", "toolu_1-2.mp4"]

    def test_a_link_given_twice_in_the_reply_is_fetched_once(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, CLIP_URL + "?again=1", endpoint=VIDEO))
        rig = make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE)

        result = rig.fetch("toolu_1")

        assert result.status == EXIT_OK
        assert names(folder) == ["toolu_1.mp4"]
        assert [request.url for request in rig.transport.requests] == [CLIP_URL]


class TestWhatTheFilesMustBe:
    def test_the_kind_comes_from_the_price_data_so_a_picture_is_no_video(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(PICTURE_URL, endpoint=VIDEO))
        rig = make_rig(ledger, folder, [media_reply(png_bytes(), "image/png")], STILL_PICTURE)

        result = rig.fetch("toolu_1")

        assert result.status == EXIT_REFUSED
        assert "rejected  " + PICTURE_URL in result.out
        assert "but a video was asked for" in result.out
        assert names(folder) == ["toolu_1.png.rejected"]

    def test_a_kind_given_on_the_command_line_wins(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(PICTURE_URL, endpoint=VIDEO))
        rig = make_rig(ledger, folder, [media_reply(png_bytes(), "image/png")], STILL_PICTURE)

        result = rig.fetch("toolu_1", "--kind", "image")

        assert result.status == EXIT_OK
        assert names(folder) == ["toolu_1.png"]

    def test_a_file_that_misses_the_plan_is_set_aside_and_the_call_stays_unverified(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))
        rig = make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE)

        result = rig.fetch("toolu_1", "--expect-duration", "5")

        assert result.status == EXIT_REFUSED
        assert "length is 1.00 s, the plan expects 5 s" in result.out
        assert result.out.splitlines()[-1] == "not verified: 1 file still without a good file"
        assert names(folder) == ["toolu_1.mp4.rejected"]
        found = entry_of(ledger)
        assert (found.state, found.files) == ("completed", ())
        assert kinds(ledger)[-1] == "note"

    def test_every_expectation_is_checked(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))
        rig = make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE)
        wanted = ["--expect-duration", "1", "--expect-width", "128", "--expect-height", "72"]

        result = rig.fetch("toolu_1", *wanted, "--expect-fps", "24", "--expect-audio", "yes")

        assert result.status == EXIT_OK

    @pytest.mark.parametrize(
        ("option", "value", "problem"),
        [
            ("--expect-width", "1280", "width is 128"),
            ("--expect-height", "720", "height is 72"),
            ("--expect-fps", "30", "24"),
            ("--expect-audio", "no", "it has sound, but the plan expects none"),
        ],
    )
    def test_each_expectation_can_fail_on_its_own(
        self,
        ledger: Ledger,
        put_rows: PutRows,
        folder: Path,
        option: str,
        value: str,
        problem: str,
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))
        rig = make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE)

        result = rig.fetch("toolu_1", option, value)

        assert result.status == EXIT_REFUSED
        assert problem in result.out


def toy_models_running_over() -> Models:
    """The toy video model, with fal's word that its clips can run 0.7 s past the length asked."""
    facts = {**seedance_facts(), "duration_overrun_seconds": 0.7}
    entry = model_entry(
        kind="video",
        pricing="seedance",
        endpoints={VIDEO: {"sync_ok": False}},
        facts={name: fact_entry(value=value) for name, value in facts.items()},
    )
    return Models.parse(document(models={"toy-video": entry}))


def clip_of(seconds: float) -> ProcessResult:
    return probed(probe_document(duration=f"{seconds:.6f}"))


class TestAModelThatRunsOver:
    @pytest.mark.parametrize("length", [4.0, 4.5, 4.7])
    def test_a_clip_up_to_the_stated_overrun_longer_is_kept(
        self, ledger: Ledger, put_rows: PutRows, folder: Path, length: float
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))
        rig = make_rig(
            ledger,
            folder,
            [media_reply(CLIP_BODY)],
            clip_of(length),
            models=toy_models_running_over,
        )

        result = rig.fetch("toolu_1", "--expect-duration", "4")

        assert result.status == EXIT_OK
        assert names(folder) == ["toolu_1.mp4"]

    @pytest.mark.parametrize("length", [4.71, 5.2])
    def test_a_clip_beyond_it_is_set_aside_and_the_problem_names_the_overrun(
        self, ledger: Ledger, put_rows: PutRows, folder: Path, length: float
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))
        rig = make_rig(
            ledger,
            folder,
            [media_reply(CLIP_BODY)],
            clip_of(length),
            models=toy_models_running_over,
        )

        result = rig.fetch("toolu_1", "--expect-duration", "4")

        assert result.status == EXIT_REFUSED
        assert "(at most 0.50 s apart, or up to 0.7 s longer)" in result.out
        assert names(folder) == ["toolu_1.mp4.rejected"]

    @pytest.mark.parametrize("length", [3.49, 2.0])
    def test_a_clip_that_is_too_short_is_still_set_aside(
        self, ledger: Ledger, put_rows: PutRows, folder: Path, length: float
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))
        rig = make_rig(
            ledger,
            folder,
            [media_reply(CLIP_BODY)],
            clip_of(length),
            models=toy_models_running_over,
        )

        result = rig.fetch("toolu_1", "--expect-duration", "4")

        assert result.status == EXIT_REFUSED
        assert names(folder) == ["toolu_1.mp4.rejected"]

    def test_a_model_that_says_nothing_of_an_overrun_keeps_the_usual_tolerance(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))
        rig = make_rig(ledger, folder, [media_reply(CLIP_BODY)], clip_of(4.7))

        result = rig.fetch("toolu_1", "--expect-duration", "4")

        assert result.status == EXIT_REFUSED
        assert "length is 4.70 s, the plan expects 4 s (at most 0.50 s apart)" in result.out

    def test_files_fetched_by_hand_have_no_model_and_so_no_overrun(
        self, ledger: Ledger, folder: Path
    ) -> None:
        rig = make_rig(
            ledger, folder, [media_reply(CLIP_BODY)], clip_of(4.7), models=toy_models_running_over
        )

        result = rig.fetch("--url", CLIP_URL, "--kind", "video", "--expect-duration", "4")

        assert result.status == EXIT_REFUSED
        assert "(at most 0.50 s apart)" in result.out

    def test_an_endpoint_the_price_data_does_not_know_has_no_overrun(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint="vendor/unknown/model"))
        rig = make_rig(
            ledger, folder, [media_reply(CLIP_BODY)], clip_of(4.7), models=toy_models_running_over
        )

        result = rig.fetch("toolu_1", "--kind", "video", "--expect-duration", "4")

        assert result.status == EXIT_REFUSED
        assert "(at most 0.50 s apart)" in result.out


class TestOldPrices:
    def test_a_price_row_that_is_too_old_is_said_so_in_the_charge(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))
        late = TODAY + timedelta(days=STALE_AFTER_DAYS + 1)
        rig = make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE, today=late)

        result = rig.fetch("toolu_1")

        assert result.status == EXIT_OK
        assert result.out.splitlines()[-1].endswith(
            f"(price rows older than {STALE_AFTER_DAYS} days))"
        )


class TestAnEndpointThePriceDataDoesNotKnow:
    def test_the_files_are_kept_unchecked_for_a_kind_and_the_charge_stays(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint="vendor/unknown/model"))
        rig = make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE)

        result = rig.fetch("toolu_1")

        assert result.status == EXIT_OK
        assert "vendor/unknown/model is not in the price data" in result.err
        assert "no price rule for the endpoint 'vendor/unknown/model'" in result.out
        found = entry_of(ledger)
        assert (found.state, found.verified_usd) == ("verified", None)
        assert charge_of(found) == found.usd_reserved


class TestRetries:
    def test_a_link_that_failed_is_left_for_the_next_run_and_the_good_one_is_kept(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, NEXT_URL, endpoint=VIDEO))
        rig = make_rig(ledger, folder, [EXPIRED, media_reply(CLIP_BODY)], GOOD_PROBE)

        result = rig.fetch("toolu_1")

        assert result.status == EXIT_FAILED
        assert f"failed    {CLIP_URL}" in result.out
        assert "the link has probably expired" in result.out
        assert result.out.splitlines()[-1] == "not verified: 1 file still without a good file"
        found = entry_of(ledger)
        assert found.state == "fetched"
        assert [file["name"] for file in found.files] == ["toolu_1-2.mp4"]
        assert names(folder) == ["toolu_1-2.mp4"]

    def test_the_second_run_fetches_only_what_is_missing_under_the_name_it_would_have_had(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, NEXT_URL, endpoint=VIDEO))
        make_rig(ledger, folder, [EXPIRED, media_reply(CLIP_BODY)], GOOD_PROBE).fetch("toolu_1")
        again = make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE)

        result = again.fetch("toolu_1")

        assert result.status == EXIT_OK
        assert [request.url for request in again.transport.requests] == [CLIP_URL]
        assert names(folder) == ["toolu_1-1.mp4", "toolu_1-2.mp4"]
        assert result.out.splitlines()[0] == "1 file fetched by an earlier run"
        found = entry_of(ledger)
        assert found.state == "verified"
        assert [file["name"] for file in found.files] == ["toolu_1-2.mp4", "toolu_1-1.mp4"]

    def test_a_third_run_is_told_the_call_is_done_and_where_its_files_are(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))
        rig = make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE)
        rig.fetch("toolu_1")
        again = make_rig(ledger, folder, [])

        result = again.fetch("toolu_1")

        assert result.status == EXIT_REFUSED
        assert (
            result.err
            == f"falkit: the call toolu_1 is already verified: {folder / 'toolu_1.mp4'}\n"
        )
        assert again.transport.requests == []

    def test_files_that_are_all_recorded_but_not_priced_are_priced_without_any_download(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        recorded = {
            "path": str(folder / "toolu_1.mp4"),
            "name": "toolu_1.mp4",
            "bytes": 10,
            "sha256": "c" * 64,
            "url": CLIP_URL,
            "probe": CLIP_PROBE.as_record(),
        }
        put_rows(*finished(CLIP_URL, endpoint=VIDEO), event("fetched", files=[recorded]))
        rig = make_rig(ledger, folder, [])

        result = rig.fetch("toolu_1")

        assert result.status == EXIT_OK
        assert result.out == f"1 file fetched by an earlier run\n{PRICED_LINE}\n"
        assert (rig.transport.requests, rig.runner.calls) == ([], [])
        assert entry_of(ledger).state == "verified"

    def test_a_rejected_link_is_fetched_again_when_asked_again(
        self, ledger: Ledger, put_rows: PutRows, folder: Path
    ) -> None:
        put_rows(*finished(CLIP_URL, endpoint=VIDEO))
        make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE).fetch(
            "toolu_1", "--expect-duration", "5"
        )
        again = make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE)

        result = again.fetch("toolu_1", "--expect-duration", "1")

        assert result.status == EXIT_OK
        assert names(folder) == ["toolu_1.mp4", "toolu_1.mp4.rejected"]
        assert encoded(*rows_of(ledger.path)).count(b"fetch_rejected") == 1
        assert kinds(ledger)[-3:] == ["fetched", "verified", "note"]
