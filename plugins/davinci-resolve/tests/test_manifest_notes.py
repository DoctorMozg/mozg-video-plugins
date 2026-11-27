"""dvr-manifest notes: which shots a viewer's note may mean, and the frames that show it."""

from __future__ import annotations

import argparse
import io
import subprocess
from fractions import Fraction
from pathlib import Path

import pytest
from conform_model_docs import (
    empty_plan,
    gap_segment,
    insert_placement,
    picture_file,
    project,
    shot_segment,
)
from dvrkit.conform_model import ConformPlan
from dvrkit.conform_values import Segment
from dvrkit.deliver import DeliveryError
from dvrkit.manifest_notes import (
    FfmpegFrames,
    Master,
    NoteMapper,
    NotesError,
    NotesRequest,
    Placed,
    execute_notes,
    map_note,
    parse_notes,
    parse_stamp,
    placements,
    read_master,
)
from dvrkit.probe import Kind, MediaFacts, Rate, VideoFacts
from dvrkit.strict_json import loads_strict
from media_files import MAKE_TIMEOUT_S, requires_ffmpeg

FPS = 30
PLAN_RATE = Rate(FPS, 1)
TAKE = "/work/media/take_a.mov"
PROG = "dvr-manifest"


def shot(shot_id: str, start: int, frames: int, *, source_in: int = 0) -> Segment:
    return shot_segment(
        shot_id=shot_id,
        media_key=f"shot:{shot_id}",
        start_frame=start,
        frames=frames,
        source_in=source_in,
        source_out=source_in + frames,
    )


def film() -> ConformPlan:
    """15 s at 30 fps: s01 to 4.5 s, s02 to 8 s, a gap to 10 s, s04 to the end from the take s02
    came from, and the insert i01 on V2 from 11 s to 13 s."""
    take = {"path": TAKE, "frames": 300, "fps": "30/1"}
    return empty_plan(
        project=project(timeline_fps=FPS),
        media=(
            picture_file(key="shot:s01", frames=135, fps="30/1"),
            picture_file(key="shot:s02", **take),
            picture_file(key="shot:s04", **take),
            picture_file(key="shot:i01", path="/work/media/i01.mov", frames=60, fps="30/1"),
        ),
        segments=(
            shot("s01", 0, 135),
            shot("s02", 135, 105),
            gap_segment(shot_id="s03", start_frame=240, frames=60),
            shot("s04", 300, 150, source_in=150),
        ),
        inserts=(insert_placement(start_frame=330, frames=60, source_in=0, source_out=60),),
    )


FILM_FRAMES = 450


def master_facts(
    *, kind: Kind = "video", rate: Rate | None = PLAN_RATE, frames: int | None = FILM_FRAMES
) -> MediaFacts:
    video = VideoFacts(r_frame_rate=rate, frames=frames)
    return MediaFacts(path=Path("/work/master.mov"), kind=kind, video=video)


class FakeProber:
    def __init__(self, facts: MediaFacts) -> None:
        self.facts = facts
        self.paths: list[Path] = []

    def probe(self, path: Path) -> MediaFacts:
        self.paths.append(path)
        return self.facts


class FakeGrabber:
    """Writes a stand-in picture per frame; `fail_at` is a frame ffmpeg gives no picture for."""

    def __init__(self, fail_at: int | None = None) -> None:
        self.frames: list[int] = []
        self.fail_at = fail_at

    def grab(self, master: Master, frame: int, out: Path) -> None:
        if frame == self.fail_at:
            raise DeliveryError(f"ffmpeg wrote no cover for frame {frame}")
        self.frames.append(frame)
        out.write_bytes(b"picture")


@pytest.fixture
def work(tmp_path: Path) -> Path:
    folder = tmp_path / "work"
    folder.mkdir()
    (folder / "plan.json").write_text(film().to_json(), encoding="utf-8")
    (folder / "master.mov").write_bytes(b"master")
    return folder


@pytest.fixture
def grabber() -> FakeGrabber:
    return FakeGrabber()


@pytest.fixture
def prober() -> FakeProber:
    return FakeProber(master_facts())


def args_for(work: Path, notes: str, out: str = "frames") -> argparse.Namespace:
    (work / "notes.txt").write_text(notes, encoding="utf-8")
    return argparse.Namespace(
        plan=work / "plan.json",
        master=work / "master.mov",
        notes=work / "notes.txt",
        out=work / out,
    )


def run(
    work: Path, notes: str, prober: FakeProber, grabber: FakeGrabber, out: str = "frames"
) -> tuple[int, str, str]:
    stdout, stderr = io.StringIO(), io.StringIO()
    mapper = NoteMapper(prober, grabber)
    code = execute_notes(args_for(work, notes, out), stdout, stderr, PROG, mapper)
    return code, stdout.getvalue(), stderr.getvalue()


class TestStamps:
    @pytest.mark.parametrize(
        ("stamp", "seconds"),
        [
            ("0", 0),
            ("42", 42),
            ("75", 75),
            ("0:42", 42),
            ("1:05", 65),
            ("1:02:03", 3723),
            ("4.5", Fraction(9, 2)),
            ("0:04.25", Fraction(17, 4)),
            ("999:59:59.999999", Fraction(3599999999999, 1000000)),
        ],
    )
    def test_a_time_is_read_exactly(self, stamp: str, seconds: Fraction) -> None:
        assert parse_stamp(stamp) == seconds

    @pytest.mark.parametrize(
        ("stamp", "says"),
        [
            ("", "is no time"),
            ("4s", "is no time"),
            ("-1", "is no time"),
            (":42", "is no time"),
            ("4.", "is no time"),
            ("1e3", "is no time"),
            ("inf", "is no time"),
            ("1:2:3:4", "is no time"),
            ("1234567", "is no time"),
            ("1.1234567", "is no time"),
            ("1000:00:00", "is no time"),
            ("١٢", "is no time"),
            ("1:60", "more than a minute holds"),
            ("1:75.5", "more than a minute holds"),
            ("1:60:00", "more than an hour holds"),
        ],
        ids=repr,
    )
    def test_anything_else_is_refused(self, stamp: str, says: str) -> None:
        with pytest.raises(ValueError, match=says):
            parse_stamp(stamp)


class TestNoteFile:
    def test_each_line_is_a_time_and_its_text_and_line_numbers_are_kept(self) -> None:
        text = "# notes on the cut\r\n\r\n0:04  the face is wrong \r\n12\tlogo\n  13\n"

        notes = parse_notes(text)

        assert [(n.line, n.stamp, n.at, n.text) for n in notes] == [
            (3, "0:04", Fraction(4), "the face is wrong"),
            (4, "12", Fraction(12), "logo"),
            (5, "13", Fraction(13), ""),
        ]

    def test_a_bad_line_names_its_number(self) -> None:
        with pytest.raises(NotesError, match=r"^line 2 of the notes: 'four' is no time"):
            parse_notes("0:04 fine\nfour seconds in, the sky flickers\n")

    @pytest.mark.parametrize("text", ["", "\n\n", "# only a comment\n"], ids=repr)
    def test_notes_without_a_note_are_refused(self, text: str) -> None:
        with pytest.raises(NotesError, match="the notes hold no note"):
            parse_notes(text)


class TestPlacements:
    def test_the_shots_gaps_and_inserts_come_by_start_with_their_tracks(self) -> None:
        assert placements(film()) == (
            Placed("s01", "sc1", 1, 0, 135),
            Placed("s02", "sc1", 1, 135, 240),
            Placed("s03", "sc1", 1, 240, 300, gap=True),
            Placed("s04", "sc1", 1, 300, 450),
            Placed("i01", "sc1", 2, 330, 390),
        )

    def test_an_insert_comes_after_the_shot_it_starts_with_and_before_a_later_one(self) -> None:
        plan = empty_plan(
            project=project(timeline_fps=FPS),
            media=(
                picture_file(key="shot:s01", frames=60),
                picture_file(key="shot:s02", frames=30),
                picture_file(key="shot:i01", path="/work/media/i01.mov", frames=30),
            ),
            segments=(shot("s01", 0, 60), shot("s02", 60, 30)),
            inserts=(insert_placement(start_frame=0, frames=30, source_in=0, source_out=30),),
        )

        assert [p.shot_id for p in placements(plan)] == ["s01", "i01", "s02"]


MASTER = Master(Path("/work/master.mov"), FPS, FILM_FRAMES)


def mapped(stamp: str) -> tuple[int, tuple[int, int], list[str]]:
    [note] = parse_notes(f"{stamp} note\n")
    found = map_note(note, MASTER, placements(film()))
    return found.frame, (found.first, found.end), [shot.shot_id for shot in found.candidates]


class TestWindow:
    @pytest.mark.parametrize(
        ("stamp", "frame", "window", "shots"),
        [
            ("0", 0, (0, 60), ["s01"]),
            ("4", 120, (90, 180), ["s01", "s02"]),
            ("4.6", 138, (108, 198), ["s01", "s02"]),
            ("4.01", 120, (90, 181), ["s01", "s02"]),
            ("9", 270, (240, 330), ["s03", "s04"]),
            ("11", 330, (300, 390), ["s04", "i01"]),
            ("14", 420, (390, 450), ["s04"]),
            ("14.99", 449, (419, 450), ["s04"]),
        ],
        ids=[
            "the first second",
            "a cut half a second after the note",
            # The plan holds no transition; a dissolve laid over the cut by hand shows both.
            "a dissolve over the cut",
            "a window ending inside a frame keeps that frame",
            "a gap, and an insert starting where the window ends",
            "a take used twice is the use at the note",
            "the last second, and an insert ending where the window starts",
            "the last frame",
        ],
    )
    def test_every_shot_meeting_the_window_is_listed(
        self, stamp: str, frame: int, window: tuple[int, int], shots: list[str]
    ) -> None:
        assert mapped(stamp) == (frame, window, shots)

    def test_the_frame_is_the_one_on_screen_counted_without_rounding_error(self) -> None:
        assert mapped("4.1")[0] == 123
        assert mapped("4.0999")[0] == 122

    @pytest.mark.parametrize("stamp", ["15", "0:15.5", "1:00:00"])
    def test_a_note_at_or_past_the_end_is_refused(self, stamp: str) -> None:
        with pytest.raises(NotesError, match=r"past the master's last frame 449 \(14\.97 s\)"):
            mapped(stamp)


class TestMaster:
    @pytest.mark.parametrize(
        ("rate", "shown"),
        [(Rate(25, 1), "25/1"), (Rate(30000, 1001), "30000/1001"), (Rate(30, 7), "30/7")],
    )
    def test_a_master_at_another_rate_is_refused(self, rate: Rate, shown: str) -> None:
        with pytest.raises(NotesError, match=f"runs at {shown} fps and the plan at 30: it was not"):
            read_master(Path("m.mov"), FPS, FakeProber(master_facts(rate=rate)))

    @pytest.mark.parametrize(
        "facts",
        [
            master_facts(kind="image"),
            master_facts(rate=None),
            MediaFacts(path=Path("m"), kind="audio"),
        ],
        ids=["a still", "no rate", "no picture"],
    )
    def test_a_file_without_moving_pictures_is_refused(self, facts: MediaFacts) -> None:
        with pytest.raises(NotesError, match="is no video with a frame rate"):
            read_master(Path("m.mov"), FPS, FakeProber(facts))

    def test_the_duration_gives_the_length_when_no_frame_count_was_read(self) -> None:
        facts = MediaFacts(
            path=Path("m"),
            kind="video",
            duration_s=14.99,
            video=VideoFacts(r_frame_rate=PLAN_RATE),
        )

        assert read_master(Path("m.mov"), FPS, FakeProber(facts)).frames == 450

    @pytest.mark.parametrize("frames", [None, 0])
    def test_a_master_that_does_not_say_its_length_is_refused(self, frames: int | None) -> None:
        with pytest.raises(NotesError, match="does not say how many frames it holds"):
            read_master(Path("m.mov"), FPS, FakeProber(master_facts(frames=frames)))


class TestRun:
    def test_one_picture_per_frame_and_the_report_are_written(
        self, work: Path, prober: FakeProber, grabber: FakeGrabber
    ) -> None:
        code, out, err = run(work, "4 the face is wrong\n4.0 still wrong\n", prober, grabber)

        assert (code, err) == (0, "")
        assert grabber.frames == [0, 120, 135]
        assert sorted(p.name for p in (work / "frames").iterdir()) == [
            "f000000.png",
            "f000120.png",
            "f000135.png",
            "notes.json",
        ]
        assert prober.paths == [work / "master.mov"]
        assert out == (
            "line 1 at 4 (master frame 120): the face is wrong; 2 shot(s) in 3.00-6.00 s\n"
            "  s01 on V1, 0.00-4.50 s, cut at frame 0\n"
            "  s02 on V1, 4.50-8.00 s, cut at frame 135\n"
            "line 2 at 4.0 (master frame 120): still wrong; 2 shot(s) in 3.00-6.00 s\n"
            "  s01 on V1, 0.00-4.50 s, cut at frame 0\n"
            "  s02 on V1, 4.50-8.00 s, cut at frame 135\n"
            f"frames and notes.json: {work / 'frames'}\n"
        )

    def test_the_report_keeps_the_master_frame_with_every_candidate(
        self, work: Path, prober: FakeProber, grabber: FakeGrabber
    ) -> None:
        run(work, "# check\n9 black here\n", prober, grabber)

        report = loads_strict((work / "frames" / "notes.json").read_text(encoding="utf-8"))
        assert isinstance(report, dict)
        assert report["plan"]["frames"] == FILM_FRAMES
        assert len(report["plan"]["sha256"]) == 64
        assert report["master"] == {"path": str(work / "master.mov"), "fps": 30, "frames": 450}
        assert (report["notes_version"], report["window_s"], report["warnings"]) == (
            1,
            {"before": 1, "after": 2},
            [],
        )
        assert report["notes"] == [
            {
                "line": 2,
                "stamp": "9",
                "at_s": 9.0,
                "text": "black here",
                "master_frame": 270,
                "frame": "f000270.png",
                "window_frames": [240, 330],
                "candidates": [
                    {
                        "shot_id": "s03",
                        "scene_id": "sc1",
                        "track": "V1",
                        "gap": True,
                        "start_frame": 240,
                        "end_frame": 300,
                        "start_s": 8.0,
                        "end_s": 10.0,
                        "cut_frame": "f000240.png",
                    },
                    {
                        "shot_id": "s04",
                        "scene_id": "sc1",
                        "track": "V1",
                        "gap": False,
                        "start_frame": 300,
                        "end_frame": 450,
                        "start_s": 10.0,
                        "end_s": 15.0,
                        "cut_frame": "f000300.png",
                    },
                ],
            }
        ]

    def test_a_master_longer_than_the_plan_is_mapped_with_a_warning(
        self, work: Path, grabber: FakeGrabber
    ) -> None:
        code, out, _ = run(work, "1 x\n", FakeProber(master_facts(frames=480)), grabber)

        warning = (
            "the master holds 480 frames and the plan 450: the cuts are where the plan lays "
            "them, so check them on the frames"
        )
        assert code == 0
        assert out.startswith(f"warn: {warning}\n")
        report = loads_strict((work / "frames" / "notes.json").read_text(encoding="utf-8"))
        assert isinstance(report, dict)
        assert report["warnings"] == [warning]

    def test_a_frame_that_fails_leaves_what_was_written_and_ends_with_status_one(
        self, work: Path, prober: FakeProber
    ) -> None:
        code, out, err = run(work, "4 x\n", prober, FakeGrabber(fail_at=135))

        folder = work / "frames"
        assert (code, out) == (1, "")
        assert err == (
            f"{PROG}: ffmpeg wrote no cover for frame 135; what was written stays in {folder}\n"
        )
        assert sorted(p.name for p in folder.iterdir()) == ["f000000.png", "f000120.png"]


class TestRefusals:
    """Each ends with status two and writes nothing: every input is read before the folder."""

    @pytest.mark.parametrize(
        ("notes", "facts", "says"),
        [
            ("4 x\n15 too late\n", master_facts(), "line 2 of the notes: 15 is frame 450, past"),
            ("4 x\nlater x\n", master_facts(), "line 2 of the notes: 'later' is no time"),
            ("4 x\n", master_facts(rate=Rate(24, 1)), "runs at 24/1 fps and the plan at 30"),
        ],
        ids=["a note past the end", "a bad time", "a master of another timeline"],
    )
    def test_a_bad_input_writes_nothing(
        self, work: Path, grabber: FakeGrabber, notes: str, facts: MediaFacts, says: str
    ) -> None:
        code, out, err = run(work, notes, FakeProber(facts), grabber)

        assert (code, out, grabber.frames) == (2, "", [])
        assert err.startswith(f"{PROG}: ")
        assert says in err
        assert not (work / "frames").exists()

    def test_a_folder_that_exists_is_not_written_into(
        self, work: Path, prober: FakeProber, grabber: FakeGrabber
    ) -> None:
        (work / "frames").mkdir()

        code, _, err = run(work, "4 x\n", prober, grabber)

        assert (code, grabber.frames) == (2, [])
        assert err == f"{PROG}: {work / 'frames'} exists already: name a new folder\n"
        assert list((work / "frames").iterdir()) == []

    def test_a_folder_in_a_missing_one_is_not_made(
        self, work: Path, prober: FakeProber, grabber: FakeGrabber
    ) -> None:
        code, _, err = run(work, "4 x\n", prober, grabber, out="gone/frames")

        assert (code, grabber.frames) == (2, [])
        assert err.startswith(f"{PROG}: {work / 'gone/frames'} cannot be made (")
        assert not (work / "gone").exists()

    def test_a_plan_that_is_no_plan_is_refused(
        self, work: Path, prober: FakeProber, grabber: FakeGrabber
    ) -> None:
        (work / "plan.json").write_text("{}", encoding="utf-8")

        code, _, err = run(work, "4 x\n", prober, grabber)

        assert (code, prober.paths) == (2, [])
        assert err.startswith(f"{PROG}: ")

    def test_missing_notes_are_named(
        self, work: Path, prober: FakeProber, grabber: FakeGrabber
    ) -> None:
        args = args_for(work, "4 x\n")
        args.notes = work / "gone.txt"
        err = io.StringIO()

        code = execute_notes(args, io.StringIO(), err, PROG, NoteMapper(prober, grabber))

        assert (code, prober.paths) == (2, [])
        assert err.getvalue().startswith(f"{PROG}: the notes not found: ")

    @pytest.mark.parametrize("field", ["plan", "master", "notes"])
    def test_a_request_takes_paths_only(self, field: str) -> None:
        paths = {"plan": Path("p"), "master": Path("m"), "notes": Path("n")}

        with pytest.raises(ValueError, match=f"^{field} must be a Path, got 'x'$"):
            NotesRequest(**{**paths, field: "x"})  # type: ignore[arg-type]


def luma_ramp(folder: Path, frames: int = 50) -> Path:
    """A 30 fps H.264 master whose frame N is grey 16 + 4N, with a keyframe every 25 frames."""
    path = folder / "ramp.mp4"
    source = f"nullsrc=s=16x16:r={FPS},format=gray,geq=lum='16+N*4'"
    command = ["ffmpeg", "-nostdin", "-v", "error", "-n", "-f", "lavfi", "-i", source]
    command += ["-frames:v", str(frames), "-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv420p"]
    command += ["-g", "25", str(path)]
    subprocess.run(command, check=True, capture_output=True, timeout=MAKE_TIMEOUT_S)
    return path


def grey_of(picture: Path) -> int:
    """The frame number a picture of the ramp shows, read from its last byte."""
    return round((picture.read_bytes()[-1] - 16) / 4)


@pytest.fixture(scope="module")
def ramp(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return luma_ramp(tmp_path_factory.mktemp("ramp"))


@requires_ffmpeg
class TestRealFrames:
    @pytest.mark.parametrize("frame", [0, 1, 2, 5, 24, 25, 26, 41, 49])
    def test_the_picture_is_the_frame_asked_for(
        self, ramp: Path, tmp_path: Path, frame: int
    ) -> None:
        picture = tmp_path / f"{frame}.ppm"

        FfmpegFrames().grab(Master(ramp, FPS, 50), frame, picture)

        assert grey_of(picture) == frame

    def test_the_command_maps_notes_on_a_real_master(self, ramp: Path, tmp_path: Path) -> None:
        plan = empty_plan(
            project=project(timeline_fps=FPS),
            media=(
                picture_file(key="shot:s01", frames=25, fps="30/1"),
                picture_file(key="shot:s02", frames=25, fps="30/1"),
            ),
            segments=(shot("s01", 0, 25), shot("s02", 25, 25)),
        )
        (tmp_path / "plan.json").write_text(plan.to_json(), encoding="utf-8")
        (tmp_path / "notes.txt").write_text("0.8 a cut just after\n", encoding="utf-8")
        args = argparse.Namespace(
            plan=tmp_path / "plan.json",
            master=ramp,
            notes=tmp_path / "notes.txt",
            out=tmp_path / "frames",
        )

        code = execute_notes(args, io.StringIO(), io.StringIO(), PROG)

        assert code == 0
        names = sorted(p.name for p in (tmp_path / "frames").iterdir())
        assert names == ["f000000.png", "f000024.png", "f000025.png", "notes.json"]
        assert (tmp_path / "frames" / "f000024.png").read_bytes().startswith(b"\x89PNG")
