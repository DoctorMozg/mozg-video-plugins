"""`falkit fetch --plan PLAN --step ID`: the call and the promises of one request of a plan."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fal_fetch_docs import (
    CLIP_BODY,
    CLIP_URL,
    GOOD_PROBE,
    media_reply,
    names,
    probe_document,
    probed,
)
from fal_fetch_plan_docs import made_as_offered, plan_rig
from fal_fetch_run_docs import Rig
from fal_ledger_docs import PutRows, entry_of
from fal_plan_cli_docs import PLATE_DONE, Counting
from fal_plan_docs import (
    CLIP,
    CLIP_A1,
    CLIP_A2,
    FROM_IMAGES,
    Call,
    MakeFile,
    plan,
    request,
    rows_of,
    shot_payload,
    vertical_plan,
    write_plan,
)
from fal_upload_records_docs import FILE_URL, upload_file
from falkit.command import EXIT_OK, EXIT_PENDING, EXIT_REFUSED, EXIT_USAGE
from falkit.ledger import Ledger
from falkit.schemas import PinnedSchemas
from falkit.upload_records import UploadRecords

H3_CLIP = "minimax/h3-max/text-to-video"
H3_INPUT = {"prompt": "a quiet street", "prompt_expansion_mode": "disabled", "duration": 4}
MATCHING_THE_FILE = {"has_audio": True, "width": 128, "height": 72}
LONGER_THAN_THE_FILE = {"duration_s": 4}


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "out"


@pytest.fixture
def rig(ledger: Ledger, folder: Path) -> Rig:
    """The command on one downloadable clip that ffprobe reads as one second, 128x72, with sound."""
    return plan_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE)


def ledger_bytes(ledger: Ledger) -> bytes:
    """The ledger file as it is now; a ledger that was never written is empty."""
    return ledger.path.read_bytes() if ledger.path.exists() else b""


def clip_plan(make_file: MakeFile, **expect: object) -> Path:
    """A plan of one video request, `clip`, that promises what the arguments say."""
    return write_plan(make_file, plan(request(expect=expect)))


class TestTheCallOfARequest:
    def test_the_call_that_stands_for_the_request_is_fetched(
        self, rig: Rig, put_rows: PutRows, make_file: MakeFile, folder: Path
    ) -> None:
        path = clip_plan(make_file, **MATCHING_THE_FILE)
        put_rows(*Call("toolu_clip", CLIP, CLIP_A1, "completed", url=CLIP_URL).rows())

        result = rig.fetch("--plan", str(path), "--step", "clip")

        assert result.status == EXIT_OK
        assert result.err == ""
        assert names(folder) == ["toolu_clip.mp4"]

    def test_a_request_with_a_local_file_is_found_through_the_upload_of_the_file(
        self,
        ledger: Ledger,
        folder: Path,
        put_rows: PutRows,
        make_file: MakeFile,
        upload_records: UploadRecords,
    ) -> None:
        make_file("film/plate.png", b"the plate")
        shot = request(
            id="shot",
            endpoint=FROM_IMAGES,
            input={"duration": "4", "image_urls": ["@file:plate.png"]},
        )
        path = write_plan(make_file, plan(shot), "film/plan.json")
        upload_file(upload_records, path.parent / "plate.png", FILE_URL)
        put_rows(*Call("toolu_shot", FROM_IMAGES, shot_payload(FILE_URL), "completed").rows())
        reply = media_reply(CLIP_BODY)
        rig = plan_rig(ledger, folder, [reply], GOOD_PROBE, uploads=lambda: upload_records)

        result = rig.fetch("--plan", str(path), "--step", "shot", "--json")

        assert json.loads(result.out)["call"] == "toolu_shot"

    def test_the_call_is_recorded_as_for_any_other_fetch(
        self, rig: Rig, ledger: Ledger, put_rows: PutRows, make_file: MakeFile
    ) -> None:
        path = clip_plan(make_file, **MATCHING_THE_FILE)
        put_rows(*Call("toolu_clip", CLIP, CLIP_A1, "completed", url=CLIP_URL).rows())

        rig.fetch("--plan", str(path), "--step", "clip")

        assert entry_of(ledger.snapshot(), "toolu_clip").state == "verified"

    def test_the_json_report_names_the_call(
        self, rig: Rig, put_rows: PutRows, make_file: MakeFile
    ) -> None:
        path = clip_plan(make_file, **MATCHING_THE_FILE)
        put_rows(*Call("toolu_clip", CLIP, CLIP_A1, "completed", url=CLIP_URL).rows())

        result = rig.fetch("--plan", str(path), "--step", "clip", "--json")

        assert json.loads(result.out)["call"] == "toolu_clip"

    def test_the_name_asked_for_is_used(
        self, rig: Rig, put_rows: PutRows, make_file: MakeFile, folder: Path
    ) -> None:
        path = clip_plan(make_file, **MATCHING_THE_FILE)
        put_rows(*Call("toolu_clip", CLIP, CLIP_A1, "completed", url=CLIP_URL).rows())

        rig.fetch("--plan", str(path), "--step", "clip", "--name", "shot_03")

        assert names(folder) == ["shot_03.mp4"]

    def test_of_several_takes_the_one_with_a_result_stands_for_the_request(
        self, rig: Rig, put_rows: PutRows, make_file: MakeFile
    ) -> None:
        path = clip_plan(make_file, **MATCHING_THE_FILE)
        put_rows(*Call("toolu_first", CLIP, CLIP_A1, "failed").rows())
        put_rows(*Call("toolu_second", CLIP, CLIP_A2, "completed", url=CLIP_URL).rows())

        result = rig.fetch("--plan", str(path), "--step", "clip", "--json")

        assert json.loads(result.out)["call"] == "toolu_second"


class TestWhatTheRequestPromised:
    def test_the_files_are_checked_against_the_expect_of_the_request(
        self, rig: Rig, put_rows: PutRows, make_file: MakeFile, folder: Path
    ) -> None:
        path = clip_plan(make_file, **LONGER_THAN_THE_FILE)
        put_rows(*Call("toolu_clip", CLIP, CLIP_A1, "completed", url=CLIP_URL).rows())

        result = rig.fetch("--plan", str(path), "--step", "clip")

        assert result.status == EXIT_REFUSED
        assert "the plan expects 4 s" in result.out
        assert "toolu_clip.mp4" not in names(folder)

    def test_a_request_that_promises_nothing_accepts_any_file_that_plays(
        self, rig: Rig, put_rows: PutRows, make_file: MakeFile
    ) -> None:
        path = clip_plan(make_file)
        put_rows(*Call("toolu_clip", CLIP, CLIP_A1, "completed", url=CLIP_URL).rows())

        assert rig.fetch("--plan", str(path), "--step", "clip").status == EXIT_OK

    @pytest.mark.parametrize(
        "option", [("--expect-duration", "1"), ("--expect-width", "128"), ("--expect-audio", "yes")]
    )
    def test_the_expect_options_are_refused_beside_a_plan(
        self, rig: Rig, put_rows: PutRows, make_file: MakeFile, option: tuple[str, str]
    ) -> None:
        path = clip_plan(make_file)
        put_rows(*Call("toolu_clip", CLIP, CLIP_A1, "completed", url=CLIP_URL).rows())

        result = rig.fetch("--plan", str(path), "--step", "clip", *option)

        assert result.status == EXIT_USAGE
        assert "cannot be combined with --plan" in result.err


class TestAnH3ClipThatRunsOver:
    """fal says H3 Max output can run 0.7 s over the length asked; the price data carries it."""

    def rig_of(self, ledger: Ledger, folder: Path, seconds: float) -> Rig:
        clip = probed(probe_document(duration=f"{seconds:.6f}"))
        return plan_rig(ledger, folder, [media_reply(CLIP_BODY)], clip)

    def h3_plan(self, make_file: MakeFile) -> Path:
        return write_plan(
            make_file,
            plan(request(endpoint=H3_CLIP, input=H3_INPUT, expect={"duration_s": 4})),
        )

    @pytest.mark.parametrize("seconds", [4.0, 4.5, 4.7])
    def test_a_clip_up_to_seven_tenths_of_a_second_longer_than_planned_is_kept(
        self, ledger: Ledger, put_rows: PutRows, make_file: MakeFile, folder: Path, seconds: float
    ) -> None:
        path = self.h3_plan(make_file)
        put_rows(*made_as_offered(ledger, path, "clip", "toolu_clip").rows())

        result = self.rig_of(ledger, folder, seconds).fetch("--plan", str(path), "--step", "clip")

        assert result.status == EXIT_OK
        assert names(folder) == ["toolu_clip.mp4"]

    @pytest.mark.parametrize("seconds", [4.71, 5.5])
    def test_a_clip_longer_than_that_is_set_aside(
        self, ledger: Ledger, put_rows: PutRows, make_file: MakeFile, folder: Path, seconds: float
    ) -> None:
        path = self.h3_plan(make_file)
        put_rows(*made_as_offered(ledger, path, "clip", "toolu_clip").rows())

        result = self.rig_of(ledger, folder, seconds).fetch("--plan", str(path), "--step", "clip")

        assert result.status == EXIT_REFUSED
        assert "or up to 0.7 s longer" in result.out
        assert names(folder) == ["toolu_clip.mp4.rejected"]

    def test_a_clip_shorter_than_planned_is_set_aside_as_before(
        self, ledger: Ledger, put_rows: PutRows, make_file: MakeFile, folder: Path
    ) -> None:
        path = self.h3_plan(make_file)
        put_rows(*made_as_offered(ledger, path, "clip", "toolu_clip").rows())

        result = self.rig_of(ledger, folder, 3.4).fetch("--plan", str(path), "--step", "clip")

        assert result.status == EXIT_REFUSED
        assert names(folder) == ["toolu_clip.mp4.rejected"]

    def test_a_seedance_clip_gets_no_extra_length(
        self, ledger: Ledger, put_rows: PutRows, make_file: MakeFile, folder: Path
    ) -> None:
        path = clip_plan(make_file, **LONGER_THAN_THE_FILE)
        put_rows(*Call("toolu_clip", CLIP, CLIP_A1, "completed", url=CLIP_URL).rows())

        result = self.rig_of(ledger, folder, 4.7).fetch("--plan", str(path), "--step", "clip")

        assert result.status == EXIT_REFUSED
        assert "(at most 0.50 s apart)" in result.out


class TestADefaultTheSchemaLeavesOut:
    @pytest.fixture
    def vertical(self, make_file: MakeFile) -> Path:
        return write_plan(make_file, vertical_plan())

    @pytest.mark.parametrize("step", ["shot", "wide"])
    def test_the_call_made_with_the_input_that_plan_next_offered_is_found(
        self,
        rig: Rig,
        ledger: Ledger,
        put_rows: PutRows,
        vertical: Path,
        folder: Path,
        step: str,
    ) -> None:
        put_rows(*rows_of(PLATE_DONE))
        made = made_as_offered(ledger, vertical, step, f"toolu_{step}")
        put_rows(*made.rows())

        result = rig.fetch("--plan", str(vertical), "--step", step)

        assert result.status == EXIT_OK
        assert names(folder) == [f"toolu_{step}.mp4"]

    def test_the_clip_made_from_an_image_was_offered_without_the_ratio_of_the_plan(
        self, ledger: Ledger, put_rows: PutRows, vertical: Path
    ) -> None:
        put_rows(*rows_of(PLATE_DONE))

        made = made_as_offered(ledger, vertical, "shot", "toolu_shot")

        assert "aspect_ratio" not in made.payload


class TestARequestWithoutAFinishedCall:
    def test_a_request_that_was_never_sent_has_nothing_to_fetch(
        self, rig: Rig, ledger: Ledger, make_file: MakeFile, folder: Path
    ) -> None:
        path = clip_plan(make_file)
        before = ledger_bytes(ledger)

        result = rig.fetch("--plan", str(path), "--step", "clip")

        assert result.status == EXIT_REFUSED
        assert result.err == (
            "falkit: the request 'clip' has no call in the ledger yet, so there is "
            "nothing to fetch\n"
        )
        assert ledger_bytes(ledger) == before
        assert not folder.exists()

    def test_a_call_made_with_another_input_is_pointed_out(
        self, rig: Rig, put_rows: PutRows, make_file: MakeFile
    ) -> None:
        path = clip_plan(make_file)
        edited = {"duration": "6", "end_user_id": "clip-a1"}
        put_rows(*Call("toolu_old", CLIP, edited, "completed", url=CLIP_URL).rows())

        result = rig.fetch("--plan", str(path), "--step", "clip")

        assert result.status == EXIT_REFUSED
        assert "made with another input" in result.err
        assert "falkit plan status" in result.err

    def test_a_call_that_failed_made_no_file(
        self, rig: Rig, put_rows: PutRows, make_file: MakeFile
    ) -> None:
        path = clip_plan(make_file)
        put_rows(*Call("toolu_clip", CLIP, CLIP_A1, "failed").rows())

        result = rig.fetch("--plan", str(path), "--step", "clip")

        assert result.status == EXIT_REFUSED
        assert "ended as failed and made no file" in result.err

    def test_a_call_still_out_says_to_try_again_later(
        self, rig: Rig, put_rows: PutRows, make_file: MakeFile
    ) -> None:
        path = clip_plan(make_file)
        put_rows(*Call("toolu_clip", CLIP, CLIP_A1, "pending").rows())

        result = rig.fetch("--plan", str(path), "--step", "clip")

        assert result.status == EXIT_PENDING
        assert "it has no result yet" in result.err

    def test_a_call_that_is_already_verified_is_not_fetched_twice(
        self, rig: Rig, put_rows: PutRows, make_file: MakeFile
    ) -> None:
        path = clip_plan(make_file)
        put_rows(*Call("toolu_clip", CLIP, CLIP_A1, "verified", url=CLIP_URL).rows())

        result = rig.fetch("--plan", str(path), "--step", "clip")

        assert result.status == EXIT_REFUSED
        assert "already verified" in result.err

    def test_an_id_the_plan_does_not_have_lists_the_ids_it_has(
        self, rig: Rig, ledger: Ledger, make_file: MakeFile, folder: Path
    ) -> None:
        path = clip_plan(make_file)
        before = ledger_bytes(ledger)

        result = rig.fetch("--plan", str(path), "--step", "nope")

        assert result.status == EXIT_USAGE
        assert result.err == (
            "falkit: the plan 'demo' has no request 'nope'; its requests are clip\n"
        )
        assert ledger_bytes(ledger) == before
        assert not folder.exists()


class TestTheOptions:
    def test_a_plan_without_a_step_is_refused(self, rig: Rig, make_file: MakeFile) -> None:
        result = rig.fetch("--plan", str(clip_plan(make_file)))

        assert result.status == EXIT_USAGE
        assert "--plan needs --step" in result.err

    def test_a_step_without_a_plan_is_refused(self, rig: Rig, put_rows: PutRows) -> None:
        put_rows(*Call("toolu_clip", CLIP, CLIP_A1, "completed", url=CLIP_URL).rows())

        result = rig.fetch("toolu_clip", "--step", "clip")

        assert result.status == EXIT_USAGE
        assert "--step goes with --plan" in result.err

    @pytest.mark.parametrize("beside", [["toolu_1"], ["--url", CLIP_URL]])
    def test_a_plan_does_not_go_with_a_call_or_a_link(
        self,
        rig: Rig,
        make_file: MakeFile,
        capsys: pytest.CaptureFixture[str],
        beside: list[str],
    ) -> None:
        with pytest.raises(SystemExit) as caught:
            rig.fetch("--plan", str(clip_plan(make_file)), "--step", "clip", *beside)

        assert caught.value.code == EXIT_USAGE
        assert "not allowed with argument" in capsys.readouterr().err

    def test_a_plan_file_that_is_not_there_is_a_usage_error(self, rig: Rig, tmp_path: Path) -> None:
        result = rig.fetch("--plan", str(tmp_path / "missing.json"), "--step", "clip")

        assert result.status == EXIT_USAGE
        assert "missing.json" in result.err

    def test_a_plan_that_breaks_the_contract_is_a_usage_error_with_its_first_fault(
        self, rig: Rig, make_file: MakeFile
    ) -> None:
        path = write_plan(make_file, {"contract_version": "0.1.0", "plan_id": "demo"})

        result = rig.fetch("--plan", str(path), "--step", "clip")

        assert result.status == EXIT_USAGE
        assert result.err.startswith(f"falkit: plan {path}: ")

    def test_nothing_is_opened_when_an_option_is_wrong(
        self, ledger: Ledger, folder: Path, make_file: MakeFile
    ) -> None:
        schemas = Counting(PinnedSchemas)
        rig = plan_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE, schemas=schemas)

        rig.fetch("--plan", str(clip_plan(make_file)))

        assert schemas.calls == 0

    def test_the_schemas_are_read_once_for_a_run(
        self, ledger: Ledger, folder: Path, put_rows: PutRows, make_file: MakeFile
    ) -> None:
        schemas = Counting(PinnedSchemas)
        rig = plan_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE, schemas=schemas)
        put_rows(*Call("toolu_clip", CLIP, CLIP_A1, "completed", url=CLIP_URL).rows())

        rig.fetch("--plan", str(clip_plan(make_file)), "--step", "clip")

        assert schemas.calls == 1
