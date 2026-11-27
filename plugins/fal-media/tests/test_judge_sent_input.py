"""A take sent another shape of input than the plan has now: rebuilt from its links, judged so."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path

import pytest
from fal_fetch_docs import media, requires_ffmpeg
from fal_judge_docs import a_clip_request, still
from fal_judge_rig import JudgeRig, Laid
from fal_ledger_docs import make_entry
from falkit.fetch_process import SubprocessRunner
from falkit.judge_context import load_context
from falkit.judge_files import JudgedFile, find_file, reference_files
from falkit.judge_labels import sent_frames
from falkit.judge_sent import SentRequest, as_sent
from falkit.judge_sent_input import LinkTracer, restored
from falkit.ledger_entry import OutputUrl
from falkit.media_forms import FILE_PREFIX
from falkit.plan_model import Step

MakeJudge = Callable[..., JudgeRig]
PLATE_LINK = "https://v3.fal.media/files/up/plate.png"


def reshape(rig: JudgeRig, step: str, request_input: Mapping[str, object]) -> None:
    """Gives a request another input in the plan file, as a later round of the film would."""
    document = rig.plan_now()
    for each in document["requests"]:  # type: ignore[attr-defined]
        if each["id"] == step:
            each["input"] = dict(request_input)
    rig.plan_path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")


def judged_shot(rig: JudgeRig) -> tuple[Step, JudgedFile]:
    ctx = load_context(rig.sources, rig.plan_path, "shot", lambda: rig.journal)
    judged = find_file(
        ctx.status, "shot", ctx.sources.runner(), calls=ctx.calls, uploads=ctx.uploads
    )
    return ctx.step, judged


@pytest.fixture
def plate(make_judge: MakeJudge) -> tuple[JudgeRig, Path]:
    """A take sent a plate as a reference; the plan now starts it from a first frame instead."""
    rig = make_judge(still("scene"), a_clip_request("shot"))
    plate = rig.add_file("plate.png", b"the wide plate")
    rig.upload(plate, PLATE_LINK)
    sent_input = {
        "duration": "4",
        "prompt": "waves",
        "reference_image_urls": [f"{FILE_PREFIX}{plate}"],
    }
    reshape(rig, "shot", sent_input)
    rig.lay(Laid("scene"), Laid("shot", kind="video", content=media().moving_clip.read_bytes()))
    rig.journal_fetch("shot")
    reshape(rig, "shot", {"duration": "4", "prompt": "waves", "image_url": "@ref:scene"})
    return rig, plate


class TestATakeSentAnotherShape:
    def test_it_is_judged_on_the_input_it_was_sent(self, plate: tuple[JudgeRig, Path]) -> None:
        rig, path = plate
        step, judged = judged_shot(rig)

        sent = as_sent(step, judged.sent)

        assert sent.input["reference_image_urls"] == [f"{FILE_PREFIX}{path}"]
        assert "image_url" not in sent.input

    def test_no_first_frame_is_claimed_that_was_never_sent(
        self, plate: tuple[JudgeRig, Path]
    ) -> None:
        rig, _ = plate
        step, judged = judged_shot(rig)

        assert sent_frames(step).first is not None
        assert sent_frames(as_sent(step, judged.sent)).first is None

    def test_its_picture_is_the_plate_it_was_sent(self, plate: tuple[JudgeRig, Path]) -> None:
        rig, path = plate
        ctx = load_context(rig.sources, rig.plan_path, "shot", lambda: rig.journal)
        step, judged = judged_shot(rig)

        [first] = reference_files(ctx.status, as_sent(step, judged.sent), judged.sent)

        assert first.path == path
        assert first.problem is None

    def test_the_note_names_what_changed_and_leaves_out_the_prompt_and_marker(
        self, plate: tuple[JudgeRig, Path]
    ) -> None:
        rig, _ = plate
        _, judged = judged_shot(rig)

        assert judged.sent is not None
        assert judged.sent.changed == ("image_url", "reference_image_urls")
        assert "sent with other image_url, reference_image_urls than the plan has now" in (
            judged.sent.note
        )

    def test_a_link_nothing_explains_leaves_the_plan_shape_and_says_so(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(still("scene"), a_clip_request("shot"))
        lost = rig.add_file("lost.png", b"never recorded")
        rig.uploaded[f"{FILE_PREFIX}{lost}"] = "https://v3.fal.media/files/up/lost.png"
        reshape(
            rig,
            "shot",
            {"duration": "4", "prompt": "waves", "image_urls": [f"{FILE_PREFIX}{lost}"]},
        )
        rig.lay(Laid("shot", kind="video"))
        rig.journal_fetch("shot")
        reshape(
            rig,
            "shot",
            {"duration": "4", "prompt": "waves, then a gull", "image_url": "@ref:scene"},
        )
        step, judged = judged_shot(rig)

        assert judged.sent is not None
        assert judged.sent.restored is None
        assert judged.sent.untraced == 1
        assert "in neither the ledger nor the upload records" in judged.sent.note
        assert as_sent(step, judged.sent).input["image_url"] == "@ref:scene"
        assert as_sent(step, judged.sent).input["prompt"] == "waves"

    def test_a_frame_no_record_names_is_its_fetched_file_and_no_end_frame_is_claimed(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(still("scene"), a_clip_request("shot", depends_on=["scene"]))
        reshape(rig, "shot", {"duration": "4", "prompt": "waves", "image_url": "@ref:scene"})
        rig.lay(Laid("scene"), Laid("shot", kind="video"))
        rig.journal_fetch("shot")
        rig.reword("scene", "a harbour at dusk")
        frames = {"image_url": "@ref:scene", "end_image_url": "@ref:scene"}
        reshape(rig, "shot", {"duration": "4", "prompt": "waves", **frames})
        step, judged = judged_shot(rig)

        sent = as_sent(step, judged.sent)

        assert sent.input["image_url"] == f"{FILE_PREFIX}{rig.files['scene#1']}"
        assert sent_frames(sent).last is None
        assert judged.sent is not None
        assert judged.sent.untraced == 0

    @requires_ffmpeg
    def test_the_sheet_shows_the_shape_it_was_sent(self, plate: tuple[JudgeRig, Path]) -> None:
        rig, path = plate
        rig.sources = replace(rig.sources, runner=SubprocessRunner)

        document = rig.sheet_json("shot")

        assert document["sent_frames"] == {"first": None, "last": None}
        assert document["references"][0]["path"] == str(path)  # type: ignore[index]


class TestTheRequestRebuilt:
    def test_the_endpoint_it_was_sent_replaces_the_plans(self) -> None:
        step = Step(1, "shot", "video", "a/i2v", {"prompt": "new", "image_url": "@ref:scene"})
        sent = SentRequest("c1", "old", "new", restored={"prompt": "old"}, endpoint="a/r2v")

        found = as_sent(step, sent)

        assert (found.endpoint, found.input) == ("a/r2v", {"prompt": "old"})

    def test_an_endpoint_change_is_named_first(self) -> None:
        sent = SentRequest("c1", "same", "same", {"prompt": "same"}, {}, "a/r2v", ("endpoint", "x"))

        assert "sent with other endpoint, x than the plan has now" in sent.note
        assert "something else in the request's input changed" in sent.note


class TestTracingALink:
    def tracer(self, uploads_read: list[int]) -> LinkTracer:
        def uploads() -> None:
            uploads_read.append(1)

        return LinkTracer((), (), lambda call: None, uploads)

    def test_text_that_is_no_link_is_left_as_it_is_and_reads_nothing(self) -> None:
        read: list[int] = []

        found = restored({"prompt": "waves", "duration": "4"}, self.tracer(read))

        assert found.input == {"prompt": "waves", "duration": "4"}
        assert found.untraced == ()
        assert read == []

    def test_a_link_of_the_second_picture_of_a_call_is_traced_to_its_number(self) -> None:
        entry = make_entry(
            tool_use_id="c1",
            urls=(OutputUrl("a.png", "https://a/1.png"), OutputUrl("b.png", "https://a/2.png")),
        )
        tracer = LinkTracer((), (entry,), lambda call: "plate", lambda: None)

        found = restored({"image_urls": ["https://a/1.png", "https://a/2.png"]}, tracer)

        assert found.input == {"image_urls": ["@ref:plate", "@ref:plate#2"]}
        assert found.untraced == ()

    def test_the_upload_records_are_read_once_for_many_links(self) -> None:
        read: list[int] = []

        found = restored({"image_urls": ["https://a/1.png", "https://a/2.png"]}, self.tracer(read))

        assert found.untraced == ("https://a/1.png", "https://a/2.png")
        assert read == [1]
