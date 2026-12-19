"""The clip inventory: `dvr-probe --json` output or a list of paths, read as package clips."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import replace
from typing import Any, cast

import pytest
from dramakit.errors import DramaError
from dramakit.footage_inventory import (
    MAX_ID,
    LeftOut,
    clip_record,
    free_id,
    inventory_dict,
    read_inventory,
)
from dramakit.package import Clip
from footage_docs import Media, probe_text, unprobed

MakeDocument = Callable[..., dict[str, Any]]
PackageErrors = Callable[[object], list[str]]

MARK = "\N{ZERO WIDTH NO-BREAK SPACE}"
CLIP = Media("/shoot/A001_C003.mov", duration_s=41.2)
STILL = Media("/shoot/title.png", kind="image", duration_s=None, audio=False)


def clips_of(*files: Media) -> tuple[Clip, ...]:
    return read_inventory(probe_text(*(each.entry() for each in files))).clips


def ids_of(*paths: str) -> list[str]:
    return [clip.id for clip in clips_of(*(Media(path) for path in paths))]


def fps_of(file: Media) -> float | None:
    return clips_of(file)[0].fps


class TestFromProbeOutput:
    def test_a_video_becomes_a_clip_of_the_package(self) -> None:
        inventory = read_inventory(probe_text(CLIP.entry()))

        assert (inventory.format, inventory.clips) == (
            "dvr-probe",
            (
                Clip(
                    id="A001_C003",
                    file="/shoot/A001_C003.mov",
                    duration_s=41.2,
                    fps=30.0,
                    has_audio=True,
                ),
            ),
        )

    def test_the_clips_come_in_the_order_of_the_files(self) -> None:
        clips = clips_of(Media("/shoot/b.mov"), Media("/shoot/a.mov"))

        assert [clip.file for clip in clips] == ["/shoot/b.mov", "/shoot/a.mov"]

    def test_a_file_without_sound_has_no_audio(self) -> None:
        assert clips_of(replace(CLIP, audio=False))[0].has_audio is False

    def test_the_duration_is_rounded_to_the_millisecond(self) -> None:
        assert clips_of(replace(CLIP, duration_s=41.20833333))[0].duration_s == 41.208

    def test_the_frame_rate_is_rounded_to_what_a_person_reads(self) -> None:
        assert fps_of(replace(CLIP, avg_fps=29.97002997)) == 29.97

    def test_the_average_frame_rate_wins_over_the_declared_one(self) -> None:
        assert fps_of(replace(CLIP, fps=30.0, avg_fps=29.5)) == 29.5

    @pytest.mark.parametrize("average", [None, 0.0])
    def test_the_declared_frame_rate_stands_in_when_there_is_no_average(
        self, average: float | None
    ) -> None:
        assert fps_of(replace(CLIP, fps=25.0, avg_fps=average)) == 25.0

    def test_without_a_frame_rate_the_clip_has_none(self) -> None:
        assert fps_of(replace(CLIP, fps=None, avg_fps=None)) is None

    def test_the_duration_of_the_container_wins(self) -> None:
        assert clips_of(replace(CLIP, duration_s=10.0, stream_s=12.0))[0].duration_s == 10.0

    def test_the_duration_of_the_picture_stream_stands_in(self) -> None:
        assert clips_of(replace(CLIP, duration_s=None, stream_s=8.5))[0].duration_s == 8.5

    def test_a_probe_that_found_fault_in_a_file_still_gives_its_clip(self) -> None:
        entry = CLIP.entry() | {"ok": False}

        assert len(read_inventory(probe_text(entry)).clips) == 1

    def test_a_path_listed_twice_is_one_clip(self) -> None:
        assert len(clips_of(CLIP, CLIP)) == 1

    def test_members_the_reader_does_not_know_are_left_alone(self) -> None:
        entry: dict[str, Any] = CLIP.entry() | {"future": 1}
        entry["facts"] = entry["facts"] | {"future": [1, 2]}

        assert len(read_inventory(probe_text(entry)).clips) == 1

    def test_the_files_a_manifest_run_skipped_are_not_files(self) -> None:
        text = json.dumps(
            {
                "tool": "dvr-probe",
                "files": [CLIP.entry()],
                "skipped": [{"shot_id": "s9", "reason": "the shot names no file"}],
            }
        )

        assert len(read_inventory(text).clips) == 1


class TestTheTagsStayBehind:
    def test_no_container_tag_reaches_the_records(self) -> None:
        tagged = replace(CLIP, tags={"location": "+55.7522+037.6156/", "title": "secret-title"})

        printed = json.dumps(inventory_dict(read_inventory(probe_text(tagged.entry())), "p.json"))

        assert ("55.7522" in printed, "secret-title" in printed) == (False, False)

    def test_the_clip_has_no_tags_of_its_own_either(self) -> None:
        assert clips_of(CLIP)[0].tags == ()


class TestFilesLeftOut:
    @pytest.mark.parametrize(
        ("kind", "reason"),
        [
            ("image", "a still picture"),
            ("audio", "sound only"),
            ("none", "no picture or sound"),
            ("hologram", "a file of kind 'hologram'"),
        ],
    )
    def test_a_file_that_is_not_a_video_is_not_footage(self, kind: str, reason: str) -> None:
        other = Media("/shoot/other.bin", kind=kind, duration_s=None, audio=False)

        inventory = read_inventory(probe_text(other.entry()))

        assert (inventory.clips, inventory.not_footage) == (
            (),
            (LeftOut("/shoot/other.bin", reason),),
        )

    def test_a_video_without_a_duration_is_not_probed(self) -> None:
        inventory = read_inventory(probe_text(replace(CLIP, duration_s=None).entry()))

        assert (inventory.clips, inventory.not_probed) == (
            (),
            (LeftOut(CLIP.path, "the probe found no duration"),),
        )

    def test_a_file_the_probe_could_not_read_says_what_the_probe_said(self) -> None:
        inventory = read_inventory(
            probe_text(unprobed("/shoot/gone.mov", "'gone.mov' does not exist"))
        )

        assert inventory.not_probed == (
            LeftOut("/shoot/gone.mov", "not probed: 'gone.mov' does not exist"),
        )

    def test_several_remarks_of_the_probe_are_all_given(self) -> None:
        inventory = read_inventory(probe_text(unprobed("/shoot/gone.mov", "first", "second")))

        assert inventory.not_probed[0].reason == "not probed: first; second"

    def test_a_long_remark_is_cut_short(self) -> None:
        inventory = read_inventory(probe_text(unprobed("/shoot/gone.mov", "x" * 300)))

        assert inventory.not_probed[0].reason == "not probed: " + "x" * 197 + "..."

    def test_a_file_the_probe_said_nothing_of_is_still_listed(self) -> None:
        inventory = read_inventory(probe_text(unprobed("/shoot/gone.mov")))

        assert inventory.not_probed == (
            LeftOut("/shoot/gone.mov", "the probe gave no facts for the file"),
        )

    def test_clips_and_the_files_left_out_are_kept_apart(self) -> None:
        text = probe_text(CLIP.entry(), STILL.entry(), unprobed("/shoot/gone.mov", "gone"))

        inventory = read_inventory(text)

        assert (
            [clip.file for clip in inventory.clips],
            [each.file for each in inventory.not_probed],
            [each.file for each in inventory.not_footage],
        ) == ([CLIP.path], ["/shoot/gone.mov"], [STILL.path])


class TestIds:
    def test_the_id_is_the_name_of_the_file_without_its_extension(self) -> None:
        assert ids_of("/shoot/A001_C003.mov") == ["A001_C003"]

    def test_only_the_last_extension_goes(self) -> None:
        assert ids_of("/shoot/clip.v2.mov") == ["clip.v2"]

    def test_a_character_an_id_cannot_hold_becomes_a_dash_and_the_edges_are_trimmed(self) -> None:
        assert ids_of("/shoot/my clip (1).mov") == ["my-clip-1"]

    def test_an_id_starts_with_a_letter_or_a_digit(self) -> None:
        assert ids_of("/shoot/_.hidden.mov") == ["hidden"]

    def test_a_name_with_nothing_an_id_can_hold_is_called_clip(self) -> None:
        assert ids_of("/shoot/Видео.mov", "/shoot/Фото.mov") == ["clip", "clip-2"]

    def test_files_with_one_name_are_numbered(self) -> None:
        assert ids_of("/a/C1.mov", "/b/C1.mov", "/c/C1.mov") == ["C1", "C1-2", "C1-3"]

    def test_a_number_is_never_given_twice(self) -> None:
        assert ids_of("/a/C1.mov", "/a/C1-2.mov", "/b/C1.mov") == ["C1", "C1-2", "C1-3"]

    def test_a_long_name_stays_inside_the_length_of_an_id_even_when_numbered(self) -> None:
        found = ids_of("/a/" + "n" * 200 + ".mov", "/b/" + "n" * 200 + ".mov")

        assert ([len(each) for each in found], len(set(found))) == ([MAX_ID, MAX_ID], 2)

    def test_the_ids_are_those_the_schema_allows(
        self, make_document: MakeDocument, package_errors: PackageErrors
    ) -> None:
        names = ["/a/C1.mov", "/b/C1.mov", "/c/Видео.mov", "/d/ x .mov", "/e/" + "n" * 300 + ".mov"]
        records = [clip_record(clip) for clip in clips_of(*(Media(name) for name in names))]

        assert package_errors(make_document({"footage": records}, base="kitchen")) == []


class TestFreeId:
    @pytest.mark.parametrize(
        ("base", "taken", "free"),
        [
            ("C1", set(), "C1"),
            ("C1", {"C2"}, "C1"),
            ("C1", {"C1"}, "C1-2"),
            ("C1", {"C1", "C1-2"}, "C1-3"),
            ("C1", {"C1", "C1-3"}, "C1-2"),
            ("C1-2", {"C1-2"}, "C1-2-2"),
            ("Видео", {"Видео"}, "Видео-2"),
        ],
    )
    def test_the_id_is_given_as_it_is_or_with_the_first_number_that_is_free(
        self, base: str, taken: set[str], free: str
    ) -> None:
        assert free_id(base, taken) == free

    def test_a_number_keeps_the_id_inside_its_length(self) -> None:
        found = free_id("n" * MAX_ID, {"n" * MAX_ID})

        assert (len(found), found.endswith("n-2")) == (MAX_ID, True)

    def test_the_longest_id_is_given_as_it_is_when_it_is_free(self) -> None:
        assert free_id("n" * MAX_ID, set()) == "n" * MAX_ID

    @pytest.mark.parametrize("base", ["", "n" * (MAX_ID + 1)], ids=["empty", "too long"])
    def test_a_name_that_is_no_id_is_refused(self, base: str) -> None:
        with pytest.raises(
            ValueError, match=rf"an id is 1 to {MAX_ID} characters, got {len(base)}"
        ):
            free_id(base, set())


class TestPlainList:
    def test_every_path_is_a_file_without_a_duration(self) -> None:
        inventory = read_inventory("/shoot/a.mov\n/shoot/b.mov\n")

        assert (inventory.format, inventory.clips) == ("plain list", ())
        assert [each.file for each in inventory.not_probed] == ["/shoot/a.mov", "/shoot/b.mov"]

    def test_the_reason_sends_the_file_to_the_probe(self) -> None:
        inventory = read_inventory("/shoot/a.mov")

        assert inventory.not_probed == (
            LeftOut(
                "/shoot/a.mov",
                "a plain list carries no duration; probe the file with `dvr-probe --json`",
            ),
        )

    def test_blank_lines_comments_and_spaces_do_not_count(self) -> None:
        text = "# the shoot\n\n  /shoot/a.mov  \r\n   # put aside\r\n\t\r\n/shoot/b.mov\r\n"

        assert [each.file for each in read_inventory(text).not_probed] == [
            "/shoot/a.mov",
            "/shoot/b.mov",
        ]

    def test_a_path_with_spaces_and_a_hash_is_kept_whole(self) -> None:
        inventory = read_inventory("/shoot/day 1/clip #2.mov")

        assert inventory.not_probed[0].file == "/shoot/day 1/clip #2.mov"

    def test_a_path_listed_twice_is_listed_once(self) -> None:
        assert len(read_inventory("a.mov\nb.mov\na.mov").not_probed) == 2

    @pytest.mark.parametrize("text", ["", "   \n\n", "# only a comment\n"])
    def test_a_list_that_holds_no_path_is_refused(self, text: str) -> None:
        with pytest.raises(DramaError, match="lists no files"):
            read_inventory(text)


class TestRefusals:
    @pytest.mark.parametrize(
        ("text", "why"),
        [
            ("{", "Expecting property name"),
            ("[]", "the document must be an object, got a list"),
            ("{}", "it has no `files` list"),
            ('{"files": 3}', "files must be a list, got a number"),
            ('{"files": [{}]}', "files[0].path is missing"),
            ('{"files": [3]}', "files[0] must be an object, got a number"),
            ('{"files": [{"path": "a.mov", "facts": {}}]}', "files[0].facts.kind is missing"),
            (
                '{"files": [{"path": "a.mov", "facts": {"kind": "video", "duration_s": "long"}}]}',
                "files[0].facts.duration_s must be a number, got text",
            ),
            ('{"files": [], "files": []}', "the key 'files' appears twice"),
        ],
    )
    def test_output_that_is_not_what_the_probe_prints_is_refused_with_the_place(
        self, text: str, why: str
    ) -> None:
        with pytest.raises(DramaError, match=re.escape(f"`dvr-probe --json`: {why}")):
            read_inventory(text)

    def test_output_that_lists_no_file_is_refused(self) -> None:
        with pytest.raises(DramaError, match="lists no files"):
            read_inventory('{"files": []}')


class TestInput:
    def test_a_byte_order_mark_does_not_hide_what_the_probe_printed(self) -> None:
        inventory = read_inventory(MARK + probe_text(CLIP.entry()))

        assert (inventory.format, len(inventory.clips)) == ("dvr-probe", 1)

    def test_a_byte_order_mark_does_not_become_part_of_the_first_path(self) -> None:
        inventory = read_inventory(MARK + "/shoot/a.mov\n/shoot/b.mov")

        assert [each.file for each in inventory.not_probed] == ["/shoot/a.mov", "/shoot/b.mov"]

    @pytest.mark.parametrize("value", [b"/shoot/a.mov", None, ["/shoot/a.mov"]])
    def test_what_is_not_text_is_refused(self, value: object) -> None:
        with pytest.raises(ValueError, match="text must be a str"):
            read_inventory(cast(str, value))


class TestAsDict:
    def test_the_report_gives_the_source_the_format_the_clips_and_the_files_left_out(self) -> None:
        inventory = read_inventory(
            probe_text(CLIP.entry(), STILL.entry(), unprobed("/shoot/gone.mov", "gone"))
        )

        assert inventory_dict(inventory, "probe.json") == {
            "source": "probe.json",
            "format": "dvr-probe",
            "footage": [
                {
                    "id": "A001_C003",
                    "file": "/shoot/A001_C003.mov",
                    "duration_s": 41.2,
                    "fps": 30.0,
                    "has_audio": True,
                }
            ],
            "not_probed": [{"file": "/shoot/gone.mov", "reason": "not probed: gone"}],
            "not_footage": [{"file": "/shoot/title.png", "reason": "a still picture"}],
        }

    @pytest.mark.parametrize("source", ["", "  "])
    def test_a_report_without_a_source_is_refused(self, source: str) -> None:
        with pytest.raises(ValueError, match="source must be a non-empty text"):
            inventory_dict(read_inventory("a.mov"), source)

    def test_a_plain_list_gives_no_footage_and_the_files_it_names(self) -> None:
        assert inventory_dict(read_inventory("a.mov"), "list.txt") == {
            "source": "list.txt",
            "format": "plain list",
            "footage": [],
            "not_probed": [
                {
                    "file": "a.mov",
                    "reason": "a plain list carries no duration; "
                    "probe the file with `dvr-probe --json`",
                }
            ],
            "not_footage": [],
        }

    def test_a_record_leaves_out_what_is_unset(self) -> None:
        assert clip_record(Clip(id="a", file="a.mov", duration_s=2.5)) == {
            "id": "a",
            "file": "a.mov",
            "duration_s": 2.5,
        }

    def test_a_record_keeps_a_false_flag_and_a_zero(self) -> None:
        clip = Clip(id="a", file="a.mov", duration_s=0.0, fps=0.0, has_audio=False)

        assert clip_record(clip) == {
            "id": "a",
            "file": "a.mov",
            "duration_s": 0.0,
            "fps": 0.0,
            "has_audio": False,
        }

    def test_the_records_fit_the_package_schema(
        self, make_document: MakeDocument, package_errors: PackageErrors
    ) -> None:
        files = [CLIP, replace(CLIP, path="/shoot/B.mov", audio=False, fps=None, avg_fps=None)]
        records = inventory_dict(read_inventory(probe_text(*(f.entry() for f in files))), "p")

        assert package_errors(make_document({"footage": records["footage"]}, base="kitchen")) == []
