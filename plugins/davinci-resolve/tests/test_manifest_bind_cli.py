"""dvr-manifest bind on the command line: arguments, the summary and the exit status."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest
from bind_docs import stand_in, thirty_fps
from bind_rig import SIZE, UNJUDGED, Cli, Rig, Run
from dvrkit.manifest import CheckReport
from dvrkit.manifest_bind_io import ID_RULE
from dvrkit.manifest_bind_ledger import REPEAT
from dvrkit.manifest_checks import Finding
from dvrkit.manifest_cli import PROG, build_parser, main
from dvrkit.probe import FfprobeUnavailableError
from ledger_docs import ENDPOINT, Doc, ledger_document, ledger_entry
from manifest_docs import manifest, shot, stem
from media_files import ClipSpec, make_clip, requires_ffmpeg
from probe_docs import healthy_media

NO_PICTURE = healthy_media(kind="audio", video=None, video_streams=0)
NO_PICTURE_REASON = "the probe fails the file (no_video): the file holds sound and no picture"
JSON_KEYS = [
    "tool",
    "written",
    "exit_code",
    "out",
    "manifest_id",
    "reason",
    "counts",
    "stem_counts",
    "attention",
    "stem_attention",
    "ignored",
    "findings",
]
NO_SOUND = healthy_media(audio=None, audio_streams=0)
NO_SOUND_REASON = "the probe fails the file (audio_missing): the file has no sound stream"


class FailingChecker:
    """A checker that fails every manifest it is given, with one finding."""

    def lifted(self, document: Mapping[str, object]) -> Mapping[str, object]:
        return document

    def check_document(
        self, document: object, base: Path | None = None, verify_files: bool = False
    ) -> CheckReport:
        return CheckReport(None, (Finding("fail", "file_missing", "/shots/0/file", "gone"),))


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


@pytest.fixture
def cli(rig: Rig) -> Cli:
    return Cli(rig)


class TestExitStatus:
    def test_a_written_manifest_ends_with_zero_even_when_a_shot_is_refused(
        self, rig: Rig, cli: Cli
    ) -> None:
        rig.add("s1.mp4", "s2.mp4")
        rig.prober.answer("s2.mp4", NO_PICTURE)

        run = cli.files()

        assert (run.status, run.err) == (0, "")
        assert rig.out.exists()

    def test_takes_nobody_judged_end_with_one_unless_accepted(self, rig: Rig, cli: Cli) -> None:
        rig.add("s1.mp4")
        run = cli.run("--folder", cli.folder, *SIZE)
        assert (run.status, rig.out.exists()) == (1, False)
        assert "--accept-unjudged REASON" in run.out

    def test_nothing_to_bind_ends_with_one_and_writes_nothing(self, rig: Rig, cli: Cli) -> None:
        rig.clips.mkdir()

        run = cli.files()

        assert run.status == 1
        assert run.out == (
            "nothing written: nothing binds to a shot: no file and no ledger entry names one\n"
        )
        assert run.err == ""
        assert not rig.out.exists()

    def test_a_manifest_the_checker_refuses_ends_with_one_and_shows_its_findings(
        self, rig: Rig, cli: Cli
    ) -> None:
        rig.add("s1.mp4")
        rig.tools = replace(rig.tools, checker=FailingChecker())

        run = cli.files()

        assert run.status == 1
        assert run.out.splitlines() == [
            "nothing written: the manifest would fail the checker, so nothing was written: "
            "file_missing at /shots/0/file: gone",
            "checker findings (1):",
            "  fail /shots/0/file file_missing: gone",
        ]
        assert not rig.out.exists()

    def test_clips_that_disagree_on_the_rate_end_with_one_and_say_so(
        self, rig: Rig, cli: Cli
    ) -> None:
        rig.add("s1.mp4", "s2.mp4")
        rig.prober.answer("s2.mp4", thirty_fps())

        run = cli.run("--folder", cli.folder, "--size", "1920x1080")

        assert run.status == 1
        assert run.out.startswith("nothing written: ")
        assert "pass --fps" in run.out
        assert not rig.out.exists()

    def test_options_against_the_skeleton_end_with_one_before_any_probe(
        self, rig: Rig, cli: Cli
    ) -> None:
        rig.add("s1.mp4")
        skeleton = cli.saved(manifest([shot("s1", 1)], width=1920, height=1080), "skeleton.json")

        run = cli.run("--skeleton", skeleton, "--folder", cli.folder, "--size", "1x1")

        assert run.status == 1
        assert run.out.startswith("nothing written: the options contradict the skeleton: ")
        assert rig.prober.calls == []

    def test_a_skeleton_the_checker_refuses_ends_with_one_and_lists_what_it_found(
        self, cli: Cli
    ) -> None:
        skeleton = cli.saved(manifest([shot("s1", 1), shot("s1", 2)]), "skeleton.json")

        run = cli.run("--skeleton", skeleton)

        assert run.status == 1
        assert "checker findings (1):" in run.out
        assert "  fail /shots/1/shot_id duplicate_id: " in run.out

    def check_could_not_run(self, run: Run, reason: str) -> None:
        assert (run.status, run.out) == (2, "")
        assert run.err == f"{PROG}: {reason}\n"

    def test_a_name_that_is_taken_ends_with_two(self, rig: Rig, cli: Cli) -> None:
        rig.add("s1.mp4")
        rig.out.write_text("mine", encoding="utf-8")

        run = cli.files()

        self.check_could_not_run(run, f"{rig.out} already exists; bind never overwrites a file")
        assert rig.out.read_text(encoding="utf-8") == "mine"

    def test_a_skeleton_that_is_not_there_ends_with_two(self, rig: Rig, cli: Cli) -> None:
        gone = rig.inputs / "none.json"

        run = cli.run("--skeleton", str(gone))

        self.check_could_not_run(run, f"skeleton not found: {gone}")

    def test_a_call_without_a_source_ends_with_two(self, cli: Cli) -> None:
        run = cli.run(*SIZE)

        self.check_could_not_run(run, "give at least one of --skeleton, --folder and --ledger")

    def test_a_ledger_that_is_not_there_ends_with_two(self, rig: Rig, cli: Cli) -> None:
        gone = rig.inputs / "none.json"

        run = cli.run("--ledger", str(gone), *SIZE)

        self.check_could_not_run(run, f"ledger not found: {gone}")

    def test_ffprobe_missing_ends_with_two(self, rig: Rig, cli: Cli) -> None:
        rig.add("s1.mp4")
        rig.prober.answer("s1.mp4", FfprobeUnavailableError("ffprobe is not installed"))

        run = cli.files()

        assert (run.status, run.out) == (2, "")
        assert run.err == f"{PROG}: ffprobe is not installed\n"
        assert not rig.out.exists()


class TestArguments:
    @pytest.mark.parametrize(
        "argv",
        [
            ["bind"],
            ["bind", "--out", "m.json", "--size", "0x5"],
            ["bind", "--out", "m.json", "--size", "big"],
            ["bind", "--out", "m.json", "--fps", "0"],
            ["bind", "--out", "m.json", "--fps", "24fps"],
            ["bind", "--out", "m.json", "--origin", "movie"],
            ["bind", "--out", "m.json", "--scene-id", "a b"],
            ["bind", "--out", "m.json", "--manifest-id", "-x"],
            ["bind", "--out", "m.json", "--name", "  "],
            ["bind", "--out", "m.json", "--accept-unjudged", " "],
            ["bind", "--out", "m.json", "--nope"],
        ],
        ids=[
            "no out",
            "a zero size",
            "a size in words",
            "a zero rate",
            "a rate with a unit",
            "an origin that does not exist",
            "a scene id with a space",
            "an id that starts with a dash",
            "a blank name",
            "a blank reason to bind unjudged takes",
            "an unknown option",
        ],
    )
    def test_a_mistake_in_the_arguments_ends_with_two_and_the_usage(
        self, argv: list[str], capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            build_parser().parse_args(argv)

        assert stop.value.code == 2
        shown = capsys.readouterr()
        assert shown.out == ""
        assert shown.err.startswith(f"usage: {PROG} ")

    @pytest.mark.parametrize(
        ("argv", "reason"),
        [
            (["--name", "  "], "argument --name: expected a text that is not empty"),
            (["--scene-id", "a b"], f"argument --scene-id: expected {ID_RULE}, got 'a b'"),
            (["--manifest-id=-x"], f"argument --manifest-id: expected {ID_RULE}, got '-x'"),
        ],
        ids=["a blank name", "a scene id with a space", "an id that starts with a dash"],
    )
    def test_the_reason_of_a_mistake_is_told(
        self, argv: list[str], reason: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit):
            build_parser().parse_args(["bind", "--out", "m.json", *argv])

        assert capsys.readouterr().err.splitlines()[-1] == f"{PROG} bind: error: {reason}"

    def test_the_defaults_are_a_generated_origin_in_the_main_scene(self) -> None:
        args = build_parser().parse_args(["bind", "--out", "m.json"])

        assert (args.origin, args.scene_id, args.no_ai, args.json, args.verbose) == (
            "generated",
            "main",
            False,
            False,
            False,
        )
        assert (args.skeleton, args.folder, args.ledger) == (None, None, None)

    @pytest.mark.parametrize(
        "argv",
        [["-v", "bind", "--out", "m.json"], ["bind", "--out", "m.json", "-v"]],
        ids=["before the command", "after it"],
    )
    def test_verbose_is_accepted_on_either_side_of_the_command(self, argv: list[str]) -> None:
        assert build_parser().parse_args(argv).verbose is True

    def test_every_option_reaches_the_manifest(self, rig: Rig, cli: Cli) -> None:
        rig.add("s1.mp4")
        run = cli.run(
            "--folder",
            cli.folder,
            *SIZE,
            "--name",
            "Demo reel",
            "--language",
            "de",
            "--platform",
            "web",
            "--scene-id",
            "sc9",
            "--no-ai",
            "--manifest-id",
            "reel-1",
            "--media-root",
            cli.folder,
            "--accept-unjudged",
            "seen by the editor",
        )

        assert run.status == 0
        document = rig.manifest()
        project = cast("Doc", document["project"])
        assert document["manifest_id"] == "reel-1"
        assert (project["name"], project["language"], project["platform"]) == (
            "Demo reel",
            "de",
            "web",
        )
        assert project["media_root"] == "clips"
        assert project["disclosure"] == {"ai_generated": False}
        assert rig.shots()["s1"]["scene_id"] == "sc9"
        assert rig.shots()["s1"]["file"] == "s1.mp4"
        assert str(cast("list[Doc]", rig.shots()["s1"]["qc"])[0]["evidence"]).endswith(
            ": seen by the editor"
        )

    def test_the_helps_of_both_commands_are_listed(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            build_parser().parse_args(["--help"])

        assert stop.value.code == 0
        shown = " ".join(capsys.readouterr().out.split())
        assert "check" in shown
        assert (
            "bind clips, a generation ledger and a skeleton into a manifest of what really exists"
            in shown
        )

    def test_the_help_of_bind_tells_what_it_does_and_how_it_ends(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            build_parser().parse_args(["bind", "--help"])

        assert stop.value.code == 0
        shown = capsys.readouterr().out
        assert shown.startswith(f"usage: {PROG} bind ")
        assert (
            "Bind clips, a generation ledger and a skeleton into a manifest of what really "
            "exists. Every file is probed and hashed, and nothing is written unless the manifest "
            "passes the checker, files included. Exit status: 0 the manifest was written (shots "
            "may still be missing or refused), 1 nothing was written, 2 the command could not run."
        ) in shown
        assert "  dvr-manifest bind --folder plates --size 1920x1080 --accept-unjudged" in shown
        assert (
            "  dvr-manifest bind --skeleton plan.json --ledger older.json --ledger newer.json"
            in shown
        )
        assert "project:\n  what a skeleton does not already say" in shown

    @pytest.mark.parametrize(
        "option",
        [
            "--out MANIFEST [",
            "[--skeleton FILE]",
            "[--folder DIR]",
            "[--ledger FILE]",
            "[--size WxH]",
            "[--fps N]",
            "[--media-root DIR]",
            "[--origin {generated,footage,still}]",
            "[--scene-id ID]",
            "[--manifest-id ID]",
        ],
    )
    def test_the_usage_of_bind_names_each_option_with_its_value(
        self, option: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit):
            build_parser().parse_args(["bind", "--help"])

        usage = capsys.readouterr().out.split("\n\n")[0]
        assert option in " ".join(usage.split())


class TestText:
    def test_the_headline_counts_the_shots_by_status(self, rig: Rig, cli: Cli) -> None:
        rig.add("s1.mp4", "s2.mp4", "s3.mp4")
        rig.prober.answer("s3.mp4", NO_PICTURE)

        run = cli.files()

        assert run.out.splitlines()[0] == (
            f"wrote {rig.out} ({rig.manifest()['manifest_id']}): 3 shot(s): 2 ok, 1 refused"
        )

    def test_a_shot_that_is_not_in_order_is_listed_with_its_reason(
        self, rig: Rig, cli: Cli
    ) -> None:
        rig.add("s1.mp4", "s2.mp4")
        rig.prober.answer("s2.mp4", NO_PICTURE)

        run = cli.files()

        assert run.out.splitlines()[1:] == [
            "needs attention (1):",
            f"  s2 refused: {NO_PICTURE_REASON}",
        ]

    def test_ignored_files_are_listed_with_their_source_and_reason(
        self, rig: Rig, cli: Cli
    ) -> None:
        rig.add("s1.mp4", "notes.txt")

        run = cli.files()

        assert run.out.splitlines()[1:] == [
            "ignored (1):",
            "  folder notes.txt: unknown extension '.txt'",
        ]

    @pytest.mark.parametrize(
        ("count", "rest"),
        [(20, []), (21, ["  and 1 more"]), (25, ["  and 5 more"])],
        ids=["a full page", "one over", "five over"],
    )
    def test_a_long_list_stops_after_twenty_rows_and_counts_the_rest(
        self, rig: Rig, cli: Cli, count: int, rest: list[str]
    ) -> None:
        rig.add("s1.mp4", *[f"note{n:02d}.txt" for n in range(count)])

        lines = cli.files().out.splitlines()

        shown = [f"  folder note{n:02d}.txt: unknown extension '.txt'" for n in range(20)]
        assert lines[1] == f"ignored ({count}):"
        assert lines[2:] == [*shown, *rest]

    def test_a_long_name_is_cut_to_two_hundred_characters_with_an_ellipsis(
        self, rig: Rig, cli: Cli
    ) -> None:
        rig.add("s1.mp4", f"{'n' * 240}.txt")

        lines = cli.files().out.splitlines()

        assert lines[2] == f"  folder {'n' * 199}…: unknown extension '.txt'"

    def test_a_name_with_a_line_break_is_shown_on_one_line(self, rig: Rig, cli: Cli) -> None:
        rig.add("s1.mp4", "two\nlines.txt")

        run = cli.files()

        assert "  folder two lines.txt: unknown extension '.txt'" in run.out.splitlines()

    def test_a_name_in_another_script_is_shown_as_it_is(self, rig: Rig, cli: Cli) -> None:
        rig.add("s1.mp4", "кадр 1.mp4")

        run = cli.files()

        assert run.out.splitlines()[2].startswith("  folder кадр 1.mp4: 'кадр 1' is not a valid")


class Speech:
    """A skeleton of a shot and two voice stems, with a ledger that delivered the first line."""

    def __init__(self, rig: Rig, cli: Cli) -> None:
        self.rig = rig
        self.cli = cli
        self.sound = stand_in(rig.inputs, "line1.wav")

    def run(self, *extra: str) -> Run:
        skeleton = manifest([shot("s1", 1)], [stem("line1"), stem("line2")])
        entry = ledger_entry(shot_id=None, narration_id="line1", files=[str(self.sound)])
        return self.cli.run(
            "--skeleton",
            self.cli.saved(skeleton, "skeleton.json"),
            "--ledger",
            self.cli.saved(ledger_document([entry]), "ledger.json"),
            *extra,
        )


@pytest.fixture
def speech(rig: Rig, cli: Cli) -> Speech:
    return Speech(rig, cli)


class TestStems:
    def test_the_headline_counts_the_stems_after_the_shots(self, rig: Rig, speech: Speech) -> None:
        run = speech.run()

        assert run.out.splitlines() == [
            f"wrote {rig.out} ({rig.manifest()['manifest_id']}): 1 shot(s): 1 planned; "
            "2 stem(s): 1 planned, 1 ok"
        ]

    def test_a_stem_that_is_not_in_order_is_listed_with_its_reason(
        self, rig: Rig, speech: Speech
    ) -> None:
        rig.prober.answer("line1.wav", NO_SOUND)

        run = speech.run()

        assert run.out.splitlines()[1:] == [
            "needs attention (1):",
            f"  stem line1 refused: {NO_SOUND_REASON}",
        ]

    def test_the_stems_are_listed_after_the_shots_and_counted_with_them(
        self, rig: Rig, speech: Speech
    ) -> None:
        rig.prober.answer("line1.wav", NO_SOUND)
        rig.prober.answer("s1.mp4", NO_PICTURE)
        rig.add("s1.mp4")

        run = speech.run("--folder", str(rig.clips))

        assert run.out.splitlines()[1:] == [
            "needs attention (2):",
            f"  s1 refused: {NO_PICTURE_REASON}",
            f"  stem line1 refused: {NO_SOUND_REASON}",
        ]

    def test_the_summary_in_json_counts_and_lists_the_stems(self, rig: Rig, speech: Speech) -> None:
        rig.prober.answer("line1.wav", NO_SOUND)

        summary = cast("Doc", json.loads(speech.run("--json").out))

        assert summary["stem_counts"] == {
            "planned": 1,
            "ok": 0,
            "missing": 0,
            "refused": 1,
            "stale": 0,
        }
        assert summary["stem_attention"] == [
            {"stem_id": "line1", "status": "refused", "reason": NO_SOUND_REASON}
        ]
        assert summary["attention"] == []


class TestJson:
    def parsed(self, run: Run) -> Doc:
        return cast("Doc", json.loads(run.out))

    def test_a_written_manifest_has_the_keys_of_the_summary_in_order(
        self, rig: Rig, cli: Cli
    ) -> None:
        rig.add("s1.mp4", "s2.mp4", "notes.txt")
        rig.prober.answer("s2.mp4", NO_PICTURE)

        run = cli.files("--json")

        summary = self.parsed(run)
        assert run.out.startswith('{\n  "tool": "dvr-manifest bind",\n  "written": true,\n')
        assert list(summary) == JSON_KEYS
        assert summary["tool"] == "dvr-manifest bind"
        assert (summary["written"], summary["exit_code"], summary["reason"]) == (True, 0, None)
        assert summary["out"] == str(rig.out)
        assert summary["manifest_id"] == rig.manifest()["manifest_id"]
        assert summary["counts"] == {"planned": 0, "ok": 1, "missing": 0, "refused": 1, "stale": 0}
        assert summary["attention"] == [
            {
                "shot_id": "s2",
                "status": "refused",
                "reason": NO_PICTURE_REASON,
            }
        ]
        assert summary["ignored"] == [
            {"source": "folder", "name": "notes.txt", "reason": "unknown extension '.txt'"}
        ]
        assert summary["findings"] == []

    def test_a_manifest_that_was_not_written_says_so_and_why(self, rig: Rig, cli: Cli) -> None:
        rig.add("s1.mp4")
        rig.tools = replace(rig.tools, checker=FailingChecker())

        run = cli.files("--json")

        summary = self.parsed(run)
        assert run.status == 1
        assert (summary["written"], summary["exit_code"], summary["manifest_id"]) == (
            False,
            1,
            None,
        )
        assert str(summary["reason"]).startswith("the manifest would fail the checker")
        assert summary["counts"] == {"planned": 0, "ok": 1, "missing": 0, "refused": 0, "stale": 0}
        assert summary["findings"] == [
            {"level": "fail", "code": "file_missing", "path": "/shots/0/file", "message": "gone"}
        ]

    def test_a_refusal_before_any_shot_has_zero_counts(self, rig: Rig, cli: Cli) -> None:
        rig.add("s1.mp4")
        skeleton = cli.saved(manifest([shot("s1", 1), shot("s1", 2)]), "skeleton.json")

        summary = self.parsed(cli.run("--skeleton", skeleton, "--json"))

        assert summary["counts"] == dict.fromkeys(
            ("planned", "ok", "missing", "refused", "stale"), 0
        )
        assert cast("list[Doc]", summary["findings"])[0]["code"] == "duplicate_id"

    def test_names_in_any_script_are_not_escaped(self, rig: Rig, cli: Cli) -> None:
        rig.add("s1.mp4", "кадр 1.mp4")

        run = cli.files("--json")

        assert '"name": "кадр 1.mp4"' in run.out

    def test_a_ledger_without_entries_binds_nothing(self, cli: Cli) -> None:
        ledger = cli.saved(ledger_document([]), "ledger.json")

        run = cli.run("--ledger", ledger, *SIZE, "--json")

        assert run.status == 1
        assert self.parsed(run)["written"] is False

    def test_each_ledger_given_is_read_and_a_call_read_twice_is_listed(self, cli: Cli) -> None:
        ledger = cli.saved(ledger_document([ledger_entry(state="failed")]), "ledger.json")

        run = cli.run("--ledger", ledger, "--ledger", ledger, *SIZE, "--json")

        assert self.parsed(run)["ignored"] == [
            {"source": "ledger", "name": f"toolu_1 ({ENDPOINT})", "reason": REPEAT}
        ]


@requires_ffmpeg
class TestWholeProgram:
    def test_bound_with_the_real_ffprobe_the_manifest_passes_dvr_manifest_check(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        clips = tmp_path / "clips"
        clips.mkdir()
        make_clip(clips, ClipSpec(name="s1.mp4", frames=24))
        make_clip(clips, ClipSpec(name="s2_a2.mp4", frames=48))
        out = tmp_path / "assembly.json"

        bound = main(
            ["bind", "--out", str(out), "--folder", str(clips), "--size", "64x36", *UNJUDGED]
        )
        shown = capsys.readouterr()
        checked = main(["check", str(out), "--files", "--strict"])

        assert (bound, shown.err) == (0, "")
        assert shown.out.startswith(f"wrote {out} (bind-")
        assert checked == 0
        assert capsys.readouterr().out == "ok\n"

    def test_a_real_still_is_three_seconds_and_gives_no_rate_to_the_timeline(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        stills = tmp_path / "stills"
        stills.mkdir()
        spec = ClipSpec(name="s1.png", frames=1, video_codec="png", pix_fmt="rgb24")
        make_clip(stills, spec)
        out = tmp_path / "assembly.json"
        arguments = ["bind", "--out", str(out), "--folder", str(stills), "--origin", "still"]

        refused = main([*arguments, "--size", "64x36"])
        told = capsys.readouterr().out
        bound = main([*arguments, "--size", "64x36", "--fps", "24"])
        capsys.readouterr()

        assert refused == 1
        assert told == (
            "nothing written: no clip states a frame rate to take the timeline's from; pass --fps\n"
        )
        shots = json.loads(out.read_text(encoding="utf-8"))["shots"]
        assert (bound, shots[0]["status"], shots[0]["planned_s"]) == (0, "ok", 3.0)
        assert main(["check", str(out), "--files", "--strict"]) == 0

    def test_a_name_that_is_taken_is_refused_by_the_real_program(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        clips = tmp_path / "clips"
        clips.mkdir()
        make_clip(clips, ClipSpec(name="s1.mp4"))
        out = tmp_path / "assembly.json"
        out.write_text("mine", encoding="utf-8")

        status = main(["bind", "--out", str(out), "--folder", str(clips), "--size", "64x36"])

        assert status == 2
        assert capsys.readouterr().err == (
            f"dvr-manifest: {out} already exists; bind never overwrites a file\n"
        )
        assert out.read_text(encoding="utf-8") == "mine"
