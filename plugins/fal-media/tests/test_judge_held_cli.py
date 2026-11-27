"""`judge sheet --held-from` and `judge record --window-answer`: a held prop that pops."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from fal_judge_docs import answered, person
from fal_judge_rig import JudgeRig, Laid
from fal_motion_docs import clip_showing, scan_of
from fal_plan_docs import Json
from falkit.command import EXIT_OK, EXIT_REFUSED
from falkit.fetch_process import ProcessResult
from falkit.judge_held import HELD_KEY, HeldState, HeldTrack, tracked_refs
from falkit.judge_held_window import POP_KEY, WINDOW_KEY, HeldWindows, plan_windows
from falkit.judge_record import record_path

MakeJudge = Callable[..., JudgeRig]
BILLS = "stack of banknotes"
SCAN = scan_of(72)


class Drawing:
    """ffmpeg draws every picture it is asked for; ffprobe answers as the rig's fake does."""

    def __init__(self, rig: JudgeRig) -> None:
        self._rig = rig
        self.drawn: list[str] = []

    def run(self, args: Sequence[str], timeout: float) -> ProcessResult:
        if args[0] == "ffmpeg":
            for each in args:
                if each.endswith(".png"):
                    Path(each).write_bytes(b"png")
                    self.drawn.append(Path(each).name)
            return ProcessResult(0, "", "")
        if list(args[1:]) == ["-version"]:
            return ProcessResult(0, "", "")
        return self._rig.probe.run(args, timeout)


@pytest.fixture
def rig(make_judge: MakeJudge) -> JudgeRig:
    """A take of Ella holding the banknotes, its scan kept."""
    shown = {"people": [person("Ella")], "props": [{"name": BILLS, "held_by": "Ella"}]}
    laid = make_judge(clip_showing("shot", **shown))
    laid.lay(Laid("shot", kind="video", seconds=3.0))
    laid.keep_scan("shot", SCAN)
    drawing = Drawing(laid)
    laid.sources = replace(laid.sources, runner=lambda: drawing)
    return laid


def track(rig: JudgeRig, held: Sequence[str]) -> HeldTrack:
    """The banknotes held in the cells named, out of sight in every other."""
    sheet = rig.take_sheet("shot", SCAN)
    assert sheet.layout is not None
    refs = tracked_refs(sheet.layout)
    states: tuple[tuple[str, HeldState], ...] = tuple(
        (ref, "held" if ref in held else "unseen") for ref in refs
    )
    return HeldTrack(BILLS, "Ella", states)


def answer_of(rig: JudgeRig, held: HeldTrack) -> Path:
    document = answered(rig.take_sheet("shot", SCAN)) | {HELD_KEY: {BILLS: dict(held.states)}}
    return rig.write_answer(document)


def windows_of(rig: JudgeRig, held: HeldTrack) -> HeldWindows:
    return plan_windows(rig.take_sheet("shot", SCAN), [held])


def window_answer(rig: JudgeRig, windows: HeldWindows, empty_from: int) -> Path:
    """Held in the first frames of the window, then an empty hand from the frame given on."""
    refs = windows.refs
    states = {ref: "held" if place < empty_from else "empty" for place, ref in enumerate(refs)}
    document: Json = {"sheet": windows.code, WINDOW_KEY: states, "summary": "the hand empties"}
    return rig.write_answer(document, "window.json")


class TestTheWindowSheet:
    def test_it_draws_the_frames_between_the_cells_and_names_its_code(
        self, rig: JudgeRig, tmp_path: Path
    ) -> None:
        held = track(rig, ("1.1", "1.2"))
        windows = windows_of(rig, held)
        folder = tmp_path / "windows"

        done = rig.sheet("shot", "--held-from", str(answer_of(rig, held)), "--frames", str(folder))

        assert done.status == EXIT_OK, done.err
        [window] = windows.windows
        assert f"held window sheet {windows.code} of shot" in done.out
        assert "held at cell 1.2, not in hand at 1.3" in done.out
        assert str(folder / f"picture-{window.picture.number:02d}-window-") in done.out
        assert f'"sheet": "{windows.code}"' in done.out

    def test_a_track_that_never_loses_the_prop_needs_no_window(self, rig: JudgeRig) -> None:
        refs = tracked_refs(rig.take_sheet("shot", SCAN).layout)  # type: ignore[arg-type]

        done = rig.sheet("shot", "--held-from", str(answer_of(rig, track(rig, refs))))

        assert done.status == EXIT_OK
        assert "no held prop of shot leaves the hand" in done.out

    def test_it_is_printed_as_text_only(self, rig: JudgeRig) -> None:
        answer = answer_of(rig, track(rig, ("1.1",)))

        done = rig.sheet("shot", "--held-from", str(answer), "--json")

        assert done.status == EXIT_REFUSED
        assert "text only" in done.err


class TestRecordingAHeldProp:
    def test_a_lost_prop_needs_the_window_answer_first(self, rig: JudgeRig) -> None:
        answer = answer_of(rig, track(rig, ("1.1", "1.2")))

        done = rig.record("shot", answer)

        assert done.status == EXIT_REFUSED
        assert f"the held track loses {BILLS} after 1.2" in done.err
        assert f"--step shot --held-from {answer}" in done.err
        assert not record_path(rig.files["shot#1"]).exists()

    def test_an_empty_hand_with_no_letting_go_flags_the_take_and_is_kept(
        self, rig: JudgeRig
    ) -> None:
        held = track(rig, ("1.1", "1.2"))
        windows = windows_of(rig, held)

        done = rig.record(
            "shot",
            answer_of(rig, held),
            "--window-answer",
            str(window_answer(rig, windows, empty_from=4)),
        )

        assert done.status == EXIT_OK, done.err
        assert "(request shot, video): flag" in done.out
        record = rig.record_of(rig.files["shot#1"])
        assert record[HELD_KEY][0]["cells"]["1.2"] == "held"
        assert record[WINDOW_KEY][windows.refs[4]] == "empty"
        assert [each["key"] for each in record["questions"]].count(POP_KEY) == 1

    def test_a_prop_held_from_first_to_last_cell_is_recorded_without_a_window(
        self, rig: JudgeRig
    ) -> None:
        refs = tracked_refs(rig.take_sheet("shot", SCAN).layout)  # type: ignore[arg-type]

        done = rig.record("shot", answer_of(rig, track(rig, refs)))

        assert done.status == EXIT_OK, done.err
        assert "(request shot, video): pass" in done.out
        assert WINDOW_KEY not in rig.record_of(rig.files["shot#1"])

    def test_a_window_answer_with_no_track_to_follow_is_refused(self, rig: JudgeRig) -> None:
        refs = tracked_refs(rig.take_sheet("shot", SCAN).layout)  # type: ignore[arg-type]
        stray = rig.write_answer({"sheet": "x", WINDOW_KEY: {}}, "window.json")

        done = rig.record("shot", answer_of(rig, track(rig, refs)), "--window-answer", str(stray))

        assert done.status == EXIT_REFUSED
        assert "leave --window-answer out" in done.err

    def test_a_window_answer_for_another_window_sheet_is_refused(self, rig: JudgeRig) -> None:
        held = track(rig, ("1.1", "1.2"))
        stale = json.loads(window_answer(rig, windows_of(rig, held), 4).read_text())
        stale["sheet"] = "0" * 12
        path = rig.write_answer(stale, "stale.json")

        done = rig.record("shot", answer_of(rig, held), "--window-answer", str(path))

        assert done.status == EXIT_REFUSED
        assert "print it again from the same answer" in done.err
