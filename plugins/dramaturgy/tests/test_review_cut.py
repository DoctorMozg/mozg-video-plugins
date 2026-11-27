"""The round of a bound cut: cut.txt under the hook deadline, the contact sheets, the scripted cut
checks and the motion, written by `review view --cut` and planned by `review plan --cut`."""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from cut_docs import cut, lavfi_clip, shot
from dramakit.cut_frames import FrameTools
from dramakit.cut_manifest import BoundCut, SpeechRecord, Window
from dramakit.cut_motion import Motion, MotionData
from dramakit.panel_grid import PixelSize
from dramakit.review_cut_view import CutTools, cut_lines, motion_text, write_cut_view
from dramakit.subject import Subject
from fixtures_package import SuiteExample
from review_cli_docs import Run
from review_cli_docs import package as package  # the fixture
from review_cli_docs import run_review as run_review  # the fixture
from review_cli_docs import shipped_review as shipped_review  # the fixture
from review_docs import review_registry as review_registry  # the fixture

MakeSubject = Callable[..., Subject]

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")

DATA = MotionData(0.4, "the mean difference of grey levels", ())
SPEECH = SpeechRecord("speech_words_missed", "open", "stem v1: 60% of the scripted words heard")
MUSIC_VIDEO = {"brief.family": "music-video"}


def frame(level: int) -> bytes:
    return bytes([level]) * 64 * 36


class Fakes:
    """Placeholder frames and sheets, and grey frames that change only for the shots named."""

    def __init__(self, *moving: str) -> None:
        self.moving = frozenset(moving)

    def grab(self, source: Path, at_s: float, cell: PixelSize, target: Path) -> None:
        target.write_bytes(b"frame")

    def tile(self, cells: Sequence[Path], columns: int, target: Path) -> None:
        target.write_bytes(b"sheet")

    def grey(self, source: Path, window: Window) -> list[bytes]:
        return [frame(0), frame(30 if source.stem in self.moving else 0)]

    @property
    def tools(self) -> CutTools:
        return CutTools(FrameTools(self.grab, self.tile), self.grey, DATA)


def harbour_cut(tmp_path: Path) -> BoundCut:
    """The harbour shots at 4 s with an insert over s01, s02 a gap and s03 skipped."""
    made = cut(
        shot("s01", 1, planned_s=4.0, window=Window(0.0, 4.0), key="opening"),
        shot("i01", 2, planned_s=1.0, window=Window(0.0, 1.0), insert_over="s01", at_s=1.0),
        shot("s02", 3, planned_s=4.0, status="missing", file=None),
        shot("s03", 4, planned_s=4.0, status="refused", file=None, skipped=True),
        shot("s04", 5, scene_id="sc2", planned_s=4.0, window=Window(0.5, 4.5), speech=(SPEECH,)),
    )
    for each in made.shots:
        if each.file is not None:
            (tmp_path / each.file.name).write_bytes(b"take")
    placed = [
        replace(each, file=None if each.file is None else tmp_path / each.file.name)
        for each in made.shots
    ]
    return replace(made, shots=tuple(placed), package_id="harbour-morning")


class TestTheCutFile:
    def test_the_hook_deadline_row_of_a_music_video(
        self, make_subject: MakeSubject, tmp_path: Path
    ) -> None:
        lines = cut_lines(make_subject(MUSIC_VIDEO), harbour_cut(tmp_path)).splitlines()
        assert lines[1] == (
            "hook deadline: 2 s for the music-video family at a runtime of 16 s; by then the cut "
            "plays s01 (0 to 2 s)"
        )

    def test_the_deadline_names_every_shot_it_reaches(
        self, make_subject: MakeSubject, tmp_path: Path
    ) -> None:
        short = replace(harbour_cut(tmp_path).shots[0], window=Window(0.0, 1.5))
        bound = harbour_cut(tmp_path)
        bound = replace(bound, shots=(short, *bound.shots[1:]))
        line = cut_lines(make_subject(), bound).splitlines()[1]
        assert line.endswith("by then the cut plays s01 (0 to 1.5 s), s02 (1.5 to 3 s)")

    def test_each_shot_in_play_order(self, make_subject: MakeSubject, tmp_path: Path) -> None:
        lines = cut_lines(make_subject(), harbour_cut(tmp_path)).splitlines()
        assert lines[0] == (
            "cut test-bound: 3 shots on the main line and 1 insert, 12 s bound against 16 s planned"
        )
        unheard = "  speech: no record: said as written, or not checked"
        assert lines[2:] == [
            "shot s01  scene sc1  beat b1  key opening  plays 0 to 4 s  bound 4 s, planned 4 s",
            unheard,
            "insert i01 over s01 at 1 s  scene sc1  plays 1 to 2 s  bound 1 s, planned 1 s",
            unheard,
            "shot s02  scene sc1  beat b1  plays 4 to 8 s  no take (missing): a gap  bound 4 s, "
            "planned 4 s",
            "shot s03  scene sc1  beat b2  skipped (refused): plays no time  bound 0 s, "
            "planned 4 s",
            "shot s04  scene sc2  beat b2  plays 8 to 12 s  bound 4 s, planned 4 s",
            "  speech speech_words_missed (open): stem v1: 60% of the scripted words heard",
        ]

    def test_a_song_names_the_section_each_shot_starts_in(
        self, make_subject: MakeSubject, tmp_path: Path
    ) -> None:
        song = {
            "file": "song.wav",
            "length_s": 16,
            "sections": [{"name": "intro", "start_s": 0}, {"name": "chorus", "start_s": 6}],
        }
        subject = make_subject({**MUSIC_VIDEO, "brief.song": song})
        lines = cut_lines(subject, harbour_cut(tmp_path)).splitlines()
        assert "section intro" in lines[2]
        assert "section chorus" in lines[-2]
        assert "section" not in lines[0] + lines[1]


class TestTheRoundFolder:
    def test_it_holds_the_cut_the_sheets_the_checks_and_the_motion(
        self, make_subject: MakeSubject, tmp_path: Path
    ) -> None:
        folder = tmp_path / "round"
        report = write_cut_view(make_subject(), harbour_cut(tmp_path), folder, Fakes("s01").tools)
        names = sorted(path.name for path in folder.iterdir())
        assert names == ["cut.txt", "cut_checks.txt", "motion.txt", "sheet-01.png", "sheets.txt"]
        assert report.text().splitlines()[1] == (
            f"sheets: 1 contact sheet of 9 frames, mapped in {folder / 'sheets.txt'}"
        )
        assert report.near_static == 2

    def test_the_checks_say_why_one_did_not_run(
        self, make_subject: MakeSubject, tmp_path: Path
    ) -> None:
        folder = tmp_path / "round"
        write_cut_view(make_subject(), harbour_cut(tmp_path), folder, Fakes("s01").tools)
        checks = (folder / "cut_checks.txt").read_text(encoding="utf-8").splitlines()
        assert checks == [
            "cut.moving_near_static: 0 findings",
            "cut.no_worse_than_plan: not run: the plan holds no shot i01 of test-bound",
        ]

    def test_the_checks_quote_what_they_found(
        self, make_subject: MakeSubject, tmp_path: Path
    ) -> None:
        folder = tmp_path / "round"
        # s01 pushes in in the plan, and its take does not move.
        report = write_cut_view(make_subject(), harbour_cut(tmp_path), folder, Fakes().tools)
        checks = (folder / "cut_checks.txt").read_text(encoding="utf-8").splitlines()
        assert checks[0] == "cut.moving_near_static: 1 finding"
        assert checks[1].startswith("  shots[0].camera.movement: ")
        assert report.findings == 1

    def test_the_motion_of_each_window(self) -> None:
        text = motion_text((Motion("s01", 15.0, False), Motion("s04", None, False)), DATA)
        assert text.splitlines() == [
            "motion: the mean difference of grey levels; near-static under 0.4 (UNTESTED as a "
            "threshold)",
            "s01  15.00",
            "s04  unmeasured: fewer than two frames in the window",
        ]


@pytest.fixture
def bound_example(suite_example: SuiteExample, tmp_path: Path) -> Path:
    """The harbour manifest of the contract, with each of its takes made by ffmpeg."""
    document = suite_example("assembly-manifest", "generated-short")
    folder = tmp_path / "bound"
    for each in document["shots"]:
        take = folder / "media" / each["file"]
        take.parent.mkdir(parents=True, exist_ok=True)
        lavfi_clip(take, seconds=4.0)
    path = folder / "bound.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


@needs_ffmpeg
class TestTheCommand:
    def test_view_writes_the_cut_beside_the_view(
        self, run_review: Run, package: Path, bound_example: Path, tmp_path: Path
    ) -> None:
        folder = tmp_path / "round"
        status, out, err = run_review("view", package, folder, "--cut", bound_example)
        assert (status, err) == (0, "")
        assert "cut: 4 shots of harbour-morning-bound-1" in out
        for name in ("view.json", "cut.txt", "sheet-01.png", "cut_checks.txt", "motion.txt"):
            assert (folder / name).is_file(), name
        hook = (folder / "cut.txt").read_text(encoding="utf-8").splitlines()[1]
        assert hook.startswith("hook deadline: 3 s for the social family")

    def test_plan_with_a_cut_plans_the_cut_round(
        self, run_review: Run, package: Path, bound_example: Path
    ) -> None:
        status, out, _ = run_review("plan", package, "--cut", bound_example)
        assert status == 0
        assert "round: the bound cut, read by the cut pass alone" in out.splitlines()
        _, out, _ = run_review("plan", package, "--cut", bound_example, "--json")
        assert json.loads(out)["cut"] is True


def test_plan_refuses_a_cut_that_cannot_be_read(
    run_review: Run, package: Path, tmp_path: Path
) -> None:
    broken = tmp_path / "bound.json"
    broken.write_text("{}", encoding="utf-8")
    status, _, err = run_review("plan", package, "--cut", broken)
    assert status == 2
    assert "bound.json" in err
