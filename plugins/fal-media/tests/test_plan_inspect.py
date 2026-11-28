"""Reading and checking a plan file once: what comes back, and what is opened to do it."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from fal_fetch_docs import audio_stream, probe_document, probed, video_stream
from fal_ledger_docs import PutRows
from fal_media_check_docs import A_PICTURE, ProbeByName, holding
from fal_plan_cli_docs import TODAY, Counting
from fal_plan_docs import (
    FROM_IMAGES,
    PLATE,
    VOICE,
    Call,
    MakeFile,
    loose_schemas,
    plan,
    plate,
    request,
    rows_of,
    shipped_models,
    voice,
    write_plan,
)
from fal_upload_records_docs import FILE_URL, upload_file
from falkit.ledger import Ledger
from falkit.models import Models
from falkit.plan_inspect import Inspected, inspect_plan, status_of
from falkit.plan_sources import PlanSources
from falkit.upload_records import UploadRecords


@pytest.fixture
def models() -> Counting[Models]:
    return Counting(shipped_models)


@pytest.fixture
def ledgers(ledger: Ledger) -> Counting[Ledger]:
    return Counting(lambda: ledger)


@pytest.fixture
def records(upload_records: UploadRecords) -> Counting[UploadRecords]:
    return Counting(lambda: upload_records)


@pytest.fixture
def sources(
    models: Counting[Models], ledgers: Counting[Ledger], records: Counting[UploadRecords]
) -> PlanSources:
    return PlanSources(
        models=models,
        ledger=ledgers,
        schemas=loose_schemas,
        today=lambda: TODAY,
        uploads=records,
        runner=lambda: ProbeByName({}, A_PICTURE),
    )


class TestWhatComesBack:
    def test_a_sound_plan_comes_back_checked_with_the_path_it_was_read_from(
        self, sources: PlanSources, make_file: MakeFile
    ) -> None:
        path = write_plan(make_file, plan(plate()))

        found = inspect_plan(path, sources)

        assert isinstance(found, Inspected)
        assert (found.path, found.review.plan_id, found.review.problems) == (str(path), "demo", ())

    def test_a_plan_with_a_fault_comes_back_with_its_problems(
        self, sources: PlanSources, make_file: MakeFile
    ) -> None:
        path = write_plan(make_file, plan(plate(endpoint="vendor/unknown")))

        found = inspect_plan(path, sources)

        assert found.review.plan is not None
        assert [
            problem.startswith("plate: no price rule") for problem in found.review.problems
        ] == [True]

    def test_a_file_that_is_not_strict_json_is_a_fault_of_the_plan(
        self, sources: PlanSources, make_file: MakeFile
    ) -> None:
        path = make_file("plan.json", '{"requests": NaN}')

        found = inspect_plan(path, sources)

        assert found.review.plan is None
        assert len(found.review.problems) == 1

    def test_the_media_of_the_plan_are_looked_at_with_the_runner_of_the_sources(
        self, sources: PlanSources, make_file: MakeFile
    ) -> None:
        make_file("plate.png", b"picture")
        shot = request(
            id="shot",
            endpoint=FROM_IMAGES,
            input={"duration": "4", "image_urls": ["@file:plate.png"]},
        )
        path = write_plan(make_file, plan(shot))

        found = inspect_plan(path, sources)

        assert found.review.problems == ()
        assert found.review.notes != ()

    def test_a_lip_sync_of_local_files_is_priced_by_the_seconds_ffprobe_reads(
        self, models: Counting[Models], make_file: MakeFile
    ) -> None:
        make_file("take.mp4", b"video")
        make_file("line.wav", b"sound")
        clip = probed(probe_document([video_stream(), audio_stream()], duration="5.000000"))
        line = probed(probe_document([audio_stream()], duration="4.000000"))
        sources = PlanSources(
            models=models,
            schemas=loose_schemas,
            today=lambda: TODAY,
            runner=lambda: ProbeByName({"take.mp4": clip, "line.wav": line}),
        )
        lips = request(
            id="lips",
            kind="video",
            endpoint="fal-ai/sync-lipsync/v2/pro",
            input={"video_url": "@file:take.mp4", "audio_url": "@file:line.wav"},
        )
        path = write_plan(make_file, plan(lips))

        found = inspect_plan(path, sources)

        assert found.review.problems == ()

    @pytest.mark.parametrize(
        ("today", "has_stale_rows"),
        [(TODAY, False), (date(2027, 6, 1), True)],
        ids=["prices checked lately", "prices checked long ago"],
    )
    def test_the_estimator_judges_the_age_of_prices_by_the_calendar_of_the_sources(
        self, models: Counting[Models], make_file: MakeFile, today: date, has_stale_rows: bool
    ) -> None:
        dated = PlanSources(models=models, schemas=loose_schemas, today=lambda: today)
        path = write_plan(make_file, plan(plate()))

        found = inspect_plan(path, dated)

        estimate = found.estimator.estimate(PLATE, {"prompt": "x"})
        assert bool(estimate.stale) is has_stale_rows


class TestWhatIsOpened:
    def test_only_the_prices_are_opened_by_a_plan_without_local_media(
        self,
        sources: PlanSources,
        models: Counting[Models],
        ledgers: Counting[Ledger],
        records: Counting[UploadRecords],
        make_file: MakeFile,
    ) -> None:
        inspect_plan(write_plan(make_file, plan(plate())), sources)

        assert (models.calls, ledgers.calls, records.calls) == (1, 0, 0)

    def test_a_plan_file_that_is_not_there_fails_before_anything_is_opened(
        self,
        sources: PlanSources,
        models: Counting[Models],
        ledgers: Counting[Ledger],
        tmp_path: Path,
    ) -> None:
        with pytest.raises(FileNotFoundError):
            inspect_plan(tmp_path / "nowhere.json", sources)

        assert (models.calls, ledgers.calls) == (0, 0)


class TestWhatItIsGiven:
    def test_the_path_must_be_a_path(self, sources: PlanSources) -> None:
        with pytest.raises(ValueError, match=r"^path must be a Path"):
            inspect_plan("plan.json", sources)  # type: ignore[arg-type]

    def test_the_sources_must_be_plan_sources(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match=r"^sources must be PlanSources"):
            inspect_plan(tmp_path / "plan.json", object())  # type: ignore[arg-type]


def damage(records: UploadRecords) -> None:
    records.path.parent.mkdir(parents=True, exist_ok=True)
    records.path.write_bytes(b"this line is no record\nnor is this one\n")


class TestTheStatusOfAnInspectedPlan:
    @pytest.fixture
    def film(self, make_file: MakeFile) -> Path:
        make_file("plate.png", b"picture")
        return write_plan(make_file, plan(holding(image_urls=["@file:plate.png"])))

    def test_a_form_whose_file_went_up_stands_for_the_address_of_the_upload(
        self, sources: PlanSources, upload_records: UploadRecords, film: Path
    ) -> None:
        upload_file(upload_records, film.parent / "plate.png")

        step = status_of(inspect_plan(film, sources), sources).steps[0]

        assert (dict(step.media), step.unrecorded) == ({"@file:plate.png": FILE_URL}, ())

    def test_a_form_whose_file_did_not_go_up_is_named_as_unrecorded(
        self, sources: PlanSources, film: Path
    ) -> None:
        step = status_of(inspect_plan(film, sources), sources).steps[0]

        assert (dict(step.media), step.unrecorded) == ({}, ("@file:plate.png",))

    def test_the_faults_the_checks_found_travel_with_the_status(
        self, sources: PlanSources, make_file: MakeFile
    ) -> None:
        path = write_plan(make_file, plan(holding(image_urls=["@file:gone.png"])))

        status = status_of(inspect_plan(path, sources), sources)

        assert list(status.input_problems) == ["shot"]

    def test_a_fetched_reference_voice_too_short_for_the_endpoint_is_a_fault_of_the_shot(
        self, sources: PlanSources, make_file: MakeFile, put_rows: PutRows
    ) -> None:
        shot = request(
            id="shot",
            endpoint="minimax/h3/reference-to-video",
            input={"prompt": "she answers", "reference_audio_urls": ["@ref:voice"]},
            depends_on=["voice"],
        )
        path = write_plan(make_file, plan(voice(), shot))
        put_rows(*rows_of(Call("t1", VOICE, {"text": "Good morning"}, probe={"duration_s": 1.5})))

        status = status_of(inspect_plan(path, sources), sources)

        assert any("lasts 1.500 s" in each for each in status.input_problems["shot"])

    def test_records_with_a_line_that_cannot_be_read_are_flagged(
        self, sources: PlanSources, upload_records: UploadRecords, film: Path
    ) -> None:
        damage(upload_records)

        assert not status_of(inspect_plan(film, sources), sources).uploads_intact

    def test_a_plan_without_local_media_leaves_the_records_unopened(
        self, sources: PlanSources, records: Counting[UploadRecords], make_file: MakeFile
    ) -> None:
        path = write_plan(make_file, plan(plate()))

        status = status_of(inspect_plan(path, sources), sources)

        assert (status.uploads_intact, records.calls) == (True, 0)

    def test_a_plan_that_could_not_be_read_has_no_status(
        self, sources: PlanSources, make_file: MakeFile
    ) -> None:
        unreadable = inspect_plan(make_file("plan.json", '{"requests": NaN}'), sources)

        with pytest.raises(ValueError, match=r"could not be read"):
            status_of(unreadable, sources)

    def test_the_arguments_must_be_what_they_are_named(
        self, sources: PlanSources, film: Path
    ) -> None:
        with pytest.raises(ValueError, match=r"^what must be Inspected"):
            status_of(object(), sources)  # type: ignore[arg-type]
        with pytest.raises(ValueError, match=r"^sources must be PlanSources"):
            status_of(inspect_plan(film, sources), object())  # type: ignore[arg-type]
