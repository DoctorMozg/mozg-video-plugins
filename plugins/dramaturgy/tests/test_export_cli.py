"""The `package export` command: what it writes, what it refuses and what it says."""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from canon_docs import harbour_bible
from dramakit.app import build_command_line, main
from dramakit.cli import EXIT_FAILED, EXIT_OK, EXIT_USAGE
from dramakit.export_cli import EXIT_EXISTS
from dramakit.export_refs import Folders
from dramakit.series_write import bible_text
from export_docs import (
    NOW,
    SUPPLIED_PLATE,
    Json,
    MakeSubject,
    manifest_of,
    plan_of,
)
from stage_docs import STAGE_NAMES, WriteCut
from stage_docs import write_cut as write_cut  # the fixture

WritePackage = Callable[..., Path]
CLOCK = datetime(2026, 10, 25, 9, 30, tzinfo=UTC)
PLAN = "--generation-plan"
MANIFEST = "--assembly-manifest"
NOTHING_TO_GENERATE: Json = {"narration": []}
OLD_TEXT = "never replaced"
SONG_BYTES = b"RIFF the song"
SONG_FILE = "audio/song.wav"
WITH_SONG: Json = {"brief.song": {"file": SONG_FILE, "length_s": 14.5}}
STEM_BYTES = b"RIFF the voice alone"
STEM_FILE = "audio/vocals.wav"
STEM_SHA = hashlib.sha256(STEM_BYTES).hexdigest()
CRASH_BYTES = b"RIFF the crash"
CRASH_FILE = "sfx/crash.wav"
WITH_CRASH: Json = {"audio_cues[0].file": CRASH_FILE}


@dataclass(frozen=True)
class Run:
    status: int
    out: str
    err: str
    destination: Path

    @property
    def document(self) -> Json:
        found: Json = json.loads(self.destination.read_text(encoding="utf-8"))
        return found

    @property
    def summary(self) -> Json:
        found: Json = json.loads(self.out)
        return found

    @property
    def lines(self) -> list[str]:
        return self.out.splitlines()


Export = Callable[..., Run]


@pytest.fixture
def exports_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "exports"
    folder.mkdir()
    return folder


@pytest.fixture
def export(write_package: WritePackage, exports_dir: Path) -> Export:
    """Runs the command on the example package with edits, writing into the exports folder."""

    def run(
        edits: Mapping[str, object] | None = None,
        *,
        base: str = "harbour",
        flag: str = PLAN,
        name: str = "out.json",
        package: Path | None = None,
        destination: Path | None = None,
        clock: datetime = CLOCK,
        extra: tuple[str, ...] = (),
    ) -> Run:
        package_file = package or write_package(edits, base=base)
        target = destination or exports_dir / name
        out, err = io.StringIO(), io.StringIO()
        argv = ["package", "export", str(package_file), flag, str(target), *extra]
        status = build_command_line(now=lambda: clock).run(argv, out, err)
        return Run(status, out.getvalue(), err.getvalue(), target)

    return run


class TestWritingThePlan:
    def test_it_writes_the_plan_the_package_makes(
        self, export: Export, make_subject: MakeSubject, tmp_path: Path, exports_dir: Path
    ) -> None:
        run = export()
        assert (run.status, run.err) == (EXIT_OK, "")
        assert (
            run.document == plan_of(make_subject, folders=Folders(tmp_path, exports_dir)).document
        )

    def test_the_film_folder_is_named_from_the_folder_the_plan_is_written_in(
        self, export: Export
    ) -> None:
        # The package says its film is its own folder, and the plan lies one folder below it.
        assert export().document["film_folder"] == ".."

    def test_the_file_is_indented_json_that_ends_with_a_line_break(self, export: Export) -> None:
        text = export().destination.read_text(encoding="utf-8")
        assert text.endswith("}\n")
        assert text.startswith('{\n  "contract_version"')

    def test_words_of_other_alphabets_are_written_as_they_are(self, export: Export) -> None:
        edits = {"narration[0].tts_text": "[calm] Гавань просыпается раньше города."}
        text = export(edits).destination.read_text(encoding="utf-8")
        assert "Гавань просыпается" in text
        assert "\\u04" not in text

    def test_the_package_is_not_changed(self, export: Export, write_package: WritePackage) -> None:
        package = write_package()
        before = package.read_bytes()
        export(package=package)
        assert package.read_bytes() == before

    def test_nothing_but_the_file_is_left_in_the_folder(
        self, export: Export, exports_dir: Path
    ) -> None:
        export()
        assert sorted(each.name for each in exports_dir.iterdir()) == ["out.json"]

    def test_a_file_of_the_user_is_named_from_the_folder_of_the_plan(self, export: Export) -> None:
        # The package lies in the folder above the exports folder.
        found = export(SUPPLIED_PLATE).destination.read_text(encoding="utf-8")
        assert '"@file:../plates/harbour.jpg"' in found

    def test_it_says_what_it_wrote(self, export: Export) -> None:
        run = export()
        assert run.lines == [
            f"wrote {run.destination}: the generation plan of harbour-morning, "
            "8 requests (4 video, 2 image, 1 speech, 1 music)",
            "note brief.style_family: not written; the medium is taken as live_action from the "
            "style line: write style_family in the brief to settle it",
        ]

    def test_it_says_what_it_left_out(self, export: Export) -> None:
        run = export(base="kitchen")
        assert run.status == EXIT_OK
        assert run.lines[1:] == [
            "left out audio_cues[0]: the sound comes from the library, so no request is made",
            "left out audio_cues[1]: the sound comes from the user, so no request is made",
        ]


class TestWhatIsCarriedOver:
    """A plan exported again into the next folder repeats requests whose takes are kept."""

    @pytest.fixture
    def first(self, export: Export, exports_dir: Path) -> Run:
        (exports_dir / "r1").mkdir()
        return export(destination=exports_dir / "r1" / "plan.json")

    def second(self, export: Export, exports_dir: Path, *edits: Json) -> Run:
        (exports_dir / "r2").mkdir()
        merged: Json = {}
        for part in edits:
            merged.update(part)
        return export(merged or None, destination=exports_dir / "r2" / "plan.json")

    def test_a_plan_equal_to_the_one_before_carries_over_every_request(
        self, first: Run, export: Export, exports_dir: Path
    ) -> None:
        run = self.second(export, exports_dir)

        ids = [each["id"] for each in first.document["requests"]]
        assert run.lines[-1].startswith(f"carried over from {first.destination}: {', '.join(ids)}")

    def test_a_request_that_changed_is_not_carried_over(
        self, first: Run, export: Export, exports_dir: Path
    ) -> None:
        run = self.second(export, exports_dir, {"shots[0].action": "The fisherman waves."})

        changed = {
            each["id"]
            for each in run.document["requests"]
            if each not in first.document["requests"]
        }
        carried = run.lines[-1].split(": ", 1)[1].split(";")[0].split(", ")
        assert changed
        assert not changed & set(carried)
        assert carried

    def test_the_summary_in_json_lists_them(
        self, first: Run, export: Export, exports_dir: Path
    ) -> None:
        (exports_dir / "r2").mkdir()
        run = export(destination=exports_dir / "r2" / "plan.json", extra=("--json",))

        found = run.summary["carried_over"]
        assert found["from"] == str(first.destination)
        assert found["requests"] == [each["id"] for each in first.document["requests"]]

    def test_the_first_export_has_nothing_to_carry(self, export: Export, exports_dir: Path) -> None:
        (exports_dir / "r1").mkdir()
        run = export(destination=exports_dir / "r1" / "plan.json")

        assert len(run.lines) == 2

    def test_r2_comes_before_r10(self, export: Export, exports_dir: Path) -> None:
        for name in ("r2", "r10"):
            (exports_dir / name).mkdir()
            export(destination=exports_dir / name / "plan.json")
        (exports_dir / "r11").mkdir()

        run = export(destination=exports_dir / "r11" / "plan.json")

        assert f"carried over from {exports_dir / 'r10' / 'plan.json'}:" in run.lines[-1]


class TestWritingTheManifest:
    def test_it_writes_the_manifest_the_package_makes_with_the_time_of_the_clock(
        self, export: Export, make_subject: MakeSubject
    ) -> None:
        run = export(flag=MANIFEST)
        assert (run.status, run.err) == (EXIT_OK, "")
        # The exports folder lies below the package, so the film folder "." reads ".." from there.
        assert run.document == {**manifest_of(make_subject).document, "film_folder": ".."}
        assert run.document["created_at"] == NOW

    def test_it_names_the_film_folder_from_the_folder_it_is_written_to(
        self, export: Export
    ) -> None:
        run = export({"brief.film_folder": ".."}, flag=MANIFEST)
        assert (run.status, run.document["film_folder"]) == (EXIT_OK, "../..")

    def test_a_package_without_a_film_folder_makes_a_manifest_without_one(
        self, export: Export
    ) -> None:
        run = export({"brief.film_folder": None}, flag=MANIFEST)
        assert (run.status, "film_folder" in run.document) == (EXIT_OK, False)

    def test_it_says_what_it_wrote(self, export: Export) -> None:
        run = export(flag=MANIFEST, base="kitchen")
        assert run.lines == [
            f"wrote {run.destination}: the assembly manifest of kitchen-recap, "
            "4 shots, 3 stems, 2 cues"
        ]

    @pytest.mark.parametrize(
        "clock",
        [CLOCK, CLOCK.astimezone(timezone(timedelta(hours=3))), CLOCK.replace(microsecond=999999)],
        ids=["utc", "three hours east", "a fraction of a second"],
    )
    def test_the_time_is_written_in_utc_to_the_second(
        self, export: Export, clock: datetime
    ) -> None:
        assert export(flag=MANIFEST, clock=clock).document["created_at"] == NOW

    def test_a_clock_that_gives_no_time_zone_is_refused(self, export: Export) -> None:
        run = export(flag=MANIFEST, clock=CLOCK.replace(tzinfo=None))
        assert run.status == EXIT_USAGE
        assert "no time zone" in run.err
        assert not run.destination.exists()

    def test_the_real_clock_writes_the_time_of_now(
        self, write_package: WritePackage, exports_dir: Path
    ) -> None:
        destination = exports_dir / "now.json"
        before = datetime.now(UTC).replace(microsecond=0)
        status = main(
            ["package", "export", str(write_package()), MANIFEST, str(destination)],
            io.StringIO(),
            io.StringIO(),
        )
        written = json.loads(destination.read_text(encoding="utf-8"))["created_at"]
        assert status == EXIT_OK
        assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", written)
        assert before <= datetime.fromisoformat(written) <= datetime.now(UTC)

    def test_it_points_back_to_the_plan_of_a_package_that_generates(self, export: Export) -> None:
        assert export(flag=MANIFEST).document["sources"] == {
            "package_id": "harbour-morning",
            "plan_id": "harbour-morning-plan",
        }

    def test_it_points_to_no_plan_of_a_package_that_generates_nothing(self, export: Export) -> None:
        run = export(NOTHING_TO_GENERATE, base="kitchen", flag=MANIFEST)
        assert run.status == EXIT_OK
        assert run.document["sources"] == {"package_id": "kitchen-recap"}


class TestAFileThatIsInTheWay:
    @pytest.mark.parametrize("flag", [PLAN, MANIFEST])
    def test_a_file_that_exists_is_never_replaced(
        self, export: Export, exports_dir: Path, flag: str
    ) -> None:
        taken = exports_dir / "out.json"
        taken.write_text(OLD_TEXT, encoding="utf-8")
        run = export(flag=flag)
        assert run.status == EXIT_EXISTS
        assert run.out == ""
        assert run.err == (
            f"dramakit package export: {taken} exists, and an export never replaces a file\n"
        )
        assert taken.read_text(encoding="utf-8") == OLD_TEXT

    def test_a_file_that_exists_is_told_before_the_package_is_read(
        self, export: Export, exports_dir: Path
    ) -> None:
        (exports_dir / "out.json").write_text(OLD_TEXT, encoding="utf-8")
        run = export(package=exports_dir / "no-such-package.json")
        assert run.status == EXIT_EXISTS

    def test_a_folder_of_that_name_is_in_the_way_too(
        self, export: Export, exports_dir: Path
    ) -> None:
        (exports_dir / "out.json").mkdir()
        assert export().status == EXIT_EXISTS

    def test_a_link_to_nowhere_is_in_the_way_too(self, export: Export, exports_dir: Path) -> None:
        os.symlink(exports_dir / "nowhere", exports_dir / "out.json")
        run = export()
        assert run.status == EXIT_EXISTS
        assert not (exports_dir / "nowhere").exists()

    def test_a_file_that_appears_while_the_command_runs_is_not_replaced_either(
        self,
        export: Export,
        exports_dir: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        taken = exports_dir / "out.json"
        taken.write_text(OLD_TEXT, encoding="utf-8")
        monkeypatch.setattr("dramakit.export_cli.Target.is_taken", property(lambda self: False))
        run = export()
        assert run.status == EXIT_USAGE
        assert "nothing was written" in run.err
        assert taken.read_text(encoding="utf-8") == OLD_TEXT
        assert sorted(each.name for each in exports_dir.iterdir()) == ["out.json"]


class TestACommandThatCannotRun:
    def test_a_folder_that_does_not_exist_is_told_with_its_name(
        self, export: Export, exports_dir: Path
    ) -> None:
        run = export(destination=exports_dir / "later" / "out.json")
        assert run.status == EXIT_USAGE
        missing = exports_dir / "later"
        assert (
            run.err == f"dramakit: the folder for the generation plan does not exist: {missing}\n"
        )
        assert not (exports_dir / "later").exists()

    def test_a_folder_that_is_a_file_is_no_folder(self, export: Export, exports_dir: Path) -> None:
        (exports_dir / "file").write_text("x", encoding="utf-8")
        run = export(flag=MANIFEST, destination=exports_dir / "file" / "out.json")
        assert run.status == EXIT_USAGE
        assert "the folder for the assembly manifest does not exist" in run.err

    def test_a_package_that_is_not_there_is_refused_and_nothing_is_written(
        self, export: Export, exports_dir: Path
    ) -> None:
        run = export(package=exports_dir / "no-such-package.json")
        assert run.status == EXIT_USAGE
        assert run.out == ""
        assert sorted(each.name for each in exports_dir.iterdir()) == []

    def test_a_package_that_is_no_json_is_refused(self, export: Export, tmp_path: Path) -> None:
        broken = tmp_path / "broken.json"
        broken.write_text("{ not json", encoding="utf-8")
        run = export(package=broken)
        assert run.status == EXIT_USAGE
        assert not run.destination.exists()

    def test_a_script_that_is_not_there_is_refused(
        self, export: Export, write_package: WritePackage, tmp_path: Path
    ) -> None:
        package = write_package()
        (tmp_path / "harbour-morning.fountain").unlink()
        run = export(package=package)
        assert run.status == EXIT_USAGE
        assert "cannot read the script of harbour-morning" in run.err
        assert not run.destination.exists()

    @pytest.mark.parametrize(
        "argv",
        [
            ["package", "export", "p.json"],
            ["package", "export", "p.json", PLAN, "a.json", MANIFEST, "b.json"],
            ["package", "export", PLAN, "a.json"],
            ["package", "export", "p.json", PLAN],
            ["package"],
        ],
        ids=["no document asked for", "both documents", "no package", "no file", "no action"],
    )
    def test_an_ill_formed_command_is_a_usage_error(
        self, argv: list[str], capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            build_command_line().run(argv, io.StringIO(), io.StringIO())
        assert stop.value.code == EXIT_USAGE
        assert capsys.readouterr().err


class TestAPackageThatCannotBeExported:
    def test_every_problem_is_listed_with_its_place_and_nothing_is_written(
        self, export: Export
    ) -> None:
        run = export({"shots[0].planned_s": 40, "brief.music_profile": None})
        assert run.status == EXIT_FAILED
        assert run.lines == [
            f"did not write {run.destination}: the generation plan of harbour-morning cannot be "
            "made (2 problems)",
            "brief.music_profile: the brief names no music profile, so the plan cannot compose "
            "1 music cue",
            "shots[0].planned_s: 40 s is outside the 4 to 30 s that seedance-2.5 makes in one clip",
        ]
        assert not run.destination.exists()
        assert run.err == ""

    def test_a_problem_of_the_manifest_is_listed_the_same_way(self, export: Export) -> None:
        run = export({"narration[0].shot_id": "s99"}, flag=MANIFEST)
        assert run.status == EXIT_FAILED
        assert run.lines[1:] == ["narration[0].shot_id: names s99, which is no shot"]
        assert not run.destination.exists()

    def test_a_fault_of_the_plan_does_not_stop_the_manifest(self, export: Export) -> None:
        run = export({"brief.music_profile": None}, flag=MANIFEST)
        assert run.status == EXIT_OK
        assert run.document["sources"]["plan_id"] == "harbour-morning-plan"

    def test_a_package_that_generates_nothing_has_no_plan_to_write(self, export: Export) -> None:
        run = export(NOTHING_TO_GENERATE, base="kitchen")
        assert run.status == EXIT_FAILED
        assert run.lines[0].endswith("cannot be made (1 problem)")
        assert run.lines[1] == (
            "$: the package asks for nothing to generate, and a generation plan holds one "
            "request at least"
        )
        assert not run.destination.exists()


class TestAPackageStillBeingWritten:
    @pytest.mark.parametrize("flag", [PLAN, MANIFEST])
    @pytest.mark.parametrize("stage", [name for name in STAGE_NAMES if name != "package"])
    def test_a_package_cut_down_to_a_stage_is_refused_and_nothing_is_written(
        self, export: Export, write_cut: WriteCut, stage: str, flag: str
    ) -> None:
        run = export(package=write_cut(stage), flag=flag)

        assert (run.status, run.out) == (EXIT_USAGE, "")
        assert re.search(r"(script\.format|tail\.provenance) is missing", run.err)
        assert not run.destination.exists()


class TestTheSummaryAsJson:
    def test_a_written_plan_is_summed_up_by_kind(self, export: Export) -> None:
        run = export(extra=("--json",))
        assert run.summary == {
            "out": str(run.destination),
            "kind": "generation-plan",
            "package_id": "harbour-morning",
            "written": True,
            "counts": {
                "requests": 8,
                "video": 4,
                "image": 2,
                "speech": 1,
                "music": 1,
                "sound": 0,
            },
            "left_out": [],
            "problems": [],
            "notes": [
                {
                    "path": "brief.style_family",
                    "text": "not written; the medium is taken as live_action from the style line: "
                    "write style_family in the brief to settle it",
                }
            ],
        }

    def test_a_written_manifest_is_summed_up_by_section(self, export: Export) -> None:
        run = export(flag=MANIFEST, base="kitchen", extra=("--json",))
        assert run.summary["counts"] == {"shots": 4, "stems": 3, "cues": 2}
        assert run.summary["kind"] == "assembly-manifest"
        assert run.summary["written"] is True

    def test_what_was_left_out_is_told_with_the_reason(self, export: Export) -> None:
        run = export(base="kitchen", extra=("--json",))
        assert run.summary["left_out"] == [
            {
                "path": "audio_cues[0]",
                "reason": "the sound comes from the library, so no request is made",
            },
            {
                "path": "audio_cues[1]",
                "reason": "the sound comes from the user, so no request is made",
            },
        ]

    def test_the_problems_are_told_with_the_place_and_nothing_is_written(
        self, export: Export
    ) -> None:
        run = export({"brief.music_profile": None}, extra=("--json",))
        assert run.status == EXIT_FAILED
        assert run.summary["written"] is False
        assert run.summary["problems"] == [
            {
                "path": "brief.music_profile",
                "message": "the brief names no music profile, so the plan cannot compose "
                "1 music cue",
            }
        ]
        assert not run.destination.exists()

    def test_a_refusal_is_not_json(self, export: Export, exports_dir: Path) -> None:
        (exports_dir / "out.json").write_text(OLD_TEXT, encoding="utf-8")
        run = export(extra=("--json",))
        assert (run.status, run.out) == (EXIT_EXISTS, "")


def stem_of(run: Run, stem_id: str) -> Json:
    stems: list[Json] = run.document["stems"]
    return next(each for each in stems if each["stem_id"] == stem_id)


@pytest.fixture
def song_file(tmp_path: Path) -> Path:
    """The song named by `WITH_SONG`, in the folder of the package."""
    path = tmp_path / SONG_FILE
    path.parent.mkdir()
    path.write_bytes(SONG_BYTES)
    return path


class TestAPackageWithASong:
    def test_the_manifest_carries_the_song_with_the_hash_of_the_file(
        self, export: Export, song_file: Path, tmp_path: Path
    ) -> None:
        run = export(WITH_SONG, flag=MANIFEST, destination=tmp_path / "manifest.json")
        assert run.status == EXIT_OK
        assert stem_of(run, "song") == {
            "stem_id": "song",
            "kind": "music",
            "status": "ok",
            "file": SONG_FILE,
            "sha256": hashlib.sha256(SONG_BYTES).hexdigest(),
            "duration_s": 14.5,
        }

    def test_a_song_beyond_the_folder_of_the_manifest_is_named_with_its_whole_path(
        self, export: Export, song_file: Path
    ) -> None:
        run = export(WITH_SONG, flag=MANIFEST)
        assert stem_of(run, "song")["file"] == str(song_file.resolve())

    def test_a_song_that_is_not_there_refuses_the_manifest_and_names_the_file(
        self, export: Export, tmp_path: Path
    ) -> None:
        run = export(WITH_SONG, flag=MANIFEST)
        assert run.status == EXIT_FAILED
        assert run.lines == [
            f"did not write {run.destination}: the assembly manifest of harbour-morning cannot "
            "be made (1 problem)",
            f"brief.song.file: {SONG_FILE} was not found at '{tmp_path.resolve() / SONG_FILE}'",
        ]
        assert not run.destination.exists()

    def test_the_plan_is_made_without_the_song(self, export: Export) -> None:
        run = export(WITH_SONG, flag=PLAN)
        assert run.status == EXIT_OK

    def test_the_summary_counts_the_song_among_the_stems(
        self, export: Export, song_file: Path
    ) -> None:
        run = export(WITH_SONG, flag=MANIFEST, extra=("--json",))
        assert run.summary["counts"] == {"shots": 4, "stems": 3, "cues": 1}


def with_stem(sha256: str) -> Json:
    stem = {"file": STEM_FILE, "sha256": sha256}
    return {"brief.song": {"file": SONG_FILE, "length_s": 14.5, "vocal_stem": stem}}


@pytest.fixture
def stem_file(song_file: Path) -> Path:
    """The vocal stem `with_stem` names, beside the song."""
    path = song_file.parent / Path(STEM_FILE).name
    path.write_bytes(STEM_BYTES)
    return path


class TestAPackageWithAVocalStem:
    def test_a_stem_that_matches_its_hash_goes_into_the_manifest(
        self, export: Export, stem_file: Path, tmp_path: Path
    ) -> None:
        run = export(with_stem(STEM_SHA), flag=MANIFEST, destination=tmp_path / "manifest.json")

        assert run.status == EXIT_OK
        assert run.document["project"]["vocal_stem"] == {"file": STEM_FILE, "sha256": STEM_SHA}

    @pytest.mark.parametrize("flag", [PLAN, MANIFEST])
    def test_a_stem_whose_bytes_changed_is_refused_and_nothing_is_written(
        self, export: Export, stem_file: Path, flag: str
    ) -> None:
        stale = "0" * 64

        run = export(with_stem(stale), flag=flag)

        assert (run.status, run.out) == (EXIT_USAGE, "")
        assert run.err == (
            f"dramakit: the vocal stem {stem_file.resolve()} has changed since "
            f"brief.song.vocal_stem.sha256 recorded it: its bytes hash to {STEM_SHA}, and the "
            f"brief records {stale}; record the file again, or bring back the one recorded\n"
        )
        assert not run.destination.exists()

    def test_a_stem_that_is_not_there_is_refused_and_nothing_is_written(
        self, export: Export, song_file: Path
    ) -> None:
        run = export(with_stem(STEM_SHA), flag=MANIFEST)

        assert run.status == EXIT_USAGE
        assert f"{STEM_FILE!r} was not found at '{song_file.parent.resolve() / 'vocals.wav'}'" in (
            run.err
        )
        assert not run.destination.exists()


class TestAPackageWithCueFiles:
    def test_the_file_of_a_cue_is_hashed_and_named_on_its_stem(
        self, export: Export, tmp_path: Path
    ) -> None:
        (tmp_path / "sfx").mkdir()
        (tmp_path / CRASH_FILE).write_bytes(CRASH_BYTES)
        run = export(WITH_CRASH, base="kitchen", flag=MANIFEST, destination=tmp_path / "out.json")
        assert run.status == EXIT_OK
        found = stem_of(run, "cue_crash")
        assert (found["status"], found["file"], found["sha256"]) == (
            "ok",
            CRASH_FILE,
            hashlib.sha256(CRASH_BYTES).hexdigest(),
        )

    def test_a_file_that_is_not_there_refuses_the_manifest_and_names_the_file(
        self, export: Export, tmp_path: Path
    ) -> None:
        run = export(WITH_CRASH, base="kitchen", flag=MANIFEST)
        assert run.status == EXIT_FAILED
        assert run.lines[1:] == [
            f"audio_cues[0].file: {CRASH_FILE} was not found at '{tmp_path.resolve() / CRASH_FILE}'"
        ]
        assert not run.destination.exists()

    def test_the_plan_does_not_need_the_file(self, export: Export) -> None:
        assert export(WITH_CRASH, base="kitchen", flag=PLAN).status == EXIT_OK


@pytest.fixture
def episode(write_package: WritePackage, tmp_path: Path) -> Callable[..., Path]:
    """The harbour example as the third episode of a series whose bible is the harbour's, from
    day `day`, with package `edits`; `judged` stamps a canon round on the files as written."""

    def write(day: int = 1, *, judged: bool = True, edits: Json | None = None) -> Path:
        bible = tmp_path / "the-series" / "series" / "bible.json"
        bible.parent.mkdir(parents=True, exist_ok=True)
        bible.write_text(bible_text(harbour_bible()), encoding="utf-8")
        bible_sha = hashlib.sha256(bible.read_bytes()).hexdigest()
        link = {
            "series_id": "last-ferry",
            "episode": 3,
            "bible": "the-series/series/bible.json",
            "story_time": {"start": {"day": day}, "end": {"day": day}},
            "bible_sha": bible_sha,
        }
        package = write_package({"brief.series": link, **(edits or {})})
        if judged:
            script = (package.parent / "harbour-morning.fountain").read_bytes()
            stamp = {
                "bible_sha": bible_sha,
                "script_sha256": hashlib.sha256(script).hexdigest(),
                "at": "2026-11-05T10:00:00Z",
            }
            document = json.loads(package.read_text(encoding="utf-8"))
            document["tail"]["canon"] = stamp
            package.write_text(json.dumps(document, indent=2), encoding="utf-8")
        return package

    return write


class TestTheCanonGate:
    def test_an_episode_the_canon_round_judged_as_it_is_is_exported(
        self, export: Export, episode: Callable[..., Path]
    ) -> None:
        ran = export(package=episode())

        assert ran.status == EXIT_OK
        assert ran.destination.exists()

    def test_an_episode_that_breaks_canon_and_was_never_judged_is_held_back(
        self, export: Export, episode: Callable[..., Path]
    ) -> None:
        ran = export(package=episode(3, judged=False))

        assert ran.status == EXIT_FAILED
        assert not ran.destination.exists()
        assert ran.lines[1].startswith(
            "characters[0]: CAN-001: 'The fisherman' is dead as of day 3"
        )
        assert ran.lines[2].startswith("tail.canon: no canon round has judged this episode; ")

    def test_the_gate_comes_before_the_problems_of_the_document(
        self, export: Export, episode: Callable[..., Path]
    ) -> None:
        ran = export(package=episode(judged=False, edits={"brief.music_profile": None}))

        assert [line.split(":")[0] for line in ran.lines[1:]] == [
            "tail.canon",
            "brief.music_profile",
        ]

    @pytest.mark.parametrize("flag", [MANIFEST, "--sketch-plan"])
    def test_every_document_of_an_episode_is_held_back(
        self, export: Export, episode: Callable[..., Path], flag: str
    ) -> None:
        ran = export(package=episode(judged=False), flag=flag)

        assert ran.status == EXIT_FAILED
        assert not ran.destination.exists()


VERSION_CUT: Json = {
    "brief.versions": [{"id": "v6", "runtime_s": 6}],
    "brief.aspects": ["16:9"],
    "versions": [{"id": "v6", "shots": [{"shot_id": "s01"}, {"shot_id": "s04", "out_s": 2}]}],
}


class TestAVersion:
    def test_it_writes_the_manifest_of_the_cut_at_the_aspect(self, export: Export) -> None:
        run = export(VERSION_CUT, flag=MANIFEST, extra=("--version", "v6", "--aspect", "16:9"))

        assert (run.status, run.err) == (EXIT_OK, "")
        assert run.document["manifest_id"] == "harbour-morning-v6-16x9-skeleton"
        assert [shot["shot_id"] for shot in run.document["shots"]] == ["s01", "s04"]

    def test_a_plan_of_a_version_is_refused(self, export: Export) -> None:
        run = export(VERSION_CUT, extra=("--version", "v6"))

        assert run.status == EXIT_USAGE
        assert "take --assembly-manifest" in run.err
        assert not run.destination.exists()

    def test_a_version_the_package_lacks_is_refused(self, export: Export) -> None:
        run = export(VERSION_CUT, flag=MANIFEST, extra=("--version", "v9"))

        assert run.status == EXIT_USAGE
        assert "no version v9" in run.err
