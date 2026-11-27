"""Delivering for a platform: the command lines, the gate on the result and the report it makes."""

from __future__ import annotations

import json
import logging
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest
from deliver_docs import folder_names, summary
from deliver_platform_docs import PLATFORM, doc_from, row
from deliver_platform_world import MASTER_COLOUR_ROWS, PLATFORM_ROWS, TODAY, World, build_world
from dvrkit.deliver import ColourTags, DeliveryError, Timeouts
from dvrkit.deliver_platform_model import RETAG_NOTE, PlatformReport, colour_changes
from dvrkit.deliver_platform_run import SIZE_ESTIMATE_OVER_CAP, GateError, stale_warnings
from dvrkit.platform_specs import GATE_IDS
from dvrkit.sizes import GIB
from dvrkit.verify_model import DecodeResult, Level, ToolMissingError
from dvrkit.verify_run import PRESET_STALE
from platform_docs import VERIFIED_ON, load
from verify_docs import measures

VERIFIED = date.fromisoformat(VERIFIED_ON)
AGE_LIMIT = 90
# The platform's four rows and the master's one are all there is in scope for the warning.
ROWS_IN_SCOPE = len(PLATFORM_ROWS) + 1


@pytest.fixture
def world(tmp_path: Path) -> World:
    return build_world(tmp_path)


@pytest.fixture
def delivered(world: World) -> PlatformReport:
    return world.deliverer().deliver(world.request(world.master()))


def encode_line(world: World) -> str:
    (command,) = world.ffmpeg.commands("encode")
    return " ".join(command)


class TestEncodeOfThePlatform:
    @pytest.mark.parametrize(
        "words",
        [
            "-g 60 -keyint_min 60 -sc_threshold 0 -bf 2",
            "-x264-params open-gop=none",
            "-movflags +faststart+negative_cts_offsets -use_editlist 0 -write_tmcd 0",
            "-map_metadata -1 -map_chapters -1",
            ",aresample=192000,alimiter=",
            ",aresample=48000,atrim=start_sample=1024,asetpts=PTS-STARTPTS ",
        ],
    )
    def test_the_command_line_carries_the_recipe_of_the_rows(
        self, world: World, delivered: PlatformReport, words: str
    ) -> None:
        assert words in encode_line(world)

    def test_a_level_nobody_states_is_not_put_on_the_command_line(
        self, world: World, delivered: PlatformReport
    ) -> None:
        assert "-level:v" not in encode_line(world)

    def test_the_cover_time_asked_for_reaches_the_cover(self, world: World) -> None:
        world.deliverer().deliver(world.request(world.master(), cover_at=1.5))

        (cover,) = world.ffmpeg.commands("cover")
        assert cover[cover.index("-ss") + 1] == "1.500"

    def test_the_files_are_written_where_the_request_says(
        self, world: World, delivered: PlatformReport
    ) -> None:
        assert folder_names(world.folder) == ["master.mov", "out.mp4", "out_cover.png"]

    def test_the_time_limits_given_reach_every_program(self, world: World) -> None:
        world.timeouts = Timeouts(probe=11.0, loudness=22.0, encode=33.0, cover=44.0)

        world.deliverer().deliver(world.request(world.master()))

        assert {call.kind: call.timeout for call in world.ffmpeg.calls} == {
            "probe": 11.0,
            "measure": 22.0,
            "encode": 33.0,
            "cover": 44.0,
        }


class TestGateOnTheResult:
    def test_all_eight_checks_run_on_the_delivered_file_in_the_gates_order(
        self, world: World, delivered: PlatformReport
    ) -> None:
        assert [check.id for check in delivered.verdict.checks] == list(GATE_IDS)
        assert world.measured == [world.out]

    def test_the_verdict_names_the_file_the_platform_and_the_day_the_preset_was_verified(
        self, world: World, delivered: PlatformReport
    ) -> None:
        verdict = delivered.verdict

        assert (verdict.file, verdict.platform, verdict.verified_on) == (
            world.out,
            PLATFORM,
            VERIFIED,
        )
        assert verdict.claims == ()

    def test_a_clean_delivery_is_ok(self, delivered: PlatformReport) -> None:
        assert delivered.ok is True
        assert delivered.failed_checks == ()
        assert delivered.delivery.problems == []

    def test_a_failed_check_makes_the_delivery_not_ok_and_keeps_both_files(
        self, world: World
    ) -> None:
        world.file = measures(decode=DecodeResult(1, ("moov atom not found",), 1))

        report = world.deliverer().deliver(world.request(world.master()))

        assert (report.ok, report.failed_checks) == (False, ("decode",))
        assert folder_names(world.folder) == ["master.mov", "out.mp4", "out_cover.png"]

    def test_a_warning_of_a_check_is_neither_a_failure_nor_an_obstacle(
        self, tmp_path: Path
    ) -> None:
        world = build_world(tmp_path, [*PLATFORM_ROWS, row("loudness_target_lufs", -14, "LUFS")])

        report = world.deliverer().deliver(world.request(world.master()))

        (loudness,) = [check for check in report.verdict.checks if check.id == "loudness"]
        assert loudness.level is Level.WARN
        assert (report.failed_checks, report.ok) == ((), True)

    def test_a_problem_found_by_the_delivery_itself_makes_it_not_ok_too(self, world: World) -> None:
        world.ffmpeg.delivered_changes = {"fps": 25.0}

        report = world.deliverer().deliver(world.request(world.master()))

        assert report.ok is False
        assert report.failed_checks == ()
        assert report.delivery.problems == ["frame rate is 25.00, not 30"]

    def test_a_gate_that_cannot_run_says_the_file_was_written_and_how_to_check_it(
        self, world: World
    ) -> None:
        world.file = measures(facts=ToolMissingError("ffprobe not found on PATH"))

        with pytest.raises(GateError) as caught:
            world.deliverer().deliver(world.request(world.master()))

        assert str(caught.value) == (
            f"{world.out} was written, but its gate could not run: ffprobe not found on PATH; "
            f"run dvr-verify {world.out} --platform {PLATFORM}"
        )
        assert world.out.is_file()
        assert world.cover.is_file()

    def test_that_failure_is_still_a_delivery_error_for_callers_that_do_not_care(self) -> None:
        assert issubclass(GateError, DeliveryError)

    def test_a_refusal_before_the_encode_never_reaches_the_gate(self, world: World) -> None:
        world.out.write_bytes(b"x")

        with pytest.raises(DeliveryError):
            world.deliverer().deliver(world.request(world.master()))

        assert world.measured == []


class TestStaleRows:
    def test_rows_of_the_platform_and_the_master_older_than_the_limit_are_one_warning(
        self,
    ) -> None:
        today = VERIFIED + timedelta(days=AGE_LIMIT + 1)
        specs = load(doc_from(PLATFORM_ROWS))

        (warning,) = stale_warnings(specs, PLATFORM, today)

        assert (warning.level, warning.code, warning.measured, warning.wanted) == (
            Level.WARN,
            PRESET_STALE,
            AGE_LIMIT + 1,
            AGE_LIMIT,
        )
        assert warning.sources == ("S3", "S30")
        assert warning.message == (
            f"{ROWS_IN_SCOPE} row(s) of the {PLATFORM} preset and the master recipe were fetched "
            f"up to {AGE_LIMIT + 1} days ago, more than {AGE_LIMIT}: "
            "their thresholds may have changed"
        )

    def test_rows_exactly_at_the_limit_are_still_fresh(self) -> None:
        specs = load(doc_from(PLATFORM_ROWS))

        assert stale_warnings(specs, PLATFORM, VERIFIED + timedelta(days=AGE_LIMIT)) == ()

    def test_a_stale_row_of_another_platform_is_none_of_this_deliverys_business(self) -> None:
        doc = doc_from(PLATFORM_ROWS)
        doc["platforms"]["tiktok"][0]["fetched_on"] = "2026-05-01"
        specs = load(doc)

        assert stale_warnings(specs, PLATFORM, TODAY) == ()
        assert [row.scope for row in specs.stale_rows(TODAY)] == ["tiktok"]

    def test_the_age_is_that_of_the_oldest_row_in_scope(self) -> None:
        doc = doc_from(PLATFORM_ROWS)
        doc["platforms"][PLATFORM][0]["fetched_on"] = "2026-05-01"
        specs = load(doc)

        (warning,) = stale_warnings(specs, PLATFORM, TODAY)

        assert warning.measured == (TODAY - date(2026, 5, 1)).days
        assert warning.message.startswith(f"1 row(s) of the {PLATFORM} preset")

    def test_two_stale_rows_are_aged_by_the_older_one(self) -> None:
        doc = doc_from(PLATFORM_ROWS)
        doc["platforms"][PLATFORM][0]["fetched_on"] = "2026-05-01"
        doc["platforms"][PLATFORM][1]["fetched_on"] = "2026-06-01"

        (warning,) = stale_warnings(load(doc), PLATFORM, TODAY)

        assert warning.measured == (TODAY - date(2026, 5, 1)).days
        assert warning.message.startswith(f"2 row(s) of the {PLATFORM} preset")

    def test_the_pages_of_the_stale_rows_are_listed_once_each_in_order(self) -> None:
        pages = ("S9", "S3", "S10", "S3")
        rows = [
            {**row("keyframe_gap_s", 2, source=pages[0]), "fetched_on": "2026-05-01"},
            {**row("closed_gop", True, source=pages[1]), "fetched_on": "2026-05-01"},
            {**row("duration_s", {"min": 3}, "s", pages[2]), "fetched_on": "2026-05-01"},
            {**row("file_size_max", 300, "MB", pages[3]), "fetched_on": "2026-05-01"},
        ]

        (warning,) = stale_warnings(load(doc_from(rows)), PLATFORM, TODAY)

        assert warning.sources == ("S10", "S3", "S9")

    def test_the_warnings_of_the_plan_come_before_those_of_the_gate(self, tmp_path: Path) -> None:
        world = build_world(tmp_path, [*PLATFORM_ROWS[:3], row("file_size_max", 5, "MB")])
        world.today = VERIFIED + timedelta(days=AGE_LIMIT + 1)

        report = world.deliverer().deliver(world.request(world.master()))

        codes = [SIZE_ESTIMATE_OVER_CAP, PRESET_STALE]
        assert [warning.code for warning in report.warnings] == codes
        assert [warning["code"] for warning in json.loads(report.as_json())["warnings"]] == codes

    def test_a_stale_preset_warns_but_does_not_fail_the_delivery(self, world: World) -> None:
        world.today = VERIFIED + timedelta(days=AGE_LIMIT + 1)

        report = world.deliverer().deliver(world.request(world.master()))

        assert report.ok is True
        assert [warning.code for warning in report.verdict.warnings] == [PRESET_STALE]
        assert report.warnings == report.verdict.warnings

    def test_a_fresh_preset_has_no_warning(self, delivered: PlatformReport) -> None:
        assert delivered.warnings == ()


class TestReportAsJson:
    def test_the_json_is_the_dictionary_and_nothing_else(self, delivered: PlatformReport) -> None:
        assert json.loads(delivered.as_json()) == delivered.as_dict()

    def test_it_ends_with_a_newline_so_a_shell_prints_it_whole(
        self, delivered: PlatformReport
    ) -> None:
        assert delivered.as_json().endswith("}\n")

    def test_it_holds_the_plan_the_finish_the_delivered_facts_and_the_eight_checks(
        self, world: World, delivered: PlatformReport
    ) -> None:
        document = json.loads(delivered.as_json())

        assert list(document) == [
            "platform",
            "preset_verified_on",
            "ok",
            "master_file",
            "file",
            "cover",
            "plan",
            "master",
            "finish",
            "delivered",
            "problems",
            "checks",
            "warnings",
        ]
        assert [check["id"] for check in document["checks"]] == list(GATE_IDS)
        assert (document["platform"], document["preset_verified_on"], document["ok"]) == (
            PLATFORM,
            VERIFIED_ON,
            True,
        )
        assert document["file"] == str(world.out)
        assert document["cover"] == str(world.cover)

    def test_the_plan_names_the_rows_that_decided_each_value(
        self, delivered: PlatformReport
    ) -> None:
        recipe = {
            choice["name"]: choice for choice in json.loads(delivered.as_json())["plan"]["recipe"]
        }

        assert recipe["keyframe_gap_s"] == {
            "name": "keyframe_gap_s",
            "value": 2.0,
            "source": "preset",
            "evidence": [f"{PLATFORM}.keyframe_gap_s[S3]"],
        }
        assert recipe["colour"]["source"] == "default"
        assert recipe["colour"]["evidence"] == []

    def test_the_plan_numbers_are_those_the_decisions_were_taken_on(
        self, world: World, delivered: PlatformReport
    ) -> None:
        plan = json.loads(delivered.as_json())["plan"]

        assert (plan["duration_s"], plan["estimate_bytes"], plan["byte_cap"]) == (
            10.0,
            12_740_000,
            300_000_000,
        )
        assert plan["allowed_duration_s"] == {
            "low": 3.0,
            "high": 900.0,
            "low_open": False,
            "high_open": False,
        }
        assert (plan["free_bytes"], plan["folder"]) == (world.free_bytes, str(world.folder))

    def test_the_colour_part_says_whether_the_tags_were_rewritten(
        self, delivered: PlatformReport
    ) -> None:
        colour = json.loads(delivered.as_json())["plan"]["colour"]

        assert colour["retagged"] is False
        assert colour["master"] == colour["file"]

    def test_a_retag_shows_the_tags_of_the_master_and_of_the_file_and_the_promise(
        self, tmp_path: Path
    ) -> None:
        world = build_world(tmp_path, PLATFORM_ROWS, MASTER_COLOUR_ROWS)

        report = world.deliverer().deliver(world.request(world.master()))

        assert report.plan.retags is True
        assert json.loads(report.as_json())["plan"]["colour"] == {
            "master": {
                "matrix": "bt709",
                "transfer": "bt470m",
                "primaries": "bt709",
                "range": "tv",
            },
            "file": {"matrix": "bt709", "transfer": "bt709", "primaries": "bt709", "range": "tv"},
            "retagged": True,
            "note": "transfer bt470m is how Resolve tags a Rec.709 Gamma 2.2 output; only the "
            "tags change, no tone mapping or colour conversion is applied",
        }

    @pytest.mark.parametrize(
        ("master", "note"),
        [
            (
                ColourTags("bt709", "bt470m", "bt709", "tv"),
                f"transfer bt470m is how Resolve tags a Rec.709 Gamma 2.2 output; {RETAG_NOTE}",
            ),
            (ColourTags("bt709", "smpte2084", "bt709", "tv"), RETAG_NOTE),
            (ColourTags("bt709", "", "bt709", "tv"), RETAG_NOTE),
            (ColourTags("bt470bg", "bt709", "bt709", "tv"), RETAG_NOTE),
        ],
        ids=["gamma 2.2", "unmeasured transfer", "untagged", "transfer kept"],
    )
    def test_only_a_relabelled_transfer_of_a_measured_output_space_is_named(
        self, tmp_path: Path, master: ColourTags, note: str
    ) -> None:
        world = build_world(tmp_path, PLATFORM_ROWS, MASTER_COLOUR_ROWS)
        plan = world.deliverer().deliver(world.request(world.master())).plan

        assert replace(plan, master=replace(plan.master, colour=master)).retag_note == note

    def test_the_plan_holds_the_rates_and_the_room_kept_free(
        self, delivered: PlatformReport
    ) -> None:
        plan = json.loads(delivered.as_json())["plan"]

        assert (plan["video_kbps"], plan["audio_kbps"], plan["reserve_bytes"]) == (
            10000,
            192,
            2 * GIB,
        )

    def test_the_master_file_is_named(self, world: World, delivered: PlatformReport) -> None:
        document = json.loads(delivered.as_json())

        assert document["master_file"] == str(world.folder / "master.mov")

    def test_the_document_is_indented_for_a_person_to_read(self, delivered: PlatformReport) -> None:
        assert delivered.as_json().splitlines()[1] == f'  "platform": "{PLATFORM}",'

    def test_the_master_is_described_by_what_was_measured_on_it(
        self, delivered: PlatformReport
    ) -> None:
        assert json.loads(delivered.as_json())["master"] == {
            "width": 1080,
            "height": 1920,
            "fps": 30.0,
            "duration_s": 10.0,
            "video_codec": "prores",
            "audio_codec": "pcm_s16le",
            "sample_rate": 48000,
            "channels": 2,
            "video_profile": "Standard",
            "pix_fmt": "yuv422p10le",
            "frames": 60,
            "audio_samples": 96000,
            "colour": {
                "matrix": "bt709",
                "transfer": "bt470m",
                "primaries": "bt709",
                "range": "tv",
            },
            "loudness": {"integrated_lufs": -19.0, "true_peak_dbtp": -3.0},
        }

    def test_the_delivered_file_is_described_by_what_was_measured_on_it(
        self, world: World, delivered: PlatformReport
    ) -> None:
        assert json.loads(delivered.as_json())["delivered"] == {
            "width": 1080,
            "height": 1920,
            "fps": 30.0,
            "duration_s": 10.0,
            "video_codec": "h264",
            "audio_codec": "aac",
            "sample_rate": 48000,
            "channels": 2,
            "video_profile": "High",
            "pix_fmt": "yuv420p",
            "frames": 60,
            "audio_samples": 0,
            "colour": {
                "matrix": "bt709",
                "transfer": "bt470m",
                "primaries": "bt709",
                "range": "tv",
            },
            "loudness": {"integrated_lufs": -14.0, "true_peak_dbtp": -1.4},
            "size_bytes": world.out.stat().st_size,
        }

    def test_the_finish_holds_the_gain_the_chain_and_the_level_it_reached(
        self, delivered: PlatformReport
    ) -> None:
        chain = (
            "volume=5.00dB,aresample=192000,"
            "alimiter=limit=0.7943:attack=5:release=50:level=disabled:latency=1,aresample=48000"
        )

        assert json.loads(delivered.as_json())["finish"] == {
            "gain_db": 5.0,
            "chain": chain,
            "result": {"integrated_lufs": -14.0, "true_peak_dbtp": -1.4},
        }

    def test_a_silent_master_still_gives_valid_json_with_the_minus_infinity_as_text(
        self, world: World
    ) -> None:
        world.ffmpeg.raw_measure = summary("-70.0", "-inf").encode()

        report = world.deliverer().deliver(world.request(world.master()))

        document = json.loads(report.as_json())
        assert document["ok"] is False
        assert document["delivered"]["loudness"] == {
            "integrated_lufs": -70.0,
            "true_peak_dbtp": "-inf",
        }
        assert document["problems"] == [
            "integrated loudness is -70.0 LUFS, target -14 ± 1",
        ]


class TestColourChanges:
    @pytest.mark.parametrize(
        ("master", "file", "changes"),
        [
            pytest.param(
                ColourTags("bt709", "bt470m", "bt709", "tv"),
                ColourTags("bt709", "bt709", "bt709", "tv"),
                ["transfer bt470m -> bt709"],
                id="one tag",
            ),
            pytest.param(
                ColourTags("", "", "", ""),
                ColourTags("bt709", "bt709", "bt709", "tv"),
                [
                    "matrix unset -> bt709",
                    "transfer unset -> bt709",
                    "primaries unset -> bt709",
                    "range unset -> tv",
                ],
                id="tags the master does not say",
            ),
            pytest.param(
                ColourTags("bt709", "bt709", "bt709", "tv"),
                ColourTags("bt709", "bt709", "bt709", "tv"),
                [],
                id="none",
            ),
        ],
    )
    def test_each_tag_that_differs_is_named_with_both_values(
        self, master: ColourTags, file: ColourTags, changes: list[str]
    ) -> None:
        assert colour_changes(master, file) == changes


class TestDecisionsAreLogged:
    def test_the_plan_and_the_outcome_are_logged(
        self, world: World, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, logger="dvrkit.deliver_platform_run"):
            world.deliverer().deliver(world.request(world.master()))

        assert [
            record.getMessage()
            for record in caplog.records
            if record.name == "dvrkit.deliver_platform_run"
        ] == [
            f"plan for {PLATFORM}: about 12.74 MB of 107.374 GB free, "
            "10000 k video + 192 k audio for 10.00 s",
            f"{PLATFORM}: 0 QC problem(s), failed check(s): none",
        ]

    def test_a_gate_that_cannot_run_is_logged_as_an_error(
        self, world: World, caplog: pytest.LogCaptureFixture
    ) -> None:
        world.file = measures(facts=ToolMissingError("ffprobe not found on PATH"))

        with (
            caplog.at_level(logging.ERROR, logger="dvrkit.deliver_platform_run"),
            pytest.raises(GateError),
        ):
            world.deliverer().deliver(world.request(world.master()))

        assert [record.getMessage() for record in caplog.records] == [
            f"the gate could not run on {world.out}: ffprobe not found on PATH"
        ]
