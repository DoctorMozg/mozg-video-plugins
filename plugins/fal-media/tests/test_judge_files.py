"""The file a judge looks at and the pictures its request was made from, found in a plan."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from fal_fetch_docs import FakeRunner, audio_stream, probe_document, probed
from fal_judge_docs import refs, still, toy_plan
from fal_media_check_docs import A_PICTURE, ProbeByName
from fal_plan_docs import (
    CLIP,
    CLIP_A1,
    FILE_URL,
    PLATE,
    Call,
    Json,
    MakeFile,
    parsed,
    plate,
    request,
    status_for,
)
from fal_recast_docs import a_clip_of
from falkit.judge_files import JudgedFile, ReferenceFile, find_file, reference_files
from falkit.ledger_cli_write import Refusal
from falkit.plan_model import Plan
from falkit.plan_status import PlanStatus
from falkit.upload_records import FrameOrigin, PreparedRecord, UploadRecord, UploadRecords

PROMPT: Json = {"prompt": "a pier at dawn"}


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


class TwoFiles(Call):
    """A call whose fetch recorded two files, as a model that makes two pictures does."""

    def _fields(self, kind: str) -> Json:
        fields = super()._fields(kind)
        if kind == "fetched":
            fields["files"] = [self._file(FILE_URL), self._file(FILE_URL + "2")]
        return fields


def call_for(path: Path, content: bytes, state: str = "verified", name: str = "c1") -> Call:
    return Call(name, PLATE, PROMPT, state=state, file_path=str(path), file_sha256=digest(content))


def plan_with(*requests: Json) -> Plan:
    return parsed(toy_plan(*requests))


@pytest.fixture
def picture(make_file: MakeFile) -> tuple[Path, bytes]:
    content = b"a pier"
    return make_file("media/scene-t1.png", content), content


def status_of(plan: Plan, *calls: Call) -> PlanStatus:
    return status_for(plan, *calls)


PICTURE_PROBE = ProbeByName({}, A_PICTURE)


class TestFindingTheFile:
    def test_the_chosen_fetched_take_is_found_with_its_hash_and_try(
        self, picture: tuple[Path, bytes]
    ) -> None:
        path, content = picture
        status = status_of(plan_with(plate(id="scene")), call_for(path, content))

        found = find_file(status, "scene", PICTURE_PROBE)

        assert isinstance(found, JudgedFile)
        assert (found.path, found.sha256, found.kind, found.attempt) == (
            path,
            digest(content),
            "picture",
            1,
        )
        assert found.entry is not None
        assert found.entry.tool_use_id == "c1"

    def test_a_video_is_measured_in_seconds(self, make_file: MakeFile) -> None:
        clip = make_file("media/shot.mp4", b"clip")
        status = status_of(
            plan_with(
                {"id": "shot", "kind": "video", "endpoint": "x/y", "input": {"duration": "4"}}
            )
        )

        found = find_file(status, "shot", ProbeByName({"shot.mp4": a_clip_of(3.0)}), file=clip)

        assert found.kind == "video"
        assert found.duration_s == pytest.approx(3.0)
        assert found.entry is None

    def test_a_request_that_the_plan_lacks_is_refused_with_its_requests(
        self, picture: tuple[Path, bytes]
    ) -> None:
        status = status_of(plan_with(plate(id="scene"), plate(id="other")))

        with pytest.raises(Refusal, match=r"no request 'nope'; its requests are scene, other"):
            find_file(status, "nope", PICTURE_PROBE)

    def test_a_long_list_of_requests_is_cut(self) -> None:
        status = status_of(plan_with(*[plate(id=f"r{n}") for n in range(12)]))

        with pytest.raises(Refusal, match=r"r7, \.\.\."):
            find_file(status, "nope", PICTURE_PROBE)

    def test_a_request_with_no_call_has_nothing_to_judge(self) -> None:
        status = status_of(plan_with(plate(id="scene")))

        with pytest.raises(Refusal, match="scene has no call in the ledger"):
            find_file(status, "scene", PICTURE_PROBE)

    def test_a_call_that_is_not_fetched_is_not_judged(self, picture: tuple[Path, bytes]) -> None:
        path, content = picture
        status = status_of(plan_with(plate(id="scene")), call_for(path, content, "completed"))

        with pytest.raises(Refusal, match=r"try 1 of scene is completed; fetch it with"):
            find_file(status, "scene", PICTURE_PROBE)

    def test_a_fetch_that_recorded_no_file_is_refused(self) -> None:
        call = Call("c1", PLATE, PROMPT, url=None)
        status = status_of(plan_with(plate(id="scene")), call)

        with pytest.raises(Refusal, match="the ledger records no file for try 1 of scene"):
            find_file(status, "scene", PICTURE_PROBE)

    def test_a_call_that_made_several_files_needs_the_one_to_judge_named(
        self, picture: tuple[Path, bytes]
    ) -> None:
        path, content = picture
        call = TwoFiles("c1", PLATE, PROMPT, file_path=str(path), file_sha256=digest(content))
        status = status_of(plan_with(plate(id="scene")), call)

        with pytest.raises(Refusal, match=r"made 2 files .*; name the one to judge with --file"):
            find_file(status, "scene", PICTURE_PROBE)

    def test_a_file_changed_since_the_fetch_is_refused_with_both_hashes(
        self, picture: tuple[Path, bytes]
    ) -> None:
        path, content = picture
        status = status_of(plan_with(plate(id="scene")), call_for(path, content))
        path.write_bytes(b"repainted")

        with pytest.raises(Refusal) as caught:
            find_file(status, "scene", PICTURE_PROBE)

        assert digest(content)[:12] in str(caught.value)
        assert digest(b"repainted")[:12] in str(caught.value)

    def test_a_file_that_is_gone_is_refused(self, picture: tuple[Path, bytes]) -> None:
        path, content = picture
        status = status_of(plan_with(plate(id="scene")), call_for(path, content))
        path.unlink()

        with pytest.raises(Refusal, match="does not exist"):
            find_file(status, "scene", PICTURE_PROBE)

    def test_a_request_that_makes_speech_is_refused(self) -> None:
        status = status_of(
            plan_with({"id": "v", "kind": "speech", "endpoint": "x/y", "input": {"text": "hi"}})
        )

        with pytest.raises(Refusal, match="v makes speech; the judge looks at pictures"):
            find_file(status, "v", PICTURE_PROBE)

    def test_a_sound_file_is_no_picture(self, make_file: MakeFile) -> None:
        sound = make_file("media/voice.wav", b"voice")
        status = status_of(plan_with(plate(id="scene")))
        runner = ProbeByName({"voice.wav": probed(probe_document([audio_stream()]))})

        with pytest.raises(Refusal, match="is a sound, and scene makes image"):
            find_file(status, "scene", runner, file=sound)

    def test_an_attempt_and_a_file_together_are_refused(self, picture: tuple[Path, bytes]) -> None:
        status = status_of(plan_with(plate(id="scene")))

        with pytest.raises(ValueError, match="name the file in two ways"):
            find_file(status, "scene", PICTURE_PROBE, attempt=1, file=picture[0])

    def test_ffprobe_failing_to_run_is_a_refusal_with_the_reason(
        self, picture: tuple[Path, bytes]
    ) -> None:
        path, content = picture
        status = status_of(plan_with(plate(id="scene")), call_for(path, content))
        runner = FakeRunner(probed("", 1, "no such device"))

        with pytest.raises(Refusal):
            find_file(status, "scene", runner)


def references(plan: Plan, step_id: str, *calls: Call) -> Sequence[ReferenceFile]:
    step = plan.step(step_id)
    assert step is not None
    return reference_files(status_of(plan, *calls), step)


def reference_plan(*extra: Json) -> Plan:
    return plan_with(
        plate(id="sheet"),
        plate(id="video", kind="video", endpoint="x/y", input={"duration": "4"}),
        *extra,
    )


class TestTheReferences:
    def test_a_request_with_no_pictures_among_its_inputs_has_none(self) -> None:
        plan = plan_with(plate(id="scene"))

        assert references(plan, "scene") == []

    def test_a_picture_of_another_request_is_listed_with_its_fetched_file(
        self, make_file: MakeFile
    ) -> None:
        path = make_file("media/sheet-t1.png", b"sheet")
        taker = still("take", input={"prompt": "x", **refs("sheet")}, depends_on=["sheet"])
        plan = parsed(toy_plan(plate(id="sheet"), taker))
        sheet_call = call_for(path, b"sheet", name="s1")

        [found] = references(plan, "take", sheet_call)

        assert found == ReferenceFile("R1", "@ref:sheet", "sheet", path)

    def test_the_root_of_an_edit_chain_is_listed_after_the_pictures_of_its_input(
        self, make_file: MakeFile
    ) -> None:
        root_file = make_file("media/root-t1.png", b"root")
        step_file = make_file("media/root-fix1-t1.png", b"fix one")
        plan = parsed(
            toy_plan(
                plate(id="root"),
                still("root-fix1", fixes="root", input={"prompt": "x", **refs("root")}),
                still("root-fix2", fixes="root-fix1", input={"prompt": "x", **refs("root-fix1")}),
            )
        )

        found = references(
            plan,
            "root-fix2",
            call_for(root_file, b"root", name="r1"),
            call_for(step_file, b"fix one", name="r2"),
        )

        assert [each.label for each in found] == ["R1", "R2"]
        assert [each.source for each in found] == ["@ref:root-fix1", "@ref:root"]

    def test_a_numbered_picture_is_the_file_of_that_place_in_the_call(
        self, make_file: MakeFile
    ) -> None:
        first = make_file("media/sheet-t1.png", b"sheet")
        second = make_file("media/sheet-t1-2.png", b"sheet two")
        taker = still(
            "take", input={"prompt": "x", **refs("sheet#2", "sheet")}, depends_on=["sheet"]
        )
        plan = parsed(toy_plan(plate(id="sheet"), taker))
        call = Call(
            "s1",
            PLATE,
            PROMPT,
            file_path=str(first),
            file_sha256=digest(b"sheet"),
            more_files=((str(second), digest(b"sheet two"), FILE_URL + "2"),),
        )

        found = references(plan, "take", call)

        assert found == [
            ReferenceFile("R1", "@ref:sheet#2", "sheet", second),
            ReferenceFile("R2", "@ref:sheet", "sheet", first),
        ]

    def test_a_number_past_the_last_picture_is_listed_with_the_reason(
        self, make_file: MakeFile
    ) -> None:
        path = make_file("media/sheet-t1.png", b"sheet")
        taker = still("take", input={"prompt": "x", **refs("sheet#2")}, depends_on=["sheet"])
        plan = parsed(toy_plan(plate(id="sheet"), taker))

        [found] = references(plan, "take", call_for(path, b"sheet"))

        assert found.path is None
        assert found.problem == "sheet made 1 picture, so it has no picture 2"

    def test_the_same_picture_named_twice_is_listed_once(self, make_file: MakeFile) -> None:
        path = make_file("media/sheet-t1.png", b"sheet")
        taker = still("take", input={"prompt": "x", **refs("sheet", "sheet")}, depends_on=["sheet"])
        plan = parsed(toy_plan(plate(id="sheet"), taker))

        found = references(plan, "take", call_for(path, b"sheet"))

        assert [r.label for r in found] == ["R1"]

    def test_a_request_that_makes_a_video_is_no_picture(self) -> None:
        taker = still("take", input={"prompt": "x", **refs("video")}, depends_on=["video"])
        plan = reference_plan(taker)

        [found] = references(plan, "take")

        assert found.problem == "makes video, not a picture"
        assert found.path is None

    def test_a_request_that_was_never_fetched_is_listed_with_why(self) -> None:
        taker = still("take", input={"prompt": "x", **refs("sheet")}, depends_on=["sheet"])
        plan = reference_plan(taker)

        [found] = references(plan, "take")

        assert found.problem == "sheet has no fetched file"

    def test_a_fetched_file_that_is_not_a_picture_is_listed_with_why(
        self, make_file: MakeFile
    ) -> None:
        path = make_file("media/sheet.mp4", b"not a picture")
        taker = still("take", input={"prompt": "x", **refs("sheet")}, depends_on=["sheet"])
        plan = reference_plan(taker)

        [found] = references(plan, "take", call_for(path, b"not a picture"))

        assert found.problem is not None
        assert "is not a picture" in found.problem

    def test_a_fetched_file_that_is_gone_is_listed_with_why(self, make_file: MakeFile) -> None:
        path = make_file("media/sheet.png", b"sheet")
        taker = still("take", input={"prompt": "x", **refs("sheet")}, depends_on=["sheet"])
        plan = reference_plan(taker)
        call = call_for(path, b"sheet")
        path.unlink()

        [found] = references(plan, "take", call)

        assert found.problem is not None
        assert "does not exist" in found.problem

    def test_a_local_picture_is_listed_by_its_path(self, make_file: MakeFile) -> None:
        photo = make_file("refs/mara.png", b"mara")
        plan = plan_with(still("scene", input={"prompt": "x", "image_urls": [f"@file:{photo}"]}))

        [found] = references(plan, "scene")

        assert found == ReferenceFile("R1", f"@file:{photo}", None, photo)

    def test_a_local_file_that_is_missing_or_not_a_picture_is_listed_with_why(
        self, make_file: MakeFile, tmp_path: Path
    ) -> None:
        text = make_file("refs/notes.txt", b"notes")
        gone = tmp_path / "refs" / "gone.png"
        plan = plan_with(
            still("scene", input={"prompt": "x", "image_urls": [f"@file:{text}", f"@file:{gone}"]})
        )

        found = references(plan, "scene")

        assert [r.label for r in found] == ["R1", "R2"]
        assert "is not a picture" in str(found[0].problem)
        assert "does not exist" in str(found[1].problem)

    def test_a_local_video_is_listed_as_a_video_the_sheet_can_draw(
        self, make_file: MakeFile
    ) -> None:
        clip = make_file("refs/dance.mp4", b"video")
        plan = plan_with(still("scene", input={"prompt": "x", "video_url": f"@file:{clip}"}))

        [found] = references(plan, "scene")

        assert found.video == clip

    def test_a_reference_to_no_request_is_listed_with_why(self) -> None:
        plan = plan_with(still("scene", input={"prompt": "x", **refs("ghost")}))

        [found] = references(plan, "scene")

        assert found.problem == "no request has that id"


class TestAReferenceTheLedgerNames:
    """A plate made outside the plan is named by its id, or by its path, in the request's input."""

    def listed(self, plan: Plan, *calls: Call) -> ReferenceFile:
        [found] = references(plan, "scene", *calls)
        return found

    def scene_listing(self, reference: str) -> Json:
        shown = {"people": [{"name": "Tom", "references": [reference]}]}
        return still("scene", input={"prompt": "x"}, shows=shown)

    def test_an_id_with_no_request_is_the_picture_a_file_of_that_name_was_fetched_for(
        self, make_file: MakeFile
    ) -> None:
        path = make_file("media/plates/clerk-ref-t2.png", b"clerk")
        plan = plan_with(still("scene", input={"prompt": "x", **refs("clerk-ref")}))

        found = self.listed(plan, call_for(path, b"clerk"))

        assert found == ReferenceFile("R1", "@ref:clerk-ref", "clerk-ref", path)

    def test_the_latest_fetched_try_of_that_name_is_the_one_listed(
        self, make_file: MakeFile
    ) -> None:
        first = make_file("media/plates/clerk-ref-t1.png", b"one")
        second = make_file("media/plates/clerk-ref-t2.png", b"two")
        plan = plan_with(still("scene", input={"prompt": "x", **refs("clerk-ref")}))
        early = Call("c1", PLATE, PROMPT, file_path=str(first), file_sha256=digest(b"one"))
        late = Call(
            "c2", PLATE, PROMPT, started=200.0, file_path=str(second), file_sha256=digest(b"two")
        )

        assert self.listed(plan, early, late).path == second

    def test_a_longer_name_that_only_begins_with_the_id_is_another_plate(
        self, make_file: MakeFile
    ) -> None:
        path = make_file("media/plates/clerk-ref-wide-t1.png", b"wide")
        plan = plan_with(still("scene", input={"prompt": "x", **refs("clerk-ref")}))

        found = self.listed(plan, call_for(path, b"wide"))

        assert found.problem == "no request has that id"

    def test_an_id_that_nothing_names_stays_not_found(self) -> None:
        plan = plan_with(still("scene", input={"prompt": "x", **refs("ghost")}))

        assert self.listed(plan).problem == "no request has that id"

    def test_a_named_file_that_is_gone_is_listed_with_why(self, make_file: MakeFile) -> None:
        path = make_file("media/plates/clerk-ref-t1.png", b"clerk")
        plan = plan_with(still("scene", input={"prompt": "x", **refs("clerk-ref")}))
        call = call_for(path, b"clerk")
        path.unlink()

        assert "does not exist" in str(self.listed(plan, call).problem)

    def test_a_plain_absolute_path_to_a_picture_is_listed(self, make_file: MakeFile) -> None:
        photo = make_file("refs/mara.png", b"mara")
        plan = plan_with(self.scene_listing(str(photo)))

        assert self.listed(plan) == ReferenceFile("R1", str(photo), None, photo)

    def test_a_plain_relative_path_counts_from_the_plan_folder(self, tmp_path: Path) -> None:
        photo = tmp_path / "refs" / "mara.png"
        photo.parent.mkdir()
        photo.write_bytes(b"mara")
        plan = plan_with(self.scene_listing("refs/mara.png"))
        plan = replace(plan, folder=tmp_path)

        assert self.listed(plan).path == photo

    def test_a_link_is_no_plain_path(self) -> None:
        plan = plan_with(self.scene_listing("https://example.com/mara.png"))

        assert self.listed(plan).problem == "is not a plain file"

    def test_a_plain_path_that_is_missing_says_so(self, tmp_path: Path) -> None:
        gone = tmp_path / "gone.png"
        plan = plan_with(self.scene_listing(str(gone)))

        assert "does not exist" in str(self.listed(plan).problem)


FRAME_URL = "https://v3.fal.media/files/heron/frame.png"
TAKE_BYTES = b"the take of clip"
FRAME_BYTES = b"the frame at 2 s"


class TestAFrameCutFromATake:
    """The frame a take was sent is the PNG the upload records say was cut and uploaded."""

    @pytest.fixture
    def take(self, make_file: MakeFile) -> Path:
        return make_file("out/clip.mp4", TAKE_BYTES)

    @pytest.fixture
    def frame(self, make_file: MakeFile, upload_records: UploadRecords) -> Path:
        """The PNG cut at 2 s of the fetched take, recorded as made and as uploaded."""
        path = make_file("prepared/frame-2s.png", FRAME_BYTES)
        origin = FrameOrigin("clip", 2.0, digest(TAKE_BYTES))
        upload_records.add_prepared(PreparedRecord(digest(FRAME_BYTES), 16, str(path), origin))
        upload_records.add_upload(UploadRecord(digest(FRAME_BYTES), 16, FRAME_URL, None, origin))
        return path

    def found(
        self,
        records: UploadRecords | None,
        *calls: Call,
        frame: str = "@frame:clip:2",
        source: Json | None = None,
    ) -> ReferenceFile:
        shot = request(id="shot", input={"duration": "4", "image_url": frame})
        plan = plan_with(source or request(id="clip"), shot)
        step = plan.step("shot")
        assert step is not None
        uploads = None if records is None else records.read
        [found] = reference_files(status_of(plan, *calls), step, None, uploads)
        return found

    def made(self, take: Path, content: bytes = TAKE_BYTES) -> Call:
        return Call("c1", CLIP, CLIP_A1, file_path=str(take), file_sha256=digest(content))

    def test_it_is_listed_by_the_png_its_upload_was_made_of(
        self, take: Path, frame: Path, upload_records: UploadRecords
    ) -> None:
        found = self.found(upload_records, self.made(take))

        assert found == ReferenceFile("R1", "@frame:clip:2", "clip", frame)

    def test_another_second_of_the_take_was_not_uploaded(
        self, take: Path, frame: Path, upload_records: UploadRecords
    ) -> None:
        found = self.found(upload_records, self.made(take), frame="@frame:clip:3")

        assert found.path is None
        assert found.problem == "no upload of the frame at 3 s of the fetched clip is recorded"

    def test_a_retake_of_the_take_is_another_file_whose_frame_was_not_cut(
        self, take: Path, frame: Path, upload_records: UploadRecords
    ) -> None:
        found = self.found(upload_records, self.made(take, b"a retake of clip"))

        assert found.problem == "no upload of the frame at 2 s of the fetched clip is recorded"

    def test_without_the_upload_records_it_cannot_be_found(self, take: Path, frame: Path) -> None:
        found = self.found(None, self.made(take))

        assert (found.path, found.problem) == (None, "the upload records cannot be read")

    def test_an_upload_whose_making_is_not_recorded_has_no_file(
        self, take: Path, upload_records: UploadRecords
    ) -> None:
        origin = FrameOrigin("clip", 2.0, digest(TAKE_BYTES))
        upload_records.add_upload(UploadRecord(digest(FRAME_BYTES), 16, FRAME_URL, None, origin))

        found = self.found(upload_records, self.made(take))

        assert found.problem == "the records do not say where the uploaded frame lies"

    def test_a_png_that_is_gone_is_listed_with_why(
        self, take: Path, frame: Path, upload_records: UploadRecords
    ) -> None:
        frame.unlink()

        found = self.found(upload_records, self.made(take))

        assert found.problem is not None
        assert "does not exist" in found.problem

    def test_a_take_never_fetched_has_no_frame(
        self, frame: Path, upload_records: UploadRecords
    ) -> None:
        assert self.found(upload_records).problem == "clip has no fetched file"

    @pytest.mark.parametrize(
        ("source", "problem", "named"),
        [
            (plate(id="clip"), "makes image, not a video to cut from", "clip"),
            (plate(), "no request has that id", None),
        ],
        ids=["a still", "no such request"],
    )
    def test_only_a_take_of_the_plan_has_frames_to_cut(
        self, upload_records: UploadRecords, source: Json, problem: str, named: str | None
    ) -> None:
        found = self.found(upload_records, source=source)

        assert (found.request, found.problem) == (named, problem)
