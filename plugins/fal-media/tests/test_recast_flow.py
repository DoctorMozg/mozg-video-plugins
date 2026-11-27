"""The plan that `falkit recast` writes, run through the commands that come after it."""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fal_plan_cli_docs import run
from fal_plan_docs import Call, rows_of, shipped_estimator
from fal_recast_docs import REQUEST, Rig, Try
from fal_upload_records_docs import an_upload
from falkit.cli import build_parser, execute
from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_PENDING
from falkit.estimate_cli import EstimateCommand
from falkit.fetch_step import StepFinder
from falkit.ledger import Ledger
from falkit.media_files import sha256_of
from falkit.plan_cli import PlanCommand
from falkit.recast_take import RECAST_ENDPOINT
from falkit.schemas import PinnedSchemas
from falkit.upload_records import FileOrigin, UploadRecords

MakeRig = Callable[..., Rig]
RECAST_ID = f"{REQUEST}-recast"
TAKE_URL = "https://v3.fal.media/files/zebra/take.mp4"
PHOTO_URL = "https://v3.fal.media/files/lion/face.jpg"


@pytest.fixture
def rig(make_rig: MakeRig) -> Rig:
    rig = make_rig(tries=(Try(seconds=10.0),))
    assert rig.recast().status == EXIT_OK
    return rig


@pytest.fixture
def new_plan(rig: Rig) -> str:
    return str(rig.film.folder / "recast.json")


def upload(records: UploadRecords, path: Path, url: str, seconds: float | None = None) -> None:
    digest = sha256_of(path)[0]
    records.add_upload(an_upload(FileOrigin(str(path), digest), url, path.name, 1, seconds))


def uploaded(rig: Rig, records: UploadRecords) -> None:
    upload(records, rig.film.takes[1], TAKE_URL, 10.0)
    upload(records, rig.film.photo, PHOTO_URL)


def offered(rig: Rig, new_plan: str) -> dict[str, Any]:
    result = run(PlanCommand(rig.sources), "next", new_plan, "--json")
    document = json.loads(result.out)
    assert document["verdict"] == "offer", result.out
    request: dict[str, Any] = document["request"]
    return request


class TestPlanCheck:
    def test_the_new_plan_passes_the_checks_on_the_pinned_schemas(
        self, rig: Rig, new_plan: str
    ) -> None:
        result = run(PlanCommand(rig.sources), "check", new_plan)

        assert result.status == EXIT_OK
        assert ": ok, 1 request(s)" in result.out

    def test_the_new_plan_says_that_it_uploads_local_media(self, rig: Rig, new_plan: str) -> None:
        assert "uploads local media" in run(PlanCommand(rig.sources), "check", new_plan).out

    def test_the_input_is_checked_against_the_schema_of_the_recast_endpoint(
        self, rig: Rig, new_plan: str
    ) -> None:
        path = Path(new_plan)
        document = json.loads(path.read_text())
        document["requests"][0]["input"]["resolution"] = "480P"
        path.write_text(json.dumps(document))

        result = run(PlanCommand(rig.sources), "check", new_plan)

        assert result.status == EXIT_FAILED
        assert "resolution" in result.out

    def test_a_take_that_went_missing_after_the_plan_was_written_is_a_problem(
        self, rig: Rig, new_plan: str
    ) -> None:
        rig.film.takes[1].unlink()

        result = run(PlanCommand(rig.sources), "check", new_plan)

        assert result.status == EXIT_FAILED
        assert "does not exist" in result.out


class TestEstimate:
    @staticmethod
    def estimate(new_plan: str) -> str:
        command = EstimateCommand(shipped_estimator)
        args = build_parser([command]).parse_args(["estimate", "--plan", new_plan])
        out, err = io.StringIO(), io.StringIO()
        assert execute(command, args, out, err) == EXIT_OK
        return out.getvalue()

    def test_the_plan_is_priced_and_the_limit_is_counted_before_the_upload(
        self, new_plan: str
    ) -> None:
        out = self.estimate(new_plan)

        assert RECAST_ENDPOINT in out
        assert "30 s x $0.45 per second (1080P) = $13.50" in out


class TestNext:
    def test_the_request_waits_for_the_uploads_of_the_take_and_the_photo(
        self, rig: Rig, new_plan: str
    ) -> None:
        result = run(PlanCommand(rig.sources), "next", new_plan, "--json")

        assert result.status == EXIT_PENDING
        reason = json.loads(result.out)["standings"][0]["reason"]
        assert "s09-t1.mp4" in reason
        assert "face.jpg" in reason

    def test_once_uploaded_it_is_offered_with_the_addresses_in_place_of_the_forms(
        self, rig: Rig, new_plan: str, upload_records: UploadRecords
    ) -> None:
        uploaded(rig, upload_records)

        request = offered(rig, new_plan)

        assert request["id"] == RECAST_ID
        assert request["endpoint"] == RECAST_ENDPOINT
        assert request["input"]["video_url"] == TAKE_URL
        assert request["input"]["reference_image_urls"] == [PHOTO_URL]
        assert request["input"]["resolution"] == "1080P"

    def test_the_offer_is_priced_for_the_seconds_measured_at_the_upload(
        self, rig: Rig, new_plan: str, upload_records: UploadRecords
    ) -> None:
        uploaded(rig, upload_records)

        estimate = offered(rig, new_plan)["estimate"]

        assert estimate["expected_usd"] == pytest.approx(4.5)
        assert "source video: 10 s, measured" in estimate["lines"]

    def test_a_take_uploaded_without_a_measured_length_is_priced_at_the_limit(
        self, rig: Rig, new_plan: str, upload_records: UploadRecords
    ) -> None:
        upload(upload_records, rig.film.takes[1], TAKE_URL)
        upload(upload_records, rig.film.photo, PHOTO_URL)

        assert offered(rig, new_plan)["estimate"]["expected_usd"] == pytest.approx(13.5)

    def test_the_offered_input_never_holds_the_safety_checker(
        self, rig: Rig, new_plan: str, upload_records: UploadRecords
    ) -> None:
        uploaded(rig, upload_records)

        assert "enable_safety_checker" not in offered(rig, new_plan)["input"]


@pytest.mark.usefixtures("sent")
class TestAfterTheCall:
    @pytest.fixture
    def sent(
        self, rig: Rig, new_plan: str, upload_records: UploadRecords, put_rows: Callable[..., None]
    ) -> dict[str, Any]:
        uploaded(rig, upload_records)
        request = offered(rig, new_plan)
        put_rows(*rows_of(Call("r1", RECAST_ENDPOINT, request["input"], state="completed")))
        return request

    def test_the_status_of_the_new_plan_finds_the_call(self, rig: Rig, new_plan: str) -> None:
        result = run(PlanCommand(rig.sources), "status", new_plan, "--json")

        states = [(row["id"], row["state"]) for row in json.loads(result.out)["requests"]]
        assert states == [(RECAST_ID, "completed")]

    def test_the_fetch_puts_the_result_beside_the_take_under_a_name_of_its_own(
        self, rig: Rig, new_plan: str, ledger: Ledger, upload_records: UploadRecords
    ) -> None:
        finder = StepFinder(lambda: ledger, PinnedSchemas, lambda: upload_records)

        call = finder.find(Path(new_plan), RECAST_ID).chosen

        assert call.folder == rig.film.root / "media/takes/s09"
        assert call.stem_in(call.folder) == f"{RECAST_ID}-t1"
        assert call.tool_use_id == "r1"

    def test_the_original_plan_does_not_claim_the_recast_call(self, rig: Rig) -> None:
        result = run(PlanCommand(rig.sources), "status", str(rig.film.plan), "--json")

        document = json.loads(result.out)
        assert [call["tool_use_id"] for call in document["ad_hoc"]] == ["r1"]
