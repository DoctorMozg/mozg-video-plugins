"""The prefilter's verdict: its thresholds, black and flat files, and repeats of another shot."""

from __future__ import annotations

import copy
import json
import os
import subprocess
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fal_contract_docs import contract_schema
from fal_fetch_docs import requires_ffmpeg
from fal_judge_docs import still
from fal_judge_rig import JudgeRig, Laid, digest_of
from fal_plan_docs import Json, request
from falkit.fetch_process import ProcessResult, SubprocessRunner
from falkit.judge_context import load_context
from falkit.judge_files import JudgedFile
from falkit.judge_prefilter import (
    BLACK,
    DUPLICATE,
    FLAT,
    PREFILTER_PATH,
    CheckRecordError,
    OtherTake,
    Prefilter,
    PrefilterFail,
    PrefilterRules,
    PrefilterRulesError,
    PrefilterVerdict,
    check_path,
    frame_difference,
    prefilter_fails,
    read_check,
    shipped_prefilter,
    write_check,
)
from falkit.media_kinds import PICTURE, VIDEO, MediaKind
from falkit.metrics_file import Method, read_metrics, record_metrics
from falkit.prefilter_measure import PrefilterValues, frame_rasters, grey_of
from jsonschema import Draft202012Validator

MakeJudge = Callable[..., JudgeRig]
SHIPPED: Json = json.loads(PREFILTER_PATH.read_text(encoding="utf-8"))


def changed(path: str, value: object) -> Json:
    document = copy.deepcopy(SHIPPED)
    *parents, last = path.split("/")
    place = document
    for key in parents:
        place = place[key]  # type: ignore[assignment]
    if value is None:
        del place[last]
    else:
        place[last] = value
    return document


class TestTheRules:
    def test_the_shipped_thresholds_are_read_with_their_day(self) -> None:
        rules = shipped_prefilter()

        assert (rules.version, rules.decided_on) == ("start-1", date(2026, 11, 5))
        assert (rules.black_brightest, rules.flat_spread) == (0.02, 0.02)
        assert (rules.candidate_bits, rules.duplicate_levels) == (8, 2.0)

    def test_the_source_says_the_values_are_untested_and_where_they_were_measured(self) -> None:
        assert str(SHIPPED["source"]).startswith("UNTESTED")
        assert "2026-11-05" in str(SHIPPED["source"])

    @pytest.mark.parametrize(
        ("path", "value", "message"),
        [
            ("schema_version", 2, "schema_version: must be 1"),
            ("thresholds/black_brightest/value", 0.9, "must be a number from 0.001 to 0.5"),
            ("thresholds/flat_spread/value", "0.02", "must be a number"),
            ("thresholds/candidate_bits/value", 8.5, "must be a whole number from 0 to 32"),
            ("thresholds/duplicate_levels/value", 0, "must be a number from 0.01 to 32"),
            ("thresholds/duplicate_levels/unit", None, "duplicate_levels: lacks unit"),
            ("thresholds/candidate_bits", None, "thresholds: lacks candidate_bits"),
            ("thresholds/extra", {"value": 1}, "thresholds: has unexpected extra"),
            ("decided_on", "5 November", "decided_on"),
        ],
    )
    def test_a_file_that_breaks_its_format_is_refused_at_the_place(
        self, path: str, value: object, message: str
    ) -> None:
        with pytest.raises(PrefilterRulesError, match=message):
            PrefilterRules.parse(changed(path, value))


class TestFrameDifference:
    def test_it_is_the_largest_mean_difference_of_frames_at_one_place(self) -> None:
        first = [bytes([10, 10]), bytes([0, 0])]

        assert frame_difference(first, first) == 0
        assert frame_difference(first, [bytes([13, 13]), bytes([0, 2])]) == 3

    def test_takes_sampled_to_a_different_number_of_frames_are_no_repeat(self) -> None:
        assert frame_difference([b"\x00"], [b"\x00", b"\x00"]) is None
        assert frame_difference([], []) is None

    def test_frames_of_two_sizes_are_refused(self) -> None:
        with pytest.raises(ValueError, match="two frames of one size"):
            frame_difference([b"\x00"], [b"\x00\x00"])


VALUES = PrefilterValues(1, 0.0, 0.0, 0.0, 0.0, 0.0, "0" * 16)
DIGEST = "a" * 64


def verdict_of(*codes: str) -> PrefilterVerdict:
    return PrefilterVerdict(
        VALUES, None, tuple(PrefilterFail(code, f"{code} seen") for code in codes)
    )


class TestTheCheckRecord:
    @pytest.fixture
    def take(self, tmp_path: Path) -> Path:
        found = tmp_path / "take.mp4"
        found.write_bytes(b"a take")
        return found

    def test_the_fails_are_kept_beside_the_file_for_its_bytes(self, take: Path) -> None:
        path = write_check(take, DIGEST, verdict_of(BLACK, DUPLICATE), shipped_prefilter())

        assert path == take.with_name("take.mp4.prefilter.json")
        assert read_check(take, DIGEST) == (
            PrefilterFail(BLACK, f"{BLACK} seen"),
            PrefilterFail(DUPLICATE, f"{DUPLICATE} seen"),
        )
        assert json.loads(path.read_text(encoding="utf-8"))["rules"] == "start-1"

    def test_a_file_the_prefilter_never_looked_at_has_no_record(self, take: Path) -> None:
        assert read_check(take, DIGEST) is None

    def test_the_same_fails_again_leave_the_record_and_its_time_alone(self, take: Path) -> None:
        path = write_check(take, DIGEST, verdict_of(BLACK), shipped_prefilter())
        os.utime(path, (1000.0, 1000.0))

        write_check(take, DIGEST, verdict_of(BLACK), shipped_prefilter())

        assert path.stat().st_mtime == 1000.0

    @pytest.mark.parametrize("now", [(FLAT,), ()], ids=["other fails", "a pass"])
    def test_other_fails_or_a_pass_write_the_record_again(
        self, take: Path, now: tuple[str, ...]
    ) -> None:
        path = write_check(take, DIGEST, verdict_of(BLACK), shipped_prefilter())
        os.utime(path, (1000.0, 1000.0))

        write_check(take, DIGEST, verdict_of(*now), shipped_prefilter())

        assert path.stat().st_mtime > 1000.0
        assert [fail.code for fail in read_check(take, DIGEST) or ()] == list(now)

    def test_a_record_that_cannot_be_read_is_written_again(self, take: Path) -> None:
        check_path(take).write_text("{", encoding="utf-8")

        write_check(take, DIGEST, verdict_of(BLACK), shipped_prefilter())

        assert read_check(take, DIGEST) == (PrefilterFail(BLACK, f"{BLACK} seen"),)

    @pytest.mark.parametrize(
        ("document", "message"),
        [
            ("{", "the prefilter record"),
            ('{"schema_version": 2}', "not a prefilter record of version 1"),
            ('{"schema_version": 1, "sha256": "' + "b" * 64 + '"}', "for other bytes"),
            ('{"schema_version": 1, "sha256": "' + DIGEST + '"}', "lists no fails"),
            (
                '{"schema_version": 1, "sha256": "' + DIGEST + '", "fails": [{"code": "dark", '
                '"evidence": "dim"}]}',
                "a fail is a known code with its evidence",
            ),
        ],
        ids=["not json", "other version", "other bytes", "no fails", "unknown code"],
    )
    def test_a_record_that_breaks_its_format_is_refused_with_why(
        self, take: Path, document: str, message: str
    ) -> None:
        check_path(take).write_text(document, encoding="utf-8")

        with pytest.raises(CheckRecordError, match=message):
            read_check(take, DIGEST)


def rules_with(**values: float) -> PrefilterRules:
    document = copy.deepcopy(SHIPPED)
    thresholds = document["thresholds"]
    assert isinstance(thresholds, dict)
    for name, value in values.items():
        thresholds[name]["value"] = value
    return PrefilterRules.parse(document)


class TestTheFails:
    RULES = PrefilterRules.parse(SHIPPED)

    def values(self, brightest: float, widest_spread: float) -> PrefilterValues:
        return PrefilterValues(4, brightest, brightest, widest_spread, 3.0, 0.0, "0" * 16)

    @pytest.mark.parametrize(
        ("brightest", "spread", "codes"),
        [
            (0.02, 0.5, [BLACK]),
            (0.0201, 0.5, []),
            (0.3, 0.02, [FLAT]),
            (0.3, 0.0201, []),
            (0.0, 0.0, [BLACK]),
        ],
        ids=[
            "black at the line",
            "just above black",
            "flat at the line",
            "just above flat",
            "both",
        ],
    )
    def test_black_and_flat_fail_at_their_line_and_a_black_file_only_as_black(
        self, brightest: float, spread: float, codes: list[str]
    ) -> None:
        found = prefilter_fails(self.values(brightest, spread), None, self.RULES)

        assert [fail.code for fail in found] == codes

    def test_a_repeat_fails_beside_any_other_fail(self, tmp_path: Path) -> None:
        other = OtherTake("next", "b" * 64, tmp_path / "next-t1.mp4")

        found = prefilter_fails(self.values(0.0, 0.0), other, self.RULES)

        assert [fail.code for fail in found] == [BLACK, DUPLICATE]


def _ffmpeg(*args: str) -> None:
    command = ["ffmpeg", "-nostdin", "-v", "error", *args]
    subprocess.run(command, check=True, stdin=subprocess.DEVNULL, timeout=60)


@pytest.fixture(scope="module")
def clips(tmp_path_factory: pytest.TempPathFactory) -> dict[str, bytes]:
    """Small takes made by ffmpeg: a pattern, its copies and changes, and black and grey."""
    folder = tmp_path_factory.mktemp("prefilter")
    sources = {
        "pattern": "testsrc2=size=320x180:rate=24:duration=2",
        "bars": "smptebars=size=320x180:rate=24:duration=2",
        "black": "color=black:size=320x180:rate=24:duration=1",
        "grey": "color=gray:size=320x180:rate=24:duration=1",
    }
    for name, source in sources.items():
        _ffmpeg("-f", "lavfi", "-i", source, str(folder / f"{name}.mp4"))
    pattern = str(folder / "pattern.mp4")
    # A copy made again keeps every frame within a grey level; a brighter one moves them all.
    _ffmpeg("-i", pattern, "-c:v", "libx264", "-crf", "30", str(folder / "copy.mp4"))
    _ffmpeg("-i", pattern, "-vf", "eq=brightness=0.06", str(folder / "brighter.mp4"))
    _ffmpeg("-i", pattern, "-vf", "eq=brightness=-0.25", str(folder / "dim.mp4"))
    return {path.stem: path.read_bytes() for path in folder.glob("*.mp4")}


def kept_beside(file: Path, content: bytes) -> dict[str, Any]:
    kept = read_metrics(file, digest_of(content))
    assert kept is not None, f"nothing is kept beside {file.name}"
    return dict(kept)


class Calls:
    """The real runner, keeping the files each ffmpeg call was asked to read."""

    def __init__(self) -> None:
        self.read: list[str] = []

    def run(self, args: Sequence[str], timeout: float) -> ProcessResult:
        self.read.append(args[list(args).index("-i") + 1])
        return SubprocessRunner().run(args, timeout)


@requires_ffmpeg
class TestTheVerdict:
    @pytest.fixture
    def rig(self, make_judge: MakeJudge) -> JudgeRig:
        return make_judge(request(id="shot"), request(id="other"), still("plate"))

    @pytest.fixture
    def calls(self) -> Calls:
        return Calls()

    def lay(self, rig: JudgeRig, step: str, content: bytes, kind: str = "video") -> Path:
        number = 1 + sum(name.startswith(f"{step}#") for name in rig.files)
        rig.lay(Laid(step, kind=kind, content=content))
        return rig.files[f"{step}#{number}"]

    def verdict(
        self,
        rig: JudgeRig,
        step: str,
        file: Path,
        calls: Calls,
        rules: PrefilterRules | None = None,
    ) -> PrefilterVerdict:
        context = load_context(rig.sources, rig.plan_path, step, lambda: rig.journal)
        kind: MediaKind = VIDEO if file.suffix == ".mp4" else PICTURE
        judged = JudgedFile(file, digest_of(file.read_bytes()), kind, None, None)
        prefilter = Prefilter(calls, rules or shipped_prefilter())
        return prefilter.verdict(context.status, context.step, judged)

    def codes(self, verdict: PrefilterVerdict) -> list[str]:
        return [fail.code for fail in verdict.fails]

    def test_a_black_take_fails_as_black_and_its_measures_are_kept(
        self, rig: JudgeRig, clips: dict[str, bytes], calls: Calls
    ) -> None:
        take = self.lay(rig, "shot", clips["black"])

        found = self.verdict(rig, "shot", take, calls)

        assert self.codes(found) == [BLACK]
        assert (
            "brightest of its 2 sampled frames has a mean grey of 0.000" in found.fails[0].evidence
        )
        kept = kept_beside(take, clips["black"])
        assert kept["prefilter"] == {
            "exposure": 0.0,
            "blur": 0.0,
            "warm_share": 0.0,
            "hash": "0" * 16,
        }
        assert [each["name"] for each in kept["method"]] == ["prefilter"]
        assert kept["method"][0]["version"].startswith("falkit ")

    def test_a_grey_take_fails_as_flat_not_black(
        self, rig: JudgeRig, clips: dict[str, bytes], calls: Calls
    ) -> None:
        found = self.verdict(rig, "shot", self.lay(rig, "shot", clips["grey"]), calls)

        assert self.codes(found) == [FLAT]
        assert "spreads its grey wider than 0.000 of the scale" in found.fails[0].evidence

    def test_a_dim_take_passes(self, rig: JudgeRig, clips: dict[str, bytes], calls: Calls) -> None:
        found = self.verdict(rig, "shot", self.lay(rig, "shot", clips["dim"]), calls)

        assert found.passed
        assert found.values.exposure < 0.25
        assert found.lines()[0].endswith(": passes")

    def test_a_copy_of_another_shot_s_take_fails_as_a_repeat(
        self, rig: JudgeRig, clips: dict[str, bytes], calls: Calls
    ) -> None:
        other = self.lay(rig, "other", clips["pattern"])
        take = self.lay(rig, "shot", clips["copy"])

        found = self.verdict(rig, "shot", take, calls)

        assert self.codes(found) == [DUPLICATE]
        assert found.duplicate_of is not None
        assert (found.duplicate_of.step_id, found.duplicate_of.path) == ("other", other)
        assert "repeat 'other-t1.mp4', a take of other, to within 2.0 grey levels" in (
            found.fails[0].evidence
        )
        assert kept_beside(take, clips["copy"])["prefilter"]["duplicate_of"] == digest_of(
            clips["pattern"]
        )
        defs = contract_schema("generation-ledger")["$defs"]
        fits = Draft202012Validator({"$defs": defs, "$ref": "#/$defs/prefilter"})
        assert [error.message for error in fits.iter_errors(found.as_document())] == []
        # The other take had no measures yet: its hash is kept beside it now.
        assert kept_beside(other, clips["pattern"])["prefilter"]["hash"] == found.values.hash

    def test_a_near_hash_whose_frames_differ_is_no_repeat(
        self, rig: JudgeRig, clips: dict[str, bytes], calls: Calls
    ) -> None:
        self.lay(rig, "other", clips["pattern"])

        found = self.verdict(rig, "shot", self.lay(rig, "shot", clips["brighter"]), calls)

        assert found.passed
        assert found.duplicate_of is None
        assert "duplicate_of" not in found.as_document()

    def test_a_copy_exactly_at_both_lines_is_a_repeat(
        self, rig: JudgeRig, clips: dict[str, bytes], calls: Calls
    ) -> None:
        other = self.lay(rig, "other", clips["pattern"])
        take = self.lay(rig, "shot", clips["copy"])
        greys = [[grey_of(each) for each in frame_rasters(path, calls)] for path in (take, other)]
        levels = frame_difference(*greys)
        assert levels is not None
        assert levels > 0.01

        found = self.verdict(
            rig, "shot", take, calls, rules_with(candidate_bits=0, duplicate_levels=levels)
        )

        assert self.codes(found) == [DUPLICATE]

    def test_the_stills_of_other_requests_are_left_out(
        self, rig: JudgeRig, clips: dict[str, bytes], calls: Calls, tmp_path: Path
    ) -> None:
        picture = tmp_path / "plate.png"
        _ffmpeg("-f", "lavfi", "-i", "testsrc2=size=320x180", "-frames:v", "1", str(picture))
        rig.lay(Laid("plate", kind="picture", content=picture.read_bytes()))

        found = self.verdict(rig, "shot", self.lay(rig, "shot", clips["pattern"]), calls)

        assert (found.passed, found.not_compared) == (True, ())
        assert all(not read.endswith("plate-t1.png") for read in calls.read)

    def test_a_retake_of_the_same_shot_is_never_a_repeat(
        self, rig: JudgeRig, clips: dict[str, bytes], calls: Calls
    ) -> None:
        self.lay(rig, "shot", clips["pattern"])

        found = self.verdict(rig, "shot", self.lay(rig, "shot", clips["copy"]), calls)

        assert found.passed

    def test_a_still_is_not_compared_with_any_take(
        self, rig: JudgeRig, clips: dict[str, bytes], calls: Calls, tmp_path: Path
    ) -> None:
        self.lay(rig, "other", clips["pattern"])
        picture = tmp_path / "plate.png"
        _ffmpeg("-f", "lavfi", "-i", "testsrc2=size=320x180", "-frames:v", "1", str(picture))
        rig.lay(Laid("plate", kind="picture", content=picture.read_bytes()))

        found = self.verdict(rig, "plate", rig.files["plate#1"], calls)

        assert (found.passed, found.values.frames) == (True, 1)
        assert all(not read.endswith("other-t1.mp4") for read in calls.read)

    def test_a_hash_kept_beside_another_take_is_not_measured_again(
        self, rig: JudgeRig, clips: dict[str, bytes], calls: Calls
    ) -> None:
        other = self.lay(rig, "other", clips["bars"])
        measures = {"exposure": 0.5, "blur": 1.0, "hash": "f" * 16}
        record_metrics(other, digest_of(clips["bars"]), {"prefilter": measures}, [Method("x", "1")])

        found = self.verdict(rig, "shot", self.lay(rig, "shot", clips["pattern"]), calls)

        assert found.passed
        assert all(not read.endswith("other-t1.mp4") for read in calls.read)

    @pytest.mark.parametrize(
        ("spoil", "said"),
        [
            (lambda path: path.unlink(), "it is not on disk"),
            (lambda path: path.write_bytes(b"made again"), "its bytes changed after the fetch"),
        ],
        ids=["gone", "changed"],
    )
    def test_a_take_that_cannot_be_read_is_named_and_the_file_still_passes(
        self,
        rig: JudgeRig,
        clips: dict[str, bytes],
        calls: Calls,
        spoil: Callable[[Path], object],
        said: str,
    ) -> None:
        spoil(self.lay(rig, "other", clips["pattern"]))

        found = self.verdict(rig, "shot", self.lay(rig, "shot", clips["copy"]), calls)

        assert found.passed
        assert found.not_compared == (f"other-t1.mp4 of other ({said})",)
        assert found.lines()[-1] == f"prefilter could not compare: other-t1.mp4 of other ({said})"

    def test_a_black_take_that_repeats_another_lists_both_fails(
        self, rig: JudgeRig, clips: dict[str, bytes], calls: Calls
    ) -> None:
        self.lay(rig, "other", clips["black"])

        found = self.verdict(rig, "shot", self.lay(rig, "shot", clips["black"]), calls)

        assert self.codes(found) == [BLACK, DUPLICATE]
        lines = found.lines()
        assert lines[0].startswith("prefilter: exposure 0.000, blur 0.00, warm share 0.000")
        assert lines[0].endswith(f"hash {'0' * 16}: fails")
        assert [line.split(":")[0] for line in lines[1:]] == [BLACK, DUPLICATE]
