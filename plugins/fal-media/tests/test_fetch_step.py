"""The call of one request of a plan: found with the matching of the plan commands."""

from __future__ import annotations

import logging
import re
from pathlib import Path

import pytest
from fal_fetch_docs import CLIP_URL
from fal_fetch_plan_docs import film_of, film_plan
from fal_ledger_docs import PutRows
from fal_plan_cli_docs import Counting
from fal_plan_docs import (
    CLIP,
    CLIP_A1,
    CLIP_A2,
    FROM_IMAGES,
    PLATE,
    Call,
    MakeFile,
    plan,
    plate,
    request,
    shot_payload,
    write_plan,
)
from fal_upload_records_docs import FILE_URL, upload_file
from falkit.expect import Expect
from falkit.fetch_record import NotFetchableError
from falkit.fetch_step import StepFinder
from falkit.ledger import Ledger
from falkit.plan_loader import PlanReadError
from falkit.schemas import PinnedSchemas
from falkit.upload_records import UploadRecords


def finder_log(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == "falkit.fetch_step"]


@pytest.fixture
def finder(ledger: Ledger) -> StepFinder:
    return StepFinder(lambda: ledger, PinnedSchemas)


@pytest.fixture
def clip_file(make_file: MakeFile) -> Path:
    """A plan of one request, `clip`, that promises a length and a picture size."""
    promised = {"duration_s": 4, "width": 1280, "height": 720}
    return write_plan(make_file, plan(request(expect=promised)))


class TestFinding:
    def test_the_call_and_the_promises_of_the_request_are_returned(
        self, finder: StepFinder, put_rows: PutRows, clip_file: Path
    ) -> None:
        put_rows(*Call("toolu_clip", CLIP, CLIP_A1, "completed", url=CLIP_URL).rows())

        found = finder.find(clip_file, "clip").chosen

        assert (found.tool_use_id, found.expect, found.step_id) == (
            "toolu_clip",
            Expect(duration_s=4, width=1280, height=720),
            "clip",
        )

    def test_the_calls_of_an_earlier_plan_with_the_same_request_id_are_not_this_plans(
        self, finder: StepFinder, put_rows: PutRows, clip_file: Path
    ) -> None:
        earlier = {"duration": "9", "end_user_id": "clip-a1"}
        put_rows(*Call("toolu_old", CLIP, earlier, "completed", url=CLIP_URL, legacy=True).rows())
        put_rows(*Call("toolu_new", CLIP, CLIP_A1, "completed", url=CLIP_URL).rows())

        found = finder.find(clip_file, "clip")

        assert [call.tool_use_id for call in found.calls] == ["toolu_new"]

    def test_a_request_that_promises_nothing_has_an_empty_expect(
        self, finder: StepFinder, put_rows: PutRows, make_file: MakeFile
    ) -> None:
        put_rows(*Call("toolu_clip", CLIP, CLIP_A1, "completed", url=CLIP_URL).rows())

        found = finder.find(write_plan(make_file, plan(request())), "clip").chosen

        assert found.expect == Expect()

    def test_a_finished_take_stands_for_the_request_over_one_that_failed(
        self, finder: StepFinder, put_rows: PutRows, clip_file: Path
    ) -> None:
        put_rows(*Call("toolu_second", CLIP, CLIP_A2, "completed", url=CLIP_URL).rows())
        put_rows(*Call("toolu_first", CLIP, CLIP_A1, "failed").rows())

        assert finder.find(clip_file, "clip").chosen.tool_use_id == "toolu_second"

    def test_a_verified_take_stands_for_the_request_over_one_that_waits_for_its_fetch(
        self, finder: StepFinder, put_rows: PutRows, clip_file: Path
    ) -> None:
        put_rows(*Call("toolu_first", CLIP, CLIP_A1, "verified", url=CLIP_URL).rows())
        put_rows(*Call("toolu_second", CLIP, CLIP_A2, "completed", url=CLIP_URL).rows())

        assert finder.find(clip_file, "clip").chosen.tool_use_id == "toolu_first"

    def test_a_call_of_another_request_with_the_same_input_is_not_taken(
        self, finder: StepFinder, put_rows: PutRows, make_file: MakeFile
    ) -> None:
        two = write_plan(make_file, plan(request(id="first"), request(id="second")))
        put_rows(*Call("toolu_one", CLIP, {"duration": "4", "end_user_id": "first-a1"}).rows())

        with pytest.raises(NotFetchableError, match=r"the request 'second' has no call"):
            finder.find(two, "second")


class TestWhereTheFilesOfARequestGo:
    @pytest.fixture
    def film_file(self, make_file: MakeFile) -> Path:
        """A plan of one clip, `clip`, whose files go to media/takes/clip of the film."""
        return film_plan(make_file, request(out="media/takes/clip"))

    def test_the_folder_is_the_one_the_plan_names_from_the_folder_of_the_film(
        self, finder: StepFinder, put_rows: PutRows, film_file: Path
    ) -> None:
        put_rows(*Call("toolu_clip", CLIP, CLIP_A1, "completed", url=CLIP_URL).rows())

        found = finder.find(film_file, "clip").chosen

        assert found.folder == film_of(film_file) / "media" / "takes" / "clip"

    def test_a_plan_without_a_film_folder_names_no_folder(
        self, finder: StepFinder, put_rows: PutRows, clip_file: Path
    ) -> None:
        put_rows(*Call("toolu_clip", CLIP, CLIP_A1, "completed", url=CLIP_URL).rows())

        assert finder.find(clip_file, "clip").chosen.folder is None

    def test_a_request_without_an_out_names_no_folder(
        self, finder: StepFinder, put_rows: PutRows, make_file: MakeFile
    ) -> None:
        put_rows(*Call("toolu_clip", CLIP, CLIP_A1, "completed", url=CLIP_URL).rows())

        found = finder.find(film_plan(make_file, request()), "clip").chosen

        assert found.folder is None

    def test_the_first_call_of_a_request_is_the_first_try(
        self, finder: StepFinder, put_rows: PutRows, film_file: Path
    ) -> None:
        put_rows(*Call("toolu_clip", CLIP, CLIP_A1, "completed", url=CLIP_URL).rows())

        found = finder.find(film_file, "clip").chosen

        assert found.stem_in(found.folder or film_file) == "clip-t1"

    def test_a_call_that_the_hook_refused_still_counts_as_a_try(
        self, finder: StepFinder, put_rows: PutRows, film_file: Path
    ) -> None:
        put_rows(*Call("toolu_first", CLIP, CLIP_A1, "refused", started=100.0).rows())
        put_rows(*Call("toolu_second", CLIP, CLIP_A2, "completed", started=200.0).rows())

        found = finder.find(film_file, "clip").chosen

        assert (found.tool_use_id, found.rank) == ("toolu_second", 2)

    def test_a_failed_call_counts_as_a_try_too(
        self, finder: StepFinder, put_rows: PutRows, film_file: Path
    ) -> None:
        put_rows(*Call("toolu_first", CLIP, CLIP_A1, "failed", started=100.0).rows())
        put_rows(*Call("toolu_second", CLIP, CLIP_A2, "failed", started=200.0).rows())
        third = {**CLIP_A1, "end_user_id": "clip-a3"}
        put_rows(*Call("toolu_third", CLIP, third, "completed", started=300.0).rows())

        assert finder.find(film_file, "clip").chosen.rank == 3

    def test_the_order_is_the_order_the_calls_began_in_not_the_order_of_the_rows(
        self, finder: StepFinder, put_rows: PutRows, film_file: Path
    ) -> None:
        put_rows(*Call("toolu_later", CLIP, CLIP_A2, "completed", started=500.0).rows())
        put_rows(*Call("toolu_earlier", CLIP, CLIP_A1, "failed", started=100.0).rows())

        assert finder.find(film_file, "clip").chosen.rank == 2

    def test_a_call_of_another_request_is_no_try_at_this_one(
        self, finder: StepFinder, put_rows: PutRows, make_file: MakeFile
    ) -> None:
        two = film_plan(make_file, request(id="clip", out="media/takes/clip"), request(id="other"))
        put_rows(*Call("toolu_other", CLIP, {"duration": "4", "end_user_id": "other-a1"}).rows())
        put_rows(*Call("toolu_clip", CLIP, CLIP_A1, "completed", url=CLIP_URL).rows())

        assert finder.find(two, "clip").chosen.rank == 1

    def test_the_files_of_an_older_call_that_lost_its_request_keep_their_number(
        self, finder: StepFinder, put_rows: PutRows, make_file: MakeFile
    ) -> None:
        # A plate has no marker, so a call made before its prompt was edited is no longer its call.
        stills = film_plan(make_file, plate(out="media/plates"))
        folder = film_of(stills) / "media" / "plates"
        put_rows(
            *Call(
                "toolu_old",
                PLATE,
                {"prompt": "a pier at dusk"},
                "verified",
                started=100.0,
                file_path=str(folder / "plate-t1.png"),
            ).rows()
        )
        put_rows(
            *Call(
                "toolu_new", PLATE, {"prompt": "a pier at dawn"}, "completed", started=200.0
            ).rows()
        )

        found = finder.find(stills, "plate").chosen

        assert (found.rank, found.attempt_in(folder), found.stem_in(folder)) == (1, 2, "plate-t2")

    def test_a_number_held_in_another_folder_does_not_count_in_this_one(
        self, finder: StepFinder, put_rows: PutRows, make_file: MakeFile
    ) -> None:
        stills = film_plan(make_file, plate(out="media/plates"))
        folder = film_of(stills) / "media" / "plates"
        put_rows(
            *Call(
                "toolu_old",
                PLATE,
                {"prompt": "a pier at dusk"},
                "verified",
                started=100.0,
                file_path=str(film_of(stills) / "elsewhere" / "plate-t7.png"),
            ).rows()
        )
        put_rows(
            *Call(
                "toolu_new", PLATE, {"prompt": "a pier at dawn"}, "completed", started=200.0
            ).rows()
        )

        assert finder.find(stills, "plate").chosen.attempt_in(folder) == 1

    def test_the_files_of_the_call_itself_do_not_move_its_number(
        self, finder: StepFinder, put_rows: PutRows, film_file: Path
    ) -> None:
        folder = film_of(film_file) / "media" / "takes" / "clip"
        put_rows(
            *Call(
                "toolu_clip",
                CLIP,
                CLIP_A1,
                "fetched",
                file_path=str(folder / "clip-t1.mp4"),
            ).rows()
        )

        assert finder.find(film_file, "clip").chosen.attempt_in(folder) == 1


class TestARequestWithALocalFile:
    @pytest.fixture
    def shot_file(self, make_file: MakeFile) -> Path:
        """A plan of one clip that takes plate.png, with the picture next to the plan."""
        make_file("film/plate.png", b"the plate")
        shot = request(
            id="shot",
            endpoint=FROM_IMAGES,
            input={"duration": "4", "image_urls": ["@file:plate.png"]},
        )
        return write_plan(make_file, plan(shot), "film/plan.json")

    def test_the_call_made_with_the_upload_of_the_file_is_found(
        self, ledger: Ledger, put_rows: PutRows, shot_file: Path, upload_records: UploadRecords
    ) -> None:
        upload_file(upload_records, shot_file.parent / "plate.png", FILE_URL)
        put_rows(*Call("toolu_shot", FROM_IMAGES, shot_payload(FILE_URL), "completed").rows())
        finder = StepFinder(lambda: ledger, PinnedSchemas, lambda: upload_records)

        assert finder.find(shot_file, "shot").chosen.tool_use_id == "toolu_shot"

    def test_a_file_that_was_never_uploaded_leaves_the_request_without_a_call(
        self, ledger: Ledger, put_rows: PutRows, shot_file: Path, upload_records: UploadRecords
    ) -> None:
        put_rows(*Call("toolu_shot", FROM_IMAGES, shot_payload(FILE_URL), "completed").rows())
        finder = StepFinder(lambda: ledger, PinnedSchemas, lambda: upload_records)

        with pytest.raises(NotFetchableError, match=r"^the request 'shot' has no call"):
            finder.find(shot_file, "shot")

    def test_a_plan_without_a_form_never_opens_the_records(
        self, ledger: Ledger, put_rows: PutRows, clip_file: Path, upload_records: UploadRecords
    ) -> None:
        put_rows(*Call("toolu_clip", CLIP, CLIP_A1, "completed", url=CLIP_URL).rows())
        records = Counting(lambda: upload_records)

        StepFinder(lambda: ledger, PinnedSchemas, records).find(clip_file, "clip")

        assert records.calls == 0

    def test_a_plan_with_a_form_opens_the_records_once(
        self, ledger: Ledger, shot_file: Path, upload_records: UploadRecords
    ) -> None:
        records = Counting(lambda: upload_records)

        with pytest.raises(NotFetchableError):
            StepFinder(lambda: ledger, PinnedSchemas, records).find(shot_file, "shot")

        assert records.calls == 1


class TestWhatItRefuses:
    def test_a_request_without_a_call_has_nothing_to_fetch(
        self, finder: StepFinder, clip_file: Path
    ) -> None:
        with pytest.raises(NotFetchableError, match=r"the request 'clip' has no call"):
            finder.find(clip_file, "clip")

    @pytest.mark.parametrize("step_id", ["", "   "])
    def test_a_blank_id_is_refused(self, finder: StepFinder, clip_file: Path, step_id: str) -> None:
        with pytest.raises(ValueError, match=r"step_id"):
            finder.find(clip_file, step_id)

    def test_an_id_the_plan_does_not_have_is_refused_with_the_ids_it_has(
        self, finder: StepFinder, clip_file: Path
    ) -> None:
        with pytest.raises(ValueError, match=r"has no request 'nope'; its requests are clip$"):
            finder.find(clip_file, "nope")

    @pytest.mark.parametrize(
        ("count", "listed"),
        [
            pytest.param(8, "r0, r1, r2, r3, r4, r5, r6, r7", id="exactly as many as are shown"),
            pytest.param(9, "r0, r1, r2, r3, r4, r5, r6, r7, ...", id="one more"),
            pytest.param(12, "r0, r1, r2, r3, r4, r5, r6, r7, ...", id="many more"),
        ],
    )
    def test_only_the_first_ids_of_a_long_plan_are_listed(
        self, finder: StepFinder, make_file: MakeFile, count: int, listed: str
    ) -> None:
        many = write_plan(make_file, plan(*[request(id=f"r{n}") for n in range(count)]))

        with pytest.raises(ValueError, match=rf"its requests are {re.escape(listed)}$"):
            finder.find(many, "nope")

    def test_an_id_longer_than_the_room_for_it_is_cut(
        self, finder: StepFinder, make_file: MakeFile
    ) -> None:
        wide = write_plan(make_file, plan(request(id="x" * 100)))

        with pytest.raises(ValueError, match=rf"its requests are {'x' * 37}\.\.\.$"):
            finder.find(wide, "nope")

    def test_the_names_in_the_message_are_cut_to_a_line_that_can_be_read(
        self, finder: StepFinder, make_file: MakeFile
    ) -> None:
        long_named = write_plan(make_file, plan(plan_id="p" * 500))

        with pytest.raises(ValueError, match=r"has no request") as caught:
            finder.find(long_named, "q" * 500)

        assert len(str(caught.value)) < 200

    def test_a_plan_that_breaks_the_contract_is_refused_with_its_first_fault(
        self, finder: StepFinder, make_file: MakeFile
    ) -> None:
        broken = write_plan(make_file, {"contract_version": "0.1.0", "plan_id": "demo"})

        with pytest.raises(PlanReadError, match=r"^plan .*plan.json: "):
            finder.find(broken, "clip")

    def test_a_plan_file_that_is_not_there_is_refused(
        self, finder: StepFinder, tmp_path: Path
    ) -> None:
        with pytest.raises(OSError, match=r"missing.json"):
            finder.find(tmp_path / "missing.json", "clip")


class TestWhatItOpens:
    def test_neither_the_ledger_nor_the_schemas_are_opened_for_a_plan_that_cannot_be_read(
        self, ledger: Ledger, tmp_path: Path
    ) -> None:
        ledgers, schemas = Counting(lambda: ledger), Counting(PinnedSchemas)

        with pytest.raises(OSError, match=r"missing.json"):
            StepFinder(ledgers, schemas).find(tmp_path / "missing.json", "clip")

        assert (ledgers.calls, schemas.calls) == (0, 0)

    def test_each_is_opened_once_for_a_lookup(
        self, ledger: Ledger, put_rows: PutRows, clip_file: Path
    ) -> None:
        put_rows(*Call("toolu_clip", CLIP, CLIP_A1, "completed", url=CLIP_URL).rows())
        ledgers, schemas = Counting(lambda: ledger), Counting(PinnedSchemas)

        StepFinder(ledgers, schemas).find(clip_file, "clip")

        assert (ledgers.calls, schemas.calls) == (1, 1)


class TestWhatItLogs:
    def test_the_call_that_was_found_is_logged_with_its_request(
        self,
        finder: StepFinder,
        put_rows: PutRows,
        clip_file: Path,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        put_rows(*Call("toolu_clip", CLIP, CLIP_A1, "completed", url=CLIP_URL).rows())

        with caplog.at_level(logging.INFO, logger="falkit.fetch_step"):
            finder.find(clip_file, "clip")

        assert finder_log(caplog) == [
            "request 'clip' of plan 'demo' has 1 call(s), toolu_clip stands for it"
        ]

    def test_a_request_without_a_call_is_logged(
        self, finder: StepFinder, clip_file: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        with (
            caplog.at_level(logging.INFO, logger="falkit.fetch_step"),
            pytest.raises(NotFetchableError),
        ):
            finder.find(clip_file, "clip")

        assert finder_log(caplog) == ["request 'clip' of plan 'demo' has no call in the ledger"]
