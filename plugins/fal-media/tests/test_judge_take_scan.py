"""The scan of a whole take: what it measures, how it is stored and read back, what it refuses."""

from __future__ import annotations

import copy
import json
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from fal_fetch_docs import requires_ffmpeg
from fal_scan_docs import (
    WIDE,
    Clips,
    PaintingRunner,
    clips,
    encode,
    held,
    inverse,
    painting,
    ramp,
    scenes,
    shot,
    solid,
)
from falkit.fetch_process import ProcessResult, SubprocessRunner
from falkit.judge_raster import RasterError
from falkit.judge_scan import ScanEvent
from falkit.judge_scan_render import describe_event, scan_lines
from falkit.judge_take_scan import (
    SCAN_VERSION,
    ScanDocumentError,
    TakeScan,
    scan_from_document,
    scan_take,
)
from falkit.motion_thresholds import MotionThresholds, shipped_thresholds


def sized(width: int, height: int, fine: tuple[int, int, int, int]) -> MotionThresholds:
    """The shipped thresholds at another scan size and impact size: width, height, columns, rows."""
    shipped = shipped_thresholds()
    impact = replace(
        shipped.impact, raster_width=fine[0], raster_height=fine[1], columns=fine[2], rows=fine[3]
    )
    return replace(shipped, raster_width=width, raster_height=height, impact=impact)


# Both passes read 8 x 8 grey pictures here, so that a frame is the 64 pixels the helpers make.
SMALL = sized(8, 8, (8, 8, 8, 6))


class TwoDecodes:
    """A runner whose first call paints one take and whose second paints another."""

    def __init__(self, first: PaintingRunner, second: PaintingRunner) -> None:
        self._runners = [first, second]

    def run(self, args: Sequence[str], timeout: float) -> ProcessResult:
        return self._runners.pop(0).run(args, timeout)


@pytest.fixture
def video(tmp_path: Path) -> Path:
    path = tmp_path / "take.mp4"
    path.write_bytes(b"not read: the runner is a fake")
    return path


@pytest.fixture
def cut_take(video: Path) -> TakeScan:
    return scan_take(video, painting([*shot(30), *shot(30, picture=inverse)]), SMALL)


class TestScanningATake:
    def test_the_take_is_told_by_its_frames_rate_length_and_events(
        self, cut_take: TakeScan
    ) -> None:
        assert cut_take.frames == 60
        assert cut_take.fps == pytest.approx(24)
        assert cut_take.duration_s == pytest.approx(2.5, abs=0.01)
        assert [event.kind for event in cut_take.events] == ["cut"]

    def test_the_time_of_every_frame_is_kept_for_the_legend(self, cut_take: TakeScan) -> None:
        assert len(cut_take.times) == 60
        assert cut_take.times[0] == 0
        assert cut_take.times[-1] == pytest.approx(59 / 24, abs=1e-5)

    def test_the_thresholds_the_scan_used_are_named_in_the_result(self, cut_take: TakeScan) -> None:
        assert cut_take.thresholds_version == "start-1"
        assert cut_take.thresholds_source == shipped_thresholds().source

    def test_the_scan_decodes_at_the_size_the_thresholds_name(self, video: Path) -> None:
        runner = painting(shot(5))

        scan_take(video, runner, SMALL)

        assert "scale=8:8:flags=area,format=gray,showinfo" in runner.calls[0][0]

    def test_the_impact_pass_decodes_again_at_its_own_size(self, video: Path) -> None:
        runner = painting(shot(5))

        scan_take(video, runner, sized(8, 8, (16, 4, 4, 2)))

        assert len(runner.calls) == 2
        assert "scale=16:4:flags=area,format=gray,showinfo" in runner.calls[1][0]

    def test_a_take_scanned_now_says_it_looked_for_impact_onsets(self, cut_take: TakeScan) -> None:
        assert (cut_take.scan_version, cut_take.impact_looked_for) == (SCAN_VERSION, True)
        assert SCAN_VERSION == 2

    def test_two_decodes_that_disagree_on_the_frames_are_refused(self, video: Path) -> None:
        runner = TwoDecodes(painting(shot(10)), painting(shot(5)))

        with pytest.raises(RasterError, match="into 5 frames for the impact pass and 10 for the"):
            scan_take(video, runner, SMALL)

    def test_two_decodes_that_disagree_on_the_times_are_refused(self, video: Path) -> None:
        runner = TwoDecodes(painting(shot(10)), painting(shot(10), rate=25))

        with pytest.raises(RasterError, match="or at other times"):
            scan_take(video, runner, SMALL)

    def test_events_of_a_kind_are_picked_out(self, video: Path) -> None:
        pictures = [
            *shot(30),
            *shot(30, picture=inverse),
            *held(solid(0), 3),
            *shot(5, 33, picture=inverse),
        ]

        found = scan_take(video, painting(pictures), SMALL)

        assert [event.kind for event in found.events_of("cut")] == ["cut"]
        assert {event.kind for event in found.events_of("cut", "black")} == {"cut", "black"}
        assert found.events_of("flash") == ()

    def test_a_calm_take_has_no_events(self, video: Path) -> None:
        assert scan_take(video, painting(shot(40)), SMALL).events == ()

    def test_limits_that_are_not_thresholds_are_refused(self, video: Path) -> None:
        with pytest.raises(ValueError, match="limits must be MotionThresholds"):
            scan_take(video, painting(shot(5)), {"cut_diff": 3})  # type: ignore[arg-type]


class TestTheDocument:
    def test_without_times_it_is_what_a_person_reads(self, cut_take: TakeScan) -> None:
        document = cut_take.as_document(with_times=False)

        assert set(document) == {
            "scan_version",
            "frames",
            "fps",
            "duration_s",
            "events",
            "thresholds",
        }
        assert document["scan_version"] == SCAN_VERSION
        assert document["frames"] == 60
        assert document["fps"] == pytest.approx(24, abs=0.001)
        assert document["thresholds"] == {
            "version": "start-1",
            "source": shipped_thresholds().source,
        }
        events = document["events"]
        assert isinstance(events, list)
        assert set(events[0]) == {"kind", "from_frame", "to_frame", "from_s", "to_s", "score"}

    def test_with_times_it_carries_one_time_per_frame(self, cut_take: TakeScan) -> None:
        document = cut_take.as_document(with_times=True)

        assert document["times"] == list(cut_take.times)

    def test_a_take_of_one_frame_has_no_rate_in_the_document(self, video: Path) -> None:
        document = scan_take(video, painting([ramp()]), SMALL).as_document(with_times=False)

        assert document["fps"] is None

    def test_the_document_is_plain_json(self, cut_take: TakeScan) -> None:
        text = json.dumps(cut_take.as_document(with_times=True))

        assert json.loads(text)["frames"] == 60


class TestReadingItBack:
    def test_a_stored_scan_reads_back_as_it_was_written(self, cut_take: TakeScan) -> None:
        stored = json.loads(json.dumps(cut_take.as_document(with_times=True)))

        again = scan_from_document(stored)

        assert again.frames == cut_take.frames
        assert again.times == cut_take.times
        assert again.events == cut_take.events
        assert again.fps == pytest.approx(cut_take.fps, abs=0.001)
        assert again.duration_s == pytest.approx(cut_take.duration_s, abs=0.001)
        assert (again.thresholds_version, again.thresholds_source) == (
            cut_take.thresholds_version,
            cut_take.thresholds_source,
        )

    def test_a_scan_without_events_reads_back(self, video: Path) -> None:
        calm = scan_take(video, painting(shot(10)), SMALL)

        again = scan_from_document(calm.as_document(with_times=True))

        assert again.events == ()

    def test_a_take_of_one_frame_reads_back_without_a_rate(self, video: Path) -> None:
        one = scan_take(video, painting([ramp()]), SMALL)

        assert scan_from_document(one.as_document(with_times=True)).fps is None

    def test_the_version_reads_back(self, cut_take: TakeScan) -> None:
        again = scan_from_document(cut_take.as_document(with_times=True))

        assert (again.scan_version, again.impact_looked_for) == (SCAN_VERSION, True)

    def test_a_scan_kept_before_the_version_was_written_is_of_version_1(
        self, cut_take: TakeScan
    ) -> None:
        document = stored(cut_take)
        del document["scan_version"]

        again = scan_from_document(document)

        assert (again.scan_version, again.impact_looked_for) == (1, False)
        assert again.events == cut_take.events

    def test_an_impact_event_reads_back_from_a_scan_of_version_2(self, cut_take: TakeScan) -> None:
        document = stored(cut_take)
        impact = {"kind": "impact", "from_frame": 40, "to_frame": 40}
        document["events"] = [{"from_s": 1.625, "to_s": 1.625, "score": 41.5, **impact}]

        again = scan_from_document(document)

        assert again.events == (ScanEvent("impact", 40, 40, 1.625, 1.625, 41.5),)

    def test_an_event_reads_back_as_an_event(self, cut_take: TakeScan) -> None:
        again = scan_from_document(cut_take.as_document(with_times=True))

        assert isinstance(again.events[0], ScanEvent)
        assert again.events[0].kind == "cut"


class TestHowItIsTold:
    def test_an_impact_onset_is_told_with_its_frame_time_and_jump(self) -> None:
        event = ScanEvent("impact", 31, 31, 1.25, 1.25, 143.46)

        assert describe_event(event) == (
            "impact onset at frame 31 (1.25 s): a few cells of the finer picture jump by up to "
            "143.5 grey levels while the rest stays, as a local break does"
        )

    def test_a_calm_take_scanned_now_says_no_impact_onset_was_found(self, video: Path) -> None:
        calm = scan_take(video, painting(shot(10)), SMALL)

        assert scan_lines("the take", calm)[1] == (
            "  no event: no cut, flash, black frames, freeze or bad start, no impact onset"
        )

    def test_a_calm_scan_of_version_1_says_onsets_were_not_looked_for(self, video: Path) -> None:
        old = replace(scan_take(video, painting(shot(10)), SMALL), scan_version=1)

        assert scan_lines("the take", old)[1] == (
            "  no event: no cut, flash, black frames, freeze or bad start "
            "(impact onsets were not looked for)"
        )


def stored(take: TakeScan) -> dict[str, object]:
    return copy.deepcopy(take.as_document(with_times=True))


class TestRefusingAStoredScan:
    @pytest.mark.parametrize("document", [[], None, "scan", 3])
    def test_a_document_that_is_not_an_object(self, document: object) -> None:
        with pytest.raises(ScanDocumentError, match="the scan must be an object"):
            scan_from_document(document)

    @pytest.mark.parametrize("frames", [0, -1, 2.5, "60", None])
    def test_a_count_of_frames_that_is_no_count(self, cut_take: TakeScan, frames: object) -> None:
        document = stored(cut_take)
        document["frames"] = frames

        with pytest.raises(ScanDocumentError, match=r"scan/frames must be a whole number"):
            scan_from_document(document)

    def test_times_that_are_missing(self, cut_take: TakeScan) -> None:
        document = stored(cut_take)
        del document["times"]

        with pytest.raises(ScanDocumentError, match="scan/times must be a list"):
            scan_from_document(document)

    def test_times_given_as_text(self, cut_take: TakeScan) -> None:
        document = stored(cut_take)
        document["times"] = "0 0.04"

        with pytest.raises(ScanDocumentError, match="scan/times must be a list"):
            scan_from_document(document)

    def test_a_time_for_fewer_frames_than_there_are(self, cut_take: TakeScan) -> None:
        document = stored(cut_take)
        document["times"] = [0.0, 0.04]

        with pytest.raises(ScanDocumentError, match="must hold 60 numbers"):
            scan_from_document(document)

    def test_a_time_that_is_not_a_number(self, cut_take: TakeScan) -> None:
        document = stored(cut_take)
        times = document["times"]
        assert isinstance(times, list)
        times[3] = "late"

        with pytest.raises(ScanDocumentError, match="must hold 60 numbers"):
            scan_from_document(document)

    def test_events_that_are_not_a_list(self, cut_take: TakeScan) -> None:
        document = stored(cut_take)
        document["events"] = {}

        with pytest.raises(ScanDocumentError, match="scan/events must be a list"):
            scan_from_document(document)

    def test_thresholds_that_are_missing(self, cut_take: TakeScan) -> None:
        document = stored(cut_take)
        del document["thresholds"]

        with pytest.raises(ScanDocumentError, match="scan/thresholds must be an object"):
            scan_from_document(document)

    def test_a_duration_that_is_not_a_number(self, cut_take: TakeScan) -> None:
        document = stored(cut_take)
        document["duration_s"] = "long"

        with pytest.raises(ScanDocumentError, match="scan/duration_s must be a number"):
            scan_from_document(document)

    @pytest.mark.parametrize(
        ("change", "problem"),
        [
            pytest.param({"kind": "shake"}, r"events\[0\]/kind must be one of", id="unknown kind"),
            pytest.param(
                {"kind": 3}, r"events\[0\]/kind must be one of", id="kind that is a number"
            ),
            pytest.param({"from_frame": 0}, r"from_frame must be a whole number", id="frame zero"),
            pytest.param(
                {"to_frame": 61}, "names frames 30 to 61 of 60", id="a frame beyond the take"
            ),
            pytest.param({"from_frame": 40}, "names frames 40 to 31 of 60", id="frames backwards"),
            pytest.param(
                {"from_s": "1.2"}, r"events\[0\]/from_s must be a number", id="a text time"
            ),
            pytest.param({"score": None}, r"events\[0\]/score must be a number", id="no score"),
        ],
    )
    def test_an_event_that_breaks_a_rule_is_named_with_its_place(
        self, cut_take: TakeScan, change: dict[str, object], problem: str
    ) -> None:
        document = stored(cut_take)
        events = document["events"]
        assert isinstance(events, list)
        events[0] = {**events[0], **change}

        with pytest.raises(ScanDocumentError, match=problem):
            scan_from_document(document)

    def test_an_impact_event_in_a_scan_of_version_1_is_refused(self, cut_take: TakeScan) -> None:
        document = stored(cut_take)
        document["scan_version"] = 1
        events = document["events"]
        assert isinstance(events, list)
        events[0] = {**events[0], "kind": "impact"}

        with pytest.raises(
            ScanDocumentError,
            match=r"one of cut, flash, black, freeze, bad_start in a scan of version 1",
        ):
            scan_from_document(document)

    @pytest.mark.parametrize("version", [0, 3, "2", 2.0, True, None], ids=repr)
    def test_a_version_this_falkit_does_not_know_is_refused(
        self, cut_take: TakeScan, version: object
    ) -> None:
        document = stored(cut_take)
        document["scan_version"] = version

        with pytest.raises(ScanDocumentError, match="scan/scan_version must be 1 or 2"):
            scan_from_document(document)

    def test_an_event_with_a_key_too_many_or_too_few(self, cut_take: TakeScan) -> None:
        document = stored(cut_take)
        events = document["events"]
        assert isinstance(events, list)
        events[0] = {**events[0], "note": "extra"}

        with pytest.raises(ScanDocumentError, match=r"events\[0\] must be an object with kind"):
            scan_from_document(document)

    def test_an_event_that_is_not_an_object(self, cut_take: TakeScan) -> None:
        document = stored(cut_take)
        document["events"] = ["cut"]

        with pytest.raises(ScanDocumentError, match=r"events\[0\] must be an object"):
            scan_from_document(document)


@pytest.fixture(scope="module")
def real() -> Clips:
    return clips()


@pytest.fixture(scope="module")
def shattered(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A take with a moving bar in which a 20 x 15 patch far from the bar shatters on frame 31."""
    pictures = [bytearray(each) for each in scenes("across", 48)]
    for place, picture in enumerate(pictures[30:]):
        for y in range(15, 30):
            picture[y * WIDE + 120 : y * WIDE + 140] = bytes(
                230 if (x + y + min(place, 3)) % 2 else 20 for x in range(120, 140)
            )
    return encode(tmp_path_factory.mktemp("shatter") / "shatter.mp4", list(map(bytes, pictures)))


@requires_ffmpeg
class TestRealTakes:
    """Each synthetic file holds one fault of known place; the scan must name exactly it."""

    def found(self, path: Path) -> TakeScan:
        return scan_take(path, SubprocessRunner(), shipped_thresholds())

    def places(self, path: Path) -> list[tuple[str, int, int]]:
        return [(event.kind, event.from_frame, event.to_frame) for event in self.found(path).events]

    def test_a_calm_take_has_nothing_to_report(self, real: Clips) -> None:
        assert self.places(real.calm) == []

    def test_a_cut_is_found_between_the_last_frame_of_one_shot_and_the_first_of_the_next(
        self, real: Clips
    ) -> None:
        assert self.places(real.cut) == [("cut", 30, 31)]

    def test_a_single_white_frame_is_a_flash(self, real: Clips) -> None:
        assert self.places(real.flash) == [("flash", 31, 31)]

    def test_four_black_frames_are_black(self, real: Clips) -> None:
        assert self.places(real.black) == [("black", 31, 34)]

    def test_sixteen_held_frames_are_a_freeze(self, real: Clips) -> None:
        found = self.found(real.freeze)

        assert [event.kind for event in found.events] == ["freeze"]
        assert found.events[0].score == pytest.approx(15 / 24, abs=0.01)

    def test_eight_dark_frames_at_the_start_are_a_bad_start(self, real: Clips) -> None:
        assert self.places(real.dark_start) == [("bad_start", 1, 8)]

    def test_eight_garbled_frames_at_the_start_are_a_bad_start(self, real: Clips) -> None:
        assert self.places(real.garbled_start) == [("bad_start", 1, 8)]

    def test_a_take_whose_frames_come_at_uneven_times_is_not_taken_for_a_freeze(
        self, real: Clips
    ) -> None:
        found = self.found(real.uneven)

        assert found.events == ()
        assert found.fps is not None
        assert found.fps < 20

    def test_a_take_of_one_frame_is_scanned_and_has_no_event(self, real: Clips) -> None:
        found = self.found(real.one_frame)

        assert (found.frames, found.fps, found.events) == (1, None, ())

    def test_a_patch_that_shatters_is_an_impact_onset_and_nothing_else(
        self, shattered: Path
    ) -> None:
        found = self.found(shattered)

        assert self.places(shattered) == [("impact", 31, 31)]
        assert found.events[0].from_s == pytest.approx(30 / 24, abs=0.002)

    def test_a_take_of_two_frames_that_differ_is_one_cut(self, real: Clips) -> None:
        assert self.places(real.two_frames) == [("cut", 1, 2)]

    def test_the_times_of_a_cut_are_those_of_its_frames(self, real: Clips) -> None:
        event = self.found(real.cut).events[0]

        assert event.from_s == pytest.approx(29 / 24, abs=0.002)
        assert event.to_s == pytest.approx(30 / 24, abs=0.002)
