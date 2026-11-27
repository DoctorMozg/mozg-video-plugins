"""The `package seal` command: what it records in `tail.provenance`, and what it leaves alone."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from document_edits import edited
from dramakit.cli import EXIT_FAILED, EXIT_OK, EXIT_USAGE
from dramakit.errors import DataFileError
from dramakit.toolchain import Toolchain
from seal_docs import (
    CUE_FILES,
    KITCHEN_FILES,
    Run,
    WriteWhole,
    provenance_of,
    put_files,
    script_of,
    sha256_of,
    stored,
)
from seal_docs import harbour_file as harbour_file  # the fixture
from seal_docs import kitchen_file as kitchen_file  # the fixture
from seal_docs import run_seal as run_seal  # the fixture
from seal_docs import write_whole as write_whole  # the fixture
from stage_docs import MakeDocument, without

HARBOUR_PROFILES = {
    "structure_template": "one-act@1",
    "generator_profile": "seedance-2.5@1",
    "voice_profile": "eleven_v3@1",
    "image_profile": "nano-banana-pro@1",
    "music_profile": "eleven_music_v2.5@1",
}
PROVENANCE_MEMBERS = ["doctrine_hash", "profile_revs", "tool_versions", "input_hashes"]


class TestWhatIsRecorded:
    def test_the_provenance_holds_the_four_members_of_the_contract_and_no_other(
        self, run_seal: Run, harbour_file: Path
    ) -> None:
        status, _, err = run_seal(str(harbour_file))

        assert (status, err) == (EXIT_OK, "")
        assert list(provenance_of(harbour_file)) == PROVENANCE_MEMBERS

    def test_the_script_is_listed_under_script_with_the_hash_of_its_bytes(
        self, run_seal: Run, harbour_file: Path
    ) -> None:
        run_seal(str(harbour_file))

        assert provenance_of(harbour_file)["input_hashes"] == {
            "script": sha256_of(script_of(harbour_file))
        }

    def test_the_profiles_are_those_the_brief_names(
        self, run_seal: Run, harbour_file: Path
    ) -> None:
        run_seal(str(harbour_file))

        assert provenance_of(harbour_file)["profile_revs"] == HARBOUR_PROFILES

    def test_a_profile_the_brief_does_not_name_is_not_recorded(
        self, run_seal: Run, kitchen_file: Path
    ) -> None:
        run_seal(str(kitchen_file))

        assert provenance_of(kitchen_file)["profile_revs"] == {
            "structure_template": "recap@1",
            "voice_profile": "eleven_v3@1",
        }

    def test_the_tools_and_the_doctrine_are_those_the_toolchain_gives(
        self, run_seal: Run, harbour_file: Path
    ) -> None:
        toolchain = Toolchain({"dramakit": "2.0.1", "ffprobe": "7.1"}, "f" * 64)

        run_seal(str(harbour_file), toolchain=toolchain)

        recorded = provenance_of(harbour_file)
        assert recorded["tool_versions"] == {"dramakit": "2.0.1", "ffprobe": "7.1"}
        assert recorded["doctrine_hash"] == "f" * 64

    def test_an_old_provenance_is_made_again_as_a_whole(
        self, run_seal: Run, harbour_file: Path
    ) -> None:
        assert set(provenance_of(harbour_file)["input_hashes"]) == {
            "brief",
            "beats",
            "script",
            "shots",
        }

        run_seal(str(harbour_file))

        assert set(provenance_of(harbour_file)["input_hashes"]) == {"script"}

    def test_a_script_changed_since_the_last_seal_gets_its_new_hash(
        self, run_seal: Run, harbour_file: Path
    ) -> None:
        run_seal(str(harbour_file))
        before = provenance_of(harbour_file)["input_hashes"]["script"]

        with script_of(harbour_file).open("a", encoding="utf-8") as script:
            script.write("\nOne more line.\n")
        run_seal(str(harbour_file))

        assert provenance_of(harbour_file)["input_hashes"]["script"] == sha256_of(
            script_of(harbour_file)
        )
        assert provenance_of(harbour_file)["input_hashes"]["script"] != before

    def test_the_answer_tells_what_was_recorded(self, run_seal: Run, harbour_file: Path) -> None:
        status, out, _ = run_seal(str(harbour_file))

        assert (status, out) == (
            EXIT_OK,
            "harbour-morning: sealed tail.provenance "
            "(1 input hash, 5 profile revisions, doctrine dddddddddddd...)\n",
        )

    def test_the_answer_in_json_is_the_provenance_and_how_it_came_about(
        self, run_seal: Run, harbour_file: Path
    ) -> None:
        status, out, _ = run_seal(str(harbour_file), "--json")

        assert status == EXIT_OK
        assert json.loads(out) == {
            "package_id": "harbour-morning",
            "outcome": "sealed",
            "provenance": provenance_of(harbour_file),
            "problems": [],
            "layout_kept": True,
        }

    def test_a_package_id_with_a_control_character_is_shown_on_one_line(
        self, run_seal: Run, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        package = write_whole(make_document({"package_id": "x\x1by"}))

        _, out, _ = run_seal(str(package))

        assert out.splitlines()[0].startswith("x?y: sealed tail.provenance (")


class TestNothingElseChanges:
    def test_the_file_differs_only_inside_the_provenance(
        self, run_seal: Run, harbour_file: Path
    ) -> None:
        before = harbour_file.read_text(encoding="utf-8")

        run_seal(str(harbour_file))

        after = harbour_file.read_text(encoding="utf-8")
        marker = '"provenance": {'
        assert after.split(marker)[0] == before.split(marker)[0]
        assert after.endswith("\n  }\n}\n")
        assert before.endswith("\n  }\n}\n")

    def test_every_other_member_is_as_it_was_and_the_findings_are_kept(
        self, run_seal: Run, harbour_file: Path
    ) -> None:
        before = stored(harbour_file)

        run_seal(str(harbour_file))

        after = stored(harbour_file)
        assert edited(after, {"tail.provenance": None}) == edited(before, {"tail.provenance": None})
        assert after["tail"]["findings"] == before["tail"]["findings"] != []

    def test_a_second_seal_writes_nothing(self, run_seal: Run, harbour_file: Path) -> None:
        run_seal(str(harbour_file))
        written = harbour_file.read_bytes(), harbour_file.stat().st_mtime_ns

        status, out, _ = run_seal(str(harbour_file))

        assert status == EXIT_OK
        assert out == (
            "harbour-morning: the provenance already holds this seal "
            "(1 input hash, 5 profile revisions, doctrine dddddddddddd...)\n"
        )
        assert (harbour_file.read_bytes(), harbour_file.stat().st_mtime_ns) == written

    def test_a_tail_without_provenance_gets_it_behind_the_findings(
        self, run_seal: Run, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        package = write_whole(without(make_document(), "tail.provenance"))

        run_seal(str(package))

        assert list(stored(package)["tail"]) == ["findings", "provenance"]

    def test_a_package_without_a_tail_gets_one_with_no_findings(
        self, run_seal: Run, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        package = write_whole(without(make_document(), "tail"))

        run_seal(str(package))

        assert list(stored(package))[-1] == "tail"
        assert stored(package)["tail"]["findings"] == []
        assert list(provenance_of(package)) == PROVENANCE_MEMBERS

    @pytest.mark.parametrize(("indent", "pad"), [(4, "    "), ("\t", "\t")])
    def test_a_package_in_another_indent_stays_in_it(
        self,
        run_seal: Run,
        make_document: MakeDocument,
        write_whole: WriteWhole,
        indent: int | str,
        pad: str,
    ) -> None:
        document = make_document()
        package = write_whole(document, text=json.dumps(document, indent=indent) + "\n")

        status, out, _ = run_seal(str(package))

        assert status == EXIT_OK
        assert "note:" not in out
        assert package.read_text(encoding="utf-8").startswith(f'{{\n{pad}"contract_version"')

    def test_the_mode_of_the_package_file_is_kept(self, run_seal: Run, harbour_file: Path) -> None:
        harbour_file.chmod(0o640)

        run_seal(str(harbour_file))

        assert os.stat(harbour_file).st_mode & 0o777 == 0o640


class TestTheFilesAPackageNames:
    def test_every_file_is_hashed_under_its_name_as_the_package_writes_it(
        self, run_seal: Run, kitchen_file: Path
    ) -> None:
        run_seal(str(kitchen_file))

        hashes = provenance_of(kitchen_file)["input_hashes"]
        assert list(hashes) == [
            "script",
            "after-photo.jpg",
            "A001_C003.mov",
            "A001_C003.srt",
            "A001_C007.mov",
        ]
        assert hashes["script"] == sha256_of(script_of(kitchen_file))
        assert {name: hashes[name] for name in KITCHEN_FILES} == {
            name: sha256_of(kitchen_file.parent / name) for name in KITCHEN_FILES
        }

    def test_the_song_and_the_script_the_user_supplied_are_hashed_too(
        self, run_seal: Run, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        document = make_document(
            {
                "brief.song": {"file": "song.mp3", "length_s": 16},
                "brief.source_script": {"file": "own.fountain", "sha256": "a" * 64},
            }
        )
        package = write_whole(document)
        written = put_files(package.parent, "song.mp3", "own.fountain")

        run_seal(str(package))

        hashes = provenance_of(package)["input_hashes"]
        assert list(hashes) == ["script", "own.fountain", "song.mp3"]
        assert hashes["song.mp3"] == written["song.mp3"]
        assert hashes["own.fountain"] == written["own.fountain"]

    def test_the_files_of_the_cues_are_hashed_after_those_of_the_footage(
        self, run_seal: Run, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        package = write_whole(make_document(CUE_FILES, base="kitchen"), base="kitchen")
        written = put_files(package.parent, *KITCHEN_FILES, *CUE_FILES.values())

        run_seal(str(package))

        hashes = provenance_of(package)["input_hashes"]
        assert list(hashes)[-2:] == ["sfx/crash.wav", "bed.wav"]
        assert {name: hashes[name] for name in CUE_FILES.values()} == {
            name: written[name] for name in CUE_FILES.values()
        }

    def test_a_cue_that_plays_the_song_lists_its_file_once(
        self, run_seal: Run, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        edits = {"brief.song": {"file": "bed.wav", "length_s": 15}, "audio_cues[1].file": "bed.wav"}
        package = write_whole(make_document(edits, base="kitchen"), base="kitchen")
        put_files(package.parent, *KITCHEN_FILES, "bed.wav")

        run_seal(str(package))

        assert list(provenance_of(package)["input_hashes"]).count("bed.wav") == 1

    def test_a_name_with_a_folder_in_it_is_a_key_as_it_is_written(
        self, run_seal: Run, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        document = make_document(base="kitchen", edits={"assets[0].file": "plates/after.jpg"})
        package = write_whole(document, base="kitchen")
        put_files(package.parent, *KITCHEN_FILES[:-1], "plates/after.jpg")

        run_seal(str(package))

        assert "plates/after.jpg" in provenance_of(package)["input_hashes"]

    def test_a_file_outside_the_folder_is_hashed_where_it_lies_under_the_name_given(
        self, run_seal: Run, make_document: MakeDocument, write_whole: WriteWhole, tmp_path: Path
    ) -> None:
        elsewhere = tmp_path / "footage-drive"
        elsewhere.mkdir()
        lying = put_files(elsewhere, "A001_C007.mov")["A001_C007.mov"]
        named = str(elsewhere / "A001_C007.mov")
        document = make_document(base="kitchen", edits={"footage[1].file": named})
        package = write_whole(document, base="kitchen")
        put_files(package.parent, "after-photo.jpg", "A001_C003.mov", "A001_C003.srt")

        run_seal(str(package))

        assert provenance_of(package)["input_hashes"][named] == lying

    def test_a_link_to_a_file_is_hashed_as_the_file(
        self, run_seal: Run, kitchen_file: Path, tmp_path: Path
    ) -> None:
        real = tmp_path / "real.jpg"
        real.write_bytes(b"the real photo")
        (kitchen_file.parent / "after-photo.jpg").unlink()
        (kitchen_file.parent / "after-photo.jpg").symlink_to(real)

        run_seal(str(kitchen_file))

        assert provenance_of(kitchen_file)["input_hashes"]["after-photo.jpg"] == sha256_of(real)

    def test_a_file_named_twice_is_listed_once(
        self, run_seal: Run, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        document = make_document(base="kitchen", edits={"assets[0].file": "A001_C007.mov"})
        package = write_whole(document, base="kitchen")
        put_files(package.parent, "A001_C003.mov", "A001_C003.srt", "A001_C007.mov")

        run_seal(str(package))

        assert list(provenance_of(package)["input_hashes"]) == [
            "script",
            "A001_C007.mov",
            "A001_C003.mov",
            "A001_C003.srt",
        ]


class TestFilesThatCannotBeHashed:
    def test_a_package_that_names_files_not_on_disk_is_not_sealed_and_each_is_listed(
        self, run_seal: Run, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        package = write_whole(make_document(base="kitchen"), base="kitchen")
        before = package.read_bytes()

        status, out, err = run_seal(str(package))

        folder = package.parent
        assert (status, err) == (EXIT_FAILED, "")
        assert out.splitlines() == [
            "kitchen-recap: cannot seal, 4 files cannot be hashed:",
            f"  assets[0].file: after-photo.jpg was not found at '{folder / 'after-photo.jpg'}'",
            f"  footage[0].file: A001_C003.mov was not found at '{folder / 'A001_C003.mov'}'",
            "  footage[0].transcript_ref: A001_C003.srt was not found at "
            f"'{folder / 'A001_C003.srt'}'",
            f"  footage[1].file: A001_C007.mov was not found at '{folder / 'A001_C007.mov'}'",
            "nothing is written",
        ]
        assert package.read_bytes() == before

    def test_a_cue_file_that_is_not_on_disk_stops_the_seal_and_is_listed_where_the_cue_names_it(
        self, run_seal: Run, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        package = write_whole(make_document(CUE_FILES, base="kitchen"), base="kitchen")
        put_files(package.parent, *KITCHEN_FILES, "bed.wav")
        before = package.read_bytes()

        status, out, err = run_seal(str(package))

        assert (status, err) == (EXIT_FAILED, "")
        assert out.splitlines() == [
            "kitchen-recap: cannot seal, 1 file cannot be hashed:",
            "  audio_cues[0].file: sfx/crash.wav was not found at "
            f"'{package.parent / 'sfx/crash.wav'}'",
            "nothing is written",
        ]
        assert package.read_bytes() == before

    def test_a_file_name_with_a_control_character_is_listed_on_one_line(
        self, run_seal: Run, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        package = write_whole(make_document({"assets[0].file": "plate\x1b[2J.png"}))

        _, out, _ = run_seal(str(package))

        assert "\x1b" not in out
        assert "  assets[0].file: plate?[2J.png was not found at " in out

    def test_a_script_that_is_not_on_disk_is_listed_like_any_other_file(
        self, run_seal: Run, harbour_file: Path
    ) -> None:
        script_of(harbour_file).unlink()

        status, out, _ = run_seal(str(harbour_file))

        assert status == EXIT_FAILED
        assert "  script.file: script was not found at" in out

    def test_a_folder_where_a_file_should_be_is_named(
        self, run_seal: Run, kitchen_file: Path
    ) -> None:
        (kitchen_file.parent / "A001_C007.mov").unlink()
        (kitchen_file.parent / "A001_C007.mov").mkdir()

        status, out, _ = run_seal(str(kitchen_file))

        assert status == EXIT_FAILED
        assert "footage[1].file: A001_C007.mov is not a regular file at" in out

    @pytest.mark.skipif(os.geteuid() == 0, reason="root can read what a mode forbids")
    def test_a_file_that_cannot_be_read_is_named_with_the_reason(
        self, run_seal: Run, kitchen_file: Path
    ) -> None:
        (kitchen_file.parent / "A001_C007.mov").chmod(0o000)

        status, out, _ = run_seal(str(kitchen_file))

        assert status == EXIT_FAILED
        assert "footage[1].file: A001_C007.mov cannot be read at" in out
        assert "Permission denied" in out

    def test_the_answer_in_json_lists_the_problems(
        self, run_seal: Run, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        package = write_whole(make_document(base="kitchen"), base="kitchen")

        status, out, _ = run_seal(str(package), "--json")

        report = json.loads(out)
        assert (status, report["outcome"], len(report["problems"])) == (EXIT_FAILED, "refused", 4)


class TestRefusals:
    @pytest.mark.parametrize(
        ("missing", "message"),
        [
            ("shots", "shots is missing: the stage shots (skill drama-shots) writes it"),
            ("scenes", "scenes is missing: the stage shots (skill drama-shots) writes it"),
            ("narration", "narration is missing: the stage audio (skill drama-audio) writes it"),
            ("script.sha256", "script.sha256 is missing: the stage script (skill drama-script)"),
            ("script.beats", "script.beats is missing: the stage story (skill drama-story)"),
            ("brief", "brief is missing: the stage brief (skill drama-brief) writes it"),
        ],
    )
    def test_a_package_that_an_earlier_stage_has_not_finished_is_sent_back_to_it(
        self,
        run_seal: Run,
        make_document: MakeDocument,
        write_whole: WriteWhole,
        missing: str,
        message: str,
    ) -> None:
        package = write_whole(without(make_document(), missing))
        before = package.read_bytes()

        status, out, err = run_seal(str(package))

        assert (status, out) == (EXIT_USAGE, "")
        assert message in err
        assert package.read_bytes() == before

    @pytest.mark.parametrize("name", ["/etc/hostname", "../outside.fountain"])
    def test_a_script_outside_the_folder_of_the_package_is_refused(
        self, run_seal: Run, make_document: MakeDocument, write_whole: WriteWhole, name: str
    ) -> None:
        package = write_whole(make_document({"script.file": name}))

        status, _, err = run_seal(str(package))

        assert status == EXIT_USAGE
        assert "not a path below the folder of the package file" in err

    @pytest.mark.parametrize("text", ["", "{", "[]"])
    def test_a_package_file_that_is_no_package_is_refused_with_its_name(
        self, run_seal: Run, tmp_path: Path, text: str
    ) -> None:
        path = tmp_path / "package.json"
        path.write_text(text, encoding="utf-8")

        status, out, err = run_seal(str(path))

        assert (status, out) == (EXIT_USAGE, "")
        assert str(path) in err

    def test_a_toolchain_that_cannot_be_made_is_a_refusal_and_nothing_is_written(
        self, run_seal: Run, harbour_file: Path
    ) -> None:
        def broken() -> Toolchain:
            raise DataFileError("no file of the data folder matches rules.json")

        before = harbour_file.read_bytes()

        status, out, err = run_seal(str(harbour_file), toolchain=broken)

        assert (status, out) == (EXIT_USAGE, "")
        assert err == "dramakit: no file of the data folder matches rules.json\n"
        assert harbour_file.read_bytes() == before
