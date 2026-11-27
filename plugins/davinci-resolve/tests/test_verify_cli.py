"""dvr-verify as a command: arguments in, text or JSON out, and the exit status that says which."""

from __future__ import annotations

import argparse
import io
import json
import math
import os
import subprocess
import sys
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, NoReturn, TextIO, cast

import numpy as np
import platform_docs as pdocs
import pytest
import verify_docs as vd
from dvrkit import verify_cli
from dvrkit.deliver import Loudness
from dvrkit.master_frames import Rgb, Shape
from dvrkit.platform_specs import GATE_IDS, PlatformSpecs
from dvrkit.probe import Rate
from dvrkit.spec_reading import PlatformSpecsError
from dvrkit.verify_claims import CLAIM_KEYS
from dvrkit.verify_cli import execute, main, parse_args
from dvrkit.verify_model import Measures, ToolMissingError
from dvrkit.verify_readers import FileMeasures, FileUnavailableError
from dvrkit.verify_run import Services, ffmpeg_frames
from media_files import ClipSpec, make_clip, requires_ffmpeg

DAY = date(2026, 10, 21)
# 2026-10-19 is the day the rows were fetched; the preset goes stale after 90 days.
STALE_DAY = date(2027, 2, 1)
FETCHED = date(2026, 10, 19)
PLATFORM = vd.PLATFORM
FILE = Path("final.mp4")
EXPECT_FPS_24 = ("--expect", "fps=24")
SLOW = vd.facts_with({"r_frame_rate": Rate(24, 1), "avg_frame_rate": Rate(24, 1)})

# Every field the test gate reads, so the healthy file passes all eight checks.
HEALTHY_ROWS = [
    vd.row("container_formats", ["mp4"]),
    vd.row("moov_first", True),
    vd.row("video_codecs", ["h264"]),
    vd.FPS_ROW,
    vd.row("size", {"width": 1080, "height": 1920}),
    vd.row("closed_gop", True),
    vd.row("keyframe_gap_s", 2),
    vd.row("color_range", "tv"),
    vd.row("audio_codecs", ["aac"]),
    *vd.LOUDNESS_ROWS,
    vd.row("file_size_max", 4_000_000_000),
]
WITHOUT_SIZE_CAP = HEALTHY_ROWS[:-1]


def specs_of(*rows: dict[str, Any], platform: str = PLATFORM) -> PlatformSpecs:
    return pdocs.load(pdocs.with_rows(*rows, platform=platform))


HEALTHY_SPECS = specs_of(*HEALTHY_ROWS)


def refuse_constant(literal: str) -> NoReturn:
    raise AssertionError(f"{literal} is not valid JSON")


@dataclass(frozen=True)
class Outcome:
    status: int
    out: str
    err: str

    @property
    def lines(self) -> list[str]:
        return self.out.splitlines()

    @property
    def document(self) -> dict[str, Any]:
        return cast("dict[str, Any]", json.loads(self.out, parse_constant=refuse_constant))


class Factory:
    """Stands in for FileMeasures: hands out the scripted measures or raises what it was given."""

    def __init__(self, result: object) -> None:
        self.result = result
        self.paths: list[Path] = []

    def __call__(self, path: Path) -> Measures:
        self.paths.append(path)
        if isinstance(self.result, Exception):
            raise self.result
        return cast("Measures", self.result)


class SolidFrames:
    """Each file one solid colour in every frame; a file not named is mid grey."""

    def __init__(self, colours: dict[str, tuple[int, int, int]] | None = None) -> None:
        self.colours = colours or {}
        self.read: list[str] = []

    @contextmanager
    def frames(
        self, path: Path, shape: Shape, numbers: Iterable[int]
    ) -> Iterator[Iterator[tuple[int, Rgb]]]:
        self.read.append(path.name)
        colour = self.colours.get(path.name, (128, 128, 128))
        picture = np.full((shape.height, shape.width, 3), colour, np.uint8)
        yield iter([(number, picture) for number in numbers])


class Session:
    """One scripted file and one set of platform rows, run with different arguments."""

    def __init__(
        self,
        on: object = None,
        specs: PlatformSpecs | Exception = HEALTHY_SPECS,
        today: date = DAY,
    ) -> None:
        self.factory = Factory(vd.measures() if on is None else on)
        self.specs = specs
        self.frames = SolidFrames()
        self.services = Services(self.factory, self._load_specs, lambda: today, lambda: self.frames)

    def _load_specs(self) -> PlatformSpecs:
        if isinstance(self.specs, Exception):
            raise self.specs
        return self.specs

    def run(self, *argv: str, platform: str = PLATFORM, file: Path = FILE) -> Outcome:
        args = parse_args([str(file), "--platform", platform, *argv])
        out, err = io.StringIO(), io.StringIO()
        status = execute(args, out, err, self.services)
        return Outcome(status, out.getvalue(), err.getvalue())


def real_run(*argv: str) -> Outcome:
    """The real programs and the committed platform specs; only the day is fixed."""
    out, err = io.StringIO(), io.StringIO()
    status = execute(parse_args(argv), out, err, Services(today=lambda: DAY))
    return Outcome(status, out.getvalue(), err.getvalue())


class TestArguments:
    def test_the_options_default_to_off(self) -> None:
        args = parse_args(["a.mp4", "--platform", "tiktok"])
        assert (args.file, args.platform, args.expect, args.claims) == (
            Path("a.mp4"),
            "tiktok",
            [],
            None,
        )
        assert (args.json, args.strict, args.verbose) == (False, False, False)
        assert args.loudness_target is None

    @pytest.mark.parametrize(("given", "target"), [("-16", -16.0), ("-23.5", -23.5)])
    def test_a_loudness_target_is_read_in_lufs(self, given: str, target: float) -> None:
        args = parse_args(["a.mp4", "--platform", "delivery", "--loudness-target", given])
        assert args.loudness_target == target

    def test_every_option_is_taken_wherever_it_stands(self) -> None:
        argv = ["--expect", "fps=30", "a.mp4", "--platform", "x", "--expect", "width=1080"]
        args = parse_args([*argv, "--claims", "c.json", "--json", "--strict", "-v"])
        assert args.expect == ["fps=30", "width=1080"]
        assert args.claims == Path("c.json")
        assert (args.json, args.strict, args.verbose) == (True, True, True)

    @pytest.mark.parametrize(
        "argv",
        [
            [],
            ["a.mp4"],
            ["--platform", "tiktok"],
            ["a.mp4", "b.mp4", "--platform", "tiktok"],
            ["a.mp4", "--platform", "tiktok", "--bogus"],
            ["a.mp4", "--platform", "tiktok", "--loudness-target", "loud"],
            ["a.mp4", "--platform", "tiktok", "--loudness-target", "0"],
            ["a.mp4", "--platform", "tiktok", "--loudness-target", "-70"],
            ["a.mp4", "--platform", "tiktok", "--loudness-target", "nan"],
        ],
    )
    def test_a_call_that_cannot_be_read_is_a_usage_error(
        self, argv: list[str], capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            parse_args(argv)
        assert stop.value.code == 2
        assert capsys.readouterr().err.startswith("usage: dvr-verify")

    def test_help_names_the_exit_statuses_and_every_claim_key(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            parse_args(["--help"])
        text = capsys.readouterr().out
        assert stop.value.code == 0
        assert "Exit status: 0 no check failed" in text
        assert "2 the command could not run." in text
        assert all(f"\n  {key} " in text for key in CLAIM_KEYS)

    def test_the_services_default_to_the_real_collaborators(self) -> None:
        services = Services()
        assert services.measures_for is FileMeasures
        assert services.load_specs == PlatformSpecs.load
        assert services.today == date.today
        assert services.look_frames is ffmpeg_frames


FAILED_CHECK = {"facts": SLOW}
WARNED_CHECK = {"facts": vd.facts_with({"codec": None})}
UNMEASURABLE_CLAIM = ("--expect", "audio_bitrate_kbps=192")
NO_BIT_RATE = {"facts": vd.facts(audio=vd.audio(bit_rate=None))}
# (what the file is, extra arguments, the day, exit status, exit status with --strict)
VERDICTS = [
    pytest.param({}, (), DAY, 0, 0, id="healthy"),
    pytest.param(FAILED_CHECK, (), DAY, 1, 1, id="failed-check"),
    pytest.param(WARNED_CHECK, (), DAY, 0, 1, id="warned-check"),
    pytest.param({}, EXPECT_FPS_24, DAY, 1, 1, id="contradicted-claim"),
    pytest.param(NO_BIT_RATE, UNMEASURABLE_CLAIM, DAY, 0, 1, id="unverified-claim"),
    pytest.param({}, (), STALE_DAY, 0, 1, id="stale-preset"),
]


class TestExitStatus:
    @pytest.mark.parametrize(("changes", "extra", "today", "plain", "strict"), VERDICTS)
    def test_what_fails_the_run_and_what_only_strict_counts(
        self,
        changes: dict[str, object],
        extra: tuple[str, ...],
        today: date,
        plain: int,
        strict: int,
    ) -> None:
        session = Session(vd.measures(**changes), today=today)
        assert session.run(*extra).status == plain
        assert session.run(*extra, "--strict").status == strict

    @pytest.mark.parametrize(("changes", "extra", "today", "plain", "strict"), VERDICTS)
    def test_ok_in_the_json_is_whether_the_exit_status_is_zero(
        self,
        changes: dict[str, object],
        extra: tuple[str, ...],
        today: date,
        plain: int,
        strict: int,
    ) -> None:
        session = Session(vd.measures(**changes), today=today)
        assert session.run("--json", *extra).document["ok"] is (plain == 0)
        assert session.run("--json", "--strict", *extra).document["ok"] is (strict == 0)


class TestText:
    def test_the_header_names_the_file_the_platform_and_the_date(self) -> None:
        header = Session().run().lines[0]
        assert header == "'final.mp4' against instagram_reels, preset verified 2026-10-19"

    def test_a_healthy_file_has_one_line_per_check_in_the_gate_order(self) -> None:
        lines = Session().run().lines
        assert [line.split(":")[0] for line in lines[1:9]] == [f"pass {name}" for name in GATE_IDS]
        assert lines[9] == "result: ok, 8 checks (8 pass, 0 warn, 0 FAIL, 0 skip)"
        assert len(lines) == 10

    def test_each_level_has_its_own_tag(self) -> None:
        file = vd.measures(**WARNED_CHECK, loudness=Loudness(-20.0, -1.5))
        lines = Session(file, specs_of(*WITHOUT_SIZE_CAP)).run().lines
        assert [line.split(":")[0] for line in lines[1:9]] == [
            "pass container",
            "warn video",
            "pass gop",
            "pass color",
            "pass audio",
            "pass decode",
            "FAIL loudness",
            "skip size",
        ]
        assert lines[9] == "result: FAILED, 8 checks (5 pass, 1 warn, 1 FAIL, 1 skip)"

    def test_a_skipped_check_says_the_preset_does_not_state_it(self) -> None:
        lines = Session(specs=specs_of(*WITHOUT_SIZE_CAP)).run().lines
        assert lines[8] == "skip size: not stated for instagram_reels"

    @pytest.mark.parametrize(
        ("rows", "tail"),
        [
            (
                [vd.row("container_formats", ["mp4"])],
                "; not stated for instagram_reels: moov_first",
            ),
            (
                [vd.row("video_codecs", ["h264"]), vd.FPS_ROW],
                "; not stated for instagram_reels: size, chroma_subsampling, width_min, width_max",
            ),
            (
                [vd.row("video_codecs", ["h264"])],
                "; not stated for instagram_reels: fps_range, size, chroma_subsampling, "
                "width_min, and 1 more",
            ),
        ],
    )
    def test_a_check_that_ran_on_part_of_its_rules_names_what_it_did_not_check(
        self, rows: list[dict[str, Any]], tail: str
    ) -> None:
        lines = Session(specs=specs_of(*rows)).run().lines
        line = next(line for line in lines if line.endswith(tail))
        assert line.startswith("pass ")

    def test_the_claims_come_after_the_checks_with_their_verdicts_lined_up(self) -> None:
        extra = ("--expect", "fps=30", "--expect", "width=720", *UNMEASURABLE_CLAIM)
        lines = Session(vd.measures(**NO_BIT_RATE)).run(*extra).lines
        assert lines[9:] == [
            "claims:",
            "  VERIFIED      fps = 30: measured 30 (tolerance 0.01 fps)",
            "  CONTRADICTED  width = 720: measured 1080",
            "  UNVERIFIED    audio_bitrate_kbps = 192: the audio stream reports no bit rate",
            "result: FAILED, 8 checks (8 pass, 0 warn, 0 FAIL, 0 skip); "
            "3 claims (1 verified, 1 contradicted, 1 unverified)",
        ]

    def test_a_stale_preset_is_a_warning_line_between_the_checks_and_the_claims(self) -> None:
        lines = Session(today=STALE_DAY).run(*EXPECT_FPS_24).lines
        age = (STALE_DAY - FETCHED).days
        assert lines[9] == (
            f"warn preset_stale: {len(HEALTHY_ROWS)} row(s) of the instagram_reels preset were "
            f"fetched up to {age} days ago, more than 90: its thresholds may have changed"
        )
        assert lines[10] == "claims:"

    @pytest.mark.parametrize(
        ("flags", "verdict"), [((), "ok"), (("--strict",), "FAILED")], ids=["plain", "strict"]
    )
    def test_the_result_line_follows_the_strictness_of_the_run(
        self, flags: tuple[str, ...], verdict: str
    ) -> None:
        # A stale preset is only a warning, which counts under --strict alone.
        outcome = Session(today=STALE_DAY).run(*flags)
        assert outcome.lines[-1].startswith(f"result: {verdict}, 8 checks")

    def test_a_path_cannot_forge_a_line(self) -> None:
        lines = Session().run(file=Path("a.mp4\nFAIL container: forged")).lines
        assert len(lines) == 10
        assert lines[0].startswith("'a.mp4\\nFAIL container: forged' against")

    def test_a_very_long_path_is_cut(self) -> None:
        header = Session().run(file=Path("d" * 400 + ".mp4")).lines[0]
        assert header.startswith("'" + "d" * 150)
        assert header.index("…") < 230


class TestJson:
    def test_the_document_has_the_fields_in_the_order_the_task_names_them(self) -> None:
        document = Session().run("--json", "--strict").document
        assert list(document) == [
            "file",
            "platform",
            "preset_verified_on",
            "ok",
            "checks",
            "claims",
            "warnings",
        ]
        assert (document["file"], document["platform"]) == ("final.mp4", PLATFORM)
        assert (document["preset_verified_on"], document["ok"]) == ("2026-10-19", True)
        assert document["claims"] == []
        assert document["warnings"] == []

    def test_the_eight_checks_come_in_the_gate_order_with_their_findings(self) -> None:
        checks = Session().run("--json").document["checks"]
        assert [check["id"] for check in checks] == list(GATE_IDS)
        assert {check["level"] for check in checks} == {"pass"}
        assert set(checks[1]["findings"][0]) == {
            "level",
            "code",
            "message",
            "measured",
            "wanted",
            "sources",
        }

    def test_a_claim_carries_both_values_and_the_reason(self) -> None:
        claims = Session().run("--json", *EXPECT_FPS_24).document["claims"]
        assert claims == [
            {
                "key": "fps",
                "claimed": 24.0,
                "status": "contradicted",
                "measured": 30.0,
                "reason": "tolerance 0.01 fps",
            }
        ]

    def test_silence_is_text_and_never_a_bare_infinity(self) -> None:
        silent = vd.measures(loudness=Loudness(-70.0, -math.inf))
        outcome = Session(silent).run(
            "--json", "--expect", "lufs=-14", "--expect", "true_peak_dbtp=-1"
        )
        assert [claim["measured"] for claim in outcome.document["claims"]] == ["-inf", "-inf"]
        assert "Infinity" not in outcome.out

    def test_the_output_is_one_document_ending_in_a_newline(self) -> None:
        out = Session().run("--json").out
        assert out.endswith("\n}\n")
        assert out.count("\n}\n") == 1

    def test_a_stale_preset_is_a_warning_with_its_age_and_the_pages_behind_it(self) -> None:
        document = Session(today=STALE_DAY).run("--json").document
        [warning] = document["warnings"]
        assert (warning["level"], warning["code"], warning["wanted"]) == (
            "warn",
            "preset_stale",
            90,
        )
        assert warning["measured"] == (STALE_DAY - FETCHED).days
        assert warning["sources"] == ["S3"]


def old_row(field: str, source_id: str, fetched_on: str) -> dict[str, Any]:
    return vd.row(field, True, source_id=source_id, fetched_on=fetched_on)


# Six old rows from five pages, the oldest fetched in June; the pages are not given in order.
OLD_ROWS = [
    old_row("reencodes_uploads", "S9", "2026-07-01"),
    old_row("reencodes_uploads", "S7", "2026-06-01"),
    old_row("reencodes_uploads", "S5", "2026-07-15"),
    old_row("reencodes_uploads", "S4", "2026-07-15"),
    old_row("reencodes_uploads", "S3", "2026-07-15"),
    old_row("edit_lists_allowed", "S3", "2026-07-16"),
]


def loudness_finding(outcome: Outcome) -> dict[str, Any]:
    check = outcome.document["checks"][GATE_IDS.index("loudness")]
    [finding] = [item for item in check["findings"] if item["code"] == "loudness"]
    return cast("dict[str, Any]", finding)


class TestLoudnessTarget:
    @pytest.mark.parametrize(
        ("target", "level", "status"), [("-16", "fail", 1), ("-14.5", "pass", 0)]
    )
    def test_the_target_given_decides_the_loudness_check(
        self, target: str, level: str, status: int
    ) -> None:
        outcome = Session().run("--json", "--loudness-target", target)
        assert outcome.status == status
        assert loudness_finding(outcome)["level"] == level

    def test_the_text_names_the_window_around_the_target_given(self) -> None:
        lines = Session().run("--loudness-target", "-16").lines
        assert "FAIL loudness: integrated loudness -14 LUFS, wanted -17 to -15 LUFS" in lines[7]


REFERENCE = ("--look-reference", "pilot.mov")


class TestLookReference:
    def test_the_series_look_is_a_ninth_check_after_the_gate(self) -> None:
        session = Session()
        outcome = session.run("--json", *REFERENCE)
        checks = outcome.document["checks"]
        assert [check["id"] for check in checks] == [*GATE_IDS, "series_look"]
        assert (checks[-1]["level"], outcome.status) == ("pass", 0)
        assert session.factory.paths == [Path("pilot.mov"), FILE]
        assert session.frames.read == ["final.mp4", "pilot.mov"]

    def test_a_look_apart_from_the_reference_only_warns(self) -> None:
        session = Session()
        session.frames = SolidFrames({"pilot.mov": (40, 60, 200)})
        lines = session.run(*REFERENCE).lines
        assert lines[9].startswith("warn series_look: the luma histogram moved by")
        assert lines[10] == "result: ok, 9 checks (8 pass, 1 warn, 0 FAIL, 0 skip)"
        assert session.run(*REFERENCE, "--strict").status == 1

    def test_without_a_reference_there_is_no_series_look(self) -> None:
        session = Session()
        assert [c["id"] for c in session.run("--json").document["checks"]] == list(GATE_IDS)
        assert session.frames.read == []

    def test_a_reference_that_is_not_there_stops_the_run_before_any_measuring(
        self, tmp_path: Path
    ) -> None:
        file = tmp_path / "final.mp4"
        file.write_bytes(b"x")
        argv = [str(file), "--platform", "delivery", "--look-reference", str(tmp_path / "gone.mov")]
        outcome = real_run(*argv)
        assert (outcome.status, outcome.out) == (2, "")
        assert outcome.err == "dvr-verify: 'gone.mov' cannot be read (No such file or directory)\n"

    def test_without_numpy_a_reference_says_what_to_install(self) -> None:
        blocked = (
            "import sys; sys.modules['numpy'] = None; "
            "from dvrkit.verify_cli import main; sys.exit(main(sys.argv[1:]))"
        )
        argv = ["a.mp4", "--platform", "delivery", "--look-reference", "b.mov"]
        env = {**os.environ, "PYTHONPATH": str(Path(verify_cli.__file__).resolve().parents[1])}
        done = subprocess.run(
            [sys.executable, "-B", "-c", blocked, *argv],
            capture_output=True,
            text=True,
            env=env,
            timeout=120,
            check=False,
        )
        assert (done.returncode, done.stdout) == (2, "")
        last = done.stderr.splitlines()[-1]
        assert last.startswith("dvr-verify: numpy is not installed, but dvr-verify --look-ref")


class TestStaleness:
    def test_the_age_is_the_oldest_row_and_every_page_is_named_once_in_order(self) -> None:
        specs = specs_of(*OLD_ROWS, *HEALTHY_ROWS)
        [warning] = Session(specs=specs).run("--json").document["warnings"]
        assert warning["measured"] == (DAY - date(2026, 6, 1)).days
        assert warning["sources"] == ["S3", "S4", "S5", "S7", "S9"]
        assert warning["message"].startswith(
            "6 row(s) of the instagram_reels preset were fetched up"
        )

    def test_only_the_rows_of_the_judging_platform_count(self) -> None:
        old = pdocs.make_row("fps_range", source_id="S12", fetched_on="2026-01-01")
        doc = pdocs.with_rows(*HEALTHY_ROWS)
        doc["platforms"]["tiktok"] = [old]
        session = Session(specs=pdocs.load(doc))
        assert session.run("--json").document["warnings"] == []
        [warning] = session.run("--json", platform="tiktok").document["warnings"]
        assert warning["code"] == "preset_stale"

    def test_the_delivery_recipe_is_judged_by_its_own_rows(self) -> None:
        old = pdocs.make_row(
            "container_formats", value=["mp4"], source_id="S30", fetched_on="2026-01-01"
        )
        session = Session(specs=pdocs.load(pdocs.make_doc(delivery=[old])))
        document = session.run("--json", platform="delivery").document
        assert document["platform"] == "delivery"
        assert [check["level"] for check in document["checks"][:2]] == ["pass", "skip"]
        assert [warning["code"] for warning in document["warnings"]] == ["preset_stale"]


class TestRefusals:
    def test_an_unknown_platform_lists_the_known_ones_the_recipe_and_master(self) -> None:
        session = Session()
        outcome = session.run(platform="tiktoc")
        assert outcome == Outcome(
            2,
            "",
            f"dvr-verify: unknown platform 'tiktoc'; known: {pdocs.KNOWN}, delivery, master\n",
        )
        assert session.factory.paths == []

    def test_a_very_long_platform_name_is_cut_in_the_message(self) -> None:
        outcome = Session().run(platform="p" * 400)
        assert outcome.status == 2
        assert len(outcome.err) < 300

    @pytest.mark.parametrize(
        ("extra", "message"),
        [
            (("--expect", "fps"), "--expect needs KEY=VALUE, got 'fps'"),
            (("--expect", "speed=3"), "unknown claim key 'speed'; valid keys: width, height"),
            (
                ("--expect", "fps=fast"),
                "claim 'fps' (--expect) must be a positive number such as 29.97, got 'fast'",
            ),
            (("--expect", "fps=30", "--expect", "fps=30"), "claim 'fps' is given twice"),
        ],
    )
    def test_a_claim_that_cannot_be_read_ends_the_run_before_the_file_is_touched(
        self, extra: tuple[str, ...], message: str
    ) -> None:
        session = Session()
        outcome = session.run(*extra)
        assert (outcome.status, outcome.out) == (2, "")
        assert outcome.err.startswith(f"dvr-verify: {message}")
        assert session.factory.paths == []

    @pytest.mark.parametrize(
        ("on", "specs", "message"),
        [
            (
                FileUnavailableError("'gone.mp4' cannot be read (No such file or directory)"),
                HEALTHY_SPECS,
                "'gone.mp4' cannot be read (No such file or directory)",
            ),
            (
                ToolMissingError("ffprobe and ffmpeg not found on PATH; install FFmpeg"),
                HEALTHY_SPECS,
                "ffprobe and ffmpeg not found on PATH; install FFmpeg",
            ),
            (
                None,
                PlatformSpecsError("cannot read the platform specs x.json: gone"),
                "cannot read the platform specs x.json: gone",
            ),
        ],
    )
    def test_a_file_a_tool_or_the_specs_that_are_missing_end_the_run(
        self, on: object, specs: PlatformSpecs | Exception, message: str
    ) -> None:
        outcome = Session(on, specs).run()
        assert outcome == Outcome(2, "", f"dvr-verify: {message}\n")

    def test_a_tool_that_goes_missing_mid_run_leaves_no_half_report(self) -> None:
        file = vd.measures(loudness=ToolMissingError("ffmpeg not found on PATH"))
        outcome = Session(file).run()
        assert outcome == Outcome(2, "", "dvr-verify: ffmpeg not found on PATH\n")


class TestClaimsFile:
    def claims_file(self, folder: Path, content: bytes) -> str:
        path = folder / "claims.json"
        path.write_bytes(content)
        return str(path)

    def test_the_file_adds_its_claims_after_the_pairs(self, tmp_path: Path) -> None:
        path = self.claims_file(tmp_path, b'{"width": 1080, "lufs": -14, "faststart": true}')
        outcome = Session().run("--expect", "fps=30", "--claims", path, "--json")
        claims = outcome.document["claims"]
        assert [claim["key"] for claim in claims] == ["fps", "width", "lufs", "faststart"]
        assert {claim["status"] for claim in claims} == {"verified"}

    def test_a_key_in_the_file_and_in_a_pair_is_refused(self, tmp_path: Path) -> None:
        path = self.claims_file(tmp_path, b'{"fps": 30}')
        outcome = Session().run("--expect", "fps=30", "--claims", path)
        assert outcome == Outcome(2, "", "dvr-verify: claim 'fps' is given twice\n")

    @pytest.mark.parametrize(
        ("content", "message"),
        [
            (b"", "is not JSON: Expecting value"),
            (b"{", "is not JSON: Expecting property name"),
            (b'{"fps": 30, "fps": 30}', "is not JSON: the key 'fps' appears twice in one object"),
            (b'{"fps": NaN}', "is not JSON: NaN is not a finite JSON number"),
            (b"[1, 2]", "must hold a JSON object, got a list"),
            (b"3", "must hold a JSON object, got 3"),
            (b"\xff", "is not UTF-8 text (invalid start byte)"),
            (b'{"speed": 3}', "dvr-verify: unknown claim key 'speed'"),
            (
                b'{"fps": "30"}',
                "dvr-verify: claim 'fps' (claims file) must be a positive number such as 29.97, "
                "got '30'",
            ),
        ],
    )
    def test_a_claims_file_that_cannot_be_read_ends_the_run(
        self, tmp_path: Path, content: bytes, message: str
    ) -> None:
        session = Session()
        outcome = session.run("--claims", self.claims_file(tmp_path, content))
        assert (outcome.status, outcome.out) == (2, "")
        assert message in outcome.err
        assert outcome.err.startswith("dvr-verify: ")
        assert session.factory.paths == []

    def test_a_missing_claims_file_is_named(self, tmp_path: Path) -> None:
        outcome = Session().run("--claims", str(tmp_path / "gone.json"))
        assert outcome.status == 2
        assert outcome.err.startswith("dvr-verify: claims file not found: ")

    def test_a_claims_file_over_the_limit_is_refused(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(verify_cli, "MAX_CLAIMS_BYTES", 8)
        outcome = Session().run("--claims", self.claims_file(tmp_path, b'{"width": 1080}'))
        assert outcome.status == 2
        assert "is larger than 8 bytes" in outcome.err


@pytest.fixture(scope="module")
def clips(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """Real tiny files: a plain clip, a silent one, one without sound, an empty one and a text."""
    folder = tmp_path_factory.mktemp("verify_cli")
    specs = [
        ClipSpec(name="plain.mp4", frames=48, gop=24, audio_codec="aac"),
        ClipSpec(name="silent.mp4", frames=24, audio_codec="aac", audio_args=("-af", "volume=0")),
        ClipSpec(name="picture.mp4", frames=24),
    ]
    found = {path.name: path for path in (make_clip(folder, spec) for spec in specs)}
    (folder / "empty.mp4").write_bytes(b"")
    (folder / "text.mp4").write_text("this is not media\n", encoding="utf-8")
    return {**found, "empty.mp4": folder / "empty.mp4", "text.mp4": folder / "text.mp4"}


def statuses(outcome: Outcome) -> dict[str, str]:
    return {claim["key"]: claim["status"] for claim in outcome.document["claims"]}


@requires_ffmpeg
class TestRealFiles:
    def test_a_plain_clip_is_measured_by_the_real_programs(self, clips: dict[str, Path]) -> None:
        extra = ["width=64", "fps=24", "audio_codec=aac", "has_audio=true", "closed_gop=true"]
        pairs = [part for claim in [*extra, "lufs=-14"] for part in ("--expect", claim)]
        outcome = real_run(str(clips["plain.mp4"]), "--platform", "delivery", "--json", *pairs)
        document = outcome.document
        assert outcome.status == 1
        assert [check["id"] for check in document["checks"]] == list(GATE_IDS)
        assert document["preset_verified_on"] == PlatformSpecs.load().verified_on.isoformat()
        assert statuses(outcome) == {
            **{claim.split("=")[0]: "verified" for claim in extra},
            "lufs": "contradicted",
        }
        lufs = document["claims"][-1]
        assert lufs["measured"] == pytest.approx(-21.8, abs=0.3)
        decode = document["checks"][GATE_IDS.index("decode")]
        assert decode["level"] == "pass"

    def test_a_loudness_target_given_judges_the_master_by_it(self, clips: dict[str, Path]) -> None:
        argv = [str(clips["plain.mp4"]), "--platform", "delivery", "--json"]
        assert loudness_finding(real_run(*argv))["level"] == "fail"
        given = loudness_finding(real_run(*argv, "--loudness-target", "-22"))
        assert (given["level"], given["wanted"]) == ("pass", "-23 to -21 LUFS")

    def test_a_silent_clip_cannot_confirm_a_loudness(self, clips: dict[str, Path]) -> None:
        argv = [
            str(clips["silent.mp4"]),
            "--platform",
            "delivery",
            "--json",
            "--expect",
            "lufs=-14",
        ]
        outcome = real_run(*argv)
        [claim] = outcome.document["claims"]
        assert (claim["status"], claim["measured"]) == ("contradicted", "-inf")

    def test_a_clip_without_sound_contradicts_claims_about_sound(
        self, clips: dict[str, Path]
    ) -> None:
        pairs = ["has_audio=false", "audio_codec=aac", "lufs=-14"]
        argv = [str(clips["picture.mp4"]), "--platform", "delivery", "--json"]
        outcome = real_run(*argv, *[part for claim in pairs for part in ("--expect", claim)])
        assert statuses(outcome) == {
            "has_audio": "verified",
            "audio_codec": "contradicted",
            "lufs": "contradicted",
        }
        assert outcome.document["claims"][1]["measured"] == "no audio stream"

    @pytest.mark.parametrize("name", ["empty.mp4", "text.mp4"])
    def test_a_file_that_is_no_video_fails_its_checks_and_verifies_nothing(
        self, clips: dict[str, Path], name: str
    ) -> None:
        argv = [str(clips[name]), "--platform", "delivery", "--json"]
        outcome = real_run(*argv, "--expect", "width=64", "--expect", "has_audio=false")
        assert outcome.status == 1
        assert {check["level"] for check in outcome.document["checks"]} <= {"fail", "skip"}
        assert set(statuses(outcome).values()) == {"unverified"}


class TestMain:
    @pytest.fixture
    def seen(self, monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, bool]]:
        """Replaces the run and the logging set-up; records what main handed to them."""
        calls: list[tuple[str, bool]] = []

        def fake_execute(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
            calls.append(("stdout errors " + str(out.errors), args.strict))
            return 0

        monkeypatch.setattr(verify_cli, "execute", fake_execute)
        monkeypatch.setattr(
            verify_cli, "configure_logging", lambda verbose: calls.append(("log", verbose))
        )
        return calls

    def test_main_sets_up_logging_and_lets_stdout_escape_what_it_cannot_encode(
        self, seen: list[tuple[str, bool]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(["a.mp4", "--platform", "delivery", "-v", "--strict"]) == 0
        assert seen == [("log", True), ("stdout errors backslashreplace", True)]

    def test_main_takes_the_arguments_of_the_process_when_none_are_given(
        self, seen: list[tuple[str, bool]], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(sys, "argv", ["dvr-verify", "a.mp4", "--platform", "delivery"])
        assert main() == 0
        assert seen[0] == ("log", False)

    def test_a_file_that_is_not_there_is_exit_2(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        status = main([str(tmp_path / "gone.mp4"), "--platform", "delivery"])
        captured = capsys.readouterr()
        assert (status, captured.out) == (2, "")
        assert captured.err == "dvr-verify: 'gone.mp4' cannot be read (No such file or directory)\n"

    def test_a_directory_is_exit_2(self, tmp_path: Path) -> None:
        outcome = real_run(str(tmp_path), "--platform", "delivery")
        assert outcome.status == 2
        assert outcome.err.endswith(" is not a regular file\n")
