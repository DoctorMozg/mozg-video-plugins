"""The review copy of a master: the ffmpeg call, where the file lands and the checks after it."""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from dvrkit.deliver import VERTICAL_1080X1920_30, DeliveryError, Loudness
from dvrkit.deliver_run import Deliverer
from dvrkit.probe_rules import QcFinding
from dvrkit.render_review import (
    DISCOVERER,
    LOUDNESS_TOLERANCE_LU,
    ReviewCopy,
    ReviewError,
    ReviewOutcome,
    encode_command,
    gstreamer_sound,
    review_path,
)
from dvrkit.render_view import review_lines, review_payload
from media_files import ClipSpec, make_clip, requires_ffmpeg

MASTER_LUFS = -14.0
# gst-discoverer-1.0 1.24.2 on an H.264/AAC MP4, trimmed to the stream lines (2026-11-02).
HEARD = """Properties:
  Duration: 0:00:01.000000000
  container #0: Quicktime
    video #1: H.264 (High Profile)
      Width: 64
    audio #2: MPEG-4 AAC
      Channels: 1 (unknown layout)
"""
# The same tool on an MP4 without sound.
MUTE = """Properties:
  container #0: Quicktime
    video #1: H.264 (High Profile)
      Width: 64
"""
# And on a path it cannot read: it still exits 0.
UNREAD = """Analyzing file:///renders/m_review.mp4
Done discovering file:///renders/m_review.mp4
An error was encountered while discovering the file
 Resource not found.
"""


@dataclass
class Programs:
    """Stands in for ffmpeg, which writes its output file, and for gst-discoverer-1.0."""

    report: str = HEARD
    encode_fails: bool = False
    writes: bytes = b"mp4"
    discover_fails: bool = False
    calls: list[list[str]] = field(default_factory=list)

    def __call__(self, argv: Sequence[str], **options: Any) -> subprocess.CompletedProcess[bytes]:  # noqa: ANN401
        command = list(argv)
        self.calls.append(command)
        if command[0] == "ffmpeg":
            return self._ffmpeg(command)
        if self.discover_fails:
            raise subprocess.TimeoutExpired(command, 60)
        return subprocess.CompletedProcess(command, 0, self.report.encode(), b"")

    def _ffmpeg(self, command: list[str]) -> subprocess.CompletedProcess[bytes]:
        if self.encode_fails:
            raise subprocess.CalledProcessError(1, command, b"", b"Invalid data found")
        Path(command[-1]).write_bytes(self.writes)
        return subprocess.CompletedProcess(command, 0, b"", b"")


def levels(master: float = MASTER_LUFS, review: float = MASTER_LUFS) -> Callable[[Path], Loudness]:
    def measure(path: Path) -> Loudness:
        integrated = review if path.name.endswith("_review.mp4") else master
        return Loudness(integrated=integrated, true_peak=-1.0)

    return measure


def installed(program: str) -> str | None:
    return f"/usr/bin/{program}"


def missing(program: str) -> str | None:
    return None


@pytest.fixture
def master(tmp_path: Path) -> Path:
    path = tmp_path / "m.mov"
    path.write_bytes(b"prores")
    return path


def copy_with(
    programs: Programs,
    measure: Callable[[Path], Loudness] | None = None,
    which: Callable[[str], str | None] = installed,
) -> ReviewCopy:
    return ReviewCopy(measure or levels(), programs, which)


def codes(outcome: ReviewOutcome) -> list[tuple[str, str]]:
    return [(finding.level, finding.code) for finding in outcome.findings]


class TestEncode:
    def test_the_copy_lands_beside_the_master_under_its_review_name(self, master: Path) -> None:
        outcome = copy_with(Programs()).make(master)
        assert outcome.review == master.with_name("m_review.mp4")
        assert outcome.review.read_bytes() == b"mp4"
        assert sorted(path.name for path in master.parent.iterdir()) == ["m.mov", "m_review.mp4"]

    def test_the_call_is_h264_and_aac_at_256k_with_no_tags_and_no_filter(self) -> None:
        command = encode_command(Path("/r/m.mov"), Path("/r/out.part"))
        assert command[:7] == ["ffmpeg", "-nostdin", "-v", "error", "-n", "-i", "/r/m.mov"]
        assert command[-3:] == ["-f", "mp4", "/r/out.part"]
        joined = " ".join(command)
        assert "-map 0:v:0 -map 0:a:0" in joined
        assert "-c:v libx264" in joined
        assert "-c:a aac -b:a 256k" in joined
        assert "-map_metadata -1" in joined
        assert "-af" not in command

    def test_an_existing_copy_is_never_replaced(self, master: Path) -> None:
        review_path(master).write_bytes(b"older")
        programs = Programs()
        with pytest.raises(ReviewError, match="refusing to overwrite existing file"):
            copy_with(programs).make(master)
        assert (review_path(master).read_bytes(), programs.calls) == (b"older", [])

    def test_a_failed_encode_leaves_nothing_behind(self, master: Path) -> None:
        with pytest.raises(ReviewError, match=r"^no review copy of m\.mov: ffmpeg failed"):
            copy_with(Programs(encode_fails=True)).make(master)
        assert [path.name for path in master.parent.iterdir()] == ["m.mov"]

    @pytest.mark.parametrize(
        ("make", "says"),
        [
            (lambda path: None, "cannot read the master"),
            (lambda path: path.mkdir(), "is not a file with content"),
            (lambda path: path.write_bytes(b""), "is not a file with content"),
        ],
        ids=["missing", "folder", "empty"],
    )
    def test_a_master_that_is_no_file_is_refused(
        self, tmp_path: Path, make: Callable[[Path], object], says: str
    ) -> None:
        path = tmp_path / "m.mov"
        make(path)
        with pytest.raises(ReviewError, match=says):
            copy_with(Programs()).make(path)

    def test_a_relative_master_is_refused(self) -> None:
        with pytest.raises(ValueError, match="the master must be an absolute Path"):
            copy_with(Programs()).make(Path("m.mov"))

    def test_construction_is_checked(self) -> None:
        with pytest.raises(ValueError, match="a loudness meter, a runner and a program lookup"):
            ReviewCopy(None, Programs())  # type: ignore[arg-type]


class TestGstreamer:
    @pytest.mark.parametrize(("report", "heard"), [(HEARD, True), (MUTE, False)])
    def test_reads_the_measured_report(self, report: str, heard: bool) -> None:
        assert gstreamer_sound(report) is heard

    def test_a_report_of_a_failure_is_no_answer(self) -> None:
        with pytest.raises(
            ReviewError, match=r"^GStreamer cannot read the file: Resource not found\.$"
        ):
            gstreamer_sound(UNREAD)

    def test_a_copy_that_gstreamer_plays_with_sound_passes(self, master: Path) -> None:
        outcome = copy_with(Programs()).make(master)
        assert (outcome.gstreamer_audio, outcome.findings, outcome.failed) == (True, (), False)

    @pytest.mark.parametrize(
        ("programs", "which", "audio", "found"),
        [
            (Programs(report=MUTE), installed, False, ("fail", "gstreamer_no_audio")),
            (Programs(report=UNREAD), installed, False, ("fail", "gstreamer_unreadable")),
            (Programs(discover_fails=True), installed, None, ("warn", "gstreamer_unchecked")),
            (Programs(), missing, None, ("warn", "gstreamer_unchecked")),
        ],
        ids=["mute", "unreadable", "no answer", "not installed"],
    )
    def test_what_gstreamer_says(
        self,
        master: Path,
        programs: Programs,
        which: Callable[[str], str | None],
        audio: bool | None,
        found: tuple[str, str],
    ) -> None:
        outcome = copy_with(programs, which=which).make(master)
        assert (outcome.gstreamer_audio, codes(outcome)) == (audio, [found])

    def test_the_copy_is_kept_when_a_check_fails(self, master: Path) -> None:
        outcome = copy_with(Programs(report=MUTE)).make(master)
        assert outcome.failed
        assert outcome.review.is_file()

    def test_the_discoverer_is_asked_about_the_copy(self, master: Path) -> None:
        programs = Programs()
        copy_with(programs).make(master)
        assert programs.calls[-1] == [DISCOVERER, str(review_path(master))]


class TestLoudness:
    @pytest.mark.parametrize("shift", [0.0, LOUDNESS_TOLERANCE_LU, -LOUDNESS_TOLERANCE_LU])
    def test_a_copy_within_the_tolerance_passes(self, master: Path, shift: float) -> None:
        outcome = copy_with(Programs(), levels(review=MASTER_LUFS + shift)).make(master)
        assert (outcome.master_lufs, outcome.review_lufs, outcome.findings) == (
            MASTER_LUFS,
            MASTER_LUFS + shift,
            (),
        )

    def test_a_copy_further_off_fails(self, master: Path) -> None:
        outcome = copy_with(Programs(), levels(review=MASTER_LUFS - 0.6)).make(master)
        assert outcome.findings == (
            QcFinding(
                "fail",
                "loudness_changed",
                "the copy measures -14.6 LUFS against the master's -14.0 LUFS, "
                "0.6 LU apart (allowed 0.5)",
            ),
        )

    def test_a_meter_that_fails_leaves_the_level_unchecked(self, master: Path) -> None:
        def broken(path: Path) -> Loudness:
            raise DeliveryError("ebur128 printed no summary")

        outcome = copy_with(Programs(), broken).make(master)
        assert (outcome.master_lufs, outcome.review_lufs, codes(outcome)) == (
            None,
            None,
            [("warn", "loudness_unchecked")],
        )


class TestPage:
    def test_the_first_line_is_the_copy(self, master: Path) -> None:
        lines = review_lines(copy_with(Programs()).make(master))
        assert lines == [
            str(review_path(master)),
            "loudness: -14.0 LUFS, master -14.0 LUFS",
            "review: done (0 fail, 0 warn)",
        ]

    def test_a_failure_is_said_and_the_file_kept(self, master: Path) -> None:
        lines = review_lines(copy_with(Programs(report=MUTE)).make(master))
        assert lines[0] == str(review_path(master))
        assert lines[-1] == "review: failed, the file is kept (1 fail, 0 warn)"
        assert lines[-2].startswith("[FAIL] gstreamer_no_audio: GStreamer finds no sound")

    def test_the_payload(self, master: Path) -> None:
        payload = review_payload(copy_with(Programs(report=MUTE)).make(master))
        assert payload == {
            "review": str(review_path(master)),
            "master": str(master),
            "master_lufs": MASTER_LUFS,
            "review_lufs": MASTER_LUFS,
            "gstreamer_audio": False,
            "findings": [
                {
                    "level": "fail",
                    "code": "gstreamer_no_audio",
                    "message": "GStreamer finds no sound in m_review.mp4, "
                    "so its players would play it mute",
                }
            ],
            "ok": False,
        }


requires_gstreamer = pytest.mark.skipif(
    shutil.which(DISCOVERER) is None, reason=f"{DISCOVERER} is needed for the real check"
)


@requires_ffmpeg
@requires_gstreamer
def test_a_real_prores_master_gets_a_copy_with_sound(tmp_path: Path) -> None:
    spec = ClipSpec(
        name="m.mov",
        video_codec="prores_ks",
        pix_fmt="yuv422p10le",
        audio_codec="pcm_s24le",
    )
    master = make_clip(tmp_path, spec)
    outcome = ReviewCopy(Deliverer(VERTICAL_1080X1920_30).measure_loudness).make(master)
    facts = Deliverer(VERTICAL_1080X1920_30).probe(outcome.review)
    assert (facts.video_codec, facts.audio_codec, facts.channels) == ("h264", "aac", 2)
    assert (outcome.gstreamer_audio, outcome.findings) == (True, ())
