"""The dvr-prepare command line: arguments, output, exit statuses and what reaches which stream."""

from __future__ import annotations

import errno
import io
import json
import logging
import sys
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest
from dvrkit import prepare_cli
from dvrkit.prepare_cli import (
    Tools,
    _escape_unencodable,
    build_parser,
    execute,
    main,
    real_tools,
)
from dvrkit.prepare_estimate import describe_size
from dvrkit.prepare_ffmpeg import FfmpegError, FfmpegUnavailableError
from dvrkit.probe import FfprobeUnavailableError, MediaFacts
from manifest_docs import manifest, shot
from media_files import requires_ffmpeg
from prepare_docs import fine_clip, made_copy, provider_clip
from prepare_fakes import FakeConverter, FakeHasher, FakeProber
from prepare_media import pcm_clip
from prepare_media import provider_clip as real_provider_clip

NOW = 1_700_000_000.0
ROOM = 10**12


@dataclass(frozen=True)
class Result:
    status: int
    out: str
    err: str

    @property
    def json(self) -> dict[str, Any]:
        found: dict[str, Any] = json.loads(self.out)
        return found


class Cli:
    """The command line over fakes: sources are real (empty) files, their facts are made up."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.plates = self.root / "plates"
        self.plates.mkdir()
        self.out = self.root / "out"
        self.prober = FakeProber()
        self.hasher = FakeHasher()
        self.converter = FakeConverter(self.root)
        self.free: int | None = ROOM
        self.tools = Tools(
            self.prober, self.hasher, self.converter, lambda _: self.free, lambda: NOW
        )

    def clip(self, name: str, facts: MediaFacts | None = None) -> Path:
        """A source file with the facts of an AAC clip unless told; its copy reads as a good one."""
        path = self.plates / name
        path.write_bytes(name.encode())
        self.prober.facts[path] = facts or provider_clip(path=path)
        part = self.out / f"{path.stem}.mov.part"
        self.prober.facts[part] = replace(made_copy(), path=part)
        return path

    def run(self, *argv: str) -> Result:
        args = build_parser().parse_args(argv)
        out, err = io.StringIO(), io.StringIO()
        status = execute(args, out, err, self.tools)
        return Result(status, out.getvalue(), err.getvalue())

    def folder(self, command: str, *extra: str) -> Result:
        return self.run(command, "--folder", str(self.plates), "--out", str(self.out), *extra)


@pytest.fixture
def cli(tmp_path: Path) -> Cli:
    return Cli(tmp_path)


class TestArguments:
    @pytest.mark.parametrize(
        "argv",
        [
            [],
            ["plan"],
            ["plan", "--out", "o"],
            ["plan", "--folder", "d", "--files", "f", "--out", "o"],
            ["plan", "--manifest", "m", "--folder", "d", "--out", "o"],
            ["plan", "--folder", "d", "--out", "o", "--silence", "mute"],
            ["plan", "--folder", "d", "--out", "o", "--min-free-gib", "-1"],
            ["plan", "--folder", "d", "--out", "o", "--min-free-gib", "lots"],
            ["plan", "--folder", "d", "--out", "o", "--min-free-gib", "2x"],
            ["plan", "--folder", "d", "--out", "o", "--min-free-gib", "1000000"],
            ["plan", "--folder", "d", "--out", "o", "--min-free-gib", "0.1234567"],
            ["plan", "--folder", "d", "--out", "o", "--plan", "p.json"],
            ["apply", "--files", "--out", "o"],
            ["unfold", "--folder", "d", "--out", "o"],
        ],
        ids=lambda argv: " ".join(argv) or "nothing",
    )
    def test_a_call_that_does_not_make_sense_is_a_usage_error(
        self, argv: list[str], capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stopped:
            build_parser().parse_args(argv)

        assert stopped.value.code == 2
        assert "usage: dvr-prepare" in capsys.readouterr().err

    @pytest.mark.parametrize("gib", ["0", "0.5", "2", "100.25", "999999", "0.123456"])
    def test_a_reserve_is_a_plain_number_of_gib(self, gib: str) -> None:
        args = build_parser().parse_args(
            ["plan", "--folder", "d", "--out", "o", "--min-free-gib", gib]
        )

        assert args.min_free_gib == float(gib)

    def test_a_reserve_that_is_no_number_is_explained(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit):
            build_parser().parse_args(
                ["plan", "--folder", "d", "--out", "o", "--min-free-gib", "lots"]
            )

        assert "expected a number of GiB such as 2 or 0.5, got 'lots'" in capsys.readouterr().err

    def test_the_defaults_add_silence_and_keep_two_gib(self) -> None:
        args = build_parser().parse_args(["apply", "--files", "a.mp4", "b.mp4", "--out", "o"])

        assert (args.silence, args.min_free_gib, args.plan, args.json) == ("add", 2.0, None, False)
        assert args.files == [Path("a.mp4"), Path("b.mp4")]

    @pytest.mark.parametrize(
        "argv",
        [
            ["-v", "plan", "--folder", "d", "--out", "o"],
            ["plan", "--folder", "d", "--out", "o", "-v"],
        ],
    )
    def test_verbose_may_stand_before_or_after_the_command(self, argv: list[str]) -> None:
        assert build_parser().parse_args(argv).verbose is True


class TestPlan:
    def test_it_says_what_each_file_needs_and_adds_up_the_work(self, cli: Cli) -> None:
        cli.clip("s1.mp4")
        cli.clip("s2.mov", fine_clip(path=cli.plates / "s2.mov"))
        (cli.plates / "notes.txt").write_text("x", encoding="utf-8")

        found = cli.folder("plan")

        assert found.status == 0
        assert found.err == ""
        planned = cli.folder("plan", "--json").json
        estimate = describe_size(planned["items"][0]["estimated_bytes"])
        needed = describe_size(planned["disk"]["needed_bytes"])
        assert found.out.splitlines() == [
            f"file 's1': prepare -> 's1.mov' (audio_rewrite, video_copy; about {estimate})",
            "file 's2': unchanged",
            "skipped 'notes.txt': not a media file by its extension '.txt'",
            f"plan: 1 prepare, 1 unchanged, 0 refused, 1 skipped; {needed} to write, "
            f"{describe_size(ROOM)} free in {str(cli.out)!r}",
        ]

    def test_it_writes_nothing(self, cli: Cli) -> None:
        cli.clip("s1.mp4")

        cli.folder("plan")

        assert not cli.out.exists()
        assert cli.converter.calls == []

    def test_a_refused_file_is_said_with_its_reason_and_fails_the_call(self, cli: Cli) -> None:
        facts = provider_clip(path=cli.plates / "s1.webm")
        assert facts.video is not None
        cli.clip("s1.webm", replace(facts, video=replace(facts.video, codec="vp9")))

        found = cli.folder("plan")

        assert found.status == 1
        assert "file 's1': refused: the picture is 'vp9'" in found.out

    def test_a_failing_check_is_the_reason_and_not_also_a_warning(self, cli: Cli) -> None:
        facts = provider_clip(path=cli.plates / "s1.mp4")
        assert facts.video is not None
        cli.clip("s1.mp4", replace(facts, video=replace(facts.video, frames=0)))

        found = cli.folder("plan")

        assert found.status == 1
        assert "file 's1': refused: the clip cannot play: 0 frames" in found.out
        assert "warn no_frames" not in found.out

    def test_a_name_in_use_fails_the_call_and_is_said_as_something_in_the_way(
        self, cli: Cli
    ) -> None:
        cli.clip("s1.mp4")
        cli.out.mkdir()
        (cli.out / "s1.mov").write_bytes(b"theirs")

        found = cli.folder("plan")

        assert found.status == 1
        assert "cannot start: " in found.out
        assert "already exists; dvr-prepare never overwrites a file" in found.out

    def test_too_little_room_fails_the_call(self, cli: Cli) -> None:
        cli.clip("s1.mp4")
        cli.free = 1000

        found = cli.folder("plan")

        assert found.status == 1
        assert "cannot start: not enough room in " in found.out

    def test_room_that_cannot_be_measured_is_called_unknown(self, cli: Cli) -> None:
        cli.free = None

        found = cli.folder("plan")

        assert found.status == 0
        assert f"0 B to write, unknown free in {str(cli.out)!r}" in found.out

    def test_a_reserve_of_zero_allows_a_plan_that_just_fits(self, cli: Cli) -> None:
        cli.clip("s1.mp4")
        needed = cli.run("plan", "--folder", str(cli.plates), "--out", str(cli.out), "--json").json[
            "disk"
        ]["needed_bytes"]
        cli.free = needed

        found = cli.folder("plan", "--min-free-gib", "0")

        assert found.status == 0

    def test_a_warning_that_no_action_fixes_is_shown_under_the_file(self, cli: Cli) -> None:
        two_sounds = replace(provider_clip(path=cli.plates / "s1.mp4"), audio_streams=2)
        cli.clip("s1.mp4", two_sounds)

        found = cli.folder("plan")

        assert "  warn audio_streams_dropped: " in found.out
        assert "warn aac_audio" not in found.out

    def test_nothing_selected_is_fine_and_says_so(self, cli: Cli) -> None:
        found = cli.folder("plan")

        assert found.status == 0
        assert "nothing to prepare: no media files were selected" in found.out

    def test_files_that_need_nothing_are_fine_and_say_so(self, cli: Cli) -> None:
        cli.clip("s1.mov", fine_clip(path=cli.plates / "s1.mov"))

        found = cli.folder("plan")

        assert found.status == 0
        assert "nothing to prepare: every file is fine as it is" in found.out

    def test_json_is_one_object_on_stdout_and_nothing_else(self, cli: Cli) -> None:
        cli.clip("s1.mp4")

        found = cli.folder("plan", "--json")

        assert found.err == ""
        assert found.out.startswith('{\n  "')
        assert found.out.endswith("}\n")
        assert (found.json["tool"], found.json["mode"], found.json["ok"]) == (
            "dvr-prepare",
            "plan",
            True,
        )
        assert [each["key"] for each in found.json["items"]] == ["s1"]

    def test_files_are_taken_by_name_in_the_order_given(self, cli: Cli) -> None:
        second, first = cli.clip("b.mp4"), cli.clip("a.mp4")

        found = cli.run("plan", "--files", str(second), str(first), "--out", str(cli.out), "--json")

        assert [each["key"] for each in found.json["items"]] == ["b", "a"]

    def test_a_relative_target_folder_is_made_absolute(
        self, cli: Cli, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cli.clip("s1.mp4")
        monkeypatch.chdir(cli.root)

        found = cli.run("plan", "--folder", str(cli.plates), "--out", "out", "--json")

        assert found.json["out"] == str(cli.out)

    def test_the_silence_choice_reaches_the_rules(self, cli: Cli) -> None:
        cli.clip("s1.mp4", fine_clip(path=cli.plates / "s1.mp4", audio=None, audio_streams=0))

        added = cli.folder("plan", "--json")
        left = cli.folder("plan", "--silence", "leave", "--json")

        assert [added.json["items"][0]["outcome"], left.json["items"][0]["outcome"]] == [
            "prepare",
            "unchanged",
        ]


class TestManifest:
    def write(self, cli: Cli, *shots: dict[str, Any]) -> Path:
        path = cli.root / "assembly.json"
        path.write_text(json.dumps(manifest(shots=list(shots))), encoding="utf-8")
        return path

    def test_the_shots_of_a_manifest_are_planned_by_their_ids(self, cli: Cli) -> None:
        clip = cli.clip("s1.mp4")
        first = shot("s1", 1, status="ok", file="plates/s1.mp4", sha256="a" * 64)
        title = shot("t1", 2, status="ok", origin="title")

        found = cli.run(
            "plan",
            "--manifest",
            str(self.write(cli, first, title)),
            "--out",
            str(cli.out),
            "--json",
        )

        assert clip.is_file()
        assert [(each["kind"], each["key"]) for each in found.json["items"]] == [("shot", "s1")]
        assert found.json["skipped"] == [
            {
                "key": "t1",
                "reason": "shot: a title card needs a title cue on the shot, and it has none",
            }
        ]
        assert found.json["manifest"]["path"] == str(cli.root / "assembly.json")

    def test_shots_on_one_file_are_said_to_share_it(self, cli: Cli) -> None:
        cli.clip("s1.mp4")
        first = shot("s1", 1, status="ok", file="plates/s1.mp4", sha256="a" * 64)
        second = shot("s2", 2, status="ok", file="plates/s1.mp4", sha256="a" * 64)

        found = cli.run(
            "plan", "--manifest", str(self.write(cli, first, second)), "--out", str(cli.out)
        )

        assert "shot 's2': prepare, uses the file of 's1'" in found.out

    def test_a_manifest_that_fails_its_checks_stops_the_plan(self, cli: Cli) -> None:
        bad = shot("s1", 1, status="ok", file="plates/s1.mp4", sha256="not a hash")

        found = cli.run("plan", "--manifest", str(self.write(cli, bad)), "--out", str(cli.out))

        assert found.status == 1
        assert "cannot start: the manifest fails a check: " in found.out
        assert cli.prober.calls == []


class TestOutOfTheFilm:
    """`--out` left out: the manifest names the film, and the copies go into its resolve/ folder."""

    @pytest.fixture
    def film(self, cli: Cli) -> Path:
        return cli.root / "MyFilm"

    def write(self, cli: Cli, film: Path, named: object = "..") -> Path:
        """A manifest in the drama/ folder of the film for the one clip of the plates folder."""
        (film / "drama").mkdir(parents=True)
        clip = cli.clip("s1.mp4")
        part = film / "resolve" / "prepared" / "s1.mov.part"
        cli.prober.facts[part] = replace(made_copy(), path=part)
        entry = shot("s1", 1, status="ok", file=str(clip), sha256="a" * 64)
        document = manifest(shots=[entry])
        if named is not None:
            document["film_folder"] = named
        path = film / "drama" / "assembly.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def test_the_plan_names_a_new_folder_in_the_resolve_folder_and_writes_nothing(
        self, cli: Cli, film: Path
    ) -> None:
        found = cli.run("plan", "--manifest", str(self.write(cli, film)), "--json")

        assert found.status == 0
        assert found.json["out"] == str(film / "resolve" / "prepared")
        assert f"the copies go to {film / 'resolve' / 'prepared'}" in found.err
        assert not (film / "resolve").exists()

    def test_a_folder_that_is_there_is_not_reused(self, cli: Cli, film: Path) -> None:
        path = self.write(cli, film)
        (film / "resolve" / "prepared").mkdir(parents=True)

        found = cli.run("plan", "--manifest", str(path), "--json")

        assert found.json["out"] == str(film / "resolve" / "prepared_v2")

    def test_apply_writes_the_copies_and_the_report_there(self, cli: Cli, film: Path) -> None:
        found = cli.run("apply", "--manifest", str(self.write(cli, film)))

        assert found.status == 0
        assert sorted(each.name for each in (film / "resolve" / "prepared").iterdir()) == [
            "prepare_report.json",
            "s1.mov",
        ]

    def test_an_out_that_is_given_wins_and_the_film_stays_untouched(
        self, cli: Cli, film: Path
    ) -> None:
        found = cli.run("plan", "--manifest", str(self.write(cli, film)), "--out", str(cli.out))

        assert found.status == 0
        assert found.err == ""
        assert not (film / "resolve").exists()

    def test_a_manifest_that_names_no_film_folder_needs_an_out(self, cli: Cli, film: Path) -> None:
        found = cli.run("plan", "--manifest", str(self.write(cli, film, None)))

        assert found.status == 2
        assert "names no film_folder" in found.err
        assert found.out == ""

    def test_a_film_folder_that_is_not_there_is_refused(self, cli: Cli, film: Path) -> None:
        found = cli.run("plan", "--manifest", str(self.write(cli, film, "Gone")))

        assert found.status == 2
        assert "does not exist or is not a folder" in found.err

    @pytest.mark.parametrize("source", ["--folder", "--files"])
    def test_files_and_folders_name_no_film_so_they_need_an_out(
        self, cli: Cli, source: str
    ) -> None:
        clip = cli.clip("s1.mp4")

        found = cli.run("plan", source, str(cli.plates if source == "--folder" else clip))

        assert found.status == 2
        assert "--out is needed with --files or --folder" in found.err

    def test_a_manifest_that_is_not_there_ends_the_call_with_status_two(self, cli: Cli) -> None:
        found = cli.run("plan", "--manifest", str(cli.root / "gone.json"))

        assert found.status == 2
        assert "not found" in found.err


class TestApply:
    def test_it_makes_the_files_and_tells_what_became_of_each(self, cli: Cli) -> None:
        cli.clip("s1.mp4")
        cli.clip("s2.mov", fine_clip(path=cli.plates / "s2.mov"))
        (cli.plates / "notes.txt").write_text("x", encoding="utf-8")

        found = cli.folder("apply")

        assert found.status == 0
        assert found.err == ""
        assert found.out.splitlines() == [
            f"file 's1': prepared -> {str(cli.out / 's1.mov')!r}",
            "file 's2': unchanged",
            "skipped 'notes.txt': not a media file by its extension '.txt'",
            f"report: {str(cli.out / 'prepare_report.json')!r}",
            "1 prepared, 1 unchanged, 0 refused, 0 failed, 1 skipped",
        ]
        assert sorted(each.name for each in cli.out.iterdir()) == ["prepare_report.json", "s1.mov"]

    def test_a_file_that_fails_fails_the_call_but_not_the_others(self, cli: Cli) -> None:
        cli.clip("s1.mp4")
        cli.clip("s2.mp4")
        cli.converter.errors["s1"] = FfmpegError("ffmpeg failed on 's1.mp4' (exit code 1)")

        found = cli.folder("apply")

        assert found.status == 1
        assert "file 's1': failed: ffmpeg failed on 's1.mp4' (exit code 1)" in found.out
        assert "file 's2': prepared -> " in found.out
        assert (cli.out / "prepare_report.json").is_file()

    def test_json_is_the_report_as_one_object(self, cli: Cli) -> None:
        cli.clip("s1.mp4")

        found = cli.folder("apply", "--json")

        assert found.err == ""
        assert found.out.startswith('{\n  "')
        assert found.out.endswith("}\n")
        assert (found.json["tool"], found.json["mode"], found.json["ok"]) == (
            "dvr-prepare",
            "apply",
            True,
        )
        assert found.json["created_at"] == "2023-11-14T22:13:20Z"
        assert json.loads((cli.out / "prepare_report.json").read_text()) == found.json

    def test_nothing_selected_writes_a_report_and_says_so(self, cli: Cli) -> None:
        found = cli.folder("apply")

        assert found.status == 0
        assert "nothing to prepare: no media files were selected" in found.out
        assert (cli.out / "prepare_report.json").is_file()

    def test_files_that_need_nothing_write_a_report_and_say_so(self, cli: Cli) -> None:
        cli.clip("s1.mov", fine_clip(path=cli.plates / "s1.mov"))

        found = cli.folder("apply")

        assert found.status == 0
        assert "nothing to prepare: every file is fine as it is" in found.out
        assert cli.converter.calls == []

    def test_a_run_that_cannot_start_shows_the_plan_and_says_why_on_stderr(self, cli: Cli) -> None:
        cli.clip("s1.mp4")
        cli.out.mkdir()
        (cli.out / "s1.mov").write_bytes(b"theirs")

        found = cli.folder("apply")

        assert found.status == 1
        assert found.err.startswith("dvr-prepare: not started:\n  ")
        assert "already exists" in found.err
        assert "cannot start: " in found.out
        assert cli.converter.calls == []
        assert (cli.out / "s1.mov").read_bytes() == b"theirs"

    def test_a_run_that_cannot_start_still_prints_json_on_stdout(self, cli: Cli) -> None:
        cli.clip("s1.mp4")
        cli.free = 0

        found = cli.folder("apply", "--json")

        assert found.status == 1
        assert found.json["mode"] == "plan"
        assert "not enough room" in found.err

    def test_a_missing_ffmpeg_is_a_call_that_could_not_run(self, cli: Cli) -> None:
        cli.clip("s1.mp4")
        cli.converter.errors["s1"] = FfmpegUnavailableError(
            "ffmpeg could not be started for 's1.mp4' (No such file); install FFmpeg"
        )

        found = cli.folder("apply")

        assert found.status == 2
        assert found.err.startswith("dvr-prepare: ffmpeg could not be started")
        assert found.out == ""
        assert not (cli.out / "prepare_report.json").exists()

    def test_a_missing_ffprobe_is_a_call_that_could_not_run(self, cli: Cli) -> None:
        path = cli.clip("s1.mp4")
        cli.prober.facts[path] = FfprobeUnavailableError("ffprobe could not be started")

        found = cli.folder("plan")

        assert found.status == 2
        assert found.err == "dvr-prepare: ffprobe could not be started\n"

    def test_a_failure_is_logged_when_asked_for(
        self, cli: Cli, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="dvrkit.prepare_cli")
        cli.clip("s1.mp4")

        cli.folder("apply")

        assert "applying 1 item(s) into " in caplog.text


class TestSavedPlan:
    def save(self, cli: Cli) -> Path:
        path = cli.root / "plan.json"
        path.write_text(cli.folder("plan", "--json").out, encoding="utf-8")
        return path

    def test_a_run_whose_plan_still_holds_goes_ahead(self, cli: Cli) -> None:
        cli.clip("s1.mp4")
        saved = self.save(cli)

        found = cli.folder("apply", "--plan", str(saved))

        assert found.status == 0
        assert (cli.out / "s1.mov").is_file()

    def test_a_source_that_changed_since_the_plan_stops_the_run_naming_it(self, cli: Cli) -> None:
        path = cli.clip("s1.mp4")
        saved = self.save(cli)
        cli.hasher.changed[path] = "e" * 64

        found = cli.folder("apply", "--plan", str(saved))

        assert found.status == 1
        assert (
            f"the saved plan {str(saved)!r} differs from this run: "
            "file 's1': the file changed since the plan: its SHA-256 differs"
        ) in found.err
        assert cli.converter.calls == []
        assert not cli.out.exists()

    def test_a_file_that_came_since_the_plan_stops_the_run(self, cli: Cli) -> None:
        cli.clip("s1.mp4")
        saved = self.save(cli)
        cli.clip("s2.mp4")

        found = cli.folder("apply", "--plan", str(saved))

        assert found.status == 1
        assert "file 's2' is in this run but not in the saved plan" in found.err

    def test_a_file_that_is_no_plan_is_a_call_that_could_not_run(self, cli: Cli) -> None:
        cli.clip("s1.mp4")
        notes = cli.root / "notes.json"
        notes.write_text("{}", encoding="utf-8")

        found = cli.folder("apply", "--plan", str(notes))

        assert found.status == 2
        assert "was not made by 'dvr-prepare plan --json'" in found.err

    def test_a_plan_that_is_not_there_is_a_call_that_could_not_run(self, cli: Cli) -> None:
        cli.clip("s1.mp4")

        found = cli.folder("apply", "--plan", str(cli.root / "missing.json"))

        assert found.status == 2
        assert "does not exist" in found.err


class TestTroubleFromTheMachine:
    @pytest.mark.parametrize(
        "error", [ValueError("a room cannot be negative"), OSError(errno.EIO, "Input/output error")]
    )
    def test_an_error_met_on_the_way_ends_the_call_as_one_that_could_not_run(
        self, cli: Cli, error: Exception
    ) -> None:
        def broken(_: Path) -> int:
            raise error

        cli.tools = replace(cli.tools, free=broken)

        found = cli.folder("plan")

        assert (found.status, found.out, found.err) == (2, "", f"dvr-prepare: {error}\n")


class TestInputsThatAreNotThere:
    def test_a_folder_that_is_not_there_is_a_call_that_could_not_run(self, cli: Cli) -> None:
        found = cli.run("plan", "--folder", str(cli.root / "nowhere"), "--out", str(cli.out))

        assert found.status == 2
        assert "does not exist or is not a folder" in found.err

    def test_a_manifest_that_is_not_there_is_a_call_that_could_not_run(self, cli: Cli) -> None:
        found = cli.run("plan", "--manifest", str(cli.root / "no.json"), "--out", str(cli.out))

        assert found.status == 2
        assert found.err.startswith("dvr-prepare: the manifest ")


class TestOutputStreams:
    def test_a_character_the_stream_cannot_encode_is_escaped_not_fatal(self) -> None:
        raw = io.BytesIO()
        stream = io.TextIOWrapper(raw, encoding="ascii")

        _escape_unencodable(stream)
        stream.write("кадр é\n")
        stream.flush()

        assert raw.getvalue() == b"\\u043a\\u0430\\u0434\\u0440 \\xe9\n"

    def test_a_stream_that_is_no_text_wrapper_is_left_alone(self) -> None:
        _escape_unencodable(io.StringIO())


class TestMain:
    @pytest.fixture
    def logging_calls(self, cli: Cli, monkeypatch: pytest.MonkeyPatch) -> list[bool]:
        """Fake tools and a recorded logging set-up, so that main touches nothing outside."""
        calls: list[bool] = []
        monkeypatch.setattr(prepare_cli, "configure_logging", calls.append)
        monkeypatch.setattr(prepare_cli, "real_tools", lambda: cli.tools)
        return calls

    @pytest.mark.parametrize(("flags", "verbose"), [(["-v"], True), ([], False)])
    def test_logging_is_set_up_by_the_verbose_flag(
        self, cli: Cli, logging_calls: list[bool], flags: list[str], verbose: bool
    ) -> None:
        main([*flags, "plan", "--folder", str(cli.plates), "--out", str(cli.out)])

        assert logging_calls == [verbose]

    def test_a_stream_that_cannot_encode_the_result_does_not_end_the_call(
        self, cli: Cli, logging_calls: list[bool], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cli.clip("\u00e9.mp4")
        raw = io.BytesIO()
        stdout = io.TextIOWrapper(raw, encoding="ascii")
        monkeypatch.setattr(sys, "stdout", stdout)

        status = main(["plan", "--folder", str(cli.plates), "--out", str(cli.out)])
        stdout.flush()

        assert status == 1
        assert b"file '\\xe9': refused" in raw.getvalue()

    def test_the_real_tools_read_the_wall_clock_and_the_disk(self, tmp_path: Path) -> None:
        tools = real_tools()

        assert abs(tools.clock() - time.time()) < 5
        assert isinstance(tools.free(tmp_path), int)


@requires_ffmpeg
class TestMainWithTheRealPrograms:
    def sources(self, tmp_path: Path) -> Path:
        folder = tmp_path / "src"
        folder.mkdir()
        real_provider_clip(folder, "s1.mp4")
        pcm_clip(folder, "s2.mov")
        return folder

    def test_plan_then_apply_through_main(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        folder, out = self.sources(tmp_path), tmp_path / "out"
        arguments = ["--folder", str(folder), "--out", str(out)]

        assert main(["plan", *arguments, "--json"]) == 0
        planned = json.loads(capsys.readouterr().out)
        assert main(["apply", *arguments, "--json"]) == 0
        applied = json.loads(capsys.readouterr().out)

        assert [each["outcome"] for each in planned["items"]] == ["prepare", "unchanged"]
        assert [each["status"] for each in applied["items"]] == ["prepared", "unchanged"]
        assert sorted(each.name for each in out.iterdir()) == ["prepare_report.json", "s1.mov"]

    def test_a_second_run_into_the_same_folder_is_not_started(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        folder, out = self.sources(tmp_path), tmp_path / "out"
        arguments = ["--folder", str(folder), "--out", str(out)]
        assert main(["apply", *arguments]) == 0
        capsys.readouterr()

        assert main(["apply", *arguments]) == 1

        assert "dvr-prepare: not started:" in capsys.readouterr().err
