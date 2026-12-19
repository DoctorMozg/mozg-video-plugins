"""dvr-probe arguments and manifests: how a run is planned, and what a faulty manifest earns."""

from __future__ import annotations

import logging
import os
import re
import tracemalloc
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from dvrkit import probe_cli
from dvrkit.probe import MediaProber
from dvrkit.probe_cli import PROG, parse_args
from manifest_docs import insert, shot
from probe_cli_docs import (
    BAD_FILES,
    BAD_MANIFESTS,
    BASE,
    LEFT_OUT,
    NO_FILE_SHOTS,
    PROJECT_SETTINGS,
    REFUSED_NUMBERS,
    Run,
    fake_prober,
    headings,
    logged,
    ok_shot,
    parsed,
    plan_of,
    project_folder,
    refusal,
    run,
    stub,
    with_value,
    write_manifest,
)

# Given in the opposite order to the one the refusal names them in.
ALL_EXPECTATIONS = (
    "--origin still --audio none --audio-rate 44100 --size 64x36 --fps 24 --planned-s 5"
)


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    return project_folder(tmp_path, monkeypatch)


@pytest.fixture
def prober() -> MediaProber:
    return fake_prober()


@pytest.fixture
def locked(folder: Path) -> Iterator[Path]:
    """A manifest that nobody may read; skipped where the file system does not enforce modes."""
    path = write_manifest(folder, BASE)
    path.chmod(0)
    if os.access(path, os.R_OK):
        path.chmod(0o600)
        pytest.skip("the file system does not enforce modes here")
    yield path
    path.chmod(0o600)


@pytest.fixture
def sealed(folder: Path) -> Iterator[Path]:
    """A manifest in a folder that nobody may enter, with the same skip as `locked`."""
    box = folder / "box"
    box.mkdir()
    path = write_manifest(box, BASE)
    box.chmod(0)
    if os.access(box, os.X_OK):
        box.chmod(0o700)
        pytest.skip("the file system does not enforce modes here")
    yield path
    box.chmod(0o700)


@pytest.fixture
def peak_memory() -> Callable[[Callable[[], Run]], tuple[Run, int]]:
    """Runs a command and gives its result with the most memory it held at any moment."""

    def measure(action: Callable[[], Run]) -> tuple[Run, int]:
        tracemalloc.start()
        try:
            return action(), tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()

    return measure


def usage_error(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[object, str, str]:
    """The exit code, standard output and standard error of a command line that was refused."""
    with pytest.raises(SystemExit) as stop:
        parse_args(argv)
    shown = capsys.readouterr()
    return stop.value.code, shown.out, shown.err


class TestUsage:
    @pytest.mark.parametrize(
        ("argv", "message"),
        [
            ([], "give media files to probe, or --manifest MANIFEST"),
            (["--json", "--strict"], "give media files to probe, or --manifest MANIFEST"),
            (["--"], "give media files to probe, or --manifest MANIFEST"),
            (["a.mp4", "--shot", "s1"], "--shot needs --manifest"),
            (["a.mp4", "--manifest", "m.json"], "media files and --manifest cannot be given"),
            (["--manifest", "m.json", "a.mp4"], "media files and --manifest cannot be given"),
            (["--manifest", "m.json", "--", "a.mp4"], "media files and --manifest cannot be given"),
            (["a.mp4", "--nope"], "unrecognized arguments: --nope"),
            (["--manifest"], "argument --manifest: expected one argument"),
            (["a.mp4", "--origin", "alien"], "argument --origin: invalid choice: 'alien'"),
            (["a.mp4", "--audio", "loud"], "argument --audio: invalid choice: 'loud'"),
        ],
    )
    def test_a_mistake_in_the_arguments_ends_with_status_two_and_the_usage(
        self, capsys: pytest.CaptureFixture[str], argv: list[str], message: str
    ) -> None:
        code, out, err = usage_error(capsys, *argv)

        assert (code, out) == (2, "")
        assert err.startswith(f"usage: {PROG} ")
        assert err.splitlines()[-1].startswith(f"{PROG}: error: {message}")

    def test_one_expectation_option_beside_a_manifest_is_refused_by_its_name(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _, _, err = usage_error(capsys, "--manifest", "m.json", "--audio", "none", "--json")

        assert err.splitlines()[-1] == (
            f"{PROG}: error: --audio cannot be given with --manifest; the shots decide"
        )

    def test_every_expectation_option_refused_is_named_in_a_fixed_order(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _, _, err = usage_error(capsys, "--manifest", "m.json", *ALL_EXPECTATIONS.split())

        assert err.splitlines()[-1] == (
            f"{PROG}: error: --planned-s, --fps, --size, --audio-rate, --audio, --origin "
            "cannot be given with --manifest; the shots decide"
        )

    @pytest.mark.parametrize(("option", "hint", "value"), REFUSED_NUMBERS)
    def test_a_number_that_is_not_one_is_refused_and_shown(
        self, capsys: pytest.CaptureFixture[str], option: str, hint: str, value: str
    ) -> None:
        _, out, err = usage_error(capsys, "a.mp4", option, value)

        assert out == ""
        assert err.splitlines()[-1] == f"{PROG}: error: argument {option}: {hint}, got {value!r}"

    @pytest.mark.parametrize(
        ("option", "value", "kept"),
        [
            ("--planned-s", "999999999.999999999", 1e9),
            ("--planned-s", "0.001", 0.001),
            ("--planned-s", "5", 5.0),
            ("--fps", "23.976", 23.976),
            ("--audio-rate", "1", 1),
            ("--audio-rate", "999999999", 999999999),
            ("--size", "1x1", (1, 1)),
            ("--size", "999999X999999", (999999, 999999)),
            ("--size", "001920x01080", (1920, 1080)),
        ],
    )
    def test_the_numbers_at_the_edge_of_what_is_taken_are_taken(
        self, option: str, value: str, kept: object
    ) -> None:
        args = parse_args(["a.mp4", option, value])

        assert getattr(args, option.lstrip("-").replace("-", "_")) == kept


class TestArguments:
    def test_every_option_reaches_the_arguments(self) -> None:
        argv = ["a.mp4", "--planned-s", "2.5", "--fps", "23.976", "--size", "1920X1080"]
        argv += ["--audio-rate", "44100", "--audio", "speech_lipsync", "--origin", "title"]

        args = parse_args([*argv, "--json", "--strict", "-v"])

        assert vars(args) == {
            "files": [Path("a.mp4")],
            "manifest": None,
            "shot": None,
            "planned_s": 2.5,
            "fps": 23.976,
            "size": (1920, 1080),
            "audio_rate": 44100,
            "audio_content": "speech_lipsync",
            "origin": "title",
            "json": True,
            "strict": True,
            "verbose": True,
        }

    def test_nothing_is_set_unless_asked_for(self) -> None:
        assert vars(parse_args(["a.mp4"])) == {
            "files": [Path("a.mp4")],
            "manifest": None,
            "shot": None,
            "planned_s": None,
            "fps": None,
            "size": None,
            "audio_rate": None,
            "audio_content": None,
            "origin": None,
            "json": False,
            "strict": False,
            "verbose": False,
        }

    def test_the_manifest_form_takes_a_manifest_and_any_number_of_shots(self) -> None:
        args = parse_args(["--manifest", "m.json", "--shot", "s2", "--shot", "s1", "--verbose"])

        assert (args.manifest, args.shot, args.files, args.verbose) == (
            Path("m.json"),
            ["s2", "s1"],
            [],
            True,
        )

    def test_files_and_options_may_come_in_any_order(self) -> None:
        args = parse_args(["a.mp4", "--fps", "24", "b.mp4", "--json", "c.mp4"])

        assert (args.files, args.fps, args.json) == (
            [Path("a.mp4"), Path("b.mp4"), Path("c.mp4")],
            24.0,
            True,
        )

    @pytest.mark.parametrize(
        ("argv", "files"),
        [
            (
                ["a.mp4", "--fps", "24", "--", "-odd.mp4", "--json", "-v"],
                ["a.mp4", "-odd.mp4", "--json", "-v"],
            ),
            (["--fps", "24", "--", "-odd.mp4", "--"], ["-odd.mp4", "--"]),
            (["--", "-odd.mp4"], ["-odd.mp4"]),
        ],
    )
    def test_the_names_after_a_double_dash_are_files_whatever_they_look_like(
        self, argv: list[str], files: list[str]
    ) -> None:
        args = parse_args(argv)

        assert args.files == [Path(name) for name in files]
        assert (args.json, args.verbose) == (False, False)

    def test_the_help_ends_with_status_zero_and_names_every_option(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setenv("COLUMNS", "1000")
        with pytest.raises(SystemExit) as stop:
            parse_args(["--help"])

        shown = capsys.readouterr()
        assert (stop.value.code, shown.err) == (0, "")
        assert " ".join(shown.out.split()).startswith(
            "usage: dvr-probe [-h] [--manifest MANIFEST] [--shot ID] [--planned-s S] [--fps N] "
            "[--size WxH] [--audio-rate HZ] [--audio {none,ambience,speech_lipsync,sync_sfx}] "
            "[--origin {generated,footage,title,still}] [--json] [--strict] [-v] [FILE ...]"
        )

    def test_the_help_explains_the_exit_statuses_and_shows_both_forms(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setenv("COLUMNS", "1000")
        with pytest.raises(SystemExit):
            parse_args(["--help"])

        out = capsys.readouterr().out
        statuses = "Exit status: 0 nothing failed, 1 a check failed (with --strict, a warning too)"
        assert statuses in " ".join(out.split())
        assert "  dvr-probe plates/s1.mp4 --planned-s 5 --fps 24 --size 1920x1080 --audio" in out
        assert "  dvr-probe --manifest assembly.json --strict --json\n" in out


class TestPlanning:
    def test_each_shot_is_held_to_its_own_plan_and_the_settings_of_the_project(
        self, folder: Path, prober: MediaProber
    ) -> None:
        document = plan_of(
            ok_shot("s1", 1, "clean.mp4", audio_content="ambience"),
            ok_shot("s2", 2, "clean.mp4", planned_s=1),
            ok_shot("s3", 3, "silent.mp4", audio_content="speech_lipsync"),
            ok_shot("s4", 4, "title.png", origin="still"),
        )

        code, out, err = run(prober, "--manifest", str(write_manifest(folder, document)))

        assert (code, err) == (1, "")
        assert headings(out) == [
            f"{folder}/clean.mp4 (shot s1)",
            f"{folder}/clean.mp4 (shot s2)",
            f"{folder}/silent.mp4 (shot s3)",
            f"{folder}/title.png (shot s4)",
            "4 files: 2 fail, 0 warn, 2 ok",
        ]
        assert "fail frames_off_plan: 121 frames where 1 s at 24 fps is 24" in out
        assert "fail audio_missing: the shot expects sound (audio_content 'speech_lipsync')" in out

    def test_a_window_of_a_longer_take_is_not_held_to_the_planned_length(
        self, folder: Path, prober: MediaProber
    ) -> None:
        document = plan_of(
            ok_shot("s1", 1, "clean.mp4", planned_s=1, in_s=1, out_s=2),
            ok_shot("s2", 2, "clean.mp4", planned_s=1),
            ok_shot("s3", 3, "clean.mp4", planned_s=1, take_from="s1", in_s=2, out_s=3),
        )

        out = run(prober, "--manifest", str(write_manifest(folder, document)), "--json").out

        files = parsed(out)["files"]
        assert [[f["code"] for f in entry["findings"]] for entry in files] == [
            [],
            ["frames_off_plan"],
            [],
        ]

    def test_an_insert_is_held_to_its_own_planned_length_like_any_shot(
        self, folder: Path, prober: MediaProber
    ) -> None:
        document = plan_of(
            ok_shot("s1", 1, "clean.mp4"),
            insert("i1", 2, "s1", 1, status="ok", file="clean.mp4", planned_s=1),
        )

        out = run(prober, "--manifest", str(write_manifest(folder, document)), "--json").out

        files = parsed(out)["files"]
        assert [(entry["shot_id"], [f["code"] for f in entry["findings"]]) for entry in files] == [
            ("s1", []),
            ("i1", ["frames_off_plan"]),
        ]

    def test_an_insert_that_plays_its_own_sound_expects_sound_in_its_file(
        self, folder: Path, prober: MediaProber
    ) -> None:
        document = plan_of(
            ok_shot("s1", 1, "silent.mp4"),
            insert(
                "i1",
                2,
                "s1",
                1,
                status="ok",
                file="silent.mp4",
                planned_s=5,
                insert_sound="add",
                audio_content="ambience",
            ),
        )

        out = run(prober, "--manifest", str(write_manifest(folder, document)), "--json").out

        files = parsed(out)["files"]
        assert [[f["code"] for f in entry["findings"]] for entry in files] == [
            [],
            ["audio_missing"],
        ]

    def test_an_insert_not_yet_made_is_skipped_like_a_shot_not_yet_made(
        self, folder: Path, prober: MediaProber
    ) -> None:
        document = plan_of(ok_shot("s1", 1, "clean.mp4"), insert("i1", 2, "s1", 1))

        out = run(prober, "--manifest", str(write_manifest(folder, document)), "--json").out

        assert [entry["shot_id"] for entry in parsed(out)["files"]] == ["s1"]
        assert [entry["shot_id"] for entry in parsed(out)["skipped"]] == ["i1"]

    def test_a_shot_without_audio_content_expects_no_sound_and_one_with_it_does(
        self, folder: Path, prober: MediaProber
    ) -> None:
        document = plan_of(
            ok_shot("s1", 1, "silent.mp4"),
            ok_shot("s2", 2, "silent.mp4", audio_content="none"),
            ok_shot("s3", 3, "silent.mp4", audio_content="ambience"),
        )

        out = run(prober, "--manifest", str(write_manifest(folder, document)), "--json").out

        files = parsed(out)["files"]
        assert [[f["code"] for f in entry["findings"]] for entry in files] == [
            [],
            [],
            ["audio_missing"],
        ]

    @pytest.mark.parametrize(("project", "code"), PROJECT_SETTINGS)
    def test_the_settings_of_the_project_reach_the_rules(
        self, folder: Path, prober: MediaProber, project: dict[str, int], code: str
    ) -> None:
        document = plan_of(ok_shot("s1", 1, "clean.mp4"), **project)

        out = run(prober, "--manifest", str(write_manifest(folder, document))).out

        assert f"warn {code}: " in out

    def test_a_project_without_an_audio_rate_takes_forty_eight_kilohertz(
        self, folder: Path, prober: MediaProber
    ) -> None:
        document = plan_of(ok_shot("s1", 1, "cd.mp4"))

        out = run(prober, "--manifest", str(write_manifest(folder, document))).out

        assert "the sound runs at 44100 Hz and the project at 48000 Hz" in out

    def test_relative_files_start_at_the_folder_of_the_manifest_not_at_the_working_folder(
        self, folder: Path, prober: MediaProber, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = write_manifest(folder, plan_of(ok_shot("s1", 1, "sub/../clean.mp4")))
        monkeypatch.chdir(tmp_path)

        out = run(prober, "--manifest", str(path)).out

        assert headings(out)[0] == f"{folder}/sub/../clean.mp4 (shot s1)"

    def test_a_manifest_given_by_a_relative_path_has_its_files_beside_it(
        self, folder: Path, prober: MediaProber
    ) -> None:
        stub(folder, "sub/clean.mp4")
        write_manifest(folder / "sub", BASE, "m.json")

        assert headings(run(prober, "--manifest", "sub/m.json").out) == [
            "sub/clean.mp4 (shot s1)",
            "1 file: 0 fail, 0 warn, 1 ok",
        ]

    @pytest.mark.parametrize("root", ["sub", "{folder}/sub"])
    def test_the_media_root_of_the_project_decides_where_the_files_are(
        self, folder: Path, prober: MediaProber, root: str
    ) -> None:
        stub(folder, "sub/x.mp4")
        document = plan_of(ok_shot("s1", 1, "x.mp4"), media_root=root.format(folder=folder))

        out = run(prober, "--manifest", str(write_manifest(folder, document))).out

        assert headings(out) == [f"{folder}/sub/x.mp4 (shot s1)", "1 file: 0 fail, 0 warn, 1 ok"]

    @pytest.mark.parametrize(("fields", "reason"), NO_FILE_SHOTS)
    def test_a_shot_with_nothing_to_probe_is_listed_as_skipped_and_never_fails(
        self, folder: Path, prober: MediaProber, fields: dict[str, str], reason: str
    ) -> None:
        document = plan_of(shot("s7", 1, **fields))

        result = run(prober, "--manifest", str(write_manifest(folder, document)), "--strict")

        assert result == (
            0,
            f"skipped s7: {reason}\n0 files: 0 fail, 0 warn, 0 ok; 1 skipped\n",
            "",
        )

    def test_a_stale_shot_still_has_its_file_probed(
        self, folder: Path, prober: MediaProber
    ) -> None:
        document = plan_of(ok_shot("s1", 1, "clean.mp4", status="stale"))

        out = run(prober, "--manifest", str(write_manifest(folder, document))).out

        assert out.endswith("1 file: 0 fail, 0 warn, 1 ok\n")

    def test_a_manifest_without_shots_probes_nothing_and_passes(
        self, folder: Path, prober: MediaProber
    ) -> None:
        result = run(prober, "--manifest", str(write_manifest(folder, plan_of())))

        assert result == (0, "0 files: 0 fail, 0 warn, 0 ok\n", "")

    def test_the_shots_to_look_at_can_be_chosen_by_id(
        self, folder: Path, prober: MediaProber
    ) -> None:
        document = plan_of(
            ok_shot("s1", 1, "clean.mp4"),
            ok_shot("s2", 2, "untagged.mp4"),
            shot("s3", 3),
            ok_shot("s4", 4, "off_plan.mp4"),
            shot("s5", 5, status="missing"),
        )
        path = str(write_manifest(folder, document))
        asked = ["--shot", "s5", "--shot", "s4", "--shot", "s3", "--shot", "s1"]

        _, out, _ = run(prober, "--manifest", path, *asked)

        # Files and skipped shots both come in the order of the manifest, not of the request.
        assert headings(out) == [
            f"{folder}/clean.mp4 (shot s1)",
            f"{folder}/off_plan.mp4 (shot s4)",
            f"skipped s3: {LEFT_OUT}",
            "skipped s5: status 'missing' has no file to probe",
            "2 files: 1 fail, 0 warn, 1 ok; 2 skipped",
        ]

    def test_a_shot_that_is_not_in_the_manifest_ends_with_status_two(
        self, folder: Path, prober: MediaProber
    ) -> None:
        path = write_manifest(folder, BASE)

        result = run(prober, "--manifest", str(path), "--shot", "s1", "--shot", "s9", "--shot", "x")

        assert result == (2, "", refusal("the manifest has no shot 's9', 'x'"))

    def test_a_shot_that_is_not_chosen_is_not_looked_at(
        self, folder: Path, prober: MediaProber
    ) -> None:
        faulty = with_value(ok_shot("s2", 2, "x"), "/planned_s", ...)
        path = write_manifest(folder, plan_of(ok_shot("s1", 1, "clean.mp4"), faulty))

        assert run(prober, "--manifest", str(path), "--shot", "s1").code == 0
        assert run(prober, "--manifest", str(path)).code == 2

    def test_an_unreadable_file_fails_its_shot_and_the_others_go_on(
        self, folder: Path, prober: MediaProber
    ) -> None:
        document = plan_of(ok_shot("s1", 1, "gone.mp4"), ok_shot("s2", 2, "clean.mp4"))

        code, out, _ = run(prober, "--manifest", str(write_manifest(folder, document)))

        assert code == 1
        assert f"{folder}/gone.mp4 (shot s1)\n  fail unreadable: 'gone.mp4' does not exist\n" in out
        assert out.endswith("2 files: 1 fail, 0 warn, 1 ok\n")

    def test_a_file_name_with_a_null_byte_is_an_unreadable_file_and_not_a_crash(
        self, folder: Path, prober: MediaProber
    ) -> None:
        document = plan_of(ok_shot("s1", 1, "a\u0000b.mp4"))

        code, out, _ = run(prober, "--manifest", str(write_manifest(folder, document)))

        assert code == 1
        assert re.search(
            r"  fail unreadable: 'a\\x00b\.mp4' cannot be read "
            r"\((?:stat: )?embedded null (?:byte|character in path)\)\n",
            out,
        )

    def test_the_manifest_and_its_folder_are_left_exactly_as_they_were(
        self, folder: Path, prober: MediaProber
    ) -> None:
        path = write_manifest(folder, plan_of(ok_shot("s1", 1, "off_plan.mp4")))
        before = (path.read_bytes(), path.stat().st_mtime_ns, sorted(os.listdir(folder)))

        run(prober, "--manifest", str(path), "--strict")

        assert (path.read_bytes(), path.stat().st_mtime_ns, sorted(os.listdir(folder))) == before


class TestReport:
    def test_the_json_names_the_shot_of_each_file_and_lists_what_was_skipped(
        self, folder: Path, prober: MediaProber
    ) -> None:
        document = plan_of(
            ok_shot("s1", 1, "clean.mp4"), ok_shot("s2", 2, "gone.mp4"), shot("s3", 3)
        )

        result = run(prober, "--manifest", str(write_manifest(folder, document)), "--json")

        report = parsed(result.out)
        assert (result.code, result.err) == (1, "")
        assert list(report["files"][0]) == ["path", "shot_id", "ok", "facts", "findings"]
        assert [(e["path"], e["shot_id"], e["ok"]) for e in report["files"]] == [
            (f"{folder}/clean.mp4", "s1", True),
            (f"{folder}/gone.mp4", "s2", False),
        ]
        assert report["skipped"] == [{"shot_id": "s3", "reason": LEFT_OUT}]

    def test_a_skipped_shot_does_not_count_against_a_strict_run(
        self, folder: Path, prober: MediaProber
    ) -> None:
        document = plan_of(ok_shot("s1", 1, "clean.mp4"), shot("s3", 3))

        assert (
            run(prober, "--manifest", str(write_manifest(folder, document)), "--strict").code == 0
        )

    def test_a_shot_id_that_tries_to_break_the_line_stays_on_one_line(
        self, folder: Path, prober: MediaProber
    ) -> None:
        document = plan_of(ok_shot("s1\nfail forged\x1b[31m", 1, "clean.mp4"), shot("p\nq", 2))

        out = run(prober, "--manifest", str(write_manifest(folder, document))).out

        assert headings(out)[0].endswith("(shot s1 fail forged?[31m)")
        assert f"skipped p q: {LEFT_OUT}" in out

    def test_a_shot_id_of_thousands_of_characters_is_cut_in_the_text_and_whole_in_the_json(
        self, folder: Path, prober: MediaProber
    ) -> None:
        long, left_out = "s" * 5000, "t" * 5000
        document = plan_of(ok_shot(long, 1, "clean.mp4"), shot(left_out, 2))
        path = str(write_manifest(folder, document))

        text = run(prober, "--manifest", path).out
        report = parsed(run(prober, "--manifest", path, "--json").out)

        assert headings(text)[0].endswith(f"(shot {'s' * 79}…)")  # 80 characters
        assert f"skipped {'t' * 79}…: {LEFT_OUT}\n" in text
        assert (report["files"][0]["shot_id"], report["skipped"][0]["shot_id"]) == (long, left_out)

    def test_the_plan_logs_the_shots_it_leaves_out_and_what_came_of_the_run(
        self, folder: Path, prober: MediaProber, caplog: pytest.LogCaptureFixture
    ) -> None:
        document = plan_of(ok_shot("s1", 1, "clean.mp4"), shot("s2", 2))
        path = str(write_manifest(folder, document))

        with caplog.at_level(logging.INFO, logger="dvrkit.probe_cli"):
            run(prober, "--manifest", path)

        assert logged(caplog) == [
            f"skipping shot 's2': {LEFT_OUT}",
            "1 shot(s) to probe, 1 skipped",
            "probing 1 file(s) (strict=False)",
            "1 file(s) probed, 1 skipped: exit status 0",
        ]


class TestFaultyManifests:
    @pytest.mark.parametrize(("document", "message"), BAD_MANIFESTS)
    def test_a_manifest_that_cannot_be_trusted_ends_with_status_two_and_names_the_place(
        self, folder: Path, prober: MediaProber, document: dict[str, object], message: str
    ) -> None:
        path = write_manifest(folder, document)

        assert run(prober, "--manifest", str(path)) == (2, "", refusal(message))

    @pytest.mark.parametrize(("content", "tail"), BAD_FILES)
    def test_a_file_that_is_no_manifest_ends_with_status_two_and_says_what_it_is(
        self, folder: Path, prober: MediaProber, content: bytes, tail: str
    ) -> None:
        path = write_manifest(folder, content)

        assert run(prober, "--manifest", str(path)) == (2, "", refusal(f"manifest {path} {tail}"))

    def test_a_repeated_key_of_thousands_of_characters_is_cut_in_the_refusal(
        self, folder: Path, prober: MediaProber
    ) -> None:
        key = "k" * 5000
        path = write_manifest(folder, f'{{"{key}": 1, "{key}": 2}}')

        err = run(prober, "--manifest", str(path)).err

        assert err.count("\n") == 1
        assert err.endswith("kkkkkkkkkkkkkkkkkkkk…\n")
        assert len(err) < len(f"{PROG}: manifest {path} is not JSON: the key '") + 300

    def test_a_value_of_thousands_of_characters_is_cut_in_the_refusal(
        self, folder: Path, prober: MediaProber
    ) -> None:
        document = with_value(BASE, "/shots/0/origin", "x" * 5000)

        err = run(prober, "--manifest", str(write_manifest(folder, document))).err

        assert err.count("\n") == 1
        assert err.endswith("xxxxxxxxxxxxxxxxxxxx…\n")
        assert len(err) < 400


class TestManifestFile:
    def test_a_manifest_that_is_not_there_ends_with_status_two_and_the_reason(
        self, folder: Path, prober: MediaProber
    ) -> None:
        gone = folder / "gone.json"

        assert run(prober, "--manifest", str(gone)) == (
            2,
            "",
            refusal(f"manifest not found: {gone}"),
        )

    def test_a_folder_is_not_a_manifest(self, folder: Path, prober: MediaProber) -> None:
        assert run(prober, "--manifest", str(folder)) == (
            2,
            "",
            refusal(f"manifest path is not a file: {folder}"),
        )

    def test_a_pipe_is_refused_and_never_opened(
        self, folder: Path, prober: MediaProber, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        pipe = folder / "pipe.json"
        os.mkfifo(pipe)
        # Opening a pipe nobody writes to blocks for good, so a regression must fail fast.
        monkeypatch.setattr(Path, "open", lambda *_, **__: pytest.fail("the pipe was opened"))

        assert run(prober, "--manifest", str(pipe)).err == refusal(
            f"manifest path is not a file: {pipe}"
        )

    def test_a_manifest_that_cannot_be_read_ends_with_status_two(
        self, prober: MediaProber, locked: Path
    ) -> None:
        assert run(prober, "--manifest", str(locked)) == (
            2,
            "",
            refusal(f"cannot read {locked}: Permission denied"),
        )

    def test_a_folder_that_cannot_be_entered_ends_with_status_two(
        self, prober: MediaProber, sealed: Path
    ) -> None:
        code, out, err = run(prober, "--manifest", str(sealed))

        assert (code, out) == (2, "")
        assert err.startswith(f"{PROG}: ")
        assert "Permission denied" in err

    def test_a_manifest_over_the_size_limit_ends_with_status_two(
        self, folder: Path, prober: MediaProber, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = write_manifest(folder, BASE)
        monkeypatch.setattr(probe_cli, "MAX_MANIFEST_BYTES", path.stat().st_size - 1)

        assert run(prober, "--manifest", str(path)) == (
            2,
            "",
            refusal(f"manifest is larger than {path.stat().st_size - 1} bytes: {path}"),
        )

    def test_a_manifest_exactly_at_the_size_limit_is_read(
        self, folder: Path, prober: MediaProber, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = write_manifest(folder, BASE)
        monkeypatch.setattr(probe_cli, "MAX_MANIFEST_BYTES", path.stat().st_size)

        assert run(prober, "--manifest", str(path)).code == 0

    def test_the_size_limit_is_thirty_two_mebibytes(self) -> None:
        assert probe_cli.MAX_MANIFEST_BYTES == 32 * 1024 * 1024

    def test_a_file_far_over_the_limit_is_refused_without_loading_it(
        self,
        folder: Path,
        prober: MediaProber,
        monkeypatch: pytest.MonkeyPatch,
        peak_memory: Callable[[Callable[[], Run]], tuple[Run, int]],
    ) -> None:
        path = folder / "huge.json"
        path.write_bytes(b" " * 3_000_000)
        monkeypatch.setattr(probe_cli, "MAX_MANIFEST_BYTES", 10)

        result, peak = peak_memory(lambda: run(prober, "--manifest", str(path)))

        assert result.code == 2
        assert peak < 1_000_000
